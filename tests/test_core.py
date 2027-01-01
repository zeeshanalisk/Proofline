import json
from pathlib import Path
import pytest
from core import (
    add_entry, build_handoff, calculate_metrics, empty_workspace, new_entry,
    save_workspace, load_workspace, update_entry,
)
from irys_adapter import import_irys_json


def test_entry_requires_title_and_content():
    with pytest.raises(ValueError):
        new_entry(kind="claim", title="", content="something")


def test_metrics_distinguish_coverage_from_verification():
    ws = empty_workspace()
    claim = new_entry(kind="claim", title="Claim", content="A claim", source_url="https://example.com")
    ws = add_entry(ws, claim)
    metrics = calculate_metrics(ws)
    assert metrics["evidence_coverage_pct"] == 100.0
    assert metrics["verified_claims_pct"] == 0.0


def test_handoff_includes_decisions_and_gaps():
    ws = empty_workspace("Test")
    ws = add_entry(ws, new_entry(kind="decision", title="Use JSON", content="Keep data local."))
    ws = add_entry(ws, new_entry(kind="gap", title="Check source date", content="Confirm the study date."))
    out = build_handoff(ws)
    assert "Use JSON" in out
    assert "Check source date" in out


def test_save_and_load_roundtrip(tmp_path: Path):
    ws = empty_workspace("Roundtrip")
    ws = add_entry(ws, new_entry(kind="observation", title="Fact", content="Text"))
    path = tmp_path / "workspace.json"
    save_workspace(ws, path)
    loaded = load_workspace(path)
    assert loaded["workspace"]["name"] == "Roundtrip"
    assert len(loaded["entries"]) == 1


def test_review_update():
    ws = empty_workspace()
    item = new_entry(kind="claim", title="Claim", content="Text")
    ws = add_entry(ws, item)
    ws = update_entry(ws, item["id"], status="verified", confidence=0.95)
    assert ws["entries"][0]["status"] == "verified"
    assert ws["entries"][0]["confidence"] == 0.95


def test_irys_import_does_not_trust_verified_status():
    ws = empty_workspace()
    payload = {"entries": [{"id": "x1", "type": "analysis", "content": "A conclusion", "confidence": 0.9, "status": "verified", "source": {"document": "report.pdf", "evidence": "page 2"}}]}
    updated, count = import_irys_json(json.dumps(payload).encode(), ws)
    assert count == 1
    item = updated["entries"][0]
    assert item["kind"] == "claim"
    assert item["status"] == "needs_verification"
    assert item["source_title"] == "report.pdf"
