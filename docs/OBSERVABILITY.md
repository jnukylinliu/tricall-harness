# Execution Observability

Completed and budget-stopped runs include `result.metrics` at every trace level. If a model phase fails, use `PhaseExecutionError.metrics`. Run this offline example from the checkout root after installation.

```python
from examples.basic_demo import DemoModel, find_records, read_record, total
from tricall_harness import Agent

agent = Agent(model=DemoModel(), tools=[read_record], skills=[total],
              retrievers=[find_records], trace_level="minimal")
result = agent.run("What is the sum for the record labeled sample?")
print(result.report())
stats = result.metrics.to_dict()
assert stats["total_steps"] == 3 and stats["total_replans"] == 2
assert stats["usage_coverage"] == "unavailable"
```

## Reading the report

`result.metrics` is a `TraceSummary`. Its `phases` sequence records each attempted phase, including failures. Evaluator rounds start at zero in Python and at one in the printed report. The five entries in `stages` aggregate the work across rounds.

| Stage | What the timer covers |
| --- | --- |
| `planner` | Planning, including prompt preparation, model call and parsing |
| `runtime` | Initial Python admission and all executed steps, including retries and follow-up steps |
| `evaluator` | All evidence reviews, including repeated calls |
| `replanner` | Python admission of follow-up proposals |
| `answer` | Answer generation and response handling |

- `duration_ms` measures the run through completion, budget interruption or phase failure. Each stage's `duration_percent` uses that total. Other time covers work outside the stage timers. Rounding may affect sums.
- Model time is included in phase time. `non_model_duration_ms` covers everything outside recorded calls, including application handlers. Export time is measured separately.
- `total_steps` counts steps with outcomes. `failed_steps` counts failed executions, `total_retries` counts extra attempts, and `rejected_steps` counts proposals rejected during admission. Only accepted follow-up rounds increment `total_replans`.
- `total_format_retries` counts correction attempts separately from handler retries. A failed JSON response and its correction have separate timing, usage and phase records, even if the run ultimately succeeds. `format_retry` marks the correction. Check `stop_reason` for [run budget stops](CONTRACTS.md#7-runtime-outcomes-retries-and-effects).
- If the time limit expires while preparing model input, the phase is `interrupted`. Its preparation time is recorded. It contributes no model call or tokens.
- `total_llm_calls` counts observed model calls, including scripted adapters and failed calls with call data. Custom phases without call data and model calls inside handlers are invisible to this counter. The synchronous adapter provides no time-to-first-token measurement.
- `phase.context_warnings` lists limits reached by the built-in context builder. Look for `history_omitted`, `history_truncated`, `description_truncated`, `arguments_truncated`, `output_truncated`, `evidence_omitted`, `prompt_limited` or `evaluation_truncated`. Each flag appears once per affected phase and contains no excerpt.
- `token_usage` contains prompt, completion and total tokens. `reported_llm_calls` counts calls with complete usage. The report shows `0` for reported zero, `?` for missing counts, `12?` for a known subtotal with incomplete coverage and `-` for inapplicable values. Check `usage_coverage` for `complete`, `partial` or `unavailable`.
- `result.metrics.estimate_cost(input_per_million=2, output_per_million=6)` uses the host's rates in one currency per million tokens. These sample rates apply to all phases. The method returns `None` for incomplete usage and rejects negative or non-finite rates. For different phase prices, use the individual records in `metrics.phases`.

## Choosing a trace level

Set `trace_level` on `Agent` or `TriCallHarness`. The level controls retained records and export. It does not change model inputs, execution permissions, or business results.

| Level | Retained in addition to metrics |
| --- | --- |
| `off` | No events or structured trace. `result.trace == ()`, `result.execution_trace is None` and export is skipped. |
| `minimal` | Run and phase outcomes, retry and failure events, timings, counts and error types. Detailed arrays are empty. |
| `standard` | Control-flow events, model call metadata, admitted capability names, step IDs, attempts, admission decisions, evaluation flags and replan statuses. |
| `full` (default) | Question, history, authorized catalog, scopes, budgets, messages, model data, proposals, arguments, outputs, evaluation reasons and errors. |

`result.trace` contains events. `result.execution_trace` holds a structured `RunTrace`. Reduced traces leave content fields blank or empty. Keep sensitive data out of registered names and error types. Use `result.metrics.to_dict()` or `result.report()` for operational logs. **All levels preserve the answer, steps and evaluations in the host result.** Treat `result.to_json()`, `result.to_dict()`, chained exceptions and example `--details` output as sensitive.

Full traces snapshot mutable evidence. The built-in HTTP adapter captures native request and response bodies, parsed content and transport options without HTTP headers. Non-UTF-8 response bytes also appear as Base64. Custom models without transport data get a `phase_boundary` record of the messages sent and text returned. Custom adapters can supply `ModelCallData` and are responsible for protecting credentials.

## Export and failures

Pass `trace_exporter=JsonFileTraceExporter(directory="./trace_logs")` to `Agent` or `TriCallHarness`. Import the exporter from `tricall_harness`. The exporter writes a UTF-8 `run_<run_id>.json` via a temporary file, flush, fsync and atomic replacement. It checks for an existing run ID before replacement. The host chooses a private directory and manages retention and rotation.

The exported JSON matches `result.execution_trace.to_json()` with the configured indentation. The trace snapshot precedes the write, so its `summary.export_duration_ms` is always `None`. The returned metrics include the duration of the export attempt, including serialization and file I/O.

- A phase failure raises `PhaseExecutionError`. Use `exc.metrics.report()` for the partial report. The engine exports the partial trace when configured. An export failure is available as `exc.trace_export_error` alongside the original phase cause.
- If execution completed and export failed, `TraceExportError.run_result` holds the completed result. Check its receipts before retrying any operation with side effects.
