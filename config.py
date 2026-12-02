"""Search configuration for the TeamWork Online scanner.

Edit this file to change what gets searched and how titles are scored.
All list URLs use the /jobs-in-sports?... query form because Cloudflare
sometimes challenges the path-style pages (org pages, job detail pages)
while letting query URLs through.
"""

BASE = "https://www.teamworkonline.com"

# ---- Home area: locations matching this get +5 score and a 📍 marker ----------
# Case-insensitive regex against the posting's location text. Include "remote" if remote counts.
HOME_REGEX = r"los angeles|inglewood|el segundo|anaheim|pasadena|santa monica|long beach|carson|\bLA\b|remote"

# ---- Level / category ids used by TeamWork Online ---------------------------
LEVEL = {"intern": 97, "entry": 98, "part_time": 102}
CATEGORY = {"player_ops": 344, "tech_services": 347}

# ---- Pass 1: level lists ------------------------------------------------------
# (name, params dict, page_all?)  page_all=False => page 1 only
PASS1 = [
    ("Intern",            {"career_level_ids[]": 97}, True),
    ("Entry",             {"career_level_ids[]": 98}, True),
    ("PT x Player Ops",   {"career_level_ids[]": 102, "category_ids[]": 344}, True),
    ("PT x Tech Svcs",    {"career_level_ids[]": 102, "category_ids[]": 347}, True),
    ("PT (all) p1 only",  {"career_level_ids[]": 102}, False),
]

# ---- Pass 2: category lists (all levels) -------------------------------------
PASS2 = [
    ("Player Operations",  {"category_ids[]": 344}, True),
    ("Technical Services", {"category_ids[]": 347}, True),
]

# ---- Pass 3: keyword sweeps (page 1; page 2 only if page 1 still all-new) ----
PASS3_TERMS = [
    "sports science", "baseball operations", "analytics", "analyst", "fellow",
    "apprentice", "biomechanics", "basketball operations", "high performance",
]

# ---- Pass 4: org spot-checks ---------------------------------------------------
# (display name, org page path, fallback search query, org-name match regex)
PASS4_ORGS = [
    ("Dodgers",      "/baseball-jobs/los-angeles-dodgers-jobs/los-angeles-dodgers",      "Los Angeles Dodgers", r"dodgers"),
    ("Rangers",      "/baseball-jobs/texasbaseball/texas-rangers",                        "Texas Rangers",       r"texas rangers"),
    ("Twins",        "/baseball-jobs/minnesota-twins/minnesota-twins-jobs",               "Minnesota Twins",     r"twins"),
    ("White Sox",    "/baseball-jobs/chicago-white-sox/chicago-white-sox-",               "White Sox",           r"white sox"),
    ("Brewers",      "/baseball-jobs/milwaukeebaseball/milwaukee-brewers",                "Milwaukee Brewers",   r"brewers"),
    ("Royals",       "/baseball-jobs/kansas-city-royals-jobs/kansas-city-royals",         "Kansas City Royals",  r"royals"),
    ("Rays",         "/baseball-jobs/tampa-bay-rays/tampa-bay-rays",                      "Tampa Bay Rays",      r"\brays\b"),
    ("Phillies",     "/baseball-jobs/philadelphia-phillies/philadelphia-phillies",        "Phillies",            r"phillies"),
    ("Yankees",      "/baseball-jobs/new-york-yankees/new-york-yankees",                  "New York Yankees",    r"yankees"),
    ("Mariners",     "/baseball-jobs/seattle-mariners/seattle-mariners",                  "Seattle Mariners",    r"mariners"),
    ("Pirates",      "/baseball-jobs/pittsburghpirates/pittsburgh-pirates-jobs",          "Pittsburgh Pirates",  r"pirates"),
    ("Cardinals AZ", "/football-jobs/arizona-cardinals-jobs/arizona-cardinals",           "Arizona Cardinals",   r"arizona cardinals"),
    ("Nationals",    "/baseball-jobs/washington-nationals/washington-nationals",          "Washington Nationals",r"nationals"),
    ("Athletics",    "/baseball-jobs/athletics-jobs/athletics-jobs",                      "Athletics",           r"^athletics$"),
    ("Pacers",       "/basketball-jobs/pacers/pacers-sports-entertainment",               "Pacers",              r"pacers"),
    ("Suns",         "/basketball-jobs/phoenix-suns/phoenix-suns",                        "Phoenix Suns",        r"suns"),
    ("Sparks",       "/basketball-jobs/nbateamjobs/los-angeles-sparks",                   "Los Angeles Sparks",  r"sparks"),
    ("LAFC",         "/soccer-jobs/los-angeles-football-club/los-angeles-football-club",  "Los Angeles Football Club", r"los angeles football club|lafc"),
    ("Angel City",   "/soccer-jobs/nwslsoccer/angel-city-fc",                             "Angel City",          r"angel city"),
    ("Sounders",     "/soccer-jobs/seattle-sounders/seattle-sounders",                    "Seattle Sounders",    r"sounders|reign"),
]
# Extra Pass 4 lists that have a query-URL form
PASS4_LISTS = [
    ("LA-wide", {"place_name": "Los Angeles, CA"}, False),
]
# Path-only collection (no query equivalent known); tried, flagged if blocked
PASS4_PATHS = [
    ("Sports-tech collection", "/sports-technology-jobs/sports-technology-careers/sports-technology-jobs"),
]

