"""Single research pipeline used by both Streamlit and the terminal."""
import argparse
import json
import re

from agents import LiveAgents, as_text
from config import load_settings, Settings
from tools import EvidenceCollector, ResearchError, TavilyBackend, normalize_url

STAGES = ("Search agent", "Reader agent", "Writer", "Critic")


def _notify(callback, stage, state):
    if callback:
        callback(stage, state)


def demo_pipeline(topic, progress=None):
    """Fictional evidence demonstrates the UI without inventing live research."""
    example_sources = [
        {"id": "D1", "title": "Fictional source A — search stage",
         "snippet": "This example demonstrates recording source titles and snippets.",
         "extracted": "Fictional example: preserving retrieved evidence is useful for a reproducible pipeline."},
        {"id": "D2", "title": "Fictional source B — review stage",
         "snippet": "This example demonstrates reviewing a draft for unsupported claims.",
         "extracted": "Fictional example: a critic should distinguish an evidence gap from a verified finding."},
    ]
    state = {"mode": "demo", "topic": topic, "sources": example_sources, "warnings": [
        "Offline demonstration only: fictional records; no model or web search was used. "
        "This is not a factual report about the requested topic."
    ]}
    _notify(progress, STAGES[0], "running")
    state["search_results"] = "\n\n".join(f"[{s['id']}] {s['title']}\n{s['snippet']}" for s in example_sources)
    _notify(progress, STAGES[0], "complete")
    _notify(progress, STAGES[1], "running")
    state["scraped_content"] = "\n\n".join(f"[{s['id']}] {s['extracted']}" for s in example_sources)
    _notify(progress, STAGES[1], "complete")
    _notify(progress, STAGES[2], "running")
    state["report"] = (
        "# Offline demonstration — not actual research\n\n"
        "No facts about the requested topic were retrieved. The following illustrates the workflow "
        "using two explicitly fictional source records.\n\n"
        "## Introduction\nThe search stage collects example snippets.\n\n"
        "## Key Findings (workflow illustration)\n"
        "- Source A illustrates keeping evidence with its identifier [D1].\n"
        "- Source B illustrates reviewing the draft for evidence gaps [D2].\n\n"
        "## Conclusion\nConfigure the live model and Tavily search to generate a topic-specific report.\n\n"
        "## Example records\n- [D1] Fictional source A\n- [D2] Fictional source B\n"
    )
    _notify(progress, STAGES[2], "complete")
    _notify(progress, STAGES[3], "running")
    state["feedback"] = (
        "Rule-based demonstration, not an AI critic.\n\n"
        "- Evidence labels are retained.\n- No real sources are present.\n"
        "- A factual review and score are not available in offline mode."
    )
    _notify(progress, STAGES[3], "complete")
    return state


def _source_list(sources):
    lines = []
    for source in sources:
        title = source.title.replace("\n", " ").replace("\r", " ")
        title = re.sub(r"[\[\]<>]", "", title)
        label = source.extraction_status
        lines.append(f"- [{source.id}] {title} — <{source.url}> ({label})")
    return "\n".join(lines)


def _check_report(report, sources):
    ids = {s.id for s in sources}
    found = set(re.findall(r"\[(S\d+)\]", report, flags=re.IGNORECASE))
    unknown = {v.upper() for v in found} - ids
    if unknown:
        raise ResearchError("Writer returned unknown citation IDs. Try again with a more focused topic.")
    urls = set(re.findall(r"https?://[^\s<>\]\)]+", report))
    allowed = {s.url for s in sources}
    if any(normalize_url(url.rstrip(".,;")) not in allowed for url in urls):
        raise ResearchError("Writer returned an unverified URL. Try again; the draft was not accepted.")
    if not found:
        return ["The draft has no source-ID citations; verify claims against retrieved evidence before use."]
    return []


