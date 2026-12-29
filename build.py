#!/usr/bin/env python3
"""Build the daily UPSC news page from free sources. No API keys, no AI, stdlib only.

How it decides what matters:
1. Free RSS feeds (mainstream papers + UPSC prep sites) and PIB press releases.
2. Stories about the same topic are grouped (clustered) across all sources.
3. A topic gets a higher score when more sources cover it, and a big bonus
   when UPSC prep sites (Drishti IAS, InsightsIAS, ForumIAS, Civilsdaily) cover it.
4. "Must Read" = topics covered by a prep site and a mainstream paper,
   or by 2+ prep sites, or by 3+ mainstream papers.
"""

import difflib
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

ROOT = os.path.dirname(os.path.abspath(__file__))
ARCHIVE = os.path.join(ROOT, "archive")
IST = timezone(timedelta(hours=5, minutes=30))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"

# (family, url, weight, is_upsc_prep_site)
FEEDS = [
    ("The Hindu", "https://www.thehindu.com/news/national/feeder/default.rss", 0, False),
    ("The Hindu", "https://www.thehindu.com/news/international/feeder/default.rss", 0, False),
    ("The Hindu", "https://www.thehindu.com/business/Economy/feeder/default.rss", 0, False),
    ("The Hindu", "https://www.thehindu.com/sci-tech/feeder/default.rss", 0, False),
    ("Indian Express", "https://indianexpress.com/section/explained/feed/", 1, False),
    ("Indian Express", "https://indianexpress.com/section/india/feed/", 0, False),
    ("Indian Express", "https://indianexpress.com/section/world/feed/", 0, False),
    ("Indian Express", "https://indianexpress.com/section/economy/feed/", 0, False),
    ("Indian Express", "https://indianexpress.com/section/science/feed/", 0, False),
    ("Indian Express", "https://indianexpress.com/section/upsc-current-affairs/feed/", 1, False),
    ("Business Standard", "https://www.business-standard.com/rss/economy-policy-10201.rss", 1, False),
    ("Mint", "https://www.livemint.com/rss/economy", 0, False),
    ("Mongabay India", "https://india.mongabay.com/feed/", 2, False),
    ("InsightsIAS", "https://www.insightsonindia.com/feed/", 2, True),
    ("ForumIAS", "https://blog.forumias.com/feed/", 2, True),
    ("Civilsdaily", "https://www.civilsdaily.com/feed/", 2, True),
]

DRISHTI_PAGE = "https://www.drishtiias.com/current-affairs-news-analysis-editorials/news-analysis/"
DRISHTI_CAT_MAP = {
    "GS Paper - 1": "History & Culture",
    "GS Paper - 2": "Polity & Governance",
    "GS Paper - 3": "Economy",
    "GS Paper - 4": "Society",
}

CATEGORIES = [
    ("Polity & Governance", [
        "parliament", "bill", "bills", "act", "supreme court", "high court", "constitution", "amendment",
        "election commission", "governor", "president", "prime minister", "cabinet", "ministry",
        "scheme", "yojana", "governance", "ordinance", "panchayat", "municipal", "lok sabha",
        "rajya sabha", "judiciary", "cag", "cbi", "enforcement directorate", "nhrc", "rti",
        "e-governance", "aadhaar", "census", "delimitation", "reservation", "fundamental rights",
        "directive principles", "civil services", "bureaucracy", "federal", "centre-state",
        "statehood", "legislation", "law commission", "attorney general", "speaker", "opposition",
        "by-election", "voter", "electoral", "government", "policy", "reform", "commission",
        "tribunal", "statutory", "samvidhan", "sansad", "private member", "private members bills",
        "pesa", "state flag", "autonomy", "federalism",
    ]),
    ("Economy", [
        "rbi", "repo rate", "inflation", "gdp", "gst", "budget", "fiscal deficit", "trade",
        "export", "import", "rupee", "banking", "bank", "npa", "sebi", "ipo", "disinvestment", "msme",
        "unemployment", "manufacturing", "pli", "tax", "tariff", "wto", "imf", "world bank",
        "adb", "fdi", "infrastructure", "upi", "digital currency", "crypto", "monetary policy",
        "credit", "loan", "interest rate", "bond", "yield", "market", "stock market", "economy",
        "economic", "investment", "growth", "industrial", "industry", "agriculture", "farmer",
        "msp", "crop", "food", "subsidy", "insurance", "pension", "pensioner", "niti aayog",
        "planning", "discom", "power sector", "electricity", "fuel", "petroleum", "oil", "gas",
        "mining", "steel", "cement", "textile", "tourism", "startup", "employment", "income",
        "wage", "poverty", "inequality", "trade agreement", "fta", "customs", "duty", "excise",
        "liquidity", "mgnrega", "employment guarantee", "gati shakti", "inclusive", "equity",
    ]),
    ("Environment & Ecology", [
        "climate", "biodiversity", "wildlife", "tiger", "elephant", "national park", "sanctuary",
        "wetland", "ramsar", "pollution", "air quality", "aqi", "deforestation", "forest",
        "emission", "cop", "unfccc", "net zero", "renewable", "solar", "wind energy", "carbon",
        "carbon tax", "species", "iucn", "conservation", "glacier", "gangetic", "river",
        "groundwater", "waste", "plastic", "e-waste", "ecology", "ecosystem", "coral", "mangrove",
        "ozone", "heatwave", "monsoon", "rainfall", "drought", "flood", "cyclone", "earthquake",
        "landslide", "disaster", "ndma", "green hydrogen", "ev", "lithium", "critical mineral",
        "minerals", "water", "dam", "irrigation", "sea level", "warming", "green", "smog",
        "stubble", "sewage", "effluent", "environment", "environmental", "nuclear", "radiation",
        "recycling", "urban heat", "biosphere", "lake", "himalaya", "coastal", "erosion",
        "desertification", "pollinator", "marine",
    ]),
    ("Science & Tech", [
        "isro", "drdo", "satellite", "launch", "mission", "missile", "artificial intelligence",
        "ai", "semiconductor", "chip", "quantum", "biotechnology", "vaccine", "disease",
        "icmr", "cyber", "space", "gaganyaan", "chandrayaan", "reactor", "genome", "gene",
        "cancer", "health", "hospital", "medicine", "drug", "clinical trial", "virus",
        "outbreak", "covid", "malaria", "tuberculosis", "dengue", "technology", "tech",
        "research", "scientist", "innovation", "drone", "robot", "5g", "6g", "internet",
        "data", "privacy", "supercomputer", "battery", "telescope", "astronomy", "physics",
        "chemistry", "biology", "nano", "neuro", "brain", "telecom", "spectrum", "digital",
        "patent", "ipr", "skill", "stem", "medical", "nutrition", "llm", "llmjacking",
        "language model", "underwater vehicle", "hev", "auv",
    ]),
    ("International Relations", [
        "bilateral", "summit", "united nations", "g20", "brics", "sco", "quad", "nato",
        "treaty", "agreement", "foreign minister", "foreign secretary", "visit", "sanction",
        "indo-pacific", "china", "pakistan", "bangladesh", "sri lanka", "nepal", "myanmar",
        "maldives", "bhutan", "afghanistan", "taliban", "russia", "ukraine", "united states",
        "washington", "iran", "israel", "gaza", "palestine", "gulf", "saudi", "uae", "asean",
        "european union", "africa", "diaspora", "consulate", "embassy", "unsc", "unhrc",
        "who", "unesco", "unctad", "opec", "commonwealth", "neighbour", "border talks",
        "indus waters", "sino-indian", "indo-us", "indo-russia", "indian ocean", "global south",
        "multilateral", "diplomatic", "diplomacy", "foreign policy", "external affairs",
        "strategic", "tibet", "kashmir", "ceasefire", "peace deal", "interpol", "silver notice",
        "trump", "putin", "kremlin", "xi jinping", "white house", "state department",
        "britain", "uk", "france", "germany", "japan", "south korea",
        "north korea", "hamas", "hezbollah", "syria", "turkey", "egypt", "sudan", "ethiopia",
        "brazil", "canada", "australia", "singapore", "vietnam", "indonesia", "philippines",
        "malaysia", "thailand", "central asia", "beijing", "europe", "permanent member",
        "protocol", "mou", "state visit", "bilateral talks",
    ]),
    ("Society", [
        "women", "child", "children", "education", "literacy", "malnutrition", "welfare",
        "caste", "tribal", "adivasi", "sc/st", "obc", "minority", "disability", "elderly",
        "migration", "urbanisation", "urbanization", "population", "social", "society",
        "gender", "school", "student", "university", "ugc", "neet", "exam", "scholarship",
        "mid-day meal", "anganwadi", "poshan", "rural", "village", "slum", "housing", "labour",
        "worker", "gig worker", "unorganised", "domestic violence", "dowry", "honour killing",
        "manual scavenging", "transgender", "senior citizen", "health insurance", "ayushman",
        "athlete", "youth", "demography", "refugee", "assam", "inequality", "pensioners",
    ]),
    ("History & Culture", [
        "heritage", "monument", "temple", "archaeology", "asi", "museum", "festival",
        "classical", "inscription", "ancient", "medieval", "excavation", "dynasty", "freedom",
        "independence", "partition", "gandhi", "nehru", "ambedkar", "constitution day",
        "art", "culture", "cultural", "literature", "poet", "dance", "music", "theatre",
        "craft", "handicraft", "painting", "sculpture", "folk", "tribe", "republic day",
        "jain", "philosophy", "kathakali", "buddhist", "vedic", "epic",
    ]),
    ("Defence & Security", [
        "defence", "army", "navy", "air force", "security", "insurgency", "terrorism",
        "militant", "encounter", "naxal", "left wing extremism", "cyber security", "police",
        "crpf", "bsf", "itbp", "assam rifles", "war", "military", "weapon", "fighter jet",
        "aircraft", "warship", "submarine", "border", "loc", "lac", "ceasefire",
        "homeland", "internal security", "disinformation", "espionage", "narcotics",
        "underwater vehicle", "hev", "auv",
    ]),
]

# Phrases in a mainstream headline that drop the story (prep-site topics are never dropped by this).
EXCLUDE_TITLE = [
    "cricket", "ipl", "bollywood", "tollywood", "kollywood", "film", "films", "movie", "actress",
    "actor", "celebrity", "entertainment", "box office", "web series", "ott", "reality show",
    "television", "soap", "music album", "song", "singer", "fashion", "horoscope", "astrology",
    "zodiac", "sports", "football", "tennis", "badminton", "hockey", "olympic", "match",
    "tournament", "world cup", "stock market", "sensex", "nifty", "gold price", "gold rate",
    "silver price", "petrol price", "diesel price", "lpg price", "petrol, diesel", "lottery",
    "viral", "weather update", "traffic", "murder", "rape", "molestation", "robbery", "theft",
    "arrested", "arrest", "accused", "police custody", "hit and run", "road accident",
    "shooting", "stabbing", "kidnap", "drug bust", "smuggling", "raids", "seized",
    "passes away", "dies at", "death toll rises", "condoles", "condole", "birthday", "wedding",
    "obituary", "photo", "photos", "videos", "watch", "recipe", "lifestyle", "relationship",
    "beauty", "travel guide", "auto review", "gadget review", "price cut", "sale",
    "killed", "kills", "kill", "dead", "death", "died", "dies", "wounded", "injured",
    "jail", "sentenced", "convicted", "custody", "sent to jail", "police", "crime", "fraud",
    "raided", "detained", "live updates", "live blog", "live:", "highlights",
    "as it happened", "parties", "viral video", "gutted", "blaze", "fire breaks out",
    "jailed", "bail", "bailed", "remanded", "arrests",
    "dense fog", "trains delayed", "flights delayed", "schools closed", "holiday list",
]

def is_prep_noise(title):
    tl = " " + re.sub(r"[^a-z0-9]+", " ", title.lower()) + " "
    return any(" " + w + " " in tl for w in PREP_NOISE)


# India relevance boost. Stories about India matter most for UPSC.
INDIA_TERMS = [
    "india", "indian", "bharat", "modi", "parliament", "delhi", "centre", "union government",
    "supreme court", "lok sabha", "rajya sabha", "governor", "rbi", "sebi", "isro", "drdo",
    "pib", "niti aayog", "election commission", "constitution", "cag", "nhrc",
]

# Coaching and test-series posts that appear in prep-site feeds: never news.
PREP_NOISE = [
    "batch", "webinar", "test series", "admission", "answer writing", "daily practice", "quiz",
    "mcq", "synopsis", "topper", "toppers", "mock test", "smash mains", "optional", "optionals",
    "prelims test", "mains test", "current affairs test", "download", "counselling", "registration",
    "prelims", "conclave", "essay", "pm daily", "am daily", "daily upsc current affairs",
    "current affairs articles", "daily current affairs",
]

CAT_CAPS = {"International Relations": 3, "Defence & Security": 2, "History & Culture": 2}

MAX_ITEMS = 16          # total stories on the page
MUST_READ_MAX = 8       # max stories in the Must Read section
MAX_PER_CAT = 4
MAX_PER_SOURCE = 5
MIN_SCORE = 3           # minimum keyword score for a story with no prep-site coverage

# Full list of today's PIB press releases (English), grouped by ministry.
PIB_ALL_URL = "https://www.pib.gov.in/allRel.aspx?reg=1&lang=1"
PIB_DIR = os.path.join(ROOT, "pib")
PIB_DATA = os.path.join(PIB_DIR, "data")
PIB_WHEN_RE = re.compile(r"Posted On:\s*(\d{1,2})\s+([A-Za-z]{3})[A-Za-z]*\s+(\d{4})\s+(\d{1,2}):(\d{2})\s*([AP]M)", re.I)

# InsightsIAS daily current affairs: only the prelims part (Prelims in Focus + Mapping).
INSIGHTS_HUB = "https://www.insightsonindia.com/insights-ias-upsc-current-affairs/"
INSIGHTS_DIR = os.path.join(ROOT, "insights")
INSIGHTS_DATA = os.path.join(INSIGHTS_DIR, "data")
INSIGHTS_GROUPS = ("prelims in focus", "mapping")

# InsightsIAS daily prelims quiz.
QUIZ_LIST_URL = "https://www.insightsonindia.com/current-affairs-quiz/"
QUIZ_DIR = os.path.join(ROOT, "quiz")
QUIZ_DATA = os.path.join(QUIZ_DIR, "data")
QUIZ_MONTHS = {m: i for i, m in enumerate([
    "january", "february", "march", "april", "may", "june", "july",
    "august", "september", "october", "november", "december"], 1)}

STOP_TOKENS = set("""a an the of in on for to and or with from by at as is are was were be been being
its their his her this that these those after over into amid under between against before during
without within about new says said say will would may might can could should not but why how what
who whom whose when where which also than then more most less least up down out off again once only
just very own same such no nor too so all any both each few other some does did do has have had
having us we our you your they them he she it his hers my me i""".split())
STOP_TOKENS |= {
    "india", "indian", "bharat", "modi", "government", "centre", "center", "today", "know",
    "need", "explained", "editorial", "analysis", "upsc", "current", "affairs", "daily", "news",
    "2025", "2026", "top", "key", "highlights", "vs", "year", "day", "week", "why", "how",
}


def parse_pib_groups(raw):
    """Parse PIB's 'All Press Releases' HTML into [(ministry, [(title, link), ...]), ...]."""
    start = raw.find("search_box_result")
    body = raw[start:] if start != -1 else raw
    groups, cur = [], None
    pat = re.compile(
        r"<h3[^>]*>(.*?)</h3>"
        r"|<a\s+title=(['\"])(.*?)\2\s+href=(['\"])(/PressRelease(?:Detail)?\.aspx\?PRID=\d+)\4",
        re.S,
    )
    seen = set()
    for m in pat.finditer(body):
        if m.group(1) is not None:
            name = clean_text(m.group(1), 120)
            if name:
                cur = (name, [])
                groups.append(cur)
        else:
            title = clean_text(m.group(3), 300)
            href = m.group(5)
            prid = re.search(r"PRID=(\d+)", href).group(1)
            if not title or prid in seen:
                continue
            seen.add(prid)
            link = "https://www.pib.gov.in/PressReleasePage.aspx?PRID=" + prid
            if cur is None:
                cur = ("PIB", [])
                groups.append(cur)
            cur[1].append((title, link))
    return [g for g in groups if g[1]]


def fetch_pib_groups(timeout=30, attempts=3, url=None):
    """Fetch PIB's 'All Press Releases' page with retries and a timeout.
    Return (groups, error_text). Never raises for network errors."""
    url = url or PIB_ALL_URL
    last_err = None
    raw = None
    for attempt in range(max(1, int(attempts))):
        try:
            raw = http_get(url, timeout=timeout).decode("utf-8", "ignore")
            if "PRID=" in raw:
                last_err = None
                break
            last_err = "PIB page had no press releases"
            raw = None
        except Exception as e:  # noqa
            last_err = e
            raw = None
        if attempt + 1 < max(1, int(attempts)):
            time.sleep(1.5 * (attempt + 1))
    if not raw:
        return [], (str(last_err) if last_err else "PIB request failed")
    groups = parse_pib_groups(raw)
    if not groups:
        return [], "PIB page parsed with 0 releases"
    print(f"  PIB (all releases): {sum(len(g[1]) for g in groups)} items in {len(groups)} ministries")
    return groups, None


def fetch_pib_all():
    """Return [(ministry, [(title, link), ...]), ...] from PIB's 'All Press Releases' page."""
    return fetch_pib_groups(timeout=30, attempts=3)[0]


def save_pib_day(day_str, groups):
    """Store the day's PIB releases in pib/data/YYYY-MM-DD.json. Return the merged list."""
    os.makedirs(PIB_DATA, exist_ok=True)
    path = os.path.join(PIB_DATA, day_str + ".json")
    old = []
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                old = json.load(f)
        except Exception:
            old = []
    seen = {i.get("u") for i in old}
    for ministry, rels in groups:
        for title, link in rels:
            if link in seen:
                continue
            seen.add(link)
            old.append({"m": ministry, "t": title, "u": link, "d": day_str})
    with open(path, "w", encoding="utf-8") as f:
        json.dump(old, f, ensure_ascii=False, indent=0)
    return old


def load_pib_days():
    """Return {day: [items]} for every stored PIB day, newest day first."""
    days = {}
    if os.path.isdir(PIB_DATA):
        for fn in sorted(os.listdir(PIB_DATA), reverse=True):
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}\.json", fn):
                continue
            try:
                with open(os.path.join(PIB_DATA, fn), encoding="utf-8") as f:
                    items = json.load(f)
            except Exception:
                continue
            items = [i for i in items if i.get("m") and i.get("t") and i.get("u")]
            if items:
                for i in items:
                    i.setdefault("d", fn[:-5])
                days[fn[:-5]] = items
    return days


def write_pib_day(day_str, items):
    os.makedirs(PIB_DATA, exist_ok=True)
    with open(os.path.join(PIB_DATA, day_str + ".json"), "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=0)


def pib_items_from_groups(groups, day_str):
    return [{"m": m, "t": t, "u": u, "d": day_str} for m, rels in groups for t, u in rels]


def save_pib_items(day_str, items):
    """Merge one day's PIB items into pib/data/YYYY-MM-DD.json (by URL) and return the merged list."""
    path = os.path.join(PIB_DATA, day_str + ".json")
    old = []
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                old = json.load(f)
        except Exception:
            old = []
    seen = {i.get("u") for i in old}
    for it in items:
        if it["u"] in seen:
            continue
        seen.add(it["u"])
        old.append(it)
    write_pib_day(day_str, old)
    return old


def pib_datetime(link):
    """Read 'Posted On' from a PIB release page. Return ('27 Dec, 8:20 PM', epoch) or ('', 0)."""
    try:
        raw = http_get(link, timeout=20).decode("utf-8", "ignore")
    except Exception:
        return "", 0
    m = PIB_WHEN_RE.search(raw)
    if not m:
        return "", 0
    try:
        dt = datetime.strptime(
            f"{m.group(1)} {m.group(2)} {m.group(3)} {m.group(4)}:{m.group(5)} {m.group(6).upper()}",
            "%d %b %Y %I:%M %p").replace(tzinfo=IST)
    except Exception:
        return "", 0
    return dt.strftime("%d %b, %I:%M %p").replace(" 0", " "), int(dt.timestamp())


def enrich_pib(items, limit=120):
    """Add the publish time to PIB items that do not have it yet. Return how many were filled."""
    todo = [it for it in items if not it.get("p") and it.get("u")][:limit]
    if not todo:
        return 0
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(lambda it: pib_datetime(it["u"]), todo))
    n = 0
    for it, (p, ts) in zip(todo, res):
        if p:
            it["p"] = p
            it["ts"] = ts
            n += 1
    return n


def clean_insights_html(frag):
    """Keep the useful article markup (text, lists, tables, images) and drop scripts, styles and wrappers."""
    if not frag:
        return ""
    frag = re.sub(r"(?is)<(script|style|noscript|iframe)[^>]*>.*?</\1>", "", frag)
    frag = re.sub(r"(?s)<!--.*?-->", "", frag)
    frag = re.sub(r"(?is)<img\b[^>]*>", _img_tag, frag)
    frag = re.sub(r"(?is)<a\b[^>]*?href=[\"']([^\"']+)[\"'][^>]*>",
                  lambda m: "<a href='%s' target='_blank' rel='noopener'>" % html.escape(m.group(1), quote=True), frag)
    allowed = "p|ul|ol|li|strong|b|em|i|u|br|figure|figcaption|table|thead|tbody|tr|th|td|blockquote|h3|h4|h5|sup|sub|span"
    frag = re.sub(r"(?is)<(%s)\b[^>]*>" % allowed, lambda m: "<" + m.group(1).lower() + ">", frag)
    frag = re.sub(r"(?is)</(?!a\b|%s\b)[a-z0-9]+>" % allowed, "", frag)
    return frag.strip()


def _img_tag(m):
    tag = m.group(0)
    sm = re.search(r'(?:data-src|data-lazy-src|src)=["\']([^"\']+)["\']', tag)
    if sm and sm.group(1).startswith("data:"):
        sm = re.search(r'data-src=["\']([^"\']+)["\']', tag)
    if not sm:
        return ""
    am = re.search(r'alt=["\']([^"\']*)["\']', tag)
    alt = am.group(1) if am else ""
    return "<img src='%s' alt='%s' loading='lazy'>" % (html.escape(sm.group(1), quote=True), html.escape(alt, quote=True))


def insights_links(limit=12):
    """Recent InsightsIAS daily current-affairs post links, newest first: [(day, url), ...]."""
    raw = http_get(INSIGHTS_HUB, timeout=30).decode("utf-8", "ignore")
    out, seen = [], set()
    pat = r"https://www\.insightsonindia\.com/(\d{4})/(\d{2})/(\d{2})/(upsc-current-affairs-[a-z0-9-]+)/?"
    for m in re.finditer(pat, raw):
        y, mo, d, slug = m.groups()
        try:
            day = datetime.strptime(f"{y}-{mo}-{d}", "%Y-%m-%d").strftime("%Y-%m-%d")
        except Exception:
            continue
        url = f"https://www.insightsonindia.com/{y}/{mo}/{d}/{slug}/"
        if url in seen:
            continue
        seen.add(url)
        out.append((day, url))
    out.sort(key=lambda x: x[0], reverse=True)
    return out[:limit]


def parse_insights_post(day_str, url):
    """Copy the prelims-only part of one InsightsIAS daily current-affairs post."""
    raw = http_get(url, timeout=30).decode("utf-8", "ignore")
    groups = []
    for gm in re.finditer(r'<section class="ca-toc-group">(.*?)</section>', raw, re.S):
        hm = re.search(r"<h3[^>]*>(.*?)</h3>", gm.group(1), re.S)
        if not hm:
            continue
        gname = clean_text(hm.group(1), 60).strip()
        if gname.lower() not in INSIGHTS_GROUPS:
            continue
        ids = re.findall(r'href="#([^"]+)"', gm.group(1))
        if ids:
            groups.append((gname, ids))
    if not groups:
        ids = re.findall(r'<article class="ca-topic-block" id="((?:ffp|map)-[^"]+)"', raw)
        groups = [("Prelims in Focus", ids)] if ids else []
    topics = []
    for gname, ids in groups:
        for tid in ids:
            m = re.search(r'<article class="ca-topic-block" id="%s"[^>]*>(.*?)</article>' % re.escape(tid), raw, re.S)
            if not m:
                continue
            art = m.group(1)
            tm = re.search(r'<h2 class="topic-title"[^>]*>(.*?)</h2>', art, re.S)
            if not tm:
                continue
            title = clean_text(tm.group(1), 200)
            sm = re.search(r'<span>Source:</span>\s*(?:<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>|([^<]+))', art, re.S)
            source, source_url = "", ""
            if sm:
                source_url = sm.group(1) or ""
                source = clean_text(sm.group(2) or sm.group(3) or "", 60)
            sub = re.search(r'<span>Subject:</span>\s*([^<]+)', art)
            subject = clean_text(sub.group(1), 120) if sub else ""
            bm = re.search(r'<div class="article-body-column"[^>]*>', art)
            body = ""
            if bm:
                body = clean_insights_html(art[bm.end():art.rfind("</div>")])
            if not body:
                continue
            pre = raw[max(0, m.start() - 900):m.start()]
            gl = re.findall(r'<div class="gs-label"><span class="gs-text">(.*?)</span>', pre)
            gs = clean_text(gl[-1], 80) if gl else ""
            topics.append({"id": tid, "group": gname, "title": title, "gs": gs, "source": source,
                           "source_url": source_url, "subject": subject, "html": body})
    return {"date": day_str, "url": url, "topics": topics}


def load_insights_days():
    """{day: {date, url, topics}} for every stored InsightsIAS prelims day, newest first."""
    days = {}
    if os.path.isdir(INSIGHTS_DATA):
        for fn in sorted(os.listdir(INSIGHTS_DATA), reverse=True):
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}\.json", fn):
                continue
            try:
                with open(os.path.join(INSIGHTS_DATA, fn), encoding="utf-8") as f:
                    d = json.load(f)
            except Exception:
                continue
            topics = [t for t in d.get("topics", []) if t.get("title") and t.get("html")]
            if not topics:
                continue
            day = fn[:-5]
            for t in topics:
                t["d"] = day
                t["u"] = d.get("url", "")
            d["date"] = day
            d["topics"] = topics
            days[day] = d
    return days


