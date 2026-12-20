"""Source classification, credibility scoring and relevance heuristics."""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.core.text import extract_domain

STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "if", "then", "than", "so", "of", "to", "in", "on", "for", "with",
    "without", "at", "by", "from", "as", "is", "are", "was", "were", "be", "been", "being", "am", "do", "does",
    "did", "have", "has", "had", "will", "would", "should", "could", "can", "may", "might", "must", "shall",
    "this", "that", "these", "those", "it", "its", "they", "them", "their", "we", "our", "you", "your", "i",
    "my", "me", "he", "she", "his", "her", "not", "no", "yes", "about", "into", "over", "under", "between",
    "better", "best", "worse", "worst", "good", "bad", "more", "most", "less", "least", "really", "actually",
    "use", "using", "used", "make", "makes", "making", "need", "needs", "want", "way", "ways", "when", "what",
    "which", "who", "whom", "whose", "why", "how", "where", "there", "here", "also", "just", "very", "much",
    "many", "some", "any", "all", "each", "every", "both", "either", "neither", "one", "two", "still", "yet",
    "vs", "versus", "compare", "comparison", "compared", "review", "guide", "guide", "explained", "complete",
    "ultimate", "modern", "today", "new", "latest", "2024", "2025", "2026", "2023",
}

GENERIC_QUERY_WORDS = {
    "official", "documentation", "docs", "benchmark", "benchmarks", "performance", "analysis", "evidence",
    "pros", "cons", "limitations", "criticism", "critique", "arguments", "case", "against", "support",
    "experience", "real", "world", "data", "study", "studies", "research", "paper", "papers", "article",
    "articles", "discussion", "discussions", "opinion", "opinions", "overview", "introduction", "tutorial",
    "example", "examples", "source", "sources", "web", "search", "recent", "developments", "evidence",
}


@dataclass(frozen=True)
class DomainInfo:
    score: int
    source_type: str


