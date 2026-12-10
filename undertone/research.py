"""Step 1: account research with Claude's web search and fetch tools.

Two calls: an open research pass that browses, then a structured pass that turns
the notes into claims. Alongside the notes we keep what the tools actually
returned (page copies and citation snippets) so verify.py can check quotes
against real page text rather than the model's memory of it.
"""

from __future__ import annotations

from .llm import FALLBACK_KW, MODEL, Usage, check_stop
from .models import Claim, ResearchResult

TOOLS = [
    {"type": "web_search_20260318", "name": "web_search", "max_uses": 10},
    {"type": "web_fetch_20260318", "name": "web_fetch", "max_uses": 8, "max_content_tokens": 12000},
]
MAX_CONTINUATIONS = 8

RESEARCH_RULES = """\
You research one B2B account so that a person can write a short, accurate first message to someone there.
Accuracy matters more than volume: one wrong fact in a cold message costs all credibility.

Find, using web search and web fetch:
1. What the company does, in plain words.
2. Specific developments from the last 12 months: funding, launches, market expansion, leadership changes,
   hiring patterns, partnerships, regulatory events, things leadership has said publicly.
3. The named person, if given: confirm their current role, and anything they have said publicly
   (interviews, talks, articles, company pages). If you cannot confirm it, say so. Never guess.
4. Anything specific to doing business with them in the target market.

Sourcing rules:
- Prefer primary sources: the company's own site, press releases, filings, interviews. Use news coverage
  when the primary source isn't available.
- Avoid LinkedIn, Crunchbase and other login-walled pages as sources where an open page says the same thing.
- Fetch the page before you quote it, so the quote is copied from the page itself.
- Each quote is checked later by code that fetches the page and searches for it. A paraphrase fails that check
  and the fact is thrown away. Copy the words exactly."""

FACTS_FORMAT = """\
Finish with a FACTS list. One fact per entry, in exactly this shape:
FACT: <one specific, checkable statement>
CATEGORY: company | person | signal | market
URL: <exact URL of the page>
QUOTE: "<5-40 words copied character for character from that page>"
DATE: <publication date YYYY-MM-DD if shown, else unknown>

Then a GAPS list: what you looked for and could not find or confirm.
Include 6-15 facts. Only include facts you have a URL and a verbatim quote for."""

RESEARCH_SYSTEM = RESEARCH_RULES + "\n\n" + FACTS_FORMAT

EXTRACT_SYSTEM = """\
Convert research notes into structured claims. Copy, do not improve:
- statement: the FACT line, lightly cleaned up.
- source_url and quote: copied exactly from the notes. Do not change a single word of a quote.
- published: the DATE in YYYY-MM-DD, YYYY-MM or YYYY form, or null if unknown.
- Drop any fact without both a URL and a quote. Add nothing that is not in the notes."""


def _harvest(content, fetched_pages: dict[str, str], citations: list[dict]) -> list[str]:
    """Collect text, page copies from web_fetch, and web_search citations from one response."""
    texts = []
    for block in content:
        btype = getattr(block, "type", "")
        if btype == "text":
            texts.append(block.text)
            for cite in getattr(block, "citations", None) or []:
                url = getattr(cite, "url", None)
                cited = getattr(cite, "cited_text", None)
                if url and cited:
                    citations.append({"url": url, "cited_text": cited})
        elif btype == "web_fetch_tool_result":
            result = getattr(block, "content", None)
            if getattr(result, "type", "") != "web_fetch_result":
                continue
            doc = getattr(result, "content", None)
            source = getattr(doc, "source", None)
            data = getattr(source, "data", None)
            if result.url and isinstance(data, str) and getattr(source, "type", "") == "text":
                fetched_pages[result.url] = data
    return texts


def research_account(client, *, company: str, domain: str | None, person: str | None, role: str | None,
                     market_name: str, usage: Usage, log=print) -> tuple[str, ResearchResult, dict, list]:
    target = f"Company: {company}" + (f" ({domain})" if domain else "")
    if person or role:
        target += f"\nPerson: {person or 'unknown name'}" + (f", {role}" if role else "")
    target += f"\nTarget market for the outreach: {market_name}"

    messages = [{"role": "user", "content": f"Research this account.\n\n{target}"}]
    fetched_pages: dict[str, str] = {}
    citations: list[dict] = []
    notes: list[str] = []
    container_id = None

    for _ in range(MAX_CONTINUATIONS):
        extra = {"container": container_id} if container_id else {}
        response = client.beta.messages.create(
            model=MODEL, max_tokens=16000, system=RESEARCH_SYSTEM, tools=TOOLS, messages=messages,
            output_config={"effort": "high"}, cache_control={"type": "ephemeral"}, **FALLBACK_KW, **extra,
        )
        usage.add(response)
        notes += _harvest(response.content, fetched_pages, citations)
        container = getattr(response, "container", None)
        if container is not None:
            container_id = getattr(container, "id", container_id)
        if response.stop_reason == "pause_turn":
            log(f"  research continuing ({usage.web_searches} searches, {usage.web_fetches} fetches so far)")
            messages.append({"role": "assistant", "content": response.content})
            continue
        check_stop(response, "research")
        break
    else:
        raise RuntimeError("research: still paused after the maximum number of continuations.")

    notes_text = "\n".join(notes).strip()
    log(f"  research done: {usage.web_searches} searches, {usage.web_fetches} fetches, "
        f"{len(fetched_pages)} page copies, {len(citations)} citations")

    parsed = client.beta.messages.parse(
        model=MODEL, max_tokens=16000, system=EXTRACT_SYSTEM,
        messages=[{"role": "user", "content": notes_text}],
        output_format=ResearchResult, output_config={"effort": "low"}, **FALLBACK_KW,
    )
    usage.add(parsed)
    check_stop(parsed, "extract")
    return notes_text, parsed.parsed_output, fetched_pages, citations


def to_claims(result: ResearchResult) -> list[Claim]:
    return [Claim(id=f"c{i}", **draft.model_dump()) for i, draft in enumerate(result.claims, start=1)]
