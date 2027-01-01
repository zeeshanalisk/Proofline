"""Core domain logic for Proofline: a local-first evidence and handoff ledger."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
import json
import uuid

SCHEMA_VERSION = 1
KINDS = {"observation", "claim", "decision", "question", "gap", "calculation", "strategy"}
STATUSES = {"draft", "needs_verification", "verified", "disputed", "superseded", "open"}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_entry(
    *, kind: str, title: str, content: str, source_title: str = "",
    source_url: str = "", source_excerpt: str = "", confidence: float = 0.5,
    status: str | None = None, supports: list[str] | None = None,
    disputes: list[str] | None = None, notes: str = "", origin: str = "manual",
) -> dict[str, Any]:
    if kind not in KINDS:
        raise ValueError(f"Unsupported kind: {kind}")
    if not title.strip() or not content.strip():
        raise ValueError("Title and content are required.")
    if not 0 <= float(confidence) <= 1:
        raise ValueError("Confidence must be between 0 and 1.")
    default_status = "open" if kind in {"question", "gap"} else "needs_verification"
    if status is None:
        status = default_status
    if status not in STATUSES:
        raise ValueError(f"Unsupported status: {status}")
    return {
        "id": uuid.uuid4().hex[:12],
        "kind": kind,
        "title": title.strip(),
        "content": content.strip(),
        "source_title": source_title.strip(),
        "source_url": source_url.strip(),
        "source_excerpt": source_excerpt.strip(),
        "confidence": round(float(confidence), 2),
        "status": status,
        "supports": list(supports or []),
        "disputes": list(disputes or []),
        "notes": notes.strip(),
        "origin": origin,
        "created_at": utc_now(),
        "updated_at": utc_now(),
    }


def empty_workspace(name: str = "My Proofline Workspace") -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "workspace": {"name": name, "created_at": utc_now(), "updated_at": utc_now()},
        "entries": [],
    }


def validate_workspace(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError("Workspace must be a JSON object.")
    entries = data.get("entries", [])
    if not isinstance(entries, list):
        raise ValueError("Workspace 'entries' must be a list.")
    cleaned = empty_workspace()
    meta = data.get("workspace") if isinstance(data.get("workspace"), dict) else {}
    cleaned["workspace"].update({k: v for k, v in meta.items() if k in {"name", "created_at", "updated_at"}})
    seen: set[str] = set()
    for item in entries:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind", item.get("type", "observation"))).lower()
        if kind not in KINDS:
            kind = "observation"
        title = str(item.get("title") or item.get("name") or item.get("content") or "Imported item")[:180]
        content = str(item.get("content") or item.get("text") or item.get("description") or title)
        eid = str(item.get("id") or uuid.uuid4().hex[:12])
        if eid in seen:
            eid = uuid.uuid4().hex[:12]
        seen.add(eid)
        status = str(item.get("status", "needs_verification"))
        if status not in STATUSES:
            status = "needs_verification"
        try:
            confidence = max(0.0, min(1.0, float(item.get("confidence", 0.5))))
        except (TypeError, ValueError):
            confidence = 0.5
        cleaned["entries"].append({
            "id": eid, "kind": kind, "title": title, "content": content,
            "source_title": str(item.get("source_title") or item.get("source", {}).get("document", "") if isinstance(item.get("source"), dict) else item.get("source_title", "")),
            "source_url": str(item.get("source_url") or item.get("url") or ""),
            "source_excerpt": str(item.get("source_excerpt") or item.get("evidence") or ""),
            "confidence": confidence, "status": status,
            "supports": list(item.get("supports") or []),
            "disputes": list(item.get("disputes") or []),
            "notes": str(item.get("notes") or ""),
            "origin": str(item.get("origin") or "import"),
            "created_at": str(item.get("created_at") or item.get("timestamp") or utc_now()),
            "updated_at": str(item.get("updated_at") or utc_now()),
        })
    cleaned["workspace"]["updated_at"] = utc_now()
    return cleaned


def load_workspace(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    if not p.exists():
        return empty_workspace()
    try:
        return validate_workspace(json.loads(p.read_text(encoding="utf-8")))
    except (json.JSONDecodeError, OSError) as exc:
        raise ValueError(f"Could not read workspace JSON: {exc}") from exc


def save_workspace(data: dict[str, Any], path: str | Path) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    valid = validate_workspace(data)
    valid["workspace"]["updated_at"] = utc_now()
    temp = p.with_suffix(p.suffix + ".tmp")
    temp.write_text(json.dumps(valid, indent=2, ensure_ascii=False), encoding="utf-8")
    temp.replace(p)


def add_entry(workspace: dict[str, Any], entry: dict[str, Any]) -> dict[str, Any]:
    result = validate_workspace(workspace)
    if any(x["id"] == entry["id"] for x in result["entries"]):
        raise ValueError("An entry with this ID already exists.")
    result["entries"].append(entry)
    result["workspace"]["updated_at"] = utc_now()
    return result


def update_entry(workspace: dict[str, Any], entry_id: str, **changes: Any) -> dict[str, Any]:
    result = validate_workspace(workspace)
    allowed = {"title", "content", "source_title", "source_url", "source_excerpt", "confidence", "status", "supports", "disputes", "notes"}
    for entry in result["entries"]:
        if entry["id"] == entry_id:
            for key, value in changes.items():
                if key in allowed:
                    entry[key] = value
            entry["updated_at"] = utc_now()
            result["workspace"]["updated_at"] = utc_now()
            return result
    raise KeyError(f"Entry not found: {entry_id}")


def calculate_metrics(workspace: dict[str, Any]) -> dict[str, int | float]:
    entries = workspace.get("entries", [])
    claims = [e for e in entries if e.get("kind") == "claim" and e.get("status") != "superseded"]
    supported_claims = [e for e in claims if e.get("supports") or e.get("source_url") or e.get("source_title")]
    verified_claims = [e for e in claims if e.get("status") == "verified"]
    gaps = [e for e in entries if e.get("kind") in {"gap", "question"} and e.get("status") in {"open", "needs_verification", "draft"}]
    disputed = [e for e in entries if e.get("status") == "disputed"]
    return {
        "total_entries": len(entries),
        "claims": len(claims),
        "evidence_coverage_pct": round(100 * len(supported_claims) / len(claims), 1) if claims else 0.0,
        "verified_claims_pct": round(100 * len(verified_claims) / len(claims), 1) if claims else 0.0,
        "open_gaps": len(gaps),
        "disputed_items": len(disputed),
    }


def build_handoff(workspace: dict[str, Any]) -> str:
    entries = workspace.get("entries", [])
    name = workspace.get("workspace", {}).get("name", "Proofline workspace")
    decisions = [e for e in entries if e.get("kind") == "decision" and e.get("status") != "superseded"]
    todo = [e for e in entries if e.get("status") in {"open", "needs_verification", "disputed", "draft"}]
    lines = [f"# Handoff brief: {name}", "", f"Generated: {utc_now()}", "", "## Decisions to preserve"]
    if decisions:
        for e in decisions:
            lines.append(f"- **{e['title']}** [{e['status']}]: {e['content']}")
    else:
        lines.append("- No active decisions recorded.")
    lines.extend(["", "## Open verification and gaps"])
    if todo:
        for e in todo:
            lines.append(f"- **{e['title']}** ({e['kind']}, {e['status']}): {e['content']}")
            if e.get("source_url"):
                lines.append(f"  - Source: {e['source_url']}")
    else:
        lines.append("- No open items recorded.")
    lines.extend(["", "## Evidence-linked claims"])
    for e in [x for x in entries if x.get("kind") == "claim"]:
        support = ", ".join(e.get("supports", [])) or (e.get("source_title") or e.get("source_url") or "No linked source recorded")
        lines.append(f"- **{e['title']}** [{e['status']}; confidence {e.get('confidence', 0):.0%}] - {support}")
    lines.extend(["", "## Handoff rule", "Do not treat a draft, unverified, disputed, or source-less claim as established fact. Re-check source freshness before acting."])
    return "\n".join(lines)


def to_markdown(workspace: dict[str, Any]) -> str:
    lines = [f"# {workspace.get('workspace', {}).get('name', 'Proofline export')}", ""]
    for e in workspace.get("entries", []):
        lines += [f"## {e['title']}", f"- Type: {e['kind']}", f"- Status: {e['status']}", f"- Confidence: {e.get('confidence', 0):.0%}", f"- Source: {e.get('source_title') or e.get('source_url') or 'Not recorded'}", "", e['content'], ""]
        if e.get("source_excerpt"):
            lines += [f"> {e['source_excerpt']}", ""]
        if e.get("notes"):
            lines += [f"Notes: {e['notes']}", ""]
    return "\n".join(lines)
