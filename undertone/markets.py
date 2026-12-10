"""Load market profiles from markets/*.yaml."""

from __future__ import annotations

from pathlib import Path

import yaml

MARKETS_DIR = Path(__file__).resolve().parent.parent / "markets"
REQUIRED = {"code", "name", "status", "default_language", "culture_map", "outreach", "channels", "compliance"}


class MarketError(ValueError):
    pass


def load(code: str, markets_dir: Path = MARKETS_DIR) -> dict:
    path = markets_dir / f"{code.upper()}.yaml"
    if not path.exists():
        available = ", ".join(available_codes(markets_dir))
        raise MarketError(f"No profile for market '{code}'. Available: {available}")
    profile = yaml.safe_load(path.read_text(encoding="utf-8"))
    missing = REQUIRED - profile.keys()
    if missing:
        raise MarketError(f"{path.name} is missing: {', '.join(sorted(missing))}")
    profile.setdefault("avoid_phrases", [])
    return profile


def available_codes(markets_dir: Path = MARKETS_DIR) -> list[str]:
    return sorted(p.stem for p in markets_dir.glob("*.yaml"))


def as_prompt(profile: dict, segment: str | None = None) -> str:
    """The profile as Claude sees it. Compliance is kept out: humans handle that."""
    shown = {k: v for k, v in profile.items() if k not in ("compliance", "reviewed_by", "status")}
    if segment:
        segments = profile.get("segments", {})
        if segment not in segments:
            raise MarketError(f"{profile['code']} has no segment '{segment}'. Options: {', '.join(segments) or 'none'}")
        shown["active_segment"] = {segment: segments[segment]}
    return yaml.safe_dump(shown, sort_keys=False, allow_unicode=True, width=100)
