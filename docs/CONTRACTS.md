# TriCall Harness — Contracts and Safety Boundaries

**A foundational design philosophy for general-purpose Agent Harnesses.**

> This document specifies the current Python implementation, reviewed on 2026-11-04. The general design philosophy is described in [Architecture](ARCHITECTURE.md); it does not imply that every possible Harness capability is implemented here.

## 1. Public interfaces and module locations

Applications should prefer package-root imports and the adapter exports:

```python
from tricall_harness import (
    TriCallHarness, CapabilityRegistry,
    PromptPlanner, PromptEvaluator, PromptAnswerer,
    ChatMessage, CompactContextBuilder, ContextLimits,
    HarnessConfig, RetryPolicy,
)
from tricall_harness.adapters import ModelCompletion, OpenAICompatibleChatModel
```

| Concern | Current implementation |
| --- | --- |
| Orchestration | [`src/tricall_harness/engine.py`](../src/tricall_harness/engine.py) |
| Values and phase/model ports | [`core/models.py`](../src/tricall_harness/core/models.py), [`core/ports.py`](../src/tricall_harness/core/ports.py) |
| Context, Trace, errors and JSON parsing | `src/tricall_harness/core/` |
| Default Planner / Evaluator / Answerer | `planner/llm_planner.py`, `evaluator/llm_evaluator.py`, `answer/llm_answerer.py` |
| Admission and policies | [`control/admission.py`](../src/tricall_harness/control/admission.py), [`control/policies.py`](../src/tricall_harness/control/policies.py) |
| Runtime and Registry | [`runtime/executor.py`](../src/tricall_harness/runtime/executor.py), [`capabilities/registry.py`](../src/tricall_harness/capabilities/registry.py) |
| Framework prompts | `prompts/planner.md`, `prompts/evaluator.md`, `prompts/answer.md` |
| Optional model adapter | `adapters/openai_compatible.py` |

`engine.py` remains at the package root. `core/` is only the shared-infrastructure subpackage; it is not a replacement name or location for the whole framework. Historical internal module paths are not promised compatibility interfaces.

## 2. Phase ports, prompts and model adapter

The three replaceable phase ports are:

| Phase | Method | Declared result |
| --- | --- | --- |
| Planner | `plan(request, catalog)` | `Sequence[StepProposal]` or `PhaseResponse[Sequence[StepProposal]]` |
| Evaluator | `evaluate(request, outcomes, catalog, round_index)` | `Evaluation` or `PhaseResponse[Evaluation]` |
| Answerer | `answer(request, outcomes, evaluations, stop_reason)` | `str` or `PhaseResponse[str]` |

The current engine accepts a Planner value that is concretely a `list` or `tuple` of `StepProposal`; a custom iterable or generator does not pass that runtime check despite the broader protocol annotation. Evaluator must return an `Evaluation`, Answerer a string, and a supplied `PhaseResponse.usage` must be `TokenUsage`. Empty answer text is not rejected by that type check.

`ChatModel.complete(messages, *, json_object=False)` returns `ModelCompletion(text, usage)`. The default Planner and Evaluator request JSON-object mode; Answerer requests text. JSON-object support depends on the provider. Custom phases can implement the ports without calling a model.

All three default phase constructors have the following signature shape:

```text
PromptPlanner(model, context=None, *, domain_prompt=None)
PromptEvaluator(model, context=None, *, domain_prompt=None)
PromptAnswerer(model, context=None, *, domain_prompt=None)
```

`domain_prompt` is implemented and keyword-only. The old second positional `context` argument remains compatible; passing Domain text in that position does not invoke the Domain prompt interface. For example, given an application-supplied `model`:

```python
context = CompactContextBuilder(ContextLimits())
planner = PromptPlanner(model, context, domain_prompt="Use the registered Domain capabilities.")
evaluator = PromptEvaluator(model, context, domain_prompt="Review the Domain quality indicators.")
answerer = PromptAnswerer(model, context, domain_prompt="Explain the evidence and its limitations.")
```

The text accepts `str` or `None`; other types raise `TypeError` during construction. `None`, empty text and whitespace-only text use only the framework prompt. Nonempty text is appended after the packaged framework instructions, followed by a statement preserving the framework role, response contract, authorized Catalog and Python controls. It is trusted application-developer configuration, not an authorization value supplied by model output.

[`load_prompt()`](../src/tricall_harness/prompts/__init__.py) reads UTF-8 resources with `importlib.resources`. [`pyproject.toml`](../pyproject.toml) includes `prompts/*.md` and `py.typed` in package data. Resource loading works from a normal installed wheel and does not require the application to run inside this repository.

