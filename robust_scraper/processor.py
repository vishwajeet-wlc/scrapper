from __future__ import annotations

import math
import re
from typing import Any


OUTPUT_COLUMNS = [
    "symbol", "company_name", "sector", "current_price", "market_cap", "pe", "pb",
    "revenue", "ebit", "net_profit", "eps",
    "total_assets", "total_liabilities", "equity", "debt", "cash",
    "operating_cash_flow", "free_cash_flow",
    "revenue_growth_1y", "revenue_growth_3y",
    "profit_growth_1y", "profit_growth_3y",
    "operating_margin", "net_margin",
    "roe", "roce", "debt_to_equity", "interest_coverage",
    "promoter_holding", "52w_high", "52w_low",
]


def safe_float(value: Any) -> float | None:
    if value in (None, "", "-", "--", "NA"):
        return None
    text = str(value).replace(",", "").replace("%", "").strip()
    text = text.replace("(", "-").replace(")", "")
    try:
        return float(text)
    except:
        return None


def normalize_year(value: Any) -> int | None:
    if not value:
        return None
    text = str(value)
    match = re.search(r"(19\d{2}|20\d{2})", text)
    return int(match.group(1)) if match else None


def ratio(a, b):
    if a is None or b in (None, 0):
        return None
    return (a / b) * 100


def growth(curr, prev):
    if curr is None or prev in (None, 0):
        return None
    return ((curr - prev) / abs(prev)) * 100


def path_get(data, path):
    cur = data
    for p in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(p)
        if cur is None:
            return None
    return cur


def build_company_row(
    symbol: str,
    company_name: str,
    sector: str | None,
    quote: dict,
    trade_info: dict,
    shareholding_rows: list,
    tab_results: dict,
    tunnel_metric_by_year: dict[int, dict[str, float]],
):

    yearly = {}

    # NSE tunnel (primary)
    for year, metrics in tunnel_metric_by_year.items():
        y = normalize_year(year)
        if not y:
            continue
        yearly.setdefault(y, {})
        yearly[y].update(metrics)

    # BSE fallback
    bse_yearly = extract_bse(tab_results)
    for year, metrics in bse_yearly.items():
        yearly.setdefault(year, {})
        for k, v in metrics.items():
            if k not in yearly[year]:
                yearly[year][k] = v

    if not yearly:
        return None

    latest_year = max(yearly)
    latest = yearly[latest_year]

    y1 = yearly.get(latest_year - 1, {})
    y3 = yearly.get(latest_year - 3, {})

    revenue = latest.get("revenue")
    ebit = latest.get("ebit")
    net_profit = latest.get("net_profit")
    eps = latest.get("eps")

    equity = latest.get("equity")
    if equity is None:
        equity = (latest.get("equity_capital") or 0) + (latest.get("reserves") or 0)

    debt = latest.get("debt")
    assets = latest.get("total_assets")
    liabilities = latest.get("total_liabilities")
    cash = latest.get("cash")

    ocf = latest.get("operating_cash_flow")
    fcf = latest.get("free_cash_flow")
    interest = latest.get("interest")

    roe = ratio(net_profit, equity)
    roce = ratio(ebit, (equity or 0) + (debt or 0))
    d2e = ratio(debt, equity)
    icr = ratio(ebit, interest)

    opm = latest.get("operating_margin") or ratio(ebit, revenue)
    npm = latest.get("net_margin") or ratio(net_profit, revenue)

    row = {
        "symbol": symbol,
        "company_name": company_name,
        "sector": sector or "",
        "current_price": safe_float(path_get(quote, "priceInfo.lastPrice")),
        "market_cap": safe_float(path_get(trade_info, "marketDeptOrderBook.tradeInfo.totalMarketCap")),
        "pe": safe_float(path_get(quote, "metadata.pdSymbolPe")),
        "pb": safe_float(path_get(quote, "metadata.pb")) or safe_float(path_get(quote, "metadata.pdSymbolPb")),

        "revenue": revenue,
        "ebit": ebit,
        "net_profit": net_profit,
        "eps": eps,

        "total_assets": assets,
        "total_liabilities": liabilities,
        "equity": equity,
        "debt": debt,
        "cash": cash,

        "operating_cash_flow": ocf,
        "free_cash_flow": fcf,

        "revenue_growth_1y": growth(revenue, y1.get("revenue")),
        "revenue_growth_3y": growth(revenue, y3.get("revenue")),

        "profit_growth_1y": growth(net_profit, y1.get("net_profit")),
        "profit_growth_3y": growth(net_profit, y3.get("net_profit")),

        "operating_margin": opm,
        "net_margin": npm,

        "roe": roe,
        "roce": roce,
        "debt_to_equity": d2e,
        "interest_coverage": icr,

        "promoter_holding": latest_promoter(shareholding_rows),

        "52w_high": safe_float(path_get(quote, "priceInfo.weekHighLow.max")),
        "52w_low": safe_float(path_get(quote, "priceInfo.weekHighLow.min")),
    }

    return {k: normalize(v) for k, v in row.items()}


def extract_bse(tab_results):
    data = {}
    if not tab_results:
        return data

    raw = tab_results.get("resultinCr", "")
    if not raw:
        return data

    for chunk in raw.split(";"):
        if not chunk.strip():
            continue

        parts = {}
        for p in chunk.split(","):
            if ": " in p:
                k, v = p.split(": ", 1)
                parts[k.strip("'")] = v.strip("'")

        title = parts.get("title", "").strip()

        mapping = {
            "Revenue": "revenue",
            "Net Profit": "net_profit",
            "EPS": "eps",
            "Operating Profit": "ebit",
        }

        metric = mapping.get(title)
        if not metric:
            continue

        for key in ["v1", "v2", "v3"]:
            year = normalize_year(tab_results.get(f"col{int(key[-1]) + 1}"))
            value = safe_float(parts.get(key))

            if year and value is not None:
                data.setdefault(year, {})
                data[year][metric] = value

    return data


def latest_promoter(rows):
    latest = None
    latest_year = None

    for r in rows:
        y = normalize_year(r.get("date") or r.get("submissionDate"))
        val = safe_float(r.get("pr_and_prgrp"))

        if y and val is not None:
            if latest_year is None or y > latest_year:
                latest_year = y
                latest = val

    return latest


def normalize(v):
    if isinstance(v, float):
        if math.isnan(v) or math.isinf(v):
            return None
        return round(v, 4)
    return v