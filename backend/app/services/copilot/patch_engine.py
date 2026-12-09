"""Patch engine: applies allow-listed ops to a playbook version snapshot (dict)."""

import copy
import re
import uuid
from typing import Any

from app.core.exceptions import BadRequestException

# ── Allow-list ───────────────────────────────────────────────────────────────

ALLOWED_OPS: dict[str, list[str]] = {
    "communication_config.tone": ["set"],
    "communication_config.assistant_name": ["set"],
    "communication_config.response_length": ["set"],
    "communication_config.greeting_style": ["set"],
    "communication_config.language_preferences": ["set"],
    "communication_config.communication_restrictions": ["add", "remove", "replace"],
    "services_and_pricing": ["add", "update", "remove"],
    "business_policies": ["add", "update", "remove"],
    "qualification_config.target_fields": ["add", "update", "remove"],
    "qualification_config.max_questions_per_message": ["set"],
    "handoff_config.triggers": ["add", "remove", "replace"],
    "handoff_config.handoff_message": ["set"],
    "company_profile.operating_hours": ["set"],
    "company_profile.description": ["set"],
    "company_profile.target_customers": ["set"],
    "company_profile.locations": ["set"],
    "portfolio_items": ["add", "update", "remove"],
    "additional_knowledge": ["replace_section", "remove_section"],
}

MAX_OPS = 15
MAX_FIELD_LEN = 10_000  # characters for any string value


def validate_allow_list(ops: list[dict]) -> None:
    """Raise BadRequestException if any op violates the allow-list."""
    if len(ops) > MAX_OPS:
        raise BadRequestException(f"Too many ops ({len(ops)}); maximum is {MAX_OPS}.")
    for op_dict in ops:
        path = op_dict.get("path", "")
        op_name = op_dict.get("op", "")
        allowed = ALLOWED_OPS.get(path)
        if allowed is None:
            raise BadRequestException(f"Path '{path}' is not writable by the Copilot.")
        if op_name not in allowed:
            raise BadRequestException(
                f"Op '{op_name}' is not allowed on '{path}'. Allowed: {allowed}."
            )


def _get_nested(data: dict, path: str) -> Any:
    """Navigate a dot-separated path in a nested dict."""
    parts = path.split(".")
    cur: Any = data
    for p in parts:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(p)
    return cur


def _set_nested(data: dict, path: str, value: Any) -> None:
    """Set a value at a dot-separated path, creating intermediate dicts."""
    parts = path.split(".")
    cur = data
    for p in parts[:-1]:
        if p not in cur or not isinstance(cur[p], dict):
            cur[p] = {}
        cur = cur[p]
    cur[parts[-1]] = value


