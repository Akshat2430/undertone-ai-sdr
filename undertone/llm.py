"""Claude client settings and usage accounting."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import anthropic

MODEL = "claude-opus-5-5"
# Server-side refusal fallback: if the model declines, the API reroutes in the same call.
FALLBACK_BETA = "server-side-fallback-2026-07-01"
FALLBACK_KW = {"betas": [FALLBACK_BETA], "fallbacks": "default"}

# Approximate list prices, USD, used only for the cost line in the brief.
PRICE_IN, PRICE_OUT, PRICE_CACHE_READ = 4.00 / 1e6, 20.00 / 1e6, 0.20 / 1e6
PRICE_CACHE_WRITE = PRICE_IN * 1.25  # 5-minute cache writes
PRICE_WEB_SEARCH = 10.00 / 1000


class ClaudeRefused(RuntimeError):
    pass


def load_dotenv(path: Path) -> None:
    """Minimal .env loader: KEY=VALUE lines, existing env wins."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def client() -> anthropic.Anthropic:
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    # Credentials resolve from ANTHROPIC_API_KEY or an `ant auth login` profile.
    return anthropic.Anthropic(timeout=900.0)


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    web_searches: int = 0
    web_fetches: int = 0
    calls: int = 0
    models: set[str] = field(default_factory=set)

    def add(self, response) -> None:
        u = response.usage
        self.calls += 1
        self.models.add(response.model)
        self.input_tokens += u.input_tokens or 0
        self.output_tokens += u.output_tokens or 0
        self.cache_read_tokens += getattr(u, "cache_read_input_tokens", 0) or 0
        self.cache_write_tokens += getattr(u, "cache_creation_input_tokens", 0) or 0
        stu = getattr(u, "server_tool_use", None)
        if stu:
            self.web_searches += getattr(stu, "web_search_requests", 0) or 0
            self.web_fetches += getattr(stu, "web_fetch_requests", 0) or 0

    @property
    def cost_usd(self) -> float:
        return (self.input_tokens * PRICE_IN + self.output_tokens * PRICE_OUT
                + self.cache_read_tokens * PRICE_CACHE_READ + self.cache_write_tokens * PRICE_CACHE_WRITE
                + self.web_searches * PRICE_WEB_SEARCH)

    def to_dict(self) -> dict:
        return {"calls": self.calls, "models": sorted(self.models), "input_tokens": self.input_tokens,
                "output_tokens": self.output_tokens, "cache_read_tokens": self.cache_read_tokens,
                "cache_write_tokens": self.cache_write_tokens,
                "web_searches": self.web_searches, "web_fetches": self.web_fetches,
                "approx_cost_usd": round(self.cost_usd, 3)}


def check_stop(response, step: str) -> None:
    if response.stop_reason == "refusal":
        details = getattr(response, "stop_details", None)
        reason = getattr(details, "explanation", None) or "no explanation given"
        raise ClaudeRefused(f"{step}: Claude declined ({reason}).")
    if response.stop_reason == "max_tokens":
        raise RuntimeError(f"{step}: response hit max_tokens and was cut off.")
