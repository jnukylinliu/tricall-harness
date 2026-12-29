# Contributing

TriCall is a design for general-purpose agent harnesses with a Python reference implementation. Start with a reproducible problem or a concrete application need. To try the public API without changing Core, follow the [independent application guide](docs/EXTERNAL_TESTING.md).

## Before changing code

Read [AGENTS.md](AGENTS.md), [Architecture](docs/ARCHITECTURE.md), [Contracts](docs/CONTRACTS.md) and the relevant source. Keep the reusable package separate from Domain data, algorithms, prompts and application permissions. Public package-root and adapter imports should remain compatible unless a contract change is explicit.

A Domain may implement sophisticated internal logic in a Tool or Skill. A failed business result is a reason to inspect evidence, descriptions, prompts and business code before changing the Harness.

Only register trusted handlers. Declare side effects accurately and document host authorization. Scope filtering and the write opt-in do not sandbox arbitrary code.

## Development and verification

Use Python 3.10 or newer and the same interpreter for installation and execution.

```bash
python -m pip install -e .
python -m pip install -r examples/excel_agent/requirements.txt
python -m unittest discover -s tests -v
python examples/basic_demo.py
```

The full suite needs the Excel dependencies. Core and the scripted Retail tests use the standard library. Local model evaluations have [separate requirements](examples/retail_inventory/README.md#compare-one-call-routing-and-final-execution).

For behavior or contract changes, add focused regression coverage. For documentation-only changes, validate links, file names, API signatures and runnable examples. Packaging changes should also verify wheel resources and sdist contents using [Installation](docs/INSTALLATION.md).

A scripted model checks wiring and expected execution paths. Report real-model observations separately, including failures, environment, provider configuration without secrets, and the limits of the sample. Do not present fixed mock usage as measured API cost.

## Preparing a change for review

- Explain the concrete problem, the change and resulting behavior.
- State which commands were actually run and on which Python/OS; distinguish those results from historical user reports.
- Update affected READMEs, contracts, architecture, Example records and the unreleased changelog.
- Check `git status --short`, `git diff` and `git diff --cached`. Include new example files imported by tests and any runtime resources they require. Exclude `excel_workspace/`, `trace_logs/`, model weights, virtual environments, caches, builds, credentials and private workbooks.
- Keep private SentimentX code, data, prompts and history outside this independent repository.

The package is in early alpha. Maintainers decide separately when to publish a build or tag a release.

中文入口　[项目说明](README.zh-CN.md) · [独立接入测试](docs/EXTERNAL_TESTING.zh-CN.md)
