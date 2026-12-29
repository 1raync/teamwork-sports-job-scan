# TeamWork Online scan — instructions for Claude Code

You are running a manual, user-started scan of TeamWork Online for early-career sports roles. There are no
scheduled runs.
**The script does all fetching/parsing/dedupe. Do NOT WebFetch or browse list pages yourself** — that is the
expensive part this project exists to avoid. Your job is judgment + the report.

## Run procedure (follow exactly)

1. `python scan.py run` (add `--verbose` if something looks off). Takes ~30–60 s. A Chrome window opens and
   closes by itself; that is the fetcher. Do not run it twice, **except**:
   **exit code 3** = Cloudflare's check didn't clear and the Chrome window was left open. Tell the user to click
   the check in that window, wait for them to say so, then run `python scan.py run` once more.
   Do not read `out/` after an exit-3 run; it holds nothing.
2. Read `out/candidates.md` (small). Do **not** read `out/all_rows.json` or `out/all_new.json` unless a
   flag says rows may be missing; they are large.
3. Judge fit against the profile (see Profile below). Titles hide the work — a biomechanics role was once titled
   "Baseball Coaching & Technology Assistant". Read the **Other** bucket carefully; that is where oddly-titled
   roles land. The **Excluded** bucket is not shown; trust it unless a flag suggests otherwise.
4. For the top 1–2 postings: `python scan.py detail <url> [<url>]` (same browser, same exit-3 rule). Pull: pay,
   start date, required vs preferred quals, whether coding or a grad degree is required.
5. Write the report (format below).
6. `python scan.py commit --reported <id,id,...>`. Pass every ID you put in the main or borderline tables. This
   records the run time (the next run's window starts there), the reported IDs, and every fetched ID so they
   never resurface, and it prunes old rows. It refuses an incomplete run, and a run whose firehose did not cover
   the window ("WINDOW NOT COVERED" flag).
   - Not covered because a page parsed no rows: re-run once.
   - Not covered because of the page cap (only after a gap of about a month or more): tell the user that older
     postings in the window were not fetched. Commit with `--accept-partial` only if they say so.
   **Never skip the commit** — otherwise the next run re-reports everything.

If `scan.py run` crashes, flags "no rows parsed" on Firehose p1, or exits 3 twice, stop, say so, and do not commit.

## Profile

Read `profile.md` (gitignored, the user's own). If it doesn't exist, stop and ask the user to copy
`profile.example.md` to `profile.md` and fill it in — don't judge fit against the placeholder text.

## Report format

- TLDR first: count of new roles, the single best fit (linked), and
  `Window: published ≤ <limit> d (last run <date>) · newest ID <id>` (from the Window line of candidates.md).
- Table: Role (linked) | Org | Location | Level | Age | Why it fits — sorted by fit, not date.
- Short "Borderline / stretch" table. Anything "worth a glance" (e.g. vague Other-bucket titles) goes here
  as a normal row, never as a side note below the tables, and its ID goes in `--reported`.
  DECIDED: rows only, no side notes. A one-line note under the table got skimmed past (Dodgers
  Affiliate Development Associate, 2192397) and was left out of the reported log.
- Deep-dive on the top 1–2 postings.
- "Dropped" list at the end: every Main / Stretch / Adjacent / Other row not in a table, as `ID — reason`
  (≤3 words), grouped by bucket. Obvious junk (custodian, Santa Claus) may be one line per bucket:
  `Other: 41 rows — non-sports-ops jobs`. Collapsed duplicate groups count as one entry.
  DECIDED: force an explicit verdict on every surfaced row. The Browns Sports Medicine Fellowship (2197764)
  was skimmed past as "clinical" without opening it. Rejected: opening every vague posting (too many tokens).
- Flags: copy any lines from the Flags section of candidates.md in <10 words each, with the URL.
- One line: firehose pages, highest ID (Firehose / Cross-check) and cross-check misses, from the top of
  candidates.md.
- Tag sourcing: [src](URL) for anything fetched, [mem] for inference. Never emit citation tags.
- Write pay as `\$17.13` — two bare `$` on one line render as LaTeX math in VS Code's preview.
- If zero new roles: say so in one line, still commit (`--reported ""`), and do not pad.

## Notes on the data

- Since Dec 2026, Cloudflare challenges every job-listing page for scripted clients: requests, curl_cffi and
  Playwright-launched Chrome all get blocked. The script drives a normally launched Chrome with a dedicated
  profile (`.chrome-profile/`) over CDP. The profile keeps the clearance between runs, so a click is needed
  only when it expires.
- The search is one unfiltered newest-first list (the "firehose"), paged until the age labels pass the window.
  "Most recent" sorts by **publish date, not job ID**, and some postings go live days after their ID was
  assigned, so "new" is date-based: published inside the window and never fetched or reported.
  Window = the age-label step that contains the time since the last commit, plus one step. From a 3-week gap on
  there is no extra step, only 2 days of slack, because the next label is a month wide.
  Labels are exact to the day up to "6 days ago", then weeks ("1 week ago" covers days 7–13) up to 3 weeks,
  then months.
- Five page-1 cross-checks (Intern, Entry, kw sports science / biomechanics / analytics) guard the firehose.
  A "missing from the firehose" flag means the firehose dropped rows; say so in the report. After 3 clean runs
  in a row a flag suggests dropping them. That is the user's call; never drop them yourself.
- TeamWork Online is not complete: sports-science internships cluster Oct–Dec; sports-tech product roles
  mostly post on Greenhouse/Lever. Mention this if a bucket is empty.
- To change what is searched or how titles are scored, edit `config.py`, then `python scan.py rescore`
  (offline, re-uses the cached rows) to see the effect.
