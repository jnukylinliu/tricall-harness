# Contributing

TriCall Harness is **a foundational design philosophy for general-purpose Agent Harnesses**, with a Python reference implementation. Contributions should clarify a real responsibility boundary, improve a demonstrated integration problem, or address a reproducible failure.

## Before changing code

Read [AGENTS.md](AGENTS.md), [Architecture](docs/ARCHITECTURE.md), [Contracts](docs/CONTRACTS.md) and the relevant source. Keep the reusable package separate from Domain data, algorithms, prompts and application permissions. Public package-root and adapter imports should remain compatible unless a contract change is explicit.

A Domain may implement sophisticated internal logic in a Tool or Skill. A failed business result is a reason to inspect evidence, descriptions, prompts and business code before changing the Harness.

Only register trusted handlers. Declare side effects accurately and document host authorization. Scope filtering and the write opt-in do not sandbox arbitrary code.

## Development and verification

Use Python 3.10 or newer and the same interpreter for installation and execution:

```bash
python -m pip install -e .
python -m pip install -r examples/excel_agent/requirements.txt
python -m unittest discover -s tests -v
python examples/basic_demo.py
```

The Excel requirements are needed for the complete current 125-test suite. They are Example dependencies; Core and Retail do not require them.

For behavior or contract changes, add focused regression coverage. For documentation-only changes, validate links, file names, API signatures and runnable examples. Packaging changes should also verify wheel resources and sdist contents using [Installation](docs/INSTALLATION.md).

A scripted model checks wiring and expected execution paths. Report real-model observations separately, including failures, environment, provider configuration without secrets, and the limits of the sample. Do not present fixed mock usage as measured API cost.

## Preparing a change for review

- Explain the concrete problem, the change and resulting behavior.
- State which commands were actually run and on which Python/OS; distinguish those results from historical user reports.
- Update affected READMEs, contracts, architecture, Example records and the unreleased changelog.
- Review Git changes before staging. Exclude `excel_workspace/`, environments, caches, build outputs, credentials, customer workbooks and unredacted production traces.
- Keep private SentimentX code, data, prompts and history outside this independent repository.

The current version is an early Alpha implementation. Normal commits do not require a version bump, a GitHub Release or a package-index upload. Follow the maintainer's requested scope for commits and publication.
