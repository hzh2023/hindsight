import json
import logging
from collections.abc import Iterator
from typing import Any

import httpx

from hindsight.config import settings
from hindsight.llm.base import Message, ToolSpec, ToolUse, Turn, as_text, merge_user_turns

CHAT_COMPLETIONS_URL = "https://api.deepseek.com/chat/completions"
log = logging.getLogger(__name__)


class InvalidToolArguments(ValueError):
    pass


def _wire_messages(messages: list[Message]) -> Iterator[dict[str, Any]]:
    for message in merge_user_turns(messages):
        for result in message.tool_results:
            yield {
                "role": "tool",
                "tool_call_id": result.id,
                "content": as_text(result.content),
            }

        history = {}
        if message.role == "assistant" and message.reasoning_content is not None:
            history["reasoning_content"] = message.reasoning_content
        if message.tool_uses:
            yield {
                "role": "assistant",
                **history,
                "content": message.text,
                "tool_calls": [
                    {
                        "id": use.id,
                        "type": "function",
                        "function": {
                            "name": use.name,
                            "arguments": json.dumps(use.args, ensure_ascii=False),
                        },
                    }
                    for use in message.tool_uses
                ],
            }
        elif message.text is not None:
            yield {"role": message.role, "content": message.text, **history}


def _parse_turn(choice: dict[str, Any]) -> Turn:
    message = choice["message"]
    turn = Turn(
        reasoning_content=message.get("reasoning_content"),
        text=message.get("content") or "",
        truncated=choice["finish_reason"] == "length",
    )
    if turn.truncated:
        return turn
    for call in message.get("tool_calls") or []:
        function = call["function"]
        try:
            arguments = json.loads(function["arguments"])
        except (json.JSONDecodeError, TypeError) as exc:
            raise InvalidToolArguments("DeepSeek returned invalid JSON tool arguments") from exc
        if not isinstance(arguments, dict):
            raise InvalidToolArguments("DeepSeek tool arguments must be a JSON object")
        turn.tool_uses.append(ToolUse(id=call["id"], name=function["name"], args=arguments))
    return turn


class DeepSeekProvider:
    def __init__(self) -> None:
        key = settings.deepseek_api_key.get_secret_value()
        if not key:
            raise RuntimeError("DEEPSEEK_API_KEY is required with LLM_PROVIDER=deepseek")
        self.model = settings.deepseek_model
        self.client = httpx.Client(
            headers={"Authorization": f"Bearer {key}"},
            timeout=httpx.Timeout(120.0, read=300.0),
        )

    def converse(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> Turn:
        payload: dict[str, Any] = {
            "model": self.model,
            "max_tokens": settings.max_tokens,
            "thinking": {"type": settings.deepseek_thinking},
            "messages": [{"role": "system", "content": system}, *_wire_messages(messages)],
        }
        if settings.deepseek_thinking == "enabled":
            payload["reasoning_effort"] = settings.deepseek_reasoning_effort
        if tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.input_schema,
                    },
                }
                for tool in tools
            ]
        try:
            return self._complete(payload)
        except InvalidToolArguments:
            log.warning("Retrying DeepSeek once after invalid tool arguments")
            payload["messages"][0]["content"] += (
                "\n\nWhen calling a tool, return arguments as a well-formed JSON object "
                "that matches the tool's schema."
            )
            return self._complete(payload)

    def _complete(self, payload: dict[str, Any]) -> Turn:
        response = self.client.post(CHAT_COMPLETIONS_URL, json=payload)
        response.raise_for_status()
        return _parse_turn(response.json()["choices"][0])
