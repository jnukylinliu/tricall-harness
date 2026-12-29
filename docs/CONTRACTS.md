# TriCall Harness — Contracts and Safety Boundaries

Use this reference for public Python interfaces, JSON payloads, execution limits and stop reasons. See [Architecture](ARCHITECTURE.md) for the design and [Observability](OBSERVABILITY.md) for metrics and traces.

## 1. Public interfaces and module locations

Import the public types from the package root and the adapter module.

```python
from tricall_harness import (
    Agent, TriCallHarness, CapabilityRegistry,
    PromptPlanner, PromptEvaluator, PromptAnswerer,
    ChatMessage, CompactContextBuilder, ContextLimits,
    HarnessConfig, RetryPolicy,
)
from tricall_harness.adapters import ModelCompletion, OpenAICompatibleChatModel
```

The [package map](ARCHITECTURE.md#3-package-organization-and-dependency-direction) locates the implementations of these interfaces.

### Standard Agent

```text
Agent(*, model, domain_prompt=None, planner_prompt=None, evaluator_prompt=None,
      answer_prompt=None, tools=(), skills=(), retrievers=(), registry=None,
      context=None, config=None, trace_exporter=None, trace_level="full")
```

`Agent` uses one `ChatModel` and the standard prompt phases. Each phase receives the shared Domain instructions followed by its own optional text. Blank strings are ignored. Framework prompts and response contracts still apply. The context builder, configuration and exporter are optional. The inherited `run()` method has the same permissions, budgets and result as `TriCallHarness.run()`.

- Passing a function in `tools`, `skills` or `retrievers` declares a **public read-only** capability of kind `tool`, `skill` or `retrieval`. Use named synchronous functions or bound methods with a docstring and keyword-compatible inputs. Generators and required positional-only arguments are unsupported.
- The catalog shows the function name, its docstring and named parameters with optional markers. Default values and annotations are omitted. Keep secrets out of descriptions and bind private dependencies outside the model-facing signature.
- For custom names, descriptions, private scopes or writes, pass a `CapabilityRegistry` instead of function lists. Combining the two forms raises `ValueError`. Each agent without an explicit registry creates its own.

See the [offline template](../examples/basic_demo.py). For custom phases or different models per phase, use the original `TriCallHarness` constructor.

## 2. Phase ports, prompts and model adapter

| Phase | Method | Declared result |
| --- | --- | --- |
| Planner | `plan(request, catalog)` | `Sequence[StepProposal]` or `PhaseResponse[Sequence[StepProposal]]` |
| Evaluator | `evaluate(request, outcomes, catalog, round_index)` | `Evaluation` or `PhaseResponse[Evaluation]` |
| Answerer | `answer(request, outcomes, evaluations, stop_reason)` | `str` or `PhaseResponse[str]` |

The engine checks the value inside a `PhaseResponse` or the direct return value. A Planner must return a concrete `list` or `tuple` of `StepProposal` objects, even though the protocol annotation permits a broader sequence. Evaluator must return an `Evaluation`. Answerer must return a string, which can be empty. A supplied `PhaseResponse.usage` must be `TokenUsage`.

`ChatModel.complete(messages, *, json_object=False)` returns `ModelCompletion(text, usage)`. The default Planner and Evaluator request JSON-object mode; Answerer requests text. JSON-object support depends on the provider. Custom phases can implement the ports without calling a model.

The default phase classes share a constructor convention.

```text
PromptPlanner(model, context=None, *, domain_prompt=None)
PromptEvaluator(model, context=None, *, domain_prompt=None)
PromptAnswerer(model, context=None, *, domain_prompt=None)
```

Pass `domain_prompt` by keyword. The optional second positional argument is the context builder. The following snippet assumes an application-supplied `model` and the imports in section 1.

```python
context = CompactContextBuilder(ContextLimits())
planner = PromptPlanner(model, context, domain_prompt="Use the registered Domain capabilities.")
evaluator = PromptEvaluator(model, context, domain_prompt="Review the Domain quality indicators.")
answerer = PromptAnswerer(model, context, domain_prompt="Explain the evidence and its limitations.")
```

The text accepts `str` or `None`. Other types raise `TypeError` during construction. `None`, empty text and whitespace-only text use only the framework prompt. Otherwise the system prompt combines packaged instructions, a reminder preserving the phase role, response contract, authorized Catalog and Python controls, then trusted developer-supplied Domain text. Examples grant no capabilities. An optional format retry adds a fixed hint for the phase or validation failure without quoting the invalid response.

[`load_prompt()`](../src/tricall_harness/prompts/__init__.py) reads UTF-8 resources with `importlib.resources`. [`pyproject.toml`](../pyproject.toml) includes `prompts/*.md` and `py.typed` in package data. Resource loading works from a normal installed wheel and does not require the application to run inside this repository.

## 3. Run inputs, Scope and side-effect gates

```text
run(question, *, history=(), allowed_scopes=(), allow_side_effects=False) -> RunResult
```

`question` must be nonempty text. `history` contains `ChatMessage` objects whose roles are `user` or `assistant` and whose content is text. A plain string is not accepted for `allowed_scopes`; supply an iterable of nonempty scope-name strings. `allow_side_effects` must be a Python boolean. Invalid run inputs can raise before execution begins.

Both rules must hold for a capability to be eligible.

| Rule | Meaning |
| --- | --- |
| Scope | `public` is implicitly visible in every run; another scope must be in `allowed_scopes` |
| Side effects | `read_only=True` is eligible under the Scope rule; `read_only=False` additionally requires `allow_side_effects=True` |

`public` names a local visibility scope. It does not publish a handler on the Internet, identify a caller or bypass the side-effect gate. Passing `allowed_scopes=()` does not remove public capabilities. Passing a write scope without the boolean opt-in cannot enable a write, and setting the boolean cannot enable a non-public scope that was not allowed.

`CapabilityRegistry.catalog()` filters the visible capabilities. `PythonReplanner.admit()` checks proposals. `RuntimeExecutor.execute()` resolves access again before invocation. A failed authorization check at execution time produces a failed `StepOutcome` with `error_type="NotAuthorized"` and zero attempts.

The host owns any user-consent workflow and resource authorization. A prompt, Tool output or Evaluator response cannot turn the run switch on or add scopes. `read_only` is a trusted developer declaration; these gates do not detect a misdeclared handler's effects or sandbox its Python code.

## 4. Proposals, admitted steps and Registry entries

For a registered `get_record` tool, the model proposes a call with these three fields.

```json
{"kind":"tool","name":"get_record","arguments":{"id":"abc"}}
```

On admission, Python assigns a trusted step ID.

```text
PlanStep(step_id="step_0001", kind="tool", name="get_record", arguments={"id":"abc"})
```

`StepKind` is `tool`, `skill` or `retrieval`. Names start with an ASCII letter, contain only letters, digits, `_`, `.` or `-`, and have a maximum length of 128 characters. Matching is exact by `(kind, name)`. Duplicate registration of that pair raises `ContractError`.

A `StepProposal` requires a valid kind, name and argument dictionary. Every nested object key must be a string, including inside arrays. Values must pass `json.dumps(..., allow_nan=False)`. Admission uses `inspect.signature(handler).bind(**arguments)` when available. Domain code validates argument types and business rules.

The model never supplies a trusted step ID. A Skill may encapsulate a complex professional workflow while still being a single registered handler. The engine does not generate unregistered functions, infer hidden dependencies or expand the Skill into a DAG.

## 5. Default Planner and Evaluator JSON contracts

Planner returns an object containing only `steps`.

```json
{
  "steps": [
    {"kind":"tool","name":"get_record","arguments":{"id":"abc"}}
  ]
}
```

`steps` must be an array; an empty array is permitted. Each item contains exactly `kind`, `name` and `arguments`, with no model-supplied `step_id` or extra fields.

Evaluator returns exactly three fields. In this example, the record exists and the application requires more detail.

```json
{
  "sufficient": false,
  "reason": "The identifier exists, but required details were not returned.",
  "additional_steps": [
    {"kind":"tool","name":"get_details","arguments":{"id":"abc"}}
  ]
}
```

`sufficient` must be a JSON boolean, `reason` a string and `additional_steps` an array of proposals. In Python, `Evaluation.additional_steps` is a tuple of `StepProposal` objects.

| `sufficient` | `additional_steps` | Engine behavior |
| --- | --- | --- |
| `true` | Empty | Stop reviewing. Answer can use the available evidence. |
| `false` | Empty | Stop with a gap. Text in `reason` cannot trigger a call. |
| `false` | One or more proposals | Check the [stop conditions](#8-stop-reasons-results-and-phase-failures) and apply Python admission before executing more work. |
| `true` | One or more proposals | Reject the contradictory response as a contract error. |

Planner and Evaluator accept one object with the exact keys above, optionally inside a plain or JSON Markdown code fence. Both phases and the built-in HTTP adapter reject duplicate keys at any depth and non-finite numbers, including overflow such as `1e999`. A well-formed proposal for an unavailable capability reaches Python admission.

Two independent `HarnessConfig` options apply inside a run. Both default to off.

- `allow_json_wrappers=True` permits surrounding prose outside a single object. Brackets, braces or double quotes in the surrounding text prevent extraction. The object still passes the original strict JSON and phase checks.
- `max_format_retries=1` allows the built-in Planner or Evaluator one correction request per invocation after malformed JSON or a response contract error. The correction adds a fixed validation hint and rebuilds the same phase context. It counts toward all run budgets. A second invalid reply raises `PhaseExecutionError`. Transport errors, Answer, handler execution and admission rejections do not trigger format retries. No previously executed handler is replayed.

Evaluator uses the question, history and visible evidence, including argument excerpts, outputs, status and application-defined quality indicators. The application supplies the quality rules. Python validates the response contract and admissibility of proposed calls. It does not independently verify the model’s business judgment.

## 6. Admission, budgets and duplicate semantics

Initial and additional proposals use the same `PythonReplanner.admit()` implementation. It resolves authorized capabilities, checks inspectable argument binding, rejects duplicate signatures, assigns IDs and applies the available step budget. Rejections are recorded with reasons such as `not_in_allowed_catalog`, `invalid_arguments`, `duplicate_step` or `step_budget`; rejected proposals never execute.

Deduplication uses the JSON encoding of `(kind, name, arguments)` with sorted object keys. Changing dictionary key order alone does not create a new step. A signature enters the seen set when admitted, and remains there for the run even if execution later fails or stop-on-failure leaves that admitted step unexecuted. Rejected candidates do not enter the seen set. A new `run()` starts a new set.

An identical read cannot be scheduled again as a separate freshness-refresh step within the same run. Runtime retry is a separate mechanism for the same admitted step. Neither deduplication nor the write gate provides cross-run idempotency or exactly-once effects.

The per-round limit applies to admitted steps in that batch. The total limit counts assigned/admitted steps across the run, not just completed calls. Rejected candidates do not consume these step counts, and retries consume attempts rather than new step IDs. Over-budget proposals are rejected rather than automatically queued for another round. Admission checks the budget before later candidate-specific checks, so a candidate may be reported as `step_budget` without further classification.

## 7. Runtime outcomes, retries and effects

Runtime is synchronous and sequential. The current `StepStatus` values are only `completed` and `failed`. An admitted step that is never invoked after a stop has no synthetic `skipped` outcome.

A `StepOutcome` contains `step_id`, `kind`, `name`, `status`, `attempts`, `duration_ms`, `output`, `error_type` and `arguments`. Admission copies nested arguments before execution. Each attempt receives a fresh copy. In-place edits by a handler cannot change retry inputs or the recorded arguments.

`completed` means the handler returned a finite JSON-compatible output. Evaluator must still review receipts such as `{"ok": false}` and `partial_success`. Exceptions and unserializable results produce failed outcomes. `StepOutcome` and lightweight events record the exception type. Full traces also include exception messages.

The following configuration shows the defaults.

```python
HarnessConfig(
    max_replans=3,
    max_steps_per_round=5,
    max_total_steps=15,
    stop_on_failure=False,
    max_llm_calls=None,
    max_total_tokens=None,
    max_duration_seconds=None,
    allow_json_wrappers=False,
    max_format_retries=0,
    retry=RetryPolicy(
        max_retries=1,
        retry_on=(TimeoutError, ConnectionError),
    ),
)
```

`max_replans` allows 0–20 additional rounds; per-round steps allow 1–100; total steps allow 1–1000; `max_retries` allows 0–10. Defaults permit the initial round plus up to three more rounds. `max_retries=1` means at most two attempts for a qualifying **declared read-only** handler. Other exceptions are not retried by default. The only automatic model retry is the optional JSON correction in section 5.

`HarnessConfig.retry` must be a `RetryPolicy`. Its `retry_on` must be a tuple of `Exception` subclasses. An empty tuple disables retries. Invalid configuration raises `ValueError` during construction.

**Side-effecting handlers are not automatically retried**, even when their exception matches `retry_on`. A write can occur before a handler raises, returns a failed business receipt or fails output serialization. Core does not roll it back, and later phase failure does not undo it. Multi-step and multi-file atomicity must not be inferred from a completed run.

With `stop_on_failure=False`, execution continues through the admitted batch and Evaluator can review failures. With `True`, the rest of that batch stops after the first failed outcome, but Evaluator still runs. If it judges the already-available evidence sufficient, that decision takes precedence over `execution_stopped`.

Optional limits are checked before starting more work. A positive integer sets the call or token cap. A finite positive number sets the duration in seconds. A new run gets fresh counters.

| Limit | Behavior |
| --- | --- |
| `max_duration_seconds` | Checks elapsed time before phases, model dispatch, steps and read retries. Expiry stops further work with `duration_budget_exhausted`. |
| `max_total_tokens` | Checks cumulative reported total tokens, including corrections. The reason is `token_budget_exhausted` when the limit is reached or `token_usage_unavailable` when usage is incomplete below the limit. |
| `max_llm_calls` | Each phase attempt, including a correction, consumes a slot. With one remaining slot after review, the engine skips proposed follow-up work and uses that slot for Answer. The reason is `llm_call_budget_exhausted`. |

Checks run in the order shown. A custom phase counts as one slot even when it supplies no call metadata. The host controls any internal calls in custom phases or capabilities. Token limits require complete usage, including from custom phases.

A call already in progress can exceed the time or token limit. The engine keeps returned results, including a final Answer, and prevents subsequent work once it detects exhaustion. Synchronous calls need their own client timeouts. A stopped run retains completed outcomes and metrics. When Answer cannot start, `answer == ""` and `sufficient == False`. Check receipts before retrying a write.

## 8. Stop reasons, results and phase failures

The engine checks the following conditions in order after each evaluation.

| Order | `stop_reason` | Condition |
| --- | --- | --- |
| 1 | `sufficient` | Evaluator judged the available evidence sufficient |
| 2 | `execution_stopped` | A step failed and stop-on-failure is enabled, with evidence still insufficient |
| 3 | `max_replans` | No additional execution rounds remain |
| 4 | `no_additional_steps` | Evaluator supplied no follow-up proposals |
| 5 | `step_budget_exhausted` | The total admitted-step budget is already exhausted |
| 6 | `duration_budget_exhausted`, `token_budget_exhausted`, `token_usage_unavailable` or `llm_call_budget_exhausted` | Apply the [run limits](#7-runtime-outcomes-retries-and-effects). If only one call slot remains, reserve it for Answer. |
| 7 | `no_executable_steps` | Admission rejects every follow-up proposal. |

Otherwise the admitted follow-up batch runs and evaluation repeats. This precedence means, for example, that an insufficient initial round with `max_replans=0` stops as `max_replans`, even if its evaluation proposes no extra steps. An empty or wholly rejected initial plan still reaches Evaluator; `no_executable_steps` specifically describes the follow-up-admission branch.

A separate budget check runs before Answer, even after a sufficient verdict. If a limit prevents Answer from starting, the budget reason becomes the final `stop_reason` and the answer is empty. A nonempty answer can accompany an insufficient verdict.

`RunResult` stores `run_id`, `answer`, `stop_reason`, `steps`, `evaluations`, `trace`, `execution_trace`, `usage`, `duration_ms` and `metrics`. The computed `sufficient` property is true exactly when `stop_reason == "sufficient"`. It does not certify the final answer. Serialization includes business data at all trace levels and omits this computed property.

A failure inside Planner, Evaluator or Answer is wrapped by the engine as `PhaseExecutionError`, preserving `phase`, `run_id`, partial `metrics` and any retained trace. Python exception chaining retains the original cause. Such a failure can prevent both Answer and a returned `RunResult`. Normal stop handling is not an exception fallback or rollback mechanism. Calling the prompt classes directly can expose their underlying `ContractError`; invalid constructor or run inputs can fail earlier.

## 9. History and bounded model context

The host supplies `history` on each run. The framework has no persistent chat store, automatic session restoration or implicit transfer of earlier `RunResult` evidence into the next run. A Domain can maintain independent application state and choose what history to send.

The default `CompactContextBuilder` uses these limits:

| Setting | Default | Scope |
| --- | ---: | --- |
| `max_history_messages` | 8 | Most recent user/assistant messages |
| `max_history_chars_per_message` | 1500 | Each selected message's content |
| `max_description_chars` | 400 | Each visible capability description |
| `max_chars_per_arguments` | 700 | Each admitted step's argument excerpt |
| `max_chars_per_result` | 2500 | Each completed step's output excerpt |
| `max_total_evidence_chars` | 12000 | Shared budget for argument and output excerpts |
| `max_prompt_chars` | `None` | Combined system and user content per call, including phase instructions, JSON, question and any correction hint |

Set each limit to a positive integer or leave the optional prompt cap unset. The first positional `ContextLimits` supplies defaults. A named phase override replaces the complete set of limits for that phase. Run this example from the checkout root.

```python
from examples.basic_demo import DemoModel, find_records, read_record, total
from tricall_harness import Agent, CompactContextBuilder, ContextLimits, HarnessConfig

context = CompactContextBuilder(
    planner=ContextLimits(max_prompt_chars=4000),
    evaluator=ContextLimits(max_prompt_chars=6000),
    answer=ContextLimits(max_prompt_chars=3000),
    summaries={("tool", "read_record"): lambda row: {"values": row["values"]}},
)
agent = Agent(
    model=DemoModel(), context=context, tools=[read_record], skills=[total],
    retrievers=[find_records], trace_level="minimal",
    config=HarnessConfig(max_llm_calls=6, max_duration_seconds=60,
                         allow_json_wrappers=True, max_format_retries=1),
)
result = agent.run("What is the sum for the record labeled sample?")
assert result.sufficient and result.steps[1].output["label"] == "sample"
```

A summary callback is a pure application function keyed by `(kind, name)`. It receives a deep copy of the completed output and returns a finite JSON-compatible value. The context marks this excerpt with `summarized=true`. A callback may run for each review, correction and answer. Failure interrupts that phase without sending raw output as a fallback. The host, custom phases and full traces still have the original outcomes.

Evidence selection works backward from recent steps and restores chronological order. The optional prompt cap further removes oldest history, shortens catalog descriptions and the last evaluation explanation, omits older completed results and trims excerpts as needed. The question, instructions, authorized capability identities, stop reason and failure metadata stay intact. If required content cannot fit, the phase raises a contract error before dispatch. These limits count characters. Provider chat templates, tokenization and output length are outside the character cap.

## 10. Trace, usage and trust boundaries

`Agent` and `TriCallHarness` accept the keyword `trace_level`. The default `full` keeps separate snapshots of mutable evidence, model data and errors. `standard` keeps operational metadata, `minimal` keeps a subset of events and `off` returns `trace=()` and `execution_trace=None` and skips export. Other values raise `ValueError`. File persistence requires `trace_exporter`.

The engine supplies `result.metrics` (`TraceSummary`) at every level. `result.report()` renders the metrics. `metrics.stages` groups five stages and `metrics.phases` includes each attempted semantic phase with a zero-based Evaluator round index. `metrics.estimate_cost(input_per_million=..., output_per_million=...)` returns `None` for incomplete usage. See [Observability](OBSERVABILITY.md) for timing, coverage, retention and failure contracts.

The built-in adapter accepts only non-negative integers for `prompt_tokens`, `completion_tokens` and `total_tokens`. A missing or invalid count contributes zero and sets `reported=False`. Valid counts remain available. Only full traces keep the provider response. Aggregation keeps known subtotals and reports incomplete coverage if any phase lacks complete usage. The engine does not estimate missing counts.

Each registry contains explicitly registered capabilities. Handlers run with host-process privileges. Treat user text, history, retrieved material and tool outputs as untrusted. The host controls identity, resource access and isolation. See [Security](../SECURITY.md) for guidance on handling sensitive inputs and traces.

## 11. Example contracts and verification evidence

The [Retail example](../examples/retail_inventory/README.md) uses frozen data, three read-only tools and a risk Skill. Its scripted cases exercise admission and execution with predetermined responses. The [evaluation runner](../examples/retail_inventory/evaluate.py) uses full in-memory traces to compare first-attempt and final evidence. With `--compare`, the runner also sends the first executed outcomes to a separate Answer call with no evaluations and `stop_reason="not_evaluated"`. This label exists only in the experiment. [Evaluation notes](../examples/retail_inventory/EVALUATION.md) distinguish scripted checks, model observations and answer review. No scoring rule changes execution.

The [Excel Agent v0.2](../examples/excel_agent/README.md) has five read tools and two write Skills. `--files` sets the host allowlist; `--allow-write` applies to the full interactive process and supplies both the write Scope and Core side-effect opt-in. Its versioned files, receipts and bounded history belong to the Domain session. Writes can partially succeed; earlier saves remain after later failures. Formula text can be saved, but arbitrary Excel formula caches are not recalculated by `openpyxl`. See its [evaluation notes](../examples/excel_agent/EVALUATION.md), including limits on formula correctness and evidence review.

See [verified environments](INSTALLATION.md#7-verified-environments-and-limits) for offline and packaging results. Scripted checks cannot measure model accuracy.
