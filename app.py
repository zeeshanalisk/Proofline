from __future__ import annotations
import json
import os
from pathlib import Path
import streamlit as st
import pandas as pd
from core import (
    KINDS, STATUSES, add_entry, build_handoff, calculate_metrics, empty_workspace,
    load_workspace, new_entry, save_workspace, to_markdown, update_entry,
)
from irys_adapter import import_irys_json
from mcp_client import IrysBlackboardMCPClient, MCPError, tool_argument_template

st.set_page_config(page_title="Proofline | Evidence-first AI work", page_icon="🧭", layout="wide")
st.markdown("""
<style>
.block-container {padding-top: 1.5rem; padding-bottom: 3rem; max-width: 1180px;}
.hero {padding: 1.4rem 1.6rem; border: 1px solid rgba(120,130,150,.22); border-radius: 16px; background: linear-gradient(120deg, rgba(68,115,180,.12), rgba(70,160,140,.07));}
.hero-kicker {font-size: .75rem; letter-spacing: .15em; font-weight: 700; opacity: .72;}
.hero-title {font-size: 2.15rem; font-weight: 800; margin: .15rem 0 .3rem 0;}
.hero-sub {font-size: 1rem; opacity: .82;}
.small-muted {opacity: .68; font-size: .82rem;}
div[data-testid="stMetric"] {border:1px solid rgba(120,130,150,.2); padding:.8rem; border-radius:12px;}
</style>
<div class="hero">
  <div class="hero-kicker">EVIDENCE-FIRST WORKSPACE</div>
  <div class="hero-title">Proofline</div>
  <div class="hero-sub">Keep the evidence, decisions and unresolved questions behind AI-generated work - not just the final answer.</div>
</div>
""", unsafe_allow_html=True)

storage_dir = Path(os.environ.get("PROOFLINE_DATA_DIR", ".proofline"))
storage_path = storage_dir / "workspace.json"
if "workspace" not in st.session_state:
    try:
        st.session_state.workspace = load_workspace(storage_path)
    except ValueError as exc:
        st.error(str(exc))
        st.session_state.workspace = empty_workspace()

ws = st.session_state.workspace
entries = ws["entries"]

with st.sidebar:
    st.markdown("### Workspace")
    ws_name = st.text_input("Workspace name", value=ws["workspace"].get("name", "My Proofline Workspace"))
    if ws_name != ws["workspace"].get("name"):
        ws["workspace"]["name"] = ws_name
        st.session_state.workspace = ws
        save_workspace(ws, storage_path)
    st.caption("Local-first storage. Your workspace is saved as JSON on this machine.")
    if st.button("Save workspace", use_container_width=True):
        save_workspace(st.session_state.workspace, storage_path)
        st.success("Saved locally.")
    st.divider()
    st.markdown("**Workflow**")
    st.caption("Capture → Link evidence → Verify → Hand off")
    st.caption("No model/API key required. Proofline records and audits human-reviewed work; it does not claim to fact-check sources automatically.")

ws = st.session_state.workspace
entries = ws["entries"]
metrics = calculate_metrics(ws)

tabs = st.tabs(["Overview", "Evidence board", "Add record", "Handoff brief", "Irys import / Export", "Live Irys MCP"])

with tabs[0]:
    st.subheader("Workspace health")
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Records", metrics["total_entries"])
    c2.metric("Claims", metrics["claims"])
    c3.metric("Evidence coverage", f"{metrics['evidence_coverage_pct']}%")
    c4.metric("Verified claims", f"{metrics['verified_claims_pct']}%")
    c5.metric("Open gaps", metrics["open_gaps"])
    st.caption("Coverage means a claim has at least one linked record or source field. It is not a judgement that the evidence is sufficient.")
    if not entries:
        st.info("Your ledger is empty. Add a claim, evidence item, decision or open question - or load the sample workspace to explore the workflow.")
        sample_path = Path(__file__).parent / "sample_data" / "demo_workspace.json"
        if st.button("Load sample workspace"):
            st.session_state.workspace = load_workspace(sample_path)
            save_workspace(st.session_state.workspace, storage_path)
            st.rerun()
    else:
        left, right = st.columns([1.4, 1])
        with left:
            st.markdown("#### Recent records")
            recent = sorted(entries, key=lambda x: x.get("updated_at", ""), reverse=True)[:8]
            for e in recent:
                st.markdown(f"**{e['title']}**  \n`{e['kind']}` · `{e['status']}` · confidence {e.get('confidence', 0):.0%}")
        with right:
            st.markdown("#### Review signals")
            st.metric("Disputed items", metrics["disputed_items"])
            unverified = sum(1 for e in entries if e.get("status") in {"draft", "needs_verification"})
            st.metric("Needs review", unverified)
            st.metric("Open questions + gaps", metrics["open_gaps"])