def apply_ops(snapshot: dict, ops: list[dict]) -> dict:
    """Apply a list of ops to a deep copy of snapshot. Returns the mutated copy.

    Raises BadRequestException on any op that cannot be applied cleanly.
    """
    result = copy.deepcopy(snapshot)

    for op_dict in ops:
        op_name: str = op_dict.get("op", "")
        path: str = op_dict.get("path", "")
        match_filter: dict | None = op_dict.get("match")
        value: Any = op_dict.get("value")

        # ── set ──────────────────────────────────────────────────────────────
        if op_name == "set":
            if isinstance(value, str) and len(value) > MAX_FIELD_LEN:
                raise BadRequestException(f"Value for '{path}' exceeds max length ({MAX_FIELD_LEN} chars).")
            _set_nested(result, path, value)

        # ── List-of-string ops (restrictions, triggers) ───────────────────
        elif op_name == "add" and "." in path:
            # e.g. communication_config.communication_restrictions or handoff_config.triggers
            current = _get_nested(result, path)
            if not isinstance(current, list):
                current = []
            if value not in current:
                current.append(value)
            _set_nested(result, path, current)

        elif op_name == "remove" and "." in path:
            current = _get_nested(result, path)
            if isinstance(current, list) and value in current:
                current.remove(value)
            _set_nested(result, path, current)

        elif op_name == "replace" and "." in path:
            current = _get_nested(result, path)
            if not isinstance(current, list):
                current = []
            match_val = match_filter.get("value") if match_filter else None
            if match_val and match_val in current:
                idx = current.index(match_val)
                current[idx] = value
            _set_nested(result, path, current)

        # ── Top-level list ops (services_and_pricing, business_policies, etc.) ─
        elif op_name == "add" and "." not in path:
            current = result.get(path)
            if not isinstance(current, list):
                current = []
            current.append(value)
            result[path] = current

        elif op_name == "update" and "." not in path:
            current = result.get(path, [])
            if not isinstance(current, list):
                raise BadRequestException(f"'{path}' is not a list.")
            if not match_filter:
                raise BadRequestException(f"'update' on '{path}' requires a 'match' filter.")
            match_key, match_val = next(iter(match_filter.items()))
            found = False
            for i, item in enumerate(current):
                if isinstance(item, dict) and item.get(match_key) == match_val:
                    current[i] = {**item, **value}
                    found = True
                    break
            if not found:
                raise BadRequestException(
                    f"No item found in '{path}' matching {match_filter}."
                )
            result[path] = current

        elif op_name == "remove" and "." not in path:
            current = result.get(path, [])
            if not isinstance(current, list):
                raise BadRequestException(f"'{path}' is not a list.")
            if not match_filter:
                raise BadRequestException(f"'remove' on '{path}' requires a 'match' filter.")
            match_key, match_val = next(iter(match_filter.items()))
            result[path] = [
                item for item in current
                if not (isinstance(item, dict) and item.get(match_key) == match_val)
            ]

        # ── additional_knowledge section ops ─────────────────────────────
        elif op_name == "replace_section":
            ak = result.get("additional_knowledge", "")
            source_id = match_filter.get("source_id") if match_filter else None
            heading = match_filter.get("heading") if match_filter else None
            if source_id:
                pattern = rf"<!-- source:{re.escape(source_id)} -->.*?<!-- /source:{re.escape(source_id)} -->"
                new_block = (
                    f"<!-- source:{source_id} -->\n"
                    f"## {value.get('heading', 'Section')}\n"
                    f"{value.get('content', '')}\n"
                    f"<!-- /source:{source_id} -->"
                )
                if re.search(pattern, ak, re.DOTALL):
                    ak = re.sub(pattern, new_block, ak, flags=re.DOTALL)
                else:
                    ak = f"{ak}\n\n{new_block}".strip()
            elif heading:
                pattern = rf"(^|\n)(#{1,4} {re.escape(heading)}.*?)(?=\n#|\Z)"
                replacement = f"\n## {heading}\n{value.get('content', '')}"
                if re.search(pattern, ak, re.DOTALL):
                    ak = re.sub(pattern, replacement, ak, flags=re.DOTALL)
                else:
                    ak = f"{ak}\n\n## {heading}\n{value.get('content', '')}".strip()
            result["additional_knowledge"] = ak

        elif op_name == "remove_section":
            ak = result.get("additional_knowledge", "")
            source_id = match_filter.get("source_id") if match_filter else None
            heading = match_filter.get("heading") if match_filter else None
            if source_id:
                pattern = rf"<!-- source:{re.escape(source_id)} -->.*?<!-- /source:{re.escape(source_id)} -->"
                ak = re.sub(pattern, "", ak, flags=re.DOTALL)
            elif heading:
                pattern = rf"(^|\n)#{1,4} {re.escape(heading)}.*?(?=\n#|\Z)"
                ak = re.sub(pattern, "", ak, flags=re.DOTALL)
            result["additional_knowledge"] = re.sub(r"\n{3,}", "\n\n", ak).strip()

        # ── qualification_config.max_questions_per_message ───────────────
        elif op_name == "set" and path == "qualification_config.max_questions_per_message":
            v = int(value)
            if v < 1 or v > 3:
                raise BadRequestException("max_questions_per_message must be between 1 and 3.")
            _set_nested(result, path, v)

    return result


def is_no_op(before: dict, after: dict) -> bool:
    """Return True if applying the ops produced no actual change."""
    import json
    return json.dumps(before, sort_keys=True) == json.dumps(after, sort_keys=True)
