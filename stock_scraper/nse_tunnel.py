from __future__ import annotations

import re
import zipfile
from io import BytesIO, StringIO
from typing import Any
from xml.etree import ElementTree as ET

import pandas as pd
from pypdf import PdfReader

from stock_scraper.http import HttpClient

try:
    import pdfplumber  # type: ignore
except Exception:  # pragma: no cover
    pdfplumber = None

MAX_FINANCIAL_DOCS = 12
MAX_ANNUAL_DOCS = 6
MAX_TOTAL_DOCS = 16

METRIC_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"revenue|sales|turnover", re.I), "Sales +"),
    (re.compile(r"expense", re.I), "Expenses +"),
    (re.compile(r"operating.?profit", re.I), "Operating Profit"),
    (re.compile(r"profit.?before.?tax|pbt", re.I), "Profit before tax"),
    (re.compile(r"net.?profit|profit.?after.?tax|pat", re.I), "Net Profit +"),
    (re.compile(r"eps|earning.?per.?share", re.I), "EPS in Rs"),
    (re.compile(r"equity.?capital|share.?capital", re.I), "Equity Capital"),
    (re.compile(r"reserve", re.I), "Reserves"),
    (re.compile(r"borrowings?", re.I), "Borrowings"),
    (re.compile(r"total.?liabilit", re.I), "Total Liabilities"),
    (re.compile(r"trade.?payable", re.I), "Trade Payables"),
    (re.compile(r"fixed.?asset", re.I), "Fixed Assets"),
    (re.compile(r"investment", re.I), "Investments"),
    (re.compile(r"inventor", re.I), "Inventories"),
    (re.compile(r"trade.?receivable|debtor", re.I), "Trade receivables"),
    (re.compile(r"cash.?equivalent|cash.?and.?bank", re.I), "Cash Equivalents"),
    (re.compile(r"loan.?advance", re.I), "Loans n Advances"),
    (re.compile(r"total.?asset", re.I), "Total Assets"),
    (re.compile(r"total.?liabilit(y|ies)", re.I), "Total Liabilities"),
    (re.compile(r"equity.?capital|share.?capital", re.I), "Equity Capital"),
    (re.compile(r"reserve", re.I), "Reserves"),
    (re.compile(r"cash.?flow.?operat|operating.?cash.?flow", re.I), "Cash from Operating Activity"),
    (re.compile(r"cash.?flow.?invest|investing.?cash.?flow", re.I), "Cash from Investing Activity"),
    (re.compile(r"cash.?flow.?financ|financing.?cash.?flow", re.I), "Cash from Financing Activity"),
    (re.compile(r"free.?cash.?flow", re.I), "Free Cash Flow"),
    (re.compile(r"interest", re.I), "Interest"),
    (re.compile(r"depreciation|amorti", re.I), "Depreciation"),
    (re.compile(r"book.?value", re.I), "Book Value"),
    (re.compile(r"return.?on.?equity|\\broe\\b", re.I), "ROE"),
    (re.compile(r"return.?on.?capital.?employed|\\broce\\b", re.I), "ROCE"),
]

XBRL_TOKEN_MAP: dict[str, str] = {
    # Profit & loss
    "revenuefromoperations": "Sales +",
    "revenuefromsaleofproducts": "Sales +",
    "totalrevenue": "Sales +",
    "profitloss": "Net Profit +",
    "profitforperiod": "Net Profit +",
    "profitaftertax": "Net Profit +",
    "basicearningspershare": "EPS in Rs",
    "earningspersharebasic": "EPS in Rs",
    "earningspershare": "EPS in Rs",
    "financecosts": "Interest",
    "depreciation": "Depreciation",
    # Balance sheet
    "equitysharecapital": "Equity Capital",
    "sharecapital": "Equity Capital",
    "reservesandsurplus": "Reserves",
    "otherequity": "Reserves",
    "borrowings": "Borrowings",
    "cashandcashequivalents": "Cash Equivalents",
    "totalassets": "Total Assets",
    "totalequityandliabilities": "Total Liabilities",
    # Cash flows
    "netcashfromoperatingactivities": "Cash from Operating Activity",
    "netcashfrominvestingactivities": "Cash from Investing Activity",
    "netcashfromfinancingactivities": "Cash from Financing Activity",
    "freecashflow": "Free Cash Flow",
}


