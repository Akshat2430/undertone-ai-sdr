"""Render a run as a markdown brief for human review."""

from __future__ import annotations

from .models import Claim, Draft

STATUS_LABEL = {
    "verified": "verified",
    "verified_via_fetch": "verified (tool copy)",
    "verified_via_search": "verified (search snippet)",
    "not_found": "QUOTE NOT ON PAGE",
    "unreachable": "unverifiable",
}


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _message(d: Draft) -> str:
    parts = []
    if d.subject:
        parts.append(f"Subject: {d.subject}\n")
    parts.append(f"{d.greeting}\n\n{d.body}\n\n{d.sign_off}")
    return "\n".join(parts)


def _draft_section(title: str, profile: dict, d: Draft, issues: list[str]) -> str:
    lines = [f"## {title}", "",
             f"Channel: **{d.channel}** · Language: {d.language} · Claims used: {', '.join(d.claim_ids_used) or 'none'}",
             "", "```text", _message(d), "```", "", "### Why it's written this way", "",
             "| Choice | Reason |", "|---|---|"]
    lines += [f"| {_cell(a.choice)} | {_cell(a.reason)} |" for a in d.adaptations]
    if d.reviewer_notes:
        lines += ["", "### Check before sending", ""] + [f"- {n}" for n in d.reviewer_notes]
    lines += ["", "### Automated checks", ""]
    lines += [f"- {i}" for i in issues] if issues else ["- No issues found."]
    if profile.get("status") != "reviewed":
        lines += ["", f"> The {profile['name']} profile is a **draft** and hasn't been reviewed by someone "
                      "with market experience yet."]
    return "\n".join(lines)


def render(run: dict, profiles: dict[str, dict]) -> str:
    p = run["prospect"]
    claims = [Claim(**c) for c in run["claims"]]
    tiers = {t: sum(c.tier == t for c in claims) for t in ("fresh", "background", "excluded")}
    out = [
        f"# {p['company']}: outreach brief",
        "",
        f"{run['created']} · prospect: {p.get('person') or 'n/a'}{', ' + p['role'] if p.get('role') else ''} · "
        f"model: {', '.join(run['usage']['models'])} · " + (
            f"approx cost ${run['usage']['approx_cost_usd']:.2f}" if run["usage"].get("approx_cost_usd") is not None
            else "cost: inside your Claude Code session"),
        "",
        "> **Nothing here has been sent.** Review the draft, the claims and the compliance notes, then send it yourself.",
        "",
        f"**Company:** {run['company_summary']}",
        "",
    ]

    for code, entry in run["drafts"].items():
        profile = profiles[code]
        label = f"Draft for {profile['name']} ({code})"
        if entry.get("role") == "comparison":
            label = f"For comparison: the same research, written for {profile['name']} ({code})"
        out += [_draft_section(label, profile, Draft(**entry["draft"]), entry["issues"]), ""]

    out += [f"## Claims: {tiers['fresh']} fresh, {tiers['background']} background, {tiers['excluded']} excluded", "",
            "Status comes from fetching the source page and finding the quote, not from the model. "
            "Fresh claims can be used freely. Background claims are verified but older, and may only be used "
            "with their date. Excluded claims never reach a draft.", "",
            "| ID | Claim | Status | Date | Source |", "|---|---|---|---|---|"]
    for c in claims:
        status = STATUS_LABEL.get(c.status, c.status) + (" · background (older)" if c.tier == "background" else "")
        if c.note and c.tier == "excluded":
            status += f" ({_cell(c.note)})"
        out.append(f"| {c.id} | {_cell(c.statement)} | {status} | {c.published or '?'} | [link]({c.source_url}) |")

    if run.get("gaps"):
        out += ["", "### Research gaps", ""] + [f"- {g}" for g in run["gaps"]]

    for code, entry in run["drafts"].items():
        if entry.get("role") == "comparison":
            continue
        comp = profiles[code]["compliance"]
        out += ["", f"## Compliance notes: {profiles[code]['name']}", "",
                f"Cold email risk: **{comp['cold_email_risk']}**", "", comp["summary"].strip(), "",
                "Sources: " + "; ".join(comp.get("sources", [])), "", f"*{comp['disclaimer']}*"]
    return "\n".join(out) + "\n"
