# undertone

[![tests](https://github.com/Akshat2430/undertone-ai-sdr/actions/workflows/test.yml/badge.svg)](https://github.com/Akshat2430/undertone-ai-sdr/actions/workflows/test.yml)

**The AI SDR that checks its facts and reads the room.**

Most AI SDRs fail in two ways. They tell prospects things that aren't true, and
they send the same US-style message to every market. Outside the US,
"translate and send" is the most common reason outbound fails.

undertone does neither. It researches an account, checks every claim against
its source page with plain code (no model grading itself), and drafts the first
message for the business culture it's going to. It never sends anything: you
get a brief to review and send yourself.

![The same verified research on one prospect, written for India, the US and Japan](docs/demo.png)

## Use it in Claude Code (no API key)

```
/plugin marketplace add Akshat2430/undertone-ai-sdr
/plugin install undertone@undertone-ai-sdr
```

Then ask in plain words:

> Draft outreach to Personio, Chief People Officer, for the German market.
> Show me the US version too.

Claude Code does the research and writing in your own session. undertone's
checker and number check run locally. The first run installs Python
dependencies (about 30 seconds, needs Python 3.12+). Put your offer in
`offer.md` ([example](examples/offer.example.md)), or Claude will ask you for
it.

## How it works

```
research ──► verify ──► draft (per market) ──► lint ──► brief.md
 Claude       plain       Claude, from          plain     for you to
 + the web    code        verified claims       code      review and send
```

1. **Research.** Every fact comes back with a source URL and a word-for-word
   quote.
2. **Verify, with no AI involved.** undertone fetches each source itself (HTML
   or PDF) and looks for the quote. Each claim gets a tier:
   - **fresh:** verified and recent, so it can be used freely
   - **background:** verified but older; it can only be used with its date
     ("since your June launch")
   - **excluded:** the quote wasn't on the page, or the page couldn't be read.
     Excluded claims never reach a draft.
3. **Draft.** The message is written from a [market profile](markets/). It
   adapts register, what comes first, how proof is framed, how direct the ask
   is, length and channel, and explains each choice.
4. **Lint, also with no AI.** Flags any number that isn't in a verified claim
   or your offer, any use of a claim that failed checking, and phrases the
   market profile says to avoid.

## Market profiles

`markets/*.yaml`: Erin Meyer's eight Culture Map scales, concrete writing
rules, ranked channels, phrases to avoid, and notes on email marketing law.
They're plain YAML, so add a market by copying one.

| Code | Market | Cold email risk | Usual first channel |
|---|---|---|---|
| US | United States | low | email |
| UK | United Kingdom | medium (PECR) | email |
| DE | Germany | high (§7 UWG) | LinkedIn or intro |
| DK | Denmark | high (Markedsføringsloven §10) | LinkedIn or intro |
| IN | India | medium (DPDP Act) | LinkedIn; segments `startup` / `enterprise` |
| JP | Japan | medium | warm intro |

All profiles are `status: draft` until someone with real experience of that
market reviews them, and every brief says so. The compliance notes aren't legal
advice. Corrections from people who work in these markets are the most
valuable contribution you can make.

## Command line (with an Anthropic API key)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
ant auth login            # or put ANTHROPIC_API_KEY in .env

# research + verify + draft for Denmark, with a US version for contrast
bin/undertone run --company "Pleo" --domain pleo.io --role "Chief People Officer" \
    --market DK --offer examples/offer.example.md --compare US

# same research, another market (no new research, about $0.05)
bin/undertone redraft undertone-runs/2026-12-10-pleo-dk --market JP

bin/undertone markets
```

Options: `--person`, `--lang de`, `--channel linkedin`, `--segment startup`,
`--stale-days 365`, `--signal-stale-days 180`, `--out-dir`.

This path uses `claude-opus-5-5` with web search, and a full run costs roughly
$1–1.50 per account. The commands the plugin uses (`prompt`, `schema`,
`verify`, `finish`) never call the API.

## Known limits

- Login-walled sources (LinkedIn, Crunchbase, many paywalled news sites)
  usually can't be checked, so their claims end up excluded. That's deliberate.
- Fuzzy quote matching accepts at least 90% similarity on quotes of 25+
  characters. Shorter quotes must match exactly.
- The number check catches invented figures, not invented words. You still
  read every draft.

## Development

```bash
.venv/bin/pip install -r requirements.txt -r requirements-dev.txt
.venv/bin/python -m pytest -q && .venv/bin/ruff check .
claude plugin validate .
```

`CLAUDE.md` has the build log: what broke and how it was fixed.

## License

MIT
