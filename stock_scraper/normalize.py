from __future__ import annotations

from typing import Any


def rows_from_payload(payload: Any) -> list[dict[str, Any]]:
    if payload is None:
        return []
    if isinstance(payload, list):
        return [flatten(row) for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        for key in ("data", "Table", "Table1", "rows", "result"):
            value = payload.get(key)
            if isinstance(value, list):
                return [flatten(row) for row in value if isinstance(row, dict)]
        return [flatten(payload)]
    return [{"value": payload}]


def flatten(value: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    output: dict[str, Any] = {}
    for key, item in value.items():
        name = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(item, dict):
            output.update(flatten(item, name))
        elif isinstance(item, list):
            output[name] = "; ".join(str(entry) for entry in item)
        else:
            output[name] = item
    return output


def apply_limit(rows: list[dict[str, Any]], limit: int | None) -> list[dict[str, Any]]:
    if limit is None:
        return rows
    return rows[:limit]
