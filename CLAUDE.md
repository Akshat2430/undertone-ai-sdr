# undertone: project notes

Project #2 of 3 in the GTM portfolio: outbound that's checked against its
sources and adapted to each culture. See README.md for what it does.

Two ways to run it, sharing one set of prompts:
- **API path** (`run`, `redraft`): Claude through the Anthropic API.
- **Keyless path** (`skills/undertone/SKILL.md` + `prompt`, `schema`, `verify`,
  `finish`): the user's Claude Code session researches and drafts; these
  commands never call the API. Prompts live in research.py / draft.py and are
  printed by `prompt`, so the two paths can't drift apart.

## Rules that must not regress

- Nothing is ever sent. The output is a brief for human review.
- Verification (verify.py) and lint (lint.py) stay free of any LLM. They're the
  trust layer; the model doesn't grade itself.
- Excluded claims (failed verification) never reach the drafting prompt.
- Market profiles are Akshat's expertise as data. Don't edit their substance
  without him; mark anything changed as `status: draft`.

## Lessons from building it (self-annealing log)

- 2026-12-10, first live run (Pleo, DK): cost $4.06, with 882k input tokens.
  Fetched pages were re-read at every step of the server-side tool loop. Fixed
  with `max_content_tokens: 12000` on web_fetch, fewer tool uses, and top-level
  `cache_control`. The next run cost about $0.68 plus cache writes.
- Same run: the best hook (Pleo's AI-agent launch) was thrown away for being
  181 days old against a 180-day cutoff. Being old shouldn't exclude a claim.
  Fixed with fresh/background/excluded tiers; background claims must be dated
  in the message, and lint warns when one is used.
- Same run: the annual report PDF was unverifiable. Added pypdf extraction.
- The cost counter left out cache writes (1.25x input). Fixed.
- Lint flagged "20-minute call" as an invented number. Durations are now ignored.
- web_search citations came back empty on both runs with `web_search_20260318`.
  Verification relies on our own fetch plus web_fetch page copies. Worth
  checking how citations are exposed before relying on them.
- The JP draft used `[last name]` although research had found the name. The
  prompt passes the role, not the found name. Open item: feed confirmed person
  claims into the PROSPECT block.
- 2026-12-10, packaging for discoverability: the GitHub search showed that the
  most-starred GTM repos are Claude Code skills/plugins. Renamed the repo to
  undertone-ai-sdr (the "ai sdr" field is thin; "gtm" is crowded) and added the
  plugin, a marketplace entry and the keyless path. `claude plugin validate .`
  passes; it warns that CLAUDE.md isn't loaded as plugin context, which is
  intended.
- The Playwright MCP needs Google Chrome, which isn't installed. The README
  images are rendered with the cached Playwright headless shell instead (see
  docs/*.html).

## Credentials

Reads ANTHROPIC_API_KEY from `undertone/.env` or an `ant auth login` profile.