def fetch_insights_days(max_new=8):
    """Fetch the newest InsightsIAS post, and backfill recent missing days. Return stored days."""
    try:
        links = insights_links(14)
    except Exception as e:  # noqa
        print(f"  ! InsightsIAS hub: {e}", file=sys.stderr)
        links = []
    os.makedirs(INSIGHTS_DATA, exist_ok=True)
    have = set(load_insights_days())
    if not have:
        todo = links[:max_new]
    else:
        todo = links[:1] + [x for x in links[1:] if x[0] not in have][:max_new - 1]
    if not todo:
        return load_insights_days()

    def work(pair):
        day, url = pair
        try:
            d = parse_insights_post(day, url)
        except Exception as e:  # noqa
            print(f"  ! InsightsIAS {day}: {e}", file=sys.stderr)
            return None
        if not d["topics"]:
            print(f"  ! InsightsIAS {day}: no prelims topics found")
            return None
        return d

    with ThreadPoolExecutor(5) as ex:
        for d in ex.map(work, todo):
            if not d:
                continue
            with open(os.path.join(INSIGHTS_DATA, d["date"] + ".json"), "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=0)
            print(f"  InsightsIAS prelims {d['date']}: {len(d['topics'])} topics")
    return load_insights_days()


def quiz_day_from_url(url):
    m = re.search(r"upsc-current-affairs-quiz-(\d{1,2})-([a-z]+)-(\d{4})", url)
    if not m:
        return ""
    mon = QUIZ_MONTHS.get(m.group(2).lower())
    if not mon:
        return ""
    try:
        return datetime(int(m.group(3)), mon, int(m.group(1))).strftime("%Y-%m-%d")
    except Exception:
        return ""


def quiz_links(limit=10):
    """Recent InsightsIAS daily quiz post links, newest first: [(day, url), ...]."""
    raw = http_get(QUIZ_LIST_URL, timeout=90).decode("utf-8", "ignore")
    out, seen = [], set()
    for m in re.finditer(r"https://www\.insightsonindia\.com/\d{4}/\d{2}/\d{2}/upsc-current-affairs-quiz-[a-z0-9-]+/?", raw):
        url = m.group(0).rstrip("/") + "/"
        if url in seen:
            continue
        seen.add(url)
        day = quiz_day_from_url(url)
        if day:
            out.append((day, url))
    out.sort(key=lambda x: x[0], reverse=True)
    return out[:limit]


def fetch_quiz(day_str, url):
    """Get one InsightsIAS daily prelims quiz (questions, answers and explanations)."""
    page = http_get(url, timeout=45).decode("utf-8", "ignore")
    qm = re.search(r'data-quiz-id="(\d+)"', page)
    cm = re.search(r"iqFront\s*=\s*(\{.*?\});", page)
    if not qm or not cm:
        raise ValueError("quiz id or config not found")
    cfg = json.loads(cm.group(1))
    api, nonce, qid = cfg["api_url"], cfg["nonce"], qm.group(1)
    headers = {"User-Agent": UA, "Accept": "application/json", "X-WP-Nonce": nonce}
    req = urllib.request.Request(api + "quiz/" + qid, headers=headers)
    with urllib.request.urlopen(req, timeout=45) as r:
        quiz = json.loads(r.read().decode("utf-8", "ignore"))
    body = json.dumps({"answers": {}, "time_taken": 0, "participant_name": "UPSC Daily reader",
                       "participant_email": "", "participant_guest_id": "", "participant_data": {}}).encode()
    headers["Content-Type"] = "application/json"
    req = urllib.request.Request(api + "quiz/" + qid + "/submit", data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=45) as r:
        res = json.loads(r.read().decode("utf-8", "ignore"))
    rev_list = res.get("review") or []
    review = {str(x.get("id")): x for x in rev_list}
    base_pos = float(quiz.get("default_positive_marks") or 1)
    base_neg = float(quiz.get("default_negative_marks") or 0)
    questions = []
    for idx, q in enumerate(quiz.get("questions") or []):
        rv = review.get(str(q.get("id"))) or (rev_list[idx] if idx < len(rev_list) else {})
        ans = str(rv.get("correct_option") or "").lower()[:1]
        if ans not in "abcd":
            continue
        questions.append({
            "q": clean_insights_html(q.get("question_text") or ""),
            "parts": [clean_insights_html(p) for p in (q.get("question_parts") or [])],
            "prompt": clean_insights_html(q.get("question_prompt") or ""),
            "a": clean_insights_html(q.get("option_a") or ""),
            "b": clean_insights_html(q.get("option_b") or ""),
            "c": clean_insights_html(q.get("option_c") or ""),
            "d": clean_insights_html(q.get("option_d") or ""),
            "ans": ans,
            "expl": clean_insights_html(rv.get("explanation") or ""),
            "pos": float(q.get("positive_marks") if q.get("positive_marks") is not None else base_pos),
            "neg": float(q.get("negative_marks") if q.get("negative_marks") is not None else base_neg),
        })
    if not questions:
        raise ValueError("no questions found")
    return {"date": day_str, "url": url, "quiz_id": qid, "title": quiz.get("title") or "",
            "time_limit": int(quiz.get("time_limit") or 0), "pos": base_pos, "neg": base_neg,
            "questions": questions}


def load_quiz_days():
    """{day: {date, url, title, questions}} for every stored quiz day, newest first."""
    days = {}
    if os.path.isdir(QUIZ_DATA):
        for fn in sorted(os.listdir(QUIZ_DATA), reverse=True):
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}\.json", fn):
                continue
            try:
                with open(os.path.join(QUIZ_DATA, fn), encoding="utf-8") as f:
                    d = json.load(f)
            except Exception:
                continue
            qs = [q for q in d.get("questions", []) if q.get("ans") in "abcd" and q.get("q")]
            if not qs:
                continue
            d["date"] = fn[:-5]
            d["questions"] = qs
            days[fn[:-5]] = d
    return days


def fetch_quiz_days(max_new=6):
    """Fetch unseen InsightsIAS quizzes (latest first). Return stored quiz days."""
    try:
        links = quiz_links(14)
    except Exception as e:  # noqa
        print(f"  ! Quiz list: {e}", file=sys.stderr)
        links = []
    os.makedirs(QUIZ_DATA, exist_ok=True)
    have = set(load_quiz_days())
    todo = [x for x in links if x[0] not in have][:max_new]
    if not todo:
        return load_quiz_days()

    def work(pair):
        day, url = pair
        try:
            d = fetch_quiz(day, url)
        except Exception as e:  # noqa
            print(f"  ! Quiz {day}: {e}", file=sys.stderr)
            return None
        return d

    with ThreadPoolExecutor(3) as ex:
        for d in ex.map(work, todo):
            if not d:
                continue
            with open(os.path.join(QUIZ_DATA, d["date"] + ".json"), "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=0)
            print(f"  InsightsIAS quiz {d['date']}: {len(d['questions'])} questions")
    return load_quiz_days()


def clean_text(s, limit=280):
    if not s:
        return ""
    s = html.unescape(s)
    s = re.sub(r"(?is)<(script|style).*?</\1>", " ", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    s = re.sub(r"(?i)\s*(the post .*? appeared first on .*|read more.*|continue reading.*)$", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    # prep-site boilerplate before the actual summary
    s = re.sub(r"(?i)^source:\s*the post\b.*?published in\b[^.]*\.\s*", "", s)
    s = re.sub(r"(?i)^upsc syllabus:\s*.*?(?=\bcontext:|\bintroduction\b)", "", s)
    s = re.sub(r"(?i)^(context:|introduction)\s*", "", s)
    if len(s) > limit:
        cut = s[:limit].rsplit(" ", 1)[0].rstrip(",.;: ")
        s = cut + "…"
    return s


def http_get(url, timeout=20, attempts=1, backoff=1.5, headers=None):
    """GET a URL. Retry up to `attempts` times with a growing pause on failure."""
    hdrs = {"User-Agent": UA, "Accept": "*/*"}
    if headers:
        hdrs.update(headers)
    last = None
    for attempt in range(max(1, int(attempts))):
        try:
            req = urllib.request.Request(url, headers=hdrs)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa
            last = e
            if attempt + 1 < max(1, int(attempts)):
                time.sleep(backoff * (attempt + 1))
    raise last


def parse_date(s):
    if not s:
        return None
    s = s.strip()
    try:
        d = parsedate_to_datetime(s)
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d
    except Exception:
        pass
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%SZ", "%d %b %Y %H:%M:%S %z"):
        try:
            d = datetime.strptime(s, fmt)
            if d.tzinfo is None:
                d = d.replace(tzinfo=timezone.utc)
            return d
        except Exception:
            continue
    return None


def child_text(item, names):
    for el in item:
        tag = el.tag.split("}")[-1].lower()
        if tag in names and el.text and el.text.strip():
            return el.text.strip()
    return ""


def make_item(title, link, desc, pub, source, weight, prep, stars=0, gs=""):
    return {"title": title, "link": link, "desc": desc, "pub": pub, "source": source,
            "family": source, "weight": weight, "prep": prep, "stars": stars, "gs": gs}


def fetch_feed(family, url, weight, prep):
    items = []
    last_err = None
    raw = None
    for attempt in range(2):
        try:
            raw = http_get(url)
            break
        except Exception as e:  # noqa
            last_err = e
            raw = None
            time.sleep(1.5)
    if not raw:
        print(f"  ! {family}: {last_err}", file=sys.stderr)
        return items
    raw = raw.lstrip(b"\xef\xbb\xbf \t\r\n")
    try:
        root = ET.fromstring(raw)
    except Exception:
        try:
            root = ET.fromstring(re.sub(rb"&(?!amp;|lt;|gt;|quot;|apos;|#\d+;|#x[0-9a-fA-F]+;)", b"&amp;", raw))
        except Exception as e:
            print(f"  ! {family}: bad XML {e}", file=sys.stderr)
            return items
    for it in root.iter("item"):
        title = clean_text(child_text(it, ("title",)), 300)
        link = child_text(it, ("link", "guid")).strip()
        if not title or not link.startswith("http"):
            continue
        desc = clean_text(child_text(it, ("description", "encoded", "summary")), 280)
        pub = parse_date(child_text(it, ("pubdate", "date", "published", "updated")))
        if prep and is_prep_noise(title):
            continue
        items.append(make_item(title, link, desc, pub, family, weight, prep))
    print(f"  {family}: {len(items)} items ({url.split('/')[2]})")
    return items


def fetch_drishti(now_ist):
    """Today's Drishti IAS news-analysis topics (title, link, GS paper, star rating)."""
    for delta in (0, 1):
        d = (now_ist - timedelta(days=delta)).strftime("%d-%m-%Y")
        url = DRISHTI_PAGE + d
        try:
            raw = http_get(url, timeout=30).decode("utf-8", "ignore")
        except Exception as e:  # noqa
            print(f"  ! Drishti IAS ({d}): {e}", file=sys.stderr)
            continue
        blocks = raw.split('<h1 id="dynamic-title">')[1:]
        items = []
        for b in blocks:
            m = re.search(r'<a href="([^"]+)"[^>]*>(.*?)</a>', b[:1500], re.S)
            if not m:
                continue
            link, title = m.group(1), clean_text(m.group(2), 200)
            if not title or not link.startswith("http"):
                continue
            head = b[:3000]
            stars = len(re.findall(r"fa-star checked", head))
            tags = [clean_text(t, 60) for t in re.findall(r'/tags/[^"]+">([^<]+)</a>', b[:5000])]
            gs = next((t for t in tags if t.lower().startswith("gs paper")), "")
            items.append(make_item(title, link, "", now_ist, "Drishti IAS", 3, True, stars, gs))
        if items:
            print(f"  Drishti IAS ({d}): {len(items)} topics")
            return items
    return []


def fetch_insights(now_ist, feed_items):
    """Turn the InsightsIAS daily current-affairs digest headings into topic items."""
    extra = []
    digest = next((x for x in feed_items if re.search(r"/upsc-current-affairs-\d", x["link"])), None)
    if not digest:
        return extra, None
    try:
        page = http_get(digest["link"], timeout=30).decode("utf-8", "ignore")
    except Exception as e:  # noqa
        print(f"  ! InsightsIAS digest: {e}", file=sys.stderr)
        return extra, digest["link"]
    h2s = list(re.finditer(r'<h2[^>]*class="[^"]*topic-title[^"]*"[^>]*>(.*?)</h2>', page, re.S))
    for idx, m in enumerate(h2s):
        title = clean_text(m.group(1), 200)
        if not title:
            continue
        end = h2s[idx + 1].start() if idx + 1 < len(h2s) else len(page)
        desc = ""
        for pm in re.finditer(r"<p(?![^>]*class=)[^>]*>(.*?)</p>", page[m.end():end], re.S):
            cand = clean_text(pm.group(1), 260)
            if len(cand) >= 40:
                desc = cand
                break
        extra.append(make_item(title, digest["link"], desc, now_ist, "InsightsIAS", 2, True))
    print(f"  InsightsIAS digest topics: {len(extra)}")
    return extra, digest["link"]


def og_description(url):
    try:
        raw = http_get(url, timeout=10).decode("utf-8", "ignore")
    except Exception:
        return ""
    m = re.search(r'<meta[^>]+(?:property|name)=["\'](?:og:description|description)["\'][^>]+content=["\']([^"\']*)', raw, re.I)
    if not m:
        m = re.search(r'<meta[^>]+content=["\']([^"\']*)["\'][^>]+(?:property|name)=["\'](?:og:description|description)["\']', raw, re.I)
    if not m:
        return ""
    d = clean_text(m.group(1), 280)
    if re.search(r"[\u0900-\u097F]", d):
        return ""
    return d


def match_categories(title, desc):
    tl, dl = title.lower(), desc.lower()
    best = None
    best_score = 0
    total = 0
    hits = []
    for cat, kws in CATEGORIES:
        s = 0
        for kw in kws:
            pat = r"(?<![a-z0-9])" + re.escape(kw) + r"(?![a-z0-9])"
            if re.search(pat, tl):
                s += 3
            elif re.search(pat, dl):
                s += 1
        if s:
            hits.append((cat, s))
        total += s
        if s > best_score:
            best_score, best = s, cat
    # ties: world news beats a generic polity/economy match
    if best_score and best != "International Relations":
        for c, s in hits:
            if c == "International Relations" and s == best_score:
                best = c
                break
    return best, best_score, total


def is_excluded(title):
    tl = " " + re.sub(r"\s+", " ", title.lower()) + " "
    tl = re.sub(r"[^a-z0-9 ]", " ", tl)
    tl = re.sub(r"\s+", " ", tl)
    for w in EXCLUDE_TITLE:
        if " " + w + " " in tl:
            return True
    return False


def india_score(title, desc):
    tl, dl = title.lower(), desc.lower()
    s = 0
    for term in INDIA_TERMS:
        pat = r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])"
        if re.search(pat, tl):
            s += 3
        elif re.search(pat, dl):
            s += 1
    return min(s, 6)


def stem(w):
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 5 and w.endswith("ing"):
        return w[:-3]
    if len(w) > 4 and w.endswith("ed"):
        return w[:-2]
    if len(w) > 3 and w.endswith("es"):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def title_tokens(t):
    words = re.findall(r"[a-z0-9]+", t.lower())
    return {stem(w) for w in words if w not in STOP_TOKENS and len(w) > 1}


def similar(ta, tb):
    if not ta or not tb:
        return False
    shared = ta & tb
    if not shared:
        return False
    if len(ta) == 1 or len(tb) == 1:
        # a short topic name like "Kathakali" or "Sudan"
        small = ta if len(ta) == 1 else tb
        return small <= (ta | tb)
    overlap = len(shared) / min(len(ta), len(tb))
    if len(shared) >= 2 and overlap >= 0.5:
        return True
    if len(shared) >= 2 and overlap >= 0.45 and difflib.SequenceMatcher(None, " ".join(sorted(ta)), " ".join(sorted(tb))).ratio() >= 0.72:
        return True
    if difflib.SequenceMatcher(None, " ".join(sorted(ta)), " ".join(sorted(tb))).ratio() >= 0.75:
        return True
    return False


def build_edition(now):
    print("Fetching feeds…")
    now_ist = now.astimezone(IST)
    pool = []
    feed_results = {}
    with ThreadPoolExecutor(8) as ex:
        futs = {f[0] + "|" + f[1]: ex.submit(fetch_feed, *f) for f in FEEDS}
        for key, fut in futs.items():
            res = fut.result()
            feed_results.setdefault(key.split("|")[0], []).extend(res)
    insights_items = feed_results.get("InsightsIAS", [])
    digest_topics, digest_link = fetch_insights(now_ist, insights_items)
    if digest_link:
        insights_items = [x for x in insights_items if x["link"].rstrip("/") != digest_link.rstrip("/")]
        feed_results["InsightsIAS"] = insights_items
    for res in feed_results.values():
        pool.extend(res)
    pool.extend(digest_topics)
    drishti_items = fetch_drishti(now_ist)
    pool.extend(drishti_items)
    print(f"Total raw items: {len(pool)}")

    # keep only recent mainstream items, widen window if the day is thin
    def filter_window(hours):
        cut = now - timedelta(hours=hours)
        return [x for x in pool if x["prep"] or x["pub"] is None or x["pub"] >= cut]

    fresh = filter_window(36)
    if sum(1 for x in fresh if not x["prep"]) < 30:
        fresh = filter_window(72)

    # keyword pass, clutter filter (mainstream only)
    kept = []
    seen_links = set()
    for x in fresh:
        link_key = x["link"].split("?")[0].rstrip("/")
        if x["prep"]:
            # several digest topics share one URL, so add the title to the key
            link_key += "|" + x["title"].lower()
        if link_key in seen_links:
            continue
        seen_links.add(link_key)
        if not x["prep"] and is_excluded(x["title"]):
            continue
        cat, cat_score, total = match_categories(x["title"], x["desc"])
        x = dict(x, kw_cat=cat, kw_score=cat_score, kw_total=total,
                 tokens=title_tokens(x["title"]), india=india_score(x["title"], x["desc"]))
        if not x["prep"] and (not cat or total < MIN_SCORE):
            continue
        kept.append(x)

    # cluster items that talk about the same topic
    clusters = []
    for x in sorted(kept, key=lambda i: (not i["desc"], -i["weight"])):
        placed = False
        for c in clusters:
            if any(similar(x["tokens"], t) for t in c["tokens"]):
                c["items"].append(x)
                c["tokens"].append(x["tokens"])
                placed = True
                break
        if not placed:
            clusters.append({"items": [x], "tokens": [x["tokens"]]})
    print(f"Clusters: {len(clusters)} from {len(kept)} items")
    if os.environ.get("UPSC_DEBUG"):
        for c in clusters:
            if len(c["items"]) > 1:
                print("  == " + " | ".join(f"{i['source']}: {i['title'][:70]}" for i in c["items"]))
        print("  -- prep items without a cluster --")
        for c in clusters:
            if len(c["items"]) == 1 and c["items"][0]["prep"]:
                i = c["items"][0]
                print(f"  P [{i['source']}] kw={i['kw_total']} cat={i['kw_cat']} stars={i['stars']} gs={i['gs']} | {i['title'][:90]}")

    # score clusters
    stories = []
    order = {c: i for i, (c, _) in enumerate(CATEGORIES)}
    order["Other"] = len(order)
    for c in clusters:
        items = c["items"]
        main_fams = {i["family"] for i in items if not i["prep"]}
        prep_srcs = {i["source"] for i in items if i["prep"]}
        n_main, n_prep = len(main_fams), len(prep_srcs)
        rep = min(items, key=lambda i: (0 if i["desc"] else 1, 0 if not i["prep"] else 1,
                                        -i["weight"], -(i["pub"].timestamp() if i["pub"] else 0)))
        stars = max(i["stars"] for i in items)
        stars_bonus = stars * 2
        kw_total = max(i["kw_total"] for i in items)
        india = max(i["india"] for i in items)

        # category: keyword vote first, then Drishti GS-paper tag
        votes = {}
        for i in items:
            if i["kw_cat"]:
                votes[i["kw_cat"]] = votes.get(i["kw_cat"], 0) + i["kw_total"]
        if votes:
            cat = max(votes.items(), key=lambda kv: (kv[1], -order.get(kv[0], 99)))[0]
        else:
            gs = next((i["gs"] for i in items if i.get("gs")), "")
            cat = DRISHTI_CAT_MAP.get(gs) or "Other"

        if n_prep == 0:
            # single-source mainstream story: needs a strong keyword match
            if not main_fams or kw_total < MIN_SCORE:
                continue
            if cat in ("Defence & Security", "History & Culture") and india == 0:
                continue
        elif n_main == 0 and len(items) == 1 and kw_total < MIN_SCORE and stars == 0:
            # a lone prep-site topic with no UPSC keyword and no star rating
            continue

        importance = 3 * n_main + 5 * n_prep + min(len(items), 12) + india + stars_bonus + max(i["weight"] for i in items)
        must = ((n_prep >= 1 and (n_main >= 1 or n_prep >= 2)) or n_main >= 3
                or stars >= 3)  # Drishti IAS marks the topic as important
        stories.append({
            "cat": cat, "rep": rep, "items": items,
            "main_sources": sorted(main_fams), "prep_sources": sorted(prep_srcs),
            "n_main": n_main, "n_prep": n_prep, "stars": stars,
            "score": importance, "must": must, "desc": rep["desc"],
        })

    stories.sort(key=lambda s: -s["score"])

    # selection: Must Read first, then More News by subject
    must, more = [], []
    per_cat, per_src = {}, {}

    def fits(s, relaxed):
        cap = MAX_PER_CAT if relaxed else min(MAX_PER_CAT, CAT_CAPS.get(s["cat"], MAX_PER_CAT))
        if per_cat.get(s["cat"], 0) >= cap:
            return False
        if per_src.get(s["rep"]["source"], 0) >= MAX_PER_SOURCE:
            return False
        return True

    def take(s, bucket):
        per_cat[s["cat"]] = per_cat.get(s["cat"], 0) + 1
        per_src[s["rep"]["source"]] = per_src.get(s["rep"]["source"], 0) + 1
        bucket.append(s)

    for s in stories:
        if not s["must"]:
            continue
        if len(must) >= MUST_READ_MAX:
            break
        if fits(s, True):
            take(s, must)
    for s in stories:
        if s["must"]:
            continue
        if len(must) + len(more) >= MAX_ITEMS:
            break
        if fits(s, False):
            take(s, more)

    # fill missing summaries from the article page (one fetch per link)
    need, tried = [], set()
    for s in must + more:
        link = s["rep"]["link"]
        key = link.split("?")[0].rstrip("/")
        if s["desc"] or not link.startswith("http") or key in tried:
            continue
        tried.add(key)
        need.append(s)
    need = need[:MAX_ITEMS]
    if need:
        print(f"Fetching summaries for {len(need)} stories…")
        with ThreadPoolExecutor(8) as ex:
            for s, d in zip(need, ex.map(lambda s: og_description(s["rep"]["link"]), need)):
                if d:
                    s["desc"] = d

    more.sort(key=lambda s: (order.get(s["cat"], 99), -s["score"]))
    print(f"Must Read: {len(must)} · More News: {len(more)}")
    return must, more


# ===========================================================================
# Multi-source wire, AI curation, and sync health (new pipeline).
# The legacy keyword edition builder above stays as-is; main() now uses this.
# ===========================================================================

CONFIG_PATH = os.path.join(ROOT, "sources.json")
WIRE_DIR = os.path.join(ROOT, "wire")
WIRE_DATA = os.path.join(WIRE_DIR, "data")
WIRE_CURATED = os.path.join(WIRE_DIR, "curated")
SYNC_DIR = os.path.join(ROOT, "sync")
SYNC_STATUS = os.path.join(SYNC_DIR, "status.json")

LLM_SYSTEM = (
    "You are the current-affairs editor for a UPSC Civil Services exam aspirant in India. "
    "You get a JSON batch of news items fetched today from Indian newspapers, official government "
    "feeds and exam-prep sites. Select what matters for UPSC Prelims and Mains, merge reports on "
    "the same event, and write crisp study notes. Return only one valid JSON object, with no "
    "markdown and no extra text."
)
LLM_SCHEMA = '''{
  "stories": [
    {
      "title": "short merged headline",
      "topic": "one topic label, e.g. Polity & Governance, Economy, Environment & Ecology, Science & Tech, International Relations, Society, History & Culture, Defence & Security",
      "tags": ["2 to 4 short syllabus tags"],
      "importance": "major | standard | brief",
      "summary": "1 to 2 plain sentences on what happened",
      "takeaway": "why it matters for UPSC and the exam angle (empty for brief)",
      "facts": ["key facts worth remembering"],
      "ids": ["every item id covered by this story"]
    }
  ],
  "deprioritized": ["every other item id"]
}'''


def load_config():
    with open(CONFIG_PATH, encoding="utf-8") as f:
        cfg = json.load(f)
    cfg.setdefault("wire", {})
    cfg.setdefault("pib", {})
    cfg.setdefault("llm", {})
    cfg["sources"] = [s for s in (cfg.get("sources") or []) if isinstance(s, dict) and s.get("id")]
    return cfg


def write_json(path, obj):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=0)
    os.replace(tmp, path)


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def fmt_ist_now(dt):
    return dt.astimezone(IST).strftime("%d %b %Y, %I:%M %p").replace(" 0", " ") + " IST"


def wire_when(ts):
    try:
        return datetime.fromtimestamp(int(ts), IST).strftime("%d %b, %I:%M %p").replace(" 0", " ")
    except Exception:
        return ""


def short_err(e):
    s = re.sub(r"\s+", " ", str(e) or "").strip()
    if not s:
        return e.__class__.__name__
    return (e.__class__.__name__ + ": " + s)[:180]


def feed_label(url):
    try:
        p = urllib.parse.urlparse(url)
        host = (p.netloc or "").replace("www.", "")
        tail = [x for x in p.path.split("/") if x]
        return host + ("/" + tail[-1] if tail else "")
    except Exception:
        return url[:60]


def wire_id(link, title=""):
    """Stable id for an article: hash of the URL with tracking params removed."""
    link = (link or "").strip()
    key = link
    try:
        p = urllib.parse.urlsplit(link)
        host = (p.netloc or "").lower()
        if host.startswith("www."):
            host = host[4:]
        q = [(k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True)
             if not re.match(r"(?i)^(utm_|fbclid|gclid|mc_cid|mc_eid|ref$|source$)", k)]
        path = p.path.rstrip("/") or "/"
        key = host + path + (("?" + urllib.parse.urlencode(q)) if q else "")
    except Exception:
        key = re.sub(r"^https?://(www\.)?", "", link.lower())
    if not key:
        key = (title or "").lower()
    return hashlib.sha1(key.encode("utf-8", "ignore")).hexdigest()[:10]


