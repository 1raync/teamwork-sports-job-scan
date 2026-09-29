# two-scan — TeamWork Online early-career sports-job scanner

Replaces ~40 WebFetch calls per run with one Python script. Claude only reads a ~3k-token
candidate list, judges fit, and writes the report.

Example report (top of a real run, rendered in VS Code):

![Example scan report](docs/example-report.png)

## Setup

```bash
cd two-scan
python -m venv .venv && source .venv/bin/activate     # optional
pip install -r requirements.txt
cp profile.example.md profile.md                       # then edit: your location, interests, exclusions
python scan.py status                                  # sanity check: prints watermark + last run
```

To tailor it to your search, edit `profile.md` (what Claude judges fit against) and `config.py`
(`HOME_REGEX` for your area, `T1`/`T2`/`T3` interest keywords, exclusions, and the Pass 4 team list).
`state.json` is created on the first `commit` — you don't need to copy `state.example.json`; it's there
to show the format (watermark = highest job ID seen, `seen`/`log` = what you were told about,
`fetched` = every ID pulled, so nothing resurfaces).

## Weekly / ad-hoc run (with Claude Code)

Open Claude Code in this folder and say: **"run the scan"**. `CLAUDE.md` tells it the exact procedure:
`scan.py run` → read `out/candidates.md` → judge → `scan.py detail` on the top 1–2 → report →
`scan.py commit --reported ...`.

## Run it yourself (no Claude)

```bash
python scan.py run              # ~2 min; writes out/candidates.md + out/run.json
cat out/candidates.md           # main / stretch / adjacent / other buckets, plus flags
python scan.py detail <url>     # plain-text dump of a posting
python scan.py commit --reported 2191984,2192016 --mode manual
```

## Files

| File | What |
|---|---|
| `scan.py` | fetch, parse, dedupe, score, commit |
| `config.py` | home-area regex, lists searched (passes 1–4), keyword tiers, exclusions — edit this to tune |
| `profile.md` | your profile for Claude's fit judgment (gitignored; start from `profile.example.md`, a filled-in real example) |
| `state.json` | watermark, seen (reported) IDs, fetched IDs, 15-day log (gitignored; created on first commit; format in `state.example.json`) |
| `out/candidates.md` | what Claude reads |
| `out/run.json` | highest ID per pass, flags, all fetched IDs (consumed by `commit`) |
| `out/all_rows.json` | raw rows from the last run (for `scan.py rescore`) |

## How "new" is decided

`new = id not in seen and id not in fetched and (id > watermark or id ≥ newest − 165×14)`.
`seen` = IDs you were told about; `fetched` = every ID any run has ever pulled (kept ~30 days).
So after the first run, only genuinely never-seen postings show up — including late-appearing
team-page roles with older IDs.

## Verification built in

Each list fetch checks: rows parsed, jobs-found count inside a plausible band (catches a dropped filter),
level column matches the filter, and a stale-page check (top ID ≤ watermark → re-fetch with a new
cache-buster token). Anything odd lands in the Flags section.

## Known limits

- Cloudflare challenges path-style URLs (team pages, job detail pages) from datacenter IPs. The script
  falls back to an org-name search for team pages and flags it. From a residential IP they usually load.
- The sports-technology "collection" page has no query-URL equivalent; if blocked it is flagged, not covered.
- Keyword scoring is deliberately loose on Tier 1 (sports science wins over exclusions) and strict on
  Tier 2/3. Check the **Other** bucket for oddly-titled roles.
