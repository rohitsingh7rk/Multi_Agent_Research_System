"""Streamlit UI sharing one pipeline with the CLI."""
import streamlit as st

from config import load_settings
from pipeline import run_research_pipeline, STAGES
from tools import ResearchError

st.set_page_config(page_title="Multi-Agent Research System", page_icon="🔎", layout="wide")
st.title("🔎 Multi-Agent Research System")
st.caption("Search agent → Reader agent → Writer → Critic")
try:
    settings = load_settings()
except ValueError as error:
    st.error(str(error))
    st.stop()

demo = settings.effective_mode == "demo"
if demo:
    st.warning("Offline workflow demonstration. No live web search or AI calls. Example records are fictional, not research about your topic.")
    if settings.mode == "auto" and settings.missing:
        st.caption("Configure " + ", ".join(settings.missing) + " to enable live research.")
elif settings.missing:
    st.error("Live mode requires: " + ", ".join(settings.missing))
else:
    st.info(f"Live research: {settings.provider.upper()} · {settings.model} · Tavily. Requests may consume quota.")

with st.sidebar:
    st.header("Research workflow")
    st.markdown(
        "1. **Search agent** finds sources.\n"
        "2. **Reader agent** extracts returned sources.\n"
        "3. **Writer** drafts with source IDs.\n"
        "4. **Critic** reviews against retrieved evidence."
    )
    st.caption("Maintained by Rohit")
    if st.button("Clear results", use_container_width=True):
        st.session_state.pop("result", None)
        st.session_state.pop("topic", None)
        st.rerun()

topic = st.text_input("Research topic", placeholder="e.g. Recent developments in solid-state batteries", max_chars=500)
run = st.button("Run research" if not demo else "Run offline demonstration", type="primary",
                disabled=not topic.strip() or (not demo and bool(settings.missing)))

if run:
    st.session_state.pop("result", None)
    st.session_state.pop("topic", None)
    status = st.status("Running research workflow…", expanded=True)
    progress = st.progress(0)
    states = {stage: "pending" for stage in STAGES}
    detail = status.empty()

    def update_progress(stage, state):
        states[stage] = state
        detail.markdown("\n".join(f"- {stage_name}: {states[stage_name]}" for stage_name in states))
        progress.progress(sum(value in {"complete", "error"} for value in states.values()) / len(STAGES))

    try:
        result = run_research_pipeline(topic.strip(), settings, update_progress)
        st.session_state.result = result
        st.session_state.topic = topic.strip()
        if states["Critic"] == "error":
            status.update(label="Draft available; critic unavailable", state="error", expanded=False)
        else:
            status.update(label="Workflow finished", state="complete", expanded=False)
    except ResearchError as error:
        status.update(label="Research stopped", state="error", expanded=True)
        st.error(str(error))
    except Exception:
        status.update(label="Research stopped", state="error", expanded=True)
        st.error("Unexpected error. Check configuration and installed packages.")

result = st.session_state.get("result")
if result:
    st.subheader(st.session_state.get("topic", "Research result"))
    if result["mode"] == "demo":
        st.info("Offline demonstration output")
    else:
        st.caption(f"Live draft · model: {result.get('model', 'unknown')} · generated findings require verification.")
    for warning in result.get("warnings", []):
        st.warning(warning)
    report, feedback, search, extraction = st.tabs(
        ["Report", "Critic feedback", "Search results", "Retrieved content"]
    )
    with report:
        st.markdown(result["report"])
        st.download_button("Download report (.md)", data=result["report"],
                           file_name="research_report.md", mime="text/markdown")
    with feedback:
        st.text(result["feedback"])
    with search:
        st.text(result["search_results"])
    with extraction:
        st.text(result["scraped_content"])
