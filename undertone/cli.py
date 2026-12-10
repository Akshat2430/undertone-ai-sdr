"""undertone: the AI SDR that checks its facts and reads the room.

With an Anthropic API key (Claude does research and drafting through the API):
  undertone run --company "Acme" --domain acme.com --role "VP Ops" --market DE --offer offer.md --compare US
  undertone redraft undertone-runs/<run> --market JP

Without a key, inside Claude Code (the skill does research and drafting; these steps use no LLM):
  undertone prompt research                  research rules to follow
  undertone schema research|draft            JSON shape of research.json / draft-XX.json
  undertone verify <run-dir> --offer offer.md
  undertone prompt draft <run-dir> --market DE
  undertone finish <run-dir> --market DE [--comparison]

  undertone markets
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

import anthropic
from pydantic import ValidationError

from . import markets
from .draft import build_request, write_draft
from .lint import lint_draft
from .llm import ClaudeRefused, Usage, client
from .models import Claim, Draft, ResearchFile
from .report import render
from .research import RESEARCH_RULES, research_account, to_claims
from .verify import verify_claims

DEFAULT_OUT = Path("undertone-runs")
SKILL_USAGE = {"models": ["Claude Code session"], "approx_cost_usd": None}


class UsageError(ValueError):
    pass


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40]


def _prospect_text(p: dict) -> str:
    lines = [f"Company: {p['company']}"]
    if p.get("person"):
        lines.append(f"Name: {p['person']}")
    if p.get("role"):
        lines.append(f"Role: {p['role']}")
    return "\n".join(lines)


def _store_draft(run: dict, code: str, role: str, draft: Draft) -> list[str]:
    profile = markets.load(code)
    claims = [Claim(**c) for c in run["claims"]]
    allowed = run["offer"] + " " + _prospect_text(run["prospect"])
    issues = lint_draft(draft, claims, allowed, profile["avoid_phrases"])
    run["drafts"][code] = {"role": role, "draft": draft.model_dump(), "issues": issues}
    return issues


def _draft_into(run: dict, cl, code: str, role: str, usage: Usage,
                lang: str | None = None, channel: str | None = None, segment: str | None = None) -> None:
    profile = markets.load(code)
    print(f"Drafting for {profile['name']}...")
    draft = write_draft(cl, profile=profile, claims=[Claim(**c) for c in run["claims"]],
                        company_summary=run["company_summary"], offer=run["offer"],
                        prospect=_prospect_text(run["prospect"]), language=lang, channel=channel,
                        segment=segment, usage=usage)
    _store_draft(run, code, role, draft)


def _load_run(run_dir: Path) -> dict:
    path = run_dir / "run.json"
    if not path.exists():
        raise UsageError(f"{path} not found. Run `verify` (or `run`) first.")
    return json.loads(path.read_text(encoding="utf-8"))


def _save(run: dict, run_dir: Path) -> Path:
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "run.json").write_text(json.dumps(run, indent=2, ensure_ascii=False), encoding="utf-8")
    profiles = {code: markets.load(code) for code in run["drafts"]}
    brief = run_dir / "brief.md"
    brief.write_text(render(run, profiles), encoding="utf-8")
    return brief


def _new_run(prospect: dict, offer: str, summary: str, person_found: bool, gaps: list, claims: list[Claim]) -> dict:
    return {
        "created": datetime.now().isoformat(timespec="seconds"),
        "prospect": prospect, "offer": offer, "company_summary": summary, "person_found": person_found,
        "gaps": gaps, "claims": [c.model_dump() for c in claims], "drafts": {}, "usage": {},
    }


def _claims_report(claims: list[Claim]) -> str:
    lines = []
    for tier in ("fresh", "background", "excluded"):
        group = [c for c in claims if c.tier == tier]
        lines.append(f"{tier.upper()} ({len(group)})")
        for c in group:
            why = f"  [{c.status}{'; ' + c.note if c.note else ''}]" if tier != "fresh" else ""
            lines.append(f"  {c.id}: {c.statement}{why}")
    return "\n".join(lines)


# --- API path ------------------------------------------------------------------------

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
    print(f"  {sum(c.usable for c in claims)} fresh, {sum(c.tier == 'background' for c in claims)} background")

    run = _new_run(prospect, offer, result.company_summary, result.person_found, result.gaps, claims)
    run["research_notes"] = notes
    run["evidence"] = {"page_copies": sorted(pages), "citations": citations}
    _draft_into(run, cl, profile["code"], "primary", usage, args.lang, args.channel, args.segment)
    for code in compare:
        _draft_into(run, cl, code, "comparison", usage)
    run["usage"] = usage.to_dict()

    run_dir = Path(args.out_dir) / f"{date.today().isoformat()}-{_slug(args.company)}-{profile['code'].lower()}"
    brief = _save(run, run_dir)
    print(f"\nBrief: {brief}\nApprox cost: ${usage.cost_usd:.2f}")


def cmd_redraft(args) -> None:
    run_dir = Path(args.run_dir)
    run = _load_run(run_dir)
    cl, usage = client(), Usage()
    code = args.market.upper()
    role = run["drafts"].get(code, {}).get("role", "additional")
    _draft_into(run, cl, code, role, usage, args.lang, args.channel, args.segment)
    prev = run["usage"]
    if prev.get("approx_cost_usd") is not None:
        run["usage"] = {**prev, "approx_cost_usd": round(prev["approx_cost_usd"] + usage.cost_usd, 3),
                        "models": sorted(set(prev["models"]) | usage.models)}
    brief = _save(run, run_dir)
    print(f"Added {code} draft (reused research, approx ${usage.cost_usd:.2f}). Brief: {brief}")


# --- keyless path (Claude Code skill) ------------------------------------------------

def cmd_prompt(args) -> None:
    if args.kind == "research":
        print(RESEARCH_RULES)
        print("\nWrite the result as research.json in the run directory. Shape: `undertone schema research`.")
        return
    if not args.run_dir or not args.market:
        raise UsageError("prompt draft needs a run directory and --market")
    run = _load_run(Path(args.run_dir))
    profile = markets.load(args.market)
    system, user = build_request(profile=profile, claims=[Claim(**c) for c in run["claims"]],
                                 company_summary=run["company_summary"], offer=run["offer"],
                                 prospect=_prospect_text(run["prospect"]), language=args.lang,
                                 channel=args.channel, segment=args.segment)
    print(f"{system}\n\n=== TASK ===\n{user}\n\nWrite the draft as draft-{profile['code']}.json in the run "
          "directory. Shape: `undertone schema draft`.")


def cmd_schema(args) -> None:
    model = ResearchFile if args.kind == "research" else Draft
    print(json.dumps(model.model_json_schema(), indent=2))


def cmd_verify(args) -> None:
    run_dir = Path(args.run_dir)
    path = run_dir / "research.json"
    if not path.exists():
        raise UsageError(f"{path} not found. Write the research there first.")
    try:
        research = ResearchFile.model_validate_json(path.read_text(encoding="utf-8"))
    except ValidationError as exc:
        raise UsageError(f"research.json doesn't match the schema:\n{exc}") from exc
    offer = Path(args.offer).read_text(encoding="utf-8")

    print(f"Verifying {len(research.claims)} claims against their sources...")
    claims = verify_claims(to_claims(research), {}, [], stale_days=args.stale_days,
                           signal_stale_days=args.signal_stale_days)
    run = _new_run(research.prospect.model_dump(), offer, research.company_summary, research.person_found,
                   research.gaps, claims)
    run["usage"] = SKILL_USAGE
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "run.json").write_text(json.dumps(run, indent=2, ensure_ascii=False), encoding="utf-8")
    print(_claims_report(claims))
    print(f"\nSaved {run_dir / 'run.json'}")


def cmd_finish(args) -> None:
    run_dir = Path(args.run_dir)
    run = _load_run(run_dir)
    code = markets.load(args.market)["code"]
    path = run_dir / f"draft-{code}.json"
    if not path.exists():
        raise UsageError(f"{path} not found. Write the draft there first.")
    try:
        draft = Draft.model_validate_json(path.read_text(encoding="utf-8"))
    except ValidationError as exc:
        raise UsageError(f"{path.name} doesn't match the schema:\n{exc}") from exc
    if args.comparison:
        role = "comparison"
    else:
        role = "primary" if not any(d["role"] == "primary" for c, d in run["drafts"].items() if c != code) \
            else "additional"
    issues = _store_draft(run, code, role, draft)
    brief = _save(run, run_dir)
    print("\n".join(issues) if issues else "Automated checks: no issues.")
    print(f"Brief: {brief}")


def cmd_markets(_args) -> None:
    for code in markets.available_codes():
        p = markets.load(code)
        segments = ", ".join(p.get("segments", {})) or "-"
        print(f"{code:4} {p['name']:16} {p['status']:9} cold email risk: {p['compliance']['cold_email_risk']:7}"
              f" segments: {segments}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="undertone", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    channels = ["email", "linkedin", "warm_intro", "whatsapp"]

    def staleness(p):
        p.add_argument("--stale-days", type=int, default=365)
        p.add_argument("--signal-stale-days", type=int, default=180)

    run = sub.add_parser("run", help="[API key] research, verify and draft in one go")
    run.add_argument("--company", required=True)
    run.add_argument("--domain")
    run.add_argument("--person")
    run.add_argument("--role")
    run.add_argument("--market", required=True, help="market code, e.g. DE (see: markets)")
    run.add_argument("--offer", required=True, help="markdown file: what you offer, proof, sender details")
    run.add_argument("--compare", nargs="*", help="also draft for these markets, e.g. --compare US")
    run.add_argument("--lang", help="override the profile's default language, e.g. de")
    run.add_argument("--channel", choices=channels)
    run.add_argument("--segment", help="market segment if the profile defines them, e.g. startup")
    run.add_argument("--out-dir", default=str(DEFAULT_OUT))
    staleness(run)
    run.set_defaults(func=cmd_run)

    redraft = sub.add_parser("redraft", help="[API key] draft an existing run for another market")
    redraft.add_argument("run_dir")
    redraft.add_argument("--market", required=True)
    redraft.add_argument("--segment")
    redraft.add_argument("--lang")
    redraft.add_argument("--channel", choices=channels)
    redraft.set_defaults(func=cmd_redraft)

    prompt = sub.add_parser("prompt", help="[no key] print the research rules or the drafting brief")
    prompt.add_argument("kind", choices=["research", "draft"])
    prompt.add_argument("run_dir", nargs="?")
    prompt.add_argument("--market")
    prompt.add_argument("--segment")
    prompt.add_argument("--lang")
    prompt.add_argument("--channel", choices=channels)
    prompt.set_defaults(func=cmd_prompt)

    schema = sub.add_parser("schema", help="[no key] JSON schema for research.json or draft-XX.json")
    schema.add_argument("kind", choices=["research", "draft"])
    schema.set_defaults(func=cmd_schema)

    verify = sub.add_parser("verify", help="[no key] check research.json claims against their sources")
    verify.add_argument("run_dir")
    verify.add_argument("--offer", required=True)
    staleness(verify)
    verify.set_defaults(func=cmd_verify)

    finish = sub.add_parser("finish", help="[no key] lint draft-XX.json and write the brief")
    finish.add_argument("run_dir")
    finish.add_argument("--market", required=True)
    finish.add_argument("--comparison", action="store_true", help="mark this draft as a comparison")
    finish.set_defaults(func=cmd_finish)

    sub.add_parser("markets", help="list market profiles").set_defaults(func=cmd_markets)

    args = parser.parse_args(argv)
    try:
        args.func(args)
    except (markets.MarketError, UsageError, FileNotFoundError, ClaudeRefused) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except anthropic.AuthenticationError:
        print("error: no valid Anthropic credentials. Run `ant auth login` or set ANTHROPIC_API_KEY in .env. "
              "No key? Use the Claude Code plugin instead (see README).", file=sys.stderr)
        return 1
    except anthropic.APIStatusError as exc:
        print(f"error: Claude API {exc.status_code}: {exc.message} (request {exc.request_id})", file=sys.stderr)
        return 1
    except anthropic.APIConnectionError:
        print("error: couldn't reach the Claude API. Check your connection.", file=sys.stderr)
        return 1
    return 0
