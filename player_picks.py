#!/usr/bin/env python3
"""Player prop picks - recency-weighted past performance vs. current lines.
Writes data/picks.json. Quota-aware: stops when The Odds API remaining < SAFETY."""
import json, os, math, time, statistics, datetime
import requests

DATA_DIR = "data"
os.makedirs(DATA_DIR, exist_ok=True)
S = requests.Session()
S.headers.update({"User-Agent": "Mozilla/5.0 (nfl-demo picks)"})
KEY = os.environ.get("ODDS_API_KEY", "")
SEASON = "2026"
SAFETY = 40
BOOKS = "draftkings,fanduel"

# (display name, ESPN search name, markets to price)
WATCHLIST = [
    ("Patrick Mahomes",   "Patrick Mahomes",   ["passing_yards", "pass_tds"]),
    ("Jalen Hurts",       "Jalen Hurts",       ["rushing_yards", "rushing_tds"]),
    ("Josh Allen",        "Josh Allen",        ["rushing_yards", "rushing_tds"]),
    ("Lamar Jackson",     "Lamar Jackson",     ["rushing_yards", "rushing_tds"]),
    ("Justin Jefferson",  "Justin Jefferson",  ["receiving_yards", "receptions"]),
    ("Ja'Marr Chase",     "JaMarr Chase",      ["receiving_yards", "receptions"]),
    ("CeeDee Lamb",       "Ceedee Lamb",       ["receiving_yards", "receptions"]),
    ("Amon-Ra St. Brown", "Amon-Ra St. Brown", ["receiving_yards", "receptions"]),
    ("Breece Hall",       "Breece Hall",       ["rushing_yards", "receptions"]),
    ("Bijan Robinson",    "Bijan Robinson",    ["rushing_yards", "receptions"]),
    ("James Cook",        "James Cook",        ["rushing_yards", "receptions"]),
    ("Puka Nacua",        "Puka Nacua",        ["receiving_yards", "receptions"]),
]

MARKET_LABEL = {
    "passing_yards": "Pass Yds", "rushing_yards": "Rush Yds",
    "receiving_yards": "Rec Yds", "receptions": "Receptions",
    "pass_tds": "Pass TDs", "rushing_tds": "Rush TDs",
    "receiving_tds": "Rec TDs",
}
STAT_KEY = {
    "passing_yards": "passYds", "rushing_yards": "rushYds",
    "receiving_yards": "recYds", "receptions": "rec",
    "pass_tds": "passTD", "rushing_tds": "rushTD",
    "receiving_tds": "recTD",
}

def save(name, obj):
    p = os.path.join(DATA_DIR, name)
    with open(p, "w") as f:
        json.dump(obj, f, default=str)
    print(" wrote %s (%d KB)" % (p, os.path.getsize(p) // 1024))

def get(url, **kw):
    for a in range(3):
        try:
            r = S.get(url, timeout=30, **kw)
            if r.status_code == 200:
                return r
            print(" %s -> HTTP %s" % (url, r.status_code))
        except requests.RequestException as e:
            print(" %s -> %s" % (url, e))
        time.sleep(2 * (a + 1))
    return None

def remaining(r):
    try:
        return int(r.headers.get("x-requests-remaining", -1))
    except ValueError:
        return -1

def odds_player_ids():
    cache = os.path.join(DATA_DIR, "odds_players.json")
    if os.path.exists(cache):
        with open(cache) as f:
            return json.load(f)
    r = get("https://api.the-odds-api.com/v4/sports/americanfootball_nfl/players/americanfootball_nfl/", params={"apiKey": KEY})
    if not r:
        return {}
    out = {}
    for p in r.json():
        out[p.get("full_name", "").lower()] = p.get("id")
    save("odds_players.json", out)
    return out

def espn_id(name):
    r = get("https://sports.core.api.espn.com/v2/sports/football/leagues/nfl/athletes",
            params={"search": name, "limit": 3})
    if not r:
        return None
    items = r.json().get("items", [])
    if not items:
        return None
    ref = items[0].get("$ref", "")
    return ref.rstrip("/").split("/")[-1] or items[0].get("id")

def gamelog(eid):
    r = get("https://sports.core.api.espn.com/v2/sports/football/leagues/nfl/athletes/%s/gamelog" % eid,
            params={"season": SEASON, "limit": 100})
    if not r:
        return []
    out = []
    for it in r.json().get("items", []):
        st = it.get("statistics", {})
        names = st.get("names", [])
        stats = {}
        for blk in st.get("athletes", []):
            for n, v in zip(names, blk.get("stats", [])):
                stats[n] = v
        out.append(stats)
    return out

def project(vals):
    v = [x for x in vals[-5:] if isinstance(x, (int, float))]
    if len(v) < 3:
        return None, None, v
    w = list(range(1, len(v) + 1))
    proj = sum(x * wi for x, wi in zip(v, w)) / sum(w)
    sd = max(statistics.pstdev(v), proj * 0.25, 1)
    return proj, sd, v

def p_over(proj, sd, line):
    z = (proj - line) / sd
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))

def best_line(player_id, market):
    r = get("https://api.the-odds-api.com/v4/sports/americanfootball_nfl/players/%s/props/%s/odds/" % (player_id, market),
            params={"apiKey": KEY, "regions": "us", "markets": market, "bookmakers": BOOKS})
    if not r:
        return None, -1
    best = None
    for bk in r.json():
        for mkt in bk.get("markets", []):
            for o in mkt.get("outcomes", []):
                if o.get("point") is None:
                    continue
                if not best or o["price"] > best["price"]:
                    best = {"price": o["price"], "book": bk.get("title"), "point": o["point"]}
    return best, remaining(r)

def main():
    if not KEY:
        print("ODDS_API_KEY not set - aborting")
        return
    ids = odds_player_ids()
    picks = []
    stop = False
    for display, espn_name, markets in WATCHLIST:
        if stop:
            break
        pid = ids.get(espn_name.lower())
        if not pid:
            print(" no odds-api id for %s" % display)
            continue
        eid = espn_id(espn_name)
        if not eid:
            print(" no espn id for %s" % display)
            continue
        logs = gamelog(eid)
        for market in markets:
            key = STAT_KEY[market]
            vals = [l.get(key) for l in logs if l.get(key) is not None]
            proj, sd, used = project(vals)
            if proj is None:
                continue
            best, rem = best_line(pid, market)
            if not best:
                continue
            line = best["point"]
            side = "OVER" if proj > line else "UNDER"
            p = p_over(proj, sd, line) if side == "OVER" else 1 - p_over(proj, sd, line)
            implied = 1 / best["price"]
            edge = p - implied
            picks.append({
                "player": display, "market": MARKET_LABEL.get(market, market),
                "line": line, "side": side, "proj": round(proj, 1),
                "sd": round(sd, 1), "p_win": round(p, 3),
                "book": best["book"], "odds": best["price"],
                "implied": round(implied, 3), "edge": round(edge, 3),
                "games": len(used), "last5": used,
            })
            print(" %s %s: line %s -> %s P=%.2f edge=%+.2f" % (display, market, line, side, p, edge))
            if rem >= 0 and rem < SAFETY:
                print(" quota guard: %d remaining, stopping" % rem)
                stop = True
                break
    picks.sort(key=lambda x: x["p_win"] * (1 + max(x["edge"], 0)), reverse=True)
    save("picks.json", {"generated_at": datetime.datetime.utcnow().isoformat() + "Z", "picks": picks})

if __name__ == "__main__":
    main()
