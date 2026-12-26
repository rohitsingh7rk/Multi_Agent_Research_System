"""Network-free unit and integration tests; live providers are mocked."""
import json
import os
import unittest
from unittest.mock import patch, Mock

from agents import as_text, get_model
from config import Settings, load_settings
from pipeline import run_research_pipeline, STAGES
from tools import Source, EvidenceCollector, ResearchError, normalize_url, TavilyBackend

LIVE = Settings("live", "groq", "mock-model", "mock-llm-key", "mock-search-key")
DEMO = Settings("demo", "groq", "mock-model")


class FakeBackend:
    def __init__(self):
        self.search_calls = []
        self.extract_calls = []

    def search(self, query):
        self.search_calls.append(query)
        return {"results": [
            {"title": "Mock source one", "url": "https://example.com/a", "content": "Mock evidence A."},
            {"title": "Mock source two", "url": "https://example.org/b", "content": "Mock evidence B."},
            {"title": "Duplicate", "url": "https://example.com/a#fragment", "content": "Duplicate"},
            {"title": "Private", "url": "http://127.0.0.1/private", "content": "Ignore this"},
        ]}

    def extract(self, url):
        self.extract_calls.append(url)
        return {"results": [{"url": url, "raw_content": "Mock extracted evidence."}]}


class FakeAgents:
    def search(self, topic, collector):
        collector.web_search(topic)
        return "Untrusted agent notes"

    def read(self, topic, collector):
        collector.scrape_url(collector.sources[0].url)
        return "Untrusted reader notes"

    def write(self, topic, evidence):
        return "## Findings\nMock claim supported by the mock evidence [S1]."

    def critique(self, topic, report, evidence):
        return "Mock review: examine evidence gaps."


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.backend = FakeBackend()
        self.agents = FakeAgents()

    def run_live(self, **kw):
        return run_research_pipeline("Mock topic", LIVE, backend=self.backend, agents=self.agents, **kw)

    def test_demo_never_uses_network_or_model(self):
        with patch("pipeline.TavilyBackend", side_effect=AssertionError), patch("pipeline.LiveAgents", side_effect=AssertionError):
            result = run_research_pipeline("Latest batteries", DEMO)
        self.assertEqual(result["mode"], "demo")
        self.assertIn("not actual research", result["report"])
        self.assertIn("fictional", result["warnings"][0].lower())

    def test_reject_empty_and_long_topic(self):
        for topic in ("  ", "a"*501):
            with self.assertRaises(ResearchError):
                run_research_pipeline(topic, DEMO)

    def test_live_missing_keys(self):
        with self.assertRaisesRegex(ResearchError, "GROQ_API_KEY"):
            run_research_pipeline("topic", Settings("live", "groq", "model"))

    def test_auto_demo_and_settings(self):
        with patch.dict(os.environ, {}, clear=True), patch("config.dotenv_values", return_value={}):
            self.assertEqual(load_settings().effective_mode, "demo")
        with patch.dict(os.environ, {"GROQ_API_KEY":"mock", "TAVILY_API_KEY":"mock"}, clear=True), patch("config.dotenv_values", return_value={}):
            self.assertEqual(load_settings().effective_mode, "live")
            self.assertNotIn("mock", repr(load_settings()))

    def test_successful_live_pipeline_with_mocks(self):
        events = []
        result = self.run_live(progress=lambda stage, state: events.append((stage, state)))
        self.assertEqual(result["mode"], "live")
        self.assertEqual(len(result["sources"]), 2)
        self.assertIn("https://example.com/a", result["report"])
        self.assertIn("Mock extracted evidence", result["scraped_content"])
        self.assertIn("not independent verification", result["feedback"])
        self.assertEqual([s for s, v in events if v == "complete"], list(STAGES))

    def test_no_search_results_is_error(self):
        self.backend.search = lambda q: {"results": []}
        with self.assertRaisesRegex(ResearchError, "No usable sources"):
            self.run_live()

    def test_agent_skips_search_falls_back_to_bounded_search(self):
        self.agents.search = lambda *a: "fake answer"
        self.assertEqual(len(self.run_live()["sources"]), 2)
        self.assertEqual(len(self.backend.search_calls), 1)

    def test_reader_skips_extract_falls_back(self):
        self.agents.read = lambda *a: "fake answer"
        self.run_live()
        self.assertEqual(self.backend.extract_calls, ["https://example.com/a"])

    def test_extract_failure_uses_labeled_snippets(self):
        self.backend.extract = lambda u: {"failed_results": [{"url":u}]}
        result = self.run_live()
        self.assertTrue(any("snippets only" in w for w in result["warnings"]))
        self.assertIn("unavailable; search snippet only", result["scraped_content"])

    def test_critic_failure_preserves_draft(self):
        self.agents.critique = Mock(side_effect=RuntimeError("sensitive detail"))
        result = self.run_live()
        self.assertIn("Critic unavailable", result["feedback"])
        self.assertNotIn("sensitive detail", str(result))

    def test_unknown_citation_rejected(self):
        self.agents.write = lambda *a: "Unknown fact [S99]."
        with self.assertRaisesRegex(ResearchError, "unknown citation"):
            self.run_live()

    def test_unverified_url_rejected(self):
        self.agents.write = lambda *a: "See https://not-retrieved.example.com/ [S1]."
        with self.assertRaisesRegex(ResearchError, "unverified URL"):
            self.run_live()

    def test_missing_citation_warning(self):
        self.agents.write = lambda *a: "Mock claim without references."
        self.assertTrue(any("no source-ID" in w for w in self.run_live()["warnings"]))

    def test_empty_writer_rejected(self):
        self.agents.write = lambda *a: ""
        with self.assertRaisesRegex(ResearchError, "empty draft"):
            self.run_live()

    def test_provider_exception_is_sanitized(self):
        self.agents.search = Mock(side_effect=RuntimeError("mock-llm-key"))
        with self.assertRaises(ResearchError) as ctx:
            self.run_live()
        self.assertNotIn("mock-llm-key", str(ctx.exception))

    def test_as_text_handles_message_blocks(self):
        message = Mock(content=[{"type":"text","text":"Answer"},{"type":"thinking","thinking":"ignore"}])
        self.assertEqual(as_text(message), "Answer")


