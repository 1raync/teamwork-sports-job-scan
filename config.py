"""Search configuration for the TeamWork Online scanner.

Edit this file to change what gets searched and how titles are scored.
Every page is fetched through a real Chrome attached over CDP (see Fetching below): since Dec 2026 Cloudflare
challenges every job-listing page for scripted clients.
"""

BASE = "https://www.teamworkonline.com"

# ---- Home area: locations matching this get +5 score and a 📍 marker ----------
# Case-insensitive regex against the posting's location text. Include "remote" if remote counts.
HOME_REGEX = r"los angeles|inglewood|el segundo|anaheim|pasadena|santa monica|long beach|carson|\bLA\b|remote"

# ---- Fetching: a real Chrome attached over CDP -----------------------------------
# DECIDED 2026-12-28: fetch through a normally launched Chrome with a dedicated profile (cleared by one human click,
# clearance kept in the profile), attached over CDP. Since Dec 2026 Cloudflare's managed challenge covers every
# job-listing path for scripted clients. Rejected: requests, curl_cffi browser impersonation and Playwright-launched
# Chrome (all tested 2026-12-28: 403 challenge).
CHROME_PATH = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
CDP_PORT = 9222                  # Chrome binds this to 127.0.0.1; never sign into accounts in this profile
PROFILE_DIR = ".chrome-profile"  # relative to the project folder; gitignored
# DECIDED 2026-12-28: wait up to 120 s for a challenge to clear (the user may click it), then exit 3 and leave Chrome
# open so Claude can ask for a click and re-run. Rejected: a separate warm-up command before every run.
CHALLENGE_WAIT_S = 120

# ---- Level ids used by TeamWork Online ---------------------------------------
LEVEL = {"intern": 97, "entry": 98, "part_time": 102}

# ---- Firehose: the unfiltered newest-first list, paged by publish date ---------
# DECIDED 2026-12-28: one unfiltered list replaces passes 1-4. In the trial it held every in-window row of all 20
# old searches (0 of ~1,500 missing); the extra rows it adds all score as Excluded. Rejected: keeping the filtered
# passes (3 min of fetching for a subset), org pages (never useful), path lists (ignore ?page=).
FIREHOSE = ("Firehose", {})
# 100 rows/page, ~1.1-1.4 pages per day of postings (Dec 2026; busier in season). Hitting the cap means the window was
# not fully covered: run.json window_covered=false and commit refuses without --accept-partial.
# DECIDED 2026-12-28: 80 (~2 min) so a 3-week gap fits; was 40, which a 3-week gap would hit in busy season.
FIREHOSE_MAX_PAGES = 80
# DECIDED 2026-12-28: keep five page-1 cross-checks and flag any in-window row they have that the firehose lacks.
# Revisit after 3 clean runs in a row (state.json crosscheck_clean_runs). Rejected: firehose only, for now.
CROSSCHECKS = [
    ("Intern",            {"career_level_ids[]": 97}),
    ("Entry",             {"career_level_ids[]": 98}),
    ("kw:sports science", {"query": "sports science"}),
    ("kw:biomechanics",   {"query": "biomechanics"}),
    ("kw:analytics",      {"query": "analytics"}),
]

# ---- Plausibility bands for "jobs found" ------------------------------------
# DECIDED 2026-12-28: bands widened from the Dec 28 counts (firehose 8,055, Intern 1,534, Entry 1,951); the old Intern
# top of 1,500 would flag every run. Rejected: dropping the band check (it catches a silently dropped filter).
COUNT_BANDS = {"Firehose": (5000, 15000), "Intern": (600, 2500), "Entry": (1500, 3500)}

