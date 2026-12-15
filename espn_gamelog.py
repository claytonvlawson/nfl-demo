#!/usr/bin/env python3
"""
espn_gamelog.py - per-game stats for the nfl-demo picks pipeline, no API.

  name -> athlete id : ESPN site roster (32 teams), cached in data/espn_ids.json
  per-game stats     : ESPN server-rendered gamelog table (header-driven parser)
  feeds project()/build_picks() in player_picks.py

Smoke test:
    python3 espn_gamelog.py "Patrick Mahomes" --rebuild
    python3 espn_gamelog.py "Justin Jefferson"
"""
import json, os, re, sys, time
import requests

# ---- config -----------------------------------------------------------------
UA        = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                           "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"}
SEASON    = 2026
DATA      = "data"
CACHE_TTL = 7 * 24 * 3600
ROSTER_URL  = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams/%s/roster"
GAMELOG_URL = "https://www.espn.com/nfl/player/gamelog/_/id/%s/%s"

GAMELOG_API = ("https://site.web.api.espn.com/apis/common/v3/sports/"
               "football/nfl/athletes/%s/gamelog")
# ESPN gamelog column name -> our STAT_KEY value (position-specific; pull what exists)
STAT_NAME = {
    "passingYards":   "passYds",
    "rushingYards":   "rushYds",
    "receptions":     "rec",
    "receivingYards": "recYds",
}

# UA as a dict (for header merges)
UA_D = UA if isinstance(UA, dict) else {"User-Agent": UA}
TEAMS = ["ari","atl","bal","buf","car","chi","cin","cle","dal","den","det","gb",
         "hou","ind","jax","kc","lac","lar","lv","mia","min","ne","no","nyg","nyj",
         "phi","pit","sea","sf","tb","ten","wsh"]

# ---- http (player_picks.get is reused on integration) -----------------------
_S = requests.Session()

