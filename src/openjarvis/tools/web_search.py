"""Web search tool — Tavily API with DuckDuckGo fallback."""

from __future__ import annotations

import logging
import os
from typing import Any

from openjarvis.core.registry import ToolRegistry
from openjarvis.core.types import ToolResult
from openjarvis.security.ssrf import check_ssrf
from openjarvis.tools._stubs import BaseTool, ToolSpec

logger = logging.getLogger(__name__)


@ToolRegistry.register("web_search")
class WebSearchTool(BaseTool):
    """Search the web via Tavily API."""

    tool_id = "web_search"
    is_local = False

    def __init__(self, api_key: str | None = None, max_results: int = 8):
        self._api_key = api_key or os.environ.get("TAVILY_API_KEY")
        self._max_results = max_results

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="web_search",
            description=(
                "Search the web for current information, or read one page."
                " Pass a search query to get ranked results (title, source URL"
                " and summary for each). Pass a URL instead — or a query"
                " containing one — and the page itself is fetched and returned"
                " as text, which is how you follow up on a promising result."
                " Use this for anything time-sensitive or beyond your training"
                " data, and cite the Source URLs it returns."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": (
                            "Search terms, or a URL to read directly."
                            " Narrow, specific queries beat broad ones."
                        ),
                    },
                    "max_results": {
                        "type": "integer",
                        "description": "Maximum results to return.",
                    },
                    "include_domains": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": (
                            "Restrict results to these domains, e.g."
                            ' ["gov.uk", "ons.gov.uk", "europa.eu"]. Use this'
                            " for statistics, official reports and other"
                            " primary sources, to avoid SEO-ranked blogs."
                        ),
                    },
                },
                "required": ["query"],
            },
            category="search",
            metadata={"requires_api_key": "TAVILY_API_KEY", "fallback": "duckduckgo"},
        )

    @staticmethod
    def _is_url(text: str) -> bool:
        """Check if text is a URL."""
        stripped = text.strip()
        return stripped.startswith("http://") or stripped.startswith("https://")

    @staticmethod
    def _extract_url(text: str) -> str | None:
        """Extract the first URL from text, if any."""
        import re as _re

        match = _re.search(r"https?://[^\s,;\"'<>]+", text)
        return match.group(0).rstrip(".,;)") if match else None

    @staticmethod
    def _normalize_url(url: str) -> str:
        """Convert known PDF URLs to their HTML equivalents."""
        import re as _re

        # arxiv: /pdf/ID → /abs/ID (abstract page with full metadata)
        m = _re.match(r"(https?://arxiv\.org)/pdf/(.+?)(?:\.pdf)?$", url)
        if m:
            return f"{m.group(1)}/abs/{m.group(2)}"
        return url

    @staticmethod
    def _fetch_url(url: str, max_chars: int = 6000) -> str:
        """Fetch a URL and return extracted text content."""
        import re as _re

        import httpx

        url = WebSearchTool._normalize_url(url)
        ssrf_error = check_ssrf(url)
        if ssrf_error:
            raise ValueError(ssrf_error)
        resp = httpx.get(
            url.strip(),
            follow_redirects=True,
            timeout=30.0,
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; OpenJarvis/1.0; +https://github.com/openjarvis)"
            },
        )
        resp.raise_for_status()
        content_type = resp.headers.get("content-type", "")
        if "application/pdf" in content_type:
            return (
                "[This URL points to a PDF file which"
                f" cannot be read directly. URL: {url}]"
            )
        html = resp.text
        # Strip script/style tags and their contents
        html = _re.sub(
            r"<(script|style)[^>]*>.*?</\1>",
            "",
            html,
            flags=_re.DOTALL | _re.IGNORECASE,
        )
        # Strip HTML tags
        text = _re.sub(r"<[^>]+>", " ", html)
        # Collapse whitespace
        text = _re.sub(r"\s+", " ", text).strip()
        if len(text) > max_chars:
            text = text[:max_chars] + "\n\n[Content truncated]"
        return text

    @staticmethod
    def _apply_domain_filter(query: str, include_domains: list[str] | None) -> str:
        """Bias a DuckDuckGo query toward specific domains.

        DDG has no structured domain parameter like Tavily's include_domains,
        but it does honor the `site:` operator, and OR-ing several is the
        documented way to allow more than one. Kept as a query rewrite so the
        caller passes the same argument regardless of which engine serves it.
        """
        if not include_domains:
            return query
        clause = " OR ".join(f"site:{d.strip()}" for d in include_domains if d.strip())
        return f"{query} ({clause})" if clause else query

    def _duckduckgo_search(
        self,
        query: str,
        max_results: int,
        include_domains: list[str] | None = None,
    ) -> str:
        """Search using DuckDuckGo as fallback."""
        from ddgs import DDGS

        ddgs = DDGS()
        query = self._apply_domain_filter(query, include_domains)
        raw_results = list(ddgs.text(query, max_results=max_results))
        results = []
        for r in raw_results:
            title = r.get("title", "Untitled")
            url = r.get("href", "")
            snippet = r.get("body", "")
            results.append(f"### {title}\nSource: {url}\nSummary: {snippet}")

        formatted = "\n\n---\n\n".join(results)
        return formatted

    def execute(self, **params: Any) -> ToolResult:
        query = params.get("query", "")
        if not query:
            return ToolResult(
                tool_name="web_search",
                content="No query provided.",
                success=False,
            )

        # If the query contains a URL, fetch it directly instead of searching
        url = self._extract_url(query) if not self._is_url(query) else query.strip()
        if url:
            try:
                content = self._fetch_url(url)
                return ToolResult(
                    tool_name="web_search",
                    content=content or "No content found at URL.",
                    success=True,
                    metadata={"url": url, "mode": "fetch"},
                )
            except Exception as exc:
                return ToolResult(
                    tool_name="web_search",
                    content=f"Failed to fetch URL: {exc}",
                    success=False,
                )

        max_results = params.get("max_results", self._max_results)
        include_domains = params.get("include_domains") or None
        if isinstance(include_domains, str):
            # Small models sometimes emit a bare string or a comma-joined list
            # instead of a JSON array; accept both rather than silently
            # dropping the filter.
            include_domains = [d for d in (
                p.strip() for p in include_domains.split(",")
            ) if d]

        try:
            from tavily import TavilyClient

            client = TavilyClient(api_key=self._api_key)
            # Deliberately NOT passing include_raw_content: it returns full page
            # text for every hit, so at these result counts it can add tens of
            # thousands of tokens to a local model's context. Oversized context
            # is not free here — it measurably degrades tool use on the 7b.
            # "advanced" depth already returns substantial per-result summaries,
            # and the URL-fetch mode above pulls a full page on demand when the
            # model actually wants one.
            search_kwargs: dict[str, Any] = {
                "max_results": max_results,
                "search_depth": "advanced",
                "include_usage": True,
            }
            if include_domains:
                search_kwargs["include_domains"] = include_domains
            response = client.search(query, **search_kwargs)
            results = response.get("results", [])
            formatted_parts = []
            for r in results:
                title = r.get("title", "Untitled")
                url = r.get("url", "")
                content = r.get("content", "") or r.get("snippet", "")
                formatted_parts.append(
                    f"### {title}\nSource: {url}\nSummary: {content}"
                )

            formatted = "\n\n---\n\n".join(formatted_parts)
            return ToolResult(
                tool_name="web_search",
                content=formatted or "No results found.",
                success=True,
                metadata={
                    "num_results": len(results),
                    "engine": "tavily",
                    "credits": (response.get("usage") or {}).get("credits"),
                    "include_domains": include_domains,
                },
            )
        except Exception as exc:
            # Warning, not debug: this silently downgrades result quality from
            # a ranked API to SEO-ordered scraping, and a search that quietly
            # returns worse sources is indistinguishable from one that worked.
            logger.warning(
                "Tavily search failed (%s: %s) — falling back to DuckDuckGo; "
                "results will be lower quality",
                type(exc).__name__,
                exc,
            )

        try:
            formatted = self._duckduckgo_search(query, max_results, include_domains)
            return ToolResult(
                tool_name="web_search",
                content=formatted or "No results found.",
                success=True,
                metadata={"engine": "duckduckgo", "include_domains": include_domains},
            )
        except ImportError:
            return ToolResult(
                tool_name="web_search",
                content=(
                    "tavily-python not installed and ddgs not available."
                    " Install with: pip install tavily-python ddgs"
                ),
                success=False,
            )
        except Exception as exc:
            return ToolResult(
                tool_name="web_search",
                content=f"Search error: {exc}",
                success=False,
            )


__all__ = ["WebSearchTool"]