def parse_any_date(s, fmts=("%d %B, %Y", "%B %d, %Y", "%b %d, %Y", "%d %b, %Y", "%d %B %Y", "%B %d %Y")):
    s = re.sub(r"\s+", " ", s or "").strip()
    if not s:
        return 0
    for f in fmts:
        try:
            dt = datetime.strptime(s, f).replace(tzinfo=IST, hour=12, minute=0, second=0, microsecond=0)
            return int(dt.timestamp())
        except Exception:
            continue
    return 0


def make_wire_item(src, title, link, desc, ts, today_str, now_ts, m=""):
    title = clean_text(title, 300)
    link = (link or "").strip()
    if not title or not link.startswith("http"):
        return None
    try:
        ts = int(ts or 0)
    except Exception:
        ts = 0
    if ts <= 946684800 or ts > now_ts + 86400 * 2:
        ts = now_ts
    sid = src.get("id", "")
    return {"i": wire_id(link, title), "d": today_str, "sid": sid, "s": src.get("name") or sid,
            "k": src.get("kind") or "news", "t": title, "u": link, "x": clean_text(desc, 300),
            "ts": ts, "m": m or ""}


def parse_feed(raw, src, today_str, now_ts):
    """Parse RSS 2.0 or Atom bytes into wire items. Keeps every entry with a title and link."""
    raw = raw.lstrip(b"\xef\xbb\xbf \t\r\n")
    try:
        root = ET.fromstring(raw)
    except Exception:
        root = ET.fromstring(re.sub(rb"&(?!amp;|lt;|gt;|quot;|apos;|#\d+;|#x[0-9a-fA-F]+;)", b"&amp;", raw))
    entries = list(root.iter("item"))
    if not entries:
        entries = [el for el in root.iter() if el.tag.split("}")[-1].lower() == "entry"]
    out = []
    for it in entries:
        title = child_text(it, ("title",))
        link = ""
        for ch in it:
            tag = ch.tag.split("}")[-1].lower()
            if tag == "link":
                href = (ch.attrib.get("href") or ch.text or "").strip()
                if href and (not link or ch.attrib.get("rel") in (None, "", "alternate")):
                    link = href
                if link and ch.attrib.get("rel") in (None, "", "alternate"):
                    break
            elif tag == "guid" and not link and (ch.text or "").strip().startswith("http"):
                link = ch.text.strip()
        if not link:
            g = child_text(it, ("guid",))
            if g.startswith("http"):
                link = g
        if "news.google.com/" in link:
            title = re.sub(r"\s+[-\u2013\u2014|]\s+(The Indian Express|Ministry of External Affairs|MEA)\s*$", "", title).strip()
        desc = child_text(it, ("description", "encoded", "summary", "content"))
        pub = parse_date(child_text(it, ("pubdate", "published", "updated", "date")))
        ts = int(pub.timestamp()) if pub else now_ts
        w = make_wire_item(src, title, link, desc, ts, today_str, now_ts)
        if w:
            out.append(w)
    return out


def fetch_rss_source(src, cfg, now_ts, today_str):
    """Read feeds. If every main feed fails, try fallback_feeds (e.g. a Google News site feed)."""
    errors, items, ok_feeds, tried, used_fallback = [], [], 0, 0, False
    timeout = int(cfg.get("timeout", 30))
    attempts = int(cfg.get("attempts", 3))
    primary = src.get("feeds") or ([src["url"]] if src.get("url") else [])
    fallbacks = src.get("fallback_feeds") or []
    for stage, feeds in (("primary", primary), ("fallback", fallbacks)):
        if not feeds:
            continue
        stage_ok = 0
        for url in feeds:
            tried += 1
            try:
                raw = http_get(url, timeout=timeout, attempts=attempts)
                got = parse_feed(raw, src, today_str, now_ts)
                if not got:
                    raise ValueError("feed had no usable items")
                ok_feeds += 1
                stage_ok += 1
                items.extend(got)
            except Exception as e:  # noqa
                errors.append(short_err(e) + " [" + feed_label(url) + "]")
        if stage_ok > 0:
            used_fallback = stage == "fallback"
            break
    if used_fallback:
        note = f"{ok_feeds}/{tried} fallback feed(s) OK - main feed blocked"
    elif tried > 1:
        note = f"{ok_feeds}/{tried} feeds OK"
    else:
        note = ""
    return {"ok": ok_feeds > 0, "items": items, "errors": errors, "note": note}


def fetch_pib_source(src, cfg, now_ts, today_str):
    """Fetch PIB with retries, read each release's IST publish time, and return PIB + wire items."""
    pcfg = cfg.get("pib") or {}
    timeout = int(pcfg.get("timeout", 30))
    attempts = int(pcfg.get("attempts", 3))
    groups, err = fetch_pib_groups(timeout=timeout, attempts=attempts, url=pcfg.get("url") or PIB_ALL_URL)
    if err:
        return {"ok": False, "items": [], "pib_items": [], "errors": [err], "note": "PIB fetch failed"}
    pitems = pib_items_from_groups(groups, today_str)
    enrich_pib(pitems, limit=int(pcfg.get("enrich_limit", 80)))
    now_day = now_ts  # epoch seconds
    items, unenriched = [], 0
    for it in pitems:
        ts = it.get("ts") or now_ts
        if it.get("ts"):
            try:
                posted_day = datetime.fromtimestamp(int(it["ts"]), IST).strftime("%Y-%m-%d")
                if posted_day <= today_str:
                    it["d"] = posted_day
                else:
                    ts = now_day
            except Exception:
                pass
        else:
            unenriched += 1
        w = make_wire_item(src, it["t"], it["u"], "", ts, today_str, now_ts, m=it.get("m", ""))
        if w:
            items.append(w)
    note = f"{len(items)} releases"
    if unenriched:
        note += f" ({unenriched} without publish time)"
    return {"ok": True, "items": items, "pib_items": pitems, "errors": [], "note": note}


def fetch_mea_source(src, cfg, now_ts, today_str):
    """MEA press releases page is script-driven. Use its own listing endpoint."""
    base = src.get("url") or "https://www.mea.gov.in/FrontEnd/FetchPublicationListingData"
    # Note: sending an empty Tags parameter makes the MEA endpoint return 'No Record Found', so omit it.
    params = {"publicationId": "0", "KeywordName": "", "SortBy": "", "page": "1",
              "PageSize": str(int(src.get("page_size", 30))), "DateRange": "", "IsInternalMEA": "false",
              "PLngId": "1"}
    api = base + ("&" if "?" in base else "?") + urllib.parse.urlencode(params)
    raw = http_get(api, timeout=int(cfg.get("timeout", 30)), attempts=int(cfg.get("attempts", 3)),
                   headers={"X-Requested-With": "XMLHttpRequest", "Referer": "https://www.mea.gov.in/press-releases.htm"}).decode("utf-8", "ignore")
    items = []
    for b in re.split(r'<div class="pressRelesastBox">', raw)[1:]:
        tm = re.search(r'<h3[^>]*class="pressTitle"[^>]*>\s*<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', b, re.S)
        if not tm:
            continue
        href = urllib.parse.urljoin("https://www.mea.gov.in/", html.unescape(tm.group(1)))
        dm = re.search(r'<span class="date">\s*([^<]+?)\s*</span>', b)
        ts = parse_any_date(dm.group(1)) if dm else 0
        pm = re.search(r'Published In:\s*([^<]+)', b)
        desc = ("Published in: " + clean_text(pm.group(1), 60)) if pm else ""
        w = make_wire_item(src, tm.group(2), href, desc, ts or now_ts, today_str, now_ts)
        if w:
            items.append(w)
    if not items:
        raise ValueError("no MEA releases parsed")
    return {"ok": True, "items": items, "errors": [], "note": f"{len(items)} releases"}


def fetch_isro_source(src, cfg, now_ts, today_str):
    """ISRO has no RSS. Its official Press page is a plain table of title and date."""
    url = src.get("url") or "https://www.isro.gov.in/Press.html"
    raw = http_get(url, timeout=int(cfg.get("timeout", 30)), attempts=int(cfg.get("attempts", 3))).decode("utf-8", "ignore")
    rows = re.findall(
        r'<td[^>]*class="title[^"]*"[^>]*>.*?<a href="([^"]+)"[^>]*>(.*?)</a>.*?</td>\s*<td[^>]*class="date[^"]*"[^>]*>(.*?)</td>',
        raw, re.S)
    items, seen = [], set()
    for href, title, datetxt in rows:
        link = urllib.parse.urljoin("https://www.isro.gov.in/", html.unescape(href))
        if link in seen:
            continue
        seen.add(link)
        ts = parse_any_date(clean_text(datetxt, 40))
        w = make_wire_item(src, title, link, "", ts or now_ts, today_str, now_ts)
        if w:
            items.append(w)
        if len(items) >= 25:
            break
    if not items:
        raise ValueError("no ISRO press releases parsed")
    return {"ok": True, "items": items, "errors": [], "note": f"{len(items)} press releases"}


def fetch_prs_source(src, cfg, now_ts, today_str):
    """PRS has no RSS. Read its current 'Articles by PRS Team' listing page."""
    url = src.get("url") or "https://prsindia.org/articles-by-prs-team"
    raw = http_get(url, timeout=int(cfg.get("timeout", 30)), attempts=int(cfg.get("attempts", 3))).decode("utf-8", "ignore")
    items, seen = [], set()
    for b in raw.split('class="views-row')[1:]:
        tm = re.search(r'<h3[^>]*>\s*<a href="(/articles-by-prs-team/[^"]+)"[^>]*>(.*?)</a>', b, re.S)
        if not tm:
            continue
        link = urllib.parse.urljoin("https://prsindia.org/", html.unescape(tm.group(1)))
        if link in seen or "/blog-author/" in link:
            continue
        seen.add(link)
        plain = re.sub(r"<[^>]+>", " ", b)
        plain = re.sub(r"\s+", " ", plain)
        dm = re.search(r"([A-Z][a-z]{2,8} \d{1,2}, \d{4})", plain)
        ts = parse_any_date(dm.group(1)) if dm else 0
        bm = re.search(r'views-field-body[^>]*>\s*<span[^>]*>(.*?)</span>', b, re.S)
        desc = clean_text(bm.group(1), 300) if bm else ""
        w = make_wire_item(src, tm.group(2), link, desc, ts or now_ts, today_str, now_ts)
        if w:
            items.append(w)
        if len(items) >= 20:
            break
    if not items:
        raise ValueError("no PRS articles parsed")
    return {"ok": True, "items": items, "errors": [], "note": f"{len(items)} articles"}


def run_source(src, cfg, now_ts, today_str):
    """Fetch one source. Any failure is caught here so other sources still update."""
    t0 = time.time()
    typ = (src.get("type") or "rss").lower()
    try:
        if typ == "rss":
            res = fetch_rss_source(src, cfg, now_ts, today_str)
        elif typ == "pib":
            res = fetch_pib_source(src, cfg, now_ts, today_str)
        elif typ == "mea":
            res = fetch_mea_source(src, cfg, now_ts, today_str)
        elif typ == "isro":
            res = fetch_isro_source(src, cfg, now_ts, today_str)
        elif typ == "prs":
            res = fetch_prs_source(src, cfg, now_ts, today_str)
        else:
            res = {"ok": False, "items": [], "errors": ["unknown source type: " + typ], "note": ""}
    except Exception as e:  # noqa
        res = {"ok": False, "items": [], "errors": [short_err(e)], "note": ""}
    if not res.get("ok") and src.get("fallback_feeds"):
        fb = fetch_rss_source({"id": src.get("id"), "name": src.get("name"), "kind": src.get("kind"),
                               "feeds": [], "fallback_feeds": src.get("fallback_feeds")}, cfg, now_ts, today_str)
        if fb.get("ok"):
            fb["errors"] = (res.get("errors") or []) + (fb.get("errors") or [])
            res = fb
    res["ms"] = int((time.time() - t0) * 1000)
    return res


def load_wire_days():
    """{day: [wire items]} for every stored wire day, newest first, each day newest first."""
    days = {}
    if os.path.isdir(WIRE_DATA):
        for fn in sorted(os.listdir(WIRE_DATA), reverse=True):
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}\.json", fn):
                continue
            raw = read_json(os.path.join(WIRE_DATA, fn), [])
            if not isinstance(raw, list):
                continue
            day = fn[:-5]
            items, seen = [], set()
            for it in raw:
                if not isinstance(it, dict) or not it.get("t") or not it.get("u") or not it.get("i"):
                    continue
                if it["i"] in seen:
                    continue
                seen.add(it["i"])
                it.setdefault("d", day)
                it.setdefault("s", it.get("sid") or "Source")
                it.setdefault("sid", "")
                it.setdefault("k", "news")
                it.setdefault("x", "")
                it.setdefault("ts", 0)
                it.setdefault("m", "")
                items.append(it)
            if items:
                items.sort(key=lambda x: (-(x.get("ts") or 0), x.get("t", "")))
                days[day] = items
    return days


def norm_title(s):
    return re.sub(r"[^a-z0-9]+", " ", html.unescape(s or "").lower()).strip()


def add_wire_items(wire_days, day_str, items):
    """Add items never stored before to today's wire file. Returns the new items.
    Same-source items with the same title count as one item (fallback feeds may repeat them)."""
    seen = {it["i"] for lst in wire_days.values() for it in lst}
    seen_titles = {(it.get("sid"), norm_title(it.get("t"))) for lst in wire_days.values() for it in lst}
    existing = wire_days.get(day_str) or []
    added = []
    for it in items:
        key = (it.get("sid"), norm_title(it.get("t")))
        if not it.get("i") or it["i"] in seen or key in seen_titles:
            continue
        seen.add(it["i"])
        seen_titles.add(key)
        it["d"] = day_str
        added.append(it)
    if added:
        merged = existing + added
        merged.sort(key=lambda x: (-(x.get("ts") or 0), x.get("t", "")))
        wire_days[day_str] = merged
        write_json(os.path.join(WIRE_DATA, day_str + ".json"), merged)
    return added


def wire_fingerprint(items):
    return hashlib.sha1(",".join(sorted(it["i"] for it in items)).encode()).hexdigest()[:16]


def curated_path(day_str):
    return os.path.join(WIRE_CURATED, day_str + ".json")


def load_all_curated():
    out = {}
    if os.path.isdir(WIRE_CURATED):
        for fn in sorted(os.listdir(WIRE_CURATED)):
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}\.json", fn):
                continue
            d = read_json(os.path.join(WIRE_CURATED, fn))
            if isinstance(d, dict) and isinstance(d.get("stories"), list) and isinstance(d.get("deprioritized"), list):
                d["date"] = fn[:-5]
                out[fn[:-5]] = d
    return out


def llm_key(lcfg):
    env = lcfg.get("api_key_env") or "LLM_API_KEY"
    return (os.environ.get(env) or os.environ.get("GEMINI_API_KEY") or "").strip()


def llm_chat(lcfg, messages):
    """One chat-completions call to any OpenAI-compatible endpoint. Retries once on busy errors."""
    base = (lcfg.get("base_url") or "").rstrip("/")
    model = lcfg.get("model") or ""
    key = llm_key(lcfg)
    if not base or not model:
        raise ValueError("llm.base_url and llm.model must be set in sources.json")
    if not key:
        raise ValueError("no API key")
    url = base + "/chat/completions"
    body = {"model": model, "messages": messages, "temperature": float(lcfg.get("temperature", 0.2)),
            "max_tokens": int(lcfg.get("max_tokens", 8192))}
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    last = None
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, data=data, method="POST", headers={
                "Authorization": "Bearer " + key, "Content-Type": "application/json",
                "Accept": "application/json", "User-Agent": UA})
            with urllib.request.urlopen(req, timeout=int(lcfg.get("timeout", 180))) as r:
                res = json.loads(r.read().decode("utf-8", "ignore"))
            ch = (res.get("choices") or [{}])[0] or {}
            msg = ch.get("message") or {}
            content = msg.get("content")
            if isinstance(content, list):
                content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
            if not content or not str(content).strip():
                raise ValueError("LLM returned an empty reply")
            return str(content)
        except urllib.error.HTTPError as e:
            detail = ""
            try:
                detail = e.read().decode("utf-8", "ignore")[:200]
            except Exception:
                pass
            last = RuntimeError(f"HTTP {e.code} {detail}".strip())
            if e.code not in (408, 409, 425, 429, 500, 502, 503, 504):
                break
        except Exception as e:  # noqa
            last = e
        if attempt == 0:
            time.sleep(3)
    raise last if last else RuntimeError("LLM request failed")


def extract_json(text):
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*", "", t, flags=re.I)
    t = re.sub(r"\s*```$", "", t)
    try:
        return json.loads(t)
    except Exception:
        pass
    start = t.find("{")
    if start == -1:
        raise ValueError("LLM reply had no JSON object")
    obj, _ = json.JSONDecoder().raw_decode(t[start:])
    return obj


def llm_user_prompt(day_str, batch, desc_chars, total):
    rows = []
    for it in batch:
        row = {"id": it["i"], "source": it.get("s", ""), "kind": it.get("k", "news"), "title": it.get("t", "")}
        if it.get("x"):
            row["summary"] = clean_text(it["x"], desc_chars)
        if it.get("m"):
            row["ministry"] = it["m"]
        row["time"] = wire_when(it.get("ts")) or "today"
        rows.append(json.dumps(row, ensure_ascii=False))
    extra = ""
    if len(batch) < total:
        extra = (f"\nOnly the newest {len(batch)} of {total} items are listed. Any id you do not see will be "
                 "put in the tray automatically; do not invent ids.\n")
    return (
        f"Date: {day_str} (IST). You get {len(batch)} items, one JSON object per line below.\n"
        "Tasks:\n"
        "1. Pick the items worth an IAS aspirant's time today. Merge items about the same event or "
        "development into ONE story even when sources differ; keep all their ids in that story. "
        "Keep unrelated items in separate stories. Do not merge items only because they share a broad subject.\n"
        "2. Put every other id (sport, celebrity, crime, routine market moves, low-signal filler, coaching ads) "
        "in deprioritized.\n"
        "3. Every id must appear exactly once: in one story's ids, or in deprioritized. Never invent or drop ids.\n"
        "4. Scale depth to importance:\n"
        "   - major: big policy, bill, judgment, budget, economy, security or international development. "
        "Give a clear takeaway and 3 to 6 short key facts.\n"
        "   - standard: useful current-affairs development. Give a brief takeaway and up to 3 key facts.\n"
        "   - brief: minor factual update. One-sentence summary, empty takeaway, empty facts.\n"
        "5. topic is a natural syllabus area; tags are 2 to 4 short tags. Write in simple, factual English.\n"
        "Return JSON in exactly this shape:\n" + LLM_SCHEMA + "\n" + extra + "\nItems:\n" + "\n".join(rows)
    )


def normalize_llm_curation(day_str, items, data, model, sent):
    """Accept only valid ids and fixed fields from the LLM. Every item lands in a story or the tray."""
    by_id = {it["i"]: it for it in items}
    used = set()
    stories = []
    for raw in data.get("stories") or []:
        if not isinstance(raw, dict):
            continue
        ids = []
        for x in raw.get("ids") or []:
            x = str(x)
            if x in by_id and x not in used and x not in ids:
                ids.append(x)
        if not ids:
            continue
        used.update(ids)
        rep = by_id[ids[0]]
        imp = str(raw.get("importance") or "standard").strip().lower()
        if imp not in ("major", "standard", "brief"):
            imp = "standard"
        facts = []
        for f in raw.get("facts") or []:
            if isinstance(f, (str, int, float)):
                f = clean_text(str(f), 200)
                if f:
                    facts.append(f)
            if len(facts) >= 6:
                break
        if imp == "brief":
            facts = []
        tags = []
        for t in raw.get("tags") or []:
            t = clean_text(str(t), 36)
            if t and t not in tags:
                tags.append(t)
            if len(tags) >= 5:
                break
        topic = clean_text(str(raw.get("topic") or ""), 50) or "Current affairs"
        title = clean_text(str(raw.get("title") or ""), 180) or rep["t"]
        summary = clean_text(str(raw.get("summary") or ""), 480) or rep.get("x", "")
        takeaway = "" if imp == "brief" else clean_text(str(raw.get("takeaway") or ""), 380)
        stories.append({"title": title, "topic": topic, "tags": tags, "importance": imp,
                        "summary": summary, "takeaway": takeaway, "facts": facts, "ids": ids})
    rank = {"major": 0, "standard": 1, "brief": 2}
    stories.sort(key=lambda s: (rank.get(s["importance"], 1), -max(by_id[i].get("ts") or 0 for i in s["ids"])))
    dep, seen = [], set()
    for x in data.get("deprioritized") or []:
        x = str(x)
        if x in by_id and x not in used and x not in seen:
            seen.add(x)
            dep.append(x)
    for it in items:
        if it["i"] not in used and it["i"] not in seen:
            seen.add(it["i"])
            dep.append(it["i"])
    return {"date": day_str, "mode": "llm", "model": model,
            "generated_at": datetime.now(IST).isoformat(timespec="seconds"),
            "fingerprint": wire_fingerprint(items), "count": len(items), "sent": sent,
            "note": "", "stories": stories, "deprioritized": dep}


def fallback_curated(day_str, items, note):
    ordered = sorted(items, key=lambda x: -(x.get("ts") or 0))
    return {"date": day_str, "mode": "fallback", "model": "",
            "generated_at": datetime.now(IST).isoformat(timespec="seconds"),
            "fingerprint": wire_fingerprint(items), "count": len(items), "sent": 0,
            "note": note, "stories": [], "deprioritized": [it["i"] for it in ordered]}


def curate_day_with_llm(day_str, items, lcfg):
    cap = max(20, int(lcfg.get("max_items_per_call", 280)))
    desc_chars = max(80, int(lcfg.get("desc_chars", 220)))
    batch = sorted(items, key=lambda x: -(x.get("ts") or 0))[:cap]
    prompt = llm_user_prompt(day_str, batch, desc_chars, len(items))
    text = llm_chat(lcfg, [{"role": "system", "content": LLM_SYSTEM}, {"role": "user", "content": prompt}])
    data = extract_json(text)
    if not isinstance(data, dict):
        raise ValueError("LLM reply was not a JSON object")
    return normalize_llm_curation(day_str, items, data, lcfg.get("model") or "", len(batch))


def curate_days(cfg, wire_days, today_str, now_ist, prev_sync):
    """Run AI curation for today and any stored day that still needs it. Always leaves a usable file."""
    lcfg = cfg.get("llm") or {}
    enabled = bool(lcfg.get("enabled", True))
    key = bool(llm_key(lcfg))
    prev_llm = (prev_sync or {}).get("llm") or {}
    info = {"enabled": enabled, "configured": key, "ok": False, "model": lcfg.get("model", ""),
            "base_url": lcfg.get("base_url", ""), "note": "", "errors": [], "days": [],
            "last_ok_ist": prev_llm.get("last_ok_ist", "")}
    curated = load_all_curated()
    max_calls = max(0, int(lcfg.get("max_calls_per_run", 2)))
    calls = success = 0
    changed = set()
    for day in sorted(wire_days, reverse=True):
        items = wire_days[day]
        if not items:
            continue
        cur = curated.get(day)
        fp = wire_fingerprint(items)
        if cur and cur.get("mode") == "llm" and cur.get("fingerprint") == fp:
            continue
        if not enabled or not key or calls >= max_calls:
            if not cur or cur.get("mode") != "llm":
                if not cur or cur.get("fingerprint") != fp or cur.get("mode") != "fallback":
                    if not key and enabled:
                        note = "AI curation is off because no API key was found. Set LLM_API_KEY (see README) to turn on Smart Exam View."
                    elif not enabled:
                        note = "AI curation is turned off in sources.json. Every item is in Full Wire and in the tray."
                    else:
                        note = "AI curation has not reached this day yet. Every item is in Full Wire and in the tray."
                    curated[day] = fallback_curated(day, items, note)
                    write_json(curated_path(day), curated[day])
                    changed.add(day)
            continue
        calls += 1
        try:
            new = curate_day_with_llm(day, items, lcfg)
            curated[day] = new
            write_json(curated_path(day), new)
            success += 1
            changed.add(day)
            info["days"].append(day)
            print(f"  AI curation {day}: {len(new['stories'])} stories, {len(new['deprioritized'])} in tray ({len(items)} items)")
        except Exception as e:  # noqa
            err = short_err(e)
            info["errors"].append(f"{day}: {err}")
            print(f"  ! AI curation {day}: {err}", file=sys.stderr)
            if cur and cur.get("mode") == "llm":
                covered = {i for s in cur.get("stories", []) for i in s.get("ids", [])}
                dep = list(cur.get("deprioritized") or [])
                for it in items:
                    if it["i"] not in covered and it["i"] not in dep:
                        dep.append(it["i"])
                cur = dict(cur, deprioritized=dep, fingerprint=fp, count=len(items),
                           note="New items arrived after the last AI pass; they are in the tray and Full Wire.")
                curated[day] = cur
                write_json(curated_path(day), cur)
                changed.add(day)
            else:
                curated[day] = fallback_curated(day, items, "AI curation failed this run. Every item is in Full Wire and in the tray.")
                write_json(curated_path(day), curated[day])
                changed.add(day)
    if enabled and key:
        info["ok"] = not info["errors"]
        if info["ok"]:
            info["last_ok_ist"] = fmt_ist_now(now_ist)
            info["note"] = (f"Curated {success} day(s): " + ", ".join(info["days"])) if success else "AI curation is up to date."
        else:
            info["note"] = info["errors"][0] if info["errors"] else ""
    elif enabled and not key:
        info["note"] = "No API key found. Add LLM_API_KEY (or GEMINI_API_KEY) to turn on Smart Exam View."
    else:
        info["note"] = "AI curation is off in sources.json."
    return curated, info, changed


def load_sync_status():
    d = read_json(SYNC_STATUS, {})
    return d if isinstance(d, dict) else {}


