# two-scan — TeamWork Online early-career sports-job scanner

Replaces ~40 WebFetch calls per run with one Python script. Claude only reads a ~3k-token
candidate list, judges fit, and writes the report.

Example report (top of a real run, rendered in VS Code):

![Example scan report](docs/example-report.png)

## Setup

```bash
cd two-scan
python -m venv .venv && source .venv/bin/activate     # optional
pip install -r requirements.txt                        # playwright + bs4; no `playwright install` needed
cp profile.example.md profile.md                       # then edit: your location, interests, exclusions
python scan.py status                                  # sanity check: prints last run + counts
```

Needs Google Chrome installed (path in `config.py` → `CHROME_PATH`). Cloudflare challenges every job-listing
page for scripted clients, so `scan.py` opens a real Chrome with its own profile (`.chrome-profile/`,
gitignored) and drives it over a localhost-only debug port. The first run may stop with exit code 3: click
the check in the Chrome window, then re-run. The profile remembers the clearance. Never sign into any account
in that profile: while it runs, any local program can control it through the debug port.

To tailor it to your search, edit `profile.md` (what Claude judges fit against) and `config.py`
(`HOME_REGEX` for your area, `T1`/`T2`/`T3` interest keywords, exclusions, cross-checks).
`state.json` is created on the first `commit` — you don't need to copy `state.example.json`; it's there
to show the format (`last_run_utc` = where the next window starts, `seen`/`log` = what you were told about,
`fetched` = every ID pulled with its fetch date, so nothing resurfaces).

## Run (with Claude Code)

Open Claude Code in this folder and say: **"run the scan"**. `CLAUDE.md` tells it the exact procedure:
`scan.py run` → read `out/candidates.md` → judge → `scan.py detail` on the top 1–2 → report →
`scan.py commit --reported ...`.

## Run it yourself (no Claude)

```bash
python scan.py run              # ~30-60 s; writes out/candidates.md + out/run.json (exit 3 = click the check, re-run)
cat out/candidates.md           # main / stretch / adjacent / other buckets, plus flags
python scan.py detail <url>     # plain-text dump of a posting
python scan.py commit --reported 2191984,2192016
```

## Files

| File | What |
|---|---|
| `scan.py` | fetch, parse, dedupe, score, commit |
| `config.py` | Chrome/profile settings, firehose + cross-checks, window steps, keyword tiers, exclusions — edit this to tune |
| `profile.md` | your profile for Claude's fit judgment (gitignored; start from `profile.example.md`, a filled-in real example) |
| `state.json` | last run time, seen (reported) IDs, fetched IDs with dates, 15-day log (gitignored; created on first commit; format in `state.example.json`) |
| `.chrome-profile/` | the fetcher's Chrome profile, holding the Cloudflare clearance (gitignored) |
| `out/candidates.md` | what Claude reads |
| `out/run.json` | window, firehose pages, cross-check results, flags, all fetched IDs (consumed by `commit`) |
| `out/all_rows.json` | raw rows from the last run (for `scan.py rescore`) |

## How "new" is decided

The site's "most recent" order is by **publish date**, not job ID, and some postings go live days after their
ID is assigned. So the script pages the unfiltered newest-first list until the age labels pass the window:
the age-label step containing the time since the last commit, plus one step ("1 week ago" spans days 7–13).
From a 3-week gap on, the window gets only 2 days of slack, because the next label ("1 month") is a month wide.

`new = published inside the window and id not in seen and id not in fetched`.
`seen` = IDs you were told about; `fetched` = every ID any run has pulled, kept 45 days by fetch date.

## Verification built in

- The firehose count must fall inside a plausible band, and its newest row must be under 3 days old.
- Five page-1 cross-checks (Intern, Entry, three keywords): any in-window row they have that the firehose
  lacks is flagged. Intern/Entry also check that the level column matches the filter.
- A challenge that doesn't clear, or a crash, leaves an incomplete `run.json`, which `commit` refuses
  (exit code 3 for a challenge).
- A firehose that stops before the end of the window refuses too, unless you pass `--accept-partial`. That
  happens on an empty page or at the 80-page cap, which only a gap of about a month or more reaches.
- Anything odd lands in the Flags section.

## Known limits

- Needs a desktop session: Chrome opens a visible window during runs, and an expired clearance needs a click.
- Keyword scoring is deliberately loose on Tier 1 (sports science wins over exclusions) and strict on
  Tier 2/3. Check the **Other** bucket for oddly-titled roles.
