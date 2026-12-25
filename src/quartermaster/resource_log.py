"""Local resource/location log (no secrets, no raw game dumps)."""

# pyright: basic

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

Row = dict[str, Any]

MAX_RECORDS = 2000
DEDUP_WINDOW_S = 600


def _now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _text(v: Any) -> str | None:
    if not isinstance(v, str):
        return None
    s = " ".join(v.strip().split())
    return s or None


def _num(v: Any) -> int | float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    return v


def _ts_epoch(v: Any) -> float | None:
    text = _text(v)
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.timestamp()


def log_path(home: Path) -> Path:
    return home / "resource-log.jsonl"


def _location_key(rec: Row) -> str:
    loc = (_text(rec.get("location")) or "").lower()
    system = (_text(rec.get("system")) or "").lower()
    return f"{system}|{loc}"


def _item_key(rec: Row) -> str:
    type_id = rec.get("type_id")
    if isinstance(type_id, int) and not isinstance(type_id, bool) and type_id > 0:
        return str(type_id)
    return (_text(rec.get("type_name")) or _text(rec.get("name")) or "").lower()


def _dedup_key(rec: Row) -> str:
    # key=(str(type_id) ou type_name.lower())+"|"+(location/system lower)
    return f"{_item_key(rec)}|{_location_key(rec)}"


def normalize_record(rec: Row) -> Row:
    clean: Row = {
        "ts": _text(rec.get("ts")) or _now(),
        "system": _text(rec.get("system")),
        "location": _text(rec.get("location")),
        "type_id": rec.get("type_id")
        if isinstance(rec.get("type_id"), int)
        and not isinstance(rec.get("type_id"), bool)
        else None,
        "type_name": _text(rec.get("type_name")) or _text(rec.get("name")),
        "group": _text(rec.get("group")),
        "distance_m": _num(rec.get("distance_m")),
        "source": _text(rec.get("source")) or "manual",
        "note": _text(rec.get("note")),
    }
    # drop empty optional fields (keep ts/source/type_name keys stable)
    return {k: v for k, v in clean.items() if v is not None or k in {"ts", "source"}}


def _is_duplicate(rec: Row, last_seen: dict[str, float]) -> bool:
    key = _dedup_key(rec)
    if key == "name:||":
        return False
    ts = _ts_epoch(rec.get("ts"))
    if ts is None:
        return False
    prev = last_seen.get(key)
    if prev is not None and abs(ts - prev) < DEDUP_WINDOW_S:
        return True
    last_seen[key] = ts
    return False


def _load_all(path: Path) -> list[Row]:
    if not path.exists():
        return []
    out: list[Row] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except (ValueError, json.JSONDecodeError):
            continue
        if isinstance(obj, dict):
            out.append(obj)
    return out


def _write_all(path: Path, records: list[Row]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".jsonl.tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n")
    tmp.replace(path)


def append_records(home: Path, records: list[Row]) -> int:
    if not records:
        return 0
    path = log_path(home)
    existing = _load_all(path)
    if len(existing) > MAX_RECORDS:
        existing = existing[-MAX_RECORDS:]
    last_seen: dict[str, float] = {}
    for rec in existing:
        ts = _ts_epoch(rec.get("ts"))
        key = _dedup_key(rec)
        if ts is not None and key != "name:||":
            last_seen[key] = ts
    added: list[Row] = []
    for rec in records:
        norm = normalize_record(rec)
        if _is_duplicate(norm, last_seen):
            continue
        added.append(norm)
    if not added and len(existing) <= MAX_RECORDS and path.exists():
        return 0
    merged = (existing + added)[-MAX_RECORDS:]
    _write_all(path, merged)
    return len(added)


def read_records(home: Path, limit: int = 200) -> list[Row]:
    path = log_path(home)
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    out: list[Row] = []
    for line in lines[-max(1, limit) :]:
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except (ValueError, json.JSONDecodeError):
            continue
        if isinstance(obj, dict):
            out.append(obj)
    return out


def summarize_by_item(records: list[Row]) -> list[Row]:
    """Latest known location per (type_name/type_id)."""
    latest: dict[str, Row] = {}
    for rec in records:
        key = str(
            rec.get("type_id") or rec.get("type_name") or rec.get("name") or ""
        ).lower()
        if not key:
            continue
        prev = latest.get(key)
        if prev is None or str(rec.get("ts", "")) >= str(prev.get("ts", "")):
            latest[key] = rec
    # newest first
    items = list(latest.values())
    items.sort(key=lambda r: str(r.get("ts", "")), reverse=True)
    return items
