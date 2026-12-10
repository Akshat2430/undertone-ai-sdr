"""The keyless path the Claude Code skill uses: verify -> prompt draft -> finish. No network, no LLM."""

import json
from functools import partial

from undertone import cli, verify

PAGE = "Acme GmbH today announced a €40 million Series B led by Example Ventures to expand into the Nordics."

RESEARCH = {
    "prospect": {"company": "Acme", "domain": "acme.example", "person": None, "role": "Head of People"},
    "company_summary": "Acme makes payroll software for Nordic SMEs.",
    "person_found": False,
    "gaps": ["No public interviews found."],
    "claims": [
        {"statement": "Acme raised a €40M Series B.", "category": "signal",
         "source_url": "https://acme.example/press", "quote": "announced a €40 million Series B led by Example Ventures",
         "published": "2026-11-20"},
        {"statement": "Acme was acquired.", "category": "company", "source_url": "https://acme.example/press",
         "quote": "Acme has been acquired by a much larger competitor for an undisclosed sum", "published": None},
    ],
}

DRAFT = {
    "channel": "linkedin", "language": "en", "subject": None, "greeting": "Hi [first name],",
    "body": "Congratulations on the €40 million Series B. We cut onboarding time by 63%.",
    "sign_off": "Sam", "claim_ids_used": ["c1"],
    "adaptations": [{"choice": "Kept it short.", "reason": "DK profile: brevity reads as respect."}],
    "reviewer_notes": [],
}


def offline_verify(monkeypatch):
    fake = partial(verify.verify_claims, fetch=False)

    def run(claims, pages, citations, **kw):
        return fake(claims, {"https://acme.example/press": PAGE}, citations, **kw)
    monkeypatch.setattr(cli, "verify_claims", run)


def test_keyless_flow_end_to_end(tmp_path, monkeypatch, capsys):
    offline_verify(monkeypatch)
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "research.json").write_text(json.dumps(RESEARCH), encoding="utf-8")
    offer = tmp_path / "offer.md"
    offer.write_text("Payroll audits for growing teams.", encoding="utf-8")

    assert cli.main(["verify", str(run_dir), "--offer", str(offer)]) == 0
    out = capsys.readouterr().out
    assert "FRESH (1)" in out and "EXCLUDED (1)" in out

    assert cli.main(["prompt", "draft", str(run_dir), "--market", "DK"]) == 0
    brief_prompt = capsys.readouterr().out
    assert "Denmark" in brief_prompt and "[c1]" in brief_prompt and "[c2]" not in brief_prompt

    (run_dir / "draft-DK.json").write_text(json.dumps(DRAFT), encoding="utf-8")
    assert cli.main(["finish", str(run_dir), "--market", "DK"]) == 0
    out = capsys.readouterr().out
    assert "63%" in out  # invented number flagged

    brief = (run_dir / "brief.md").read_text(encoding="utf-8")
    assert "Draft for Denmark (DK)" in brief
    assert "inside your Claude Code session" in brief
    assert "Compliance notes: Denmark" in brief


def test_finish_rejects_malformed_draft(tmp_path, monkeypatch, capsys):
    offline_verify(monkeypatch)
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "research.json").write_text(json.dumps(RESEARCH), encoding="utf-8")
    offer = tmp_path / "offer.md"
    offer.write_text("x", encoding="utf-8")
    cli.main(["verify", str(run_dir), "--offer", str(offer)])
    (run_dir / "draft-DK.json").write_text(json.dumps({**DRAFT, "channel": "fax"}), encoding="utf-8")
    assert cli.main(["finish", str(run_dir), "--market", "DK"]) == 1
    assert "doesn't match the schema" in capsys.readouterr().err


def test_verify_without_research_file(tmp_path, capsys):
    assert cli.main(["verify", str(tmp_path), "--offer", "nope.md"]) == 1
    assert "research.json not found" in capsys.readouterr().err
