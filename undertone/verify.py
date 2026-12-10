"""Deterministic claim verification. No LLM in this file.

For each claim we try to find its verbatim quote on the cited page, in order:
  1. our own HTTP fetch of the page,
  2. the copy of the page Anthropic's web_fetch tool returned during research,
  3. the cited_text of web_search citations for that URL.
Then we age the claim from its publication date.
"""

from __future__ import annotations

import io
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import httpx
from bs4 import BeautifulSoup
from pypdf import PdfReader
from rapidfuzz import fuzz

from .models import (
    NOT_FOUND,
    UNREACHABLE,
    VERIFIED,
    VERIFIED_FETCH,
    VERIFIED_SEARCH,
    Claim,
)

MATCH_THRESHOLD = 90        # rapidfuzz partial_ratio, 0-100
MIN_FUZZY_CHARS = 25        # shorter quotes must match exactly
MAX_PDF_PAGES = 80
FETCH_TIMEOUT = 15.0
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)

_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"',
                         "–": "-", "—": "-", " ": " "})


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_QUOTES).lower()
    return re.sub(r"\s+", " ", text).strip()


def html_to_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()
    return soup.get_text(" ")


def quote_score(quote: str, text: str) -> float:
    """100 for an exact (normalized) match, else fuzzy partial match for long quotes."""
    q, t = normalize(quote), normalize(text)
    if not q or not t:
        return 0.0
    if q in t:
        return 100.0
    if len(q) < MIN_FUZZY_CHARS:
        return 0.0
    return float(fuzz.partial_ratio(q, t))


def fetch_page(url: str, client: httpx.Client) -> tuple[str | None, str]:
    try:
        resp = client.get(url)
    except httpx.HTTPError as exc:
        return None, f"fetch failed: {type(exc).__name__}"
    if resp.status_code >= 400:
        return None, f"HTTP {resp.status_code}"
    ctype = resp.headers.get("content-type", "")
    if "html" in ctype:
        return html_to_text(resp.text), "ok"
    if ctype.startswith("text/"):
        return resp.text, "ok"
    if "pdf" in ctype or url.lower().endswith(".pdf"):
        try:
            reader = PdfReader(io.BytesIO(resp.content))
            pages = reader.pages[:MAX_PDF_PAGES]
            return " ".join(page.extract_text() or "" for page in pages), "ok (pdf)"
        except Exception as exc:  # pypdf raises many types on malformed files
            return None, f"pdf unreadable: {type(exc).__name__}"
    return None, f"unsupported content-type: {ctype.split(';')[0] or 'unknown'}"


def parse_date(value: str | None) -> date | None:
    if not value:
        return None
    for pattern, build in (
        (r"^(\d{4})-(\d{2})-(\d{2})", lambda m: date(int(m[1]), int(m[2]), int(m[3]))),
        (r"^(\d{4})-(\d{2})$", lambda m: date(int(m[1]), int(m[2]), 1)),
        (r"^(\d{4})$", lambda m: date(int(m[1]), 1, 1)),
    ):
        match = re.match(pattern, value.strip())
        if match:
            try:
                return build(match)
            except ValueError:
                return None
    return None


def _same_page(a: str, b: str) -> bool:
    def key(u: str) -> str:
        return re.sub(r"^https?://(www\.)?", "", u).split("#")[0].rstrip("/").lower()
    return key(a) == key(b)


def verify_claims(
    claims: list[Claim],
    fetched_pages: dict[str, str],
    citations: list[dict],
    today: date | None = None,
    stale_days: int = 365,
    signal_stale_days: int = 180,
    fetch: bool = True,
) -> list[Claim]:
    today = today or date.today()

    pages: dict[str, tuple[str | None, str]] = {}
    if fetch:
        urls = sorted({c.source_url for c in claims})
        with httpx.Client(follow_redirects=True, timeout=FETCH_TIMEOUT,
                          headers={"User-Agent": USER_AGENT}) as client:
            with ThreadPoolExecutor(max_workers=8) as pool:
                for url, result in zip(urls, pool.map(lambda u: fetch_page(u, client), urls), strict=True):
                    pages[url] = result

    for claim in claims:
        text, fetch_note = pages.get(claim.source_url, (None, "not fetched"))
        notes = []

        score = quote_score(claim.quote, text) if text else 0.0
        if score >= MATCH_THRESHOLD:
            claim.status, claim.match_score = VERIFIED, score
        else:
            notes.append(f"own fetch: {fetch_note}" + (f", best match {score:.0f}" if text else ""))
            fetch_copy = next((t for u, t in fetched_pages.items() if _same_page(u, claim.source_url)), None)
            fscore = quote_score(claim.quote, fetch_copy) if fetch_copy else 0.0
            cites = [c["cited_text"] for c in citations if _same_page(c["url"], claim.source_url)]
            cscore = max((quote_score(claim.quote, t) for t in cites), default=0.0)
            # A citation snippet is short; also accept it being contained in the quote.
            cscore = max([cscore] + [100.0 for t in cites if len(t) >= MIN_FUZZY_CHARS
                                     and normalize(t) in normalize(claim.quote)])
            if fscore >= MATCH_THRESHOLD:
                claim.status, claim.match_score = VERIFIED_FETCH, fscore
            elif cscore >= MATCH_THRESHOLD:
                claim.status, claim.match_score = VERIFIED_SEARCH, cscore
            elif text is not None or fetch_copy is not None:
                claim.status, claim.match_score = NOT_FOUND, max(score, fscore, cscore)
            else:
                claim.status, claim.match_score = UNREACHABLE, cscore

        published = parse_date(claim.published)
        if published:
            claim.age_days = max((today - published).days, 0)
            limit = signal_stale_days if claim.category == "signal" else stale_days
            if claim.age_days > limit:
                claim.stale = True
                notes.append(f"older than {limit} days")
        elif claim.category == "signal":
            notes.append("undated signal: check recency")

        claim.note = "; ".join(notes)
    return claims
