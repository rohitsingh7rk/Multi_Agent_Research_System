"""Optional real-library smoke tests, still without external API calls."""
import importlib.util
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from config import Settings
from pipeline import run_research_pipeline
from test_pipeline import FakeBackend


@unittest.skipUnless(importlib.util.find_spec("langchain"), "optional live dependencies not installed")
class LangChainSmokeTests(unittest.TestCase):
    def test_actual_agent_tool_loop_and_chains(self):
        from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
        from langchain_core.messages import AIMessage

        class MockToolModel(FakeMessagesListChatModel):
            def bind_tools(self, tools, **kwargs):
                return self

        model = MockToolModel(responses=[
            AIMessage(content="", tool_calls=[{"name":"web_search","args":{"query":"Mock topic"},"id":"search-1"}]),
            AIMessage(content="Search completed."),
            AIMessage(content="", tool_calls=[{"name":"scrape_url","args":{"url":"https://example.com/a"},"id":"read-1"}]),
            AIMessage(content="Reader completed."),
            AIMessage(content="Mock research draft cites supporting evidence [S1]."),
            AIMessage(content="Mock critic: evaluate the evidence."),
        ])
        settings = Settings("live", "groq", "mock-model", "mock-key", "mock-tavily")
        backend = FakeBackend()
        with patch("agents.get_model", return_value=model):
            result = run_research_pipeline("Mock topic", settings, backend=backend)
        self.assertEqual(backend.search_calls, ["Mock topic"])
        self.assertEqual(backend.extract_calls, ["https://example.com/a"])
        self.assertIn("Mock research draft", result["report"])
        self.assertIn("Mock critic", result["feedback"])
        self.assertFalse(result["warnings"])


@unittest.skipUnless(importlib.util.find_spec("streamlit"), "Streamlit not installed")
class DashboardSmokeTests(unittest.TestCase):
    def test_offline_dashboard_run(self):
        from streamlit.testing.v1 import AppTest
        with patch.dict(os.environ, {"RESEARCH_MODE":"demo"}):
            at = AppTest.from_file(str(Path(__file__).with_name("app.py")), default_timeout=20).run()
            self.assertFalse(at.exception)
            at.text_input[0].set_value("Offline dashboard smoke").run()
            next(b for b in at.button if b.label == "Run offline demonstration").click().run()
            self.assertFalse(at.exception)
            self.assertEqual(at.session_state["result"]["mode"], "demo")
            self.assertIn("not actual research", at.session_state["result"]["report"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