## 3. Run inputs, Scope and side-effect gates

The public run signature is:

```text
run(question, *, history=(), allowed_scopes=(), allow_side_effects=False) -> RunResult
```

`question` must be nonempty text. `history` contains `ChatMessage` objects whose roles are `user` or `assistant` and whose content is text. A plain string is not accepted for `allowed_scopes`; supply an iterable of nonempty scope-name strings. `allow_side_effects` must be a Python boolean. Invalid run inputs can raise before execution begins.

Capability eligibility is the intersection of two rules:

| Rule | Meaning |
| --- | --- |
| Scope | `public` is implicitly visible in every run; another scope must be in `allowed_scopes` |
| Side effects | `read_only=True` is eligible under the Scope rule; `read_only=False` additionally requires `allow_side_effects=True` |

`public` names a local visibility scope. It does not publish a handler on the Internet, identify a caller or bypass the side-effect gate. Passing `allowed_scopes=()` does not remove public capabilities. Passing a write scope without the boolean opt-in cannot enable a write, and setting the boolean cannot enable a non-public scope that was not allowed.

The policy is checked in three places: `CapabilityRegistry.catalog()` filters what is exposed; `PythonReplanner.admit()` resolves every proposal before admission; `RuntimeExecutor.execute()` resolves it again immediately before invocation. An execution-time resolution failure produces a failed `StepOutcome` with `error_type="NotAuthorized"` and zero attempts.

The host owns any user-consent workflow and resource authorization. A prompt, Tool output or Evaluator response cannot turn the run switch on or add scopes. `read_only` is a trusted developer declaration; these gates do not detect a misdeclared handler's effects or sandbox its Python code.

## 4. Proposals, admitted steps and Registry entries

An example model-authored proposal, assuming the application registered `get_record`, is:

```json
{"kind":"tool","name":"get_record","arguments":{"id":"abc"}}
```

After Python admission, the engine assigns the ID:

```text
PlanStep(step_id="step_0001", kind="tool", name="get_record", arguments={"id":"abc"})
```

`StepKind` is `tool`, `skill` or `retrieval`. Names start with an ASCII letter, contain only letters, digits, `_`, `.` or `-`, and have a maximum length of 128 characters. Matching is exact by `(kind, name)`. Duplicate registration of that pair raises `ContractError`.

A `StepProposal` validates its kind, name and arguments. Arguments must be a dictionary with string keys and values serializable by `json.dumps(..., allow_nan=False)`; non-finite values are rejected. Admission checks `inspect.signature(handler).bind(**arguments)` when a signature is available. This verifies argument binding, not Python type annotations, business validity or a complete per-capability input JSON Schema. Some C-extension functions expose no inspectable signature.

The model never supplies a trusted step ID. A Skill may encapsulate a complex professional workflow while still being a single registered handler. The engine does not generate unregistered functions, infer hidden dependencies or expand the Skill into a DAG.

## 5. Default Planner and Evaluator JSON contracts

Planner returns an object containing only `steps`:

```json
{
  "steps": [
    {"kind":"tool","name":"get_record","arguments":{"id":"abc"}}
  ]
}
```

`steps` must be an array; an empty array is permitted. Each item contains exactly `kind`, `name` and `arguments`, with no model-supplied `step_id` or extra fields.

Evaluator returns an object containing exactly `sufficient`, `reason` and `additional_steps`:

```json
{
  "sufficient": false,
  "reason": "The identifier exists, but required details were not returned.",
  "additional_steps": [
    {"kind":"tool","name":"get_details","arguments":{"id":"abc"}}
  ]
}
```

`sufficient` must be a JSON boolean, `reason` a string, and `additional_steps` an array with the same proposal contract. `sufficient=true` requires an empty additional array. An insufficient evaluation may also return no additional steps. In Python, `Evaluation.additional_steps` is a tuple of `StepProposal` objects.

The shared parser requires an object root and the phase-specific key sets. It can strip an enclosing Markdown code fence before parsing; this does not relax the payload shape. Malformed phase content or invalid typed values raise contract errors. A structurally valid proposal naming an unavailable capability instead reaches admission and is rejected there.

Evaluator reviews the actual request/history and executed evidence, including argument excerpts, outputs, statuses and Domain quality indicators. The Domain supplies algorithms, thresholds and interpretation standards. Evaluator may request essential new authorized steps in response to execution feedback; this is broader than correcting Planner omissions. Its judgment can be wrong. There is no automatic Python business veto or generic professional-rule layer that changes a well-formed `sufficient` assessment.

