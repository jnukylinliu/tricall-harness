# TriCall Harness — Contracts and Safety Boundaries

## 1. `StepProposal` vs `PlanStep`

LLM output:

```json
{"kind": "tool", "name": "get_record", "arguments": {"id": "abc"}}
```

Python creates the trusted execution object:

```text
PlanStep(step_id="step_0001", kind="tool", name="get_record", arguments={"id": "abc"})
```

Never trust or accept an LLM-authored `step_id`. Capability matching is exact (`kind`, `name`) and every capability must be registered. Arguments must be JSON-compatible and bind against the handler signature when inspectable.

## 2. Planner response

```json
{
  "steps": [
    {"kind": "tool", "name": "get_record", "arguments": {"id": "abc"}}
  ]
}
```

Planner may return an empty list. Every object contains exactly `kind`, `name`, `arguments` (no extra fields). `kind` must be one of `tool`, `skill`, `retrieval`.

## 3. Evaluator response

```json
{
  "sufficient": false,
  "reason": "The identifier was found but the details are missing.",
  "additional_steps": [
    {"kind": "tool", "name": "get_details", "arguments": {"id": "abc"}}
  ]
}
```

- `sufficient` must be a JSON boolean, not a string.
- `reason` must be a string.
- `additional_steps` must be an array.
- When `sufficient == true`, `additional_steps` must be `[]`.
- The Python Replanner rejects illegal / duplicate / excessive additions; it never calls a separate LLM.

Malformed **phase-level** model JSON is a `ContractError`, wrapped in `PhaseExecutionError`. Invalid **candidate steps** that are structurally well-formed but unauthorized, duplicated or wrongly parameterized are rejected as trace events; valid remaining proposals may still run.

## 4. Registry isolation

- Register only trusted Python functions. A handler runs with the permissions of the host process; this library does **not** sandbox arbitrary code.
- Registered capabilities default to scope `public`; other scopes must be explicitly passed to `run(allowed_scopes=[...])`.
- Only explicitly registered capabilities with `read_only=True` appear in the Catalog or can execute.
- `read_only` is a **developer declaration**; the framework cannot prove an implementation is pure. Do not mark a mutating handler as read-only.
- There is currently no write-action approval workflow, identity-aware ACL, or tenant authentication. Scope filtering is a local application boundary, not a full authorization service.
- Never register destructive, financial-trading, messaging or account-changing operations in the public demo.

## 5. Step execution state

Per-step outcomes are either `completed` or `failed` in this starter. Invalid proposed steps never become executable `PlanStep` objects and are recorded as `step_rejected` in Trace. This is deliberately simpler than a persistent scheduler with `pending`/`skipped` transitions.

Results must be JSON-serializable. A non-JSON return value is a failed step. Runtime errors are converted to stable error **types**; raw exception messages are not fed to an LLM or placed in default Trace events. Retries apply only to developer-declared read-only capabilities and selected exception types (`TimeoutError`, `ConnectionError`) up to the configured retry count.

**Important:** Synchronous Python handlers cannot be forcibly interrupted by a Python-level timeout here. `timeout_seconds` on the supplied HTTP model adapter limits its network request only. For production tools, enforce I/O timeouts inside their client libraries, or isolate execution in a managed subprocess/service.

## 6. Stop reasons

| Reason | Meaning |
| --- | --- |
| `sufficient` | Evaluator judged evidence sufficient. |
| `no_additional_steps` | Insufficient, but Evaluator proposed no further steps. |
| `no_executable_steps` | The proposed additions were all rejected. |
| `max_replans` | Replanning round limit reached without sufficient evidence. |
| `step_budget_exhausted` | Total admitted step budget reached before new additions. |
| `execution_stopped` | An execution failure triggered stop-on-failure policy. |

Even on an incomplete run, the Answer phase is invoked with the stop reason and evidence; prompt adapters instruct it to communicate limitations. Applications should inspect `result.sufficient` rather than equating "has answer text" with success.

## 7. Trace / token reporting

Trace event metadata includes phase name, step ID, capability name, basic status, counts, durations and errors **by class name**, but not question, raw args or raw outputs by default. `RunResult.to_dict()` does include actual step output and must be handled as potentially sensitive data.

Token accounting uses provider-reported usage when available and is zero for phase implementations that don't supply usage. It does **not** attempt to estimate tokens silently.

## 8. LLM and prompt safety

User input and tool results may contain adversarial instructions. The default prompts tell models to treat tool results as untrusted data, but **prompt injection cannot be fully prevented by prompt wording**. Applications must pair this with narrow Catalogs, explicit authorization, trusted tools and output validation. Do not equate the model's statement of sufficiency with factual certainty.

## 9. Runtime assumptions

- Python >=3.10.
- Sequential synchronous execution only.
- No storage, processes, workers, external database or nonstandard runtime dependencies.
- Optional HTTPS Chat Completions adapter uses the stdlib; compatibility with all providers is not guaranteed.