def get(url, **kw):
    kw["headers"] = {**(UA if isinstance(UA, dict) else {"User-Agent": UA}),
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://www.espn.com/nfl/"}
    r = None
    for i in range(3):
        try:
            r = _S.get(url, timeout=20, **kw)
            if r.status_code == 200:
                return r
            time.sleep(1.5 * (i + 1))
        except requests.RequestException:
            time.sleep(1.5 * (i + 1))
    return r

# ---- helpers ----------------------------------------------------------------
def _norm(s):
    return re.sub(r"\s+", " ", (s or "").strip().lower())

def _num(s):
    s = (s or "").strip().replace(",", "")
    if s in ("", "-", "\u2014", "\u2013"):
        return None
    try:
        return int(s)
    except ValueError:
        try:
            return float(s)
        except ValueError:
            return None

def _date_key(s):
    m = re.search(r"(\d{1,2})/(\d{1,2})", s or "")
    if not m:
        return (0, 0, 0)
    mo, d = int(m.group(1)), int(m.group(2))
    return (SEASON if mo >= 8 else SEASON + 1, mo, d)   # year-bump past Jan playoffs

# ---- 1. name -> athlete id (roster map) -------------------------------------
_ROSTER = None
def _pos_is_offense(idmap, nm):
    """True if the id currently mapped for nm is an offensive player.
    Uses _ROSTER_POS side-index built during build_roster_map."""
    return _ROSTER_POS.get(idmap.get(nm)) in ("offense", "off")


_ROSTER_POS = {}

def build_roster_map(force=False):
    global _ROSTER
    if _ROSTER is not None and not force:
        return _ROSTER
    path = os.path.join(DATA, "espn_ids.json")
    if not force and os.path.exists(path) and (time.time() - os.path.getmtime(path)) < CACHE_TTL:
        try:
            _ROSTER = json.load(open(path)); return _ROSTER
        except Exception:
            pass
    idmap = {}
    _ROSTER_POS.clear()
    for t in TEAMS:
        r = get(ROSTER_URL % t, headers=UA)
        if r is None or r.status_code != 200:
            print("  roster %-4s HTTP %s" % (t, getattr(r, "status_code", "?")))
            continue
        try:
            j = r.json()
        except Exception:
            continue
        for group in j.get("athletes", []):
            pos = (group.get("position") or "").lower()
            if pos == "practicesquad":
                continue  # practice-squadders have no gamelog; never shadow active players
            for a in group.get("items", []):
                nm = _norm(a.get("fullName") or a.get("displayName"))
                if nm and a.get("id") is not None:
                    # prefer offense on name collision (WR/TE/RB/QB over DEF/ST)
                    if nm in idmap and pos not in ("offense", "off") and                        not _pos_is_offense(idmap, nm):
                        continue
                    idmap[nm] = str(a["id"])
                    _ROSTER_POS[idmap[nm]] = pos
        time.sleep(0.2)
    os.makedirs(DATA, exist_ok=True)
    json.dump(idmap, open(path, "w"))
    _ROSTER = idmap
    return idmap

_SUFFIXES = (" ii", " iii", " iv", " v", " jr", " sr")

def _strip_suffix(k):
    """drop trailing roman/jr/sr so 'james cook iii' -> 'james cook'"""
    s = " " + k + " "
    for suf in _SUFFIXES:
        if s.endswith(suf + " "):
            s = s[: -len(suf) - 1] + " "
    return s.strip()


def athlete_id(name):
    idmap = build_roster_map()
    key = _norm(name)
    if key in idmap:
        return idmap[key]
    # suffix-stripped exact match: "james cook" <-> "james cook iii"
    sk = _strip_suffix(key)
    for k, v in idmap.items():
        if _strip_suffix(k) == sk:
            return v
    # last-name fallback (only if unique, to avoid grabbing the wrong namesake)
    last = key.split()[-1] if key else ""
    matches = [v for k, v in idmap.items() if k.split()[-1] == last]
    if len(matches) == 1:
        return matches[0]
    return None

# ---- 2. gamelog table parser ------------------------------------------------
def _games_from(html):
    tables = re.findall(r"<table.*?</table>", html, re.DOTALL)
    best, best_n = None, -1
    for tb in tables:
        if not re.search(r">\s*Date\s*<", tb) or not re.search(r">\s*OPP\s*<", tb):
            continue
        n = tb.count("<td")
        if n > best_n:
            best, best_n = tb, n
    if best is None:
        return []
    trs = re.findall(r"<tr.*?</tr>", best, re.DOTALL)
    header_rows, data_rows = [], []
    for tr in trs:
        if "<td" in tr:
            data_rows.append(tr)
        elif "<th" in tr:
            header_rows.append(tr)
    if not data_rows:
        return []
    colnames = [re.sub(r"<[^>]+>", "", x).strip()
                for x in re.findall(r"<th[^>]*>(.*?)</th>", header_rows[-1], re.DOTALL)]
    index_group = {}
    grow = next((hr for hr in reversed(header_rows) if "colspan" in hr), None)
    if grow is not None:
        idx = 0
        for attrs, inner in re.findall(r"<th([^>]*)>(.*?)</th>", grow, re.DOTALL):
            txt = re.sub(r"<[^>]+>", "", inner).strip()
            cm = re.search(r'colspan="?(\d+)', attrs)
            span = int(cm.group(1)) if cm else 1
            for _ in range(span):
                index_group[idx] = txt
                idx += 1

    def find_col(group_kw, name):
        for i, cn in enumerate(colnames):
            if cn.upper() == name.upper():
                g = index_group.get(i, "").lower()
                if not group_kw or group_kw in g:
                    return i
        return None

    stat_cols = {
        "passYds": find_col("pass", "YDS"),   "passTd": find_col("pass", "TD"),
        "passAtt": find_col("pass", "ATT"),   "passCmp": find_col("pass", "CMP"),
        "rushYds": find_col("rush", "YDS"),   "rushTd": find_col("rush", "TD"),
        "rushCar": find_col("rush", "CAR"),
        "recYds":  find_col("receiv", "YDS"), "rec": find_col("receiv", "REC"),
        "recTd":   find_col("receiv", "TD"),
    }
    games = []
    for tr in data_rows:
        cells = [re.sub(r"<[^>]+>", "", x).strip()
                 for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.DOTALL)]
        if not cells or "/" not in cells[0]:
            continue                            # totals row / junk
        g = {"date": cells[0],
             "opp":  cells[1] if len(cells) > 1 else "",
             "result": cells[2] if len(cells) > 2 else ""}
        for key, ci in stat_cols.items():
            g[key] = _num(cells[ci]) if (ci is not None and ci < len(cells)) else None
        games.append(g)
    games.sort(key=_date_key)
    return games

