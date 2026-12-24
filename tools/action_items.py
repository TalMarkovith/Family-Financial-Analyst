# tools/action_items.py
"""
The family's action items: questions and reminders for the insurance agent, and
the user's own tasks. Stored as action_items.json next to portfolio_data.json in
the investments project; nothing is written to this repo.
"""
import hashlib
import json
import logging
import re
from datetime import date, datetime
from pathlib import Path

from tools.investments_editor import EditError, _write_atomic

log = logging.getLogger("action_items")

KINDS = ["question", "reminder", "mine"]
STATUSES = ["open", "sent", "done"]
FIELDS = ["text", "topic", "kind", "status", "urgent", "due", "answer"]
MAX_LEN = {"text": 400, "topic": 60, "answer": 600}
LONG_NUMBER = re.compile(r"\d(?:[ -]?\d){6,}")  # ID, account, policy and phone numbers; amounts use commas
ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")


def items_path(summary_path) -> Path:
    return Path(summary_path).expanduser().parent / "action_items.json"


def load_items(path):
    """Return (items, version). A missing file is an empty list with version ""."""
    try:
        raw = Path(path).read_bytes()
    except FileNotFoundError:
        return [], ""
    except OSError:
        raise EditError("a_source") from None
    try:
        items = clean_items(json.loads(raw)["items"])
    except (ValueError, KeyError, TypeError, AttributeError, EditError) as e:
        log.warning("action items unreadable (%s)", type(e).__name__)
        raise EditError("a_source") from None
    return items, hashlib.sha256(raw).hexdigest()


def _blank(v) -> bool:
    return v is None or v != v or (isinstance(v, str) and not v.strip())  # v != v: NaN and NaT


def _due(v):
    if _blank(v):
        return None
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    try:
        return date.fromisoformat(str(v)[:10]).isoformat()
    except ValueError:
        raise EditError("a_due") from None


def clean_items(rows) -> list:
    """Validate rows, drop the empty ones, and sort: open first, then urgent, then by due date."""
    out = []
    for r in rows:
        item = {k: "" if _blank(r.get(k)) else " ".join(str(r[k]).split()) for k in MAX_LEN}
        if not any(item.values()):
            continue
        if not item["text"]:
            raise EditError("a_text")
        for k, limit in MAX_LEN.items():
            if len(item[k]) > limit:
                raise EditError("a_long", item["text"][:40])
            if LONG_NUMBER.search(ISO_DATE.sub("", item[k])):
                raise EditError("a_number")
        item["kind"] = KINDS[0] if _blank(r.get("kind")) else r["kind"]
        item["status"] = STATUSES[0] if _blank(r.get("status")) else r["status"]
        if item["kind"] not in KINDS or item["status"] not in STATUSES:
            raise EditError("a_choice")
        item["urgent"] = False if _blank(r.get("urgent")) else bool(r["urgent"])
        item["due"] = _due(r.get("due"))
        out.append({k: item[k] for k in FIELDS})
    return sorted(out, key=lambda i: (STATUSES.index(i["status"]), not i["urgent"], i["due"] or "9999"))


def save_items(path, version: str, rows) -> bool:
    """Save all rows. Returns False when nothing changed. The previous file is kept as a backup."""
    path = Path(path)
    items = clean_items(rows)
    old, current = load_items(path)
    if current != version:
        raise EditError("e_conflict")
    if items == old:
        return False
    try:
        if current:
            _write_atomic(path.with_name(f"{path.stem}.backup.json"), path.read_bytes())
        _write_atomic(path, json.dumps({"items": items}, ensure_ascii=False, indent=2).encode("utf-8"))
    except OSError:
        raise EditError("e_write") from None
    log.info("action items saved: %d items", len(items))
    return True


def agent_message(items, greeting: str, headings: dict) -> str:
    """The items not yet sent to the agent, as text ready to paste. The user's own tasks are left out."""
    parts, n = [greeting], 0
    for kind in ("question", "reminder"):
        todo = [i for i in items if i["kind"] == kind and i["status"] == "open"]
        if todo:
            parts += ["", headings[kind]]
        for i in todo:
            n += 1
            parts.append(f"{n}. {i['topic'] + ': ' if i['topic'] else ''}{i['text']}")
    return "\n".join(parts) if n else ""
