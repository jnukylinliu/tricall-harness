# Installation and independent Domain integration

This guide covers the current `0.1.0a1` Python package. Use Python 3.10 or newer. The commands install a local checkout or a local wheel; no package-index publication is assumed.

## 1. Choose the installation purpose

| Purpose | Installation | Source of imported Core |
| --- | --- | --- |
| Develop this repository | `python -m pip install -e .` | Editable source checkout |
| Use TriCall in another application | Install a built `.whl` | The application's Python environment |
| Reproduce the full test suite | Install Core and Excel Example dependencies | Check the selected interpreter and imported module path |

The Core declares no third-party runtime dependencies. Retail uses the standard library. Excel has its own [requirements](../examples/excel_agent/requirements.txt).

## 2. Develop and test the checkout

From the repository root, in the Python environment chosen for development:

```bash
python -m pip install -e .
python -m pip install -r examples/excel_agent/requirements.txt
python -m unittest discover -s tests -v
python examples/basic_demo.py
```

The complete current suite contains 125 tests. Install the Excel requirements before running it; do not assume every missing optional dependency will simply skip its tests.

To check which environment is running:

```bash
python -c "import sys, tricall_harness; print(sys.executable); print(tricall_harness.__file__)"
```

An editable installation intentionally references the development source. Ordinary installation must be checked separately before relying on a distribution package.

## 3. Build the distribution

Use the repository's actual README, LICENSE, pyproject.toml and MANIFEST.in together with its source:

```bash
python -m pip install build
python -m build
```

The default build first produces a source distribution and then builds a wheel from that source distribution. At the current version, the output files are:

- `dist/tricall_harness-0.1.0a1.tar.gz`
- `dist/tricall_harness-0.1.0a1-py3-none-any.whl`

Building can require network access to obtain build dependencies. Installing the completed Core wheel below uses only that local file.

[pyproject.toml](../pyproject.toml) discovers packages under `src` and includes `py.typed` plus the three framework Prompt files. [MANIFEST.in](../MANIFEST.in) includes Examples, their Markdown/text/workbook fixtures, tests and docs in the source distribution. Examples remain outside the Core wheel.

The source-distribution inclusion matters: the current tests import both Example packages. A source archive containing only the tests cannot reproduce the full suite.

The existing build configuration works but produces deprecation warnings for its older license metadata syntax. A future metadata change should update the backend constraints and license fields together; this guide does not silently change them.

## 4. Run Retail from a separate Windows application

Start from the source repository root. This creates a consumer application under your user profile. Choose another new application directory if that name is already used for unrelated work.

```powershell
$appRoot = Join-Path $env:USERPROFILE "tricall-retail-demo"
New-Item -ItemType Directory -Path "$appRoot\retail_agent" -Force | Out-Null
Copy-Item -Path ".\examples\retail_inventory\*.py" -Destination "$appRoot\retail_agent"
Copy-Item -LiteralPath ".\dist\tricall_harness-0.1.0a1-py3-none-any.whl" -Destination $appRoot
Set-Location $appRoot
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --no-index --no-deps --force-reinstall .\tricall_harness-0.1.0a1-py3-none-any.whl
.\.venv\Scripts\python.exe -c "import tricall_harness; from importlib.metadata import version; print(tricall_harness.__file__); print(version('tricall-harness'))"
.\.venv\Scripts\python.exe -m retail_agent.run --mode scripted --case replan --details
```

The imported module should be inside this new environment's `Lib\site-packages\tricall_harness` directory. All commands use its explicit `python.exe`, so activation is unnecessary. For an executable path containing spaces, PowerShell uses `& "path\python.exe" arguments`.

Only the five Retail Python modules are copied into `retail_agent`. They already use relative imports, so no application code or import-path modifications are required. Core is obtained from the wheel.

On Linux/macOS, create a separate application folder and virtual environment in the same way, copy those Domain files, and use the environment's `bin/python` for installation and execution.

### Check the installed resources

In the separate Windows application:

```powershell
.\.venv\Scripts\python.exe -c "from importlib import resources; from tricall_harness.prompts import load_prompt; print(resources.files('tricall_harness').joinpath('py.typed').is_file()); print({p: len(load_prompt(p)) for p in ('planner', 'evaluator', 'answer')})"
```

For the verified snapshot, the type marker exists and the stripped Prompt lengths are planner 507, evaluator 1186 and answer 495 characters. Later intentional Prompt changes may change those lengths; resource availability and the content contract are the relevant checks.

### Interpret the scripted result

The existing replan fixture produces two completed steps: `get_stock_snapshot`, followed by `assess_stockout_risk`. Evaluator first reports insufficient evidence and then sufficient evidence after the supplementary Skill. The model-phase order is Planner, Evaluator, Evaluator, Answer, ending with `stop_reason="sufficient"`.

Replies and Token Usage in this fixture are predetermined. They establish installation and execution wiring, not real-model reasoning quality or provider latency.

The portable verification script supplied with the separate installation-acceptance artifact additionally checks public APIs and installed module locations. That artifact's `verify_install.py` is not a required Core module or a claimed root-repository file.

## 5. Reproduce all tests from the source distribution

The source distribution now includes the necessary Example fixtures. Use an environment with the built wheel installed, then install the Excel requirements and run the tests from the extracted source-distribution root:

```bash
python -m pip install -r examples/excel_agent/requirements.txt
python -c "import tricall_harness; print(tricall_harness.__file__)"
python -m unittest discover -s tests -v
```

For a distribution-install check, the printed Core path should be the environment's installed `site-packages`, rather than an editable checkout. Source archives use the `src` layout; avoid adding that source directory to `PYTHONPATH` during this check.

## 6. Integrate a different Domain

The [Retail composition function](../examples/retail_inventory/run.py) shows the complete current public-API setup. An application supplies:

1. A Registry of trusted handlers and useful capability descriptions.
2. Domain prompts for Planner, Evaluator and Answerer.
3. A model satisfying the ChatModel interface.
4. Host-owned history, configuration and permission decisions.

The [Excel application](../examples/excel_agent/app.py) additionally demonstrates a shared WorkbookSession, history between turns, and explicit write authorization. Its file restrictions, version receipts and formula behavior belong to that Domain.

Use `read_only=False` for write capabilities. A dedicated non-public scope must be allowed at run time, and `allow_side_effects=True` must also be set. These are execution gates; implement the application's actual identity, resource permissions and failure recovery separately.

## 7. Verified environments and limits

| Evidence | Result |
| --- | --- |
| Earlier user-reported Windows full suite | 125 tests passed; interpreter not established by that record |
| Linux / Python 3.12.14 installation acceptance | Default sdist-to-wheel build, ordinary install, all 125 tests from repaired sdist, and independent Retail passed |
| Windows / Python 3.10.9 installation acceptance | Ordinary wheel install; 25 loaded Core modules and 25 public APIs checked; three Prompts, type marker, independent Retail verification and CLI passed |

The Windows 3.10.9 record does not include a complete 125-test run. Other declared Python versions still need their own evidence. No real-model calls were made by these installation checks.

Historical live-model observations and known failures are recorded in [Retail evaluation](../examples/retail_inventory/EVALUATION.md) and [Excel evaluation](../examples/excel_agent/EVALUATION.md). A passing scripted installation does not remove the recorded Excel formula/Evaluator failure or establish production readiness.
