"""Fictional retail Domain: three Tools, one deterministic business Skill.

This code illustrates what an application developer supplies to TriCall.
All data and rules are synthetic and are NOT retail industry recommendations.
The scenario clock is fixed so tests give repeatable results.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from tricall_harness import CapabilityRegistry

SCENARIO_NOW = datetime.fromisoformat("2026-11-03T10:00:00+08:00")
SOURCE = "synthetic_retail_fixture_v1"
SALES_WINDOW_DAYS = 7
MAX_STOCK_AGE_HOURS = 24
MAX_INBOUND_AGE_HOURS = 24

# Deliberately fictitious products, quantities, update times and sales.
# The last two products exercise evidence-quality handling by Evaluator.
_FIXTURES: dict[str, dict[str, Any]] = {
    "canvas_bag": {
        "on_hand": 24,
        "reserved": 8,
        "stock_updated_at": "2026-11-03T09:00:00+08:00",
        "daily_sales": [6, 5, 4, 6, 5, 6, 5],
        "inbound_quantity": 50,
        "inbound_eta": "2026-11-09",
        "inbound_updated_at": "2026-11-03T08:00:00+08:00",
    },
    "ceramic_mug": {
        "on_hand": 64,
        "reserved": 4,
        "stock_updated_at": "2026-11-03T09:30:00+08:00",
        "daily_sales": [2, 2, 3, 2, 3, 2, 2],
        "inbound_quantity": 30,
        "inbound_eta": "2026-11-08",
        "inbound_updated_at": "2026-11-03T08:00:00+08:00",
    },
    "desk_lamp": {
        "on_hand": 12,
        "reserved": 1,
        "stock_updated_at": "2026-10-30T09:00:00+08:00",  # deliberately stale
        "daily_sales": [2, 2, 2, 3, 2, 2, 3],
        "inbound_quantity": 20,
        "inbound_eta": "2026-11-09",
        "inbound_updated_at": "2026-11-03T08:00:00+08:00",
    },
    "paper_notebook": {
        "on_hand": 22,
        "reserved": 2,
        "stock_updated_at": "2026-11-03T09:00:00+08:00",
        "daily_sales": None,  # deliberately missing
        "inbound_quantity": 20,
        "inbound_eta": "2026-11-10",
        "inbound_updated_at": "2026-11-03T08:00:00+08:00",
    },
}


def _quality(usable: bool, *codes: str) -> dict[str, Any]:
    return {
        "usable": usable,
        "reason_codes": list(codes),
        "checked_at": SCENARIO_NOW.isoformat(),
    }


def _missing(sku: str) -> dict[str, Any]:
    return {"source": SOURCE, "sku": sku, "quality": _quality(False, "UNKNOWN_SKU")}


def _age_hours(timestamp: str) -> float:
    return (SCENARIO_NOW - datetime.fromisoformat(timestamp)).total_seconds() / 3600.0


def get_stock_snapshot(sku: str) -> dict[str, Any]:
    """Tool: read stock with explicit Domain freshness and consistency flags."""
    item = _FIXTURES.get(sku)
    if item is None:
        return _missing(sku)
    on_hand, reserved = item["on_hand"], item["reserved"]
    failures = []
    if not 0 <= _age_hours(item["stock_updated_at"]) <= MAX_STOCK_AGE_HOURS:
        failures.append("STOCK_STALE")
    if (type(on_hand) is not int or type(reserved) is not int
            or on_hand < 0 or not 0 <= reserved <= on_hand):
        failures.append("STOCK_INCONSISTENT")
    return {
        "source": SOURCE,
        "sku": sku,
        "observed_at": item["stock_updated_at"],
        "on_hand": on_hand,
        "reserved": reserved,
        "available": on_hand - reserved if "STOCK_INCONSISTENT" not in failures else None,
        "quality": _quality(not failures, *failures),
    }


def get_sales_history(sku: str) -> dict[str, Any]:
    """Tool: previous seven completed scenario days and Domain sales quality."""
    item = _FIXTURES.get(sku)
    if item is None:
        return _missing(sku)
    quantities = item["daily_sales"]
    if quantities is None:
        return {"source": SOURCE, "sku": sku, "quality": _quality(False, "SALES_MISSING")}
    if len(quantities) != SALES_WINDOW_DAYS or any(
        type(n) is not int or n < 0 for n in quantities
    ):
        return {"source": SOURCE, "sku": sku, "quality": _quality(False, "SALES_INVALID")}
    first_day = SCENARIO_NOW.date() - timedelta(days=SALES_WINDOW_DAYS)
    daily = [
        {"date": (first_day + timedelta(days=i)).isoformat(), "sold": n}
        for i, n in enumerate(quantities)
    ]
    return {
        "source": SOURCE,
        "sku": sku,
        "window_days": SALES_WINDOW_DAYS,
        "last_complete_day": daily[-1]["date"],
        "daily": daily,
        "total_sold": sum(quantities),
        "average_per_day": round(sum(quantities) / SALES_WINDOW_DAYS, 4),
        "quality": _quality(True),
    }


def get_inbound_plan(sku: str) -> dict[str, Any]:
    """Tool: inbound ETA and Domain plan-quality flags."""
    item = _FIXTURES.get(sku)
    if item is None:
        return _missing(sku)
    eta = date.fromisoformat(item["inbound_eta"])
    failures = []
    if not 0 <= _age_hours(item["inbound_updated_at"]) <= MAX_INBOUND_AGE_HOURS:
        failures.append("INBOUND_STALE")
    if eta <= SCENARIO_NOW.date() or item["inbound_quantity"] <= 0:
        failures.append("INBOUND_INVALID")
    return {
        "source": SOURCE,
        "sku": sku,
        "inbound_quantity": item["inbound_quantity"],
        "estimated_arrival_date": eta.isoformat(),
        "days_until_arrival": (eta - SCENARIO_NOW.date()).days,
        "plan_checked_at": item["inbound_updated_at"],
        "quality": _quality(not failures, *failures),
    }


def assess_stockout_risk(sku: str) -> dict[str, Any]:
    """Skill: developer-defined stockout *scenario*, never an LLM calculation.

    Model assumption: average daily sales from seven fully completed days
    continue unchanged until the scheduled inbound date. A stockout-before-
    inbound risk is flagged only if (mean sales * days until arrival) is
    strictly greater than available stock. This is a simplified demonstration,
    not a stochastic forecast or probability estimate.
    """
    stock = get_stock_snapshot(sku)
    sales = get_sales_history(sku)
    inbound = get_inbound_plan(sku)
    invalid = [
        {"input": name, "reason_codes": item["quality"]["reason_codes"]}
        for name, item in (("stock", stock), ("sales", sales), ("inbound", inbound))
        if not item["quality"]["usable"]
    ]
    if invalid:
        return {
            "source": SOURCE,
            "sku": sku,
            "risk_code": "INSUFFICIENT_EVIDENCE",
            "invalid_inputs": invalid,
            "quality": _quality(False, "SKILL_INPUT_UNUSABLE"),
        }
    available = stock["available"]
    daily_mean = sum(row["sold"] for row in sales["daily"]) / SALES_WINDOW_DAYS
    days_to_inbound = inbound["days_until_arrival"]
    demand = daily_mean * days_to_inbound
    shortage = max(0.0, demand - available)
    risk = demand > available
    return {
        "source": SOURCE,
        "sku": sku,
        "analysis_as_of": SCENARIO_NOW.isoformat(),
        "available_units": available,
        "last_7d_total_sold": sales["total_sold"],
        "sales_average_per_day": round(daily_mean, 4),
        "days_until_arrival": days_to_inbound,
        "inbound_eta": inbound["estimated_arrival_date"],
        "projected_demand_before_arrival": round(demand, 2),
        "projected_shortfall_units": round(shortage, 2),
        "estimated_days_of_stock_cover": round(available / daily_mean, 2) if daily_mean > 0 else None,
        "stockout_before_inbound": risk,
        "risk_code": "STOCKOUT_BEFORE_INBOUND" if risk else "NOT_BEFORE_INBOUND",
        "method": "7d mean daily sales × calendar days to inbound > available units",
        "quality": _quality(True),
    }


def build_registry() -> CapabilityRegistry:
    """Domain author registers only trusted, read-only business capabilities."""
    r = CapabilityRegistry()
    args = (
        "Required argument: sku (string). Accepted fictional SKUs: canvas_bag "
        "(帆布袋), ceramic_mug (陶瓷杯), desk_lamp (台灯), "
        "paper_notebook (纸质笔记本). "
    )
    r.register_tool(
        "get_stock_snapshot", get_stock_snapshot,
        description=args + "Read on_hand, reserved, available units and stock freshness/quality.",
    )
    r.register_tool(
        "get_sales_history", get_sales_history,
        description=args + "Read previous 7 completed days' sales, total sold, daily mean and quality.",
    )
    r.register_tool(
        "get_inbound_plan", get_inbound_plan,
        description=args + "Read inbound quantity, ETA, days until arrival and plan quality.",
    )
    r.register_skill(
        "assess_stockout_risk", assess_stockout_risk,
        description=args + "Determine stockout-before-inbound scenario from stock, sales "
                    "and inbound; output calculated risk_code and evidence quality. "
                    "Use for questions about lasting until replenishment.",
    )
    return r
