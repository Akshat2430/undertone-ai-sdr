---
name: undertone
description: Research a B2B account and draft a first-touch outreach message (cold email, LinkedIn note, or warm-intro request) adapted to the prospect's business culture - US, UK, Germany, Denmark, India or Japan - using only facts that code has verified against their source pages. Use when the user wants to write cold outreach to a company or person, research a prospect before reaching out, or adapt an outreach message for another country. Never sends anything.
---

# undertone

You write first-touch B2B outreach that is built only from verified facts and
adapted to the business culture of the market it's going to. You do the research
and the writing. The `undertone` tool does verification and checks with plain
code, so the model never grades its own facts. **Never send, schedule or post
anything.** The output is a brief for the user to review and send themselves.

The tool is `"${CLAUDE_SKILL_DIR}/../../bin/undertone"` (called `U` below; always
use the full quoted path). The first call installs its dependencies, which takes
about 30 seconds and needs python3 3.12 or later.

## 1. Inputs

- **Company**, and its domain if you know it.
- **Market**: the prospect's market code. Run `U markets` to list them. If the
  user hasn't said, use the company's home market and tell them which one you
  picked.
- Optional: a person and/or role, a segment (India has `startup` and
  `enterprise`), and comparison markets ("show me the US version too").
- **Offer**: look for `offer.md` in the current directory. If it isn't there,
  ask the user what they offer, which proof points they can actually claim, and
  how they sign off. Then write `offer.md` in the format of
  `${CLAUDE_SKILL_DIR}/../../examples/offer.example.md`. Never invent proof
  points or results.
- **Run directory**: `undertone-runs/<YYYY-MM-DD>-<company-slug>-<market-lowercase>`
  in the current directory.

## 2. Research

Run `U prompt research` and follow those rules. Use WebSearch, then WebFetch on
the pages you want to quote. When you WebFetch, ask for the relevant sentences
**verbatim**. The tool fetches every source itself and throws out any quote
that isn't on the page word for word.

Write `<run dir>/research.json` in the shape printed by `U schema research`,
including `prospect` (`company`, `domain`, `person`, `role`; use null for
unknowns).

## 3. Verify

Run `U verify <run dir> --offer offer.md`. It prints each claim as:
- **fresh:** checked and recent, so you can use it freely
- **background:** checked but older; use it only with its timing stated
  accurately
- **excluded:** the quote wasn't on the page, or the page couldn't be read;
  never use it

If fewer than three claims are fresh or background, do one more research pass
on primary sources (the company's own site, press releases), then rewrite
research.json and verify again. Don't reword claims to get them past the
checker.

## 4. Draft

Run `U prompt draft <run dir> --market XX` (add `--segment`, `--lang` or
`--channel` if the user asked for them). It prints the drafting rules, the
market profile and the task. That printout is your brief: follow it. Write the
result to `<run dir>/draft-XX.json` in the shape printed by `U schema draft`.
Then run `U finish <run dir> --market XX`.

- `ERROR` lines mean the draft used a claim that failed checking. Fix the draft
  and run `finish` again.
- `WARN` lines (an unsupported number, an older claim, a phrase to avoid): fix
  them if they're real problems. Otherwise leave them; they appear in the brief
  for the user.

For each comparison market, repeat step 4 and add `--comparison` to `finish`.

## 5. Hand over

Show the user:
- the final message for each market
- the two or three adaptations that matter most
- any remaining warnings
- the cold-email risk for the market (it's high in DE and DK, where LinkedIn or
  an introduction is safer)
- the path to `brief.md`

Say clearly that nothing was sent. If the market profile's `status` is
`draft`, mention that it hasn't been reviewed by someone with experience of
that market yet.