def fetch_nse_tunnel_rows(client: HttpClient, nse_symbol: str) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    rows: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    try:
        client.get_text("https://www.nseindia.com", headers={"Referer": "https://www.nseindia.com/"}, retries=1)
    except Exception:
        pass

    deduped = list_nse_documents(client, nse_symbol, errors)[:MAX_TOTAL_DOCS]
    for doc in deduped:
        parsed_rows = parse_document(client, nse_symbol, doc["url"], doc["document_type"])
        if parsed_rows:
            rows.extend(parsed_rows)
        else:
            rows.append(
                {
                    "nse_symbol": nse_symbol,
                    "section": "nse_tunnel",
                    "metric": "",
                    "period": "",
                    "year": "",
                    "value": "",
                    "unit": "",
                    "document_url": doc["url"],
                    "document_type": doc["document_type"],
                    "parse_status": "metadata_only",
                    "source": "nse_document",
                }
            )
    return rows, errors


def fetch_nse_facts_rows(client: HttpClient, nse_symbol: str) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """
    Extract raw XBRL/XML facts into a flat table.

    This is the most reliable intermediate representation for building Screener-like datasets
    without relying on third-party aggregators.
    """
    errors: list[dict[str, str]] = []
    facts: list[dict[str, Any]] = []
    try:
        client.get_text("https://www.nseindia.com", headers={"Referer": "https://www.nseindia.com/"}, retries=1)
    except Exception:
        pass

    documents = list_nse_documents(client, nse_symbol, errors)[:MAX_TOTAL_DOCS]
    for doc in documents:
        url = doc["url"]
        document_type = doc["document_type"]
        extracted = extract_facts_from_document(client, nse_symbol, url, document_type)
        facts.extend(extracted)
    return facts, errors


def list_nse_documents(
    client: HttpClient, nse_symbol: str, errors: list[dict[str, str]]
) -> list[dict[str, str]]:
    documents: list[dict[str, str]] = []
    try:
        payload = client.get_json(
            "https://www.nseindia.com/api/corporates-financial-results",
            params={"index": "equities", "symbol": nse_symbol, "from_date": "01-01-1990", "to_date": "31-12-2099"},
            headers={"Referer": f"https://www.nseindia.com/get-quotes/equity?symbol={nse_symbol}"},
        )
        items = payload if isinstance(payload, list) else payload.get("data", [])
        for item in items[:MAX_FINANCIAL_DOCS]:
            url = str(item.get("resultDetailedDataLink") or "").strip()
            if url.startswith("http"):
                documents.append({"url": url, "document_type": "financial_result_html"})
            xbrl_url = str(item.get("xbrl") or "").strip()
            if xbrl_url.startswith("http") and not xbrl_url.rstrip("/").endswith("/-"):
                documents.append({"url": xbrl_url, "document_type": "financial_result_xbrl"})
    except Exception as exc:
        errors.append({"source": "nse_tunnel", "dataset": "financial_results", "error": str(exc)})

    try:
        payload = client.get_json(
            "https://www.nseindia.com/api/annual-reports",
            params={"index": "equities", "symbol": nse_symbol},
            headers={"Referer": f"https://www.nseindia.com/get-quotes/equity?symbol={nse_symbol}"},
        )
        items = payload if isinstance(payload, list) else payload.get("data", [])
        for item in items[:MAX_ANNUAL_DOCS]:
            url = str(item.get("fileName") or "").strip()
            if url:
                documents.append({"url": normalize_url(url), "document_type": "annual_report"})
    except Exception as exc:
        errors.append({"source": "nse_tunnel", "dataset": "annual_reports", "error": str(exc)})

    return dedupe_docs(documents)


def parse_document(client: HttpClient, nse_symbol: str, url: str, document_type: str) -> list[dict[str, Any]]:
    lower = url.lower()
    try:
        if lower.endswith(".zip"):
            content = client.get(url, retries=1).content
            return parse_zip_archive(content, nse_symbol, url, document_type)
        if lower.endswith(".pdf"):
            content = client.get(url, retries=1).content
            # Try table extraction first, then fall back to text heuristics.
            rows = parse_pdf_tables(content, nse_symbol, url, document_type)
            return rows if rows else parse_pdf_text(content, nse_symbol, url, document_type)
        if lower.endswith(".csv"):
            text = client.get_text(url, retries=1)
            return parse_dataframe(pd.read_csv(StringIO(text)), nse_symbol, url, document_type)
        if lower.endswith(".xls") or lower.endswith(".xlsx"):
            content = client.get(url, retries=1).content
            frames = pd.read_excel(BytesIO(content), sheet_name=None)
            rows: list[dict[str, Any]] = []
            for sheet_name, frame in frames.items():
                rows.extend(parse_dataframe(frame, nse_symbol, url, f"{document_type}:{sheet_name}"))
            return rows

        text = client.get_text(url, retries=1)
        rows: list[dict[str, Any]] = []
        for table in pd.read_html(StringIO(text)):
            rows.extend(parse_dataframe(table, nse_symbol, url, document_type))
        if rows:
            return rows
        if looks_like_xml(text):
            return parse_xbrl_text(text, nse_symbol, url, document_type)
        return rows
    except Exception:
        return []


