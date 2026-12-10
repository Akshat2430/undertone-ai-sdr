"""Step 3: write the message for one market, from verified claims only."""

from __future__ import annotations

from . import markets
from .llm import FALLBACK_KW, MODEL, Usage, check_stop
from .models import Claim, Draft

DRAFT_SYSTEM = """\
You write first-touch B2B outreach on behalf of the sender described in the OFFER.

Write for the prospect's business culture as described in the MARKET PROFILE below. Adapt the things
that change how a message lands: register and greeting, what comes first (context, proof, or ask),
how proof is framed, how direct the ask is, length, and channel. Translating words is not adapting.

Hard rules:
- Facts about the prospect may come only from the VERIFIED CLAIMS. List every claim id you rely on
  in claim_ids_used. No other facts about the prospect or their company.
- Prefer FRESH claims. A BACKGROUND claim can be the reason for writing if it is still the most relevant
  thing, as long as the message is accurate about when it happened.
- If the prospect's name is unknown, use the placeholder [first name] or [last name]; never invent one.
- Never invent the sender's availability. Where the profile wants concrete meeting times, write placeholders
  such as [date 1] and [date 2] for the sender to fill in.
- No numbers, customer names, or results that are not in the claims or the OFFER.
- No invented mutual connections, shared history, or compliments.
- If no claim gives a genuine reason to write to this person now, write a shorter, honest message that
  does not pretend to be personalised, and say so in reviewer_notes.
- Pick the channel from the profile's ranked channels unless one is specified. If it is linkedin, keep
  the whole message under 600 characters. If it is warm_intro, write the short note the sender would
  send to the introducer, plus the forwardable blurb, in the body.
- adaptations: list 3-6 concrete choices you made and the profile rule or cultural reason behind each.
- reviewer_notes: anything a human must check or decide before this is sent.
- Write the message in the requested language.

MARKET PROFILE:
{profile}"""


def _claims_block(claims: list[Claim]) -> str:
    fresh = [c for c in claims if c.tier == "fresh"]
    background = [c for c in claims if c.tier == "background"]
    def fmt(c: Claim) -> str:
        return f"[{c.id}] ({c.category}, {c.published or 'undated'}) {c.statement}"
    out = ["FRESH (recent, verified):"] + ([fmt(c) for c in fresh] or ["(none)"])
    out += ["", "BACKGROUND (verified but older: only use with its timing stated accurately, "
                "e.g. 'since your June launch', never as news):"] + ([fmt(c) for c in background] or ["(none)"])
    return "\n".join(out)


def build_request(*, profile: dict, claims: list[Claim], company_summary: str, offer: str, prospect: str,
                  language: str | None, channel: str | None, segment: str | None) -> tuple[str, str]:
    """(system, user) for drafting. Shared by the API path and the Claude Code skill."""
    system = DRAFT_SYSTEM.format(profile=markets.as_prompt(profile, segment))
    user = (
        f"PROSPECT:\n{prospect}\n\nCOMPANY SUMMARY:\n{company_summary}\n\n"
        f"VERIFIED CLAIMS:\n{_claims_block(claims)}\n\nOFFER:\n{offer}\n\n"
        f"Language: {language or profile['default_language']}\n"
        f"Channel: {channel or 'choose from the profile'}"
    )
    return system, user


def write_draft(client, *, profile: dict, claims: list[Claim], company_summary: str, offer: str,
                prospect: str, language: str | None, channel: str | None, segment: str | None,
                usage: Usage) -> Draft:
    system, user = build_request(profile=profile, claims=claims, company_summary=company_summary, offer=offer,
                                 prospect=prospect, language=language, channel=channel, segment=segment)
    response = client.beta.messages.parse(
        model=MODEL, max_tokens=16000, system=system,
        messages=[{"role": "user", "content": user}],
        output_format=Draft, output_config={"effort": "high"}, **FALLBACK_KW,
    )
    usage.add(response)
    check_stop(response, f"draft {profile['code']}")
    return response.parsed_output
