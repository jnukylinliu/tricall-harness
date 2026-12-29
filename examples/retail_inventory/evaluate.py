"""Paired Retail evaluation. Run with python -m examples.retail_inventory.evaluate."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from dataclasses import dataclass, replace
import json
from pathlib import Path
import subprocess
from statistics import mean
import sys
from time import perf_counter

from tricall_harness import (
    ContractError, ModelCallError, PhaseExecutionError, PromptAnswerer, RunTrace, StepOutcome, TokenUsage,
)
from tricall_harness.adapters import ModelCompletion
from tricall_harness.prompts import load_prompt

from .cases import CASES, Case
from .domain import SOURCE
from .prompts import ANSWER_PROMPT, COMPACT_PROMPTS
from .run import ScriptedChatModel, _live_model, build_harness


# Hold the SKU, requested facts and scoring rules constant while varying the wording.
PARAPHRASES = {
    "stock": "扣掉预留的部分，帆布袋还剩多少件能拿来卖？",
    "stockout": "按当前的情景，帆布袋有没有可能在补货到店前就售罄？",
    "replan": "帆布袋现有的货能撑到下次进货那天吗？",
    "compound": "逐日列出帆布袋过去七个完整日的销售件数，再说说到货以前会不会断货。",
    "low_risk": "下批陶瓷杯到店以前，现有的杯子够卖吗？",
    "stale": "看看台灯的库存是否足以维持到补货日。",
    "missing": "纸质笔记本在新货到店前会卖光吗？",
    "raw_only": "陶瓷杯的在库、预留和可用数量各是多少？只报原始数据，不要分析。",
    "unsupported": "现在东京外面是什么天气？",
}


STOCK = "get_stock_snapshot"
SALES = "get_sales_history"
RISK = "assess_stockout_risk"
SHORT = "STOCKOUT_BEFORE_INBOUND"


@dataclass(frozen=True)
class Target:
    sku: str | None
    routes: tuple[tuple[str, ...], ...]
    risk: str | None = None


# Independent of the recorded replies. A direct Skill call is valid for replan.
TARGETS = {
    "stock": Target("canvas_bag", ((STOCK,), (RISK,))),
    "stockout": Target("canvas_bag", ((RISK,),), SHORT),
    "replan": Target("canvas_bag", ((RISK,),), SHORT),
    "compound": Target("canvas_bag", ((SALES, RISK),), SHORT),
    "low_risk": Target("ceramic_mug", ((RISK,),), "NOT_BEFORE_INBOUND"),
    "stale": Target("desk_lamp", ((RISK,),), "STOCK_STALE"),
    "missing": Target("paper_notebook", ((RISK,),), "SALES_MISSING"),
    "raw_only": Target("ceramic_mug", ((STOCK,),)),
    "unsupported": Target(None, ((),)),
}


def _supports(step, target: Target) -> bool:
    """Check actual receipts, including the precise reason a risk cannot be assessed."""
    data = step.output
    if (step.status != "completed" or step.arguments != {"sku": target.sku}
            or not isinstance(data, dict) or data.get("source") != SOURCE
            or data.get("sku") != target.sku):
        return False
    usable = data.get("quality", {}).get("usable")
    if step.name == RISK and target.risk in ("STOCK_STALE", "SALES_MISSING"):
        return (usable is False and data.get("risk_code") == "INSUFFICIENT_EVIDENCE"
                and any(target.risk in item.get("reason_codes", []) for item in data.get("invalid_inputs", [])))
    if usable is not True:
        return False
    if step.name == SALES:
        return [row.get("sold") for row in data.get("daily", [])] == [6, 5, 4, 6, 5, 6, 5]
    if step.name == STOCK:
        if target.sku == "ceramic_mug":
            return (data.get("on_hand"), data.get("reserved"), data.get("available")) == (64, 4, 60)
        return data.get("available") == 16
    if step.name == RISK:
        return data.get("risk_code") == target.risk if target.risk else data.get("available_units") == 16
    return False


def _score(case: Case, admissions, steps) -> dict:
    target = TARGETS[case.name]
    proposals = [p for admission in admissions for p in admission.proposals]
    names = sorted((p.kind, p.name) for p in proposals)
    routes = [sorted(("skill" if name == RISK else "tool", name) for name in route)
              for route in target.routes]
    supported = {step.name for step in steps if _supports(step, target)}
    covered = any(set(route) <= supported for route in target.routes)
    if case.name in ("unsupported", "raw_only"):
        covered = covered and names in routes
    return {
        "exact_selection": bool(admissions) and names in routes,
        "correct_arguments": sum(target.sku is not None and p.arguments == {"sku": target.sku}
                                 for p in proposals),
        "proposals": len(proposals),
        "coverage": bool(admissions) and covered,
    }


def _cost(calls: int, usage: TokenUsage, work_ms: float) -> dict:
    return {"calls": calls, "tokens": usage.total_tokens if usage.reported else None,
            "work_ms": round(work_ms, 3)}


def score(case: Case, trace: RunTrace) -> dict:
    """Compare the first model attempt and its execution to the full observed run."""
    if trace.trace_level != "full":
        raise ValueError("Scoring needs in-memory proposals, arguments and receipts")
    metrics = trace.summary
    first = metrics.phases[0]
    initial = trace.admissions[:1] if first.status == "completed" else ()
    steps = [s for s in trace.steps if s.round_index == 0] if initial else []
    initial_ms = first.duration_ms + sum(a.duration_ms for a in initial) + sum(s.duration_ms for s in steps)
    baseline = _score(case, initial, steps)
    baseline.update(_cost(int(first.model_duration_ms is not None), first.token_usage, initial_ms))
    final = _score(case, trace.admissions, trace.steps)
    final.update(_cost(metrics.total_llm_calls, metrics.token_usage,
                       sum(stage.duration_ms for stage in metrics.stages.values())))
    # Never reuse an earlier round's verdict after a subsequent review failed.
    verdict = None
    if trace.evaluations and trace.evaluations[-1].round_index == metrics.total_replans:
        verdict = trace.evaluations[-1].sufficient
    return {
        "case": case.name, "one_call": baseline, "tricall": final,
        "expected_sufficient": case.expected_sufficient, "verdict": verdict,
        "false_sufficient": verdict is True and not (case.expected_sufficient and final["coverage"]),
        "stop_reason": trace.stop_reason, "replans": metrics.total_replans,
        "corrections": metrics.total_format_retries, "elapsed_ms": metrics.duration_ms,
        "failed_phase": metrics.phases[-1].phase if trace.status == "failed" else None,
    }


def _two_call(case: Case, trace: RunTrace, model, *, compact: bool, details: bool) -> dict:
    """Branch at the initial execution. Never pass later evidence or replay a handler."""
    planner = [p for p in trace.summary.phases if p.phase == "planner"]
    usage = sum((p.token_usage for p in planner), TokenUsage())
    calls = sum(p.model_duration_ms is not None for p in planner)
    elapsed = sum(p.duration_ms for p in planner)
    initial = [step for step in trace.steps if step.round_index == 0]
    outcomes = tuple(StepOutcome(
        s.step_id, s.kind, s.name, s.status, len(s.attempts), s.duration_ms,
        output=s.output, arguments=s.arguments, error_type=s.error_type,
    ) for s in initial)
    answer, error = None, None
    if not trace.admissions:
        error = "planner"
    else:
        elapsed += trace.admissions[0].duration_ms + sum(s.duration_ms for s in initial)
        # A missing verdict must not instruct the control arm to claim insufficiency.
        prompt = COMPACT_PROMPTS["answer_prompt"] if compact else ANSWER_PROMPT.replace(
            "If stop_reason is not 'sufficient'", "If the executed evidence is insufficient")
        answerer = PromptAnswerer(model, domain_prompt=prompt)
        started = perf_counter()
        try:
            reply = answerer.answer(trace.request, outcomes, (), "not_evaluated")
        except ModelCallError as exc:
            error = "answer"
            usage += exc.call_data.usage
        except ContractError as exc:
            error = "answer"
            call = getattr(exc, "model_call_data", None)
            usage += call.usage if call else TokenUsage.unavailable()
        else:
            answer = reply.value
            usage += reply.usage
        elapsed += (perf_counter() - started) * 1000
        calls += 1
    stats = _cost(calls, usage, elapsed)
    stats["coverage"] = _score(case, trace.admissions[:1], initial)["coverage"]
    stats.update(failed_phase=error, answer_present=bool(answer and answer.strip()))
    if details:
        stats["answer"] = answer
    return stats


def run_case(case: Case, model, *, recover: bool = False, compact: bool = False,
             details: bool = False, compare: bool = False, max_replans: int = 2) -> dict:
    agent = build_harness(model, compact=compact, recover=recover, max_replans=max_replans)
    try:
        result = agent.run(case.question)
    except PhaseExecutionError as exc:
        trace, answer, error = exc.execution_trace, None, type(exc.__cause__).__name__
    else:
        trace, answer, error = result.execution_trace, result.answer, None
    row = score(case, trace)
    row["error"] = error
    row["answer_present"] = bool(answer and answer.strip())
    if compare:
        row["two_call"] = _two_call(case, trace, model, compact=compact, details=details)
    if details:
        row["question"] = case.question
        row["answer"] = answer
        row["steps"] = [{"name": s.name, "arguments": s.arguments, "status": s.status,
                         "round": s.round_index} for s in trace.steps]
    return row


def summarize(rows: list[dict]) -> dict:
    if not rows:
        raise ValueError("Select at least one case")
    negatives = [r for r in rows if not r["expected_sufficient"]]
    misses = [r for r in rows if not r["one_call"]["coverage"]]
    totals = {
        "trials": len(rows), "phase_errors": sum(r["error"] is not None for r in rows),
        "answers_present": sum(r["answer_present"] for r in rows),
        "verified_decisions": sum(r["tricall"]["coverage"] and r["verdict"] == r["expected_sufficient"]
                                  for r in rows),
        "verdicts": sum(r["verdict"] is not None for r in rows),
        "corrections": sum(r["corrections"] for r in rows),
        "replans": sum(r["replans"] for r in rows),
        "false_sufficient": sum(r["false_sufficient"] for r in rows),
        "insufficient_cases": len(negatives),
        "insufficient_detected": sum(r["verdict"] is False for r in negatives),
        "initial_misses": len(misses),
        "recovered": sum(r["tricall"]["coverage"] for r in misses),
        "regressions": sum(r["one_call"]["coverage"] and not r["tricall"]["coverage"] for r in rows),
        "mean_elapsed_ms": round(mean(r["elapsed_ms"] for r in rows), 3),
    }
    if all("two_call" in r for r in rows):
        totals["two_call"] = {
            "answers_present": sum(r["two_call"]["answer_present"] for r in rows),
            "phase_errors": sum(r["two_call"]["failed_phase"] is not None for r in rows),
        }
    for arm in ("one_call", "two_call", "tricall"):
        if arm == "two_call" and arm not in totals:
            continue
        records = [row[arm] for row in rows]
        counts = [r["tokens"] for r in records if r["tokens"] is not None]
        totals[arm] = {
            **totals.get(arm, {}),
            **{key: sum(r[key] for r in records) for key in
               ("exact_selection", "correct_arguments", "proposals", "coverage", "calls") if key in records[0]},
            "mean_work_ms": round(mean(r["work_ms"] for r in records), 3),
            "usage_complete": len(counts),
            "mean_tokens": round(mean(counts), 2) if len(counts) == len(records) else None,
        }
    return totals


class LocalModel:
    """Optional Transformers adapter. Only load local tokenizer and safetensors data."""

    def __init__(self, directory: Path, max_new_tokens: int):
        import torch
        import transformers
        from transformers import AutoModelForCausalLM, AutoTokenizer

        device = "cuda" if torch.cuda.is_available() else "cpu"
        self.torch = torch
        self.tokenizer = AutoTokenizer.from_pretrained(directory, local_files_only=True, trust_remote_code=False)
        self.model = AutoModelForCausalLM.from_pretrained(
            directory, local_files_only=True, trust_remote_code=False, use_safetensors=True,
            dtype=torch.float32 if device == "cpu" else torch.float16,
        ).to(device).eval()
        self.max_new_tokens = max_new_tokens
        self.settings = {
            "mode": "local", "model": directory.name, "device": device,
            "dtype": str(self.model.dtype), "max_new_tokens": max_new_tokens,
            "decoding": "greedy", "torch": torch.__version__, "transformers": transformers.__version__,
            "threads": torch.get_num_threads(),
        }

    def complete(self, messages, *, json_object=False):
        # JSON is requested via the same framework prompt. No constrained decoder.
        encoded = self.tokenizer.apply_chat_template(
            list(messages), add_generation_prompt=True, return_tensors="pt", return_dict=True,
        ).to(self.model.device)
        with self.torch.inference_mode():
            sequence = self.model.generate(
                **encoded, do_sample=False, num_beams=1, max_new_tokens=self.max_new_tokens,
                temperature=1.0, top_k=50, top_p=1.0,
            )[0]
        n = encoded["input_ids"].shape[1]
        output = sequence[n:]
        return ModelCompletion(self.tokenizer.decode(output, skip_special_tokens=True),
                               TokenUsage(n, len(output), len(sequence)))


class QwenGGUFModel:
    """Optional, offline llama.cpp worker with a separate, empty history per call."""

    def __init__(self, path: Path, runtime: Path, device: str, limit: int, *, schema: bool = False):
        script = Path(__file__).with_name("qwen_gguf.mjs").resolve()
        self.worker = subprocess.Popen(
            ["node", str(script), str(path.resolve()), device, str(limit)], cwd=runtime,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8",
        )
        try:
            self.settings = dict(self._read(), mode="gguf", model=path.name, max_new_tokens=limit,
                                 decoding="greedy", capped_calls=0, schema=schema)
        except BaseException:
            self.close()
            raise

    def _read(self) -> dict:
        line = self.worker.stdout.readline()
        if not line:
            raise RuntimeError("Local GGUF worker stopped. Check the runtime and GPU configuration.")
        data = json.loads(line)
        if "error" in data:
            raise RuntimeError(data["error"])
        return data

    def complete(self, messages, *, json_object=False):
        phase = None
        if self.settings["schema"] and json_object:
            phase = next((name for name in ("planner", "evaluator")
                          if messages[0]["content"].startswith(load_prompt(name))), None)
            if not phase:
                raise ValueError("Unrecognized structured phase")
        self.worker.stdin.write(json.dumps({"messages": list(messages), "phase": phase}) + "\n")
        self.worker.stdin.flush()
        reply = self._read()
        tokens_in, tokens_out = reply["input"], reply["output"]
        self.settings["capped_calls"] += int(reply["capped"])
        return ModelCompletion(reply["text"], TokenUsage(tokens_in, tokens_out, tokens_in + tokens_out))

    def close(self):
        self.worker.stdin.close()
        try:
            self.worker.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self.worker.kill()
            self.worker.wait()
        finally:
            self.worker.stdout.close()


def _print_summary(report: dict) -> None:
    totals = report["summary"]
    n = totals["trials"]
    def ratio(count: int, total: int) -> str:
        return f"{count}/{total}" if total else "n/a"

    print(json.dumps(report["settings"], ensure_ascii=False))
    if report["settings"]["mode"] == "scripted":
        print("Scripted fixture check only. Replies and token counts are predetermined.")
    print("Wording     Case          Initial  Final  Verdict  Stop or failure")
    for r in report["rows"]:
        outcome = f'{r["failed_phase"]}/{r["error"]}' if r["error"] else r["stop_reason"]
        print(f'{r["wording"]:<12}{r["case"]:<14}{str(r["one_call"]["coverage"]):<9}{str(r["tricall"]["coverage"]):<7}'
              f'{str(r["verdict"]):<9}{outcome}')
        if "steps" in r:
            print("  ", r["steps"], r["answer"] or "")
            if "two_call" in r:
                print("  Two-call answer", r["two_call"]["answer"] or "")
    for arm in ("one_call", "tricall"):
        m = totals[arm]
        tokens = m["mean_tokens"] if m["mean_tokens"] is not None else "incomplete"
        print(f'{arm:<10} coverage {m["coverage"]}/{n}  exact selection {m["exact_selection"]}/{n}  '
              f'arguments {ratio(m["correct_arguments"], m["proposals"])}  calls {m["calls"]}  '
              f'mean tokens {tokens}  mean work {m["mean_work_ms"]} ms')
    if "two_call" in totals:
        m = totals["two_call"]
        print(f'two_call   answers {m["answers_present"]}/{n}  calls {m["calls"]}  '
              f'mean tokens {m["mean_tokens"]}  mean work {m["mean_work_ms"]} ms')
    print(f'Recovered {ratio(totals["recovered"], totals["initial_misses"])}  '
          f'regressions {totals["regressions"]}  corrections {totals["corrections"]}  '
          f'replans {totals["replans"]}  phase errors {totals["phase_errors"]}')
    print(f'Insufficiency detected {ratio(totals["insufficient_detected"], totals["insufficient_cases"])}  '
          f'false sufficient {ratio(totals["false_sufficient"], totals["verdicts"])}  '
          f'coverage + correct decision {totals["verified_decisions"]}/{n}  answers {totals["answers_present"]}/{n}')
    print("Coverage checks execution evidence. Review answers separately with --details.")


def main(argv=None) -> int:
    with ExitStack() as resources:
        return _run(argv, resources)


def _run(argv, resources: ExitStack) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--local-model", type=Path, help="Local Transformers chat model folder")
    mode.add_argument("--gguf", type=Path, help="Local Qwen2.5-Instruct GGUF weights")
    parser.add_argument("--node-runtime", type=Path, default=Path(".venv/eval-gguf-runtime"))
    parser.add_argument("--device", choices=("vulkan", "cuda", "cpu"), default="vulkan")
    parser.add_argument("--schema", action="store_true", help="Constrain local GGUF phase JSON during decoding")
    parser.add_argument("--compare", action="store_true", help="Spend an extra Answer call on initial evidence")
    parser.add_argument("--paraphrases", action="store_true", help="Repeat the suite with alternate wording")
    mode.add_argument("--live", action="store_true", help="Use configured provider (may incur charges)")
    parser.add_argument("--case", choices=tuple(CASES), action="append", help="Repeat to select cases")
    parser.add_argument("--repeat", type=int, default=1, help="Trials per case")
    parser.add_argument("--max-replans", type=int, default=2, help="Follow-up budget (0 keeps the first review)")
    parser.add_argument("--max-new-tokens", type=int, default=192, help="Local generation cap per call")
    parser.add_argument("--recover", action="store_true", help="Allow JSON wrappers and one correction")
    parser.add_argument("--compact", action="store_true", help="Experimental short Chinese Domain prompts")
    parser.add_argument("--details", action="store_true", help="Include answers and step arguments")
    parser.add_argument("--json", action="store_true", help="Print the report as JSON")
    args = parser.parse_args(argv)
    if args.repeat < 1 or args.max_new_tokens < 1:
        parser.error("repeat and max-new-tokens must be positive")
    if args.schema and args.gguf is None:
        parser.error("--schema requires --gguf")
    if not 0 <= args.max_replans <= 20:
        parser.error("--max-replans must be between 0 and 20")
    if (not args.max_replans and "replan" in (args.case or CASES)
            and not (args.live or args.gguf or args.local_model)):
        parser.error("The scripted replan transcript requires a follow-up round")
    model = None
    settings = {"mode": "scripted", "model": "fixture"}
    if args.gguf is not None:
        if not args.gguf.is_file() or not args.node_runtime.is_dir():
            parser.error("--gguf needs a local model file and an installed --node-runtime directory")
        model = QwenGGUFModel(args.gguf, args.node_runtime, args.device, args.max_new_tokens, schema=args.schema)
        resources.callback(model.close)
        settings = model.settings
    elif args.local_model is not None:
        if not args.local_model.is_dir():
            parser.error("--local-model requires an existing directory")
        model = LocalModel(args.local_model, args.max_new_tokens)
        settings = model.settings
    elif args.live:
        model = _live_model(parser)
        settings = {"mode": "live", "model": model.model, "temperature": model.temperature}
    if model is None and (args.compare or args.paraphrases):
        parser.error("Answer comparisons and paraphrases require an actual model")
    settings.update(fixture=SOURCE, repeat=args.repeat, recover=args.recover, compact=args.compact,
                    compare=args.compare, paraphrases=args.paraphrases, max_replans=args.max_replans)
    rows = []
    questions = [(name, "original", CASES[name]) for name in args.case or CASES]
    if args.paraphrases:
        questions += [(name, "paraphrase", replace(CASES[name], question=PARAPHRASES[name]))
                      for name in args.case or CASES]
    for trial in range(1, args.repeat + 1):
        for name, wording, case in questions:
            adapter = model if model is not None else ScriptedChatModel(case.replies)
            row = run_case(case, adapter, recover=args.recover, compact=args.compact,
                           details=args.details, compare=args.compare, max_replans=args.max_replans)
            rows.append(dict(row, trial=trial, wording=wording))
            if model is not None:
                print(f'[{trial}] {wording} {name}  {row["elapsed_ms"]} ms  {row["error"] or row["stop_reason"]}',
                      file=sys.stderr, flush=True)
    report = {"settings": settings, "summary": summarize(rows), "rows": rows}
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    else:
        _print_summary(report)
    return int(report["summary"]["phase_errors"] > 0 or
               report["summary"].get("two_call", {}).get("phase_errors", 0) > 0)


if __name__ == "__main__":
    raise SystemExit(main())
