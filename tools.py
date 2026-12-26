"""Bounded Tavily search and extraction tools.

The original direct requests.get scraper is replaced by Tavily Extract.
Only exact URLs returned by a successful search in the current run may be
extracted. The app does not connect directly to arbitrary websites.
"""
import ipaddress
import json
from dataclasses import dataclass, asdict
from urllib.parse import urlsplit, urlunsplit


class ResearchError(RuntimeError):
    """A user-facing, secret-free failure."""


@dataclass
class Source:
    id: str
    title: str
    url: str
    snippet: str
    extracted: str = ""
    extraction_status: str = "not requested"

    def evidence(self):
        return asdict(self)


def normalize_url(raw):
    if not isinstance(raw, str) or len(raw) > 2000 or any(c.isspace() or c in "<>\\" for c in raw):
        return None
    try:
        u = urlsplit(raw)
        host = (u.hostname or "").lower().rstrip(".")
        if (u.scheme.lower() not in {"https", "http"} or not host or u.username or u.password
                or u.port not in {None, 80, 443}):
            return None
        if host == "localhost" or "." not in host or host.endswith((".local", ".localhost", ".internal", ".test", ".invalid", ".lan", ".home")):
            return None
        try:
            if not ipaddress.ip_address(host).is_global:
                return None
        except ValueError:
            pass
        return urlunsplit((u.scheme.lower(), u.netloc, u.path, u.query, ""))
    except ValueError:
        return None


class TavilyBackend:
    def __init__(self, api_key):
        self.api_key = api_key

    def _post(self, path, payload):
        try:
            import httpx
        except ImportError:
            raise ResearchError("Install requirements-live.txt to use live web research.") from None
        try:
            with httpx.Client(timeout=25, follow_redirects=False) as client:
                response = client.post("https://api.tavily.com/" + path,
                    headers={"Authorization": "Bearer " + self.api_key},
                    json=payload)
                if response.status_code != 200:
                    raise ResearchError(f"Tavily {path} failed (HTTP {response.status_code}). Check key, quota or provider availability.")
                data = response.json()
                if not isinstance(data, dict):
                    raise ResearchError("Tavily returned an unexpected response.")
                return data
        except ResearchError:
            raise
        except Exception:
            raise ResearchError(f"Tavily {path} failed. Check connectivity and configuration.") from None

    def search(self, query):
        return self._post("search", {"query": query, "max_results": 5,
            "search_depth": "basic", "include_answer": False})

    def extract(self, url):
        return self._post("extract", {"urls": [url], "extract_depth": "basic"})


class EvidenceCollector:
    MAX_SEARCHES = 2
    MAX_SOURCES = 8
    MAX_EXTRACTS = 2

    def __init__(self, backend):
        self.backend = backend
        self.sources = []
        self.search_calls = 0
        self.extract_calls = 0

    def web_search(self, query: str) -> str:
        """Search Tavily for information and return source IDs, URLs, and snippets."""
        if self.search_calls >= self.MAX_SEARCHES:
            return "Search budget reached; use the sources already retrieved."
        query = str(query).strip()
        if not query or len(query) > 500:
            return "Search query must contain 1 to 500 characters."
        self.search_calls += 1
        response = self.backend.search(query)
        results = response.get("results", [])
        if not isinstance(results, list):
            raise ResearchError("Unexpected search response format.")
        seen = {source.url for source in self.sources}
        for row in results:
            if len(self.sources) >= self.MAX_SOURCES:
                break
            if not isinstance(row, dict):
                continue
            url = normalize_url(row.get("url"))
            snippet = str(row.get("content") or "").strip()[:2500]
            if not url or url in seen or not snippet:
                continue
            title = str(row.get("title") or url).strip()[:250]
            self.sources.append(Source(f"S{len(self.sources)+1}", title, url, snippet))
            seen.add(url)
            if len(self.sources) >= self.MAX_SOURCES:
                break
        return json.dumps([s.evidence() for s in self.sources], ensure_ascii=False)

    def scrape_url(self, url: str) -> str:
        """Extract text for one exact URL previously returned by this run's search."""
        normalized = normalize_url(url)
        source = next((s for s in self.sources if s.url == normalized), None)
        if not source:
            return "URL not allowed. Choose an exact URL from the current search results."
        if source.extraction_status != "not requested":
            return json.dumps(source.evidence(), ensure_ascii=False)
        if self.extract_calls >= self.MAX_EXTRACTS:
            return "Extraction budget reached."
        self.extract_calls += 1
        try:
            result = self.backend.extract(source.url)
            rows = result.get("results", [])
            for row in rows if isinstance(rows, list) else []:
                if not isinstance(row, dict) or normalize_url(row.get("url")) != source.url:
                    continue
                content = row.get("raw_content")
                if isinstance(content, str) and content.strip():
                    source.extracted = content.strip()[:6000]
                    source.extraction_status = "extracted"
                    break
            if not source.extracted:
                source.extraction_status = "unavailable; search snippet only"
        except ResearchError:
            source.extraction_status = "unavailable; search snippet only"
        return json.dumps(source.evidence(), ensure_ascii=False)