## 6. Admission, budgets and duplicate semantics

Initial and additional proposals use the same `PythonReplanner.admit()` implementation. It resolves authorized capabilities, checks inspectable argument binding, rejects duplicate signatures, assigns IDs and applies the available step budget. Rejections are recorded with reasons such as `not_in_allowed_catalog`, `invalid_arguments`, `duplicate_step` or `step_budget`; rejected proposals never execute.

Deduplication uses the JSON encoding of `(kind, name, arguments)` with sorted object keys. Changing dictionary key order alone does not create a new step. A signature enters the seen set when admitted, and remains there for the run even if execution later fails or stop-on-failure leaves that admitted step unexecuted. Rejected candidates do not enter the seen set. A new `run()` starts a new set.

An identical read cannot be scheduled again as a separate freshness-refresh step within the same run. Runtime retry is a separate mechanism for the same admitted step. Neither deduplication nor the write gate provides cross-run idempotency or exactly-once effects.

The per-round limit applies to admitted steps in that batch. The total limit counts assigned/admitted steps across the run, not just completed calls. Rejected candidates do not consume these step counts, and retries consume attempts rather than new step IDs. Over-budget proposals are rejected rather than automatically queued for another round. Admission checks the budget before later candidate-specific checks, so a candidate may be reported as `step_budget` without further classification.

## 7. Runtime outcomes, retries and effects

Runtime is synchronous and sequential. The current `StepStatus` values are only `completed` and `failed`. An admitted step that is never invoked after a stop has no synthetic `skipped` outcome.

A `StepOutcome` contains `step_id`, `kind`, `name`, `status`, `attempts`, `duration_ms`, `output`, `error_type` and `arguments`. Runtime copies the admitted argument dictionary into the outcome; this is a shallow copy, not a durable deep snapshot of mutable nested objects. The field was appended with a default empty dictionary to preserve earlier positional constructions of `StepOutcome`.

`completed` means the handler returned and its output passed finite JSON serialization. It does not mean the business action succeeded. A handler returning `{"ok": false}` or a Domain `partial_success` receipt still produces `status="completed"`; Evaluator must interpret that result. A handler exception or nonserializable result produces a failed outcome. Built-in evidence and Trace expose its error class name rather than the raw exception message.

Current policy defaults are:

```python
HarnessConfig(
    max_replans=3,
    max_steps_per_round=5,
    max_total_steps=15,
    stop_on_failure=False,
    retry=RetryPolicy(
        max_retries=1,
        retry_on=(TimeoutError, ConnectionError),
    ),
)
```

`max_replans` allows 0–20 additional rounds; per-round steps allow 1–100; total steps allow 1–1000; `max_retries` allows 0–10. Defaults permit the initial round plus up to three more rounds. `max_retries=1` means at most two attempts for a qualifying **declared read-only** handler. Other exceptions are not retried by default. The engine does not automatically retry failed LLM phases.

**Side-effecting handlers are not automatically retried**, even when their exception matches `retry_on`. A write can occur before a handler raises, returns a failed business receipt or fails output serialization. Core does not roll it back, and later phase failure does not undo it. Multi-step and multi-file atomicity must not be inferred from a completed run.

With `stop_on_failure=False`, execution continues through the admitted batch and Evaluator can review failures. With `True`, the rest of that batch stops after the first failed outcome, but Evaluator still runs. If it judges the already-available evidence sufficient, that decision takes precedence over `execution_stopped`.

The framework cannot forcibly interrupt arbitrary synchronous handlers. The optional model adapter's HTTP timeout applies to its own request, not to every Tool or the whole run. Domain I/O requires the timeout and recovery behavior of its own client or execution boundary.

## 8. Stop reasons, results and phase failures

After each evaluation, the current engine checks conditions in this order:

| Order | `stop_reason` | Condition |
| --- | --- | --- |
| 1 | `sufficient` | Evaluator judged the available evidence sufficient |
| 2 | `execution_stopped` | A step failed and stop-on-failure is enabled, with evidence still insufficient |
| 3 | `max_replans` | No additional execution rounds remain |
| 4 | `no_additional_steps` | Evaluator supplied no follow-up proposals |
| 5 | `step_budget_exhausted` | The total admitted-step budget is already exhausted |
| 6 | `no_executable_steps` | Admission of the proposed follow-up batch yields no steps |

Otherwise the admitted follow-up batch runs and evaluation repeats. This precedence means, for example, that an insufficient initial round with `max_replans=0` stops as `max_replans`, even if its evaluation proposes no extra steps. An empty or wholly rejected initial plan still reaches Evaluator; `no_executable_steps` specifically describes the follow-up-admission branch.