def build_sync_status(cfg, rows, llm_info, pib_days, curated, wire_days, today_str, now_ist, prev_status):
    prev_rows = {r.get("id"): r for r in ((prev_status or {}).get("sources") or []) if isinstance(r, dict)}
    out_rows = []
    for r in rows:
        sid = r["id"]
        prev = prev_rows.get(sid, {})
        if r.get("off"):
            out_rows.append({"id": sid, "name": r["name"], "state": "OFF", "ok": None, "fetched": 0, "new": 0,
                             "errors": [], "note": "off in sources.json", "ms": 0,
                             "last_ok_ist": prev.get("last_ok_ist", ""), "kind": r.get("kind", "")})
            continue
        ok = bool(r.get("ok"))
        errs = [e for e in (r.get("errors") or []) if e]
        state = "FAILED" if not ok else ("PARTIAL" if errs else "OK")
        out_rows.append({"id": sid, "name": r["name"], "state": state, "ok": ok,
                         "fetched": int(r.get("fetched", 0)), "new": int(r.get("new", 0)),
                         "errors": errs[:4], "note": r.get("note", ""), "ms": int(r.get("ms", 0)),
                         "last_ok_ist": fmt_ist_now(now_ist) if ok else prev.get("last_ok_ist", ""),
                         "kind": r.get("kind", "")})
    enabled_rows = [r for r in out_rows if r["state"] != "OFF"]
    ok_rows = [r for r in enabled_rows if r["ok"]]
    bad = [r for r in enabled_rows if (not r["ok"]) or r["state"] == "PARTIAL"]
    pib_on = any(r["id"] == "pib" and r["state"] != "OFF" for r in out_rows)
    pib_today = bool(pib_days.get(today_str))
    latest_pib = today_str if pib_today else (max(pib_days) if pib_days else "")
    pib_info = {"enabled": pib_on, "today": pib_today, "day": latest_pib,
                "count": len(pib_days.get(latest_pib, [])) if latest_pib else 0,
                "last_ok_ist": next((r["last_ok_ist"] for r in out_rows if r["id"] == "pib"), "")}
    today_cur = curated.get(today_str) or {}
    llm_out = dict(llm_info or {})
    llm_out["mode"] = today_cur.get("mode", "fallback")
    llm_out["stories_today"] = len(today_cur.get("stories") or [])
    warn = bool(bad) or (pib_on and not pib_today)
    if llm_out.get("enabled") and llm_out.get("configured") and llm_out.get("errors"):
        warn = True
    return {
        "updated_ist": fmt_ist_now(now_ist),
        "updated_iso": now_ist.isoformat(timespec="seconds"),
        "day": today_str,
        "overall": "warn" if warn else "ok",
        "sources_ok": len(ok_rows),
        "sources_total": len(enabled_rows),
        "sources": out_rows,
        "pib": pib_info,
        "llm": llm_out,
        "wire_items_today": len(wire_days.get(today_str) or []),
    }


SYNC_JS = r"""(function(){
  var btn=document.getElementById('sync-now');
  if(!btn) return;
  var endpoint=btn.getAttribute('data-endpoint')||'';
  var issue=btn.getAttribute('data-issue')||'';
  var statusUrl=btn.getAttribute('data-status')||'sync/status.json';
  var msg=document.getElementById('sync-msg');
  var current=btn.getAttribute('data-updated')||'';
  var timer=null, deadline=0, busy=false, autoShown=false;
  function setMsg(t){ if(msg) msg.textContent=t||''; }
  function loadStatus(cb){
    fetch(statusUrl+'?t='+Date.now(),{cache:'no-store'})
      .then(function(r){ return r.ok?r.json():null; })
      .then(function(j){ if(j&&j.updated_iso) cb(j); })
      .catch(function(){});
  }
  function stop(text){
    if(timer){ clearInterval(timer); timer=null; }
    busy=false; btn.disabled=false; btn.textContent='Sync now';
    if(text) setMsg(text);
  }
  function poll(){
    if(Date.now()>deadline){
      stop('This is taking longer than usual. Refresh the page in a few minutes.');
      return;
    }
    loadStatus(function(j){
      if(j.updated_iso!==current){
        setMsg('New edition ready. Reloading…'); stop('');
        setTimeout(function(){ location.reload(); },900);
      }
    });
  }
  btn.addEventListener('click',function(){
    if(busy) return;
    busy=true; autoShown=false; btn.disabled=true; btn.textContent='Syncing…'; setMsg('');
    deadline=Date.now()+600000;
    if(endpoint){
      setMsg('Starting sync…');
      fetch(endpoint,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'sync'})})
        .then(function(r){ return r.json().catch(function(){return {};}).then(function(j){ return {ok:r.ok,j:j}; }); })
        .then(function(res){
          if(!res.ok||res.j.ok===false){
            stop('Sync could not start. '+((res.j&&res.j.error)||'Please try again in a minute.'));
            return;
          }
          setMsg('Sync started. New items usually arrive in 2–4 minutes…');
          timer=setInterval(poll,10000);
        })
        .catch(function(){ stop('Sync could not start. Check your connection and try again.'); });
    } else if(issue){
      window.open(issue,'_blank','noopener');
      setMsg('GitHub opened in a new tab. Click “Submit new issue” there to start the sync.');
      timer=setInterval(poll,10000);
    } else {
      stop('Sync button is not set up yet. See README.');
    }
  });
  setInterval(function(){
    if(busy||autoShown||document.hidden) return;
    loadStatus(function(j){
      if(busy||autoShown||j.updated_iso===current||!msg) return;
      autoShown=true;
      msg.textContent='New edition is ready. ';
      var a=document.createElement('a');
      a.href='#'; a.textContent='Refresh';
      a.addEventListener('click',function(e){ e.preventDefault(); location.reload(); });
      msg.appendChild(a);
    });
  },180000);
})()"""


def sync_widget(status, status_url="sync/status.json"):
    """Small header chip with per-source details, plus a "Sync now" button."""
    if not status:
        return ""
    ok_all = status.get("overall") == "ok"
    llm = status.get("llm") or {}
    pib = status.get("pib") or {}
    if llm.get("enabled") and llm.get("configured") and llm.get("ok"):
        ai_txt = "AI on"
    else:
        ai_txt = "AI off"
    summary = (f"Synced {status.get('updated_ist', '')} · {status.get('sources_ok', 0)}/{status.get('sources_total', 0)} "
               f"sources OK · {ai_txt}")
    rows_html = []
    for r in status.get("sources") or []:
        state = r.get("state", "")
        cls = {"OK": "st-ok", "PARTIAL": "st-warn", "FAILED": "st-fail", "OFF": "st-off"}.get(state, "")
        note = r.get("note") or ""
        if r.get("id") == "pib" and state != "OFF":
            if pib.get("today"):
                note = "today: " + str(pib.get("count", 0)) + " releases" + ((" · " + note) if note else "")
            else:
                note = "no PIB releases stored for today yet; latest " + day_pretty(pib.get("day") or "") + ((" · " + note) if note else "")
        if r.get("errors"):
            note = (note + " · " if note else "") + "; ".join(r["errors"])
        fet = "" if state == "OFF" else str(r.get("fetched", 0))
        new = "" if state == "OFF" else str(r.get("new", 0))
        rows_html.append(
            "<tr><td><b>" + esc(r.get("name", r.get("id", ""))) + "</b></td>"
            f"<td class='{cls}'>{esc(state)}</td><td>{esc(fet)}</td><td>{esc(new)}</td>"
            f"<td>{esc(r.get('last_ok_ist', '') or '—')}</td><td class='err'>{esc(note)}</td></tr>")
    if llm.get("enabled"):
        if llm.get("configured") and llm.get("ok"):
            ai_line = f"<b>AI curation:</b> on ({esc(llm.get('model', ''))}) · {llm.get('stories_today', 0)} Smart stories today"
            if llm.get("days"):
                ai_line += " · updated " + esc(", ".join(llm.get("days") or []))
        elif llm.get("configured"):
            ai_line = "<b>AI curation:</b> error this run — " + esc(llm.get("note") or "; ".join(llm.get("errors") or []) or "unknown error")
        else:
            ai_line = "<b>AI curation:</b> off — no API key found. Add LLM_API_KEY to turn on Smart Exam View (see README)."
    else:
        ai_line = "<b>AI curation:</b> off in sources.json. Full Wire still has every item."
    pib_line = ""
    if pib.get("enabled"):
        if pib.get("today"):
            pib_line = f"<b>PIB freshness:</b> {pib.get('count', 0)} releases stored for today ({esc(day_pretty(pib.get('day') or ''))})."
        else:
            pib_line = f"<b>PIB freshness:</b> no releases stored for today yet. Latest stored day: {esc(day_pretty(pib.get('day') or '') or 'none')}."
    details = (
        f"<details class='sync'><summary><span class='dot{'' if ok_all else ' warn'}'></span>{esc(summary)}</summary>"
        "<div class='sync-panel'>"
        f"<div class='sync-line'><b>Last sync:</b> {esc(status.get('updated_ist', ''))} · <b>Raw items in today's wire:</b> {status.get('wire_items_today', 0)}</div>"
        f"<div class='sync-line'>{ai_line}</div>"
        + (f"<div class='sync-line'>{pib_line}</div>" if pib_line else "") +
        "<div class='sync-wrap'><table><thead><tr><th>Source</th><th>Status</th><th>Fetched</th><th>New</th>"
        "<th>Last OK (IST)</th><th>Note</th></tr></thead><tbody>" + "".join(rows_html) + "</tbody></table></div>"
        "<div class='sync-note'>Fetched = items returned by this run. New = items added to the wire today. "
        "No fetched item is deleted: older items stay in the archive and in Full Wire for their day.</div>"
        "</div></details>"
    )
    sn = {}
    try:
        sn = load_config().get("sync_now") or {}
    except Exception:  # noqa
        sn = {}
    btn = ""
    if sn.get("enabled", True):
        btn = (
            f"<button type='button' id='sync-now' class='sync-now' data-endpoint='{esc(sn.get('endpoint') or '')}' "
            f"data-issue='{esc(sn.get('issue_url') or '')}' data-status='{esc(status_url)}' "
            f"data-updated='{esc(status.get('updated_iso') or '')}'>Sync now</button>"
            "<span class='sync-msg' id='sync-msg' role='status' aria-live='polite'></span>"
        )
    return f"<div class='sync-row'>{details}{btn}</div>" + (f"<script>{SYNC_JS}</script>" if btn else "")


def build_wire_payload(day_str, wire_days, curated, cfg, today_str, root_page):
    """Data block for one day's reader page: the day's raw items plus the day's Smart view."""
    wcfg = cfg.get("wire") or {}
    items = wire_days.get(day_str) or []
    cur = curated.get(day_str)
    if not cur:
        cur = fallback_curated(day_str, items, "No AI curation for this day yet. Every item is in Full Wire and in the tray.")
    cur = dict(cur)
    story_topic, covered = {}, set()
    for s in cur.get("stories") or []:
        for iid in s.get("ids") or []:
            story_topic.setdefault(iid, s.get("topic") or "")
            covered.add(iid)
    ids_now = {it["i"] for it in items}
    dep = [x for x in cur.get("deprioritized") or [] if x in ids_now and x not in covered]
    seen = set(dep)
    missing = [it["i"] for it in items if it["i"] not in covered and it["i"] not in seen]
    if missing:
        dep.extend(missing)
    cur["deprioritized"] = dep
    cur.setdefault("mode", "fallback")
    if cur.get("mode") == "llm" and missing:
        cur["note"] = "Some new items arrived after the last AI pass; they are in the tray below and in Full Wire."
    out_items = []
    for it in items:
        out_items.append({"i": it["i"], "d": it["d"], "sid": it.get("sid", ""), "s": it.get("s", ""),
                          "k": it.get("k", ""), "t": it["t"], "u": it["u"], "x": clean_text(it.get("x", ""), 220),
                          "ts": it.get("ts", 0), "m": it.get("m", ""), "w": wire_when(it.get("ts", 0)),
                          "topic": story_topic.get(it["i"], "")})
    nav_days = sorted([d for d in wire_days if wire_days[d]], reverse=True)
    if day_str not in nav_days:
        nav_days.insert(0, day_str)
    nav_days = nav_days[: max(1, int(wcfg.get("nav_days", 60)))]
    days = []
    for d in nav_days:
        if root_page:
            url = "index.html" if d == today_str else "archive/" + d + ".html"
        else:
            url = "../index.html" if d == today_str else d + ".html"
        days.append([("Today · " if d == today_str else "") + day_pretty(d), url, d])
    return {"day": day_str, "today": today_str, "cur": cur, "items": out_items, "days": days}


CSS = """
:root{--ink:#1a1a1a;--muted:#6b6b6b;--line:#e6e2da;--paper:#fcfbf8;--accent:#a4261f}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--paper);color:var(--ink);font:17px/1.55 Georgia,'Times New Roman',serif}
.wrap{max-width:992px;margin:0 auto;padding:28px 20px 60px}
.layout{display:grid;grid-template-columns:minmax(0,1fr) 224px;gap:28px;align-items:start}
.main{min-width:0;max-width:700px}
.side{position:sticky;top:12px;font-family:-apple-system,'Segoe UI',Arial,sans-serif}
.side-links{font-size:12px;line-height:1.9;margin-top:10px}
.side-links a{color:var(--accent);text-decoration:none;display:block}
.side-links a:hover{text-decoration:underline}
.cal{border:1px solid var(--line);border-radius:10px;padding:10px 10px 8px;background:#fff}
.cal-head{display:flex;align-items:center;justify-content:space-between;margin-bottom:6px}
.cal-title{font-weight:700;font-size:13px}
.cal button{font:600 14px/1 inherit;color:var(--muted);background:#fff;border:1px solid #d8d3c8;border-radius:6px;width:26px;height:26px;cursor:pointer;padding:0}
.cal button:hover{border-color:var(--accent);color:var(--accent)}
.cal-wd,.cal-grid{display:grid;grid-template-columns:repeat(7,1fr);gap:2px;text-align:center}
.cal-wd span{font-size:10px;color:var(--muted);text-transform:uppercase;padding:2px 0}
.cal-day{position:relative;display:flex;align-items:center;justify-content:center;height:27px;border-radius:6px;color:#a6a299;font-size:12px;text-decoration:none}
.cal-has{background:#fbeae8;color:var(--accent);font-weight:700}
.cal-has:hover{background:var(--accent);color:#fff}
.cal-has i{position:absolute;top:1px;right:2px;font-style:normal;font-size:8px;font-weight:600;line-height:1;opacity:.85}
.cal-today{outline:1px solid var(--accent)}
.cal-note{font-size:11px;line-height:1.4;color:var(--muted);margin-top:6px}
.tlist{list-style:none;padding:0;margin:10px 0 0;font-family:-apple-system,'Segoe UI',Arial,sans-serif}
.tlist li{border-bottom:1px solid var(--line);padding:9px 0}
.tlist a{color:var(--ink);text-decoration:none;font-size:16px;line-height:1.35}
.tlist a:hover{color:var(--accent)}
.tlist .tg{display:inline-block;font:600 10px/1 inherit;letter-spacing:.06em;text-transform:uppercase;color:var(--accent);margin-right:8px}
.insights,.quizbox{font-family:-apple-system,'Segoe UI',Arial,sans-serif}
.topic{border-bottom:1px solid var(--line);padding:18px 0}
.topic .tg{font:600 10px/1.3 inherit;letter-spacing:.08em;text-transform:uppercase;color:var(--accent);margin-bottom:5px}
.topic h3{margin:0 0 4px;font-family:Georgia,'Times New Roman',serif;font-size:21px;line-height:1.3}
.topic.read h3{color:#9a968e}
.topic .tmeta{font:12px/1.5 inherit;color:var(--muted)}
.topic .tmeta a{color:var(--accent);text-decoration:none}
.topic .tbody{font-family:Georgia,'Times New Roman',serif;font-size:16px;line-height:1.6;color:#2b2925;margin-top:8px}
.topic .tbody p{margin:8px 0}
.topic .tbody ul,.topic .tbody ol{margin:8px 0;padding-left:22px}
.topic .tbody li{margin:4px 0}
.topic .tbody img{max-width:100%;height:auto;border-radius:6px}
.topic .tbody figure{margin:10px 0}
.topic .tbody figcaption{font:12px/1.4 -apple-system,'Segoe UI',Arial,sans-serif;color:var(--muted);margin-top:3px}
.topic .tbody table{width:100%;border-collapse:collapse;font-size:14px;margin:10px 0;display:block;overflow-x:auto}
.topic .tbody th,.topic .tbody td{border:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
.topic .tbody a{color:var(--accent)}
.row-actions{display:flex;align-items:center;gap:14px;flex-wrap:wrap;margin-top:10px;font:12px/1.4 inherit}
.row-actions a{color:var(--accent);text-decoration:none}
.row-actions button{font:600 12px/1 inherit;color:#444;background:#fff;border:1px solid #d8d3c8;border-radius:7px;padding:7px 9px;cursor:pointer}
.row-actions button:hover{border-color:var(--accent);color:var(--accent)}
.topic.read .row-actions button{background:#f3f1ec}
.q{border-bottom:1px solid var(--line);padding:16px 0}
.qnum{font:600 10px/1.3 inherit;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin-bottom:6px}
.qtext{font-family:Georgia,serif;font-size:17px;line-height:1.5}
.qtext p,.qpart p,.qprompt p{margin:4px 0}
.qpart{font-family:Georgia,serif;font-size:16px;line-height:1.5;color:#3d3a35;padding-left:12px;border-left:2px solid var(--line);margin:6px 0}
.qprompt{font-family:Georgia,serif;font-size:16px;line-height:1.5;margin:6px 0 2px}
.opts{display:flex;flex-direction:column;gap:6px;margin-top:8px}
.opt{display:flex;gap:9px;align-items:flex-start;border:1px solid #e2ded6;border-radius:8px;padding:9px 10px;cursor:pointer;font-size:15px;line-height:1.45;background:#fff}
.opt:hover{border-color:#c9c3b8}
.opt input{margin:3px 0 0;flex:0 0 auto}
.opt .ltr{font-weight:700;color:var(--muted);flex:0 0 auto}
.opt .otxt p{margin:0}
.opt.picked{border-color:#8b877f}
.opt.correct{border-color:#2e7d32;background:#eef7ee}
.opt.correct .ltr{color:#2e7d32}
.opt.wrong{border-color:#b3261e;background:#fbeeee}
.opt.wrong .ltr{color:#b3261e}
.qa{display:flex;align-items:center;gap:12px;margin-top:9px}
.qa button{font:600 12px/1 inherit;color:#444;background:#fff;border:1px solid #d8d3c8;border-radius:7px;padding:7px 9px;cursor:pointer}
.qa button:hover{border-color:var(--accent);color:var(--accent)}
.qres{font-size:12px;color:var(--muted)}
.q .expl{margin-top:10px;padding:10px 12px;background:#f6f3ed;border-radius:8px;font-size:15px;line-height:1.55;font-family:-apple-system,'Segoe UI',Arial,sans-serif}
.q .expl .ansline{font-weight:700;color:var(--accent);margin-bottom:4px}
.q .expl ul{margin:6px 0;padding-left:20px}
.q .expl p{margin:6px 0}
.q .expl img{max-width:100%;height:auto}
.qres-box{border:1px solid var(--line);border-radius:10px;padding:14px;margin:16px 0;background:#fff}
.qres-big{font:700 30px/1.1 inherit;color:var(--accent)}
.qres-big small{font-size:14px;color:var(--muted);font-weight:400}
.qres-sub{font-size:13px;color:#444;margin-top:4px}
.qres-msg{font-size:14px;margin-top:6px}
.qres-box button{margin-top:10px;font:600 13px/1 inherit;color:#fff;background:var(--accent);border:0;border-radius:8px;padding:9px 12px;cursor:pointer}
.quizbar{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-top:14px}
.quizbar .timer{font:700 18px/1 inherit;font-variant-numeric:tabular-nums;color:var(--ink);background:#fff;border:1px solid #d8d3c8;border-radius:8px;padding:7px 10px}
.quizbar .timer.low{color:var(--accent);border-color:var(--accent)}
.quizbar button[type=submit],.quizbar .submit{font:600 13px/1 inherit;color:#fff;background:var(--accent);border:0;border-radius:8px;padding:10px 14px;cursor:pointer}
.quizbar .submit:disabled{opacity:.55;cursor:default}
.qhist{list-style:none;padding:0;margin:8px 0 0}
.qhist li{border-bottom:1px solid var(--line)}
.qhist a{display:flex;justify-content:space-between;gap:10px;padding:10px 0;color:var(--ink);text-decoration:none;font-size:14px}
.qhist a:hover{color:var(--accent)}
.qhist span{color:var(--muted)}
header{border-bottom:2px solid var(--ink);padding-bottom:14px}
.kicker{font:600 12px/1 -apple-system,'Segoe UI',Arial,sans-serif;letter-spacing:.14em;text-transform:uppercase;color:var(--accent);margin-bottom:8px}
h1{font-size:30px;line-height:1.15;margin:0 0 8px;font-weight:700}
.date{font:14px/1.4 -apple-system,'Segoe UI',Arial,sans-serif;color:var(--muted)}
nav{font:13px/1 -apple-system,'Segoe UI',Arial,sans-serif;margin:12px 0 0}
nav a{color:var(--muted);text-decoration:none;margin-right:16px}
nav a:hover{color:var(--ink)}
.notice{font:14px/1.5 -apple-system,'Segoe UI',Arial,sans-serif;color:var(--muted);padding:14px 0 0}
h2{font:700 12px/1 -apple-system,'Segoe UI',Arial,sans-serif;letter-spacing:.12em;text-transform:uppercase;color:var(--muted);margin:34px 0 4px;padding-bottom:8px;border-bottom:1px solid var(--line);scroll-margin-top:16px}
h2.must{color:var(--accent);border-bottom-color:var(--accent)}
h2 span{font-weight:400}
h3.sub{font:700 11px/1.3 -apple-system,'Segoe UI',Arial,sans-serif;letter-spacing:.08em;text-transform:uppercase;color:#444;margin:22px 0 0}
.note{font:13px/1.5 -apple-system,'Segoe UI',Arial,sans-serif;color:var(--muted);margin:8px 0 0}
article{padding:16px 0;border-bottom:1px solid var(--line)}
.tag{font:600 11px/1 -apple-system,'Segoe UI',Arial,sans-serif;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin-bottom:6px}
article a.title{color:var(--ink);text-decoration:none;font-size:19px;line-height:1.3;font-weight:700}
article a.title:hover{color:var(--accent)}
article p{margin:6px 0 0;color:#3d3a35;font-size:16px;line-height:1.55}
.meta{font:12px/1.4 -apple-system,'Segoe UI',Arial,sans-serif;color:var(--muted);margin-top:8px}
.meta .src{font-weight:600;color:#444;text-transform:uppercase;letter-spacing:.04em}
.meta a{color:var(--accent);text-decoration:none;margin-left:10px}
.cover{font:12px/1.5 -apple-system,'Segoe UI',Arial,sans-serif;margin-top:5px;color:#555}
.cover .also{font-weight:600}
.cover .prep{color:var(--accent);margin-left:6px}
footer{margin-top:44px;font:13px/1.6 -apple-system,'Segoe UI',Arial,sans-serif;color:var(--muted);border-top:1px solid var(--line);padding-top:16px}
ul.archive{list-style:none;padding:0;margin:24px 0 0;font-family:-apple-system,'Segoe UI',Arial,sans-serif}
ul.archive li{border-bottom:1px solid var(--line)}
ul.archive a{display:flex;justify-content:space-between;padding:13px 0;color:var(--ink);text-decoration:none;font-size:16px}
ul.archive a:hover{color:var(--accent)}
ul.archive span{color:var(--muted);font-size:13px}
.pib-note{font:13px/1.5 -apple-system,'Segoe UI',Arial,sans-serif;color:var(--muted);margin:8px 0 2px}
.pib-note a{color:var(--accent);text-decoration:none;margin-left:4px}
.pib,.news{font-family:-apple-system,'Segoe UI',Arial,sans-serif}
.bar{position:sticky;top:0;z-index:5;background:var(--paper);padding:10px 0 8px;border-bottom:1px solid var(--line);margin-top:14px}
.bar .row{display:flex;gap:8px;flex-wrap:wrap}
.bar input[type=search]{flex:1 1 200px;min-width:0;font:15px/1.4 inherit;color:var(--ink);background:#fff;border:1px solid #d8d3c8;border-radius:8px;padding:8px 10px;outline:none;-webkit-appearance:none}
.bar input[type=search]:focus{border-color:var(--accent);box-shadow:0 0 0 2px rgba(164,38,31,.12)}
.bar select{font:14px/1.4 inherit;color:var(--ink);background:#fff;border:1px solid #d8d3c8;border-radius:8px;padding:8px;max-width:100%}
.bar button{font:600 13px/1 -apple-system,'Segoe UI',Arial,sans-serif;color:#444;background:#fff;border:1px solid #d8d3c8;border-radius:8px;padding:9px 11px;cursor:pointer}
.bar button:hover{border-color:var(--accent);color:var(--accent)}
.bar button.on{background:var(--accent);border-color:var(--accent);color:#fff}
.bar-status{font:13px/1.4 inherit;color:var(--muted);margin-top:7px}
.pib details{border-bottom:1px solid var(--line)}
.pib details>summary{list-style:none;cursor:pointer;display:flex;justify-content:space-between;align-items:center;gap:8px;font:700 11px/1.3 inherit;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);padding:13px 0 10px;user-select:none}
.pib details>summary::-webkit-details-marker{display:none}
.pib details>summary:hover{color:var(--accent)}
.pib details>summary .chev{display:inline-block;width:13px;transition:transform .15s;color:var(--accent)}
.pib details[open]>summary .chev{transform:rotate(90deg)}
.pib details>summary .cnt{font-weight:600;letter-spacing:0;color:var(--muted);font-size:12px}
.pib ul{list-style:none;margin:0;padding:0 0 6px}
.pib li{border-top:1px solid var(--line)}
.pib li a{display:block;padding:9px 0;color:var(--ink);text-decoration:none;font-size:16px;line-height:1.4}
.pib li a:hover{color:var(--accent)}
.pib li.read a{color:#9a968e}
.pib li.read a:hover{color:var(--accent)}
.pib .min{display:block;font:600 10px/1.3 inherit;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);margin-bottom:3px}
.empty{font:14px/1.5 -apple-system,'Segoe UI',Arial,sans-serif;color:var(--muted);padding:18px 0}
mark{background:#fde9a8;color:inherit;padding:0 1px;border-radius:2px}
@media(max-width:880px){.layout{display:flex;flex-direction:column;align-items:stretch;gap:10px}.side{order:-1;position:static;width:auto}.main{max-width:none;width:auto;align-self:stretch}}
@media(max-width:520px){h1{font-size:25px}article a.title{font-size:18px}body{font-size:16px}}
"""

