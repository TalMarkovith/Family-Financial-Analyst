# tools/investments_editor.py
"""
Save fees and investment tracks for one product into the investments project's
source file (portfolio_data.json), then rebuild its summary and dashboard.

The data stays in that project; nothing is written to this repo. Every save:
validates, refuses if the file changed since it was loaded, keeps a timestamped
backup, writes atomically, and restores the previous file if the rebuild fails.
"""
import hashlib
import json
import logging
import math
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

log = logging.getLogger("investments_editor")

UNKNOWN_EXPOSURE = "פירוט מסלולים חסר"
EXPOSURES = [
    UNKNOWN_EXPOSURE, "מניות ארה״ב (מדד רחב)", "מניות ארה״ב (טכנולוגיה ושבבים)", "מדדי מניות גלובליים",
    "מסלול מניות (מנוהל)", "מניות ישראל", "מניות אירופה", "מניות יפן", "אג״ח ואשראי", "כספי (שקלי)",
    "מסלול כללי / מעורב",
]
MAX_FEE_PCT = 10.0      # no Israeli savings product charges close to this; catches 39 typed for 0.39
MAX_TEXT = 120
BUILD_TIMEOUT = 60


class EditError(Exception):
    """`code` is a translation key; `detail` is safe to show to the user."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(code)
        self.code, self.detail = code, detail


def source_path(summary_path) -> Path:
    return Path(summary_path).expanduser().parent / "portfolio_data.json"


def load_source(path: Path):
    """Return (data, version). The version is passed back to save_product."""
    try:
        raw = Path(path).read_bytes()
        data = json.loads(raw)
        if not isinstance(data["savings"], list):
            raise ValueError("savings is not a list")
    except (OSError, ValueError, KeyError, TypeError) as e:
        log.warning("investments source unreadable (%s)", type(e).__name__)
        raise EditError("e_source") from None
    return data, hashlib.sha256(raw).hexdigest()


def track_rows(product: dict) -> list:
    """Tracks as the form shows them: percentages, whichever way they are stored."""
    bal = product.get("balance") or 0
    return [{"name": t["name"],
             "pct": round((t["pct"] if "pct" in t else (t["amount"] / bal if bal else 0)) * 100, 2),
             "exposure": t.get("exposure", UNKNOWN_EXPOSURE)} for t in product.get("tracks") or []]


def _text(v) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ""
    v = " ".join(str(v).split())
    if len(v) > MAX_TEXT:
        raise EditError("e_text")
    return v


def _number(v, code: str, low: float, high: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not low <= v <= high:
        raise EditError(code)
    return float(v)


def clean_tracks(rows) -> list:
    """Validate form rows. Fully empty rows are dropped; under 100% is allowed (the rest is unknown)."""
    out = []
    for r in rows:
        name, exposure, pct = _text(r.get("name")), _text(r.get("exposure")), r.get("pct")
        empty_pct = pct is None or (isinstance(pct, float) and math.isnan(pct))
        if not name and empty_pct:
            continue
        if not name:
            raise EditError("e_track_name")
        pct = _number(None if empty_pct else pct, "e_track_pct", 0.01, 100)
        exposure = exposure or UNKNOWN_EXPOSURE
        if exposure not in EXPOSURES:
            raise EditError("e_exposure", name)
        out.append({"name": name, "pct": round(pct, 2), "exposure": exposure})
    if len({t["name"] for t in out}) != len(out):
        raise EditError("e_track_dup")
    total = sum(t["pct"] for t in out)
    if total > 100.05:
        raise EditError("e_track_sum", f"{total:.2f}%")
    return out


def apply_edit(product: dict, fee_acc_pct, fee_dep_pct, fee_source, tracks, tracks_source, today: str) -> list:
    """Update `product` in place and return the names of the changed fields.

    Untouched values keep their stored form, so exact ₪ track amounts survive a
    fee-only edit. When a value changes but its source text does not, the old
    source no longer applies and is replaced.
    """
    changed = []
    manual = f"הוזן ידנית, {today}"

    def source(field, text, value_changed):
        text, old = _text(text), product.get(field, "")
        new = manual if value_changed and text in ("", old) else text
        if new != old:
            product[field] = new
            changed.append(field)

    fees = {"fee_acc": _number(fee_acc_pct, "e_fee", 0, MAX_FEE_PCT - 0.0001),
            "fee_dep": _number(fee_dep_pct, "e_fee", 0, MAX_FEE_PCT - 0.0001)}
    tracks = clean_tracks(tracks)
    fee_changed = False
    for k, pct in fees.items():
        if abs(pct - (product.get(k) or 0) * 100) > 1e-6:
            product[k] = round(pct / 100, 6)
            changed.append(k)
            fee_changed = True
    source("fee_source", fee_source, fee_changed)
    tracks_changed = tracks != track_rows(product)
    if tracks_changed:
        # 100% typed as 33.33 x 3 or 33.34 x 3 must not exceed the balance after rounding
        scale = max(1.0, sum(t["pct"] for t in tracks) / 100)
        product["tracks"] = [{"name": t["name"], "pct": round(t["pct"] / 100 / scale, 6),
                              "exposure": t["exposure"]} for t in tracks]
        changed.append("tracks")
    source("tracks_source", tracks_source, tracks_changed)
    return changed


def _write_atomic(path: Path, raw: bytes):
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with open(tmp, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def rebuild(path: Path):
    """Run the investments project's own build script."""
    root = Path(path).parent.parent
    script = root / "scripts" / "build_all.py"
    if not script.is_file():
        raise EditError("e_build")
    try:
        res = subprocess.run([sys.executable, str(script)], cwd=root, capture_output=True, timeout=BUILD_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        raise EditError("e_build") from None
    if res.returncode:
        log.error("investments rebuild failed (exit %s)", res.returncode)  # output may hold balances
        raise EditError("e_build")


def save_product(path, version: str, product_id: str, *, fee_acc_pct, fee_dep_pct, fee_source,
                 tracks, tracks_source, now=None, build=rebuild) -> list:
    """Apply one product's edit. Returns the changed fields ([] when nothing changed)."""
    path, now = Path(path), now or datetime.now()
    data, current = load_source(path)
    if current != version:
        raise EditError("e_conflict")
    product = next((s for s in data["savings"] if s.get("id") == product_id), None)
    if product is None:
        raise EditError("e_conflict")
    changed = apply_edit(product, fee_acc_pct, fee_dep_pct, fee_source, tracks, tracks_source,
                         now.strftime("%d/%m/%Y"))
    if not changed:
        return []
    old = path.read_bytes()
    try:
        backup = path.with_name(f"{path.stem}.backup_{now:%Y%m%d_%H%M%S_%f}.json")
        backup.write_bytes(old)
        _write_atomic(path, json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))
    except OSError:
        raise EditError("e_write") from None
    try:
        build(path)
    except EditError:
        _write_atomic(path, old)
        try:
            build(path)  # outputs may be half new: bring them back in line with the restored data
        except EditError:
            log.error("rebuild after restore failed too")
        log.warning("investments edit rolled back: product=%s", product_id)
        raise
    log.info("investments edit saved: product=%s fields=%s", product_id, ",".join(changed))
    return changed
