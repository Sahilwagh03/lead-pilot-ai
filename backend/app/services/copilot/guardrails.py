"""Guardrails for the Copilot: fact-checking, safety checks, and visibility warnings."""

import re
from typing import Any

FORBIDDEN_PATTERNS = [
    r"collect.*card.*detail",
    r"credit card",
    r"cvv",
    r"card number",
    r"we are human",
    r"i am a (human|person|real person)",
    r"fake discount",
    r"guaranteed.*result",
]

PLACEHOLDER_PATTERNS = [
    r"\[PDF Document:",
    r"\[DOCX Document:",
    r"\[Empty or unreadable content",
]


def check_safety(ops: list[dict]) -> list[str]:
    """Return a list of safety violation descriptions (empty if clean)."""
    violations = []
    for op in ops:
        value = op.get("value", "")
        text = str(value).lower() if value else ""
        for pattern in FORBIDDEN_PATTERNS:
            if re.search(pattern, text, re.IGNORECASE):
                violations.append(
                    f"Op on '{op.get('path')}' contains prohibited content matching '{pattern}'."
                )
    return violations


def check_visibility(
    ops: list[dict],
    additional_knowledge: str,
    max_chars_structured: int = 3000,
    max_chars_flat: int = 6000,
    has_structured: bool = True,
) -> list[str]:
    """Return warnings for ops that target text beyond the truncation point."""
    warnings = []
    limit = max_chars_structured if has_structured else max_chars_flat
    visible_ak = additional_knowledge[:limit]

    for op in ops:
        if op.get("path") != "additional_knowledge":
            continue
        match_filter = op.get("match") or {}
        source_id = match_filter.get("source_id")
        heading = match_filter.get("heading")
        if source_id:
            marker = f"<!-- source:{source_id} -->"
            if marker not in visible_ak and marker in additional_knowledge:
                warnings.append(
                    f"⚠ The section targeted by source:{source_id} is beyond the AI's current "
                    "knowledge window and is not visible to the AI."
                )
        elif heading:
            if heading not in visible_ak and heading in additional_knowledge:
                warnings.append(
                    f"⚠ Section '## {heading}' is beyond the AI's current knowledge window."
                )
    return warnings


def has_placeholder_content(additional_knowledge: str) -> bool:
    """Return True if additional_knowledge contains old placeholder text."""
    for pattern in PLACEHOLDER_PATTERNS:
        if re.search(pattern, additional_knowledge):
            return True
    return False