WIRE_CSS = """
[hidden]{display:none!important}
.sync{position:relative;font:12px/1.4 -apple-system,'Segoe UI',Arial,sans-serif;margin-top:8px;color:var(--muted);font-family:-apple-system,'Segoe UI',Arial,sans-serif}
.sync>summary{list-style:none;cursor:pointer;display:inline-flex;align-items:center;gap:6px;padding:3px 9px;border:1px solid var(--line);border-radius:999px;background:#fff;color:#555;user-select:none;max-width:100%}
.sync>summary::-webkit-details-marker{display:none}
.sync>summary:hover{border-color:var(--accent);color:var(--ink)}
.sync-row{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin-top:8px}
.sync-row .sync{margin-top:0}
.sync-now{font:600 12px/1 -apple-system,'Segoe UI',Arial,sans-serif;color:#fff;background:var(--accent);border:1px solid var(--accent);border-radius:999px;padding:7px 13px;cursor:pointer}
.sync-now:hover{filter:brightness(1.1)}
.sync-now:disabled{opacity:.65;cursor:default}
.sync-msg{font:12px/1.4 -apple-system,'Segoe UI',Arial,sans-serif;color:var(--muted)}
.sync-msg a{color:var(--accent);font-weight:600}
.sync .dot{width:7px;height:7px;border-radius:50%;background:#2e7d32;flex:0 0 auto}
.sync .dot.warn{background:#c77700}
.sync-panel{position:absolute;left:0;top:calc(100% + 6px);z-index:40;width:min(720px,88vw);background:#fff;border:1px solid var(--line);border-radius:10px;box-shadow:0 10px 30px rgba(0,0,0,.14);padding:12px 14px;color:var(--ink);font-size:12px;line-height:1.45}
.sync-line{margin-bottom:7px}
.sync-wrap{overflow-x:auto}
.sync-panel table{width:100%;border-collapse:collapse;font-size:11.5px}
.sync-panel th,.sync-panel td{text-align:left;border-top:1px solid var(--line);padding:5px 6px;vertical-align:top}
.sync-panel th{font-size:10px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);font-weight:600;border-top:0;white-space:nowrap}
.sync-panel td.st-ok{color:#2e7d32;font-weight:600}
.sync-panel td.st-warn{color:#b26a00;font-weight:600}
.sync-panel td.st-fail{color:#b3261e;font-weight:600}
.sync-panel td.st-off{color:#9a968e}
.sync-panel .err{color:#8a2a22;min-width:140px}
.sync-note{margin-top:8px;color:var(--muted);font-size:11px}
.reader{font-family:-apple-system,'Segoe UI',Arial,sans-serif}
.reader .bar{margin-top:8px}
.seg{display:inline-flex;border:1px solid #d8d3c8;border-radius:8px;overflow:hidden;background:#fff}
.seg button{font:600 13px/1 inherit;border:0;background:transparent;color:#555;padding:9px 12px;border-radius:0;cursor:pointer}
.seg button+button{border-left:1px solid #d8d3c8}
.seg button:hover{color:var(--accent)}
.seg button.on{background:var(--accent);color:#fff}
.bar select#day-nav{max-width:200px}
.rev-btn{white-space:nowrap}
.rev-panel{border:1px solid var(--line);border-radius:10px;background:#fff;padding:12px 14px;margin:12px 0;font-family:-apple-system,'Segoe UI',Arial,sans-serif}
.rev-head{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;font:13px/1.4 inherit}
.rev-head .rev-acts{display:inline-flex;gap:6px;flex-wrap:wrap}
.rev-head button,.rev-item button{font:600 12px/1 inherit;color:#444;background:#fff;border:1px solid #d8d3c8;border-radius:7px;padding:7px 9px;cursor:pointer}
.rev-head button:hover,.rev-item button:hover{border-color:var(--accent);color:var(--accent)}
.rev-item{border-top:1px solid var(--line);padding:10px 0;font-size:14px;margin-top:6px}
.rev-item .rt{font-weight:700;color:var(--ink);text-decoration:none;font-size:15px;line-height:1.4}
.rev-item .rt:hover{color:var(--accent)}
.rev-item .rmeta{font-size:11px;color:var(--muted);margin:3px 0;text-transform:capitalize}
.rev-item p{margin:4px 0;font-size:13px;color:#3d3a35}
.rev-item ul{margin:4px 0 4px 18px;padding:0;font-size:13px}
.rev-item .rlinks{font-size:12px;margin:4px 0}
.rev-item .rlinks a{color:var(--accent);text-decoration:none;margin-right:10px}
.rev-item button{margin-top:5px}
.story{padding:18px 0;border-bottom:1px solid var(--line)}
.story.read h3 a{color:#9a968e}
.story h3{margin:0 0 6px;font-family:Georgia,'Times New Roman',serif;font-size:21px;line-height:1.3}
.story h3 a{color:var(--ink);text-decoration:none}
.story h3 a:hover{color:var(--accent)}
.story .sum{margin:4px 0 0;font-size:16px;line-height:1.55;color:#3d3a35;font-family:Georgia,'Times New Roman',serif}
.take{border-left:3px solid var(--accent);background:#faf6f0;border-radius:0 8px 8px 0;padding:9px 12px;margin:10px 0;font-size:14px;line-height:1.5;color:#3a352e}
.take .th{font:700 10px/1.3 inherit;letter-spacing:.08em;text-transform:uppercase;color:var(--accent);margin-bottom:3px}
.take p{margin:0 0 4px}
.take ul{margin:4px 0 0;padding-left:18px}
.take li{margin:2px 0}
.imp{display:inline-block;font:700 9px/1 inherit;letter-spacing:.08em;text-transform:uppercase;padding:3px 6px;border-radius:999px;border:1px solid #d8d3c8;color:#666;background:#fff;margin-left:6px;vertical-align:1px}
.imp.major{background:#a4261f;border-color:#a4261f;color:#fff}
.imp.standard{color:var(--accent);border-color:#e3b7b3}
.story .srcs{font-size:12px;color:var(--muted);margin-top:8px;line-height:1.6}
.story .srcs .lbl{font-weight:600;color:#555}
.story .srcs a{color:var(--accent);text-decoration:none;margin-right:8px}
.story .srcs a:hover{text-decoration:underline}
.story details.reps{font-size:12px;color:var(--muted);margin-top:4px}
.story details.reps summary{cursor:pointer;color:#555}
.story details.reps summary:hover{color:var(--accent)}
.story details.reps ul{margin:6px 0 0;padding-left:18px;line-height:1.53}
.story details.reps li{margin:3px 0}
.story details.reps a{color:var(--ink);text-decoration:none}
.story details.reps a:hover{color:var(--accent)}
.story.promoted{border-bottom-color:#e3d6c2}
.notice-box{border:1px solid #e6c98a;background:#fdf7e8;border-radius:9px;padding:11px 12px;font-size:13px;line-height:1.5;margin:14px 0;color:#5a4a24}
.notice-box button{font:600 12px/1 inherit;color:#fff;background:var(--accent);border:0;border-radius:7px;padding:8px 10px;cursor:pointer;margin-left:4px}
#smart-list h3.sub{margin:18px 0 0}
.tray{margin:26px 0 0;border:1px solid var(--line);border-radius:10px;background:#fff}
.tray>summary{cursor:pointer;list-style:none;padding:11px 13px;font:700 12px/1.4 inherit;letter-spacing:.03em;color:#555;display:flex;justify-content:space-between;gap:8px;align-items:center;user-select:none}
.tray>summary::-webkit-details-marker{display:none}
.tray>summary .cnt{font-weight:400;color:var(--muted);letter-spacing:0;font-size:11px}
.tray>summary:hover{color:var(--accent)}
#tray-list{padding:0 13px 4px}
.wire{list-style:none;margin:8px 0 0;padding:0}
.wire li.wi{border-bottom:1px solid var(--line);padding:12px 0}
.wire li.wi:last-child{border-bottom:0}
.wi-top{font:600 10px/1.3 inherit;letter-spacing:.05em;text-transform:uppercase;color:var(--muted);display:flex;gap:8px;flex-wrap:wrap;margin-bottom:3px}
.wi-top .wtag{color:var(--accent)}
.wi.read .wt{color:#9a968e}
.wt{display:block;color:var(--ink);text-decoration:none;font:700 16px/1.38 -apple-system,'Segoe UI',Arial,sans-serif}
.wt:hover{color:var(--accent)}
.wx{margin:4px 0 0;color:#3d3a35;font-size:14px;line-height:1.5}
.wi .row-actions{margin-top:6px;gap:8px}
.row-actions button.on{background:var(--accent);border-color:var(--accent);color:#fff}
#full-view .wire{margin-top:14px}
.more-row{padding:12px 0;text-align:center}
.more-row button{font:600 12px/1 -apple-system,'Segoe UI',Arial,sans-serif;color:var(--accent);background:#fff;border:1px solid #d8d3c8;border-radius:8px;padding:8px 12px;cursor:pointer}
.more-row button:hover{border-color:var(--accent)}
"""
CSS = CSS + WIRE_CSS


PIB_JS = """(function(){
  var root=document.getElementById('pib');
  var dataEl=document.getElementById('pib-data');
  if(!root||!dataEl||!window.JSON) return;
  var items=JSON.parse(dataEl.textContent||'[]');
  var baseDay=root.getAttribute('data-day')||'';
  var multi=root.getAttribute('data-multi')==='1';
  var qEl=document.getElementById('pib-q');
  var minEl=document.getElementById('pib-min');
  var dayEl=document.getElementById('pib-day');
  var sortEl=document.getElementById('pib-sort');
  var hideEl=document.getElementById('pib-hide');
  var view=document.getElementById('pib-view');
  var status=document.getElementById('pib-status');
  var read={};
  try{read=JSON.parse(localStorage.getItem('pib-read')||'{}')||{};}catch(e){read={};}
  function save(){try{localStorage.setItem('pib-read',JSON.stringify(read));}catch(e){}}
  function esc(s){return String(s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});}
  var MON=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
  function dayName(d){var p=String(d||'').split('-');if(p.length!==3)return d||'';return parseInt(p[2],10)+' '+MON[parseInt(p[1],10)-1]+' '+p[0];}
  function key(it){return (it.d||baseDay)+'|'+it.u;}
  function fillMin(){
    var daySel=dayEl?dayEl.value:'', counts={}, n=0;
    items.forEach(function(it){if(daySel&&it.d!==daySel) return; counts[it.m]=(counts[it.m]||0)+1; n++;});
    var prev=minEl.value;
    minEl.innerHTML='';
    var all=document.createElement('option'); all.value=''; all.textContent='All ministries ('+n+')'; minEl.appendChild(all);
    Object.keys(counts).sort(function(a,b){return a.localeCompare(b);}).forEach(function(m){
      var o=document.createElement('option'); o.value=m; o.textContent=m+' ('+counts[m]+')'; minEl.appendChild(o);
    });
    if(prev&&counts[prev]) minEl.value=prev;
  }
  if(dayEl){
    var dcounts={};
    items.forEach(function(it){dcounts[it.d]=(dcounts[it.d]||0)+1;});
    var allD=document.createElement('option'); allD.value=''; allD.textContent='All days ('+items.length+')'; dayEl.appendChild(allD);
    Object.keys(dcounts).sort().reverse().forEach(function(d){
      var o=document.createElement('option'); o.value=d; o.textContent=dayName(d)+' ('+dcounts[d]+')'; dayEl.appendChild(o);
    });
    dayEl.addEventListener('change',function(){fillMin();render();});
  }
  fillMin();
  var hideRead=false;
  function hl(text,terms){
    if(!terms.length) return esc(text);
    var out='',low=text.toLowerCase(),i=0;
    while(i<text.length){
      var best=-1,bl=0;
      for(var k=0;k<terms.length;k++){var p=low.indexOf(terms[k],i);if(p!==-1&&(best===-1||p<best)){best=p;bl=terms[k].length;}}
      if(best===-1){out+=esc(text.slice(i));break;}
      out+=esc(text.slice(i,best))+'<mark>'+esc(text.slice(best,best+bl))+'</mark>';
      i=best+bl;
    }
    return out;
  }
  function counts_line(n){
    var nRead=0;
    items.forEach(function(it){if(read[key(it)]) nRead++;});
    status.textContent='Showing '+n+' of '+items.length+' releases'+(nRead?' · '+nRead+' read':'');
  }
  function itemHtml(it,terms,label){
    var k=key(it), bits=[];
    if(label) bits.push(label);
    if(it.p) bits.push('Posted '+it.p);
    var meta=bits.length?"<span class='min'>"+esc(bits.join(' · '))+"</span>":"";
    return "<li data-k='"+esc(k)+"'"+(read[k]?" class='read'":"")+"><a href='"+esc(it.u)+"' target='_blank' rel='noopener'>"+meta+hl(it.t,terms)+"</a></li>";
  }
  function byTitle(a,b){return a.t.localeCompare(b.t);}
  function render(){
    var terms=(qEl.value||'').trim().toLowerCase().split(/\\s+/).filter(Boolean);
    var m=minEl.value, d=dayEl?dayEl.value:'', sort=sortEl.value, shown=[];
    items.forEach(function(it){
      if(m&&it.m!==m) return;
      if(d&&it.d!==d) return;
      if(hideRead&&read[key(it)]) return;
      var hay=(it.t+' '+it.m+' '+(it.d||baseDay)+' '+(it.p||'')).toLowerCase();
      for(var k=0;k<terms.length;k++){if(hay.indexOf(terms[k])===-1) return;}
      shown.push(it);
    });
    counts_line(shown.length);
    if(!shown.length){view.innerHTML="<p class='empty'>No releases match. Clear the search or choose another filter.</p>";return;}
    var h='', list;
    if(sort==='min'){
      var groups={};
      shown.forEach(function(it){(groups[it.m]=groups[it.m]||[]).push(it);});
      Object.keys(groups).sort(function(a,b){return a.localeCompare(b);}).forEach(function(n){
        list=groups[n].slice().sort(byTitle);
        h+="<details open data-min='"+esc(n)+"'><summary><span><span class='chev'>▸</span>"+esc(n)+"</span><span class='cnt'>"+list.length+"</span></summary><ul>";
        list.forEach(function(it){h+=itemHtml(it,terms,multi?dayName(it.d):'');});
        h+='</ul></details>';
      });
    }else if(sort==='new'){
      list=shown.slice().sort(function(a,b){return ((b.ts||0)-(a.ts||0))||a.t.localeCompare(b.t);});
      h='<ul>';
      list.forEach(function(it){h+=itemHtml(it,terms,(multi?dayName(it.d)+' · ':'')+it.m);});
      h+='</ul>';
    }else{
      list=shown.slice().sort(byTitle);
      if(sort==='za') list.reverse();
      h='<ul>';
      list.forEach(function(it){h+=itemHtml(it,terms,(multi?dayName(it.d)+' · ':'')+it.m);});
      h+='</ul>';
    }
    view.innerHTML=h;
  }
  view.addEventListener('click',function(e){
    var a=e.target&&e.target.closest?e.target.closest('a'):null;
    if(!a||!a.parentNode||a.parentNode.tagName!=='LI') return;
    var li=a.parentNode, k=li.getAttribute('data-k');
    if(!k||read[k]) return;
    read[k]=1; save(); li.classList.add('read');
    counts_line(view.querySelectorAll('li').length);
  });
  qEl.addEventListener('input',render);
  qEl.addEventListener('keydown',function(e){if(e.key==='Escape'){qEl.value='';render();}});
  minEl.addEventListener('change',render);
  sortEl.addEventListener('change',render);
  hideEl.addEventListener('click',function(){
    hideRead=!hideRead;
    hideEl.classList.toggle('on',hideRead);
    hideEl.setAttribute('aria-pressed',hideRead?'true':'false');
    render();
  });
  document.addEventListener('keydown',function(e){
    var tag=(document.activeElement&&document.activeElement.tagName)||'';
    if(e.key!=='/'||tag==='INPUT'||tag==='SELECT'||tag==='TEXTAREA') return;
    var nq=document.getElementById('wire-q')||document.getElementById('news-q');
    if(nq){e.preventDefault();nq.focus();return;}
    if(document.body.contains(qEl)){e.preventDefault();qEl.focus();}
  });
  render();
})();"""

NEWS_JS = """(function(){
  var root=document.getElementById('news');
  var view=document.getElementById('news-view');
  if(!root||!view||!window.JSON) return;
  var qEl=document.getElementById('news-q');
  var catEl=document.getElementById('news-cat');
  var sortEl=document.getElementById('news-sort');
  var status=document.getElementById('news-status');
  var arts=[];
  Array.prototype.forEach.call(view.querySelectorAll('article'),function(el){
    var titleEl=el.querySelector('a.title'), pEl=el.querySelector('p');
    arts.push({
      el:el, cat:el.getAttribute('data-cat')||'Other',
      must:el.getAttribute('data-must')==='1',
      score:parseInt(el.getAttribute('data-score')||'0',10),
      cov:parseInt(el.getAttribute('data-cov')||'0',10),
      ts:parseInt(el.getAttribute('data-ts')||'0',10),
      title:titleEl?titleEl.textContent:'',
      hay:el.textContent.toLowerCase(),
      titleEl:titleEl, pEl:pEl,
      titleSrc:titleEl?titleEl.textContent:'', pSrc:pEl?pEl.textContent:'',
      addedTag:null
    });
  });
  var cats=[], seen={};
  arts.forEach(function(a){if(a.cat!=='Other'&&!seen[a.cat]){seen[a.cat]=1;cats.push(a.cat);}});
  var allOpt=document.createElement('option'); allOpt.value=''; allOpt.textContent='All subjects ('+arts.length+')'; catEl.appendChild(allOpt);
  cats.forEach(function(c){var o=document.createElement('option'); o.value=c; o.textContent=c; catEl.appendChild(o);});
  function esc(s){return String(s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});}
  function hl(text,terms){
    if(!terms.length) return esc(text);
    var out='',low=text.toLowerCase(),i=0;
    while(i<text.length){
      var best=-1,bl=0;
      for(var k=0;k<terms.length;k++){var p=low.indexOf(terms[k],i);if(p!==-1&&(best===-1||p<best)){best=p;bl=terms[k].length;}}
      if(best===-1){out+=esc(text.slice(i));break;}
      out+=esc(text.slice(i,best))+'<mark>'+esc(text.slice(best,best+bl))+'</mark>';
      i=best+bl;
    }
    return out;
  }
  function paint(a,terms){
    if(a.titleEl) a.titleEl.innerHTML=hl(a.titleSrc,terms);
    if(a.pEl) a.pEl.innerHTML=hl(a.pSrc,terms);
  }
  function ensureTag(a){
    if(a.el.querySelector('.tag')) return;
    var tag=document.createElement('div'); tag.className='tag'; tag.textContent=a.cat;
    a.el.insertBefore(tag,a.el.firstChild);
    a.addedTag=tag;
  }
  function stripAddedTags(){
    arts.forEach(function(a){if(a.addedTag&&a.addedTag.parentNode) a.addedTag.parentNode.removeChild(a.addedTag); a.addedTag=null;});
  }
  function H(tag,cls,text){var e=document.createElement(tag); if(cls) e.className=cls; if(text!=null) e.textContent=text; return e;}
  function render(){
    var terms=(qEl.value||'').trim().toLowerCase().split(/\\s+/).filter(Boolean);
    var cat=catEl.value, sort=sortEl.value, shown=[];
    arts.forEach(function(a){
      if(cat&&a.cat!==cat) return;
      for(var k=0;k<terms.length;k++){if(a.hay.indexOf(terms[k])===-1) return;}
      shown.push(a);
    });
    arts.forEach(function(a){paint(a,[]);});
    shown.forEach(function(a){paint(a,terms);});
    status.textContent='Showing '+shown.length+' of '+arts.length+' stories';
    stripAddedTags();
    view.innerHTML='';
    if(!shown.length){view.appendChild(H('p','empty','No stories match. Clear the search or pick another subject.'));return;}
    var frag=document.createDocumentFragment();
    if(sort==='sections'){
      var must=shown.filter(function(a){return a.must;});
      var more=shown.filter(function(a){return !a.must;});
      if(must.length){
        frag.appendChild(H('h2','must','Must Read · '+must.length));
        frag.appendChild(H('p','note','Stories that several sources cover, including UPSC prep sites. Read these first.'));
        must.forEach(function(a){frag.appendChild(a.el);});
      }
      if(more.length){
        frag.appendChild(H('h2','','More News · '+more.length));
        var cur=null;
        more.forEach(function(a){
          if(a.cat!==cur){cur=a.cat;frag.appendChild(H('h3','sub',cur));}
          frag.appendChild(a.el);
        });
      }
    }else{
      var list=shown.slice(), head='Most sources first';
      if(sort==='sources') list.sort(function(a,b){return (b.cov-a.cov)||(b.score-a.score);});
      else if(sort==='new'){list.sort(function(a,b){return b.ts-a.ts;}); head='Newest first';}
      else if(sort==='az'){list.sort(function(a,b){return a.title.localeCompare(b.title);}); head='Title A–Z';}
      frag.appendChild(H('h2','','All stories · '+list.length+' · '+head));
      list.forEach(function(a){ensureTag(a);frag.appendChild(a.el);});
    }
    view.appendChild(frag);
  }
  qEl.addEventListener('input',render);
  qEl.addEventListener('keydown',function(e){if(e.key==='Escape'){qEl.value='';render();}});
  catEl.addEventListener('change',render);
  sortEl.addEventListener('change',render);
  render();
})();"""

CAL_JS = """(function(){
  var MON=['January','February','March','April','May','June','July','August','September','October','November','December'];
  var roots=document.querySelectorAll('.cal');
  if(!roots.length||!window.JSON) return;
  Array.prototype.forEach.call(roots,function(root){
    var dataEl=root.querySelector('script.cal-data');
    if(!dataEl) return;
    var cfg={}; try{cfg=JSON.parse(dataEl.textContent||'{}');}catch(e){return;}
    var grid=root.querySelector('.cal-grid'), titleEl=root.querySelector('.cal-title');
    if(!grid) return;
    var byDay={}; (cfg.days||[]).forEach(function(row){byDay[row[0]]=row[1];});
    var hrefs=cfg.hrefs||{}, today=cfg.today||'';
    var start=today||Object.keys(byDay).sort().pop()||'';
    var cur=start?parseInt(start.slice(0,4),10):new Date().getFullYear();
    var mon=start?parseInt(start.slice(5,7),10)-1:new Date().getMonth();
    function pad(n){return n<10?'0'+n:''+n;}
    function esc(s){return String(s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});}
    function draw(){
      if(titleEl) titleEl.textContent=MON[mon]+' '+cur;
      var first=new Date(cur,mon,1), lead=(first.getDay()+6)%7, dim=new Date(cur,mon+1,0).getDate();
      var h='';
      for(var i=0;i<lead;i++) h+='<span class="cal-day cal-blank"></span>';
      for(var d=1;d<=dim;d++){
        var ds=cur+'-'+pad(mon+1)+'-'+pad(d), n=byDay[ds]||0;
        var cls='cal-day'+(ds===today?' cal-today':'');
        if(n){h+='<a class="'+cls+' cal-has" href="'+esc(hrefs[ds]||'#')+'" title="'+n+' items on '+ds+'"><span>'+d+'</span><i>'+n+'</i></a>';}
        else{h+='<span class="'+cls+'">'+d+'</span>';}
      }
      grid.innerHTML=h;
    }
    var prev=root.querySelector('.cal-prev'), next=root.querySelector('.cal-next');
    if(prev) prev.addEventListener('click',function(){mon--; if(mon<0){mon=11;cur--;} draw();});
    if(next) next.addEventListener('click',function(){mon++; if(mon>11){mon=0;cur++;} draw();});
    draw();
  });
})();"""

INSIGHTS_JS = """(function(){
  var view=document.getElementById('ins-view');
  if(!view||!window.JSON) return;
  var cards=Array.prototype.slice.call(view.querySelectorAll('.topic'));
  var q=document.getElementById('ins-q'), grp=document.getElementById('ins-group'), dayEl=document.getElementById('ins-day'), sortEl=document.getElementById('ins-sort'), hideEl=document.getElementById('ins-hide'), status=document.getElementById('ins-status');
  var read={}; try{read=JSON.parse(localStorage.getItem('insights-read')||'{}')||{};}catch(e){read={};}
  function save(){try{localStorage.setItem('insights-read',JSON.stringify(read));}catch(e){}}
  var MON=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
  function dayName(d){var p=String(d||'').split('-'); if(p.length!==3) return d||''; return parseInt(p[2],10)+' '+MON[parseInt(p[1],10)-1]+' '+p[0];}
  function paint(c){
    var on=!!read[c._k];
    c.classList.toggle('read',on);
    var btn=c.querySelector('.mark-read'); if(btn) btn.textContent=on?'Read ✓':'Mark read';
  }
  function toggleRead(c){ if(read[c._k]) delete read[c._k]; else read[c._k]=1; save(); paint(c); render(); }
  cards.forEach(function(c,i){
    c._day=c.getAttribute('data-day')||''; c._grp=c.getAttribute('data-group')||''; c._title=c.getAttribute('data-title')||''; c._k=c.getAttribute('data-k')||''; c._order=i;
    c._hay=(c.textContent||'').toLowerCase();
    var btn=c.querySelector('.mark-read');
    if(btn) btn.addEventListener('click',function(){ toggleRead(c); });
    c.addEventListener('click',function(e){ var a=e.target&&e.target.closest?e.target.closest('a'):null; if(a&&!read[c._k]){ read[c._k]=1; save(); paint(c); render(); } });
    paint(c);
  });
  if(grp){
    var groups=[], seenG={};
    cards.forEach(function(c){ if(c._grp&&!seenG[c._grp]){seenG[c._grp]=1; groups.push(c._grp);} });
    var og=document.createElement('option'); og.value=''; og.textContent='All sections ('+cards.length+')'; grp.appendChild(og);
    groups.forEach(function(g){var o=document.createElement('option'); o.value=g; o.textContent=g; grp.appendChild(o);});
  }
  if(dayEl){
    var ds=[], seenD={};
    cards.forEach(function(c){ if(c._day&&!seenD[c._day]){seenD[c._day]=1; ds.push(c._day);} });
    ds.sort().reverse();
    var od=document.createElement('option'); od.value=''; od.textContent='All days ('+cards.length+')'; dayEl.appendChild(od);
    ds.forEach(function(d){ var n=cards.filter(function(c){return c._day===d;}).length; var o=document.createElement('option'); o.value=d; o.textContent=dayName(d)+' ('+n+')'; dayEl.appendChild(o); });
  }
  function sortCards(){
    if(!sortEl) return;
    var list=cards.slice();
    if(sortEl.value==='az') list.sort(function(a,b){return a._title.localeCompare(b._title);});
    else if(sortEl.value==='old') list.sort(function(a,b){return a._day.localeCompare(b._day)||(a._order-b._order);});
    else list.sort(function(a,b){return b._day.localeCompare(a._day)||(a._order-b._order);});
    list.forEach(function(c){ view.appendChild(c); });
  }
  var hideRead=false;
  function render(){
    var terms=(q&&q.value||'').trim().toLowerCase().split(/\\s+/).filter(Boolean);
    var g=grp?grp.value:'', d=dayEl?dayEl.value:'', shown=0, nRead=0;
    cards.forEach(function(c){
      if(read[c._k]) nRead++;
      var ok=true;
      if(g&&c._grp!==g) ok=false;
      if(d&&c._day!==d) ok=false;
      if(hideRead&&read[c._k]) ok=false;
      for(var k=0;ok&&k<terms.length;k++){ if(c._hay.indexOf(terms[k])===-1) ok=false; }
      c.style.display=ok?'':'none';
      if(ok) shown++;
    });
    if(status) status.textContent='Showing '+shown+' of '+cards.length+' topics'+(nRead?' · '+nRead+' read':'');
  }
  if(q) q.addEventListener('input',render);
  if(q) q.addEventListener('keydown',function(e){if(e.key==='Escape'){q.value='';render();}});
  if(grp) grp.addEventListener('change',render);
  if(dayEl) dayEl.addEventListener('change',render);
  if(sortEl) sortEl.addEventListener('change',function(){sortCards();render();});
  if(hideEl) hideEl.addEventListener('click',function(){hideRead=!hideRead; hideEl.classList.toggle('on',hideRead); hideEl.setAttribute('aria-pressed',hideRead?'true':'false'); render();});
  sortCards(); render();
})();"""

