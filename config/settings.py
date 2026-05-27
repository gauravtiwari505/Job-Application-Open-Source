import os
from pathlib import Path

import yaml
from pydantic_settings import BaseSettings
from pydantic import Field


BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    # API Keys
    anthropic_api_key: str = ""
    serpapi_key: str = ""

    # Paths
    cv_path: str = str(BASE_DIR / "cv" / "base_cv.md")
    data_dir: str = str(BASE_DIR / "data")

    # Pipeline
    min_match_score: int = 60
    pipeline_log_level: str = "INFO"

    # Auth (for local web UI)
    app_password: str = ""
    session_secret: str = "change-me-in-production"

    # Claude model
    claude_model: str = "claude-sonnet-4-20250514"

    model_config = {"env_file": str(BASE_DIR / ".env"), "extra": "ignore"}


class SearchProfile:
    """Loaded from search_profiles.yaml."""

    def __init__(self, data: dict):
        self.search_queries: list[str] = data.get("search_queries", [])
        self.locations: list[str] = data.get("locations", [])
        self.filters: dict = data.get("filters", {})
        self.serpapi: dict = data.get("serpapi", {})

    @property
    def min_match_score(self) -> int:
        return self.filters.get("min_match_score", 60)

    @property
    def exclude_companies(self) -> list[str]:
        return self.filters.get("exclude_companies", [])

    @property
    def max_days_old(self) -> int:
        return self.filters.get("max_days_old", 7)

    @property
    def results_per_query(self) -> int:
        return self.serpapi.get("results_per_query", 20)


def load_search_profile() -> SearchProfile:
    config_path = BASE_DIR / "config" / "search_profiles.yaml"
    with open(config_path) as f:
        data = yaml.safe_load(f)
    return SearchProfile(data)


def load_candidate_profile() -> dict:
    """Load candidate profile from YAML. Returns empty dict if file not found."""
    config_path = BASE_DIR / "config" / "candidate_profile.yaml"
    if not config_path.exists():
        return {}
    with open(config_path) as f:
        data = yaml.safe_load(f)
    return data.get("candidate", {})


class TargetCompany:
    """A single company from target_companies.yaml."""

    def __init__(self, data: dict):
        self.name: str = data["name"]
        self.platform: str = data["platform"]
        self.enabled: bool = data.get("enabled", True)
        self.board_id: str | None = data.get("board_id")
        self.company_id: str | None = data.get("company_id")
        self.careers_url: str | None = data.get("careers_url")


class CareerPageConfig:
    """Loaded from target_companies.yaml."""

    def __init__(self, data: dict):
        config = data.get("career_page_scan", {})
        self.enabled: bool = config.get("enabled", True)
        self.companies: list[TargetCompany] = [
            TargetCompany(c) for c in config.get("companies", [])
        ]
        filters = config.get("role_filters", {})
        self.title_patterns: list[str] = filters.get("title_patterns", [])
        self.location_patterns: list[str] = filters.get("location_patterns", [])

    @property
    def enabled_companies(self) -> list[TargetCompany]:
        return [c for c in self.companies if c.enabled]


def load_target_companies() -> CareerPageConfig:
    """Load career page scanning config. Returns empty config if file not found."""
    config_path = BASE_DIR / "config" / "target_companies.yaml"
    if not config_path.exists():
        return CareerPageConfig({})
    with open(config_path) as f:
        data = yaml.safe_load(f)
    return CareerPageConfig(data)


settings = Settings()