def _events_from(j):
    """top-level events[], else the largest nested events[] in the tree"""
    evs = j.get("events")
    if isinstance(evs, list) and evs and isinstance(evs[0], dict):
        return evs
    best = []
    def walk(o):
        nonlocal best
        if isinstance(o, dict):
            for k, v in o.items():
                if k == "events" and isinstance(v, list) and v and isinstance(v[0], dict):
                    if len(v) > len(best):
                        best = v
                else:
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(j)
    return best


_GAMELOG_CACHE = {}


def gamelog_games(aid, name=""):
    aid = str(aid)
    if aid in _GAMELOG_CACHE:
        return _GAMELOG_CACHE[aid]
    r = get(GAMELOG_API % aid, headers={**UA_D, "Accept": "application/json"})
    if r is None or r.status_code != 200:
        print("  gamelog %s HTTP %s" % (aid, getattr(r, "status_code", "?")))
        _GAMELOG_CACHE[aid] = []
        return []
    try:
        j = r.json()
    except ValueError:
        print("  gamelog %s bad JSON" % aid)
        return []
    names = j.get("names") or []
    idx = {names[i]: STAT_NAME[names[i]] for i in range(len(names)) if names[i] in STAT_NAME}
    if not idx:
        print("  gamelog %s no mapped columns (names=%s)" % (aid, names[:4]))
        return []
    # ESPN returns gamelog events NEWEST first; every consumer here indexes
    # games[-5:] as "the last five", so normalise to oldest -> newest. The HTML
    # parser sorts by the row's date; the JSON feed has no date, so order by
    # eventId, which climbs with the week inside a season.
    evs = _events_from(j)

    def _eid(e):
        try:
            return int(e.get("eventId"))
        except (TypeError, ValueError):
            return 0

    if evs and _eid(evs[0]) > _eid(evs[-1]):
        evs = list(reversed(evs))

    games = []
    for e in evs:
        st = e.get("stats")
        if not isinstance(st, list) or len(st) != len(names):
            continue
        g = {"eventId": e.get("eventId")}
        for espn, key in idx.items():
            v = st[names.index(espn)]
            g[key] = _num(v)
        games.append(g)
    _GAMELOG_CACHE[aid] = games
    return games

# ---- 3. projection (reference; player_picks.py keeps its own) ---------------
def project(games, stat, n=5):
    vals = [g.get(stat) for g in games[-n:]]
    vals = [v for v in vals if v is not None]
    if not vals:
        return None
    w = list(range(1, len(vals) + 1))
    return round(sum(v * wi for v, wi in zip(vals, w)) / sum(w), 1)

# ---- smoke test -------------------------------------------------------------
if __name__ == "__main__":
    args = sys.argv[1:]
    force = "--rebuild" in args
    names = [a for a in args if not a.startswith("--")] or ["Patrick Mahomes"]
    print("roster map (force=%s)..." % force)
    idmap = build_roster_map(force=force)
    print("  %d players mapped" % len(idmap))
    for name in names:
        aid = athlete_id(name)
        print("\n%s -> id %s" % (name, aid))
        if not aid:
            print("  NOT FOUND in roster map"); continue
        games = gamelog_games(aid, name)
        print("  %d games" % len(games))
        for g in games:
            print("   event %-10s pass=%-4s rush=%-4s rec=%-4s recYds=%-4s" % (
                g.get("eventId"), g.get("passYds"), g.get("rushYds"),
                g.get("rec"), g.get("recYds")))
        for stat in ("passYds", "rushYds", "rec", "recYds"):
            print("    project %-8s = %s" % (stat, project(games, stat)))
