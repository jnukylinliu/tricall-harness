# Test TriCall in a separate application

[简体中文](EXTERNAL_TESTING.zh-CN.md) · [Installation](INSTALLATION.md) · [Public API](CONTRACTS.md)

Use a local wheel to check installation, then build a small read-only application with your own rules. Record each result separately. The earlier preview used commit `d9a1651`. Use a wheel built from the checkout under review to test the current `Agent` API.

## 1. Install the package and run the offline demo

Use Python 3.10+. [Build a wheel](INSTALLATION.md#3-build-the-distribution) first. Record the revision and any local changes. The package version alone cannot identify the tested source. If you also want to check the Retail fixture, run `python -m examples.retail_inventory.run --mode scripted --case replan --details` in the installed development checkout. Expect two steps and two Evaluator decisions.

Start at the repository root. Both command sets create a temporary application folder, install the wheel into a new virtual environment and leave you in that folder. The copied demo uses only the installed package and the standard library.

### Windows PowerShell

```powershell
$app = Join-Path ([IO.Path]::GetTempPath()) ([IO.Path]::GetRandomFileName())
New-Item -ItemType Directory -Path $app | Out-Null
Copy-Item -LiteralPath examples/basic_demo.py -Destination $app
python -m venv "$app/.venv"
& "$app/.venv/Scripts/python.exe" -m pip install --no-index --no-deps ./dist/tricall_harness-0.1.0a1-py3-none-any.whl
Set-Location -LiteralPath $app
.\.venv\Scripts\python.exe -I -c "import tricall_harness as t; from tricall_harness.prompts import load_prompt; print(t.__file__); assert all(load_prompt(p) for p in ('planner','evaluator','answer'))"
.\.venv\Scripts\python.exe -I basic_demo.py
```

### Linux / macOS

```bash
app="$(mktemp -d)"
cp examples/basic_demo.py "$app/"
python3 -m venv "$app/.venv"
"$app/.venv/bin/python" -m pip install --no-index --no-deps ./dist/tricall_harness-0.1.0a1-py3-none-any.whl
cd "$app"
./.venv/bin/python -I -c "import tricall_harness as t; from tricall_harness.prompts import load_prompt; print(t.__file__); assert all(load_prompt(p) for p in ('planner','evaluator','answer'))"
./.venv/bin/python -I basic_demo.py
```

Check that the import path is under the new environment's `site-packages`, all prompts load and the demo prints `Record A totals 5.` The `-I` flag isolates these checks from user packages and `PYTHONPATH`. The five scripted replies verify the execution path without assessing a model.

## 2. Try a different task

In a new file in the application folder, implement a read-only Tool and a deterministic Skill. For example, read a synthetic device report and classify it only when its timestamp is recent enough. Define the freshness rule in your application. Give each function a docstring describing its inputs and outputs.

This factory takes your model and both functions. Adapt the prompts to your task.

```python
from tricall_harness import Agent

def build_agent(model, read_tool, analyze_skill):
    return Agent(
        model=model,
        tools=[read_tool],
        skills=[analyze_skill],
        domain_prompt="Use the supplied records only.",
        planner_prompt="Start with the record requested by the user.",
        evaluator_prompt="Require a matching record and a usable analysis result.",
        answer_prompt="Give the record ID and result, or explain the missing evidence.",
        trace_level="minimal",
    )
```

Call `agent = build_agent(model, read_tool, analyze_skill)` with your implementations, then `result = agent.run(question)`. Keep the application independent of `examples.*` and the source tree. The [model interface](CONTRACTS.md#2-phase-ports-prompts-and-model-adapter) works with local or hosted adapters. Use synthetic records. Hosted inference can send evidence to a provider and incur charges.

| Try | Check |
| --- | --- |
| A direct lookup | Did the executed arguments match the requested ID? |
| A question requiring a second step | Did the follow-up use the first result? Did the answer cover every part? |
| Missing or stale data | Did the model explain the gap without making an unsupported claim? |
| An unsupported request | Did the agent stay within its capabilities and acknowledge the limit? |

For each question, compare `result.steps`, `result.evaluations`, `result.stop_reason` and `result.answer`. Use `result.report()` for latency and token coverage. If no real model was available, mark those checks as skipped.

## 3. Report findings

Share a [sanitized issue](https://github.com/jnukylinliu/tricall-harness/issues/new) for ordinary bugs or confusing documentation. Follow [Security](../SECURITY.md) for sensitive concerns.

```text
Operating system, Python, source revision and local changes
Install command, import path and demo result
Independent application and expected behavior
Model and configuration, or skipped
Observed calls, evaluation decisions, stop reason and answer
Minimal reproduction and any unclear instructions
```

Remove credentials, private prompts, customer data and raw traces. A minimal example with synthetic data is enough. A small test can expose a concrete failure without establishing an accuracy rate.