with tabs[1]:
    st.subheader("Evidence board")
    if not entries:
        st.info("No records yet. Use Add record or import a Stateful Swarms snapshot.")
    else:
        f1, f2, f3 = st.columns([1, 1, 1.3])
        kind_filter = f1.selectbox("Type", ["All"] + sorted(KINDS))
        status_filter = f2.selectbox("Status", ["All"] + sorted(STATUSES))
        search = f3.text_input("Search title or content")
        visible = entries
        if kind_filter != "All":
            visible = [e for e in visible if e["kind"] == kind_filter]
        if status_filter != "All":
            visible = [e for e in visible if e["status"] == status_filter]
        if search.strip():
            q = search.lower()
            visible = [e for e in visible if q in e["title"].lower() or q in e["content"].lower()]
        if visible:
            frame = pd.DataFrame([{
                "ID": e["id"], "Title": e["title"], "Type": e["kind"], "Status": e["status"],
                "Confidence": f"{e.get('confidence', 0):.0%}",
                "Source": e.get("source_title") or e.get("source_url") or "Not recorded",
            } for e in visible])
            st.dataframe(frame, hide_index=True, use_container_width=True)
            selected_id = st.selectbox("Open a record to review", [e["id"] for e in visible], format_func=lambda x: next(e["title"] for e in visible if e["id"] == x))
            record = next(e for e in entries if e["id"] == selected_id)
            with st.expander("Record details and review controls", expanded=True):
                st.markdown(f"**{record['title']}** · `{record['kind']}` · `{record['id']}`")
                st.write(record["content"])
                if record.get("source_url"):
                    st.markdown(f"Source: [{record.get('source_title') or record['source_url']}]({record['source_url']})")
                elif record.get("source_title"):
                    st.caption(f"Source: {record['source_title']}")
                if record.get("source_excerpt"):
                    st.markdown(f"> {record['source_excerpt']}")
                with st.form("review_record"):
                    new_status = st.selectbox("Review status", sorted(STATUSES), index=sorted(STATUSES).index(record["status"]))
                    new_conf = st.slider("Confidence (reviewer estimate, not model probability)", 0.0, 1.0, float(record.get("confidence", 0.5)), 0.05)
                    all_ids = [e["id"] for e in entries if e["id"] != selected_id]
                    support_ids = st.multiselect("Supported by record IDs", all_ids, default=[x for x in record.get("supports", []) if x in all_ids])
                    dispute_ids = st.multiselect("Disputed by record IDs", all_ids, default=[x for x in record.get("disputes", []) if x in all_ids])
                    reviewer_notes = st.text_area("Review notes", value=record.get("notes", ""))
                    if st.form_submit_button("Save review"):
                        st.session_state.workspace = update_entry(st.session_state.workspace, selected_id, status=new_status, confidence=new_conf, supports=support_ids, disputes=dispute_ids, notes=reviewer_notes)
                        save_workspace(st.session_state.workspace, storage_path)
                        st.success("Review saved.")
                        st.rerun()
        else:
            st.warning("No records match these filters.")

