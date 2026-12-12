#!/usr/bin/env python3
"""Player prop picks - recency-weighted past performance vs. current lines.

Lines: The Odds API event-odds endpoint. Verified response shape (2026-12-11):
the endpoint returns the EVENT OBJECT with a nested "bookmakers" array,
NOT a top-level list of bookmakers. unwrap_bookmakers() handles:
  [ {...}, {...} ]        -> list of books
  {"bookmakers": [...]}   -> event wrapper (the actual shape)
  {"markets": [...]}      -> single bookmaker dict
  {"message": ...}        -> error / no-odds response

Writes data/odds_players.json (raw lines) and data/picks.json (ranked picks).
Each file is overwritten ONLY on success, so last-good persists.

Usage:  python3 player_picks.py          # full run
        python3 player_picks.py probe    # odds only, no ESPN/picks (1 + N calls)
"""
import json, os, math, time, statistics, datetime, sys
import requests
from espn_gamelog import athlete_id, gamelog_games, build_roster_map

DATA_DIR = "data"
os.makedirs(DATA_DIR, exist_ok=True)

S = requests.Session()
S.headers.update({"User-Agent": "Mozilla/5.0 (nfl-demo picks)"})
KEY = os.environ.get("ODDS_API_KEY", "")
SEASON = "2026"
SAFETY = 10
SPORT = "americanfootball_nfl"
BOOKS = "draftkings,fanduel"
API = "https://api.the-odds-api.com"
ESPN = "https://sports.core.api.espn.com/v2/sports/football/leagues/nfl"

# player_receiving_yds removed from MARKETS (422 INVALID_MARKET).
# Probe player_rec_yds with the real key; if 200, add it here + WATCHLIST WR rows.
MARKETS = "player_pass_yds,player_rush_yds,player_receptions"

WATCHLIST = [
    ("Patrick Mahomes",   "Patrick Mahomes",   ["player_pass_yds"]),
    ("Jalen Hurts",       "Jalen Hurts",       ["player_rush_yds"]),
    ("Josh Allen",        "Josh Allen",        ["player_rush_yds"]),
    ("Lamar Jackson",     "Lamar Jackson",     ["player_rush_yds"]),
    ("Justin Jefferson",  "Justin Jefferson",  ["player_receptions"]),
    ("Ja'Marr Chase",     "JaMarr Chase",      ["player_receptions"]),
    ("CeeDee Lamb",       "Ceedee Lamb",       ["player_receptions"]),
    ("Amon-Ra St. Brown", "Amon-Ra St. Brown", ["player_receptions"]),
    ("Breece Hall",       "Breece Hall",       ["player_rush_yds", "player_receptions"]),
    ("Bijan Robinson",    "Bijan Robinson",    ["player_rush_yds", "player_receptions"]),
    ("James Cook",        "James Cook",        ["player_rush_yds", "player_receptions"]),
    ("Puka Nacua",        "Puka Nacua",        ["player_receptions"]),
    ("Malik Nabers",     "Malik Nabers",     ["player_receptions"]),
    ("Zay Flowers",      "Zay Flowers",      ["player_receptions"]),
    ("DeVonta Smith",    "DeVonta Smith",    ["player_receptions"]),
    ("DJ Moore",         "DJ Moore",         ["player_receptions"]),
    ("Derrick Henry",    "Derrick Henry",    ["player_rush_yds", "player_receptions"]),
    ("Jaylen Warren",    "Jaylen Warren",    ["player_rush_yds", "player_receptions"]),
    ("Kenneth Walker",   "Kenneth Walker III", ["player_rush_yds", "player_receptions"]),
]

MARKET_LABEL = {
    "player_pass_yds": "Pass Yds", "player_rush_yds": "Rush Yds",
    "player_receptions": "Receptions", "player_receiving_yds": "Rec Yds",
}
STAT_KEY = {
    "player_pass_yds": "passYds", "player_rush_yds": "rushYds",
    "player_receptions": "rec", "player_receiving_yds": "recYds",
}
STATS = set(STAT_KEY.values())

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
    except (TypeError, ValueError):
        return -1