QUIZ_JS = """(function(){
  var root=document.getElementById('quiz');
  var view=document.getElementById('quiz-view');
  if(!root||!view||!window.JSON) return;
  var qs=Array.prototype.slice.call(view.querySelectorAll('.q'));
  var tl=parseInt(root.getAttribute('data-tl')||'0',10);
  var day=root.getAttribute('data-day')||'';
  var submitBtn=document.getElementById('quiz-submit'), timerEl=document.getElementById('quiz-timer'), statusEl=document.getElementById('quiz-status'), resEl=document.getElementById('quiz-result'), bestEl=document.getElementById('quiz-best');
  var sel={}, done=false, timer=null, started=false, startTs=0;
  var MON=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
  function dayName(d){var p=String(d||'').split('-'); if(p.length!==3) return d||''; return parseInt(p[2],10)+' '+MON[parseInt(p[1],10)-1]+' '+p[0];}
  function fmt(n){var m=Math.floor(n/60), s=n%60; return m+':'+(s<10?'0':'')+s;}
  function qpos(q){var v=parseFloat(q.getAttribute('data-pos')); return isNaN(v)?1:v;}
  function qneg(q){var v=parseFloat(q.getAttribute('data-neg')); return isNaN(v)?0:v;}
  function answered(){var n=0; qs.forEach(function(q,i){ if(sel[i]) n++; }); return n;}
  function updateStatus(){
    if(!statusEl) return;
    statusEl.textContent=answered()+' of '+qs.length+' answered'+(done?'':(tl?' · timer starts when you pick an option':' · select an option for each question'));
  }
  function startTimer(){
    if(started||done||!tl) return;
    started=true; startTs=Date.now();
    timer=setInterval(function(){
      var left=Math.max(0, tl-Math.floor((Date.now()-startTs)/1000));
      if(timerEl){ timerEl.textContent=fmt(left); timerEl.classList.toggle('low',left<=60); }
      if(left<=0){ clearInterval(timer); doSubmit(true); }
    },500);
  }
  function markQuestion(q){
    var i=parseInt(q.getAttribute('data-i'),10), ans=q.getAttribute('data-ans'), pick=sel[i]||'';
    q.classList.add('revealed');
    Array.prototype.forEach.call(q.querySelectorAll('.opt'),function(l){
      var k=l.getAttribute('data-k');
      l.classList.remove('correct','wrong','picked');
      if(k===ans) l.classList.add('correct');
      if(pick&&k===pick) l.classList.add('picked');
      if(pick&&k===pick&&pick!==ans) l.classList.add('wrong');
      var inp=l.querySelector('input'); if(inp) inp.disabled=true;
    });
    var ex=q.querySelector('.expl'); if(ex) ex.hidden=false;
    var b=q.querySelector('.reveal'); if(b){ b.textContent='Answer shown'; b.disabled=true; }
  }
  function up(el,cls){ while(el&&el!==view){ if(el.classList&&el.classList.contains(cls)) return el; el=el.parentNode; } return null; }
  view.addEventListener('change',function(e){
    var t=e.target; if(!t||t.type!=='radio'||done) return;
    var q=up(t,'q'); if(!q) return;
    sel[parseInt(q.getAttribute('data-i'),10)]=t.value;
    startTimer(); updateStatus();
  });
  view.addEventListener('click',function(e){
    var b=e.target&&e.target.closest?e.target.closest('.reveal'):null;
    if(!b||done) return;
    var q=up(b,'q'); if(q) markQuestion(q);
  });
  function saveHistory(r){
    try{ var h=JSON.parse(localStorage.getItem('quiz-history')||'{}')||{}; h[day]=r; localStorage.setItem('quiz-history',JSON.stringify(h)); }catch(e){}
    showBest();
  }
  function showBest(){
    if(!bestEl) return;
    try{ var h=JSON.parse(localStorage.getItem('quiz-history')||'{}')||{}; var r=h[day];
      bestEl.textContent=r?('Your last attempt: '+r.score+' / '+r.max+' ('+r.pct+'%) — '+r.correct+' correct, '+r.wrong+' wrong, '+r.skipped+' skipped'):'Not attempted yet on this device.';
    }catch(e){}
  }
  function doSubmit(auto){
    if(done) return;
    var un=qs.length-answered();
    if(!auto&&un>0&&!confirm('You have '+un+' unanswered question'+(un>1?'s':'')+'. Submit anyway?')) return;
    done=true; if(timer) clearInterval(timer);
    var correct=0, wrong=0, skipped=0, score=0, max=0;
    qs.forEach(function(q){
      var ans=q.getAttribute('data-ans'), i=parseInt(q.getAttribute('data-i'),10), pick=sel[i], p=qpos(q), n=qneg(q);
      max+=p;
      if(!pick) skipped++; else if(pick===ans){ correct++; score+=p; } else { wrong++; score-=n; }
      markQuestion(q);
      var res=q.querySelector('.qres'); if(res) res.textContent=pick?(pick===ans?'Correct':'Incorrect — answer is '+ans.toUpperCase()):'Skipped';
    });
    if(score<0) score=0; score=Math.round(score*100)/100; max=Math.round(max*100)/100;
    var pct=max?Math.round(score/max*100):0;
    var msg=pct>=70?'Great job! Review the explanations once.':(pct>=40?'Good effort. Read the explanations for the wrong ones.':'Keep practicing. Read the explanations and try again later.');
    if(resEl){
      resEl.hidden=false;
      resEl.innerHTML='<div class="qres-box"><div class="qres-big">'+score+' <small>/ '+max+'</small></div><div class="qres-sub">'+correct+' correct · '+wrong+' wrong · '+skipped+' skipped · '+pct+'%</div><div class="qres-msg">'+(auto?'Time is up. ':'')+msg+'</div><button type="button" id="quiz-again">Try again</button></div>';
      var again=document.getElementById('quiz-again');
      if(again) again.addEventListener('click',function(){ location.reload(); });
      if(resEl.scrollIntoView) resEl.scrollIntoView({behavior:'smooth',block:'nearest'});
    }
    saveHistory({score:score,max:max,correct:correct,wrong:wrong,skipped:skipped,pct:pct,at:Date.now()});
    if(submitBtn) submitBtn.disabled=true;
    updateStatus();
  }
  if(submitBtn) submitBtn.addEventListener('click',function(){ doSubmit(false); });
  if(timerEl) timerEl.textContent=tl?fmt(tl):'No time limit';
  updateStatus(); showBest();
})();"""

QUIZ_LIST_JS = """(function(){
  var MON=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
  function dayName(d){var p=String(d||'').split('-'); if(p.length!==3) return d||''; return parseInt(p[2],10)+' '+MON[parseInt(p[1],10)-1]+' '+p[0];}
  var hist={};
  try{hist=JSON.parse(localStorage.getItem('quiz-history')||'{}')||{};}catch(e){hist={};}
  Array.prototype.forEach.call(document.querySelectorAll('[data-qday]'),function(el){
    var r=hist[el.getAttribute('data-qday')];
    if(r) el.textContent='Best: '+r.score+' / '+r.max+' ('+r.pct+'%)';
  });
  var box=document.getElementById('quiz-history');
  if(box){
    var keys=Object.keys(hist).sort().reverse();
    if(!keys.length){ box.innerHTML='<p class="empty">No attempts yet. Scores are saved on this device only.</p>'; }
    else{
      var h='<ul class="qhist">';
      keys.forEach(function(k){ var r=hist[k]; h+='<li><a href="'+k+'.html">'+dayName(k)+'<span>'+r.score+' / '+r.max+' ('+r.pct+'%)</span></a></li>'; });
      h+='</ul>'; box.innerHTML=h;
    }
  }
  var clear=document.getElementById('quiz-history-clear');
  if(clear) clear.addEventListener('click',function(){ if(confirm('Clear your saved quiz scores on this device?')){ try{localStorage.removeItem('quiz-history');}catch(e){} location.reload(); } });
  var f=document.getElementById('quiz-filter');
  if(f) f.addEventListener('input',function(){
    var t=(f.value||'').trim().toLowerCase();
    Array.prototype.forEach.call(document.querySelectorAll('#quiz-list li'),function(li){ li.style.display=!t||(li.textContent||'').toLowerCase().indexOf(t)!==-1?'':'none'; });
  });
})();"""


READER_JS = r"""(function(){
  var root=document.getElementById('reader');
  var dataEl=document.getElementById('wire-data');
  if(!root||!dataEl||!window.JSON) return;
  var D={}; try{D=JSON.parse(dataEl.textContent||'{}');}catch(e){return;}
  var cur=D.cur||{}, items=D.items||[], day=D.day||'';
  var byId={}; items.forEach(function(it){byId[it.i]=it;});
  function load(k){try{return JSON.parse(localStorage.getItem(k)||'{}')||{};}catch(e){return {};}}
  function store(k,v){try{localStorage.setItem(k,JSON.stringify(v));}catch(e){}}
  function lsGet(k){try{return localStorage.getItem(k);}catch(e){return null;}}
  function lsSet(k,v){try{localStorage.setItem(k,v);}catch(e){}}
  var read=load('wire-read'), prom=load('wire-promoted'), rev=load('wire-rev');
  var stories=[], storyOf={}, sByKey={};
  (cur.stories||[]).forEach(function(s){
    var ids=(s.ids||[]).filter(function(id){return byId[id];});
    if(!ids.length) return;
    s.ids=ids; s.facts=s.facts||[]; s.tags=s.tags||[];
    stories.push(s);
  });
  stories.forEach(function(s){ s.ids.forEach(function(id){ if(!storyOf[id]) storyOf[id]=s; }); });
  items.forEach(function(it){
    it.topic=storyOf[it.i]?(storyOf[it.i].topic||''):'';
    it._hay=(it.t+' '+(it.s||'')+' '+(it.x||'')+' '+(it.m||'')+' '+(it.topic||'')).toLowerCase();
  });
  function storyHay(s){
    var p=[s.title,s.topic,(s.tags||[]).join(' '),s.summary,s.takeaway,(s.facts||[]).join(' ')];
    s.ids.forEach(function(id){var it=byId[id]; if(it){p.push(it.t); p.push(it.s);}});
    return p.join(' ').toLowerCase();
  }
  stories.forEach(function(s){
    s._hay=storyHay(s);
    s._ts=Math.max.apply(null,s.ids.map(function(id){return byId[id].ts||0;}));
    s._key='s:'+s.ids[0]; sByKey[s._key]=s;
  });
  var trayIds=[], seenT={};
  (cur.deprioritized||[]).forEach(function(id){ if(byId[id]&&!storyOf[id]&&!seenT[id]){seenT[id]=1;trayIds.push(id);} });
  items.forEach(function(it){ if(!storyOf[it.i]&&!seenT[it.i]){seenT[it.i]=1;trayIds.push(it.i);} });
  trayIds.sort(function(a,b){return (byId[b].ts||0)-(byId[a].ts||0);});
  var q=document.getElementById('wire-q'), topicSel=document.getElementById('smart-topic'),
      srcSel=document.getElementById('full-source'), sortSel=document.getElementById('full-sort'),
      dayNav=document.getElementById('day-nav'), status=document.getElementById('wire-status'),
      smartWrap=document.getElementById('smart-wrap'), smartList=document.getElementById('smart-list'),
      tray=document.getElementById('tray'), traySum=document.getElementById('tray-sum'), trayList=document.getElementById('tray-list'),
      fullView=document.getElementById('full-view'), revPanel=document.getElementById('rev-panel'), revList=document.getElementById('rev-list'),
      revN=document.getElementById('rev-n'), revCount=document.getElementById('rev-count'),
      bSmart=document.getElementById('view-smart'), bFull=document.getElementById('view-full');
  var state={view:(lsGet('wire-view')==='full'?'full':'smart'),topic:'',source:'',sort:'new',revOpen:false,trayOpen:false,trayLimit:60,fullLimit:80};
  function esc(s){return String(s==null?'':s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});}
  function hl(text,terms){
    text=String(text==null?'':text);
    if(!terms.length) return esc(text);
    var out='',low=text.toLowerCase(),i=0;
    while(i<text.length){
      var best=-1,bl=0;
      for(var k=0;k<terms.length;k++){var p=low.indexOf(terms[k],i); if(p!==-1&&(best===-1||p<best)){best=p;bl=terms[k].length;}}
      if(best===-1){out+=esc(text.slice(i));break;}
      out+=esc(text.slice(i,best))+'<mark>'+esc(text.slice(best,best+bl))+'</mark>';
      i=best+bl;
    }
    return out;
  }
  function terms(){return (q&&q.value||'').trim().toLowerCase().split(/\s+/).filter(Boolean);}
  function match(hay,ts){for(var k=0;k<ts.length;k++){if(hay.indexOf(ts[k])===-1) return false;} return true;}
  function allRead(ids){for(var k=0;k<ids.length;k++){if(!read[ids[k]]) return false;} return true;}
  function markRead(ids){var ch=false; ids.forEach(function(id){if(!read[id]){read[id]=1;ch=true;}}); if(ch) store('wire-read',read);}
  function toggleRead(ids){var on=allRead(ids); ids.forEach(function(id){if(on) delete read[id]; else read[id]=1;}); store('wire-read',read);}
  function toggleProm(id){if(prom[id]) delete prom[id]; else prom[id]=1; store('wire-promoted',prom);}
  function readBtn(ids){var on=allRead(ids); return "<button type='button' data-act='read' data-ids='"+esc(ids.join(','))+"' class='"+(on?'on':'')+"'>"+(on?'Read ✓':'Mark read')+"</button>";}
  function bookBtn(kind,key){var on=!!rev[kind==='story'?('s:'+key):('i:'+key)]; return "<button type='button' data-act='bookmark' data-kind='"+kind+"' data-key='"+esc(key)+"' class='"+(on?'on':'')+"'>"+(on?'Bookmarked ✓':'Bookmark')+"</button>";}
  function promBtn(it){ if(storyOf[it.i]) return ''; var on=!!prom[it.i]; return "<button type='button' data-act='promote' data-id='"+esc(it.i)+"' class='"+(on?'on':'')+"'>"+(on?'Promoted ✓':'Promote to Smart')+"</button>"; }
  function snapItem(id){var it=byId[id]; if(!it) return null; return {k:'i:'+id,type:'item',day:day,ts:it.ts||0,t:it.t,u:it.u,s:it.s,topic:it.topic||'',imp:'',sum:it.x||'',take:'',facts:[],links:[{t:it.t,u:it.u,s:it.s}]};}
  function snapStory(s){var arr=s.ids.map(function(id){return byId[id];}).filter(Boolean); var top=arr[0]||{}; return {k:s._key,type:'story',day:day,ts:s._ts||0,t:s.title,u:top.u||'',s:top.s||'',topic:s.topic||'',imp:s.importance||'',sum:s.summary||'',take:s.takeaway||'',facts:s.facts||[],links:arr.map(function(it){return {t:it.t,u:it.u,s:it.s};})};}
  var IMP={major:'Major',standard:'Standard',brief:'Brief'};
  function storyCard(s,ts){
    var r=allRead(s.ids), h="<article class='story"+(r?' read':'')+"' data-cid='"+esc(s._key)+"'>";
    var tag=esc(s.topic||'Current affairs');
    (s.tags||[]).forEach(function(t){ if(t&&t.toLowerCase()!==(s.topic||'').toLowerCase()) tag+=' · '+esc(t); });
    h+="<div class='tag'>"+tag+"<span class='imp "+esc(s.importance||'standard')+"'>"+esc(IMP[s.importance]||'Standard')+"</span></div>";
    var top=byId[s.ids[0]]||{};
    h+="<h3><a href='"+esc(top.u||'')+"' target='_blank' rel='noopener' data-read-ids='"+esc(s.ids.join(','))+"'>"+hl(s.title||top.t||'',ts)+"</a></h3>";
    if(s.summary) h+="<p class='sum'>"+hl(s.summary,ts)+"</p>";
    if(s.takeaway||((s.facts||[]).length)){
      h+="<div class='take'><div class='th'>UPSC takeaway</div>";
      if(s.takeaway) h+='<p>'+hl(s.takeaway,ts)+'</p>';
      if((s.facts||[]).length){h+='<ul>'; s.facts.forEach(function(f){h+='<li>'+hl(f,ts)+'</li>';}); h+='</ul>';}
      h+='</div>';
    }
    var srcHtml=[];
    s.ids.forEach(function(id){var it=byId[id]; if(!it) return; srcHtml.push("<a href='"+esc(it.u)+"' target='_blank' rel='noopener' title='"+esc(it.t)+"'>"+esc(it.s)+"</a>");});
    h+="<div class='srcs'><span class='lbl'>"+(s.ids.length>1?('Sources ('+s.ids.length+'): '):'Source: ')+"</span>"+srcHtml.join(' ')+"</div>";
    if(s.ids.length>1){
      h+="<details class='reps'><summary>All "+s.ids.length+" reports</summary><ul>";
      s.ids.forEach(function(id){var it=byId[id]; if(!it) return; h+="<li><a href='"+esc(it.u)+"' target='_blank' rel='noopener' data-read-ids='"+esc(s.ids.join(','))+"'>"+hl(it.t,ts)+"</a> <span>"+esc(it.s)+(it.m?(' · '+esc(it.m)):'')+(it.w?(' · '+esc(it.w)):'')+"</span></li>";});
      h+='</ul></details>';
    }
    h+="<div class='row-actions'>"+readBtn(s.ids)+bookBtn('story',s.ids[0])+"</div></article>";
    return h;
  }
  function promotedCard(it,ts){
    var ids=[it.i], r=allRead(ids);
    var h="<article class='story promoted"+(r?' read':'')+"'>";
    h+="<div class='tag'>Promoted by you · "+esc(it.s)+(it.m?(' · '+esc(it.m)):'')+"</div>";
    h+="<h3><a href='"+esc(it.u)+"' target='_blank' rel='noopener' data-read-ids='"+esc(it.i)+"'>"+hl(it.t,ts)+"</a></h3>";
    if(it.x) h+="<p class='sum'>"+hl(it.x,ts)+"</p>";
    h+="<div class='srcs'><span class='lbl'>Source: </span><a href='"+esc(it.u)+"' target='_blank' rel='noopener'>"+esc(it.s)+"</a>"+(it.w?(" <span>· "+esc(it.w)+"</span>"):'')+"</div>";
    h+="<div class='row-actions'>"+readBtn(ids)+bookBtn('item',it.i)+"<button type='button' data-act='promote' data-id='"+esc(it.i)+"' class='on'>Promoted ✓</button></div></article>";
    return h;
  }
  function wireRow(it,ts,full){
    var r=!!read[it.i];
    var h="<li class='wi"+(r?' read':'')+"' data-id='"+esc(it.i)+"'>";
    h+="<div class='wi-top'><span class='wtag'>"+esc(it.m||it.s)+"</span>"+(it.m?"<span>"+esc(it.s)+"</span>":'')+(it.w?"<span>"+esc(it.w)+"</span>":'')+(full&&it.topic?"<span>"+esc(it.topic)+"</span>":'')+"</div>";
    h+="<a class='wt' href='"+esc(it.u)+"' target='_blank' rel='noopener' data-read-ids='"+esc(it.i)+"'>"+hl(it.t,ts)+"</a>";
    if(full&&it.x) h+="<p class='wx'>"+hl(it.x,ts)+"</p>";
    h+="<div class='row-actions'>"+readBtn([it.i])+bookBtn('item',it.i)+promBtn(it)+"</div></li>";
    return h;
  }
  function fillTopics(){
    var counts={}, order=[];
    stories.forEach(function(s){var t=s.topic||'Current affairs'; if(!counts[t]){counts[t]=0; order.push(t);} counts[t]++;});
    if(state.topic&&!counts[state.topic]) state.topic='';
    var h="<option value=''>All topics ("+stories.length+")</option>";
    order.forEach(function(t){h+="<option value='"+esc(t)+"'>"+esc(t)+" ("+counts[t]+")</option>";});
    topicSel.innerHTML=h; topicSel.value=state.topic;
  }
  function fillSources(){
    var counts={}, names={}, order=[];
    items.forEach(function(it){var k=it.sid||it.s; if(!counts[k]){counts[k]=0; names[k]=it.s||k; order.push(k);} counts[k]++;});
    order.sort(function(a,b){return names[a].localeCompare(names[b]);});
    if(state.source&&!counts[state.source]) state.source='';
    var h="<option value=''>All sources ("+items.length+")</option>";
    order.forEach(function(k){h+="<option value='"+esc(k)+"'>"+esc(names[k])+" ("+counts[k]+")</option>";});
    srcSel.innerHTML=h; srcSel.value=state.source;
  }
  function renderSmart(ts){
    var topic=state.topic, out='';
    if(cur.mode!=='llm'){
      out+="<div class='notice-box'><b>Smart Exam View is waiting for AI curation.</b> "+esc(cur.note||'AI curation is not available for this day.')+" Every fetched item is in Full Wire and in the tray below. <button type='button' data-act='go-full'>Open Full Wire</button></div>";
    }
    var promList=items.filter(function(it){return prom[it.i]&&!storyOf[it.i];}).filter(function(it){if(topic&&(it.topic||'')!==topic) return false; return match(it._hay,ts);});
    if(promList.length){
      out+="<h3 class='sub'>Promoted by you · "+promList.length+"</h3>";
      promList.forEach(function(it){out+=promotedCard(it,ts);});
    }
    var shown=stories.filter(function(s){if(topic&&(s.topic||'')!==topic) return false; return match(s._hay,ts);});
    if(shown.length){
      shown.forEach(function(s){out+=storyCard(s,ts);});
    }else if(cur.mode==='llm'&&!promList.length){
      out+="<p class='empty'>"+(stories.length?'No Smart story matches your search or topic.':'No story was marked exam-relevant for this day. Check Full Wire and the tray below.')+"</p>";
    }
    smartList.innerHTML=out;
    var trAll=trayIds.filter(function(id){var it=byId[id]; return !prom[id]&&match(it._hay,ts);});
    var tr=trAll.slice(0,state.trayLimit);
    tray.hidden=!trayIds.length;
    traySum.textContent='Deprioritized headlines · '+trAll.length+(ts.length?' matching':' tucked away');
    trayList.innerHTML=tr.length?("<ul class='wire'>"+tr.map(function(id){return wireRow(byId[id],ts,false);}).join('')+"</ul>"+(trAll.length>tr.length?"<div class='more-row'><button type='button' data-act='more-tray'>Show more headlines ("+(trAll.length-tr.length)+" left)</button></div>":'')):"<p class='empty'>"+(trayIds.length?'No tray headline matches.':'Nothing was tucked away.')+"</p>";
    if(state.trayOpen||(ts.length&&tr.length)) tray.open=true;
    var s='Showing '+shown.length+' Smart '+(shown.length===1?'story':'stories')+' · '+promList.length+' promoted · '+trAll.length+' in tray';
    if(cur.mode==='llm'&&cur.model) s+=' · AI: '+cur.model;
    return s;
  }
  function renderFull(ts){
    var list=items.filter(function(it){if(state.source&&it.sid!==state.source) return false; return match(it._hay,ts);});
    list.sort(function(a,b){return state.sort==='old'?((a.ts||0)-(b.ts||0)):((b.ts||0)-(a.ts||0));});
    var vis=list.slice(0,state.fullLimit);
    fullView.innerHTML=vis.length?("<ol class='wire'>"+vis.map(function(it){return wireRow(it,ts,true);}).join('')+"</ol>"+(list.length>vis.length?"<div class='more-row'><button type='button' data-act='more-full'>Show more items ("+(list.length-vis.length)+" left)</button></div>":'')):"<p class='empty'>No raw items match. Clear the search or pick another source.</p>";
    return 'Full Wire · showing '+vis.length+' of '+list.length+' matching raw '+(list.length===1?'item':'items')+' · '+items.length+' raw items in this day\'s wire (nothing hidden)';
  }
  function renderRev(){
    revPanel.hidden=!state.revOpen;
    var keys=Object.keys(rev);
    if(revN) revN.textContent=keys.length;
    if(revCount) revCount.textContent=keys.length?('· '+keys.length+' saved'):'';
    if(!keys.length){revList.innerHTML="<p class='empty'>Nothing saved yet. Bookmark any story, tray headline or Full Wire item, then export your queue here.</p>";return;}
    keys.sort(function(a,b){var x=rev[a]||{},y=rev[b]||{}; return String(y.day||'').localeCompare(String(x.day||''))||((y.ts||0)-(x.ts||0));});
    var h='';
    keys.forEach(function(k){var r=rev[k]||{};
      h+="<div class='rev-item'><a class='rt' href='"+esc(r.u||'#')+"' target='_blank' rel='noopener'>"+esc(r.t||'(untitled)')+"</a>";
      var meta=[]; if(r.day) meta.push(r.day); if(r.s) meta.push(r.s); if(r.topic) meta.push(r.topic); if(r.imp) meta.push(r.imp);
      h+="<div class='rmeta'>"+esc(meta.join(' · '))+"</div>";
      if(r.sum) h+='<p>'+esc(r.sum)+'</p>';
      if(r.take) h+='<p><b>Takeaway:</b> '+esc(r.take)+'</p>';
      if((r.facts||[]).length){h+='<ul>'; r.facts.forEach(function(f){h+='<li>'+esc(f)+'</li>';}); h+='</ul>';}
      if((r.links||[]).length>1){h+="<div class='rlinks'>"; r.links.forEach(function(l){h+="<a href='"+esc(l.u)+"' target='_blank' rel='noopener'>"+esc(l.s||'link')+"</a>";}); h+='</div>';}
      h+="<button type='button' data-act='unbookmark' data-key='"+esc(k)+"'>Remove</button></div>";
    });
    revList.innerHTML=h;
  }
  function exportText(){
    var keys=Object.keys(rev).sort(function(a,b){var x=rev[a]||{},y=rev[b]||{}; return String(y.day||'').localeCompare(String(x.day||''))||((y.ts||0)-(x.ts||0));});
    var out='# UPSC revision queue\n\nExported '+new Date().toISOString().slice(0,10)+' · '+keys.length+' item(s)\n\n';
    keys.forEach(function(k){var r=rev[k]||{};
      out+='## '+(r.t||'(untitled)')+'\n\n';
      out+=[r.day,r.s,r.topic,r.imp].filter(Boolean).join(' · ')+'\n\n';
      if(r.sum) out+=r.sum+'\n\n';
      if(r.take) out+='**Takeaway:** '+r.take+'\n\n';
      if((r.facts||[]).length){r.facts.forEach(function(f){out+='- '+f+'\n';}); out+='\n';}
      (r.links||[]).forEach(function(l){out+='- ['+(l.s||'Source')+': '+(l.t||'link')+']('+l.u+')\n';});
      out+='\n';
    });
    return out;
  }
  function download(name,text,mime){
    try{
      var blob=new Blob([text],{type:mime||'application/json'});
      var url=URL.createObjectURL(blob);
      var a=document.createElement('a'); a.href=url; a.download=name;
      document.body.appendChild(a); a.click(); if(a.parentNode) a.parentNode.removeChild(a);
      setTimeout(function(){try{URL.revokeObjectURL(url);}catch(e){}},1000);
    }catch(e){ alert('Export failed: '+e); }
  }
  function renderAll(){
    var ts=terms();
    fillTopics(); fillSources();
    var st=(state.view==='smart')?renderSmart(ts):renderFull(ts);
    if(status) status.textContent=st;
    renderRev();
  }
  function setView(v){
    state.view=(v==='full'?'full':'smart');
    lsSet('wire-view',state.view);
    smartWrap.hidden=state.view!=='smart';
    fullView.hidden=state.view!=='full';
    topicSel.hidden=state.view!=='smart';
    srcSel.hidden=state.view!=='full';
    sortSel.hidden=state.view!=='full';
    bSmart.classList.toggle('on',state.view==='smart'); bSmart.setAttribute('aria-pressed',state.view==='smart'?'true':'false');
    bFull.classList.toggle('on',state.view==='full'); bFull.setAttribute('aria-pressed',state.view==='full'?'true':'false');
    renderAll();
  }
  root.addEventListener('click',function(e){
    var t=e.target; if(!t||!t.closest) return;
    var a=t.closest('a[data-read-ids]');
    if(a){var ids=(a.getAttribute('data-read-ids')||'').split(',').filter(Boolean); if(ids.length){markRead(ids); renderAll();} return;}
    var b=t.closest('button[data-act]'); if(!b) return;
    var act=b.getAttribute('data-act');
    if(act==='read'){ toggleRead((b.getAttribute('data-ids')||'').split(',').filter(Boolean)); }
    else if(act==='promote'){ toggleProm(b.getAttribute('data-id')); }
    else if(act==='bookmark'){
      var kind=b.getAttribute('data-kind'), key=b.getAttribute('data-key');
      if(kind==='story'){ var s=sByKey['s:'+key]; if(s){ if(rev[s._key]) delete rev[s._key]; else rev[s._key]=snapStory(s); store('wire-rev',rev); } }
      else { var it=byId[key]; if(it){ var rk='i:'+key; if(rev[rk]) delete rev[rk]; else rev[rk]=snapItem(key); store('wire-rev',rev); } }
    }
    else if(act==='unbookmark'){ delete rev[b.getAttribute('data-key')]; store('wire-rev',rev); }
    else if(act==='rev-open'){ state.revOpen=!state.revOpen; renderAll(); if(state.revOpen&&revPanel.scrollIntoView){try{revPanel.scrollIntoView({behavior:'smooth',block:'nearest'});}catch(e){}} return; }
    else if(act==='rev-close'){ state.revOpen=false; }
    else if(act==='rev-export-json'){ download('upsc-revision-queue.json', JSON.stringify(Object.keys(rev).map(function(k){return rev[k];}),null,2)); return; }
    else if(act==='rev-export-md'){ download('upsc-revision-queue.md', exportText(), 'text/markdown'); return; }
    else if(act==='go-full'){ setView('full'); return; }
    else if(act==='more-tray'){ state.trayLimit+=100; }
    else if(act==='more-full'){ state.fullLimit+=120; }
    renderAll();
  });
  function resetLimits(){ state.trayLimit=60; state.fullLimit=80; }
  if(q){ q.addEventListener('input',function(){resetLimits(); renderAll();}); q.addEventListener('keydown',function(e){if(e.key==='Escape'){q.value='';resetLimits();renderAll();}}); }
  topicSel.addEventListener('change',function(){state.topic=topicSel.value; resetLimits(); renderAll();});
  srcSel.addEventListener('change',function(){state.source=srcSel.value; resetLimits(); renderAll();});
  sortSel.addEventListener('change',function(){state.sort=sortSel.value; resetLimits(); renderAll();});
  if(dayNav){
    dayNav.addEventListener('change',function(){ if(dayNav.value) window.location.href=dayNav.value; });
    Array.prototype.forEach.call(dayNav.options,function(o){ if(o.getAttribute('data-day')===D.day) dayNav.value=o.value; });
  }
  tray.addEventListener('toggle',function(){ state.trayOpen=tray.open; });
  bSmart.addEventListener('click',function(){setView('smart');});
  bFull.addEventListener('click',function(){setView('full');});
  root.addEventListener('keydown',function(e){
    if(e.key!=='/') return;
    var tag=(document.activeElement&&document.activeElement.tagName)||'';
    if(tag==='INPUT'||tag==='SELECT'||tag==='TEXTAREA') return;
    e.preventDefault(); if(q) q.focus();
  });
  setView(state.view);
})();"""


