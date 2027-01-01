"""Import adapter for JSON/JSONL state exported by Irys Stateful Swarms.

This is an interoperability layer, not a reimplementation of the Irys runtime.
The importer is deliberately conservative: it preserves source fields and marks
imported records as needing verification unless their status is explicitly safe.
"""
from __future__ import annotations
import json
from typing import Any
from core import KINDS, STATUSES, validate_workspace

TYPE_MAP = {
    "observation": "observation", "claim": "claim", "analysis": "claim",
    "calculation": "calculation", "strategy": "strategy", "gap": "gap",
    "question": "question", "target": "question", "constraint": "observation",
    "decision": "decision", "evidence": "observation",
}


def _records_from_object(obj: Any) -> list[dict[str, Any]]:
    if isinstance(obj, list):
        out: list[dict[str, Any]] = []
        for item in obj:
            out.extend(_records_from_object(item))
        return out
    if not isinstance(obj, dict):
        return []
    for key in ("entries", "claims", "observations", "findings", "blackboard", "items", "records"):
        value = obj.get(key)
        if isinstance(value, (list, dict)):
            records = _records_from_object(value)
            if records:
                return records
    # A typed state entry is recognized by type + a meaningful text field.
    if any(k in obj for k in ("type", "kind", "entry_type")) and any(k in obj for k in ("content", "text", "description", "claim")):
        return [obj]
    # Some Irys snapshots group claims by ID or name.
    out = []
    for value in obj.values():
        if isinstance(value, (list, dict)):
            out.extend(_records_from_object(value))
    return out


def import_irys_json(raw: bytes, workspace: dict[str, Any]) -> tuple[dict[str, Any], int]:
    try:
        parsed = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"The uploaded file is not valid UTF-8 JSON: {exc}") from exc
    records = _records_from_object(parsed)
    if not records:
        raise ValueError("No recognizable typed entries were found in this JSON. Try an Irys blackboard/state snapshot.")
    result = validate_workspace(workspace)
    known = {e["id"] for e in result["entries"]}
    imported = 0
    for item in records:
        raw_type = str(item.get("kind") or item.get("type") or item.get("entry_type") or "observation").lower()
        kind = TYPE_MAP.get(raw_type, "observation")
        if kind not in KINDS:
            kind = "observation"
        content = str(item.get("content") or item.get("text") or item.get("description") or item.get("claim") or "").strip()
        if not content:
            continue
        source = item.get("source") if isinstance(item.get("source"), dict) else {}
        source_title = str(item.get("source_title") or source.get("document") or source.get("url") or "")
        source_url = str(item.get("source_url") or source.get("url") or item.get("url") or "")
        source_excerpt = str(item.get("source_excerpt") or source.get("evidence") or item.get("evidence") or "")
        eid = str(item.get("id") or "")
        if not eid or eid in known:
            import uuid
            eid = "irys-" + uuid.uuid4().hex[:10]
        known.add(eid)
        try:
            confidence = max(0.0, min(1.0, float(item.get("confidence", 0.5))))
        except (TypeError, ValueError):
            confidence = 0.5
        status = str(item.get("status") or "needs_verification")
        if status not in STATUSES or status == "verified":
            # Import never upgrades a claim to verified: the receiving reviewer must do so.
            status = "needs_verification"
        result["entries"].append({
            "id": eid, "kind": kind,
            "title": str(item.get("title") or item.get("name") or content[:100]),
            "content": content, "source_title": source_title, "source_url": source_url,
            "source_excerpt": source_excerpt, "confidence": confidence,
            "status": status, "supports": list(item.get("supports") or []),
            "disputes": list(item.get("disputes") or []),
            "notes": "Imported from Irys-compatible state. Verify source and status before relying on this item.",
            "origin": "irys-stateful-swarms-import",
            "created_at": str(item.get("created_at") or item.get("timestamp") or ""),
            "updated_at": "",
        })
        imported += 1
    result["workspace"]["updated_at"] = ""
    return validate_workspace(result), imported