class ToolTests(unittest.TestCase):
    def test_unsafe_urls(self):
        for value in ("file:///tmp/file", "http://localhost", "http://127.0.0.1", "http://10.0.0.1/",
                      "http://user:pass@example.com", "http://example.com:8080", "https://example.com/a b",
                      "http://printer.local", "http://169.254.169.254"):
            self.assertIsNone(normalize_url(value), value)
        self.assertEqual(normalize_url("https://example.com/a#frag"), "https://example.com/a")

    def test_extract_only_search_results(self):
        backend = FakeBackend()
        c = EvidenceCollector(backend)
        c.web_search("topic")
        self.assertIn("not allowed", c.scrape_url("https://example.net/not-retrieved"))
        self.assertEqual(backend.extract_calls, [])
        c.scrape_url("https://example.com/a")
        c.scrape_url("https://example.com/a")
        self.assertEqual(len(backend.extract_calls), 1)

    def test_search_limits_and_deduplication(self):
        backend = FakeBackend()
        c = EvidenceCollector(backend)
        for i in range(5):
            c.web_search("topic")
        self.assertEqual(c.search_calls, 2)
        self.assertEqual(len(c.sources), 2)

    def test_source_and_extraction_caps(self):
        backend = FakeBackend()
        backend.search = lambda q: {"results": [{"title":str(i), "url":f"https://example.com/{q}-{i}", "content":"mock"} for i in range(20)]}
        c = EvidenceCollector(backend)
        c.web_search("alpha"); c.web_search("beta")
        self.assertEqual(len(c.sources), c.MAX_SOURCES)
        for s in c.sources:
            c.scrape_url(s.url)
        self.assertEqual(c.extract_calls, c.MAX_EXTRACTS)

    def test_malformed_search_response(self):
        c = EvidenceCollector(Mock(search=Mock(return_value={"results":"bad"})))
        with self.assertRaisesRegex(ResearchError, "response format"):
            c.web_search("topic")

    def test_extract_rejects_mismatched_returned_url(self):
        backend = FakeBackend()
        backend.extract = lambda url: {"results": [{"url": "https://other.example.com/path", "raw_content": "mismatch"}]}
        c = EvidenceCollector(backend)
        c.web_search("topic")
        c.scrape_url("https://example.com/a")
        self.assertFalse(c.sources[0].extracted)

    def test_extract_error_marked(self):
        backend = FakeBackend()
        backend.extract = Mock(side_effect=ResearchError("provider unavailable"))
        c = EvidenceCollector(backend)
        c.web_search("topic")
        c.scrape_url("https://example.com/a")
        self.assertIn("unavailable", c.sources[0].extraction_status)


if __name__ == "__main__":
    unittest.main(verbosity=2)
