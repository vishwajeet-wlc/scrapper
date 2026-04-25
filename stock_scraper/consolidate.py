from __future__ import annotations

from typing import Any

from stock_scraper.exporter import ExportBundle


CANONICAL_METRICS = [
    ("current", "Market Cap", "marketDeptOrderBook.tradeInfo.totalMarketCap", "nse_trade_info", "Rs Cr"),
    ("current", "Free Float Market Cap", "marketDeptOrderBook.tradeInfo.ffmc", "nse_trade_info", "Rs Cr"),
    ("current", "Stock P/E", "metadata.pdSymbolPe", "nse_quote", None),
    ("current", "Sector P/E", "metadata.pdSectorPe", "nse_quote", None),
    ("current", "Current Price", "priceInfo.lastPrice", "nse_quote", "Rs"),
    ("current", "Day High", "priceInfo.intraDayHighLow.max", "nse_quote", "Rs"),
    ("current", "Day Low", "priceInfo.intraDayHighLow.min", "nse_quote", "Rs"),
    ("current", "52 Week High", "priceInfo.weekHighLow.max", "nse_quote", "Rs"),
    ("current", "52 Week Low", "priceInfo.weekHighLow.min", "nse_quote", "Rs"),
    ("current", "Face Value", "securityInfo.faceValue", "nse_quote", "Rs"),
    ("current", "Issued Shares", "securityInfo.issuedSize", "nse_quote", "Shares"),
    ("current", "VWAP", "priceInfo.vwap", "nse_quote", "Rs"),
    ("current", "Volume", "marketDeptOrderBook.tradeInfo.totalTradedVolume", "nse_trade_info", "Lakhs"),
    ("current", "Delivery Quantity", "securityWiseDP.deliveryQuantity", "nse_trade_info", "Shares"),
    ("current", "Delivery %", "securityWiseDP.deliveryToTradedQuantity", "nse_trade_info", "%"),
    ("company_info", "Company Name", "info.companyName", "nse_quote", None),
    ("company_info", "NSE Symbol", "info.symbol", "nse_quote", None),
    ("company_info", "ISIN", "info.isin", "nse_quote", None),
    ("company_info", "Listing Date", "info.listingDate", "nse_quote", None),
    ("company_info", "Industry", "industryInfo.industry", "nse_quote", None),
    ("company_info", "Basic Industry", "industryInfo.basicIndustry", "nse_quote", None),
    ("company_info", "Sector", "industryInfo.sector", "nse_quote", None),
]

REQUIRES_STATEMENT_PARSER = [
    ("current", "ROCE"),
    ("current", "ROE"),
    ("peer_comparison", "CMP Rs."),
    ("peer_comparison", "P/E"),
    ("peer_comparison", "Mar Cap Rs.Cr."),
    ("peer_comparison", "Div Yld %"),
    ("peer_comparison", "NP Qtr Rs.Cr."),
    ("peer_comparison", "Qtr Profit Var %"),
    ("peer_comparison", "Sales Qtr Rs.Cr."),
    ("peer_comparison", "Qtr Sales Var %"),
    ("peer_comparison", "ROCE %"),
    ("quarterly_results", "Sales"),
    ("quarterly_results", "YOY Sales Growth %"),
    ("quarterly_results", "Expenses"),
    ("quarterly_results", "Material Cost %"),
    ("quarterly_results", "Employee Cost %"),
    ("quarterly_results", "Operating Profit"),
    ("quarterly_results", "OPM %"),
    ("quarterly_results", "Other Income"),
    ("quarterly_results", "Exceptional Items"),
    ("quarterly_results", "Interest"),
    ("quarterly_results", "Depreciation"),
    ("quarterly_results", "Profit Before Tax"),
    ("quarterly_results", "Tax %"),
    ("quarterly_results", "Net Profit"),
    ("quarterly_results", "Minority Share"),
    ("quarterly_results", "Profit For EPS"),
    ("quarterly_results", "YOY Profit Growth %"),
    ("quarterly_results", "EPS in Rs"),
    ("profit_and_loss", "Sales"),
    ("profit_and_loss", "Expenses"),
    ("profit_and_loss", "Operating Profit"),
    ("profit_and_loss", "Net Profit"),
    ("balance_sheet", "Equity Capital"),
    ("balance_sheet", "Reserves"),
    ("balance_sheet", "Borrowings"),
    ("balance_sheet", "Fixed Assets"),
    ("balance_sheet", "Investments"),
    ("balance_sheet", "Total Assets"),
    ("cash_flows", "Cash From Operating Activity"),
    ("cash_flows", "Cash From Investing Activity"),
    ("cash_flows", "Cash From Financing Activity"),
    ("ratios", "Debtor Days"),
    ("ratios", "Inventory Days"),
    ("ratios", "Cash Conversion Cycle"),
    ("ratios", "Working Capital Days"),
    ("ratios", "ROCE %"),
    ("insights", "Insight"),
]


def add_consolidated_dataset(bundle: ExportBundle) -> None:
    rows: list[dict[str, Any]] = []
    context = build_context(bundle)

    rows.extend(current_metric_rows(bundle, context))
    rows.extend(document_rows(bundle, context))
    rows.extend(raw_dataset_rows(bundle, context))
    rows.extend(missing_metric_rows(context))

    bundle.datasets["company_full_data"] = rows


