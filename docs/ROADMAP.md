# TriCall Harness — Roadmap

TriCall gives application developers a reusable loop for planning, controlled execution and evidence review. The Python package is an early alpha. Items under consideration have no scheduled release date.

## Implemented

| Area | Available now |
| --- | --- |
| Application setup | [Single-file template](../examples/basic_demo.py), application prompts, public read-only functions, explicit registries and replaceable phases |
| Execution | Catalog filtering, Python admission, sequential handlers, bounded retries, follow-up proposals, scope checks and write opt-in |
| Model inputs | Packaged prompts, bounded history and evidence, phase-specific limits, application summaries and optional JSON correction |
| Instrumentation | [Stage and round metrics](OBSERVABILITY.md), token coverage, cost estimates, trace levels and optional JSON export |
| Examples | [Retail](../examples/retail_inventory/README.md) with synthetic data and local model evaluation, and [Excel](../examples/excel_agent/README.md) with selected workbooks, versioned writes and interactive tasks |
| Distribution | [Wheel and sdist checks](INSTALLATION.md#7-verified-environments-and-limits), packaged prompt resources and offline regression tests |

The [Retail study](../examples/retail_inventory/EVALUATION.md) compared initial evidence, an answer using that evidence alone and the full workflow. It also recorded a separate prompt retest. The [Excel study](../examples/excel_agent/EVALUATION.md) includes a formula error that passed review and a later successful retest.

## Next evaluations

1. **Answer completeness.** Hold executed evidence fixed and compare how different context layouts affect missing items, incorrect identifiers and unsupported claims. Inspect truncation warnings alongside the generated text.
2. **When follow-ups help.** Use new cases that were not used to tune prompts. Include direct lookups, tasks with unknown intermediate inputs and cases where no further call can help. Compare a two-call workflow, TriCall and a bounded tool loop with the same model, capabilities and limits. Record actual calls, unnecessary work, answer quality, tokens and latency.
3. **Independent adoption.** Ask a developer to follow the [integration guide](EXTERNAL_TESTING.md) with a new application. Record where setup or capability registration required reading the framework source.

## Preparing an alpha release

- Review the planned Git diff, including example resources. Exclude credentials, private workbooks, model weights and traces.
- Check the tested revision against the Python 3.10–3.13 matrix in `.github/workflows/ci.yml`. A configured job alone provides no evidence of a successful run.
- Update the deprecated license metadata and build-backend requirements together, then check both distribution formats.
- Choose versioning and publication steps when preparing a release. The existing `0.1.0a1` package metadata does not identify a published build.

## Deferred

Keep all three roles and application-owned quality rules. Input schemas, refresh semantics for repeated reads, richer context selection, execution timeouts and concurrency need a concrete application case and regression tests.

Simple-question shortcuts, durable recovery, DAGs, multi-agent orchestration, distributed workers and hosted observability remain deferred. Applications handle user identity, approvals, transactions and recovery from partial writes. See [Architecture](ARCHITECTURE.md) and [Contracts](CONTRACTS.md) for current behavior.