# ---- Plausibility bands for "jobs found" (a bare ~10k means filter dropped) ---
COUNT_BANDS = {
    "Intern": (600, 1500), "Entry": (1500, 3500), "PT x Player Ops": (150, 800),
    "PT x Tech Svcs": (60, 400), "PT (all) p1 only": (2000, 6000),
    "Player Operations": (300, 1200), "Technical Services": (300, 1200),
}

# ---- Window / cadence constants ---------------------------------------------
IDS_PER_DAY = 165          # rough posting rate on weekdays [mem]
CEILING_DAYS = 14          # hard ceiling for "new"
SEEN_DAYS = 15             # prune seen/log rows older than this
STALE_GAP = 3000           # newest - watermark bigger than this => watermark stale
MAX_PAGES = 6              # per paged list (100 rows/page); hitting it is flagged
# DECIDED 2026-11-30: after a long gap (21 days), widen the window for that run only with
# `scan.py run --ceiling-days N` (also lifts MAX_PAGES to 10). Rejected: raising CEILING_DAYS here, which
# would make every weekly run surface 3-week-old postings.

# ---- Level buckets -------------------------------------------------------------
EARLY_LEVELS = {"intern", "entry level", "part time", "fellow", "apprentice"}
SENIOR_LEVELS = {"manager", "director", "senior"}
# Senior titles with no tier hit are normally excluded; these words send them to Stretch instead.
# DECIDED 2026-11-02: narrow rescue list (Kroenke "Manager, Research" was hidden). Rejected: all senior no-hit to
# Other (~25 rows/run, mostly camp directors) and bare words in T1 (T1 overrides HARD_EXCLUDE).
SENIOR_RESCUE = [r"research", r"baseball", r"performance", r"scien", r"player"]

