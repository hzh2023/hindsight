import json

import httpx
import pytest
from pydantic import SecretStr

from hindsight.config import settings
from hindsight.llm.base import Message, ToolResult, ToolSpec, ToolUse
from hindsight.llm.deepseek_provider import DeepSeekProvider


@pytest.fixture
def provider(monkeypatch):
    monkeypatch.setattr(settings, "deepseek_api_key", SecretStr("test-key"))
    monkeypatch.setattr(settings, "deepseek_model", "test-model")
    monkeypatch.setattr(settings, "deepseek_thinking", "enabled")
    monkeypatch.setattr(settings, "deepseek_reasoning_effort", "high")
    return DeepSeekProvider()


def test_converse_sends_tool_history_and_reads_tool_call(provider):
    def handler(request):
        assert str(request.url) == "https://api.deepseek.com/chat/completions"
        assert request.headers["Authorization"] == "Bearer test-key"
        payload = json.loads(request.content)
        assert payload["model"] == "test-model"
        assert payload["thinking"] == {"type": "enabled"}
        assert payload["reasoning_effort"] == "high"
        assert payload["messages"][2]["reasoning_content"] == "opaque"
        messages = payload["messages"]
        assert messages[0] == {"role": "system", "content": "Investigate the asset"}
        assert messages[2]["tool_calls"][0]["function"]["arguments"] == '{"id": "orders"}'
        assert messages[3] == {
            "role": "tool",
            "tool_call_id": "lookup-1",
            "content": '{"name": "orders"}',
        }
        assert messages[4] == {"role": "user", "content": "Submit the asset"}
        assert payload["tools"][0]["function"]["parameters"] == {"type": "object"}
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "tool_calls",
                        "message": {
                            "content": None,
                            "reasoning_content": "transient",
                            "tool_calls": [
                                {
                                    "id": "submit-1",
                                    "type": "function",
                                    "function": {
                                        "name": "submit_result",
                                        "arguments": '{"asset": "orders"}',
                                    },
                                }
                            ],
                        },
                    }
                ]
            },
        )

    with httpx.Client(
        transport=httpx.MockTransport(handler), headers=provider.client.headers
    ) as client:
        provider.client.close()
        provider.client = client
        turn = provider.converse(
            "Investigate the asset",
            [
                Message(role="user", text="Find orders"),
                Message(
                    role="assistant",
                    reasoning_content="opaque",
                    tool_uses=[ToolUse(id="lookup-1", name="get_entity", args={"id": "orders"})],
                ),
                Message(role="user", tool_results=[ToolResult("lookup-1", {"name": "orders"})]),
                Message(role="user", text="Submit the asset"),
            ],
            [ToolSpec("submit_result", "Submit the asset", {"type": "object"})],
        )
    assert turn.tool_uses == [ToolUse("submit-1", "submit_result", {"asset": "orders"})]
    assert not turn.truncated
    assert turn.reasoning_content == "transient"
    assert "transient" not in repr(turn)


def test_truncated_tool_call_is_not_executed(provider):
    response = {
        "choices": [
            {
                "finish_reason": "length",
                "message": {
                    "content": None,
                    "tool_calls": [{"id": "cut-off", "function": {"arguments": '{"asset":'}}],
                },
            }
        ]
    }
    with httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=response))
    ) as client:
        provider.client.close()
        provider.client = client
        turn = provider.converse("Investigate the asset", [Message("user", "Find orders")], [])
    assert turn.truncated
    assert turn.tool_uses == []


def test_retries_malformed_tool_arguments_without_replaying_bad_call(provider):
    requests = []

    def handler(request):
        requests.append(json.loads(request.content))
        arguments = '{"asset" "orders"}' if len(requests) == 1 else '{"asset": "orders"}'
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "tool_calls",
                        "message": {
                            "tool_calls": [
                                {
                                    "id": "submit-1",
                                    "function": {"name": "submit_result", "arguments": arguments},
                                }
                            ]
                        },
                    }
                ]
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        provider.client.close()
        provider.client = client
        turn = provider.converse(
            "Investigate the asset",
            [Message("user", "Find orders")],
            [ToolSpec("submit_result", "Submit the asset", {"type": "object"})],
        )

    initial, retry = requests
    assert initial["messages"][1:] == retry["messages"][1:]
    assert "well-formed JSON object" in retry["messages"][0]["content"]
    assert turn.tool_uses == [ToolUse("submit-1", "submit_result", {"asset": "orders"})]


def test_non_thinking_mode_omits_effort(provider, monkeypatch):
    monkeypatch.setattr(settings, "deepseek_thinking", "disabled")

    def handler(request):
        payload = json.loads(request.content)
        assert payload["thinking"] == {"type": "disabled"}
        assert "reasoning_effort" not in payload
        return httpx.Response(
            200, json={"choices": [{"finish_reason": "stop", "message": {"content": "ok"}}]}
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        provider.client.close()
        provider.client = client
        assert provider.converse("test", [Message("user", "hello")], []).text == "ok"


def test_structured_retries_preserve_all_assistant_history(provider, monkeypatch):
    from pydantic import BaseModel

    from hindsight.llm import structured

    class Asset(BaseModel):
        name: str

    monkeypatch.setattr(structured, "get_llm", lambda: provider)
    requests = []

    def handler(request):
        requests.append(json.loads(request.content))
        index = len(requests)
        message = {"reasoning_content": f"opaque-{index}", "content": "answer"}
        if index > 1:
            message["tool_calls"] = [
                {
                    "id": f"submit-{index}",
                    "function": {
                        "name": "submit_result",
                        "arguments": "{}" if index == 2 else '{"name":"orders"}',
                    },
                }
            ]
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop" if index == 1 else "tool_calls",
                        "message": message,
                    }
                ]
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        provider.client.close()
        provider.client = client
        assert structured.complete_structured("test", "lookup", Asset).name == "orders"
    messages = requests[-1]["messages"]
    assert [m.get("reasoning_content") for m in messages if m["role"] == "assistant"] == [
        "opaque-1",
        "opaque-2",
    ]
    assert messages[-1]["tool_call_id"] == "submit-2"
