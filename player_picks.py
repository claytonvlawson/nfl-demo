#!/usr/bin/env python3
"""Player prop picks - recency-weighted past performance vs. current lines.
Lines come from The Odds API event-odds endpoint (player props per game).
Writes data/picks.json."""
import json, os, math, time, statistics, datetime
import requests

DATA_DIR = "data"
os.makedirs(DATA_DIR, exist_ok=True)
S = requests.Session()
S.headers.update({"User-Agent": "Mozilla/5.0 (nfl-demo picks)"})
KEY = os.environ.get("ODDS_API_KEY", "")
SEASON = "2026"
SAFETY = 25
SPORT = "americanfootball_nfl"
BOOKS = "draftkings,fanduel"
MARKETS = "player_pass_yds,player_rush_yds,player_receiving_yds,player_receptions"

# (display name, ESPN search name, markets)
WATCHLIST = [
    ("Patrick Mahomes",   "Patrick Mahomes",   ["player_pass_yds"]),
    ("Jalen Hurts",       "Jalen Hurts",       ["player_rush_yds"]),
    ("Josh Allen",        "Josh Allen",        ["player_rush_yds"]),
    ("Lamar Jackson",     "Lamar Jackson",     ["player_rush_yds"]),
    ("Justin Jefferson",  "Justin Jefferson",  ["player_receiving_yds", "player_receptions"]),
    ("Ja'Marr Chase",     "JaMarr Chase",      ["player_receiving_yds", "player_receptions"]),
    ("CeeDee Lamb",       "Ceedee Lamb",       ["player_receiving_yds", "player_receptions"]),
    ("Amon-Ra St. Brown", "Amon-Ra St. Brown", ["player_receiving_yds", "player_receptions"]),
    ("Breece Hall",       "Breece Hall",       ["player_rush_yds", "player_receptions"]),
    ("Bijan Robinson",    "Bijan Robinson",    ["player_rush_yds", "player_receptions"]),
    ("James Cook",        "James Cook",        ["player_rush_yds", "player_receptions"]),
    ("Puka Nacua",        "Puka Nacua",        ["player_receiving_yds", "player_receptions"]),
]

MARKET_LABEL = {
    "player_pass_yds": "Pass Yds", "player_rush_yds": "Rush Yds",
    "player_receiving_yds": "Rec Yds", "player_receptions": "Receptions",
}
STAT_KEY = {
    "player_pass_yds": "passYds", "player_rush_yds": "rushYds",
    "player_receiving_yds": "recYds", "player_receptions": "rec",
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
            print(" %s -> HTTP %s: %s" % (url, r.status_code, r.text[:200]))
        except requests.RequestException as e:
            print(" %s -> %s" % (url, e))
        time.sleep(2 * (a + 1))
    return None

def remaining(r):
    try:
        return int(r.headers.get("x-requests-remaining", -1))
    except ValueError:
        return -1

def collect_lines():
    """1 events call + 1 event-odds call per game -> {(market, player): best line}"""
    r = get("https://api.the-odds-api.com/v4/sports/%s/events/" % SPORT, params={"apiKey": KEY})
    if not r:
        return {}, -1
    events = r.json()
    lines = {}
    markets = MARKETS.split(",")
    for ev in events:
        url = "https://api.the-odds-api.com/v4/sports/%s/events/%s/odds" % (SPORT, ev.get("id"))
        params = {"apiKey": KEY, "regions": "us", "markets": ",".join(markets),
                  "bookmakers": BOOKS, "oddsFormat": "decimal"}
        r = None
        for _ in range(5):
            try:
                resp = S.get(url, params=params, timeout=30)
            except requests.RequestException:
                break
            if resp.status_code == 200:
                r = resp
                break
            if resp.status_code == 422 and "Invalid markets" in resp.text:
                bad = resp.text.split("Invalid markets:")[1].split('"')[0].split(",")
                bad = [m.strip() for m in bad if m.strip() in markets]
                if bad:
                    markets = [m for m in markets if m not in bad]
                    print(" dropped invalid market(s): %s" % ", ".join(bad))
                    continue
            break
        if not r:
            print(" ev %s: no response" % str(ev.get("id",""))[:8])
            continue
        data = r.json()
        print(" ev %s: type=%s" % (str(ev.get("id",""))[:8], type(data).__name__))
        if isinstance(data, dict) and "markets" in data:
            data = [data]
        if not isinstance(data, list):
            print(" ev %s DICT: %s" % (str(ev.get("id",""))[:8], str(data)[:200]))
            continue
        print(" ev %s: %d books" % (str(ev.get("id",""))[:8], len(data)))
        for bk in data:
            if not isinstance(bk, dict):
                continue
            for mkt in bk.get("markets", []):
                for o in mkt.get("outcomes", []):
                    if o.get("point") is None or o.get("price") is None:
                        continue
                    k = (mkt.get("key"), (o.get("name") or "").lower())
                    if k not in lines or o["price"] > lines[k]["price"]:
                        lines[k] = {"price": o["price"], "book": bk.get("title"), "point": o["point"]}
        rem = remaining(r)
        if 0 <= rem < SAFETY:
            print(" quota guard: %d remaining" % rem)
            break
    return lines, remaining(r) if r else -1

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

def main():
    if not KEY:
        print("ODDS_API_KEY not set - aborting")
        return
    lines, rem = collect_lines()
    print(" collected %d player lines, %d calls remaining" % (len(lines), rem))
    picks = []
    for display, espn_name, markets in WATCHLIST:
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
            best = lines.get((market, display.lower()))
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
    picks.sort(key=lambda x: x["p_win"] * (1 + max(x["edge"], 0)), reverse=True)
    save("picks.json", {"generated_at": datetime.datetime.utcnow().isoformat() + "Z", "picks": picks})

if __name__ == "__main__":
    main()