def reader_html(payload):
    """Reader shell: view toggle, search, filters, day nav, revision queue, data block and script."""
    blob = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    opts = []
    for label, url, d in payload.get("days") or []:
        opts.append(f"<option value='{esc(url)}' data-day='{esc(d)}'>{esc(label)}</option>")
    daysel = "<select id='day-nav' aria-label='Open another day'>" + "".join(opts) + "</select>"
    return (
        "<div class='reader' id='reader'><div class='bar'>"
        "<div class='row'><div class='seg' role='group' aria-label='Reading mode'>"
        "<button type='button' id='view-smart' class='on' aria-pressed='true'>Smart Exam View</button>"
        "<button type='button' id='view-full' aria-pressed='false'>Full Wire</button></div>"
        "<input id='wire-q' type='search' placeholder='Search this day&#39;s news…  (/ to focus)' aria-label='Search news'></div>"
        "<div class='row' id='wire-tools'>"
        "<select id='smart-topic' aria-label='Filter Smart Exam View by topic'></select>"
        "<select id='full-source' aria-label='Filter Full Wire by source' hidden></select>"
        "<select id='full-sort' aria-label='Sort Full Wire' hidden><option value='new'>Newest first</option>"
        "<option value='old'>Oldest first</option></select>"
        + daysel +
        "<button type='button' id='rev-open' class='rev-btn' data-act='rev-open'>Revision queue (<span id='rev-n'>0</span>)</button>"
        "</div><div class='bar-status' id='wire-status'></div></div>"
        "<div id='rev-panel' class='rev-panel' hidden>"
        "<div class='rev-head'><span><b>Revision queue</b> <span id='rev-count'></span></span><span class='rev-acts'>"
        "<button type='button' data-act='rev-export-json'>Export JSON</button> "
        "<button type='button' data-act='rev-export-md'>Export Markdown</button> "
        "<button type='button' data-act='rev-close'>Close</button></span></div>"
        "<div id='rev-list'></div></div>"
        "<div id='smart-wrap'><div id='smart-list'></div>"
        "<details class='tray' id='tray' hidden><summary><span id='tray-sum'>Deprioritized headlines</span>"
        "<span class='cnt'>Kept out of Smart Exam View</span></summary><div id='tray-list'></div></details></div>"
        "<div id='full-view' hidden></div>"
        "</div>"
        f"<script id='wire-data' type='application/json'>{blob}</script>"
        f"<script>{READER_JS}</script>"
    )


def esc(s):
    return html.escape(s or "", quote=True)


def coverage_line(s):
    rep = s["rep"]
    seen = {rep["source"]}
    others = []
    for i in sorted(s["items"], key=lambda i: (i["prep"], i["source"])):
        if i["source"] in seen:
            continue
        seen.add(i["source"])
        others.append(i)
    if not others:
        return ""
    main = [i["source"] for i in others if not i["prep"]]
    prep = [i["source"] for i in others if i["prep"]]
    bits = []
    if main:
        bits.append("<span class='also'>Also in: " + esc(", ".join(main)) + "</span>")
    if prep:
        bits.append("<span class='prep'>★ " + esc(", ".join(prep)) + "</span>")
    return "<div class='cover'>" + " ".join(bits) + "</div>"


def story_card(s, show_cat=False, must=False):
    rep = s["rep"]
    when = ""
    ts = 0
    if rep.get("pub"):
        t = rep["pub"].astimezone(IST)
        when = t.strftime("%d %b, %I:%M %p").replace(" 0", " ")
        ts = int(rep["pub"].timestamp())
    desc = f"<p>{esc(s['desc'])}</p>" if s.get("desc") else ""
    tag = f"<div class='tag'>{esc(s['cat'])}</div>" if show_cat and s["cat"] != "Other" else ""
    cov = s.get("n_main", 0) + s.get("n_prep", 0)
    return (
        f"<article data-cat='{esc(s['cat'])}' data-must='{'1' if must else '0'}' data-score='{s.get('score', 0)}' "
        f"data-cov='{cov}' data-ts='{ts}'>" + tag +
        f"<a class='title' href='{esc(rep['link'])}' target='_blank' rel='noopener'>{esc(rep['title'])}</a>"
        f"{desc}"
        f"<div class='meta'><span class='src'>{esc(rep['source'])}</span> · {esc(when)}"
        f"<a href='{esc(rep['link'])}' target='_blank' rel='noopener'>Read full story →</a></div>"
        f"{coverage_line(s)}"
        "</article>"
    )


def day_pretty(day_str):
    try:
        return datetime.strptime(day_str, "%Y-%m-%d").strftime("%d %b %Y")
    except Exception:
        return day_str


def pib_block(items, day_str, today_str=None, multi=False, heading=True, page_link="", all_link=""):
    """Render the interactive PIB list: search, day and ministry filter, sort, mark as read."""
    n = len(items)
    parts = []
    if heading:
        if multi:
            parts.append(f"<h2 id='pib'>All PIB Press Releases <span>· {n} releases</span></h2>")
        elif today_str and day_str == today_str:
            parts.append(f"<h2 id='pib'>PIB Press Releases <span>· {n} today</span></h2>")
        else:
            parts.append(f"<h2 id='pib'>PIB Press Releases <span>· {n} releases · {esc(day_pretty(day_str))}</span></h2>")
    note = ""
    if multi:
        note = "Every PIB press release saved so far, newest day first. "
    elif today_str and day_str != today_str:
        note = (f"<b>PIB has not posted today's ({esc(today_str)}) releases yet.</b> "
                f"This is the latest list, from {esc(day_pretty(day_str))}. ")
    note += "Search by keyword, filter, sort, and mark items as read. Opens on pib.gov.in."
    links = []
    if page_link:
        links.append(f"<a href='{page_link}'>Open the full PIB page →</a>")
    if all_link:
        links.append(f"<a href='{all_link}'>All PIB days →</a>")
    if links:
        note += " " + " · ".join(links)
    parts.append(f"<p class='pib-note'>{note}</p>")
    parts.append(f"<div class='pib' id='pib' data-day='{esc(day_str)}' data-multi='{'1' if multi else '0'}'>")
    bar = [
        "<div class='bar'><div class='row'>",
        "<input id='pib-q' type='search' placeholder='Search PIB releases: scheme, bill, appointment…  (/ to focus)' aria-label='Search PIB releases'>",
    ]
    if multi:
        bar.append("<select id='pib-day' aria-label='Filter by day'></select>")
    bar.append("<select id='pib-min' aria-label='Filter by ministry'></select>")
    bar.append("<select id='pib-sort' aria-label='Sort releases'>")
    bar.append("<option value='new'>Newest published first</option>")
    bar.append("<option value='min'>Group by ministry</option><option value='az'>Title A–Z</option><option value='za'>Title Z–A</option></select>")
    bar.append("<button type='button' id='pib-hide' aria-pressed='false' title='Hide the releases you already opened'>Hide read</button>")
    bar.append(f"</div><div class='bar-status' id='pib-status'>Showing {n} of {n} releases</div></div>")
    parts.append("".join(bar))
    parts.append("<div id='pib-view'>")
    data = []
    if multi:
        by_day = {}
        for it in items:
            by_day.setdefault(it["d"], []).append(it)
        for d in sorted(by_day, reverse=True):
            grp = sorted(by_day[d], key=lambda x: x["t"].lower())
            parts.append(f"<details open data-day='{esc(d)}'><summary><span><span class='chev'>▸</span>{esc(day_pretty(d))}</span>"
                         f"<span class='cnt'>{len(grp)}</span></summary><ul>")
            for it in grp:
                k = d + "|" + it["u"]
                data.append({"m": it["m"], "t": it["t"], "u": it["u"], "d": d,
                             "p": it.get("p", ""), "ts": it.get("ts", 0)})
                when = (" · Posted " + it["p"]) if it.get("p") else ""
                parts.append(f"<li data-k='{esc(k)}'><a href='{esc(it['u'])}' target='_blank' rel='noopener'>"
                             f"<span class='min'>{esc(it['m'])}{esc(when)}</span>{esc(it['t'])}</a></li>")
            parts.append("</ul></details>")
    else:
        groups = {}
        for it in items:
            groups.setdefault(it["m"], []).append(it)
        for m in sorted(groups, key=str.lower):
            grp = sorted(groups[m], key=lambda x: x["t"].lower())
            parts.append(f"<details open data-min='{esc(m)}'><summary><span><span class='chev'>▸</span>{esc(m)}</span>"
                         f"<span class='cnt'>{len(grp)}</span></summary><ul>")
            for it in grp:
                k = day_str + "|" + it["u"]
                data.append({"m": it["m"], "t": it["t"], "u": it["u"], "d": day_str,
                             "p": it.get("p", ""), "ts": it.get("ts", 0)})
                when = ("Posted " + it["p"]) if it.get("p") else ""
                parts.append(f"<li data-k='{esc(k)}'><a href='{esc(it['u'])}' target='_blank' rel='noopener'>"
                             + (f"<span class='min'>{esc(when)}</span>" if when else "") +
                             f"{esc(it['t'])}</a></li>")
            parts.append("</ul></details>")
    parts.append("</div>")
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    parts.append(f"<script id='pib-data' type='application/json'>{blob}</script>")
    parts.append(f"<script>{PIB_JS}</script>")
    parts.append("</div>")
    return "\n".join(parts)


def render_page(date_obj, today_str, is_today, pib=None, pib_day=None,
                ins=None, ins_day=None, quiz=None, quiz_day=None, cal=None,
                payload=None, sync=None):
    """One edition page: dual-mode reader on top, then PIB, InsightsIAS and quiz blocks."""
    pretty = date_obj.strftime("%A, %d %B %Y")
    pib = pib or []
    pib_day = pib_day or today_str
    home = "index.html" if is_today else "../index.html"
    arch = "archive/index.html" if is_today else "index.html"
    pib_home = "pib.html" if is_today else "../pib.html"
    pib_all = "pib/index.html" if is_today else "../pib/index.html"
    ins_home = "insights.html" if is_today else "../insights.html"
    ins_all = "insights/index.html" if is_today else "../insights/index.html"
    quiz_home = "quiz.html" if is_today else "../quiz.html"
    quiz_all = "quiz/index.html" if is_today else "../quiz/index.html"
    parts = [
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        f"<title>UPSC Daily — {esc(date_obj.strftime('%d %b %Y'))}</title>",
        f"<style>{CSS}</style></head><body><div class='wrap'>",
        "<header><div class='kicker'>UPSC Daily</div>",
        f"<h1>What matters today</h1><div class='date'>{esc(pretty)}</div>",
        sync_widget(sync, "sync/status.json" if is_today else "../sync/status.json"),
        f"<nav><a href='{home}'>Today</a><a href='{pib_home}'>PIB</a><a href='{ins_home}'>Insights</a><a href='{quiz_home}'>Quiz</a><a href='{arch}'>Archive</a></nav>",
        "</header>",
        "<div class='layout'><main class='main'>",
    ]
    if payload is not None:
        parts.append(reader_html(payload))
    else:
        parts.append("<p class='notice'>No news is stored for this day yet.</p>")

    if pib:
        parts.append(pib_block(pib, pib_day, today_str=today_str, multi=False, heading=True,
                               page_link=pib_home, all_link=pib_all))
    if ins:
        parts.append(insights_main_block(ins, ins_day, today_str, ins_home, ins_all))
    if quiz:
        parts.append(quiz_main_block(quiz, quiz_day, today_str, quiz_home, quiz_all))
    parts.append("</main>")
    if cal:
        parts.append("<aside class='side'>" + cal + "</aside>")
    parts.append("</div>")
    parts.append(
        "<footer>Built automatically from free public sources: PIB, The Hindu, Indian Express, Business Standard, "
        "Mint, Down To Earth, Mongabay India, PRS Legislative Research, RBI, MEA, ISRO, and UPSC prep sites "
        "InsightsIAS, ForumIAS and Civilsdaily. Smart Exam View is sorted by an LLM from a free API; "
        "Full Wire shows every fetched item. InsightsIAS Prelims notes and the daily quiz are copied from "
        "insightsonindia.com for personal reading. "
        f"<a href='{home}'>Today</a> · <a href='{pib_home}'>PIB</a> · <a href='{ins_home}'>Insights</a> · "
        f"<a href='{quiz_home}'>Quiz</a> · <a href='{arch}'>Archive</a></footer>"
        "</div></body></html>"
    )
    return "\n".join(p for p in parts if p)


def render_pib_page(items, day_str, today_str, root_page, cal=None, sync=None):
    """Dedicated PIB page for one day (root_page=True writes pib.html at the site root)."""
    if root_page:
        home, arch, pib_home, all_link = "index.html", "archive/index.html", "pib.html", "pib/index.html"
        ins_home, quiz_home = "insights.html", "quiz.html"
    else:
        home, arch, pib_home, all_link = "../index.html", "../archive/index.html", "../pib.html", "index.html"
        ins_home, quiz_home = "../insights.html", "../quiz.html"
    pretty = datetime.strptime(day_str, "%Y-%m-%d").strftime("%A, %d %B %Y")
    parts = [
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        f"<title>PIB Press Releases — {esc(day_pretty(day_str))}</title>",
        f"<style>{CSS}</style></head><body><div class='wrap'>",
        "<header><div class='kicker'>UPSC Daily · PIB</div>",
        f"<h1>PIB Press Releases</h1><div class='date'>{esc(pretty)} · {len(items)} releases</div>",
        sync_widget(sync, "sync/status.json" if root_page else "../sync/status.json"),
        f"<nav><a href='{home}'>Today</a><a href='{pib_home}'>PIB</a><a href='{ins_home}'>Insights</a><a href='{quiz_home}'>Quiz</a><a href='{arch}'>Archive</a></nav>",
        "</header>",
        "<div class='layout'><main class='main'>",
        pib_block(items, day_str, today_str=today_str, multi=False, heading=False,
                  page_link="", all_link=all_link),
        "</main>",
        ("<aside class='side'>" + cal + "</aside>") if cal else "",
        "</div>",
        "<footer>Every press release from the Press Information Bureau for this day. "
        f"<a href='{home}'>Today</a> · <a href='{pib_home}'>PIB</a> · <a href='{ins_home}'>Insights</a> · "
        f"<a href='{quiz_home}'>Quiz</a> · <a href='{arch}'>Archive</a></footer>",
        "</div></body></html>",
    ]
    return "\n".join(parts)


def render_pib_index(days, today_str, cal=None, sync=None):
    """All stored PIB releases across days: searchable, filterable by day and ministry, sortable."""
    all_items = []
    for d in sorted(days, reverse=True):
        all_items.extend(days[d])
    parts = [
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        "<title>UPSC Daily — PIB Archive</title>",
        f"<style>{CSS}</style></head><body><div class='wrap'>",
        "<header><div class='kicker'>UPSC Daily · PIB</div>",
        f"<h1>All PIB Press Releases</h1><div class='date'>{len(all_items)} releases from {len(days)} day(s)</div>",
        sync_widget(sync, "../sync/status.json"),
        "<nav><a href='../index.html'>Today</a><a href='../pib.html'>PIB</a><a href='../insights.html'>Insights</a><a href='../quiz.html'>Quiz</a><a href='../archive/index.html'>Archive</a></nav>",
        "</header>",
        "<div class='layout'><main class='main'>",
        pib_block(all_items, today_str, today_str=today_str, multi=True, heading=False),
        "</main>",
        ("<aside class='side'>" + cal + "</aside>") if cal else "",
        "</div>",
        "<footer>Every stored PIB press release, newest day first. "
        "<a href='../index.html'>Today</a> · <a href='../pib.html'>PIB</a> · <a href='../insights.html'>Insights</a> · "
        "<a href='../quiz.html'>Quiz</a> · <a href='../archive/index.html'>Archive</a></footer>",
        "</div></body></html>",
    ]
    return "\n".join(parts)


def fmt_mark(x):
    try:
        return "%g" % float(x)
    except Exception:
        return str(x)


def calendar_html(counts, href_fn, title, today_str=None, links=""):
    """Month calendar card. Days with items are links; number badge = item count."""
    rows = [[d, n] for d, n in sorted(counts.items(), reverse=True) if n]
    cfg = {"days": rows, "hrefs": {d: href_fn(d) for d, _ in rows}, "today": today_str or ""}
    blob = json.dumps(cfg).replace("</", "<\\/")
    links_html = f"<div class='side-links'>{links}</div>" if links else ""
    return (
        "<div class='cal'><div class='cal-head'>"
        "<button type='button' class='cal-prev' aria-label='Previous month'>‹</button>"
        f"<span class='cal-title'>{esc(title)}</span>"
        "<button type='button' class='cal-next' aria-label='Next month'>›</button></div>"
        "<div class='cal-wd'><span>Mo</span><span>Tu</span><span>We</span><span>Th</span><span>Fr</span><span>Sa</span><span>Su</span></div>"
        "<div class='cal-grid'></div>"
        "<div class='cal-note'>Number = items on that day. Click a highlighted day to open it.</div>"
        f"<script class='cal-data' type='application/json'>{blob}</script>{links_html}</div>"
        f"<script>{CAL_JS}</script>"
    )


def pib_calendar(days, href_fn, today_str, links=""):
    return calendar_html({d: len(v) for d, v in days.items()}, href_fn, "PIB calendar", today_str, links)


def insights_main_block(info, day_str, today_str, page_link, all_link):
    topics = (info or {}).get("topics") or []
    if not topics:
        return ""
    n = len(topics)
    if day_str == today_str:
        head = f"<h2 id='insights'>InsightsIAS Prelims <span>· {n} topics today</span></h2>"
        note = "Prelims-only notes from today's InsightsIAS daily current affairs. "
    else:
        head = f"<h2 id='insights'>InsightsIAS Prelims <span>· {n} topics · {esc(day_pretty(day_str))}</span></h2>"
        note = (f"<b>Today's InsightsIAS post is not out yet.</b> This is the latest, from {esc(day_pretty(day_str))}. ")
    ins_dir = page_link.replace("insights.html", "insights")
    note += ("Prelims in Focus and Mapping only. "
             f"<a href='{page_link}'>Read the copied notes →</a> · <a href='{all_link}'>All days →</a>")
    lis = []
    for t in topics:
        lis.append(f"<li><span class='tg'>{esc(t.get('group') or 'Prelims')}</span>"
                   f"<a href='{ins_dir}/{day_str}.html#{esc(t['id'])}'>{esc(t['title'])}</a></li>")
    return head + f"<p class='pib-note'>{note}</p><ul class='tlist'>{''.join(lis)}</ul>"


def quiz_main_block(info, day_str, today_str, page_link, all_link):
    if not info:
        return ""
    n = len(info.get("questions") or [])
    note = (f"{n} questions · +{fmt_mark(info.get('pos', 1))} for a correct answer · "
            f"−{fmt_mark(info.get('neg', 0))} for a wrong answer")
    if info.get("time_limit"):
        note += f" · {max(1, info['time_limit'] // 60)} min timer"
    if day_str != today_str:
        note = f"<b>Today's quiz is not out yet.</b> This is the latest quiz, from {esc(day_pretty(day_str))}. " + note
    note += f" <a href='{page_link}'>Take the quiz →</a> · <a href='{all_link}'>All quizzes →</a>"
    when = "today" if day_str == today_str else day_pretty(day_str)
    return (f"<h2 id='quiz'>InsightsIAS Daily Quiz <span>· {n} questions · {esc(when)}</span></h2>"
            f"<p class='pib-note'>{note}</p>")


