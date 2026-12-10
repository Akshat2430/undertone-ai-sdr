# undertone

[![tests](https://github.com/Akshat2430/undertone/actions/workflows/test.yml/badge.svg)](https://github.com/Akshat2430/undertone/actions/workflows/test.yml)

Cold outreach that checks its facts and reads the room.

Most AI SDRs fail in two ways. They state things about the prospect that aren't
true, and they send the same US-style message to every market. Outside the US,
"translate and send" is the most common reason outbound fails. undertone fixes
both, and it never sends anything: it writes a brief for a human to review.

## How it works

```
research ──► verify ──► draft (per market) ──► lint ──► brief.md
 Claude +     plain       Claude, from          plain     for a human
 web search   code        verified claims       code      to review and send
```

1. **Research.** Claude uses web search and web fetch on the account. Every fact
   comes back with a source URL and a word-for-word quote.
2. **Verify, with no AI involved.** undertone fetches each source itself (HTML or
   PDF) and looks for the quote. If its own fetch is blocked, it falls back to the
   page copy Anthropic's fetch tool returned. Each claim then gets a tier:
   - **fresh:** verified and recent, so it can be used freely
   - **background:** verified but older, so it can only be used with its date
     ("since your June launch")
   - **excluded:** the quote wasn't on the page, or the page couldn't be read.
     Excluded claims never reach a draft.
3. **Draft.** The message is written for one market's business culture, using
   the [market profiles](markets/). It adapts register, what comes first, how
   proof is framed, how direct the ask is, length and channel. Each choice comes
   with the reason behind it.
4. **Lint, also with no AI.** Flags any number that isn't in a verified claim or
   in your offer, any claim that failed checking, and phrases the market profile
   says to avoid.

## Market profiles

`markets/*.yaml`, one per market. Each has Erin Meyer's eight Culture Map
scales, concrete writing rules, ranked channels, phrases to avoid, and notes on
email marketing law.

| Code | Market | Cold email risk |
|---|---|---|
| US | United States | low |
| UK | United Kingdom | medium |
| DE | Germany | high (§7 UWG) |
| DK | Denmark | high (Markedsføringsloven §10) |
| IN | India | medium (segments: `startup`, `enterprise`) |
| JP | Japan | medium |

All profiles are **drafts** (`status: draft`) until someone with real
experience of that market reviews them. Every brief says so. The compliance
notes aren't legal advice.

## Use

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
ant auth login            # or put ANTHROPIC_API_KEY in .env

# research + verify + draft for Denmark, with a US version for contrast
.venv/bin/python -m undertone run --company "Pleo" --domain pleo.io \
    --role "Chief People Officer" --market DK --offer examples/offer.example.md --compare US

# same research, another market (no new research, about $0.05)
.venv/bin/python -m undertone redraft runs/2026-12-10-pleo-dk --market JP

.venv/bin/python -m undertone markets
.venv/bin/python -m pytest -q
```

Options: `--person`, `--lang de`, `--channel linkedin`, `--segment startup`,
`--stale-days 365`, `--signal-stale-days 180`.

The output is `runs/<date>-<company>-<market>/brief.md`, plus `run.json` with
everything: claims, evidence URLs, research notes and usage.

## Cost

Runs on `claude-opus-5-5`. A full run is about 8–10 web searches and 7–8
fetches, roughly $1–1.50 per account with prompt caching. A redraft for another
market is about $0.05. Each brief shows an approximate cost.

## Known limits

- Login-walled sources (LinkedIn, Crunchbase, many paywalled news sites) usually
  can't be checked, so their claims end up excluded. That's deliberate.
- Fuzzy quote matching accepts at least 90% similarity on quotes of 25+
  characters. Shorter quotes must match exactly.
- The number check catches invented figures, not invented words. A human still
  reads every draft.

## License

MIT