# ---- Title scoring -------------------------------------------------------------
# Tier 1: sports science / biomechanics / performance science (priority 1)
T1 = [
    r"biomech", r"sports? scien", r"performance scien", r"performance sci",
    r"strength", r"conditioning", r"\bs&c\b", r"kinesiolog", r"physiolog",
    r"high.?performance", r"athletic performance", r"sports performance",
    r"applied performance", r"head of performance", r"performance coach",
    r"performance intern", r"motion capture", r"force plate", r"trackman",
    r"hawk-?eye", r"rapsodo", r"kinatrax", r"player health", r"physical development",
    r"sport & data", r"sport and data", r"performance analyst", r"performance staff",
    # DECIDED 2026-11-02: clinician-scientist / research roles are T1 (Browns Sports Medicine Fellowship landed in
    # Other with no hit). Note T1 overrides HARD_EXCLUDE, so these must stay specific. Rejected: putting them in T2.
    r"sports medicine", r"health (&|and) performance", r"clinician.?scien", r"injury", r"return to play",
    r"research (specialist|scientist|associate|coordinator)",
    r"athletic development",  # DECIDED 2026-11-30: SKC "Head of Athletic Development" sat in Excluded (no hit)
    r"medical team",  # specific enough for T1; must beat HARD "attendant" (Kroenke "Medical Team Attendant")
]
# Tier 2: analytics / analyst / baseball-basketball ops (priority 2)
T2 = [
    r"analyst", r"analytic", r"data scien", r"data apprentice", r"data steward",
    r"research (and|&) development", r"\br&d\b", r"research analyst", r"research assistant",
    r"quantitative", r"baseball operations", r"basketball operations",
    r"football operations", r"hockey operations", r"soccer operations",
    r"baseball systems", r"scouting", r"\bscouts?\b", r"player development", r"player evaluation",
    r"projections", r"forecasting", r"insights", r"strategy", r"synergy",
    r"statistic", r"\bstats?\b", r"data (specialist|engineer|architect|analyst)",
    r"machine learning", r"\bai\b", r"modeling", r"clinician",
    # DECIDED 2026-11-09: fellow(ship) moved here from T1 so HARD_EXCLUDE beats it (2026-11-09 run put Brooklyn
    # Marketing/Partnerships Fellows in Main). Science fellowships still hit T1 via their other words.
    # Rejected: keeping it in T1 with extra business-word excludes (hand-maintained, leaky).
    r"\bfellow(ship)?\b",
]
# Tier 3: product / sports tech (priority 3)  — deliberately narrow: no bare "engineer"/"technology"
T3 = [
    r"\bproduct (manager|designer|owner|analyst|lead|intern|associate|design)\b", r"\bproduct\b(?!ion)",
    r"software (engineer|developer|engineering)", r"\bdeveloper\b", r"data engineer",
    r"machine learning", r"sports? technology", r"systems technician", r"systems operator",
    r"tracking technician", r"application programmer", r"\bux\b", r"coaching & technology",
    r"coaching and technology", r"technology assistant", r"technology analyst", r"baseball technology",
    r"\binnovation\b",  # DECIDED 2026-11-30: NHL "Manager, Innovation – Technology" sat in Excluded (no hit)
]
# HARD exclusions: always win, even if a tier keyword also matches
HARD_EXCLUDE = [
    r"cybersecurity", r"accounts? (receivable|payable)", r"accounting", r"payroll", r"human resource",
    r"\bhr\b", r"hris", r"total rewards", r"compliance", r"maintenance",
    r"building engineer", r"broadcast", r"production", r"marketing", r"partnership",
    r"sponsorship", r"hospitality", r"\bfood\b", r"beverage", r"culinary", r"retail", r"merchandis",
    r"security", r"devops", r"site reliability", r"it (service|support|event|technician|representative)",
    # DECIDED 2026-11-30: analyst/analytics titles survive "crm"/"ticket" (D.C. United "Analyst, CRM & Strategy" was
    # hard-excluded). Rejected: dropping crm/ticket from HARD entirely (would surface every ticket-sales role).
    r"^(?!.*analy).*\bcrm\b", r"^(?!.*analy).*ticket",
    r"help ?desk", r"network", r"web develop", r"ecommerce", r"graphic", r"social media",
    r"youth .*coach", r"class coach", r"skills coach", r"referee", r"umpire", r"mascot",
    r"aquatic", r"ride ", r"life support", r"finance", r"financial", r"legal", r"counsel",
    r"paralegal", r"recruiter", r"housekeep", r"janitor", r"parking", r"usher", r"concession",
    r"\bsales\b", r"account (executive|manager)", r"guest (service|experience)", r"fan engagement",
    r"community", r"communications", r"digital content", r"content", r"editor", r"copywriter",
    r"photograph", r"stagehand", r"conversion", r"warehouse", r"driver", r"interpreter",
    r"electrician", r"plumber", r"\bmechanic\b", r"grounds", r"turf", r"clubhouse", r"equipment",
    r"tutor", r"faculty", r"instructor", r"dance", r"cheer", r"hype", r"street team", r"host\b",
    r"attendant", r"box office", r"premium", r"suite", r"skate guard", r"lifeguard",
    r"insurance", r"risk management", r"purchasing", r"procurement", r"planner",
]
# SOFT exclusions: only applied when no tier keyword matched
EXCLUDE = [
    r"\bcook\b", r"chef", r"dishwash", r"barista", r"bartend", r"\bserver\b",
    r"off-ice official", r"official scorer", r"scorekeeper", r"event", r"assembler",
    r"trainer\b", r"massage", r"coach manager", r"general manager", r"operations (staff|crew|worker)",
    r"front desk", r"cashier", r"steward", r"porter", r"runner", r"crew", r"laborer",
    r"golf", r"tennis", r"pickleball", r"gymnastics", r"tournament", r"contractor", r"announcer",
    r"\bdj\b", r"facilit", r"kitchen", r"banquet", r"catering", r"\bspa\b", r"promotion",
    # DECIDED 2026-11-30: only venue-side operations internships are soft-excluded (Nationals "Major League Operations
    # Intern" was hidden). Rejected: keeping the bare "operations intern" pattern.
    r"game ?day", r"stadium", r"field (operations|management)", r"operations? (worker|coordinator)",
    r"(stadium|ballpark|game) operations? intern",
    r"internship program", r"season internship", r"spring intern$", r"office assistant", r"accountant",
    r"concierge", r"dining", r"barback", r"externship", r"volunteer", r"ceremo", r"seasonal assistant",
    # DECIDED 2026-11-30: associate/assistant/affiliate coach titles go to Other (Brewers "Associate Coach - Pitching"
    # was hidden). Rejected: un-excluding all coach titles (camp/club coaches flood Other).
    r"residential", r"videograph", r"producer", r"championship", r"festival",
    r"^(?!.*\b(associate|assistant|affiliate)\b).*\bcoach\b(?!ing & tech)",
    # DECIDED 2026-11-02: \bvideo\b moved here from HARD so "Baseball Technology & Video" (Tigers, Phillies) can win
    # on a tier hit; broadcast/production stay HARD. "clinician" moved to T2.
    r"\bvideo\b", r"customization", r"site optimization", r"program specialist", r"match captain",
    r"experience associate", r"support staff", r"admissions", r"audio", r"\bav\b", r"systems support",
    r"customer success", r"brand", r"development coordinator", r"business administration",
]
# Titles that look excluded but are worth surfacing anyway (adjacent to interests)
# DECIDED 2026-11-30: "medical" here, not T1 — T1 overrides HARD_EXCLUDE and would pull in "Medical Event Staff".
ADJACENT = [r"athletic train", r"dietitian", r"nutrition", r"physical therap", r"rehab", r"\bmedical\b"]

# Orgs that are betting / gambling (analytics there is lower priority)
BETTING_ORGS = [r"swish", r"prizepicks", r"draftkings", r"bet365", r"fanduel", r"akara"]