def run_research_pipeline(topic, settings=None, progress=None, backend=None, agents=None):
    topic = str(topic).strip()
    if not topic or len(topic) > 500:
        raise ResearchError("Enter a research topic between 1 and 500 characters.")
    settings = settings or load_settings()
    if settings.effective_mode == "demo":
        return demo_pipeline(topic, progress)
    if settings.missing:
        raise ResearchError("Live mode requires: " + ", ".join(settings.missing))
    stage = "Configuration"
    try:
        collector = EvidenceCollector(backend or TavilyBackend(settings.tavily_key))
        agents = agents or LiveAgents(settings)
        state = {"mode": "live", "topic": topic, "model": settings.model, "warnings": []}

        stage = STAGES[0]
        _notify(progress, stage, "running")
        try:
            agents.search(topic, collector)
        except Exception:
            if not collector.sources:
                raise ResearchError("Search agent failed. Check model, Tavily key, quota and connectivity.") from None
            state["warnings"].append("Search agent did not finish; using only evidence retrieved before the failure.")
        if not collector.sources and collector.search_calls == 0:
            collector.web_search(topic)
        if not collector.sources:
            raise ResearchError("No usable sources were retrieved. Try a more specific topic.")
        state["search_results"] = "\n\n".join(
            f"[{s.id}] {s.title}\n{s.url}\n{s.snippet}" for s in collector.sources)
        _notify(progress, stage, "complete")

        stage = STAGES[1]
        _notify(progress, stage, "running")
        try:
            agents.read(topic, collector)
        except Exception:
            state["warnings"].append("Reader agent did not finish; retained evidence is shown with extraction status.")
        if collector.extract_calls == 0:
            collector.scrape_url(collector.sources[0].url)
        if not any(s.extracted for s in collector.sources):
            state["warnings"].append("No full-text extraction succeeded; the draft is based on search snippets only.")
        state["scraped_content"] = "\n\n".join(
            f"[{s.id}] {s.title}\n{s.extraction_status}\n{s.extracted or s.snippet}" for s in collector.sources)
        evidence = [s.evidence() for s in collector.sources]
        state["sources"] = evidence
        _notify(progress, stage, "complete")

        stage = STAGES[2]
        _notify(progress, stage, "running")
        draft = as_text(agents.write(topic, evidence)).strip()
        if not draft:
            raise ResearchError("The writer returned an empty draft.")
        state["warnings"].extend(_check_report(draft, collector.sources))
        state["report"] = draft + "\n\n## Retrieved sources (from Tavily)\n" + _source_list(collector.sources)
        _notify(progress, stage, "complete")

        stage = STAGES[3]
        _notify(progress, stage, "running")
        try:
            feedback = as_text(agents.critique(topic, draft, evidence)).strip()
            if not feedback:
                raise ValueError("Empty critic response")
            state["feedback"] = "AI critic feedback (not independent verification):\n\n" + feedback
            _notify(progress, stage, "complete")
        except Exception:
            state["feedback"] = "Critic unavailable. The draft has not been reviewed by the critic."
            state["warnings"].append("Critic stage failed. The retrieved evidence and draft are retained.")
            _notify(progress, stage, "error")
        return state
    except ResearchError:
        _notify(progress, stage, "error")
        raise
    except Exception:
        _notify(progress, stage, "error")
        raise ResearchError(f"{stage} failed. Check configuration, credentials, model access and quota.") from None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Multi-agent research system")
    parser.add_argument("topic", nargs="?", default=None)
    parser.add_argument("--demo", action="store_true", help="Never call external providers")
    args = parser.parse_args()
    topic = args.topic or input("Research topic: ")
    settings = Settings("demo", "groq", "offline") if args.demo else load_settings()
    try:
        result = run_research_pipeline(topic, settings)
        print(result["report"])
        print("\n--- Critic ---\n" + result["feedback"])
        for warning in result["warnings"]:
            print("Warning:", warning)
    except (ResearchError, ValueError) as exc:
        parser.exit(1, f"Error: {exc}\n")