# Curated domain knowledge used only to estimate credibility/type — never to invent content.
DOMAIN_INFO: dict[str, DomainInfo] = {
    # Official documentation
    "fastapi.tiangolo.com": DomainInfo(96, "official_docs"),
    "docs.djangoproject.com": DomainInfo(96, "official_docs"),
    "djangoproject.com": DomainInfo(92, "official_docs"),
    "docs.python.org": DomainInfo(96, "official_docs"),
    "python.org": DomainInfo(92, "official_docs"),
    "peps.python.org": DomainInfo(94, "official_docs"),
    "discuss.python.org": DomainInfo(80, "official_docs"),
    "go.dev": DomainInfo(95, "official_docs"),
    "golang.org": DomainInfo(93, "official_docs"),
    "pkg.go.dev": DomainInfo(92, "official_docs"),
    "doc.rust-lang.org": DomainInfo(96, "official_docs"),
    "rust-lang.org": DomainInfo(92, "official_docs"),
    "postgresql.org": DomainInfo(96, "official_docs"),
    "mongodb.com": DomainInfo(92, "official_docs"),
    "react.dev": DomainInfo(95, "official_docs"),
    "nodejs.org": DomainInfo(94, "official_docs"),
    "typescriptlang.org": DomainInfo(93, "official_docs"),
    "docs.docker.com": DomainInfo(95, "official_docs"),
    "kubernetes.io": DomainInfo(95, "official_docs"),
    "redis.io": DomainInfo(93, "official_docs"),
    "developer.mozilla.org": DomainInfo(94, "official_docs"),
    "docs.github.com": DomainInfo(93, "official_docs"),
    "learn.microsoft.com": DomainInfo(90, "official_docs"),
    "docs.aws.amazon.com": DomainInfo(90, "official_docs"),
    "cloud.google.com": DomainInfo(90, "official_docs"),
    "flask.palletsprojects.com": DomainInfo(94, "official_docs"),
    "sqlalchemy.org": DomainInfo(92, "official_docs"),
    "docs.pydantic.dev": DomainInfo(94, "official_docs"),
    "pydantic.dev": DomainInfo(92, "official_docs"),
    "docs.langchain.com": DomainInfo(93, "official_docs"),
    "langchain-ai.github.io": DomainInfo(90, "official_docs"),
    "nextjs.org": DomainInfo(93, "official_docs"),
    "vuejs.org": DomainInfo(93, "official_docs"),
    # Academic
    "arxiv.org": DomainInfo(90, "academic"),
    "dl.acm.org": DomainInfo(90, "academic"),
    "acm.org": DomainInfo(89, "academic"),
    "ieee.org": DomainInfo(89, "academic"),
    "nature.com": DomainInfo(92, "academic"),
    "sciencedirect.com": DomainInfo(85, "academic"),
    "openreview.net": DomainInfo(86, "academic"),
    "proceedings.nips.cc": DomainInfo(86, "academic"),
    "proceedings.mlr.press": DomainInfo(86, "academic"),
    "semanticscholar.org": DomainInfo(82, "academic"),
    # Engineering blogs
    "netflixtechblog.com": DomainInfo(88, "engineering_blog"),
    "engineering.fb.com": DomainInfo(88, "engineering_blog"),
    "blog.cloudflare.com": DomainInfo(88, "engineering_blog"),
    "github.blog": DomainInfo(88, "engineering_blog"),
    "stackoverflow.blog": DomainInfo(85, "engineering_blog"),
    "research.google": DomainInfo(90, "engineering_blog"),
    "deepmind.google": DomainInfo(90, "engineering_blog"),
    "openai.com": DomainInfo(86, "engineering_blog"),
    "anthropic.com": DomainInfo(86, "engineering_blog"),
    "blog.python.org": DomainInfo(88, "engineering_blog"),
    "pythoninsider.blogspot.com": DomainInfo(84, "engineering_blog"),
    "engineering.atspotify.com": DomainInfo(85, "engineering_blog"),
    "uber.com": DomainInfo(84, "engineering_blog"),
    "airbnb.tech": DomainInfo(84, "engineering_blog"),
    "engineering.linkedin.com": DomainInfo(85, "engineering_blog"),
    # Technology publications
    "infoq.com": DomainInfo(82, "tech_publication"),
    "realpython.com": DomainInfo(85, "tech_publication"),
    "martinfowler.com": DomainInfo(88, "tech_publication"),
    "thoughtworks.com": DomainInfo(84, "tech_publication"),
    "jetbrains.com": DomainInfo(83, "tech_publication"),
    "thenewstack.io": DomainInfo(74, "tech_publication"),
    "arstechnica.com": DomainInfo(82, "tech_publication"),
    "theregister.com": DomainInfo(76, "tech_publication"),
    "zdnet.com": DomainInfo(72, "tech_publication"),
    "techcrunch.com": DomainInfo(72, "tech_publication"),
    "venturebeat.com": DomainInfo(70, "tech_publication"),
    "testdriven.io": DomainInfo(76, "tech_publication"),
    "betterstack.com": DomainInfo(75, "tech_publication"),
    "pythonspeed.com": DomainInfo(78, "tech_publication"),
    "blog.logrocket.com": DomainInfo(74, "tech_publication"),
    "hackernoon.com": DomainInfo(62, "tech_publication"),
    "towardsdatascience.com": DomainInfo(68, "tech_publication"),
    "medium.com": DomainInfo(58, "tech_publication"),
    "dev.to": DomainInfo(60, "tech_publication"),
    "hashnode.dev": DomainInfo(56, "tech_publication"),
    "substack.com": DomainInfo(56, "tech_publication"),
    # Community / reference
    "stackoverflow.com": DomainInfo(68, "community"),
    "stackexchange.com": DomainInfo(66, "community"),
    "news.ycombinator.com": DomainInfo(62, "community"),
    "reddit.com": DomainInfo(55, "community"),
    "lobste.rs": DomainInfo(60, "community"),
    "en.wikipedia.org": DomainInfo(78, "reference"),
    "wikipedia.org": DomainInfo(78, "reference"),
    "github.com": DomainInfo(82, "other"),
}

SOURCE_TYPE_PRIORITY: dict[str, float] = {
    "official_docs": 1.0,
    "academic": 0.95,
    "engineering_blog": 0.9,
    "tech_publication": 0.8,
    "reference": 0.75,
    "community": 0.65,
    "other": 0.6,
}