# ---- "New" window ----------------------------------------------------------------
# "Most recent" sorts by publish date, not job ID: IDs are assigned at draft time, and 82 postings in the Dec 2026
# trial went live with IDs below the old watermark. Age labels are exact to the day up to "6 days ago", then whole
# weeks ("1 week ago" = days 7-13) and months.
# DECIDED 2026-12-28: new = published inside the window AND id never fetched or reported. Window = the age-label step
# that contains the time since the last run, plus ONE more step (label rounding is unknown). Rejected: the ID
# watermark (misses late-published postings), no margin (boundary misses), a fixed +7 days (pages spent only
# re-finding fetched rows). The first date-based run after migration uses no margin: the old filtered passes never
# fetched most categories, so a margin would resurface ~140 old never-fetched rows once.
# Labels seen in Dec 2026 data: N minutes/hours, 1-6 days, 1-3 weeks, 1/2/3 months (no "4 weeks").
LABEL_STEPS = [0, 1, 2, 3, 4, 5, 6, 7, 14, 21, 30, 60, 90]   # days; 0 = "minutes/hours ago" labels
# DECIDED 2026-12-28: no margin once the gap reaches 3 weeks. Past that, the next label is a month wide and a one-step
# margin would mean paging ~30-60 extra days (always hitting the page cap). Hours run up to "23 hours" before
# "1 day", which suggests labels round down, so the margin is insurance, not a known need.
# Rejected: a margin on every step.
MARGIN_MAX_STEP = 14             # the margin applies only while L <= this
# DECIDED 2026-12-28: prune fetched IDs by fetch date, not by ID, so late-published old IDs still dedupe.
# Rejected: the old ID-based floor (newest - 30 days of IDs).
FETCHED_KEEP_DAYS = 45
SEEN_DAYS = 15                   # prune seen/log rows older than this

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
    r"sport & data", r"sport and data", r"performance analy", r"performance staff",
    # DECIDED 2026-12-28: performance-department titles. Phillies "Performance Lab Associate, Baseball Research" and
    # Free Jacks "Performance Analysis Internship" sat in Other; Gotham "Performance Fitness Coach" (Director) was
    # hidden in Excluded by the soft "coach" rule. Tested on 2,013 Dec rows + 242 past reported roles: +13 past roles
    # caught, 3 new rows surfaced, all on-topic. Rejected: bare \bperformance\b (pulled "Performance Marketing",
    # "Performance Dining" line cook out of Excluded).
    r"performance lab", r"baseball research", r"physical performance",
    r"performance (specialist|associate|assistant|intern|coordinator|therapist|department|fitness)",
    r"(director|head|coordinator|manager) of (player |athletic |sports? )?performance",
    r"player (safety|wellbeing|well-being|wellness)", r"exercise scien", r"movement (scien|analy)", r"motion analy",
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
    # DECIDED 2026-12-28: team-side ops/data titles that past reports surfaced from Other (Colts "Football Development
    # Intern", Athletics "Coordinator, Minor League Operations", Hawk-Eye "Data Assurance Coordinator", St. Louis "BI
    # Intern"). "development" needs a role word after it so Chiefs "Football Development Coach" (youth) stays out.
    # Rejected: bare \bdata\b (lifts senior BI directors, same recall).
    r"\bbi\b(?!-)", r"business intelligence", r"artificial intelligence",
    r"(baseball|basketball|football|hockey|soccer) (ops\b|research|development (intern|associate|assistant|coordinator|analyst))",
    r"minor league (operations|development)", r"player personnel",
    r"data (assurance|operations|quality|collection|intern)",
]
# Tier 3: product / sports tech (priority 3)  — deliberately narrow: no bare "engineer"/"technology"
T3 = [
    r"\bproduct (manager|designer|owner|analyst|lead|intern|associate|design)\b", r"\bproduct\b(?!ion)",
    r"software (engineer|developer|engineering)", r"\bdeveloper\b", r"data engineer",
    r"machine learning", r"sports? technology", r"systems technician", r"systems operator",
    r"tracking technician", r"application programmer", r"\bux\b", r"coaching & technology",
    r"coaching and technology", r"technology assistant", r"technology analyst", r"baseball technology",
    r"\binnovation\b",  # DECIDED 2026-11-30: NHL "Manager, Innovation – Technology" sat in Excluded (no hit)
    # DECIDED 2026-12-28: sports-tech/engineering titles past reports pulled from Other (Red Sox "Minor League
    # Technology Operator" x3, Orioles "Affiliate Technology Coordinator", INDYCAR interns, Ganassi "Simulation
    # Engineer", NASCAR "CFD / Aerodynamics Engineer"). 0 false positives in the Dec rows. Rejected: bare "engineer"
    # (building/broadcast engineers).
    r"technology (operator|coordinator|intern|associate|specialist)", r"engineering intern", r"simulation",
    r"aerodynamic", r"\bcfd\b", r"\bswe\b",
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
# DECIDED 2026-12-28 (user): analytics titles hit by one of these HARD words go to Other (seen, low priority)
# instead of Excluded. Spurs "HRIS & People Analytics Analyst", LA Galaxy "Digital Marketing Analyst" and AEG
# "Partnerships Data & Research" were reported before but were hidden. Finance/accounting/sales-ops analyst titles
# stay excluded. Rejected: keeping them hidden, and sending them to Main.
BUSINESS_ANALYTICS_HARD = [r"marketing", r"partnership", r"\bhr\b", r"hris", r"human resource"]
BUSINESS_ANALYTICS_WORDS = [r"analy", r"\bdata\b", r"research", r"insight"]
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