def parse_zip_archive(content: bytes, nse_symbol: str, url: str, document_type: str) -> list[dict[str, Any]]:
    return parse_zip_recursive(content, nse_symbol, url, document_type, depth=0)


def parse_zip_recursive(
    content: bytes,
    nse_symbol: str,
    url: str,
    document_type: str,
    depth: int,
    max_depth: int = 3,
) -> list[dict[str, Any]]:
    if depth > max_depth:
        return []
    rows: list[dict[str, Any]] = []
    try:
        with zipfile.ZipFile(BytesIO(content)) as archive:
            for name in archive.namelist():
                lower = name.lower()
                if lower.endswith("/"):
                    continue
                try:
                    payload = archive.read(name)
                except Exception:
                    continue

                if lower.endswith(".zip"):
                    rows.extend(parse_zip_recursive(payload, nse_symbol, f"{url}#{name}", f"{document_type}:nested-zip", depth + 1))
                    continue

                if lower.endswith(".xml") or lower.endswith(".xbrl"):
                    text = safe_decode(payload)
                    if text:
                        rows.extend(parse_xbrl_text(text, nse_symbol, f"{url}#{name}", f"{document_type}:zip-xbrl"))
                elif lower.endswith(".csv"):
                    text = safe_decode(payload)
                    if not text:
                        continue
                    try:
                        frame = pd.read_csv(StringIO(text))
                    except Exception:
                        continue
                    rows.extend(parse_dataframe(frame, nse_symbol, f"{url}#{name}", f"{document_type}:zip-csv"))
                elif lower.endswith(".xls") or lower.endswith(".xlsx"):
                    try:
                        frames = pd.read_excel(BytesIO(payload), sheet_name=None)
                    except Exception:
                        continue
                    for sheet_name, frame in frames.items():
                        rows.extend(parse_dataframe(frame, nse_symbol, f"{url}#{name}", f"{document_type}:zip-excel:{sheet_name}"))
                elif lower.endswith(".htm") or lower.endswith(".html"):
                    text = safe_decode(payload)
                    if not text:
                        continue
                    try:
                        for table in pd.read_html(StringIO(text)):
                            rows.extend(parse_dataframe(table, nse_symbol, f"{url}#{name}", f"{document_type}:zip-html"))
                    except Exception:
                        continue
                elif lower.endswith(".pdf"):
                    pdf_rows = parse_pdf_tables(payload, nse_symbol, f"{url}#{name}", f"{document_type}:zip-pdf")
                    if pdf_rows:
                        rows.extend(pdf_rows)
    except Exception:
        return []
    return rows


def extract_facts_from_document(
    client: HttpClient, nse_symbol: str, url: str, document_type: str
) -> list[dict[str, Any]]:
    lower = url.lower()
    try:
        if lower.endswith(".zip"):
            content = client.get(url, retries=1).content
            return extract_facts_from_zip(content, nse_symbol, url, document_type, depth=0)
        if lower.endswith(".xml") or lower.endswith(".xbrl"):
            text = client.get_text(url, retries=1)
            return parse_xbrl_facts_text(text, nse_symbol, url, document_type)
        # HTML/CSV/PDF are not treated as "facts" sources in this mode.
        return []
    except Exception:
        return []


def extract_facts_from_zip(
    content: bytes,
    nse_symbol: str,
    url: str,
    document_type: str,
    depth: int,
    max_depth: int = 3,
) -> list[dict[str, Any]]:
    if depth > max_depth:
        return []
    facts: list[dict[str, Any]] = []
    try:
        with zipfile.ZipFile(BytesIO(content)) as archive:
            for name in archive.namelist():
                lower = name.lower()
                if lower.endswith("/"):
                    continue
                try:
                    payload = archive.read(name)
                except Exception:
                    continue
                if lower.endswith(".zip"):
                    facts.extend(
                        extract_facts_from_zip(
                            payload,
                            nse_symbol,
                            f"{url}#{name}",
                            f"{document_type}:nested-zip",
                            depth + 1,
                            max_depth=max_depth,
                        )
                    )
                    continue
                if lower.endswith(".xml") or lower.endswith(".xbrl"):
                    text = safe_decode(payload)
                    if text:
                        facts.extend(
                            parse_xbrl_facts_text(text, nse_symbol, f"{url}#{name}", f"{document_type}:zip-xbrl")
                        )
    except Exception:
        return []
    return facts


