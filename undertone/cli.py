"""undertone: outbound that's checked against its sources and written for the market it's going to.

  python -m undertone run --company "Acme" --domain acme.com --person "Jane Doe" --role "VP Ops" \\
      --market DE --offer offer.md --compare US
  python -m undertone redraft runs/<run-dir> --market JP
  python -m undertone markets
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

import anthropic

from . import markets
from .draft import write_draft
from .lint import lint_draft
from .llm import ClaudeRefused, Usage, client
from .models import Claim
from .report import render
from .research import research_account, to_claims
from .verify import verify_claims

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "runs"


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40]


def _prospect_text(p: dict) -> str:
    lines = [f"Company: {p['company']}"]
    if p.get("person"):
        lines.append(f"Name: {p['person']}")
    if p.get("role"):
        lines.append(f"Role: {p['role']}")
    return "\n".join(lines)


def _draft_into(run: dict, cl, code: str, role: str, usage: Usage,
                lang: str | None = None, channel: str | None = None, segment: str | None = None) -> None:
    profile = markets.load(code)
    claims = [Claim(**c) for c in run["claims"]]
    print(f"Drafting for {profile['name']}...")
    draft = write_draft(cl, profile=profile, claims=claims, company_summary=run["company_summary"],
                        offer=run["offer"], prospect=_prospect_text(run["prospect"]),
                        language=lang, channel=channel, segment=segment, usage=usage)
    allowed = run["offer"] + " " + _prospect_text(run["prospect"])
    issues = lint_draft(draft, claims, allowed, profile["avoid_phrases"])
    run["drafts"][code] = {"role": role, "draft": draft.model_dump(), "issues": issues}


def _save(run: dict, run_dir: Path) -> Path:
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "run.json").write_text(json.dumps(run, indent=2, ensure_ascii=False), encoding="utf-8")
    profiles = {code: markets.load(code) for code in run["drafts"]}
    brief = run_dir / "brief.md"
    brief.write_text(render(run, profiles), encoding="utf-8")
    return brief


def cmd_run(args) -> None:
    profile = markets.load(args.market)
    markets.as_prompt(profile, args.segment)  # fail fast on a bad segment, before paying for research
    compare = [c.upper() for c in (args.compare or []) if c.upper() != profile["code"]]
    for code in compare:
        markets.load(code)
    offer = Path(args.offer).read_text(encoding="utf-8")
    prospect = {"company": args.company, "domain": args.domain, "person": args.person, "role": args.role}

    cl, usage = client(), Usage()
    print(f"Researching {args.company}...")
    notes, result, pages, citations = research_account(
        cl, company=args.company, domain=args.domain, person=args.person, role=args.role,
        market_name=profile["name"], usage=usage)

    print(f"Verifying {len(result.claims)} claims against their sources...")
    claims = verify_claims(to_claims(result), pages, citations,
                           stale_days=args.stale_days, signal_stale_days=args.signal_stale_days)
    print(f"  {sum(c.usable for c in claims)} usable")

    run = {
        "created": datetime.now().isoformat(timespec="seconds"),
        "prospect": prospect, "offer": offer, "company_summary": result.company_summary,
        "person_found": result.person_found, "gaps": result.gaps,
        "claims": [c.model_dump() for c in claims], "research_notes": notes,
        "evidence": {"page_copies": sorted(pages), "citations": citations},
        "drafts": {}, "usage": {},
    }
    _draft_into(run, cl, profile["code"], "primary", usage, args.lang, args.channel, args.segment)
    for code in compare:
        _draft_into(run, cl, code, "comparison", usage)
    run["usage"] = usage.to_dict()

    run_dir = RUNS / f"{date.today().isoformat()}-{_slug(args.company)}-{profile['code'].lower()}"
    brief = _save(run, run_dir)
    print(f"\nBrief: {brief}\nApprox cost: ${usage.cost_usd:.2f}")


def cmd_redraft(args) -> None:
    run_dir = Path(args.run_dir)
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    cl, usage = client(), Usage()
    code = args.market.upper()
    role = run["drafts"].get(code, {}).get("role", "additional")
    _draft_into(run, cl, code, role, usage, args.lang, args.channel, args.segment)
    prev = run["usage"]
    run["usage"] = {**prev, "approx_cost_usd": round(prev["approx_cost_usd"] + usage.cost_usd, 3),
                    "models": sorted(set(prev["models"]) | usage.models)}
    brief = _save(run, run_dir)
    print(f"Added {args.market.upper()} draft (reused research, approx ${usage.cost_usd:.2f}). Brief: {brief}")


def cmd_markets(_args) -> None:
    for code in markets.available_codes():
        p = markets.load(code)
        print(f"{code:4} {p['name']:16} {p['status']:9} cold email risk: {p['compliance']['cold_email_risk']}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="undertone", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)

    run = sub.add_parser("run", help="research an account, verify claims, draft for a market")
    run.add_argument("--company", required=True)
    run.add_argument("--domain")
    run.add_argument("--person")
    run.add_argument("--role")
    run.add_argument("--market", required=True, help="market code, e.g. DE (see: markets)")
    run.add_argument("--offer", required=True, help="markdown file: what you offer, proof, sender details")
    run.add_argument("--compare", nargs="*", help="also draft for these markets, e.g. --compare US")
    run.add_argument("--lang", help="override the profile's default language, e.g. de")
    run.add_argument("--channel", choices=["email", "linkedin", "warm_intro", "whatsapp"])
    run.add_argument("--segment", help="market segment if the profile defines them, e.g. startup")
    run.add_argument("--stale-days", type=int, default=365)
    run.add_argument("--signal-stale-days", type=int, default=180)
    run.set_defaults(func=cmd_run)

    redraft = sub.add_parser("redraft", help="draft an existing run for another market, no new research")
    redraft.add_argument("run_dir")
    redraft.add_argument("--market", required=True)
    redraft.add_argument("--segment")
    redraft.add_argument("--lang")
    redraft.add_argument("--channel", choices=["email", "linkedin", "warm_intro", "whatsapp"])
    redraft.set_defaults(func=cmd_redraft)

    sub.add_parser("markets", help="list market profiles").set_defaults(func=cmd_markets)

    args = parser.parse_args(argv)
    try:
        args.func(args)
    except (markets.MarketError, FileNotFoundError, ClaudeRefused) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except anthropic.AuthenticationError:
        print("error: no valid Anthropic credentials. Run `ant auth login` or set ANTHROPIC_API_KEY in .env",
              file=sys.stderr)
        return 1
    except anthropic.APIStatusError as exc:
        print(f"error: Claude API {exc.status_code}: {exc.message} (request {exc.request_id})", file=sys.stderr)
        return 1
    except anthropic.APIConnectionError:
        print("error: couldn't reach the Claude API. Check your connection.", file=sys.stderr)
        return 1
    return 0
