# TeamWork Online scan — instructions for Claude Code

You are running a weekly (or ad-hoc) scan of TeamWork Online for early-career sports roles.
**The script does all fetching/parsing/dedupe. Do NOT WebFetch list pages yourself** — that is the
expensive part this project exists to avoid. Your job is judgment + the report.

## Run procedure (follow exactly)

1. `python scan.py run` (add `--verbose` if something looks off). Takes ~2 min. Do not run it twice.
2. Read `out/candidates.md` (small). Do **not** read `out/all_rows.json` or `out/all_new.json` unless a
   flag says rows may be missing; they are large.
3. Judge fit against the profile (see Profile below). Titles hide the work — a biomechanics role was once titled
   "Baseball Coaching & Technology Assistant". Read the **Other** bucket carefully; that is where oddly-titled
   roles land. The **Excluded** bucket is not shown; trust it unless a flag suggests otherwise.
4. For the top 1–2 postings: `python scan.py detail <url> [<url>]`. If it prints BLOCKED, WebFetch that one
   URL (a single posting is cheap). Pull: pay, start date, required vs preferred quals, whether coding or a
   grad degree is required.
5. Write the report (format below).
6. `python scan.py commit --reported <id,id,...> --mode manual` (or `--mode scheduled` if this is the weekly
   run). Pass every ID you put in the main or borderline tables. This bumps the watermark, records the
   reported IDs, remembers every fetched ID so they never resurface, and prunes rows older than 15 days.
   **Never skip the commit** — otherwise the next run re-reports everything.

If `scan.py run` crashes or every list flags "blocked", stop, say so, and do not commit.

## Profile

Read `profile.md` (gitignored, the user's own). If it doesn't exist, stop and ask the user to copy
`profile.example.md` to `profile.md` and fill it in — don't judge fit against the placeholder text.

## Report format

- TLDR first: count of new roles, the single best fit (linked), and `Watermark W_read → W_written`
  (both numbers are in `out/run.json` and the commit output).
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
- One line with the highest ID per pass (P1 / P2 / P3 / P4) from candidates.md.
- Tag sourcing: [src](URL) for anything fetched, [mem] for inference. Never emit citation tags.
- Write pay as `\$17.13` — two bare `$` on one line render as LaTeX math in VS Code's preview.
- If zero new roles: say so in one line, still commit (`--reported ""`), and do not pad.

## Notes on the data

- Job IDs rise monotonically (~150–250 per weekday). Age labels are buckets; the script also gives an
  ID-based age estimate.
- From datacenter IPs Cloudflare challenges the path-style pages (team org pages, job detail pages) but
  not `/jobs-in-sports?…` query URLs. The script uses query URLs everywhere and an org-name search as the
  Pass 4 fallback; a flag tells you when the fallback was used. From a home connection the org pages
  usually load directly.
- TeamWork Online is not complete: sports-science internships cluster Oct–Dec; sports-tech product roles
  mostly post on Greenhouse/Lever. Mention this if a pass is empty.
- To change what is searched or how titles are scored, edit `config.py`, then `python scan.py rescore`
  (offline, re-uses the cached rows) to see the effect.
