# Installation and independent Domain integration

Use Python 3.10 or newer. The examples below build and install version `0.1.0a1` from a local checkout. To try the single-file template in a fresh environment, follow the [independent application test](EXTERNAL_TESTING.md).

## 1. Choose the installation purpose

| Purpose | Installation | Source of imported Core |
| --- | --- | --- |
| Develop this repository | `python -m pip install -e .` | Editable source checkout |
| Use TriCall in another application | Install a built `.whl` | The application's Python environment |
| Reproduce the full test suite | Install Core and Excel Example dependencies | Check the selected interpreter and imported module path |

Core and the scripted Retail example use only the standard library. The [local Retail model runners](../examples/retail_inventory/README.md#compare-one-call-routing-and-final-execution) require optional dependencies and model files. Excel has separate [requirements](../examples/excel_agent/requirements.txt).

## 2. Develop and test the checkout

From the repository root, use the same Python environment for installation and testing.

```bash
python -m pip install -e .
python -m pip install -r examples/excel_agent/requirements.txt
python -m unittest discover -s tests -v
python examples/basic_demo.py
```

To check the interpreter and import path, run the following command.

```bash
python -c "import sys, tricall_harness; print(sys.executable); print(tricall_harness.__file__)"
```

An editable installation intentionally references the development source. Ordinary installation must be checked separately before relying on a distribution package.

## 3. Build the distribution

Run the build from the repository root.

```bash
python -m pip install build
python -m build
```

The default build creates the source distribution (sdist), then builds the wheel from that archive. The expected outputs are listed below.

- `dist/tricall_harness-0.1.0a1.tar.gz`
- `dist/tricall_harness-0.1.0a1-py3-none-any.whl`

Building can require network access to obtain build dependencies. Installing the completed Core wheel below uses only that local file.

[pyproject.toml](../pyproject.toml) includes the three Markdown prompts and `py.typed` in the wheel. [MANIFEST.in](../MANIFEST.in) includes the examples, workbook fixtures, GGUF worker, tests and docs in the sdist so the full test suite can import both examples. Applications that install the wheel supply their own code and data.

The current license metadata can produce a deprecation warning during the build. A packaging update is tracked on the [roadmap](ROADMAP.md).

## 4. Run Retail from a separate Windows application

After building the wheel, start at the repository root. Use a new application directory so the copy cannot replace an existing project.

```powershell
$appRoot = Join-Path $env:USERPROFILE ("retail-" + [IO.Path]::GetRandomFileName())
New-Item -ItemType Directory -Path "$appRoot\retail_agent" -Force | Out-Null
Copy-Item -Path ".\examples\retail_inventory\*.py" -Destination "$appRoot\retail_agent"
Copy-Item -LiteralPath ".\examples\retail_inventory\qwen_gguf.mjs" -Destination "$appRoot\retail_agent"
Copy-Item -LiteralPath ".\dist\tricall_harness-0.1.0a1-py3-none-any.whl" -Destination $appRoot
Set-Location $appRoot
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --no-index --no-deps .\tricall_harness-0.1.0a1-py3-none-any.whl
.\.venv\Scripts\python.exe -c "import tricall_harness; from importlib.metadata import version; print(tricall_harness.__file__); print(version('tricall-harness'))"
.\.venv\Scripts\python.exe -m retail_agent.run --mode scripted --case replan --details
```

The imported module should be inside this new environment's `Lib\site-packages\tricall_harness` directory. All commands use its explicit `python.exe`, so activation is unnecessary. For an executable path containing spaces, PowerShell uses `& "path\python.exe" arguments`.

The copied Python modules use relative imports. The optional GGUF evaluation runner also needs `qwen_gguf.mjs` beside `evaluate.py`. The scripted run uses no Node.js runtime.

For Linux and macOS, see the [isolated installation commands](EXTERNAL_TESTING.md). Copy `examples/retail_inventory` into the application as `retail_agent` to run `./.venv/bin/python -m retail_agent.run --mode scripted --case replan --details` there.

### Check the installed resources

Run the resource check inside the new application folder.

```powershell
.\.venv\Scripts\python.exe -c "from importlib import resources; from tricall_harness.prompts import load_prompt; print(resources.files('tricall_harness').joinpath('py.typed').is_file()); print({p: bool(load_prompt(p)) for p in ('planner', 'evaluator', 'answer')})"
```

The first line should be `True`. Each of `planner`, `evaluator` and `answer` should also report `True`. This checks that the type marker and all three nonempty prompts are available in the installed package.

### Interpret the scripted result

The `replan` fixture runs `get_stock_snapshot`, then `assess_stockout_risk`. Expect two completed steps, two Evaluator decisions and `stop_reason="sufficient"`. The first review asks for the Skill and the second accepts its evidence. The model replies and token counts are fixed.

## 5. Reproduce all tests from the source distribution

Extract the sdist, change into the extracted directory and use an environment with the built wheel installed.

```bash
python -m pip install -r examples/excel_agent/requirements.txt
python -c "import tricall_harness; print(tricall_harness.__file__)"
python -m unittest discover -s tests -v
```

For a distribution-install check, the printed Core path should be the environment's installed `site-packages`, rather than an editable checkout. Source archives use the `src` layout; avoid adding that source directory to `PYTHONPATH` during this check.

## 6. Integrate a different Domain

Copy [basic_demo.py](../examples/basic_demo.py) into your application and run it with the installed package. Replace `DemoModel()` with your own adapter, then fill in the functions and prompts passed to `Agent`. The template uses only standard-library dependencies and the installed package. The [Retail example](../examples/retail_inventory/run.py) passes an existing registry and separate phase instructions.

The [Excel application](../examples/excel_agent/app.py) additionally demonstrates a shared WorkbookSession, history between turns, and explicit write authorization. Its file restrictions, version receipts and formula behavior belong to that Domain.

Use `read_only=False` for write capabilities. A dedicated non-public scope must be allowed at run time, and `allow_side_effects=True` must also be set. These are execution gates; implement the application's actual identity, resource permissions and failure recovery separately.

## 7. Verified environments and limits

| Evidence | Result |
| --- | --- |
| Earlier user-reported Windows full suite | 125 tests passed; interpreter not established by that record |
| Linux / Python 3.12.14 installation acceptance | Default sdist-to-wheel build, ordinary install, all 125 tests from repaired sdist, and independent Retail passed |
| Windows / Python 3.10.9 installation acceptance | Ordinary wheel install; 25 loaded Core modules and 25 public APIs checked; three Prompts, type marker, independent Retail verification and CLI passed |
| Windows / Python 3.10.9 local source checkout | All 204 offline tests, the basic demo and the Retail scripted `replan` CLI passed. |
| Windows / Python 3.10.9 local archive check | Built an sdist and a wheel from it. Verified example files in the source archive, identical Core prompt text and the type marker in the wheel, and all 204 tests from the archive against the extracted wheel. |
| Windows / Python 3.12.10 local source checkout | All 148 Core and Retail tests passed. The environment lacked Excel dependencies, so the Excel tests were excluded. |

The earlier Windows installation acceptance covered the wheel and independent Retail integration only. The later checkout and archive rows record separate tests. These checks used no model provider.

Historical live-model observations and known failures are recorded in [Retail evaluation](../examples/retail_inventory/EVALUATION.md) and [Excel evaluation](../examples/excel_agent/EVALUATION.md). A passing scripted installation does not remove the recorded Excel formula/Evaluator failure or establish production readiness.
