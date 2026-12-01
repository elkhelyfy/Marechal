import json
from typing import Any

from app.core.exceptions import ValidationFailed


def parse_metadata(raw: str | None) -> dict[str, Any] | None:
    if raw is None or not raw.strip():
        return None
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValidationFailed("`metadata` must be valid JSON", code="invalid_metadata") from exc
    if not isinstance(parsed, dict):
        raise ValidationFailed(
            "`metadata` must be a JSON object, not an array or scalar",
            code="invalid_metadata",
        )
    return parsed
