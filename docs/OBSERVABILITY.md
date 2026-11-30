# Execution Observability

TriCall Harness records a complete, structured execution trace for every normal
`RunResult`. The trace is also attached to `PhaseExecutionError` when a semantic
phase fails, preserving everything captured before the failure.

## Design contract

- Preserve the exact messages passed to each `ChatModel.complete()` call.
- With `OpenAICompatibleChatModel`, preserve the native JSON request payload,
  serialized request body, parsed provider response, and raw response body.
- Preserve the framework-parsed result separately from the provider's raw reply.
- Preserve every admitted capability's arguments, complete output, status,
  duration, retry attempts, and failure details.
- Preserve each initial and supplemental Admission decision, including the
  proposed steps, accepted steps, rejected steps, rejection reasons, and the
  run's allowed scopes / side-effect setting.
- Preserve the original question/history, authorized Catalog, and effective
  Harness retry/replan budgets so an execution can be interpreted in context.
- Keep the existing `TraceEvent` timeline as a lightweight control-flow view.
- Never record HTTP headers. In particular, the Authorization header and API
  key are not part of the Trace.

The built-in adapter records transport-level data (`capture_level=transport`).
A custom `ChatModel` that returns the existing `ModelCompletion` contract is
captured at the phase boundary (`capture_level=phase_boundary`): the exact
messages passed to it and the exact text it returned. A custom adapter can
provide `ModelCallData` to expose its own native request/response envelope.

## Five stage metrics

`RunTrace.summary.stages` always contains these five keys:

| Stage | Duration includes | Token usage |
|---|---|---|
| `planner` | Planner call, response parsing and contract validation | Planner LLM calls |
| `runtime` | Initial Planner-proposal Admission plus every Runtime step execution, including steps admitted after replanning | Not applicable |
| `evaluator` | All Evaluator rounds, including prompt construction and response parsing | All Evaluator LLM calls |
| `replanner` | Supplemental Python Admission after an Evaluator proposal | Not applicable |
| `answer` | Answer call and response handling | Answer LLM call |

`runtime` is an aggregate across the run, not one contiguous wall-clock interval.
The supplemental Admission time is counted under `replanner`; execution of the
resulting steps is counted under `runtime`. The run's wall-clock duration is
reported separately in `RunTrace.summary.duration_ms`.

Each stage exposes `duration_ms`, `invocations`, `llm_calls`, and
`token_usage`. Python-only stages have `token_usage: null`. If a Provider does
not return usage, the numeric subtotal remains zero/partial for compatibility,
but `reported: false` prevents it from being mistaken for a measured zero.

## Accessing and exporting the trace

```python
result = harness.run("Analyze the request")

# Structured Python object
trace = result.execution_trace

# Native JSON object, suitable for storage or analysis
trace_dict = trace.to_dict()

# Readable JSON text
trace_json = trace.to_json(indent=2)

# The full trace is also part of RunResult serialization
result_json = result.to_json(indent=2)
```

If Planner, Evaluator, or Answer fails, inspect the partial trace attached to
`PhaseExecutionError`:

```python
try:
    result = harness.run("Analyze the request")
except PhaseExecutionError as exc:
    partial_trace = exc.execution_trace
    if partial_trace is not None:
        print(partial_trace.to_json())
    raise
```

## Trace schema overview

```text
RunTrace
├── schema_version / run_id / status / timestamps / stop_reason
├── original request / authorized Catalog / scopes / side-effect policy / Harness config
├── summary
│   ├── wall-clock duration / step count / LLM-call count
│   ├── aggregate token usage
│   └── planner / runtime / evaluator / replanner / answer metrics
├── llm_calls[]
│   ├── phase / round / call_id
│   ├── request / response (native JSON objects)
│   ├── request_body / response_body (serialized JSON bodies)
│   ├── parsed_response (framework-normalized result)
│   ├── model / HTTP status / transport options / duration / token usage
│   └── status / error
├── admissions[]
├── steps[]
│   └── scope / read_only / attempts[] (each attempt's status, output or error and duration)
├── evaluations[]
├── replans[]
└── timeline[] (existing TraceEvent stream)
```

The `OpenAICompatibleChatModel` reads the complete response body; it no longer
uses a fixed 4 MB read limit. For non-UTF-8 response bodies, the trace includes
both a replacement-decoded display string and a Base64 representation of the
original bytes.

## Compatibility and scope

The existing `RunResult.trace` remains the lightweight tuple of `TraceEvent`
objects. The new full record is `RunResult.execution_trace`. `RunResult.to_dict()`
and `RunResult.to_json()` include both. Existing phase interfaces remain
unchanged; `PhaseResponse` and `ModelCompletion` gained optional trace metadata.

This is in-memory capture and JSON export. Persistence, rotation, a hosted
observability UI, and distributed trace propagation are intentionally outside
this change. Applications choose where and how long to store the exported JSON.


## Optional JSON file persistence

The Core does **not** write files unless the host explicitly supplies an
exporter. This keeps the Harness independent of filesystem policy:

```python
from tricall_harness import JsonFileTraceExporter, TriCallHarness

harness = TriCallHarness(
    planner=planner,
    evaluator=evaluator,
    answerer=answerer,
    registry=registry,
    trace_exporter=JsonFileTraceExporter(directory="./trace_logs"),
)
result = harness.run("Analyze the request")
# A full, UTF-8 JSON trace is now in trace_logs/run_<result.run_id>.json.
```

Every normal run is saved exactly as `result.execution_trace.to_json(indent=2)`.
A failed Planner/Evaluator/Answer phase also saves the partial failed trace
before raising `PhaseExecutionError`. The original phase error is preserved even
if the export fails; the secondary error is in `exc.trace_export_error`.

A successful run with a persistence failure raises `TraceExportError` with
`exc.run_result` preserving the completed outcome. Export files are written
through an fsynced temporary file in the destination directory and `os.replace`.
No `.tmp` files are intentionally left after failed writes. An existing same-ID
trace is refused instead of being deliberately overwritten. One run is one file.

The exported trace may contain user-provided text, tool results, and prompts.
Only use an authorized storage directory and do not commit trace output to
GitHub. This exporter does not implement retention or rotation.