def norm_cdf(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))

# ---------------- odds ----------------

def unwrap_bookmakers(data):
    """Normalize event-odds response -> list of bookmaker dicts."""
    if isinstance(data, list):
        return [b for b in data if isinstance(b, dict)]
    if isinstance(data, dict):
        bms = data.get("bookmakers")
        if isinstance(bms, list):
            return [b for b in bms if isinstance(b, dict)]
        if "markets" in data:
            return [data]
        if "message" in data:
            print("  API error response: %s" % str(data["message"])[:140])
    return []

def collect_lines():
    """1 events call + 1 event-odds call per UPCOMING game -> {(market, player): line}"""
    r = get("%s/v4/sports/%s/events/" % (API, SPORT), params={"apiKey": KEY})
    if not r:
        return {}, -1
    events = r.json()
    if not isinstance(events, list):
        print(" events call returned %s: %s" % (type(events).__name__, str(events)[:140]))
        return {}, remaining(r)
    now = datetime.datetime.now(datetime.timezone.utc)
    lines, markets = {}, MARKETS.split(",")
    rem = remaining(r)
    upcoming = 0
    for ev in events:
        if not isinstance(ev, dict):
            continue
        try:
            start = datetime.datetime.fromisoformat(
                str(ev.get("commence_time")).replace("Z", "+00:00"))
            if start <= now:
                continue  # live or finished: no fresh props
        except ValueError:
            pass
        upcoming += 1
        eid = str(ev.get("id", ""))
        home, away = ev.get("home_team", ""), ev.get("away_team", "")
        if 0 <= rem <= SAFETY:
            print(" quota guard: %d remaining (SAFETY=%d) after %d games" % (rem, SAFETY, upcoming - 1))
            break
        url = "%s/v4/sports/%s/events/%s/odds" % (API, SPORT, eid)
        params = {"apiKey": KEY, "regions": "us", "markets": ",".join(markets),
                  "bookmakers": BOOKS, "oddsFormat": "decimal"}
        r = None
        for _ in range(5):
            params["markets"] = ",".join(markets)  # rebuild each attempt (stale-join fix)
            try:
                resp = S.get(url, params=params, timeout=30)
            except requests.RequestException:
                break
            if resp.status_code == 200:
                r = resp
                break
            if resp.status_code == 422 and "Invalid markets" in resp.text:
                try:
                    bad = [m.strip() for m in
                           resp.text.split("Invalid markets:")[1].split('"')[0].split(",")]
                except IndexError:
                    break
                bad = [m for m in bad if m in markets]
                if bad:
                    markets = [m for m in markets if m not in bad]
                    print("  dropped invalid market(s): %s" % ", ".join(bad))
                    continue
                break
            print("  ev %s -> HTTP %s: %s" % (eid[:8], resp.status_code, resp.text[:140]))
            break
        if r is None:
            print(" ev %s: no response" % eid[:8])
            continue
        rem = remaining(r)
        books = unwrap_bookmakers(r.json())
        n = 0
        for bk in books:
            bkey = bk.get("key", "")
            for mkt in (bk.get("markets") or []):
                if not isinstance(mkt, dict):
                    continue
                mkey = mkt.get("key")
                if mkey not in markets:
                    continue
                for o in (mkt.get("outcomes") or []):
                    if not isinstance(o, dict):
                        continue
                    # player props: name = "Over"/"Under"; player lives in description
                    player = str(o.get("description") or o.get("name") or "").strip().lower()
                    point, price = o.get("point"), o.get("price")
                    if not player or point is None or price is None:
                        continue
                    side = o.get("name") or "?"
                    k = (mkey, player)
                    cur = lines.get(k)
                    if cur is None:
                        cur = {"point": point, "prices": {}, "books": {},
                               "home": home, "away": away}
                        lines[k] = cur
                    if side not in cur["prices"] or price > cur["prices"][side]:
                        cur["prices"][side] = price
                        cur["books"][side] = bkey
                    n += 1
        print(" ev %s (%s @ %s): %d books, %d outcomes" % (eid[:8], away[:14], home[:14], len(books), n))
    print(" events: %d upcoming, collected %d player lines (quota remaining: %s)"
          % (upcoming, len(lines), rem))
    return lines, rem

