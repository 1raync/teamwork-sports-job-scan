#!/usr/bin/env python3
"""TeamWork Online early-career sports-job scanner.

Usage
  python scan.py run  [--no-pass4] [--verbose]      fetch everything, write out/candidates.{json,md}, out/run.json
  python scan.py detail URL [URL ...]               dump the text of 1-2 postings (for the deep-dive section)
  python scan.py commit --reported ID,ID,... [--mode manual|scheduled]
                                                    write state.json from out/run.json (watermark, seen, log)
  python scan.py status                             print the current state summary

The script does the mechanical work (fetch, parse, dedupe, exclude, keyword-score).
Claude (or you) reads out/candidates.md, judges fit, writes the report, then commits.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlencode, quote

import requests
from bs4 import BeautifulSoup

import config as C

ROOT = Path(__file__).resolve().parent
STATE_FILE = ROOT / "state.json"
OUT = ROOT / "out"
OUT.mkdir(exist_ok=True)

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36")
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9",
                        "Accept": "text/html,application/xhtml+xml"})
SLEEP = 1.2          # politeness delay between fetches
FLAGS: list[str] = []
VERBOSE = False


def log(msg: str) -> None:
    if VERBOSE:
        print(msg, file=sys.stderr)


def flag(msg: str) -> None:
    FLAGS.append(msg)
    print("FLAG: " + msg, file=sys.stderr)


# --------------------------------------------------------------------------- #
# Fetching
# --------------------------------------------------------------------------- #
def token() -> str:
    return dt.datetime.utcnow().strftime("%Y%m%d%H%M%S")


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


def fetch(url: str, retries: int = 1) -> str | None:
    """GET a page; returns html or None if blocked. Retries once with a fresh token."""
    for attempt in range(retries + 1):
        try:
            r = SESSION.get(url, timeout=30)
        except requests.RequestException as e:
            log(f"  request error {e}")
            r = None
        time.sleep(SLEEP)
        if r is not None and r.status_code == 200 and "Just a moment" not in r.text[:2000]:
            return r.text
        code = r.status_code if r is not None else "ERR"
        log(f"  blocked/bad ({code}) attempt {attempt+1}: {url[:90]}")
        if attempt < retries:
            url = re.sub(r"([?&])v=\d+", rf"\g<1>v={token()}", url)
            if "v=" not in url:
                url += ("&" if "?" in url else "?") + f"v={token()}"
            time.sleep(2)
    return None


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
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {"watermark": 0, "seen": [], "last_run": None, "log": []}


def save_state(s: dict) -> None:
    STATE_FILE.write_text(json.dumps(s, indent=1))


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
# Passes
# --------------------------------------------------------------------------- #
def add_row(all_rows: dict, r: dict, source: str) -> None:
    if r["id"] in all_rows:
        all_rows[r["id"]]["sources"].append(source)
    else:
        r["sources"] = [source]
        all_rows[r["id"]] = r


def paged_list(name: str, params: dict, page_all: bool, W: int, cutoff_id: int,
               band: tuple | None, highest: dict, all_rows: dict) -> None:
    """Fetch page 1..n of a list; stop after a page whose LAST row id <= W (or age > ceiling)."""
    page = 1
    while True:
        url = list_url(params, page)
        html = fetch(url)
        if html is None:
            flag(f"{name} p{page}: blocked/no response after retry — list not covered ({url.split('&v=')[0]})")
            return
        rows, count = parse_list(html)
        if not rows:
            flag(f"{name} p{page}: no rows parsed ({url.split('&v=')[0]})")
            return
        # verification checks
        if page == 1:
            if band and count is not None and not (band[0] <= count <= band[1]):
                flag(f"{name}: jobs-found {count} outside plausible band {band} — filter may have dropped")
            want = name.split()[0].lower()
            if want in ("intern", "entry") and rows:
                lv = [r["level"].lower() for r in rows[:20]]
                expect = "intern" if want == "intern" else "entry level"
                if sum(1 for x in lv if x == expect) < len(lv) * 0.8:
                    flag(f"{name}: level column doesn't match filter (saw {set(lv)})")
            top = max(r["id"] for r in rows)
            if top <= W:
                # stale signature: re-fetch once with a new token
                html2 = fetch(list_url(params, page))
                rows2, _ = parse_list(html2) if html2 else ([], None)
                if rows2 and max(r["id"] for r in rows2) > W:
                    rows = rows2
                else:
                    flag(f"{name}: top id {top} <= watermark {W} — possibly stale or simply quiet")
        log(f"{name} p{page}: {len(rows)} rows, count={count}, top={rows[0]['id']}, last={rows[-1]['id']}")
        for r in rows:
            add_row(all_rows, r, name)
            highest[name] = max(highest.get(name, 0), r["id"])
        last = rows[-1]
        if not page_all or last["id"] <= W or last["id"] < cutoff_id:
            return
        if page >= C.MAX_PAGES:
            flag(f"{name}: page cap {C.MAX_PAGES} hit at id {last['id']} (W {W}, cutoff {cutoff_id}) — older rows not fetched")
            return
        if last["age_days"] is not None and last["age_days"] > C.CEILING_DAYS:
            return
        page += 1


def run(args) -> None:
    if args.ceiling_days:
        C.CEILING_DAYS = args.ceiling_days
        C.MAX_PAGES = max(C.MAX_PAGES, 10)
        flag(f"lookback widened for this run: ceiling {C.CEILING_DAYS} days, page cap {C.MAX_PAGES}")
    state = load_state()
    W = int(state.get("watermark", 0))
    seen = set(int(x) for x in state.get("seen", []))
    fetched_before = set(int(x) for x in state.get("fetched", []))
    highest: dict[str, int] = {}
    all_rows: dict[int, dict] = {}
    started = dt.datetime.utcnow()

    # A first cheap fetch to learn the newest id (for the 14-day ceiling)
    probe = fetch(list_url({"career_level_ids[]": 97}))
    probe_rows, _ = parse_list(probe) if probe else ([], None)
    newest_guess = max((r["id"] for r in probe_rows), default=W)
    cutoff_id = newest_guess - C.IDS_PER_DAY * C.CEILING_DAYS
    if W and newest_guess - W > C.STALE_GAP:
        flag(f"watermark stale (newest {newest_guess} - W {W} > {C.STALE_GAP}); lookback capped at {C.CEILING_DAYS} days")
    if W and W > newest_guess + 50:
        flag(f"watermark {W} newer than newest id {newest_guess} — ignoring W, using {C.CEILING_DAYS}-day window")
        W = 0

    print(f"W={W}  newest≈{newest_guess}  {C.CEILING_DAYS}-day cutoff id≈{cutoff_id}", file=sys.stderr)

    # Pass 1 + 2
    for pname, lists in (("P1", C.PASS1), ("P2", C.PASS2)):
        for name, params, page_all in lists:
            paged_list(name, params, page_all, W, cutoff_id, C.COUNT_BANDS.get(name), highest, all_rows)
            highest[pname] = max(highest.get(pname, 0), highest.get(name, 0))

    # Pass 3: keyword sweeps (relevance-sorted; judge by id)
    for term in C.PASS3_TERMS:
        name = f"kw:{term}"
        page = 1
        while page <= 2:
            html = fetch(list_url({"query": term}, page))
            if html is None:
                flag(f"{name} p{page}: blocked ({term})")
                break
            rows, _ = parse_list(html)
            for r in rows:
                add_row(all_rows, r, name)
                highest["P3"] = max(highest.get("P3", 0), r["id"])
            log(f"{name} p{page}: {len(rows)} rows")
            if not rows or min(r["id"] for r in rows) <= W:
                break
            page += 1

    # Pass 4: org pages (path URL, fallback to org-name search) + LA list + collections
    if not args.no_pass4:
        for disp, path, query, org_rx in C.PASS4_ORGS:
            name = f"org:{disp}"
            html = fetch(f"{C.BASE}{path}?v={token()}", retries=0)
            rows = parse_list(html)[0] if html else []
            if html is None or not rows:
                html2 = fetch(list_url({"query": query}))
                rows = [r for r in (parse_list(html2)[0] if html2 else []) if re.search(org_rx, r["org"], re.I)]
                if html is None:
                    log(f"{name}: path page blocked, used search fallback ({len(rows)} rows)")
                    FLAGS.append(f"{name}: org page challenged by Cloudflare, used search fallback ({len(rows)} rows)")
            for r in rows:
                add_row(all_rows, r, name)
                highest["P4"] = max(highest.get("P4", 0), r["id"])
        for name, params, page_all in C.PASS4_LISTS:
            paged_list(name, params, page_all, W, cutoff_id, None, highest, all_rows)
            highest["P4"] = max(highest.get("P4", 0), highest.get(name, 0))
        for name, path in C.PASS4_PATHS:
            html = fetch(f"{C.BASE}{path}?v={token()}")
            rows = parse_list(html)[0] if html else []
            if html is None:
                flag(f"{name}: blocked by Cloudflare — not covered ({C.BASE}{path})")
            for r in rows:
                add_row(all_rows, r, name)
                highest["P4"] = max(highest.get("P4", 0), r["id"])

    (OUT / "all_rows.json").write_text(json.dumps(list(all_rows.values()), indent=0))
    finalize(all_rows, W, seen, fetched_before, highest, started, state, newest_guess)


def finalize(all_rows, W, seen, fetched_before, highest, started, state, newest_guess=0):
    newest = max(all_rows) if all_rows else newest_guess
    cutoff_id = newest - C.IDS_PER_DAY * C.CEILING_DAYS

    # NEW = never fetched/reported before AND (id > W OR id within the 14-day ceiling)
    new_rows = []
    for r in all_rows.values():
        if r["id"] in seen or r["id"] in fetched_before:
            continue
        if r["id"] > W or r["id"] >= cutoff_id:
            r["id_age_days"] = round((newest - r["id"]) / C.IDS_PER_DAY, 1)
            r["sources"] = sorted(set(r["sources"]))
            new_rows.append(score(r))
    order = {"main": 0, "stretch": 1, "adjacent": 2, "other": 3, "excluded": 4}
    new_rows.sort(key=lambda r: (order[r["bucket"]], -r["score"], -r["id"]))

    run_info = {
        "started_utc": started.isoformat(timespec="seconds"),
        "watermark_read": W, "newest_id": newest, "cutoff_id": cutoff_id, "ceiling_days": C.CEILING_DAYS,
        "highest": {k: highest.get(k) for k in ("P1", "P2", "P3", "P4")},
        "rows_fetched": len(all_rows), "new_rows": len(new_rows),
        "flags": FLAGS, "fetched_ids": sorted(all_rows),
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
    print(f"highest per pass: {run_info['highest']}", file=sys.stderr)
    print(f"wrote {OUT/'candidates.md'}", file=sys.stderr)


def rescore(args) -> None:
    """Re-run scoring/markdown from the cached out/all_rows.json (no network). Handy after editing config.py."""
    state = load_state()
    rows = {r["id"]: r for r in json.loads((OUT / "all_rows.json").read_text())}
    prev = json.loads((OUT / "run.json").read_text())
    C.CEILING_DAYS = prev.get("ceiling_days", C.CEILING_DAYS)  # keep a widened run's window on rescore
    for r in rows.values():
        for k in ("tier", "bucket", "score", "why", "la", "id_age_days"):
            r.pop(k, None)
    FLAGS[:] = prev.get("flags", [])
    highest = {k: v for k, v in prev["highest"].items()}
    finalize(rows, int(prev["watermark_read"]), set(state.get("seen", [])), set(state.get("fetched", [])),
             highest, dt.datetime.fromisoformat(prev["started_utc"]), state)


def write_markdown(rows: list[dict], info: dict, state: dict) -> None:
    def line(r):
        la = " 📍" if r.get("la") else ""
        return (f"| {r['id']} | [{r['title']}]({r['url']}) | {r['org']} | {r['location']}{la} | "
                f"{r['level']} | {r['age'] or '~'+str(r['id_age_days'])+'d'} | {r['why'] or ''} |")
    hdr = "| ID | Title | Org | Location | Level | Age | Hit |\n|---|---|---|---|---|---|---|"
    md = [f"# Candidates — run {info['started_utc']}Z",
          f"W read {info['watermark_read']} · newest {info['newest_id']} · {C.CEILING_DAYS}-day cutoff id {info['cutoff_id']} · "
          f"last run {state.get('last_run')} · highest/pass {info['highest']}", ""]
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
    for url in args.urls:
        html = fetch(url if "?" in url else f"{url}?v={token()}")
        print(f"\n===== {url}")
        if html is None:
            print("BLOCKED by Cloudflare from this network — use WebFetch for this one.")
            continue
        soup = BeautifulSoup(html, "html.parser")
        for s in soup(["script", "style", "nav", "footer", "header", "form"]):
            s.decompose()
        main = soup.select_one("main") or soup.body
        text = re.sub(r"\n{3,}", "\n\n", main.get_text("\n", strip=True))
        # trim boilerplate after the apply block if present
        cut = text.find("Similar Jobs")
        print(text[:cut] if cut > 0 else text[:8000])


def commit(args) -> None:
    state = load_state()
    info = json.loads((OUT / "run.json").read_text())
    cands = {r["id"]: r for r in json.loads((OUT / "all_new.json").read_text())}
    today = dt.date.today().isoformat()
    reported = [int(x) for x in re.split(r"[,\s]+", args.reported.strip()) if x]
    old_W = int(state.get("watermark", 0))
    state["watermark"] = max(old_W, int(info["newest_id"]))
    keep_after = (dt.date.today() - dt.timedelta(days=C.SEEN_DAYS)).isoformat()
    log_rows = [x for x in state.get("log", []) if x.get("reported", "9999") >= keep_after]
    for i in reported:
        r = cands.get(i, {})
        log_rows.insert(0, {"id": i, "role": f"{r.get('org','?')} – {r.get('title','?')}",
                            "reported": today, "mode": args.mode})
    state["log"] = sorted(log_rows, key=lambda x: (x["reported"], x["id"]), reverse=True)
    state["seen"] = sorted({x["id"] for x in state["log"]}, reverse=True)
    floor = int(info["newest_id"]) - C.IDS_PER_DAY * 30
    fetched = set(int(x) for x in state.get("fetched", [])) | set(info.get("fetched_ids", []))
    state["fetched"] = sorted((i for i in fetched if i >= floor), reverse=True)
    state["last_run"] = f"{today} ({args.mode})"
    save_state(state)
    print(f"Watermark {old_W} → {state['watermark']}; seen={len(state['seen'])}; fetched={len(state['fetched'])}; "
          f"+{len(reported)} reported; last_run={state['last_run']}")


def status(args) -> None:
    s = load_state()
    print(f"Watermark: {s['watermark']}\nLast run: {s['last_run']}\nSeen: {len(s['seen'])} ids")
    for x in s["log"][:10]:
        print(f"  {x['id']}  {x['role']}  ({x['reported']})")


def main() -> None:
    global VERBOSE
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd")
    r = sub.add_parser("run"); r.add_argument("--no-pass4", action="store_true"); r.add_argument("--verbose", action="store_true")
    r.add_argument("--ceiling-days", type=int, default=0, help="widen the lookback for this run only (after a long gap)")
    d = sub.add_parser("detail"); d.add_argument("urls", nargs="+")
    c = sub.add_parser("commit"); c.add_argument("--reported", default=""); c.add_argument("--mode", default="manual")
    sub.add_parser("status"); sub.add_parser("rescore")
    a = p.parse_args()
    VERBOSE = getattr(a, "verbose", False)
    {"run": run, "detail": detail, "commit": commit, "status": status, "rescore": rescore, None: lambda _: p.print_help()}[a.cmd](a)


if __name__ == "__main__":
    main()
