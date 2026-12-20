"""Application configuration loaded from environment variables / .env files."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    """Runtime settings.

    Only DEEPSEEK_API_KEY is required to run research. Every other credential
    (LangSmith) is optional and the app degrades gracefully without it.
    """

    model_config = SettingsConfigDict(
        env_file=(str(PROJECT_ROOT / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Application ---
    app_name: str = "DevDigest"
    app_env: str = "development"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # --- DeepSeek / LLM (OpenAI-compatible) ---
    deepseek_api_key: str = ""
    llm_base_url: str = "https://api.deepseek.com"
    llm_model: str = "deepseek-chat"
    llm_temperature: float = 0.3
    llm_max_tokens: int = 8000
    llm_timeout_seconds: float = 180.0
    llm_max_retries: int = 3
    llm_parse_retries: int = 2
    llm_retry_backoff_seconds: float = 1.5

    # --- Pipeline ---
    max_revisions: int = 3
    max_human_revisions: int = 3

    # --- Research ---
    research_max_sources: int = 10
    research_max_queries: int = 5
    research_max_fetch_candidates: int = 16
    research_fetch_timeout_seconds: float = 20.0
    research_search_timeout_seconds: float = 20.0
    research_max_chars_per_source: int = 6000
    research_results_per_query: int = 5
    research_ddgs_backends: str = "auto,google,bing,yahoo,duckduckgo"
    research_enable_ddgs: bool = True
    research_enable_wikipedia: bool = True
    research_enable_arxiv: bool = True
    research_enable_stackexchange: bool = True
    research_enable_hackernews: bool = True
    research_enable_official_docs: bool = True
    research_enable_rss: bool = True
    research_rss_feeds: str = (
        "https://realpython.com/atom.xml,"
        "https://github.blog/feed/,"
        "https://feed.infoq.com/,"
        "https://blog.python.org/feeds/posts/default?alt=rss"
    )
    research_user_agent: str = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 DevDigestResearchBot/1.0"
    )

    # --- Persistence / tracing ---
    database_url: str = ""
    checkpoint_db_path: str = ""
    traces_dir: str = ""

    # --- Optional LangSmith ---
    langchain_api_key: str = ""
    langchain_tracing_v2: bool = False
    langchain_project: str = "devdigest"
    langchain_endpoint: str = "https://api.smith.langchain.com"

    # --- Frontend/export ---
    demo_example_slug: str = "fastapi-vs-django"

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        data_dir = BACKEND_DIR / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{(data_dir / 'devdigest.db').as_posix()}"

    @property
    def resolved_checkpoint_path(self) -> Path:
        if self.checkpoint_db_path:
            path = Path(self.checkpoint_db_path)
        else:
            (BACKEND_DIR / "data").mkdir(parents=True, exist_ok=True)
            path = BACKEND_DIR / "data" / "checkpoints.sqlite"
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def resolved_traces_dir(self) -> Path:
        path = Path(self.traces_dir) if self.traces_dir else PROJECT_ROOT / "traces"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def rss_feed_list(self) -> list[str]:
        return [f.strip() for f in self.research_rss_feeds.split(",") if f.strip()]

    @property
    def ddgs_backend_list(self) -> list[str]:
        return [b.strip() for b in self.research_ddgs_backends.split(",") if b.strip()]

    @property
    def llm_configured(self) -> bool:
        return bool(self.deepseek_api_key.strip())

    @property
    def langsmith_enabled(self) -> bool:
        return bool(self.langchain_api_key.strip()) and bool(self.langchain_tracing_v2)

    @property
    def langsmith_mode(self) -> str:
        return "langsmith" if self.langsmith_enabled else "local"


@lru_cache
def get_settings() -> Settings:
    return Settings()