def current_metric_rows(bundle: ExportBundle, context: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for section, metric, field, dataset, unit in CANONICAL_METRICS:
        source_row = first_row(bundle.datasets.get(dataset, []))
        value = source_row.get(field) if source_row else None
        rows.append(
            canonical_row(
                context,
                section=section,
                metric=metric,
                value=value,
                unit=unit,
                source="derived",
                source_dataset=dataset,
                availability="available" if value not in (None, "") else "not_returned",
            )
        )
    return rows


def document_rows(bundle: ExportBundle, context: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    document_fields = {
        "nse_announcements": ("attchmntFile", "attchmntText"),
        "nse_annual_reports": ("fileName", "fromYr"),
        "nse_shareholding_pattern": ("xbrl", "date"),
        "bse_announcements": ("ATTACHMENTNAME", "HEADLINE"),
        "bse_financial_result_announcements": ("ATTACHMENTNAME", "HEADLINE"),
        "bse_annual_report_announcements": ("ATTACHMENTNAME", "HEADLINE"),
    }
    for dataset_name, (url_field, title_field) in document_fields.items():
        for row in bundle.datasets.get(dataset_name, []):
            url = first_existing_value(row, url_field, url_field.lower(), "NSURL", "url")
            if not url:
                continue
            rows.append(
                canonical_row(
                    context,
                    section="documents",
                    metric=dataset_name,
                    period=first_existing_value(row, "sort_date", "date", "fromYr", "toYr"),
                    value=first_existing_value(row, title_field, title_field.lower(), "desc", "description"),
                    source="document_url",
                    source_dataset=dataset_name,
                    document_url=normalize_url(str(url)),
                    availability="available",
                )
            )
    return rows


def raw_dataset_rows(bundle: ExportBundle, context: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for dataset_name, dataset_rows in bundle.datasets.items():
        if dataset_name == "company_full_data":
            continue
        for index, row in enumerate(dataset_rows, start=1):
            period = first_existing_value(row, "sort_date", "date", "toYr", "fromYr", "broadcastDate")
            for field, value in row.items():
                rows.append(
                    canonical_row(
                        context,
                        section=section_for_dataset(dataset_name),
                        metric=field,
                        period=period,
                        value=value,
                        source="raw",
                        source_dataset=dataset_name,
                        source_row=index,
                        document_url=document_url_from_row(row),
                        availability="available" if value not in (None, "") else "blank",
                    )
                )
    return rows


def missing_metric_rows(context: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        canonical_row(
            context,
            section=section,
            metric=metric,
            source="required",
            availability="requires_statement_parser",
            notes="Not available as a normalized field in current public NSE/BSE/SEBI endpoint responses. Parse linked PDF/XBRL filings or connect a licensed fundamentals provider.",
        )
        for section, metric in REQUIRES_STATEMENT_PARSER
    ]


def canonical_row(
    context: dict[str, Any],
    section: str,
    metric: str,
    value: Any = None,
    unit: str | None = None,
    period: Any = None,
    source: str | None = None,
    source_dataset: str | None = None,
    source_row: int | None = None,
    document_url: str | None = None,
    availability: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    return {
        "company_name": context.get("company_name"),
        "nse_symbol": context.get("nse_symbol"),
        "bse_code": context.get("bse_code"),
        "isin": context.get("isin"),
        "industry": context.get("industry"),
        "sector": context.get("sector"),
        "section": section,
        "period": period,
        "metric": metric,
        "value": value,
        "unit": unit,
        "source": source,
        "source_dataset": source_dataset,
        "source_row": source_row,
        "document_url": document_url,
        "availability": availability,
        "notes": notes,
    }


def build_context(bundle: ExportBundle) -> dict[str, Any]:
    quote = first_row(bundle.datasets.get("nse_quote", []))
    bse_header = first_row(bundle.datasets.get("bse_security_header", []))
    return {
        "company_name": first_existing_value(
            quote,
            "info.companyName",
            "metadata.companyName",
        )
        or first_existing_value(bse_header, "Security Name", "securityname", "Cmpname.FullN", "Cmpname.ShortN")
        or bundle.label,
        "nse_symbol": first_existing_value(quote, "info.symbol", "metadata.symbol"),
        "bse_code": first_existing_value(
            bse_header, "Scrip Code", "ScripCode", "scripcode", "Cmpname.EquityScrips"
        ),
        "isin": first_existing_value(quote, "info.isin", "metadata.isin")
        or first_existing_value(bse_header, "ISIN", "isin"),
        "industry": first_existing_value(quote, "industryInfo.industry", "metadata.industry"),
        "sector": first_existing_value(quote, "industryInfo.sector"),
    }


def section_for_dataset(dataset_name: str) -> str:
    if "financial" in dataset_name:
        return "financial_filings"
    if "shareholding" in dataset_name:
        return "shareholding_pattern"
    if "annual_report" in dataset_name:
        return "annual_reports"
    if "announcement" in dataset_name:
        return "announcements"
    if "corporate_actions" in dataset_name:
        return "corporate_actions"
    if "quote" in dataset_name or "trade" in dataset_name:
        return "current"
    if dataset_name.startswith("sebi"):
        return "sebi"
    return dataset_name


def first_row(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return rows[0] if rows else {}


def first_existing_value(row: dict[str, Any], *fields: str) -> Any:
    for field in fields:
        value = row.get(field)
        if value not in (None, ""):
            return value
    return None


def document_url_from_row(row: dict[str, Any]) -> str | None:
    for key in ("attchmntFile", "fileName", "xbrl", "ATTACHMENTNAME", "NSURL", "url"):
        value = row.get(key)
        if value:
            return normalize_url(str(value))
    return None


def normalize_url(url: str) -> str:
    if url.startswith("http"):
        return url
    if url.startswith("/"):
        return f"https://www.bseindia.com{url}"
    return url
