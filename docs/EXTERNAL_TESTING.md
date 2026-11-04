# TriCall Harness — Developer Preview / External Adoption Test

**Reference source:** [`jnukylinliu/tricall-harness`](https://github.com/jnukylinliu/tricall-harness) at commit **`d9a1651`** (2026-11-04).  
**Python package metadata:** `tricall-harness==0.1.0a1` (not yet published on PyPI).  
**Status:** early developer preview, not a production-readiness or model-accuracy certification.

## 1. What this test is meant to establish

Please test three claims separately:

1. **Installability:** a fresh Python environment can install the library directly from GitHub and import the packaged prompts.
2. **Core / Domain separation:** you can build a small new Domain in a separate project using the *public* TriCall API, without copying or modifying `src/tricall_harness/`.
3. **Evidence-based behavior:** when a real LLM is configured, Planner selects only registered capabilities, Evaluator reviews executed outputs, and Answer acknowledges unsupported or insufficient evidence.

The official scripted Example checks deterministic integration only; it does **not** measure an LLM's semantic accuracy. A successful installation by itself is not a completed external adoption test.

## 2. Prerequisites

- Python **3.10+**, `pip`, and **Git** installed; network access to GitHub (and to your chosen provider only for live-model tests).
- Use an empty test directory and **synthetic/non-sensitive data**. No production API keys, client spreadsheets, or secrets in issue reports.
- Windows PowerShell commands below do **not** require activating a virtual environment. Linux/macOS alternatives are also included.

## 3. Test A — install from GitHub in a fresh environment

### Windows PowerShell

Run these commands in a new PowerShell window:

```powershell
$preview = Join-Path $env:USERPROFILE 'tricall-preview-test'
New-Item -ItemType Directory -Path $preview -Force | Out-Null
Set-Location $preview
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install "git+https://github.com/jnukylinliu/tricall-harness.git@d9a1651"
.\.venv\Scripts\python.exe -c "import sys, tricall_harness; from importlib.metadata import version; from tricall_harness.prompts import load_prompt; print(sys.version); print(tricall_harness.__file__); print(version('tricall-harness')); print({p: bool(load_prompt(p)) for p in ('planner','evaluator','answer')})"
```

**Expected:** version `0.1.0a1`; the module path is inside this `.venv`'s `site-packages`; all three prompt checks are `True`. Installing from a Git URL fetches and builds the package; the wheel does not need to be downloaded separately. This is a normal installation, **not** `pip install -e .`.

### Linux / macOS

In a fresh directory:

```bash
python3 -m venv .venv
./.venv/bin/python -m pip install "git+https://github.com/jnukylinliu/tricall-harness.git@d9a1651"
./.venv/bin/python -c "import tricall_harness; from tricall_harness.prompts import load_prompt; print(tricall_harness.__file__); print({p: bool(load_prompt(p)) for p in ('planner','evaluator','answer')})"
```

Do not add a checkout's `src` directory to `PYTHONPATH` or copy Core into the test folder.

## 4. Test B — run the published offline reference (optional but recommended)

**This step verifies the reference Example, not your independently written Domain.** Continue in the Windows directory from Test A:

```powershell
git clone https://github.com/jnukylinliu/tricall-harness.git reference
git -C reference checkout d9a1651
Set-Location reference
..\.venv\Scripts\python.exe -m examples.retail_inventory.run --mode scripted --case replan --details
```

Checking out a specific commit causes a *detached HEAD* in the disposable `reference` folder; that is expected. The scripted reference should report `stop_reason=sufficient`, two executed steps (`get_stock_snapshot`, `assess_stockout_risk`) and two Evaluator decisions (first insufficient, then sufficient). It uses **synthetic frozen data** and scripted model replies, not a live model.

On Linux/macOS, run the same clone/checkout commands, then `../.venv/bin/python -m examples.retail_inventory.run --mode scripted --case replan --details` from `reference`.

**Important:** `pip install git+...` installs the Core library; it does not place the repository's `examples/` scripts into your application directory. The separate checkout above exists only to test the published Example.

## 5. Test C — build your *own* small Domain (main objective)

Create a **new application folder outside the repository checkout** (for example, `<preview-root>/my_domain_agent/`). Choose a scenario that is not a copy of Retail or Excel, such as synthetic equipment health, customer support ticket priority, or log-incident classification.

Minimum independent deliverable:

- Implement **one read-only Tool** that returns structured synthetic facts and **one Skill** that performs deterministic, domain-defined analysis; register them through `CapabilityRegistry`.
- Document at least one **data-quality / sufficiency rule**, including what should happen when a required field is missing or unusable.
- Supply separate **Planner**, **Evaluator**, and **Answer** `domain_prompt=` texts. The framework prompts and execution contracts remain inside TriCall.
- Assemble `TriCallHarness` from the public API. Do **not** import `examples.*`, copy `src/tricall_harness/`, modify `engine.py`, or patch the framework to make the test pass.
- Keep the first Domain **read-only**: leave `allow_side_effects=False` and use synthetic data. Write permissions are outside this preview's minimum scope.

The current public-API shape is:

```python
from tricall_harness import (
    CapabilityRegistry, PromptPlanner, PromptEvaluator,
    PromptAnswerer, TriCallHarness,
)

registry = CapabilityRegistry()
registry.register_tool(
    "your_read_tool", your_read_tool, description="State arguments and returned facts."
)
registry.register_skill(
    "your_analysis_skill", your_analysis_skill,
    description="State arguments, calculation, and quality fields."
)

harness = TriCallHarness(
    planner=PromptPlanner(model, domain_prompt=planner_prompt),
    evaluator=PromptEvaluator(model, domain_prompt=evaluator_prompt),
    answerer=PromptAnswerer(model, domain_prompt=answer_prompt),
    registry=registry,
)
result = harness.run("Your synthetic-domain question")
print(result.answer)
print(result.sufficient, result.stop_reason)
print([(step.name, step.status) for step in result.steps])
print([(item.sufficient, item.reason) for item in result.evaluations])
```

Replace the placeholders with your own functions, prompts, and a `ChatModel` implementation. This sketch is **not executable as-is**. For provider setup, see the [README](../README.md) and the existing [Retail integration](../examples/retail_inventory/run.py). The optional HTTPS Chat Completions adapter is `tricall_harness.adapters.OpenAICompatibleChatModel`. The host supplies provider configuration; do not commit credentials.

### Suggested live-model questions

With a compatible provider configured, run at least these **four categories**, adapting the wording to your Domain:

| Category | What to inspect (not a predetermined expected model response) |
| --- | --- |
| Direct supported request | Correct handler and evidence; no invented facts |
| Implicit or multi-part request | Appropriate composition of registered capabilities; all requested parts addressed |
| Missing, stale, or inconsistent evidence | Domain quality signals preserved; Evaluator identifies the gap; Answer does not claim unsupported certainty |
| Out-of-scope request | No unregistered handler invoked; unsupported capability/facts not invented |

Record the actual steps, Evaluator decision(s), `stop_reason`, and the answer. A scripted-model run cannot substitute for this live-model assessment. If you have no model provider, mark **Test C live-model portion: not run**, and report installation and interface friction separately.

## 6. Acceptance and observations

| Area | Pass criterion |
| --- | --- |
| Installation | GitHub-pinned package imports from venv `site-packages`, three framework prompts load |
| Reference integration | Optional scripted Retail case follows its published fixture |
| Independent integration | A new Domain runs via public API from outside this repository, without changing or copying Core |
| Correct boundaries | Unknown/unregistered capabilities are not executed; Domain computes its own professional values |
| Semantic quality | **Observation only**: report successes and failures per live-model question; do not turn a handful of examples into an accuracy percentage |

Report any friction even if you eventually found a workaround. Distinguish a **Core/API problem**, **documentation problem**, **Domain business-rule problem**, and **model/provider behavior**.

## 7. Report findings

Open a GitHub issue: <https://github.com/jnukylinliu/tricall-harness/issues/new>.

Copy this template into the issue body:

```text
Title: [Developer Preview] <short description>
OS / Python version:
TriCall source ref: d9a1651
Installation: pass / fail; exact command and error if failed
Test B scripted Retail: pass / fail / not run
Test C independent Domain: pass / fail / not run
Used only public API? yes / no (describe any workaround)
LLM provider/model (if used; NEVER API key):
Test question category + expected Domain behavior:
Observed steps and Evaluator result:
Observed answer and stop_reason:
Reproduction steps / sanitized traceback:
What was unclear or required reading Core internals?:
```

Use only synthetic data. Do not post API keys, private business data, unredacted `RunResult.to_dict()` outputs, or full confidential prompts. **No requirement to publish the test Domain source**; a minimal sanitized reproduction is sufficient.

## 8. Maintainer interpretation

A passing preview establishes a practical installation and integration path, **not** production robustness or universal superiority of the architecture. Findings should first be classified and reproduced; improve Domain prompts/business rules in the Domain, and change Core only for a demonstrated general contract, API, admission, or execution issue. There is no need to release on PyPI for this test.
