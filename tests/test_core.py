from datetime import date

import pytest

from undertone import markets
from undertone.lint import lint_draft, numbers_in
from undertone.models import Claim, Draft
from undertone.verify import parse_date, quote_score, verify_claims

PAGE = "Acme GmbH today announced a €40 million Series B led by Example Ventures to expand into the Nordics."


def claim(**kw) -> Claim:
    base = dict(id="c1", statement="Acme raised a €40M Series B.", category="signal",
                source_url="https://acme.example/press", quote="announced a €40 million Series B led by Example Ventures",
                published="2026-10-01")
    return Claim(**{**base, **kw})


# --- quote matching -------------------------------------------------------------

def test_exact_quote_matches_despite_case_and_whitespace():
    assert quote_score("ANNOUNCED a  €40 million\nSeries B", PAGE) == 100


def test_curly_quotes_and_dashes_normalised():
    assert quote_score("Acme’s plan — expand", "Acme's plan - expand now") == 100


def test_fabricated_quote_fails():
    assert quote_score("announced a €400 million Series C led by SoftBank", PAGE) < 90


def test_short_quote_needs_exact_match():
    assert quote_score("Series C", PAGE) == 0


# --- verification paths (no network) ----------------------------------------------

def test_verified_via_fetch_tool_copy():
    [c] = verify_claims([claim()], {"https://www.acme.example/press/": PAGE}, [], today=date(2026, 12, 10), fetch=False)
    assert c.status == "verified_via_fetch" and c.usable


def test_verified_via_search_citation():
    cites = [{"url": "https://acme.example/press", "cited_text": PAGE}]
    [c] = verify_claims([claim()], {}, cites, today=date(2026, 12, 10), fetch=False)
    assert c.status == "verified_via_search" and c.usable


def test_quote_not_on_page():
    [c] = verify_claims([claim(quote="Acme was acquired by a large competitor last spring for an undisclosed sum")],
                        {"https://acme.example/press": PAGE}, [], today=date(2026, 12, 10), fetch=False)
    assert c.status == "not_found" and not c.usable


def test_unreachable_without_any_copy():
    [c] = verify_claims([claim()], {}, [], today=date(2026, 12, 10), fetch=False)
    assert c.status == "unreachable" and not c.usable


def test_stale_signal_becomes_background():
    [c] = verify_claims([claim(published="2026-01-15")], {"https://acme.example/press": PAGE}, [],
                        today=date(2026, 12, 10), fetch=False)
    assert c.stale and not c.usable and c.tier == "background"


def test_unverified_claim_is_excluded_even_if_recent():
    [c] = verify_claims([claim()], {}, [], today=date(2026, 12, 10), fetch=False)
    assert c.tier == "excluded"


def test_parse_date_forms():
    assert parse_date("2026-03-04") == date(2026, 3, 4)
    assert parse_date("2026-03") == date(2026, 3, 1)
    assert parse_date("2026") == date(2026, 1, 1)
    assert parse_date("unknown") is None


# --- draft lint -------------------------------------------------------------------

def draft(body: str, used=("c1",), subject=None) -> Draft:
    return Draft(channel="email", language="en", subject=subject, greeting="Hi Jane,", body=body,
                 sign_off="Best, Sam", claim_ids_used=list(used), adaptations=[], reviewer_notes=[])


def test_numbers_extraction_ignores_single_digits():
    assert numbers_in("Saw your €40 million round; 2 ideas, 35% faster") == {"40m", "35%"}
    assert numbers_in("€40M") == numbers_in("€40 million")
    assert numbers_in("3 xylophones and 12 mangoes") == {"12"}
    assert numbers_in("Worth a 20-minute call? Or 15 mins? 30分") == set()


def test_lint_passes_supported_number():
    good = claim(status="verified")
    assert lint_draft(draft("Congrats on the €40 million Series B."), [good], "", []) == []


def test_lint_flags_invented_number_and_bad_claim():
    bad = claim(status="not_found")
    issues = lint_draft(draft("We cut onboarding time by 63%."), [bad], "", ["game-changer"])
    assert any("63%" in i for i in issues)
    assert any(i.startswith("ERROR") and "c1" in i for i in issues)


def test_lint_warns_on_background_claim():
    old = claim(status="verified", stale=True)
    issues = lint_draft(draft("Since your €40 million Series B last year..."), [old], "", [])
    assert issues and issues[0].startswith("WARN") and "c1" in issues[0]


def test_lint_allows_numbers_from_offer():
    assert lint_draft(draft("We cut onboarding time by 63%.", used=()), [], "Result: onboarding time down 63%", []) == []


def test_lint_flags_avoid_phrase():
    issues = lint_draft(draft("This is a game-changer.", used=()), [], "", ["game-changer"])
    assert any("game-changer" in i for i in issues)


# --- market profiles --------------------------------------------------------------

@pytest.mark.parametrize("code", markets.available_codes())
def test_every_profile_loads_and_renders(code):
    profile = markets.load(code)
    rendered = markets.as_prompt(profile)
    assert "compliance" not in rendered.split("\n")[0]
    assert profile["compliance"]["disclaimer"]
    assert 1 <= min(profile["culture_map"].values()) and max(profile["culture_map"].values()) <= 10


def test_unknown_market_and_segment():
    with pytest.raises(markets.MarketError):
        markets.load("XX")
    with pytest.raises(markets.MarketError):
        markets.as_prompt(markets.load("IN"), "government")
    assert "startup" in markets.as_prompt(markets.load("IN"), "startup")