with tabs[2]:
    st.subheader("Add a record")
    with st.form("new_entry_form", clear_on_submit=True):
        col1, col2 = st.columns(2)
        kind = col1.selectbox("Record type", sorted(KINDS), help="Claims state conclusions; observations capture facts; gaps/questions preserve uncertainty.")
        confidence = col2.slider("Initial confidence", 0.0, 1.0, 0.5, 0.05)
        title = st.text_input("Title *", placeholder="e.g., AI output needs independent verification")
        content = st.text_area("What should the next person/agent know? *", placeholder="Write one claim, decision, observation, calculation, strategy, or unresolved question.", height=110)
        source_title = st.text_input("Source title / document")
        source_url = st.text_input("Source URL (optional)")
        source_excerpt = st.text_area("Supporting excerpt / locator (optional)", height=75)
        notes = st.text_area("Notes / caveats (optional)", height=65)
        status_default = "open" if kind in {"gap", "question"} else "needs_verification"
        if st.form_submit_button("Add to evidence ledger"):
            if not title.strip() or not content.strip():
                st.error("Title and content are required.")
            else:
                entry = new_entry(kind=kind, title=title, content=content, source_title=source_title, source_url=source_url, source_excerpt=source_excerpt, confidence=confidence, status=status_default, notes=notes)
                st.session_state.workspace = add_entry(st.session_state.workspace, entry)
                save_workspace(st.session_state.workspace, storage_path)
                st.success("Record added and saved.")
                st.rerun()

with tabs[3]:
    st.subheader("Session-to-session handoff")
    st.write("A handoff brief that makes decisions, open work and evidence coverage visible to the next person or agent.")
    handoff = build_handoff(st.session_state.workspace)
    st.text_area("Generated handoff (editable copy)", handoff, height=390)
    st.download_button("Download handoff as Markdown", handoff, file_name="proofline_handoff.md", mime="text/markdown", use_container_width=True)

with tabs[4]:
    st.subheader("Connect an Irys investigation")
    st.write("Run an investigation with Irys Stateful Swarms, then import its JSON state snapshot here. Proofline preserves the imported items but marks them for review; importing never silently upgrades a claim to verified.")
    uploaded = st.file_uploader("Irys / blackboard JSON snapshot", type=["json"], key="irys_upload")
    if uploaded is not None and st.button("Import snapshot"):
        try:
            updated, count = import_irys_json(uploaded.getvalue(), st.session_state.workspace)
            st.session_state.workspace = updated
            save_workspace(updated, storage_path)
            st.success(f"Imported {count} item(s). Review provenance and status before relying on them.")
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))
    st.divider()
    export_bytes = json.dumps(st.session_state.workspace, indent=2, ensure_ascii=False).encode("utf-8")
    st.download_button("Export full JSON workspace", export_bytes, file_name="proofline_workspace.json", mime="application/json", use_container_width=True)
    md = to_markdown(st.session_state.workspace)
    st.download_button("Export readable Markdown report", md, file_name="proofline_evidence_report.md", mime="text/markdown", use_container_width=True)
    st.caption(f"Local workspace file: {storage_path.resolve()}")
    if st.button("Reset workspace", type="secondary"):
        st.session_state.workspace = empty_workspace(ws_name)
        save_workspace(st.session_state.workspace, storage_path)
        st.rerun()


