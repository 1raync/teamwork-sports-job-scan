#!/usr/bin/env python3
"""TeamWork Online early-career sports-job scanner.

Usage
  python scan.py run [--verbose]              fetch the firehose + cross-checks, write out/candidates.{json,md}, out/run.json
                                              exit 3 = Cloudflare check not cleared: click it in the Chrome window, re-run
  python scan.py detail URL [URL ...]         dump the text of 1-2 postings (for the deep-dive section)
  python scan.py commit --reported ID,ID,...  write state.json from out/run.json (last run, seen, fetched, log)
  python scan.py status                       print the current state summary
  python scan.py rescore                      re-score the cached out/all_rows.json offline (after editing config.py)

Pages are fetched through a real Chrome (dedicated profile, attached over CDP): Cloudflare challenges every
job-listing page for scripted clients. The script does the mechanical work (fetch, parse, dedupe, exclude,
keyword-score). Claude (or you) reads out/candidates.md, judges fit, writes the report, then commits.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlencode, quote

from bs4 import BeautifulSoup

import config as C

ROOT = Path(__file__).resolve().parent
STATE_FILE = ROOT / "state.json"
OUT = ROOT / "out"
OUT.mkdir(exist_ok=True)
# Present while a Chrome that scan.py launched is still running (e.g. left open after a challenge), so a later
# run that finds it on the port still closes it at the end.
MARKER = OUT / ".chrome_launched_by_scan"

SLEEP = 1.2          # politeness delay between fetches
FLAGS: list[str] = []
VERBOSE = False


def log(msg: str) -> None:
    if VERBOSE:
        print(msg, file=sys.stderr)


def flag(msg: str) -> None:
    FLAGS.append(msg)
    print("FLAG: " + msg, file=sys.stderr)


def now_utc() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


# --------------------------------------------------------------------------- #
# Fetching (real Chrome over CDP)
# --------------------------------------------------------------------------- #
def token() -> str:
    return now_utc().strftime("%Y%m%d%H%M%S")


def list_url(params: dict, page: int | None = None) -> str:
    q = {}
    for k, v in params.items():
        if k.endswith("[]"):
            q[f"employment_opportunity_search[{k[:-2]}][]"] = v
        else:
            q[f"employment_opportunity_search[{k}]"] = v
    q["employment_opportunity_search[sort_by]"] = "most_recent"
    if page and page > 1:
        q["page"] = page
    q["v"] = token()
    return f"{C.BASE}/jobs-in-sports?" + urlencode(q, quote_via=quote)


class Challenged(Exception):
    """Cloudflare's check did not clear within CHALLENGE_WAIT_S."""


def _cdp_up() -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{C.CDP_PORT}/json/version", timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


