import json
import re
from typing import Any

from app.core.errors import AppError

PATH_RE = re.compile(r"^\$?(?:\.[A-Za-z0-9_]+)+$|^[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)*$")
PLACEHOLDER_RE = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")
ALLOWED_PLACEHOLDERS = {
    "input",
    "session_id",
    "history",
    "decision",
    "checkpoint_id",
    "payload",
    "turn_index",
}


def validate_mapping(mapping: dict[str, Any] | None, *, field_name: str) -> dict[str, Any]:
    if mapping is None:
        return {}
    if not isinstance(mapping, dict):
        raise AppError("invalid_mapping", f"{field_name} must be an object", 400)
    raw = json.dumps(mapping)
    if any(token in raw for token in ("__", "eval", "exec", "import", "function", "=>")):
        raise AppError("invalid_mapping", "Mappings must be declarative JSON", 400)
    for match in PLACEHOLDER_RE.finditer(raw):
        if match.group(1) not in ALLOWED_PLACEHOLDERS:
            raise AppError(
                "invalid_mapping",
                f"Unknown placeholder {match.group(1)}",
                400,
            )
    for key in ("text_path", "session_id_path", "status_path", "hitl_payload_path", "outcome_path"):
        path = mapping.get(key)
        if path and not PATH_RE.match(str(path)):
            raise AppError("invalid_mapping", f"{key} must be a dot path", 400)
    return mapping


def extract_path(data: Any, path: str | None) -> Any:
    if not path or data is None:
        return None
    if not PATH_RE.match(path):
        raise AppError("invalid_mapping", "Response path must be a dot path", 400)
    cleaned = path[2:] if path.startswith("$.") else path[1:] if path.startswith("$") else path
    current = data
    for part in cleaned.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return None
    return current


def render_template(node: Any, values: dict[str, Any]) -> Any:
    if isinstance(node, str):
        stripped = node.strip()
        if stripped in {f"{{{{{name}}}}}" for name in ALLOWED_PLACEHOLDERS} or stripped in {
            f"{{{{ {name} }}}}" for name in ALLOWED_PLACEHOLDERS
        }:
            key = PLACEHOLDER_RE.fullmatch(stripped)
            if key:
                return values.get(key.group(1))
        if PLACEHOLDER_RE.search(node):

            def replace(match: re.Match[str]) -> str:
                value = values.get(match.group(1), "")
                if isinstance(value, (dict, list)):
                    return json.dumps(value)
                return "" if value is None else str(value)

            return PLACEHOLDER_RE.sub(replace, node)
        return node
    if isinstance(node, dict):
        return {key: render_template(value, values) for key, value in node.items()}
    if isinstance(node, list):
        return [render_template(item, values) for item in node]
    return node


def build_request_body(mapping: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
    template = mapping.get("body_template")
    if template is None:
        body: dict[str, Any] = {"message": values.get("input")}
        if values.get("session_id"):
            body["session_id"] = values["session_id"]
        if mapping.get("include_history") and values.get("history") is not None:
            body["history"] = values["history"]
        return body
    rendered = render_template(template, values)
    if not isinstance(rendered, dict):
        raise AppError("invalid_mapping", "body_template must render to an object", 400)
    return rendered