def parse_dataframe(frame: pd.DataFrame, nse_symbol: str, url: str, document_type: str) -> list[dict[str, Any]]:
    if frame.empty or len(frame.columns) < 2:
        return []
    table = frame.copy()
    table.columns = [str(col).strip() for col in table.columns]
    first_col = table.columns[0]
    year_cols = [(col, extract_year(col)) for col in table.columns[1:]]
    year_cols = [(col, year) for col, year in year_cols if year]
    if not year_cols:
        return []

    rows: list[dict[str, Any]] = []
    for _, record in table.iterrows():
        metric = str(record.get(first_col, "")).strip()
        if not metric or metric.lower() in {"nan", "particulars"}:
            continue
        for col, year in year_cols:
            raw_value = record.get(col, "")
            value = "" if pd.isna(raw_value) else str(raw_value).strip()
            if not value or value == "-":
                continue
            rows.append(
                {
                    "nse_symbol": nse_symbol,
                    "section": "nse_tunnel",
                    "metric": metric,
                    "period": str(col),
                    "year": year,
                    "value": value,
                    "unit": "",
                    "document_url": url,
                    "document_type": document_type,
                    "parse_status": "parsed",
                    "source": "nse_document",
                }
            )
    return rows


def parse_xbrl_text(text: str, nse_symbol: str, url: str, document_type: str) -> list[dict[str, Any]]:
    try:
        root = ET.fromstring(text.encode("utf-8", errors="ignore").decode("utf-8", errors="ignore"))
    except Exception:
        return []

    contexts = parse_context_years(root)
    rows: list[dict[str, Any]] = []
    for elem in root.iter():
        tag = local_name(elem.tag)
        if not tag:
            continue
        value = (elem.text or "").strip()
        if not value or not looks_numeric(value):
            continue
        context_ref = elem.attrib.get("contextRef", "")
        year = contexts.get(context_ref) or extract_year(context_ref)
        if not year:
            continue
        unit = elem.attrib.get("unitRef", "")
        metric = canonical_metric(normalize_xbrl_metric(tag))
        if metric == normalize_xbrl_metric(tag):
            continue
        rows.append(
            {
                "nse_symbol": nse_symbol,
                "section": "nse_tunnel",
                "metric": metric,
                "period": context_ref,
                "year": year,
                "value": value,
                "unit": unit,
                "document_url": url,
                "document_type": document_type,
                "parse_status": "parsed",
                "source": "nse_document_xbrl",
            }
        )
    return rows


def parse_xbrl_facts_text(text: str, nse_symbol: str, url: str, document_type: str) -> list[dict[str, Any]]:
    """
    Extract raw facts with minimal interpretation.

    Output columns:
    - nse_symbol, year, tag, value, unit, context_ref, document_url, document_type
    """
    try:
        root = ET.fromstring(text.encode("utf-8", errors="ignore").decode("utf-8", errors="ignore"))
    except Exception:
        return []

    contexts = parse_context_years(root)
    facts: list[dict[str, Any]] = []
    for elem in root.iter():
        tag = local_name(elem.tag)
        if not tag:
            continue
        value = (elem.text or "").strip()
        if not value or not looks_numeric(value):
            continue
        context_ref = elem.attrib.get("contextRef", "")
        year = contexts.get(context_ref) or extract_year(context_ref)
        if not year:
            continue
        unit = elem.attrib.get("unitRef", "")
        facts.append(
            {
                "nse_symbol": nse_symbol,
                "year": year,
                "tag": tag,
                "value": value,
                "unit": unit,
                "context_ref": context_ref,
                "document_url": url,
                "document_type": document_type,
            }
        )
    return facts


def parse_pdf_text(content: bytes, nse_symbol: str, url: str, document_type: str) -> list[dict[str, Any]]:
    try:
        reader = PdfReader(BytesIO(content))
    except Exception:
        return []
    text_chunks: list[str] = []
    for page in reader.pages[:40]:
        try:
            text_chunks.append(page.extract_text() or "")
        except Exception:
            continue
    text = "\n".join(text_chunks)
    if not text:
        return []
    lines = [" ".join(line.split()) for line in text.splitlines()]
    lines = [line for line in lines if line]

    rows: list[dict[str, Any]] = []
    for line in lines:
        year = extract_year(line)
        if not year:
            continue
        metric = canonical_metric(line)
        if metric == line:
            continue
        value = extract_numeric_tail(line)
        if not value:
            continue
        rows.append(
            {
                "nse_symbol": nse_symbol,
                "section": "nse_tunnel",
                "metric": metric,
                "period": line[:120],
                "year": year,
                "value": value,
                "unit": "",
                "document_url": url,
                "document_type": document_type,
                "parse_status": "parsed",
                "source": "nse_document_pdf",
            }
        )
    return rows


