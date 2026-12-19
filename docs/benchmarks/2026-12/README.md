# Hindsight and DeepSeek Harness results, December 2026

[Workbook with nine sheets](benchmark-complete.xlsx) · [24 individual runs](runs-complete.csv) · [Official Harness evidence](evidence.json) · [Other checks and recovery evidence](additional-checks.json)

Six configurations ran the [three scenarios](../../../scenarios/scenarios.yaml) once each. Cold and warm are two runs of the same scenario. They share the same alert and target with the schema change test. **Four runs cover only two distinct alerts and two target assets.** This sample cannot establish a general version ranking.

## Results

| Configuration | Exact asset | Schema change ranked first | Warm cited cold | Reads | Writes | Checks passed |
|---|---:|---|---|---:|---:|---:|
| [Archived Gemini](../../../examples) | 4/4 | No | Yes | 66 | 16 | 22/24 |
| Hindsight, Flash thinking off | 2/4 | Yes | Yes | 154 | 18 | 17/18 |
| Hindsight, Flash High | 2/4 | Yes | Yes | 142 | 33 | 42/42 |
| [Harness 0.3.0-rc.4](https://github.com/deepseek-ai/deepseek-harness/releases/tag/dsh-v0.3.0-rc.4) | 1/4 | No | Yes | 124 | 36 | 82/82 |
| [Harness 0.2.0-rc.2](https://github.com/deepseek-ai/deepseek-harness/releases/tag/dsh-v0.2.0-rc.2) | 4/4 | No | Yes | 114 | 21 | 36/36 |
| Custom tool loop | 1/4 | Yes | No | 87 | 21 | 27/28 |

An asset hit requires an exact URN match. The expected platform is Snowflake in all four runs. The December Harness chose PostgreSQL for all three orders runs. Both official versions read the injected change. December ranked schema drift third and September ranked it second. The root cause check uses only the first hypothesis in the injected case.

Reads count investigation tool calls. Hindsight writes count audit records plus saved postmortems. Harness writes count mutation calls including document saves. One write may affect multiple entities. Checks verify the selected operations, so a wrong asset can still pass every check. The tables retain automatic check totals. Two later column checks are recorded separately.

## Model usage

| Configuration | Requests | Input including cache | Output including thinking | Thinking | Elapsed seconds |
|---|---:|---:|---:|---:|---:|
| Hindsight, Flash High | 99 | 3,889,470 | 153,019 | 95,916 | Unrecorded |
| December Harness | 67 | 7,347,226 | 118,556 | 64,049 | 570.4 |
| September Harness | 55 | 4,680,563 | 101,712 | 53,883 | 490.8 |

The December and September labels identify the Harness releases. Both used the same December Flash model, High effort, the Messages API, 13 DataHub tools and one report tool. Hindsight used Chat Completions. The earlier non-thinking run used the legacy Flash alias. The Gemini results come from the original recordings. Missing usage data is left blank. The workbook and CSV preserve the original Chinese labels.

## Recovery and ownership control

The local catalogs used DataHub 1.9.0 and showcase-ecommerce v4. After an API billing interruption, the September run resumed from the original cold catalog. For December, a fresh catalog replayed 11 cold writes and passed 14 checks. The warm check uses the restored document ID in `cold_reference`. Interrupted attempts are excluded. The non-thinking Hindsight schema result uses its successful retry.

December assigned the requested group to order_history during the warm investigation. The owner already existed at the start of run four. A separate run on a fresh catalog with six seeded historical incidents confirmed empty ownership before the task, one successful target owner addition and 5/5 checks afterward. This control used 41 reads, 4 writes and 18 model requests in 150 seconds. It is excluded from the four-run totals.