with tabs[5]:
    st.subheader("Live Irys Blackboard connection")
    st.write(
        "Connect Proofline to the official Irys Blackboard MCP over local standard input/output. "
        "Proofline discovers the server's actual tool list and JSON schemas at runtime, rather than assuming a fixed tool count or API version."
    )
    st.info(
        "The event page describes a 14-tool version, while the current upstream setup guide documents a six-tool interface. "
        "Runtime discovery handles this version difference where the installed server exposes MCP tools/list."
    )
    st.warning(
        "Security notice: connecting downloads/runs the Irys npm package through npx if it is not already cached. "
        "The process runs locally with your Windows/macOS/Linux user permissions. It is not an OS sandbox. "
        "Proofline passes a reduced environment (no API keys) and points Blackboard storage to a dedicated folder, "
        "but you should only connect after reviewing and trusting the upstream project. Do not put secrets or confidential documents in a public demo."
    )
    st.caption("No GitHub token, model API key, browser cookie or account credential is required by this connector.")

    if "irys_mcp_client" not in st.session_state:
        st.session_state.irys_mcp_client = None
    if "irys_mcp_last_result" not in st.session_state:
        st.session_state.irys_mcp_last_result = None
    if "irys_mcp_last_tool" not in st.session_state:
        st.session_state.irys_mcp_last_tool = None

    current_client = st.session_state.irys_mcp_client
    connected = bool(current_client and current_client.is_running)

    if not connected:
        consent = st.checkbox(
            "I understand this runs the official Irys MCP package locally and may read/write its dedicated Blackboard workspace.",
            key="irys_mcp_security_consent",
        )
        if st.button("Connect to Irys Blackboard MCP", type="primary", disabled=not consent):
            with st.spinner("Starting local Irys MCP process and discovering tools..."):
                try:
                    board_dir = storage_dir / "irys_blackboard"
                    client = IrysBlackboardMCPClient(board_dir)
                    discovered = client.connect()
                    st.session_state.irys_mcp_client = client
                    st.session_state.irys_mcp_last_result = None
                    st.session_state.irys_mcp_last_tool = None
                    st.success(f"Connected. Discovered {len(discovered)} tool(s).")
                    st.rerun()
                except MCPError as exc:
                    st.error(str(exc))
                except Exception as exc:
                    st.error(f"Connection failed: {type(exc).__name__}: {exc}")
        st.caption("Prerequisite: Node.js 18+ and npm/npx installed and available on PATH. The first connection may download the package.")
    else:
        client = current_client
        server_label = client.server_info.get("name", "Irys Blackboard MCP")
        server_version = client.server_info.get("version", "version not reported")
        c_status, c_tools, c_path = st.columns([1, 1, 2])
        c_status.metric("Connection", "Local · connected")
        c_tools.metric("Discovered tools", len(client.tools))
        c_path.caption(f"Local board directory: {client.project_dir}")
        st.caption(f"Server: {server_label} · {server_version}")

        top_a, top_b = st.columns([1, 1])
        if top_a.button("Refresh tool list", use_container_width=True):
            try:
                client.refresh_tools()
                st.success(f"Discovered {len(client.tools)} tool(s).")
                st.rerun()
            except MCPError as exc:
                st.error(str(exc))
        if top_b.button("Disconnect", use_container_width=True):
            client.close()
            st.session_state.irys_mcp_client = None
            st.session_state.irys_mcp_last_result = None
            st.session_state.irys_mcp_last_tool = None
            st.rerun()

        if client.tools:
            tool_names = [item["name"] for item in client.tools]
            selected_tool_name = st.selectbox("Select an Irys tool", tool_names, key="irys_mcp_selected_tool")
            selected_tool = next(item for item in client.tools if item["name"] == selected_tool_name)
            st.markdown(f"**{selected_tool_name}**")
            if selected_tool.get("description"):
                st.write(selected_tool["description"])
            schema = selected_tool.get("inputSchema") or {}
            with st.expander("Inspect live input schema", expanded=False):
                st.json(schema)

            args_template = tool_argument_template(selected_tool)
            args_json_default = json.dumps(args_template, indent=2, ensure_ascii=False)
            args_widget_key = f"irys_mcp_args_{selected_tool_name}"
            arguments_text = st.text_area(
                "Tool arguments (JSON object)",
                value=args_json_default,
                key=args_widget_key,
                height=190,
                help="The template includes required fields discovered from the connected server. Fill in the values shown in its live schema.",
            )
            if st.button("Run selected Irys tool", type="primary"):
                try:
                    arguments = json.loads(arguments_text or "{}")
                    if not isinstance(arguments, dict):
                        raise ValueError("Arguments must be a JSON object, not an array or scalar.")
                    with st.spinner(f"Calling {selected_tool_name} locally..."):
                        result = client.call_tool(selected_tool_name, arguments)
                    st.session_state.irys_mcp_last_result = result
                    st.session_state.irys_mcp_last_tool = selected_tool_name
                except json.JSONDecodeError as exc:
                    st.error(f"Invalid JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}")
                except (ValueError, MCPError) as exc:
                    st.error(str(exc))

            last_result = st.session_state.irys_mcp_last_result
            if last_result is not None:
                st.divider()
                st.markdown(f"#### Latest result: `{st.session_state.irys_mcp_last_tool}`")
                if last_result.get("isError"):
                    st.error("The Irys server reported a tool error.")
                st.json(last_result)
        else:
            st.warning("The connected server did not advertise any tools. Refresh the tool list or check the local process diagnostics.")

st.divider()
st.markdown('<div class="small-muted">Proofline is a record-keeping and review aid, not an automated fact-checker, legal adviser or substitute for code tests. Source verification remains a human responsibility.</div>', unsafe_allow_html=True)
