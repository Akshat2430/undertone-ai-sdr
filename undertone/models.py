"""Data shapes shared across the pipeline.

ClaimDraft, ResearchResult and Draft are sent to Claude as structured-output
schemas, so every field is required (nullable where optional) and has no default.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class ClaimDraft(BaseModel):
    statement: str = Field(description="One specific, checkable fact, in plain English.")
    category: Literal["company", "person", "signal", "market"]
    source_url: str = Field(description="The exact page URL the fact came from.")
    quote: str = Field(description="Verbatim text from that page that supports the fact, 5-40 words.")
    published: Optional[str] = Field(description="Publication date as YYYY-MM-DD, YYYY-MM or YYYY; null if not shown.")


class ResearchResult(BaseModel):
    company_summary: str = Field(description="What the company does, in at most two plain sentences.")
    person_found: bool = Field(description="True only if the named person's current role was confirmed by a source.")
    claims: list[ClaimDraft]
    gaps: list[str] = Field(description="Things that were looked for but not found or not confirmable.")


class Prospect(BaseModel):
    company: str
    domain: Optional[str]
    person: Optional[str]
    role: Optional[str]


class ResearchFile(ResearchResult):
    """research.json, written by the Claude Code skill after it researches an account."""
    prospect: Prospect


# Verification statuses, strongest first.
VERIFIED = "verified"                    # our own fetch of the page contains the quote
VERIFIED_FETCH = "verified_via_fetch"    # Anthropic's web_fetch copy of the page contains it
VERIFIED_SEARCH = "verified_via_search"  # a web_search citation for that URL contains it
NOT_FOUND = "not_found"                  # page fetched, quote not on it
UNREACHABLE = "unreachable"              # page could not be fetched and no other copy matched

VERIFIED_STATUSES = {VERIFIED, VERIFIED_FETCH, VERIFIED_SEARCH}


class Claim(ClaimDraft):
    id: str
    status: str = UNREACHABLE
    match_score: float = 0.0
    age_days: Optional[int] = None
    stale: bool = False
    note: str = ""

    @property
    def verified(self) -> bool:
        return self.status in VERIFIED_STATUSES

    @property
    def usable(self) -> bool:
        """Verified and recent: can be presented as current."""
        return self.verified and not self.stale

    @property
    def tier(self) -> str:
        """fresh: use freely. background: verified but older, use only with its date. excluded: never."""
        if not self.verified:
            return "excluded"
        return "background" if self.stale else "fresh"


class Adaptation(BaseModel):
    choice: str = Field(description="What you did in the message, concretely.")
    reason: str = Field(description="Why, for this market: name the profile rule or cultural reason.")


class Draft(BaseModel):
    channel: Literal["email", "linkedin", "warm_intro", "whatsapp"]
    language: str
    subject: Optional[str] = Field(description="Email subject line; null for non-email channels.")
    greeting: str
    body: str = Field(description="The message body, without greeting or sign-off.")
    sign_off: str
    claim_ids_used: list[str]
    adaptations: list[Adaptation]
    reviewer_notes: list[str] = Field(description="Anything a human must check or decide before sending.")
