# TriCall Harness — Architecture

## Positioning

**A boundary-based Harness philosophy** means that each AI and deterministic component has an explicit responsibility and an explicit contract. TriCall is not a rebranding of an entire Agent ecosystem and does not assume a specific vertical domain.

This repository is a new, independent implementation, not a copy of the SentimentX application.

## Components and boundary ownership

| Component | Implementation | Receives | Produces | Does NOT do |
| --- | --- | --- | --- | --- |
| Planner | LLM phase / injected adapter | Question, history, allowed catalog | `StepProposal[]` | Call tools, invent step IDs, answer |
| Plan Admission | Python | Proposals, Registry, scopes, budgets | `PlanStep[]` with Python IDs | Infer semantics |
| RuntimeLoop | Python | Approved `PlanStep[]` | `StepOutcome[]` | Make new LLM plans |
| Tool/Skill/Retrieval | User-registered Python functions | JSON kwargs | JSON-compatible result | Bypass Registry boundaries |
| Evaluator | LLM phase / injected adapter | Question, evidence, allowed catalog | `Evaluation` | Execute steps or author final answer |
| Replanner | Python | Evaluator `additional_steps` | Validated appended steps | Call another LLM |
| Answer | LLM phase / injected adapter | Question, executed evidence, stop reason | Text | Treat unexecuted actions as facts |
| Trace | Python | State transitions and timings | Structured event list | Log raw sensitive arguments/results by default |

The third LLM stage is **Answer**. Replanner is a Python validator, not another LLM stage.

## Execution semantics

```mermaid
flowchart TD
  U[Question & History] --> P[LLM Planner]
  P --> V[Python Plan Admission]
  V --> L[Python RuntimeLoop]
  L --> E[LLM Evaluator]
  E --> S{Sufficient evidence?}
  S -->|Yes| A[LLM Answer]
  S -->|No, with steps| R[Python Replanner]
  R -->|Valid new steps| L
  S -->|No executable steps / limit| A
  R -->|Rejected / exhausted| A
  A --> O[RunResult + Trace]
```

1. Visible Catalog is assembled from scope-authorized, developer-declared read-only capabilities.
2. Planner returns proposals containing `kind`, `name`, `arguments`, without `step_id`.
3. Admission checks exact allowed capability, input signature, duplicates and budgets, then assigns `step_0001`, `step_0002`, etc.
4. Runtime sequentially executes admitted steps and produces `completed` / `failed` outcomes.
5. Evaluator decides whether the evidence actually permits a response.
6. If insufficient, the Python Replanner admits only legal, new proposals; the Runtime executes the next round.
7. Once sufficient, exhausted or blocked, Answer receives the stop reason and only actually executed evidence.

`max_replans=3` means at most **three additional execution rounds**, hence up to four Evaluator calls (and six LLM calls total if Planner and Answer each call once). It does not impose a universal three-call limit. In early exit or custom phase adapters, actual model calls may differ.

## Context engineering in the starter

`CompactContextBuilder` deterministically shapes information before passing it to a model:

- Limits historical chat messages and content length, preserving role and truncation indicators.
- Projects only authorized capability descriptions into the Planner/Evaluator Catalog.
- Encodes evidence as JSON entries with step IDs, types, statuses and bounded result excerpts.
- Includes failures by error **type**, not raw exception text.
- Prioritizes recent evidence if the evidence budget is exhausted.

This is information selection and formatting, **not** LLM-based summarization. It does not decide which evidence is semantically relevant or optimize tokens using measured utility; those are future enhancements.

## Dependency direction

```text
Domain application / CLI / future web service
        ↓ injects concrete components
tricall_harness (no Django / Redis / Crypto / business imports)
        ↓ optional
Model API adapter / user Tool / user Skill / user Retriever
```

Both official example scripts use simulated tool data. The offline demo additionally avoids any LLM calls.

## Architectural non-goals for now

- Durable execution/checkpoints/restart recovery.
- Distributed workers or forced graph abstraction.
- Parallel execution and dependency DAG.
- Arbitrary code execution or unreviewed side-effecting tools.
- Full observability SaaS or evaluation platform.

The initial design favors readable, testable Python and clear module boundaries over premature abstraction.
