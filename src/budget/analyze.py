"""Budget data assembly.

build_sections: Generic pass turning cell values and config into labeled row dicts.
build_summary: Domain pass assembling summary fields from config-declared mappings.
build_budget: Composes both into the final budget dict.
"""

import logging
import re
from typing import Any

import pandas as pd

logger = logging.getLogger(__name__)


def build_sections(
    cells_config: dict[str, dict[str, str]],
    cell_values: dict[str, float | None],
) -> dict[str, list[dict]]:
    """Convert cells_config and cell_values into labeled row dicts.

    Has no knowledge of what any label means.

    Args:
        cells_config: Mapping of section names to {label: cell_ref} dicts.
        cell_values: Mapping of cell references to their numeric values or None.

    Returns:
        A dict mapping each section name to a list of {label, cell, value} row
        dicts.
    """
    result: dict[str, list[dict]] = {}
    for section_name, labels in cells_config.items():
        section = []
        for label, cell_ref in labels.items():
            section.append(
                {
                    "label": label,
                    "cell": cell_ref,
                    "value": cell_values.get(cell_ref),
                }
            )
        result[section_name] = section
    return result


def pivot_on_account(df: pd.DataFrame) -> pd.DataFrame:
    """Pivot account balance records into a forward-filled time series.

    Args:
        df: DataFrame containing ``Date``, ``Account``, and ``Amount`` columns.

    Returns:
        A DataFrame indexed by ``Date`` with one column per ``Account``,
        forward-filled across missing dates.
    """
    df = df.copy()
    df["Date"] = pd.to_datetime(df["Date"])

    df = df.sort_values(["Account", "Date"])
    df = df.groupby(["Account", "Date"], as_index=False).last()

    pivot = df.pivot(index="Date", columns="Account", values="Amount")

    pivot = pivot.sort_index().ffill()
    return pivot


def build_summary(
    sections: dict[str, list[dict]],
    summary_config: dict[str, dict[str, str]],
) -> dict[str, float | None]:
    """Assemble summary fields from config-declared mappings.

    ``summary_config`` shape (from ``config.toml`` ``[summary]`` table)::

        [summary]
        net_income     = { section = "income",   label = "net_income" }
        total_expenses = { section = "expenses",  label = "total_expenses" }
        disposable     = { derived = "net_income - total_expenses" }

    Supports:
        - ``{ section, label }``: look up a value from a named section row.
        - ``{ derived }``: a simple ``A - B`` or ``A + B`` expression over other
          resolved summary fields (evaluated in declaration order, so list
          dependents after their inputs).

    Args:
        sections: Sectioned row dicts produced by :func:`build_sections`.
        summary_config: Mapping of summary field names to lookup or derived
            definitions.

    Returns:
        A dict of resolved summary field names to numeric values, omitting any
        fields that resolved to None.
    """
    # Build a flat label->value index across all sections for quick lookup
    label_index: dict[tuple[str, str], float | None] = {}
    for section_name, rows in sections.items():
        for row in rows:
            label_index[(section_name, row["label"])] = row["value"]

    resolved: dict[str, float | None] = {}

    for field_name, mapping in summary_config.items():
        if "derived" in mapping:
            resolved[field_name] = _evaluate_derived(mapping["derived"], resolved)
        elif "section" in mapping and "label" in mapping:
            key = (mapping["section"], mapping["label"])
            value = label_index.get(key)
            resolved[field_name] = value
        else:
            logger.warning(
                f"Summary field '{field_name}' has unrecognised mapping: {mapping}"
            )
            resolved[field_name] = None

    # Omit fields that resolved to None so callers can use .get() safely
    return {k: v for k, v in resolved.items() if v is not None}


def _evaluate_derived(
    expression: str,
    resolved: dict[str, float | None],
) -> float | None:
    """Evaluate a simple two-operand arithmetic expression.

    Args:
        expression: Arithmetic expression such as ``"a - b"`` or ``"a + b"``.
        resolved: Mapping of already-resolved summary field names to values.

    Returns:
        The evaluated float result, or None if any operand is None, division by
        zero occurs, or the expression cannot be parsed.
    """
    expression = expression.strip()
    match: re.Match[str] | None = re.fullmatch(
        r"([A-Za-z_][A-Za-z0-9_]*)\s*([+*/-])\s*([A-Za-z_][A-Za-z0-9_]*)",
        expression,
    )
    if match:
        left_key, op, right_key = match.groups()
        left = resolved.get(left_key)
        right = resolved.get(right_key)
        if left is None or right is None:
            return None
        if op == "-":
            return left - right
        if op == "+":
            return left + right
        if op == "*":
            return left * right
        if right == 0:
            logger.warning(
                "Cannot evaluate derived expression '%s': division by zero", expression
            )
            return None
        return left / right
    else:
        logger.warning(f"Could not evaluate derived expression: '{expression}'")
        return None


def build_budget(
    cells_config: dict[str, dict[str, str]],
    cell_values: dict[str, float | None],
    summary_config: dict[str, Any] | None = None,
) -> dict:
    """Compose sections and summary into the final budget dict.

    Args:
        cells_config: Mapping of section names to {label: cell_ref} dicts.
        cell_values: Mapping of cell references to their numeric values or None.
        summary_config: Optional mapping of summary field names to lookup or
            derived definitions. If absent, ``summary`` is an empty dict.

    Returns:
        A dict containing all section entries plus a ``"summary"`` key.
    """
    sections: dict[str, list[dict]] = build_sections(cells_config, cell_values)
    summary: dict[str, float | None] = (
        build_summary(sections, summary_config) if summary_config else {}
    )

    return {**sections, "summary": summary}
