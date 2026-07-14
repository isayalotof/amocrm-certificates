"""Разбор полезной нагрузки вебхука AmoCRM (чистые функции — легко тестировать)."""

import re
from typing import Any

_LEAD_KEY_RE = re.compile(r"^leads\[(?:add|status|update)\]\[\d+\]\[id\]$")


def extract_lead_id(payload: dict[str, Any]) -> str | None:
    """Достаёт ID сделки из form-encoded или JSON тела вебхука AmoCRM."""
    if not isinstance(payload, dict):
        return None

    # Плоский form-encoded формат: leads[add][0][id]=123
    for key, value in payload.items():
        if isinstance(key, str) and _LEAD_KEY_RE.match(key) and value:
            return str(value)

    # Вложенный JSON формат: {"leads": {"add": [{"id": 123}]}}
    leads = payload.get("leads")
    if isinstance(leads, dict):
        for event in ("add", "status", "update"):
            items = leads.get(event)
            if isinstance(items, list) and items and isinstance(items[0], dict):
                lead_id = items[0].get("id")
                if lead_id:
                    return str(lead_id)
    return None