EXCLUDED_DOMAINS = {
    "facebook.com", "instagram.com", "x.com", "twitter.com", "tiktok.com", "pinterest.com",
    "linkedin.com", "youtube.com", "youtu.be", "spotify.com", "apple.com", "play.google.com",
    "amazon.com", "ebay.com", "walmart.com", "quora.com", "tripadvisor.com",
}
EXCLUDED_EXTENSIONS = (".pdf", ".zip", ".gz", ".exe", ".dmg", ".mp3", ".mp4", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico", ".css", ".js")


def match_domain_info(domain: str) -> DomainInfo | None:
    host = (domain or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host in DOMAIN_INFO:
        return DOMAIN_INFO[host]
    # longest suffix match for subdomains, e.g. docs.github.com -> github.com
    best: tuple[int, DomainInfo] | None = None
    for known, info in DOMAIN_INFO.items():
        if host.endswith("." + known) or host == known:
            if best is None or len(known) > best[0]:
                best = (len(known), info)
    return best[1] if best else None


def classify_url(url: str, provider: str = "") -> tuple[int, str, str]:
    """Return (credibility_score, credibility_level, source_type)."""
    domain = extract_domain(url)
    info = match_domain_info(domain)
    if info is not None:
        score, source_type = info.score, info.source_type
    elif provider == "official_docs":
        score, source_type = 94, "official_docs"
    elif provider == "arxiv":
        score, source_type = 90, "academic"
    elif provider == "wikipedia":
        score, source_type = 78, "reference"
    elif provider == "stackexchange":
        score, source_type = 66, "community"
    elif provider == "hackernews":
        score, source_type = 60, "community"
    elif provider == "rss":
        score, source_type = 72, "tech_publication"
    else:
        score, source_type = 55, "other"
    level = "high" if score >= 80 else ("medium" if score >= 60 else "low")
    return score, level, source_type


def _stem(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def key_terms(text: str, *, remove_generic_queries: bool = False) -> list[str]:
    # Unicode-aware tokens so non-English topics/queries are still scored.
    words = re.findall(r"[^\W_][^\W_+#.]*", (text or "").lower(), re.UNICODE)
    out: list[str] = []
    for word in words:
        word = word.strip(".")
        if len(word) < 2 or word in STOPWORDS:
            continue
        if remove_generic_queries and word in GENERIC_QUERY_WORDS:
            continue
        stemmed = _stem(word)
        if stemmed in STOPWORDS:
            continue
        if stemmed not in out:
            out.append(stemmed)
    return out


_INFLECTION_SUFFIXES = ("ing", "ers", "er", "ions", "ion", "es", "ed", "s", "al")


def _term_matches(term: str, doc_tokens: set[str]) -> bool:
    """Whole-token match (with conservative plural/gerund suffixes), never raw substring.

    Prevents false positives such as topic term "work" matching "workflow".
    """
    if term in doc_tokens:
        return True
    if len(term) < 4:
        return False
    return any(
        len(tok) > len(term) and tok.startswith(term) and tok[len(term):] in _INFLECTION_SUFFIXES
        for tok in doc_tokens
    )


def compute_relevance(topic: str, query: str, title: str, snippet: str) -> float:
    topic_terms = key_terms(topic, remove_generic_queries=True)
    query_terms = key_terms(query, remove_generic_queries=True)
    doc_tokens = set(key_terms(f"{title} {snippet}"))
    title_tokens = set(key_terms(title or ""))
    if not topic_terms:
        return 0.0
    if not doc_tokens:
        return 0.0
    topic_hits = sum(1 for t in topic_terms if _term_matches(t, doc_tokens))
    topic_score = topic_hits / len(topic_terms)
    if query_terms:
        query_hits = sum(1 for t in query_terms if _term_matches(t, doc_tokens))
        query_score = query_hits / len(query_terms)
    else:
        query_score = topic_score
    title_bonus = 0.12 * sum(1 for t in topic_terms if _term_matches(t, title_tokens)) / len(topic_terms)
    score = 0.55 * topic_score + 0.45 * query_score + title_bonus
    return round(max(0.0, min(1.0, score)), 3)


def is_excluded_url(url: str) -> bool:
    lower = (url or "").lower()
    if not lower.startswith(("http://", "https://")):
        return True
    domain = extract_domain(url)
    for excluded in EXCLUDED_DOMAINS:
        if domain == excluded or domain.endswith("." + excluded):
            return True
    path = lower.split("?", 1)[0]
    if any(path.endswith(ext) for ext in EXCLUDED_EXTENSIONS):
        return True
    return False


def rank_candidate(credibility_score: int, source_type: str, relevance: float) -> float:
    priority = SOURCE_TYPE_PRIORITY.get(source_type, 0.6)
    return round(0.45 * (credibility_score / 100.0) + 0.40 * relevance + 0.15 * priority, 4)
