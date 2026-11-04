# TriCall Harness — Development Roadmap

> Baseline: 2026-11-04. Checked items describe implemented work or specifically identified observations. Unchecked items are proposed next work, not release commitments.

## Objective

**A foundational design philosophy for general-purpose Agent Harnesses.**

The reference implementation provides reusable semantic roles and deterministic control, so application developers can concentrate on Domain capabilities, data, professional rules and permissions. Domain complexity can grow inside clear capability interfaces without requiring every application to redesign its Harness.

## A. Implemented foundation

- [x] Modular, standard-library-only Core with public APIs and packaged framework prompts.
- [x] Planner semantic proposals; Python admission, trusted IDs, budgets and sequential execution; Evaluator review and optional supplemental proposals; grounded Answer.
- [x] Domain Prompt injection in all three default phase classes, preserving the optional positional context argument.
- [x] Bounded history and actual admitted arguments/output evidence, including `StepOutcome.arguments`.
- [x] Explicit side-effect opt-in with scope filtering at Catalog, Admission and Runtime; non-read-only calls are not automatically retried.
- [x] Retail Inventory v1 with fixed synthetic data, reviewed cases, professional calculation Skill and scripted/live entry points.
- [x] Excel Agent v0.2 with English free-form tasks, process-local interaction, selected-file permissions and versioned outputs.
- [x] Existing Core and Example suite totaling 125 tests.
- [x] `MANIFEST.in` includes Examples and fixtures needed to run the tests from a source distribution.
- [x] Installation and independent-app instructions in [Installation](INSTALLATION.md), with source and wheel usage distinguished.

## B. Observed validation

| Observation | Scope |
| --- | --- |
| Earlier user-reported Windows full run | 125 tests passed; interpreter version not established by that record |
| Linux / Python 3.12.14 | sdist → wheel, ordinary installation, 125 tests from repaired sdist, independent Retail |
| Windows / Python 3.10.9 | ordinary wheel install, packaged resources/public API checks, independent Retail scripted replan and CLI |
| Retail historical live runs | Several lookup/risk/stale/missing/compound/out-of-domain cases; the observed live replan case completed without a supplemental round |
| Excel historical live runs | Batch reports, edits, formulas and process-local multi-turn work; some genuine supplemental execution observed |

Scripted cases measure execution wiring. Small live samples do not establish general accuracy, comparative superiority or production readiness. The Windows 3.10.9 record is not a full 125-test result.

Retain the known Excel free-form formula failure and Evaluator false-sufficiency observation. A later fresh-session repeat succeeded without Prompt changes; it does not erase the failure. Further Excel Prompt tuning and a Core business-quality veto are outside the current agreed work.

## C. Immediate priority: a reviewable Alpha baseline

- [x] Validate ordinary installation and a Domain application outside the repository.
- [x] Reconcile root, architecture, contract and Example documentation with the implemented interfaces.
- [ ] Review the exact Git diff and commit scope; runtime workspaces and private data must remain excluded.
- [ ] Check the actual CI workflow against the full Example dependencies and intended Python matrix. Local results do not establish a CI pass.
- [ ] Modernize deprecated license metadata/build-backend constraints as a focused packaging change; the existing configuration currently builds.
- [ ] Choose a release/version and distribution process when explicitly preparing a release. Current `0.1.0a1` metadata does not imply publication.
- [ ] Gather feedback from an additional developer following only the package and documentation.

## D. Reliability and evaluation after concrete workloads

- [ ] Expand reviewed semantic evaluation cases and record capability selection, parameter errors, evidence coverage, false sufficiency and unsupported answers.
- [ ] Measure provider-reported usage and actual latency separately from scripted fixture values.
- [ ] Compare with clearly scoped routing baselines where useful; do not equate every retrieval system with non-semantic routing.
- [ ] Improve failure/timeout boundaries where real integrations expose a gap; synchronous handler cancellation remains limited.
- [ ] Consider explicit refresh semantics for repeated same-argument reads; current within-run deduplication prevents treating an exact duplicate as a fresh step.
- [ ] Consider richer capability input schemas or context selection only when they solve a demonstrated integration problem.

Preserve Domain ownership of professional standards. No mandatory cross-domain business validator is planned for the current baseline.

## E. Deferred capabilities

A simple-question fast path is not implemented or part of the current work: retain the three roles. Durable recovery, DAGs, multi-agent orchestration, asynchronous or parallel execution, distributed workers and hosted observability remain deferred unless a concrete application justifies them.

Registered side effects already exist behind host authorization. Arbitrary account actions, automatic Skill invention, cross-file transactions and general rollback require their own explicit design; the write flag does not provide them.

See [Architecture](ARCHITECTURE.md), [Contracts](CONTRACTS.md) and [Contributing](../CONTRIBUTING.md) before proposing implementation changes.
