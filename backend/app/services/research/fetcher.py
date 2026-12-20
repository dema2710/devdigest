"""Direct retrieval and extraction of publicly accessible web pages."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime

import httpx
from bs4 import BeautifulSoup

from app.core.config import Settings
from app.core.text import normalize_ws, truncate

MAX_BYTES = 2_500_000
MAX_EXTRACTED_CHARS = 30_000
ALLOWED_CONTENT_TYPES = ("text/html", "application/xhtml+xml", "text/plain")

REMOVE_SELECTORS = (
    "script, style, noscript, svg, template, iframe, canvas, nav, footer, header, aside, form, button, dialog, "
    "select, option, [aria-hidden='true'], .md-header, .md-nav, .md-sidebar, .md-footer, .md-source, .headerlink, "
    ".sphinxsidebar, .related, .breadcrumbs, .cookie, .cookies, .cookie-banner, .advertisement, .ads, .share, "
    ".social-share, .newsletter, .skip-link, .pagination, .pager, .edit-page, .theme-toggle"
)
BOILERPLATE_LINES = {
    "copy to clipboard",
    "was this page helpful?",
    "edit this page",
    "toggle navigation",
    "skip to content",
    "skip to main content",
    "table of contents",
    "on this page",
    "previous",
    "next",
    "back to top",
}


class FetchError(RuntimeError):
    pass


@dataclass
class PageContent:
    url: str
    final_url: str
    title: str
    description: str
    publication_date: str | None
    text: str


def normalize_publication_date(raw: str | None) -> str | None:
    if not raw:
        return None
    value = normalize_ws(str(raw))
    if not value:
        return None
    match = re.search(r"(\d{4})-(\d{2})-(\d{2})", value)
    if match:
        try:
            return datetime.strptime(match.group(0), "%Y-%m-%d").strftime("%Y-%m-%d")
        except ValueError:
            return None
    try:
        parsed = parsedate_to_datetime(value)
        return parsed.strftime("%Y-%m-%d")
    except (TypeError, ValueError, IndexError):
        return None


def _meta(soup: BeautifulSoup, *, prop: str | None = None, name: str | None = None, itemprop: str | None = None) -> str | None:
    attrs: dict[str, str] = {}
    if prop:
        attrs["property"] = prop
    if name:
        attrs["name"] = name
    if itemprop:
        attrs["itemprop"] = itemprop
    tag = soup.find("meta", attrs=attrs)
    if tag and tag.get("content"):
        return str(tag["content"]).strip()
    return None


def _extract_date(soup: BeautifulSoup) -> str | None:
    candidates: list[str | None] = [
        _meta(soup, prop="article:published_time"),
        _meta(soup, prop="og:published_time"),
        _meta(soup, name="date"),
        _meta(soup, name="publish-date"),
        _meta(soup, name="pubdate"),
        _meta(soup, name="publication_date"),
        _meta(soup, name="dc.date"),
        _meta(soup, name="DC.date.issued"),
        _meta(soup, itemprop="datePublished"),
    ]
    time_tag = soup.find("time", attrs={"datetime": True})
    if time_tag:
        candidates.append(str(time_tag.get("datetime")))
    for candidate in candidates:
        date = normalize_publication_date(candidate)
        if date:
            return date
    for script in soup.find_all("script", attrs={"type": "application/ld+json"})[:5]:
        try:
            raw = script.string or script.get_text() or ""
            if "datePublished" in raw:
                match = re.search(r'"datePublished"\s*:\s*"([^"]+)"', raw)
                if match:
                    date = normalize_publication_date(match.group(1))
                    if date:
                        return date
        except (TypeError, ValueError):
            continue
    return None


def _clean_lines(text: str) -> str:
    lines: list[str] = []
    previous = None
    for raw_line in text.splitlines():
        line = normalize_ws(raw_line)
        if not line or len(line) < 2:
            continue
        if line.lower() in BOILERPLATE_LINES:
            continue
        if line == previous:
            continue
        lines.append(line)
        previous = line
    return "\n".join(lines)


def _clean_title(raw: str) -> str:
    text = normalize_ws(raw)
    # Remove documentation anchor glyphs such as the MkDocs pilcrow.
    text = re.sub(r"\s*[¶#]$", "", text)
    text = text.replace("¶", "").strip()
    # Strip trailing site names: "Django documentation | Django documentation | Django" -> "Django documentation"
    if " | " in text:
        first = text.split(" | ", 1)[0].strip()
        if len(first) >= 6:
            text = first
    # Collapse duplicated brand titles like "FastAPI - FastAPI" -> "FastAPI"
    parts = [p.strip() for p in re.split(r"\s+[-–—]\s+", text) if p.strip()]
    if len(parts) >= 2 and parts[0].lower() == parts[-1].lower():
        text = parts[0]
    return text


def parse_html(raw_html: str, url: str, final_url: str | None = None) -> PageContent:
    soup = BeautifulSoup(raw_html, "lxml")

    # Prefer the document <title> (human-readable, includes site context like "Features - FastAPI"),
    # then Open Graph / Twitter titles, then the first H1, then the URL.
    title = None
    if soup.title:
        title = _clean_title(soup.title.get_text(" ", strip=True))
    if not title:
        og_title = _meta(soup, prop="og:title") or _meta(soup, name="twitter:title")
        if og_title:
            title = _clean_title(og_title)
    if not title:
        h1 = soup.find("h1")
        if h1:
            title = _clean_title(h1.get_text(" ", strip=True))
    if not title:
        title = normalize_ws(url)

    description = (
        _meta(soup, name="description")
        or _meta(soup, prop="og:description")
        or _meta(soup, name="twitter:description")
        or ""
    )
    publication_date = _extract_date(soup)

    for tag in soup(REMOVE_SELECTORS):
        tag.decompose()

    root = (
        soup.find("article")
        or soup.find("main")
        or soup.find(attrs={"role": "main"})
        or soup.find("div", class_=re.compile(r"(md-content|document|content|post|entry)", re.I))
        or soup.body
        or soup
    )
    text = _clean_lines(root.get_text("\n"))
    if not description:
        description = truncate(" ".join(text.split("\n")[:3]), 300)

    if len(text) < 80:
        raise FetchError("Page contained too little readable text (possibly JS-rendered or blocked)")

    return PageContent(
        url=url,
        final_url=final_url or url,
        title=truncate(title, 300),
        description=truncate(description, 400),
        publication_date=publication_date,
        text=text[:MAX_EXTRACTED_CHARS],
    )


class PageFetcher:
    def __init__(self, settings: Settings, client: httpx.AsyncClient):
        self.settings = settings
        self.client = client

    async def fetch(self, url: str) -> PageContent:
        user_agent = self.settings.research_user_agent
        if "wikipedia.org" in (url or ""):
            user_agent = "DevDigestResearch/1.0 (https://example.org/devdigest; university research project)"
        headers = {
            "User-Agent": user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,text/plain;q=0.8,*/*;q=0.5",
            "Accept-Language": "en-US,en;q=0.9",
        }
        timeout = httpx.Timeout(self.settings.research_fetch_timeout_seconds, connect=10.0)
        content_type = ""
        try:
            async with self.client.stream("GET", url, headers=headers, timeout=timeout, follow_redirects=True) as response:
                if response.status_code >= 400:
                    raise FetchError(f"HTTP {response.status_code}")
                content_type = (response.headers.get("content-type") or "").split(";")[0].strip().lower()
                if content_type and not content_type.startswith(ALLOWED_CONTENT_TYPES):
                    raise FetchError(f"Unsupported content type '{content_type}'")
                chunks: list[bytes] = []
                total = 0
                async for chunk in response.aiter_bytes():
                    chunks.append(chunk)
                    total += len(chunk)
                    if total >= MAX_BYTES:
                        break
                raw = b"".join(chunks)
                final_url = str(response.url)
                charset = response.charset_encoding or "utf-8"
        except FetchError:
            raise
        except httpx.TimeoutException as exc:
            raise FetchError(f"Timed out after {self.settings.research_fetch_timeout_seconds:.0f}s") from exc
        except httpx.HTTPError as exc:
            raise FetchError(f"{type(exc).__name__}: {str(exc)[:160]}") from exc

        try:
            text = raw.decode(charset, errors="replace")
        except LookupError:
            text = raw.decode("utf-8", errors="replace")
        text = text.lstrip("﻿")

        stripped = text.lstrip()
        head = stripped[:3000].lower()
        is_html = (
            content_type in ("text/html", "application/xhtml+xml")
            or head.startswith("<!doctype html")
            or head.startswith("<html")
            or "<html" in head[:600]
            or "<body" in head
        )
        if is_html:
            return parse_html(text, url, final_url=final_url)
        if stripped.startswith("{") or stripped.startswith("["):
            raise FetchError("JSON endpoint is not an article page")
        cleaned = _clean_lines(text)
        if len(cleaned) < 80:
            raise FetchError("Page contained too little readable text")
        return PageContent(
            url=url,
            final_url=final_url,
            title=truncate(final_url, 200),
            description=truncate(cleaned, 300),
            publication_date=None,
            text=cleaned[:MAX_EXTRACTED_CHARS],
        )
