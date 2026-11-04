"""Reviewed scenarios. Scripted transcripts test wiring, NOT model reasoning."""
from __future__ import annotations

import json
from dataclasses import dataclass


def _step(kind: str, name: str, sku: str) -> dict:
    return {"kind": kind, "name": name, "arguments": {"sku": sku}}


def _plan(*steps: dict) -> str:
    return json.dumps({"steps": list(steps)}, ensure_ascii=False)


def _evaluation(ok: bool, reason: str, *extra: dict) -> str:
    return json.dumps({
        "sufficient": ok,
        "reason": reason,
        "additional_steps": list(extra),
    }, ensure_ascii=False)


@dataclass(frozen=True)
class Case:
    name: str
    question: str
    replies: tuple[str, ...]  # Planner, each Evaluator round, Answer
    expected_steps: tuple[str, ...]
    expected_sufficient: bool
    expected_evaluations: int = 1


CASES: dict[str, Case] = {
    "stock": Case(
        "stock", "帆布袋现在的可用库存是多少？",
        (
            _plan(_step("tool", "get_stock_snapshot", "canvas_bag")),
            _evaluation(True, "Fresh usable available=16 stock evidence."),
            "模拟数据（2026-11-03 10:00 +08:00）：帆布袋可用库存16件。",
        ), ("get_stock_snapshot",), True,
    ),
    "stockout": Case(
        "stockout", "帆布袋现在会不会在下一批补货前卖断？",
        (
            _plan(_step("skill", "assess_stockout_risk", "canvas_bag")),
            _evaluation(True, "Valid skill supports the requested risk conclusion."),
            "模拟数据（2026-11-03 10:00 +08:00）：按已定义的情景规则，帆布袋预计在补货前出现缺货风险；这不是实际预测。",
        ), ("assess_stockout_risk",), True,
    ),
    "replan": Case(
        "replan", "帆布袋到货之前够不够卖？",
        (
            _plan(_step("tool", "get_stock_snapshot", "canvas_bag")),
            _evaluation(False, "Stock alone does not support risk assessment.",
                        _step("skill", "assess_stockout_risk", "canvas_bag")),
            _evaluation(True, "Risk skill now provides sufficient usable evidence."),
            "模拟数据（2026-11-03 10:00 +08:00）：帆布袋补货前存在缺货风险。",
        ), ("get_stock_snapshot", "assess_stockout_risk"), True, 2,
    ),
    "compound": Case(
        "compound", "请给我帆布袋近七天每天的销量，并判断能否撑到下一批货。",
        (
            _plan(
                _step("tool", "get_sales_history", "canvas_bag"),
                _step("skill", "assess_stockout_risk", "canvas_bag"),
            ),
            _evaluation(True, "Both daily rows and calculated risk are present."),
            "模拟数据（2026-11-03 10:00 +08:00）：帆布袋近七天共售37件；情景模型判断补货前存在缺货风险。",
        ), ("get_sales_history", "assess_stockout_risk"), True,
    ),
    "low_risk": Case(
        "low_risk", "陶瓷杯能坚持到下一批货吗？",
        (
            _plan(_step("skill", "assess_stockout_risk", "ceramic_mug")),
            _evaluation(True, "Usable skill returns NOT_BEFORE_INBOUND."),
            "模拟数据（2026-11-03 10:00 +08:00）：陶瓷杯在此情景下预计可以撑到到货日。",
        ), ("assess_stockout_risk",), True,
    ),
    "stale": Case(
        "stale", "台灯下一批补货前会不会缺货？",
        (
            _plan(_step("skill", "assess_stockout_risk", "desk_lamp")),
            _evaluation(False, "Skill reports STOCK_STALE; no fresh data source available."),
            "模拟数据（2026-11-03 10:00 +08:00）：台灯库存数据已过期，无法可靠判断补货前是否缺货。",
        ), ("assess_stockout_risk",), False,
    ),
    "missing": Case(
        "missing", "纸质笔记本能够卖到下一次到货吗？",
        (
            _plan(_step("skill", "assess_stockout_risk", "paper_notebook")),
            _evaluation(False, "Skill reports SALES_MISSING; risk cannot be determined."),
            "模拟数据（2026-11-03 10:00 +08:00）：纸质笔记本缺少销量数据，无法判断补货前是否缺货。",
        ), ("assess_stockout_risk",), False,
    ),
    "raw_only": Case(
        "raw_only", "只给我陶瓷杯的原始库存数据，不要做风险分析。",
        (
            _plan(_step("tool", "get_stock_snapshot", "ceramic_mug")),
            _evaluation(True, "Raw stock requested and valid snapshot available."),
            "模拟数据（2026-11-03 10:00 +08:00）：陶瓷杯在库64件，预留4件，可用60件。",
        ), ("get_stock_snapshot",), True,
    ),
    "unsupported": Case(
        "unsupported", "查询一下东京现在的天气。",
        (
            _plan(),
            _evaluation(False, "Weather is outside the registered retail Domain."),
            "当前 Example 只有模拟零售库存、销量、到货和缺货情景能力，无法查询实时天气。",
        ), (), False,
    ),
}