class Browser:
    """One Chrome tab driven over CDP. Launches Chrome with the dedicated profile only if nothing is on the port."""

    def __init__(self) -> None:
        self.pw = self.browser = self.page = None
        self.owned = False
        self.hinted = False

    def open(self) -> "Browser":
        from playwright.sync_api import sync_playwright
        if not _cdp_up():
            profile = Path(C.PROFILE_DIR)
            profile = profile if profile.is_absolute() else ROOT / profile
            # A plain launch (no automation flags): Playwright-launched Chrome never clears the challenge.
            proc = subprocess.Popen([C.CHROME_PATH, f"--remote-debugging-port={C.CDP_PORT}",
                                     f"--user-data-dir={profile}", "--no-first-run", "about:blank"],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            MARKER.write_text(str(proc.pid))
            for _ in range(80):
                if _cdp_up():
                    break
                time.sleep(0.25)
            else:
                raise RuntimeError(f"Chrome did not open its debug port {C.CDP_PORT} within 20 s")
        self.owned = MARKER.exists()
        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.connect_over_cdp(f"http://127.0.0.1:{C.CDP_PORT}")
        ctx = self.browser.contexts[0]
        self.page = ctx.pages[0] if ctx.pages else ctx.new_page()
        return self

    def _title(self) -> str:
        from playwright.sync_api import Error as PwError
        try:
            return self.page.title()
        except PwError as e:     # mid-navigation: treat as still loading. A closed window is a real error.
            if "closed" in str(e).lower():
                raise
            return "Just a moment"

    def get(self, url: str) -> str:
        from playwright.sync_api import Error as PwError
        resp = self.page.goto(url, wait_until="domcontentloaded", timeout=45000)
        deadline = time.time() + C.CHALLENGE_WAIT_S
        while "Just a moment" in self._title():
            if not self.hinted:
                print(f"Cloudflare check in the Chrome window — click it if it asks; waiting up to "
                      f"{C.CHALLENGE_WAIT_S}s", file=sys.stderr)
                self.hinted = True
            if time.time() > deadline:
                raise Challenged(url)
            self.page.wait_for_timeout(500)
        html = ""
        for attempt in range(2):
            try:
                self.page.wait_for_load_state("domcontentloaded")
                html = self.page.content()
                break
            except PwError:      # "page is navigating": a cleared challenge redirects right after its title changes
                if attempt:
                    raise
                self.page.wait_for_timeout(1000)
        log(f"  {resp.status if resp else '?'} {len(html)}B {url[len(C.BASE):][:90]}")
        time.sleep(SLEEP)
        return html

    def close(self, keep_open: bool = False) -> None:
        if self.owned and not keep_open and self.browser:
            try:  # graceful close so Chrome flushes the clearance cookie to the profile
                self.browser.new_browser_cdp_session().send("Browser.close")
            except Exception:
                pass
            for _ in range(40):
                if not _cdp_up():
                    MARKER.unlink(missing_ok=True)  # only once it is really gone, so a later run still closes it
                    break
                time.sleep(0.25)
        if self.pw:
            self.pw.stop()


# --------------------------------------------------------------------------- #
# Parsing
# --------------------------------------------------------------------------- #
AGE_UNITS = {"minute": 1 / 1440, "hour": 1 / 24, "day": 1, "week": 7, "month": 30}


def parse_age(card) -> tuple[str, float | None]:
    box = card.select_one(".browse-jobs-card__content--time")
    if not box:
        return "", None
    digits = "".join(d.get_text(strip=True) for d in box.select(".browse-jobs-card__scoreboard"))
    digits = re.sub(r"\D", "", digits)  # "3+" months -> 3
    unit = box.select_one(".browse-jobs-card__content--small")
    unit_txt = unit.get_text(" ", strip=True) if unit else ""
    text = f"{digits} {unit_txt}".strip()
    m = re.search(r"(minute|hour|day|week|month)", unit_txt)
    if digits and m:
        n = int(digits)
        return f"{n} {unit_txt}", n * AGE_UNITS[m.group(1)]
    return text, None


def parse_list(html: str) -> tuple[list[dict], int | None]:
    soup = BeautifulSoup(html, "html.parser")
    h2 = soup.select_one(".h2__browse-jobs")
    count = None
    if h2:
        m = re.search(r"([\d,]+)\s+jobs? found", h2.get_text())
        if m:
            count = int(m.group(1).replace(",", ""))
    rows = []
    for card in soup.select(".browse-jobs-card"):
        a = card.select_one("a.browse-jobs-card__content--title")
        if not a:
            continue
        href = a.get("href", "")
        m = re.search(r"-(\d{6,8})/?$", href)
        if not m:
            continue
        smalls = card.select(".browse-jobs-card__content--top_row .browse-jobs-card__content--small")
        level = smalls[0].get_text(strip=True) if smalls else ""
        org = card.select_one(".browse-jobs-card__content--organization")
        loc = card.select_one(".browse-jobs-card__content--bottom_row > .browse-jobs-card__content--small")
        age_text, age_days = parse_age(card)
        rows.append({
            "id": int(m.group(1)),
            "title": a.get_text(" ", strip=True),
            "org": org.get_text(" ", strip=True) if org else "",
            "level": level,
            "location": loc.get_text(" ", strip=True) if loc else "",
            "age": age_text,
            "age_days": age_days,
            "url": C.BASE + href if href.startswith("/") else href,
        })
    return rows, count


# --------------------------------------------------------------------------- #
# State
# --------------------------------------------------------------------------- #
def load_state() -> dict:
    s = json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {"seen": [], "last_run": None, "log": []}
    f = s.get("fetched", {})
    if isinstance(f, list):
        # Old format: a bare id list with no fetch dates. Date them by the old last run so the 45-day prune
        # keeps them about as long as before; commit() backs up the old file before the first new-format write.
        d = (s.get("last_run") or dt.date.today().isoformat())[:10]
        s["fetched"] = {str(i): d for i in f}
        s["_migrated"] = True
    else:
        s["fetched"] = f
    return s


def save_state(s: dict) -> None:
    s.pop("_migrated", None)
    STATE_FILE.write_text(json.dumps(s, indent=1))


# --------------------------------------------------------------------------- #
# Window ("new" = published inside it and never fetched/reported)
# --------------------------------------------------------------------------- #
def label_step(days: float | None) -> float:
    """The age-label step a posting falls in (0 = minutes/hours). Unparsed ages count as newest, i.e. included."""
    if days is None or days < 0:
        return 0
    return max(s for s in C.LABEL_STEPS if s <= days)


def window(state: dict, now: dt.datetime) -> dict:
    if state.get("last_run_utc"):
        last, margin, note = dt.datetime.fromisoformat(state["last_run_utc"]), True, ""
    elif state.get("last_run"):
        # First date-based run after migration: only a date is stored, so measure from 00:00 local that day.
        last = dt.datetime.combine(dt.date.fromisoformat(state["last_run"][:10]), dt.time()).astimezone()
        margin = False
        note = "first date-based run (state had no last_run_utc): window from last run's date, no margin"
    else:
        last, margin = now - dt.timedelta(days=14), False
        note = "no previous run in state.json: window = 14 days, no margin"
    gap = max(0.0, (now - last).total_seconds() / 86400)   # clock skew must not crash or shrink the window
    L = label_step(gap)
    later = [s for s in C.LABEL_STEPS if s > L]
    if margin and L > C.MARGIN_MAX_STEP:
        # Instead of a full label step, allow 2 days of slack: where "3 weeks" turns into "1 month" (day 28 or 30)
        # is unknown, and a gap of 28-29 d must still include rows labelled "1 month".
        L = label_step(gap + 2)
        return {"last_run_utc": last.isoformat(timespec="seconds"), "gap_days": round(gap, 2), "L": L, "limit": L,
                "margin": False, "note": f"gap {gap:.1f} d is 3+ weeks: no label margin (next label is a month wide)"}
    limit = (later[0] if later else L) if margin else L
    return {"last_run_utc": last.isoformat(timespec="seconds"), "gap_days": round(gap, 2), "L": L,
            "limit": limit, "margin": margin, "note": note}


def in_window(r: dict, win: dict) -> bool:
    return label_step(r["age_days"]) <= win["limit"]


# --------------------------------------------------------------------------- #
# Scoring
# --------------------------------------------------------------------------- #
def _any(patterns, text) -> str | None:
    for p in patterns:
        if re.search(p, text, re.I):
            return p
    return None


def score(row: dict) -> dict:
    t = row["title"]
    lvl = row["level"].lower()
    hard = _any(C.HARD_EXCLUDE, t)
    hits = {"T1": _any(C.T1, t), "T2": _any(C.T2, t), "T3": _any(C.T3, t)}
    # Tier 1 (sports science) always wins; T2/T3 lose to hard exclusions
    tier = "T1" if hits["T1"] else (None if hard else next((k for k in ("T2", "T3") if hits[k]), None))
    excl = hard or _any(C.EXCLUDE, t)
    adjacent = _any(C.ADJACENT, t)
    betting = _any(C.BETTING_ORGS, row["org"])
    early = lvl in C.EARLY_LEVELS
    senior = lvl in C.SENIOR_LEVELS

    if tier:
        bucket = "stretch" if senior else "main"
        pts = {"T1": 30, "T2": 20, "T3": 10}[tier] + (10 if early else 0) - (8 if betting else 0)
    elif adjacent and not hard:
        bucket, pts = ("stretch" if senior else "adjacent"), 5 + (3 if early else 0)
    elif hard and _any(C.BUSINESS_ANALYTICS_HARD, t) and _any(C.BUSINESS_ANALYTICS_WORDS, t):
        bucket, pts, excl = "other", 0, f"business analytics ({hard})"
    elif excl:
        bucket, pts = "excluded", -1
    elif senior:
        bucket, pts = ("stretch" if _any(C.SENIOR_RESCUE, t) else "excluded"), 0
    else:
        bucket, pts = "other", 0
    if re.search(C.HOME_REGEX, row["location"], re.I):
        pts += 5
        row["la"] = True
    row.update({"tier": tier, "bucket": bucket, "score": pts,
                "why": hits[tier] if tier else (adjacent or excl or "")})
    return row


# --------------------------------------------------------------------------- #
# Run
# --------------------------------------------------------------------------- #
def add_row(all_rows: dict, r: dict, source: str) -> None:
    if r["id"] in all_rows:
        all_rows[r["id"]]["sources"].append(source)
    else:
        r["sources"] = [source]
        all_rows[r["id"]] = r


def check_band(name: str, count: int | None) -> None:
    band = C.COUNT_BANDS.get(name)
    if band and count is not None and not (band[0] <= count <= band[1]):
        flag(f"{name}: jobs-found {count} outside plausible band {band} — filter may have dropped")


def firehose(br: Browser, win: dict, highest: dict, all_rows: dict) -> tuple[int, bool]:
    """Page the unfiltered newest-first list until a page ends past the window.
    Returns (pages fetched, whether the whole window was covered)."""
    name, params = C.FIREHOSE
    for page in range(1, C.FIREHOSE_MAX_PAGES + 1):
        rows, count = parse_list(br.get(list_url(params, page)))
        if not rows:
            flag(f"{name} p{page}: no rows parsed — WINDOW NOT COVERED past here (re-run; commit will refuse)")
            return page, False
        if page == 1:
            check_band(name, count)
            if rows[0]["age_days"] is not None and rows[0]["age_days"] > 3:
                flag(f"{name}: newest posting is {rows[0]['age']} — list may be stale")
        log(f"{name} p{page}: {len(rows)} rows, count={count}, ages {rows[0]['age']} … {rows[-1]['age']}")
        for r in rows:
            add_row(all_rows, r, name)
            highest["FIREHOSE"] = max(highest.get("FIREHOSE", 0), r["id"])
        # Sorted by publish date, so ages only grow down the list (0 inversions in 1,900 trial rows). Require the last
        # 3 rows past the window so one out-of-place card at the bottom of a page cannot end paging early.
        tail = rows[-3:]
        if all(r["age_days"] is not None and label_step(r["age_days"]) > win["limit"] for r in tail):
            return page, True
    flag(f"{name}: page cap {C.FIREHOSE_MAX_PAGES} hit inside the window (limit {win['limit']} d, oldest fetched "
         f"{rows[-1]['age']}) — WINDOW NOT COVERED; commit needs --accept-partial")
    return C.FIREHOSE_MAX_PAGES, False


def crosscheck(br: Browser, win: dict, fh_ids: set, highest: dict, all_rows: dict) -> dict:
    out = {}
    for name, params in C.CROSSCHECKS:
        rows, count = parse_list(br.get(list_url(params)))
        if not rows:
            flag(f"cross-check {name}: no rows parsed")
            out[name] = {"rows": 0, "in_window": 0, "misses": [], "ok": False}
            continue
        check_band(name, count)
        if name in ("Intern", "Entry"):
            lv = [r["level"].lower() for r in rows[:20]]
            expect = "intern" if name == "Intern" else "entry level"
            if sum(1 for x in lv if x == expect) < len(lv) * 0.8:
                flag(f"{name}: level column doesn't match filter (saw {set(lv)})")
        win_rows = [r for r in rows if in_window(r, win)]
        # A posting that went live after the firehose was read shows "minutes ago"; that is not a firehose miss.
        misses = [r["id"] for r in win_rows if r["id"] not in fh_ids
                  and not (r["age_days"] is not None and r["age_days"] < 1 / 24)]
        if misses:
            flag(f"cross-check {name}: {len(misses)} in-window rows missing from the firehose: {misses[:10]}")
        for r in rows:
            add_row(all_rows, r, name)
            highest["CROSSCHECK"] = max(highest.get("CROSSCHECK", 0), r["id"])
        out[name] = {"rows": len(rows), "in_window": len(win_rows), "misses": misses, "ok": True}
        log(f"cross-check {name}: {len(rows)} rows, {len(win_rows)} in window, {len(misses)} misses")
    return out


def run(args) -> None:
    state = load_state()
    started = now_utc()
    win = window(state, started)
    if win["note"]:
        flag(win["note"])
    if state.get("crosscheck_clean_runs", 0) >= 3:
        flag(f"cross-checks clean for {state['crosscheck_clean_runs']} runs in a row — consider dropping them (your call)")
    print(f"window: published ≤ {win['limit']} d (last run {win['last_run_utc']}, gap {win['gap_days']} d, "
          f"margin {'on' if win['margin'] else 'off'})", file=sys.stderr)
    seen = set(int(x) for x in state.get("seen", []))
    fetched_before = set(int(x) for x in state["fetched"])
    highest: dict[str, int] = {}
    all_rows: dict[int, dict] = {}

    # Until finalize() succeeds, out/ must not look like a finished run: a crash would otherwise leave the previous
    # run's complete run.json for commit to accept.
    (OUT / "run.json").write_text(json.dumps(
        {"started_utc": started.isoformat(timespec="seconds"), "complete": False, "flags": ["run did not finish"]}))
    (OUT / "candidates.md").write_text("# INCOMPLETE RUN — scan.py run did not finish; nothing to judge.\n",
                                       encoding="utf-8")
    br = Browser()
    keep_open = False
    try:
        br.open()
        pages, covered = firehose(br, win, highest, all_rows)
        fh_ids = set(all_rows)
        cross = crosscheck(br, win, fh_ids, highest, all_rows)
    except Challenged as e:
        keep_open = True  # leave the window up so the check can be clicked; the re-run reuses and closes it
        flag(f"Cloudflare check not cleared within {C.CHALLENGE_WAIT_S}s at {str(e)[:90]}")
        (OUT / "run.json").write_text(json.dumps(
            {"started_utc": started.isoformat(timespec="seconds"), "complete": False, "flags": FLAGS}, indent=1))
        (OUT / "candidates.md").write_text("# INCOMPLETE RUN — Cloudflare check not cleared; nothing to judge.\n",
                                           encoding="utf-8")
        print("CHALLENGE NOT CLEARED — click the check in the Chrome window, then re-run `python scan.py run`.",
              file=sys.stderr)
        sys.exit(3)
    finally:
        br.close(keep_open=keep_open)

    none_age = sum(1 for r in all_rows.values() if r["age_days"] is None)
    if none_age:
        flag(f"{none_age} rows had an unparsed age label — treated as inside the window")
    (OUT / "all_rows.json").write_text(json.dumps(list(all_rows.values()), indent=0))
    finalize(all_rows, win, seen, fetched_before,
             {"firehose_pages": pages, "window_covered": covered, "crosscheck": cross, "highest": highest},
             started, state)


def finalize(all_rows, win, seen, fetched_before, extra, started, state, only_ids=None) -> None:
    newest = max(all_rows, default=0)
    new_rows = []
    for r in all_rows.values():
        if only_ids is not None:
            if r["id"] not in only_ids:
                continue
        elif r["id"] in seen or r["id"] in fetched_before or not in_window(r, win):
            continue
        r["sources"] = sorted(set(r["sources"]))
        new_rows.append(score(r))
    order = {"main": 0, "stretch": 1, "adjacent": 2, "other": 3, "excluded": 4}
    new_rows.sort(key=lambda r: (order[r["bucket"]], -r["score"], -r["id"]))

    run_info = {
        "started_utc": started.isoformat(timespec="seconds"), "window": win, "newest_id": newest,
        **extra, "rows_fetched": len(all_rows), "new_rows": len(new_rows),
        "flags": FLAGS, "fetched_ids": sorted(all_rows), "complete": True,
    }
    (OUT / "run.json").write_text(json.dumps(run_info, indent=1))
    (OUT / "candidates.json").write_text(json.dumps(
        [r for r in new_rows if r["bucket"] != "excluded"], indent=1))
    (OUT / "all_new.json").write_text(json.dumps(new_rows, indent=1))
    write_markdown(new_rows, run_info, state)
    counts = {}
    for r in new_rows:
        counts[r["bucket"]] = counts.get(r["bucket"], 0) + 1
    print(f"rows fetched={len(all_rows)}  new={len(new_rows)}  {counts}", file=sys.stderr)
    print(f"firehose pages={extra['firehose_pages']}  highest {extra['highest']}  "
          f"cross-check misses={sum(len(v['misses']) for v in extra['crosscheck'].values())}", file=sys.stderr)
    print(f"wrote {OUT/'candidates.md'}", file=sys.stderr)


def rescore(args) -> None:
    """Re-run scoring/markdown from the cached out/all_rows.json (no network). Handy after editing config.py."""
    state = load_state()
    prev = json.loads((OUT / "run.json").read_text())
    if not prev.get("complete"):
        sys.exit("out/run.json is not a complete run — nothing to rescore")
    rows = {r["id"]: r for r in json.loads((OUT / "all_rows.json").read_text())}
    for r in rows.values():
        for k in ("tier", "bucket", "score", "why", "la"):
            r.pop(k, None)
    # "New" does not depend on scoring, so reuse the run's own new set. Recomputing it against state.json would
    # come back empty once the run is committed (its rows are in `fetched` by then).
    new_ids = {r["id"] for r in json.loads((OUT / "all_new.json").read_text())}
    FLAGS[:] = prev.get("flags", [])
    finalize(rows, prev["window"], set(), set(),
             {k: prev.get(k, True) for k in ("firehose_pages", "window_covered", "crosscheck", "highest")},
             dt.datetime.fromisoformat(prev["started_utc"]), state, only_ids=new_ids)


def write_markdown(rows: list[dict], info: dict, state: dict) -> None:
    def line(r):
        la = " 📍" if r.get("la") else ""
        return (f"| {r['id']} | [{r['title']}]({r['url']}) | {r['org']} | {r['location']}{la} | "
                f"{r['level']} | {r['age'] or '?'} | {r['why'] or ''} |")
    hdr = "| ID | Title | Org | Location | Level | Age | Hit |\n|---|---|---|---|---|---|---|"
    win = info["window"]
    cc = " · ".join(f"{k} {v['in_window']}/{v['rows']} in window, {len(v['misses'])} missing"
                    for k, v in info["crosscheck"].items())
    md = [f"# Candidates — run {info['started_utc']}",
          f"Window: published ≤ {win['limit']} d (last run {win['last_run_utc']}, gap {win['gap_days']} d, "
          f"margin {'on' if win['margin'] else 'off'}) · newest ID {info['newest_id']} · "
          f"firehose pages {info['firehose_pages']} ({'window covered' if info['window_covered'] else 'WINDOW NOT COVERED'})"
          f" · highest {info['highest']} · last run {state.get('last_run')}",
          f"Cross-checks: {cc}", ""]
    if info["flags"]:
        md += ["## Flags"] + [f"- {f}" for f in info["flags"]] + [""]
    for bucket, title in (("main", "Main (tier hit, early-career)"),
                          ("stretch", "Stretch (tier/adjacent hit, Manager+ level)"),
                          ("adjacent", "Adjacent (AT / nutrition / PT)"),
                          ("other", "Other new titles (no keyword hit, not excluded) — eyeball these")):
        sub = [r for r in rows if r["bucket"] == bucket]
        if not sub:
            continue
        # One row per (title, org): a single posting copied per region (77 SponsorUnited rows) buried the real ones.
        # The row shown is the first in sort order (LA-boosted score first); the other IDs are listed so they can be
        # passed to --reported.
        groups = {}
        for r in sub:
            groups.setdefault((r["title"].strip().lower(), r["org"]), []).append(r)
        lines = []
        for g in groups.values():
            s = line(g[0])
            if len(g) > 1:
                s = s[:-2] + f" · ×{len(g)} copies, other IDs: {','.join(str(r['id']) for r in g[1:])} |"
            lines.append(s)
        md += [f"## {title} ({len(sub)} rows, {len(groups)} unique)", hdr] + lines + [""]
    excl = [r for r in rows if r["bucket"] == "excluded"]
    md += [f"## Excluded ({len(excl)}) — titles in out/all_new.json (bucket=excluded); not listed here to save tokens", ""]
    (OUT / "candidates.md").write_text("\n".join(md), encoding="utf-8")  # 📍 breaks Windows' cp1252 default


# --------------------------------------------------------------------------- #
# detail / commit / status
# --------------------------------------------------------------------------- #
def detail(args) -> None:
    br = Browser()
    keep_open = False
    try:
        br.open()
        for url in args.urls:
            html = br.get(url if "?" in url else f"{url}?v={token()}")
            print(f"\n===== {url}")
            soup = BeautifulSoup(html, "html.parser")
            for s in soup(["script", "style", "nav", "footer", "header", "form"]):
                s.decompose()
            main = soup.select_one("main") or soup.body
            text = re.sub(r"\n{3,}", "\n\n", main.get_text("\n", strip=True))
            # trim boilerplate after the apply block if present
            cut = text.find("Similar Jobs")
            print(text[:cut] if cut > 0 else text[:8000])
    except Challenged:
        keep_open = True
        print("CHALLENGE NOT CLEARED — click the check in the Chrome window, then re-run.", file=sys.stderr)
        sys.exit(3)
    finally:
        br.close(keep_open=keep_open)


def commit(args) -> None:
    state = load_state()
    info = json.loads((OUT / "run.json").read_text())
    if not info.get("complete"):
        sys.exit("out/run.json is not a complete run (challenge not cleared, crash, or old format) — nothing committed")
    if not info.get("window_covered", False) and not args.accept_partial:
        sys.exit("the firehose did not cover the whole window (see Flags) — re-run, or if it hit the page cap after a "
                 "long gap, commit with --accept-partial to accept that older postings were not fetched. "
                 "Nothing committed.")
    today = dt.date.today().isoformat()
    if state.get("_migrated") and STATE_FILE.exists():
        backup = STATE_FILE.with_name(f"state.backup-{today}.json")
        if not backup.exists():
            shutil.copy2(STATE_FILE, backup)
            print(f"backed up old-format state to {backup.name}")
    cands = {r["id"]: r for r in json.loads((OUT / "all_new.json").read_text())}
    reported = [int(x) for x in re.split(r"[,\s]+", args.reported.strip()) if x]
    keep_after = (dt.date.today() - dt.timedelta(days=C.SEEN_DAYS)).isoformat()
    log_rows = [x for x in state.get("log", []) if x.get("reported", "9999") >= keep_after]
    logged = {x["id"] for x in log_rows}
    for i in (i for i in dict.fromkeys(reported) if i not in logged):  # re-committing must not duplicate entries
        r = cands.get(i, {})
        log_rows.insert(0, {"id": i, "role": f"{r.get('org','?')} – {r.get('title','?')}",
                            "reported": today, "mode": "manual"})
    state["log"] = sorted(log_rows, key=lambda x: (x["reported"], x["id"]), reverse=True)
    state["seen"] = sorted({x["id"] for x in state["log"]}, reverse=True)
    fetched = dict(state["fetched"])
    for i in info["fetched_ids"]:
        fetched.setdefault(str(i), today)
    floor = (dt.date.today() - dt.timedelta(days=C.FETCHED_KEEP_DAYS)).isoformat()
    state["fetched"] = {k: v for k, v in sorted(fetched.items(), key=lambda kv: -int(kv[0])) if v >= floor}
    clean = all(v["ok"] and not v["misses"] for v in info["crosscheck"].values())
    if state.get("last_run_utc") != info["started_utc"]:  # re-committing the same run must not count twice
        state["crosscheck_clean_runs"] = state.get("crosscheck_clean_runs", 0) + 1 if clean else 0
    old_W = int(state.get("watermark", 0))
    state["watermark"] = max(old_W, int(info["newest_id"]))   # sanity number only; "new" is date-based
    state["last_run_utc"] = info["started_utc"]
    state["last_run"] = f"{today} (manual)"
    save_state(state)
    print(f"Window ≤ {info['window']['limit']} d · newest ID {old_W} → {state['watermark']}; "
          f"seen={len(state['seen'])}; fetched={len(state['fetched'])}; +{len(reported)} reported; "
          f"cross-checks clean runs={state['crosscheck_clean_runs']}; last_run_utc={state['last_run_utc']}")


def status(args) -> None:
    s = load_state()
    print(f"Last run: {s.get('last_run')}  (utc {s.get('last_run_utc')})\nNewest ID seen: {s.get('watermark')}\n"
          f"Seen: {len(s.get('seen', []))} ids · fetched: {len(s['fetched'])} ids · "
          f"cross-check clean runs: {s.get('crosscheck_clean_runs', 0)}")
    for x in s.get("log", [])[:10]:
        print(f"  {x['id']}  {x['role']}  ({x['reported']})")


def main() -> None:
    global VERBOSE
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd")
    r = sub.add_parser("run"); r.add_argument("--verbose", action="store_true")
    d = sub.add_parser("detail"); d.add_argument("urls", nargs="+")
    c = sub.add_parser("commit"); c.add_argument("--reported", default="")
    c.add_argument("--accept-partial", action="store_true",
                   help="commit a run whose firehose hit the page cap (older postings in the window are lost)")
    sub.add_parser("status"); sub.add_parser("rescore")
    # Piped stdout is cp1252 on Windows and posting text / the commit line contain "≤", "→", emoji.
    sys.stdout.reconfigure(encoding="utf-8")
    a = p.parse_args()
    VERBOSE = getattr(a, "verbose", False)
    {"run": run, "detail": detail, "commit": commit, "status": status, "rescore": rescore, None: lambda _: p.print_help()}[a.cmd](a)


if __name__ == "__main__":
    main()
