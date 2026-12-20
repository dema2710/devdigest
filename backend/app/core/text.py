"""Text helpers shared by agents, services and tests."""
from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

CITATION_RE = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")
REFERENCES_HEADING_RE = re.compile(
    r"(?im)^#{1,3}\s*(references|bibliography|works cited|sources)\s*$"
)
TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "utm_id",
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
    "ref",
    "ref_src",
    "source",
    "spm",
}


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def normalize_for_match(text: str) -> str:
    """Lowercase and collapse whitespace/punctuation for quote matching.

    Unicode-aware: Cyrillic, CJK and other non-Latin scripts are preserved so
    verbatim-quote grounding works for sources in any language.
    """
    text = (text or "").lower()
    text = text.replace("’", "'").replace("“", '"').replace("”", '"')
    text = re.sub(r"[\W_]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def quote_is_grounded(quote: str, source_text: str) -> bool:
    q = normalize_for_match(quote)
    if len(q) < 12:
        return False
    return q in normalize_for_match(source_text)


def extract_citation_numbers(text: str) -> list[int]:
    """Return all citation numbers in a markdown text, in order of appearance."""
    numbers: list[int] = []
    for match in CITATION_RE.finditer(text or ""):
        for part in match.group(1).split(","):
            try:
                numbers.append(int(part.strip()))
            except ValueError:
                continue
    return numbers


def unique_in_order(values: list[int]) -> list[int]:
    seen: set[int] = set()
    out: list[int] = []
    for v in values:
        if v not in seen:
            seen.add(v)
            out.append(v)
    return out


def strip_references_section(markdown: str) -> str:
    """Remove a trailing References/Bibliography heading and everything after it."""
    text = (markdown or "").strip()
    matches = list(REFERENCES_HEADING_RE.finditer(text))
    if not matches:
        return text
    # Only strip if the heading is in the latter part of the article (trailing section)
    match = matches[-1]
    if match.start() > len(text) * 0.5 or match.start() > 600:
        return text[: match.start()].rstrip()
    return text


# Unicode-aware word tokenizer. CJK ideographs/kana/hangul count individually
# (they are not whitespace-delimited); other scripts count contiguous word runs.
WORD_TOKEN_RE = re.compile(
    r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff]"
    r"|[^\W_]+(?:['’\-][^\W_]+)*",
    re.UNICODE,
)


def count_words(text: str) -> int:
    """Approximate word count of markdown content (without reference list).

    Supports any Unicode script (Latin, Cyrillic, Greek, CJK, ...). Previously
    only ASCII ``[A-Za-z0-9]`` runs were counted, which reduced a ~1,200-word
    Ukrainian article to 39 words.
    """
    body = strip_references_section(text or "")
    body = re.sub(r"```.*?```", " ", body, flags=re.S)
    body = re.sub(r"`[^`]*`", " ", body)
    body = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", body)
    body = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", body)
    body = CITATION_RE.sub(" ", body)
    body = re.sub(r"https?://\S+", " ", body)
    body = re.sub(r"[#>*_~|\-]+", " ", body)
    return len(WORD_TOKEN_RE.findall(body))


def slugify(text: str, max_length: int = 80) -> str:
    slug = (text or "").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", slug)
    slug = re.sub(r"-{2,}", "-", slug).strip("-")
    if len(slug) > max_length:
        slug = slug[:max_length].rsplit("-", 1)[0].strip("-")
    return slug or "article"


def truncate(text: str, limit: int, suffix: str = "…") -> str:
    text = text or ""
    if len(text) <= limit:
        return text
    return text[: max(0, limit - len(suffix))].rstrip() + suffix


def canonicalize_url(url: str) -> str:
    """Normalize a URL for deduplication.

    Lowercases scheme/host, drops 'www.', removes fragments and tracking params,
    sorts remaining query params and strips trailing slashes.
    """
    raw = (url or "").strip()
    if not raw:
        return ""
    if raw.startswith("//"):
        raw = "https:" + raw
    try:
        parts = urlsplit(raw)
    except ValueError:
        return raw
    scheme = (parts.scheme or "https").lower()
    if scheme not in ("http", "https"):
        return raw
    host = (parts.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    port = parts.port
    netloc = host
    if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
        netloc = f"{host}:{port}"
    path = re.sub(r"/{2,}", "/", parts.path or "/")
    if len(path) > 1:
        path = path.rstrip("/")
    query_pairs = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=False)
        if k.lower() not in TRACKING_PARAMS and not k.lower().startswith("utm_")
    ]
    query = urlencode(sorted(query_pairs))
    return urlunsplit((scheme, netloc, path, query, ""))


def extract_domain(url: str) -> str:
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def phrase_key(text: str, max_length: int = 80) -> str:
    return slugify(text, max_length=max_length)


def citation_marker(nums: list[int]) -> str:
    return "[" + ", ".join(str(n) for n in nums) + "]"