def parse_context_years(root: ET.Element) -> dict[str, str]:
    contexts: dict[str, str] = {}
    for elem in root.iter():
        if local_name(elem.tag) != "context":
            continue
        context_id = elem.attrib.get("id", "")
        if not context_id:
            continue
        start_year = ""
        end_year = ""
        instant_year = ""
        for child in elem.iter():
            name = local_name(child.tag)
            text = (child.text or "").strip()
            if name == "startDate":
                start_year = extract_year(text)
            elif name == "endDate":
                end_year = extract_year(text)
            elif name == "instant":
                instant_year = extract_year(text)
        year = end_year or instant_year or start_year
        if year:
            contexts[context_id] = year
    return contexts


def local_name(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    if ":" in tag:
        return tag.split(":", 1)[1]
    return tag


def normalize_xbrl_metric(tag: str) -> str:
    words = re.sub(r"([a-z])([A-Z])", r"\1 \2", tag)
    words = re.sub(r"[^A-Za-z0-9 ]+", " ", words)
    return " ".join(words.split())


def canonical_metric(raw: str) -> str:
    candidate = raw.strip()
    lower = candidate.lower()
    squashed = re.sub(r"[^a-z0-9]", "", lower)
    for token, metric in XBRL_TOKEN_MAP.items():
        if token in squashed:
            return metric
    for pattern, metric in METRIC_PATTERNS:
        if pattern.search(candidate):
            return metric
    return candidate


def parse_pdf_tables(content: bytes, nse_symbol: str, url: str, document_type: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if pdfplumber is None:
        return []
    try:
        with pdfplumber.open(BytesIO(content)) as pdf:
            for page in pdf.pages[:30]:
                try:
                    tables = page.extract_tables() or []
                except Exception:
                    continue
                for table in tables:
                    if not table or len(table) < 2:
                        continue
                    try:
                        frame = pd.DataFrame(table)
                        # Treat first row as header when it looks like one.
                        frame.columns = [str(c).strip() for c in frame.iloc[0].tolist()]
                        frame = frame.iloc[1:].reset_index(drop=True)
                    except Exception:
                        continue
                    parsed = parse_dataframe(frame, nse_symbol, url, f"{document_type}:pdf-table")
                    if parsed:
                        rows.extend(parsed)
    except Exception:
        return []
    return rows


def looks_numeric(value: str) -> bool:
    text = value.replace(",", "").replace("%", "").replace("(", "-").replace(")", "").strip()
    return bool(re.fullmatch(r"-?\d+(\.\d+)?", text))


def extract_numeric_tail(line: str) -> str:
    matches = re.findall(r"-?\d[\d,]*(?:\.\d+)?%?", line)
    if not matches:
        return ""
    # Prefer non-year numeric values over year tokens.
    cleaned = [m.strip(",") for m in matches]
    candidates = [m for m in cleaned if not re.fullmatch(r"(19\d{2}|20\d{2})", m)]
    return candidates[-1] if candidates else ""


def safe_decode(payload: bytes) -> str:
    for encoding in ("utf-8", "utf-16", "latin-1"):
        try:
            return payload.decode(encoding)
        except Exception:
            continue
    return ""


def looks_like_xml(text: str) -> bool:
    snippet = text.lstrip()[:200].lower()
    return snippet.startswith("<?xml") or "<xbrl" in snippet or "<html" not in snippet


def extract_year(label: Any) -> str:
    import re

    match = re.search(r"(19\d{2}|20\d{2})", str(label))
    return match.group(1) if match else ""


def normalize_url(url: str) -> str:
    if url.startswith("http"):
        return url
    if url.startswith("/"):
        return f"https://www.nseindia.com{url}"
    return url


def dedupe_docs(documents: list[dict[str, str]]) -> list[dict[str, str]]:
    seen: set[str] = set()
    output: list[dict[str, str]] = []
    for doc in documents:
        key = doc.get("url", "")
        if not key or key in seen:
            continue
        seen.add(key)
        output.append(doc)
    return output
