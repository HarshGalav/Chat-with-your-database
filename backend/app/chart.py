"""Pick a chart from column types and row count. Plain rules, no LLM."""

from typing import Any

from app.runner import Column

MAX_BARS = 30


def suggest_chart(columns: list[Column], row_count: int) -> dict[str, Any]:
    kinds = [c.kind for c in columns]
    numbers = [c.name for c in columns if c.kind == "number"]
    if row_count == 1 and len(columns) == 1 and numbers:
        return {"type": "stat", "y": numbers[0]}
    if row_count < 2 or not numbers:
        return {"type": "table"}
    if "date" in kinds:
        x = columns[kinds.index("date")].name
        return {"type": "line", "x": x, "y": numbers[:3]}
    categories = [c.name for c in columns if c.kind in ("text", "boolean")]
    if categories and row_count <= MAX_BARS:
        return {"type": "bar", "x": categories[0], "y": numbers[:3]}
    return {"type": "table"}