Normal stops proceed to Answer, which should disclose incomplete evidence when appropriate. A nonempty answer is not a success criterion.

`RunResult` stores `run_id`, `answer`, `stop_reason`, `steps`, `evaluations`, `trace`, `usage` and `duration_ms`. Its **property** `sufficient` is exactly `stop_reason == "sufficient"`; it is not an all-steps-success check or proof of business correctness. `to_dict()` uses dataclass serialization and does not automatically include that computed property. It does include actual handler arguments and outputs.

A failure inside Planner, Evaluator or Answer is wrapped by the engine as `PhaseExecutionError`, preserving `phase`, `run_id` and partial Trace; Python exception chaining retains the original cause. Such a failure can prevent both Answer and a returned `RunResult`. Normal stop handling is not an exception fallback or rollback mechanism. Calling the prompt classes directly can expose their underlying `ContractError`; invalid constructor or run inputs can fail earlier.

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

All limit values must be positive integers. Evidence selection works backward from recent steps and then restores chronological order. Completed steps may be omitted once the shared excerpt budget is exhausted; failure metadata remains present. Argument and output truncation flags and omission counts expose these limits.

These are deterministic character limits, not semantic ranking, LLM summarization or token budgets. They do not bound the entire prompt: metadata, the current question, Domain instructions and other phase text are outside the shared evidence-excerpt budget. The default Catalog rendering contains kind, name and description with truncation metadata; it does not embed handler code or a full input schema. Custom phases receive the typed values through their ports and can choose another context policy.

## 10. Trace, usage and trust boundaries

Built-in Trace events cover runs, rounds, phases, admission, execution, retries, stopping and completion. They record safe operational metadata and timings while omitting raw questions, arguments, result bodies and exception messages by default. The Trace recorder is not a general redactor for arbitrary metadata an application might choose to add.

`RunResult.to_dict()` has a different purpose: it includes real inputs and outputs. Domain receipts, evaluation reasons and answers may also contain application information. Applications should decide where these complete results may be shown or logged rather than treating them as the minimal default Trace.

Usage aggregates `TokenUsage` supplied by phase responses. Missing usage contributes zero; the engine does not estimate unreported tokens. A scripted model's supplied usage is test data, not an observed provider cost.

Registry is explicit and per instance. Handlers run with host-process privileges; Scope and side-effect gating do not implement user authentication, filesystem isolation, an approval UI or transactions. User text, history, retrieved material and Tool outputs can contain adversarial instructions. Framework prompts mark them as untrusted data, but wording alone cannot guarantee resistance to prompt injection. Keep private credentials, proprietary Domain code and sensitive datasets out of public examples.

## 11. Example contracts and verification evidence

The [Retail example](../examples/retail_inventory/README.md) provides fictional, frozen data through three read-only tools and one risk Skill. Its scripted cases exercise actual admission and execution with predetermined model responses. They validate integration, not real-model semantic performance; [evaluation notes](../examples/retail_inventory/EVALUATION.md) distinguish those observations.

The [Excel Agent v0.2](../examples/excel_agent/README.md) has five read tools and two write Skills. `--files` sets the host allowlist; `--allow-write` applies to the full interactive process and supplies both the write Scope and Core side-effect opt-in. Its versioned files, receipts and bounded history belong to the Domain session. Writes can partially succeed; earlier saves remain after later failures. Formula text can be saved, but arbitrary Excel formula caches are not recalculated by `openpyxl`. See its [evaluation notes](../examples/excel_agent/EVALUATION.md), including limits on formula correctness and evidence review.

On **2026-11-04**, the final source-distribution acceptance ran all **125 tests on Linux/Python 3.12.14**, with zero skips. The final normal wheel installation also passed the independent Retail verifier and `replan` CLI outside the repository. Separate maintainer-reported evidence consists of a complete historical Windows 125-test log whose interpreter version has not been verified, and a **2026-11-04 Windows/Python 3.10.9** ordinary-wheel plus external-Retail verifier/CLI pass. The latter is not evidence that all 125 tests ran on Python 3.10.9. These are the packaging-acceptance results preceding this documentation-only revision; no new full-suite run is implied by the prose update.

These checks do not establish universal provider support, general task accuracy or transactional/security guarantees. The declared Python `>=3.10` range is not itself a test matrix. See [Installation and independent integration](INSTALLATION.md) for reproduction steps and artifact provenance, [Architecture](ARCHITECTURE.md) for the responsibility boundaries, and [Roadmap](ROADMAP.md) for planned work.