def topic_card(t, with_day=False):
    meta = []
    if with_day and t.get("d"):
        meta.append(f"<b>{esc(day_pretty(t['d']))}</b>")
    if t.get("subject"):
        meta.append(esc(t["subject"]))
    if t.get("source"):
        if t.get("source_url"):
            meta.append(f"<a href='{esc(t['source_url'])}' target='_blank' rel='noopener'>{esc(t['source'])}</a>")
        else:
            meta.append(esc(t["source"]))
    meta_html = " · ".join(meta)
    open_url = (t.get("u") or "") + (("#" + t["id"]) if (t.get("u") and t.get("id")) else "")
    k = (t.get("d") or "") + "|" + t.get("id", "")
    id_attr = (f" id='{esc(t['id'])}'") if (not with_day and t.get("id")) else ""
    return (
        f"<article{id_attr} class='topic' data-k='{esc(k)}' data-day='{esc(t.get('d', ''))}' "
        f"data-group='{esc(t.get('group', ''))}' data-title='{esc(t['title'].lower())}'>"
        f"<div class='tg'>{esc(t.get('group') or 'Prelims')}</div>"
        f"<h3>{esc(t['title'])}</h3>"
        + (f"<div class='tmeta'>{meta_html}</div>" if meta_html else "") +
        f"<div class='tbody'>{t.get('html', '')}</div>"
        "<div class='row-actions'><button type='button' class='mark-read'>Mark read</button>"
        + (f"<a href='{esc(open_url)}' target='_blank' rel='noopener'>Open on InsightsIAS →</a>" if open_url else "") +
        "</div></article>"
    )


def render_insights_page(day_str, info, today_str, root_page, cal=None, sync=None):
    """Dedicated InsightsIAS prelims page (root_page=True writes insights.html at the site root)."""
    topics = []
    for t in info.get("topics", []):
        t = dict(t)
        t.setdefault("d", day_str)
        t.setdefault("u", info.get("url", ""))
        topics.append(t)
    if root_page:
        home, pib_home, ins_home, all_link, quiz_home, arch = (
            "index.html", "pib.html", "insights.html", "insights/index.html", "quiz.html", "archive/index.html")
    else:
        home, pib_home, ins_home, all_link, quiz_home, arch = (
            "../index.html", "../pib.html", "../insights.html", "index.html", "../quiz.html", "../archive/index.html")
    pretty = datetime.strptime(day_str, "%Y-%m-%d").strftime("%A, %d %B %Y")
    if day_str == today_str:
        note = "Prelims-only notes from today's InsightsIAS daily current affairs. Only Prelims in Focus and Mapping are copied."
    else:
        note = (f"<b>Today's InsightsIAS post is not out yet.</b> This is the latest, from {esc(day_pretty(day_str))}. "
                "Only Prelims in Focus and Mapping are copied.")
    parts = [
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        f"<title>InsightsIAS Prelims — {esc(day_pretty(day_str))}</title>",
        f"<style>{CSS}</style></head><body><div class='wrap'>",
        "<header><div class='kicker'>UPSC Daily · InsightsIAS</div>",
        f"<h1>InsightsIAS Prelims</h1><div class='date'>{esc(pretty)} · {len(topics)} topics</div>",
        sync_widget(sync, "sync/status.json" if root_page else "../sync/status.json"),
        f"<nav><a href='{home}'>Today</a><a href='{pib_home}'>PIB</a><a href='{ins_home}'>Insights</a><a href='{quiz_home}'>Quiz</a><a href='{arch}'>Archive</a></nav>",
        "</header>",
        "<div class='layout'><main class='main'>",
        f"<p class='pib-note'>{note} <a href='{esc(info.get('url', ''))}' target='_blank' rel='noopener'>Open the full post on InsightsIAS →</a></p>",
        "<div class='insights' id='ins'><div class='bar'><div class='row'>",
        "<input id='ins-q' type='search' placeholder='Search these prelims notes: keyword, scheme, place…' aria-label='Search InsightsIAS prelims notes'>",
        "<select id='ins-group' aria-label='Filter by section'></select>",
        "<button type='button' id='ins-hide' aria-pressed='false'>Hide read</button>",
        f"</div><div class='bar-status' id='ins-status'>Showing {len(topics)} of {len(topics)} topics</div></div>",
        "<div id='ins-view'>",
        "".join(topic_card(t, with_day=False) for t in topics),
        "</div></div>",
        f"<script>{INSIGHTS_JS}</script>",
        "</main>",
        ("<aside class='side'>" + cal + "</aside>") if cal else "",
        "</div>",
        "<footer>InsightsIAS Prelims notes are copied from the daily current affairs post on insightsonindia.com for personal reading. "
        f"<a href='{home}'>Today</a> · <a href='{pib_home}'>PIB</a> · <a href='{all_link}'>All Insights days</a> · "
        f"<a href='{quiz_home}'>Quiz</a> · <a href='{arch}'>Archive</a></footer>",
        "</div></body></html>",
    ]
    return "\n".join(p for p in parts if p)


def render_insights_index(days, today_str, cal=None, sync=None):
    """All stored InsightsIAS prelims notes: search, day and section filter, sort, read marks."""
    all_topics = []
    for d in days:
        info = days[d]
        for t in info.get("topics", []):
            t = dict(t)
            t["d"] = d
            t["u"] = info.get("url", "")
            all_topics.append(t)
    parts = [
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        "<title>UPSC Daily — InsightsIAS Prelims Archive</title>",
        f"<style>{CSS}</style></head><body><div class='wrap'>",
        "<header><div class='kicker'>UPSC Daily · InsightsIAS</div>",
        f"<h1>All InsightsIAS Prelims Notes</h1><div class='date'>{len(all_topics)} topics from {len(days)} day(s)</div>",
        sync_widget(sync, "../sync/status.json"),
        "<nav><a href='../index.html'>Today</a><a href='../pib.html'>PIB</a><a href='../insights.html'>Insights</a><a href='../quiz.html'>Quiz</a><a href='../archive/index.html'>Archive</a></nav>",
        "</header>",
        "<div class='layout'><main class='main'>",
        "<div class='insights' id='ins'><div class='bar'><div class='row'>",
        "<input id='ins-q' type='search' placeholder='Search all prelims notes: keyword, scheme, place…' aria-label='Search InsightsIAS prelims notes'>",
        "<select id='ins-day' aria-label='Filter by day'></select>",
        "<select id='ins-group' aria-label='Filter by section'></select>",
        "<select id='ins-sort' aria-label='Sort notes'><option value='new'>Newest day first</option><option value='old'>Oldest day first</option><option value='az'>Title A–Z</option></select>",
        "<button type='button' id='ins-hide' aria-pressed='false'>Hide read</button>",
        f"</div><div class='bar-status' id='ins-status'>Showing {len(all_topics)} of {len(all_topics)} topics</div></div>",
        "<div id='ins-view'>",
        "".join(topic_card(t, with_day=True) for t in all_topics),
        "</div></div>",
        f"<script>{INSIGHTS_JS}</script>",
        "</main>",
        ("<aside class='side'>" + cal + "</aside>") if cal else "",
        "</div>",
        "<footer>InsightsIAS Prelims notes are copied from the daily current affairs post on insightsonindia.com for personal reading. "
        "<a href='../index.html'>Today</a> · <a href='../pib.html'>PIB</a> · <a href='../insights.html'>Latest day</a> · "
        "<a href='../quiz.html'>Quiz</a> · <a href='../archive/index.html'>Archive</a></footer>",
        "</div></body></html>",
    ]
    return "\n".join(p for p in parts if p)


def quiz_card(q, i):
    opts = []
    for k in "abcd":
        opts.append(
            f"<label class='opt' data-k='{k}'><input type='radio' name='q{i}' value='{k}'>"
            f"<span class='ltr'>{k.upper()}</span><span class='otxt'>{q.get(k, '')}</span></label>")
    parts_html = "".join(f"<div class='qpart'>{p}</div>" for p in (q.get("parts") or []))
    prompt = f"<div class='qprompt'>{q['prompt']}</div>" if q.get("prompt") else ""
    return (
        f"<div class='q' data-i='{i}' data-ans='{q['ans']}' data-pos='{fmt_mark(q.get('pos', 1))}' data-neg='{fmt_mark(q.get('neg', 0))}'>"
        f"<div class='qnum'>Question {i + 1}</div>"
        f"<div class='qtext'>{q.get('q', '')}</div>{parts_html}{prompt}"
        f"<div class='opts'>{''.join(opts)}</div>"
        "<div class='qa'><button type='button' class='reveal'>Show answer</button><span class='qres' aria-live='polite'></span></div>"
        f"<div class='expl' hidden><div class='ansline'>Correct answer: {q['ans'].upper()}</div>{q.get('expl', '')}</div>"
        "</div>"
    )


def render_quiz_page(day_str, info, today_str, root_page, cal=None, sync=None):
    """Dedicated page for one InsightsIAS daily quiz with instant solutions."""
    if root_page:
        home, pib_home, ins_home, quiz_home, quiz_all, arch = (
            "index.html", "pib.html", "insights.html", "quiz.html", "quiz/index.html", "archive/index.html")
    else:
        home, pib_home, ins_home, quiz_home, quiz_all, arch = (
            "../index.html", "../pib.html", "../insights.html", "../quiz.html", "index.html", "../archive/index.html")
    qs = info.get("questions") or []
    tl = int(info.get("time_limit") or 0)
    pretty = datetime.strptime(day_str, "%Y-%m-%d").strftime("%A, %d %B %Y")
    if day_str == today_str:
        note = "Today's InsightsIAS daily prelims quiz. Pick an option, then submit to see your score and full solutions."
    else:
        note = (f"<b>Today's quiz is not out yet.</b> This is the latest quiz, from {esc(day_pretty(day_str))}. "
                "Pick an option, then submit to see your score and full solutions.")
    timer_text = ("%d:%02d" % (tl // 60, tl % 60)) if tl else "No time limit"
    parts = [
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        f"<title>InsightsIAS Daily Quiz — {esc(day_pretty(day_str))}</title>",
        f"<style>{CSS}</style></head><body><div class='wrap'>",
        "<header><div class='kicker'>UPSC Daily · Quiz</div>",
        f"<h1>InsightsIAS Daily Quiz</h1><div class='date'>{esc(pretty)} · {len(qs)} questions</div>",
        sync_widget(sync, "sync/status.json" if root_page else "../sync/status.json"),
        f"<nav><a href='{home}'>Today</a><a href='{pib_home}'>PIB</a><a href='{ins_home}'>Insights</a><a href='{quiz_home}'>Quiz</a><a href='{arch}'>Archive</a></nav>",
        "</header>",
        "<div class='layout'><main class='main'>",
        f"<p class='pib-note'>{note} <a href='{esc(info.get('url', ''))}' target='_blank' rel='noopener'>Open on InsightsIAS →</a></p>",
        f"<div class='quizbox' id='quiz' data-day='{esc(day_str)}' data-tl='{tl}'>",
        "<div class='quizbar'>",
        f"<span class='timer' id='quiz-timer'>{timer_text}</span>",
        "<button type='button' class='submit' id='quiz-submit'>Submit answers</button>",
        "<span class='qres' id='quiz-status'></span>",
        "</div>",
        "<div id='quiz-result' hidden></div>",
        "<p class='pib-note' id='quiz-best'></p>",
        "<div id='quiz-view'>",
        "".join(quiz_card(q, i) for i, q in enumerate(qs)),
        "</div></div>",
        f"<script>{QUIZ_JS}</script>",
        "</main>",
        ("<aside class='side'>" + cal + "</aside>") if cal else "",
        "</div>",
        "<footer>Quiz questions and solutions are copied from the InsightsIAS daily prelims quiz on insightsonindia.com for personal practice. Scores are saved on this device only. "
        f"<a href='{home}'>Today</a> · <a href='{pib_home}'>PIB</a> · <a href='{quiz_home}'>Quiz</a> · "
        f"<a href='{quiz_all}'>All quizzes</a> · <a href='{arch}'>Archive</a></footer>",
        "</div></body></html>",
    ]
    return "\n".join(p for p in parts if p)


def render_quiz_index(days, today_str, cal=None, sync=None):
    """All stored quizzes with your saved scores."""
    lis = []
    for d in days:
        n = len(days[d].get("questions") or [])
        dt = datetime.strptime(d, "%Y-%m-%d")
        lis.append(f"<li data-day='{esc(d)}'><a href='{esc(d)}.html'>{dt.strftime('%A, %d %B %Y')}"
                   f"<span><b class='qbest' data-qday='{esc(d)}'>{n} questions</b></span></a></li>")
    parts = [
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        "<title>UPSC Daily — InsightsIAS Quiz Archive</title>",
        f"<style>{CSS}</style></head><body><div class='wrap'>",
        "<header><div class='kicker'>UPSC Daily · Quiz</div>",
        f"<h1>InsightsIAS Daily Quizzes</h1><div class='date'>{len(days)} quiz(zes) stored</div>",
        sync_widget(sync, "../sync/status.json"),
        "<nav><a href='../index.html'>Today</a><a href='../pib.html'>PIB</a><a href='../insights.html'>Insights</a><a href='../quiz.html'>Quiz</a><a href='../archive/index.html'>Archive</a></nav>",
        "</header>",
        "<div class='layout'><main class='main'>",
        "<input id='quiz-filter' type='search' placeholder='Search quizzes by date…' aria-label='Search quizzes' style=\"width:100%;font:15px/1.4 -apple-system,'Segoe UI',Arial,sans-serif;padding:9px 10px;border:1px solid #d8d3c8;border-radius:8px;margin-top:14px\">",
        f"<ul class='archive' id='quiz-list'>{''.join(lis) or '<li><a>No quizzes stored yet</a></li>'}</ul>",
        "<h2>Your scores <span>· saved on this device</span></h2>",
        "<div id='quiz-history'></div>",
        "<div class='row-actions'><button type='button' id='quiz-history-clear'>Clear my scores</button></div>",
        f"<script>{QUIZ_LIST_JS}</script>",
        "</main>",
        ("<aside class='side'>" + cal + "</aside>") if cal else "",
        "</div>",
        "<footer>Quizzes and solutions are copied from the InsightsIAS daily prelims quiz on insightsonindia.com for personal practice. "
        "<a href='../index.html'>Today</a> · <a href='../pib.html'>PIB</a> · <a href='../insights.html'>Insights</a> · "
        "<a href='../quiz.html'>Latest quiz</a> · <a href='../archive/index.html'>Archive</a></footer>",
        "</div></body></html>",
    ]
    return "\n".join(p for p in parts if p)


def write_archive_index(today_str, wire_days=None, curated=None, sync=None):
    os.makedirs(ARCHIVE, exist_ok=True)
    days = set()
    for fn in os.listdir(ARCHIVE):
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}\.html", fn):
            days.add(fn[:-5])
    for d in (wire_days or {}):
        days.add(d)
    days = sorted([d for d in days if d < today_str], reverse=True)
    lis = []
    for d in days[:180]:
        label = ""
        items = (wire_days or {}).get(d) or []
        cur = (curated or {}).get(d) or {}
        if cur.get("mode") == "llm":
            label = f"{len(cur.get('stories') or [])} Smart stories · {len(items)} raw items"
        elif items:
            label = f"{len(items)} raw items"
        else:
            try:
                html_txt = open(os.path.join(ARCHIVE, d + ".html"), encoding="utf-8").read()
                label = f"{html_txt.count('<article>')} stories"
            except Exception:
                label = ""
        dt = datetime.strptime(d, "%Y-%m-%d")
        lis.append(f"<li><a href='{d}.html'>{dt.strftime('%A, %d %B %Y')}<span>{esc(label)}</span></a></li>")
    page = (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>UPSC Daily — Archive</title><style>{CSS}</style></head><body><div class='wrap'>"
        "<header><div class='kicker'>UPSC Daily</div><h1>Archive</h1>"
        "<div class='date'>Every past edition</div>"
        + sync_widget(sync, "../sync/status.json") +
        "<nav><a href='../index.html'>Today</a><a href='../pib.html'>PIB</a><a href='../insights.html'>Insights</a><a href='../quiz.html'>Quiz</a><a href='index.html'>Archive</a></nav></header>"
        f"<ul class='archive'>{''.join(lis) or '<li><a>No editions yet</a></li>'}</ul>"
        "</div></body></html>"
    )
    with open(os.path.join(ARCHIVE, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)


def main():
    now = datetime.now(timezone.utc)
    now_ist = now.astimezone(IST)
    today = now_ist
    today_str = today.strftime("%Y-%m-%d")
    now_ts = int(now.timestamp())
    cfg = load_config()
    for d in (WIRE_DATA, WIRE_CURATED, SYNC_DIR, ARCHIVE, PIB_DIR, INSIGHTS_DIR, QUIZ_DIR):
        os.makedirs(d, exist_ok=True)

    prev_sync = load_sync_status()
    sources = cfg.get("sources", [])
    print("Syncing sources (multi-source wire)…")
    results = {}
    with ThreadPoolExecutor(6) as ex:
        futs = {s["id"]: ex.submit(run_source, s, cfg, now_ts, today_str) for s in sources if s.get("enabled", True)}
        for sid, fut in futs.items():
            try:
                results[sid] = fut.result()
            except Exception as e:  # noqa
                results[sid] = {"ok": False, "items": [], "errors": [short_err(e)], "ms": 0}

    wire_days = load_wire_days()
    rows, pib_fetched = [], {}
    for s in sources:
        sid, name = s["id"], s.get("name", s["id"])
        if not s.get("enabled", True):
            rows.append({"id": sid, "name": name, "off": True, "kind": s.get("kind", "")})
            print(f"  - {name}: off (sources.json)")
            continue
        res = results.get(sid) or {"ok": False, "items": [], "errors": ["no result"], "ms": 0}
        items, local = [], set()
        for it in res.get("items") or []:
            if it.get("i") and it["i"] not in local:
                local.add(it["i"])
                items.append(it)
        if sid == "pib" and res.get("pib_items"):
            for pit in res["pib_items"]:
                pib_fetched.setdefault(pit.get("d") or today_str, []).append(pit)
        added = add_wire_items(wire_days, today_str, items)
        rows.append({"id": sid, "name": name, "ok": bool(res.get("ok")), "fetched": len(items),
                     "new": len(added), "errors": res.get("errors") or [], "note": res.get("note", ""),
                     "ms": res.get("ms", 0), "kind": s.get("kind", "")})
        errtxt = "; ".join(res.get("errors") or [])
        print(f"  {'OK' if res.get('ok') else 'FAILED'} {name}: {len(items)} fetched, {len(added)} new"
              + (f" ({errtxt})" if errtxt else ""))

    # Save PIB items to the existing PIB store, bucketed by their IST publish day.
    for d, its in pib_fetched.items():
        save_pib_items(d, its)

    # Backfill PIB publish times for stored days that still lack them.
    pib_days = load_pib_days()
    for d, its in list(pib_days.items()):
        if any(not it.get("p") for it in its):
            n = enrich_pib(its, limit=30)
            if n:
                write_pib_day(d, its)
    pib_days = load_pib_days()

    wire_days = load_wire_days()
    print("AI curation…")
    curated, llm_info, changed_days = curate_days(cfg, wire_days, today_str, now_ist, prev_sync)
    sync = build_sync_status(cfg, rows, llm_info, pib_days, curated, wire_days, today_str, now_ist, prev_sync)
    write_json(SYNC_STATUS, sync)
    print(f"Sync status: {sync['sources_ok']}/{sync['sources_total']} sources OK · AI mode {sync['llm'].get('mode', 'fallback')}")

    if pib_days:
        pib_day = today_str if today_str in pib_days else next(iter(pib_days))
        pib_show = pib_days[pib_day]
    else:
        pib_day, pib_show = today_str, []

    ins_days = fetch_insights_days()
    if ins_days:
        ins_day = today_str if today_str in ins_days else next(iter(ins_days))
        ins_show = ins_days[ins_day]
    else:
        ins_day, ins_show = today_str, None

    quiz_days = fetch_quiz_days()
    if quiz_days:
        quiz_day = today_str if today_str in quiz_days else next(iter(quiz_days))
        quiz_show = quiz_days[quiz_day]
    else:
        quiz_day, quiz_show = today_str, None

    # PIB pages are rebuilt on every run so the PIB section never goes empty.
    for d, items in pib_days.items():
        cal = pib_calendar(pib_days, lambda dd: dd + ".html", today_str, "<a href='index.html'>All PIB days →</a>")
        with open(os.path.join(PIB_DIR, d + ".html"), "w", encoding="utf-8") as f:
            f.write(render_pib_page(items, d, today_str, False, cal, sync))
    if pib_days:
        cal = pib_calendar(pib_days, lambda dd: "pib/" + dd + ".html", today_str,
                           "<a href='pib/index.html'>All PIB days →</a>")
        with open(os.path.join(ROOT, "pib.html"), "w", encoding="utf-8") as f:
            f.write(render_pib_page(pib_show, pib_day, today_str, True, cal, sync))
        cal = pib_calendar(pib_days, lambda dd: dd + ".html", today_str, "<a href='../pib.html'>Latest PIB →</a>")
        with open(os.path.join(PIB_DIR, "index.html"), "w", encoding="utf-8") as f:
            f.write(render_pib_index(pib_days, today_str, cal, sync))
        print(f"PIB pages: pib.html ({pib_day}, {len(pib_show)} releases) · {len(pib_days)} day(s) stored")
    else:
        print("PIB: nothing fetched yet and nothing stored.")

    # InsightsIAS prelims pages.
    if ins_days:
        ins_counts = {d: len(v.get("topics") or []) for d, v in ins_days.items()}
        for d in ins_days:
            cal = calendar_html(ins_counts, lambda dd: dd + ".html", "Insights calendar", today_str,
                                "<a href='index.html'>All Insights days →</a>")
            with open(os.path.join(INSIGHTS_DIR, d + ".html"), "w", encoding="utf-8") as f:
                f.write(render_insights_page(d, ins_days[d], today_str, False, cal, sync))
        cal = calendar_html(ins_counts, lambda dd: "insights/" + dd + ".html", "Insights calendar", today_str,
                            "<a href='insights/index.html'>All Insights days →</a>")
        with open(os.path.join(ROOT, "insights.html"), "w", encoding="utf-8") as f:
            f.write(render_insights_page(ins_day, ins_show, today_str, True, cal, sync))
        cal = calendar_html(ins_counts, lambda dd: dd + ".html", "Insights calendar", today_str,
                            "<a href='../insights.html'>Latest day →</a>")
        with open(os.path.join(INSIGHTS_DIR, "index.html"), "w", encoding="utf-8") as f:
            f.write(render_insights_index(ins_days, today_str, cal, sync))
        print(f"Insights pages: insights.html ({ins_day}, {len(ins_show.get('topics') or [])} topics) · {len(ins_days)} day(s) stored")
    else:
        print("InsightsIAS: no prelims notes stored yet.")

    # Quiz pages.
    if quiz_days:
        quiz_counts = {d: len(v.get("questions") or []) for d, v in quiz_days.items()}
        for d in quiz_days:
            cal = calendar_html(quiz_counts, lambda dd: dd + ".html", "Quiz calendar", today_str,
                                "<a href='index.html'>All quizzes →</a>")
            with open(os.path.join(QUIZ_DIR, d + ".html"), "w", encoding="utf-8") as f:
                f.write(render_quiz_page(d, quiz_days[d], today_str, False, cal, sync))
        cal = calendar_html(quiz_counts, lambda dd: "quiz/" + dd + ".html", "Quiz calendar", today_str,
                            "<a href='quiz/index.html'>All quizzes →</a>")
        with open(os.path.join(ROOT, "quiz.html"), "w", encoding="utf-8") as f:
            f.write(render_quiz_page(quiz_day, quiz_show, today_str, True, cal, sync))
        cal = calendar_html(quiz_counts, lambda dd: dd + ".html", "Quiz calendar", today_str,
                            "<a href='../quiz.html'>Latest quiz →</a>")
        with open(os.path.join(QUIZ_DIR, "index.html"), "w", encoding="utf-8") as f:
            f.write(render_quiz_index(quiz_days, today_str, cal, sync))
        print(f"Quiz pages: quiz.html ({quiz_day}, {len(quiz_show.get('questions') or [])} questions) · {len(quiz_days)} day(s) stored")
    else:
        print("Quiz: no quizzes stored yet.")

    # Reader pages: the home page for today, then one archive page per stored wire day.
    wcfg = cfg.get("wire") or {}
    archive_days = max(1, int(wcfg.get("archive_days", 60)))
    cal_main = (pib_calendar(pib_days, lambda dd: "pib/" + dd + ".html", today_str,
                             "<a href='pib/index.html'>All PIB days →</a>") if pib_days else "")
    cal_arch = (pib_calendar(pib_days, lambda dd: "../pib/" + dd + ".html", today_str,
                             "<a href='../pib/index.html'>All PIB days →</a>") if pib_days else "")
    payload_main = build_wire_payload(today_str, wire_days, curated, cfg, today_str, True)
    day_page = render_page(today, today_str, True, pib_show, pib_day, ins_show, ins_day,
                           quiz_show, quiz_day, cal_main, payload_main, sync)
    with open(os.path.join(ROOT, "index.html"), "w", encoding="utf-8") as f:
        f.write(day_page)

    # Past days get one archive page each. A day page is written once (when the day is over),
    # and rewritten only if its AI curation changes later, so the repo does not grow every run.
    wire_days = load_wire_days()
    past_days = [d for d in sorted(wire_days, reverse=True) if d < today_str][:archive_days]
    for d in past_days:
        apath = os.path.join(ARCHIVE, d + ".html")
        if d not in changed_days and os.path.exists(apath):
            continue
        try:
            dobj = datetime.strptime(d, "%Y-%m-%d").replace(tzinfo=IST)
        except Exception:
            continue
        payload = build_wire_payload(d, wire_days, curated, cfg, today_str, False)
        with open(apath, "w", encoding="utf-8") as f:
            f.write(render_page(dobj, today_str, False, pib_days.get(d, []), d,
                                ins_days.get(d) if ins_days else None, d,
                                quiz_days.get(d) if quiz_days else None, d,
                                cal_arch, payload, sync))
    write_archive_index(today_str, wire_days, curated, sync)

    tcur = curated.get(today_str) or {}
    print(f"\nEdition {today_str}: {len(wire_days.get(today_str) or [])} raw wire items · "
          f"{len(tcur.get('stories') or [])} Smart stories ({tcur.get('mode', 'fallback')}) · "
          f"{len(pib_show)} PIB releases (PIB day {pib_day})")


if __name__ == "__main__":
    main()