# ---------------- espn ----------------

_AID = {}

def project(games, stat):
    """Recency-weighted mean of last 5 games. Returns (proj, sigma) or None."""
    vals = []
    for g in games:
        if not isinstance(g, dict):
            continue
        try:
            v = float(g.get(stat))
        except (TypeError, ValueError):
            continue
        if v >= 0:
            vals.append(v)
    if len(vals) < 2:
        return None
    vals = vals[-5:]
    w = list(range(1, len(vals) + 1))
    proj = sum(a * b for a, b in zip(vals, w)) / float(sum(w))
    sigma = max(statistics.pstdev(vals), 0.25 * proj)
    if proj <= 0 or sigma <= 0:
        return None
    return proj, sigma

# ---------------- picks ----------------

def build_picks(lines):
    picks = []
    for display, query, mkts in WATCHLIST:
        for mkt in mkts:
            ln = lines.get((mkt, display.lower()))
            if not ln:
                continue
            aid = athlete_id(query)
            if not aid:
                print(" %s: no ESPN athlete match for '%s'" % (display, query))
                continue
            games = gamelog_games(aid, query)
            pj = project(games, STAT_KEY.get(mkt))
            if not pj:
                print(" %s / %s: only %d usable games" % (display, mkt, len(games)))
                continue
            proj, sigma = pj
            point = float(ln["point"])
            p_over = norm_cdf((proj - point) / sigma)
            if p_over >= 0.5:
                side, p = "Over", p_over
            else:
                side, p = "Under", 1.0 - p_over
            price = ln["prices"].get(side)
            book = ln["books"].get(side, "")
            edge = (p - 1.0 / price) if price else 0.0
            score = p * (1.0 + max(edge, 0.0))
            picks.append({
                "rank": 0, "player": display, "market": mkt,
                "label": MARKET_LABEL.get(mkt, mkt), "side": side,
                "line": point, "proj": round(proj, 1),
                "prob": round(p, 3), "score": round(score, 3),
                "edge": round(edge, 3), "book": book, "price": price,
                "game": "%s @ %s" % (ln["away"], ln["home"]),
                "n_games": len(games),
            })
            print(" %s %s %s: line %.1f proj %.1f sigma %.1f (%d games)"
                  " -> P=%.3f edge=%.3f score=%.3f @ %s"
                  % (display, MARKET_LABEL.get(mkt, mkt), side, point, proj, sigma,
                     len(games), p, edge, score, book))
    picks.sort(key=lambda x: -x["score"])
    for i, pk in enumerate(picks, 1):
        pk["rank"] = i
    return picks

def main():
    probe = len(sys.argv) > 1 and sys.argv[1] == "probe"
    if not KEY:
        print("ODDS_API_KEY not set")
        sys.exit(1)
    lines, rem = collect_lines()
    if not lines:
        print("no lines collected - keeping last-good data files")
        return
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    save("odds_players.json", {
        "generated_at": now, "quota_remaining": rem,
        "lines": {"%s|%s" % k: v for k, v in sorted(lines.items())},
    })
    if probe:
        print("probe done (skipping ESPN/picks)")
        return
    picks = build_picks(lines)
    if not picks:
        print("no picks produced - keeping last-good picks.json")
        return
    save("picks.json", {
        "generated_at": now, "quota_remaining": rem,
        "n_picks": len(picks), "picks": picks,
    })

if __name__ == "__main__":
    main()
