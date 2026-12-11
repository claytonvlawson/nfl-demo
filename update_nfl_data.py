#!/usr/bin/env python3
"""NFL data updater — writes data/*.json for GitHub Pages."""
import json, os, re, time, datetime, xml.etree.ElementTree as ET
import requests
import pandas as pd

DATA_DIR = "data"
os.makedirs(DATA_DIR, exist_ok=True)
S = requests.Session()
S.headers.update({"User-Agent": "Mozilla/5.0 (nfl-demo updater)"})
ODDS_API_KEY = os.environ.get("ODDS_API_KEY", "")

def save(name, obj):
    path = os.path.join(DATA_DIR, name)
    with open(path, "w") as f:
        json.dump(obj, f, default=str)
    print(f"  wrote {path} ({os.path.getsize(path)//1024} KB)")

def get(url, **kw):
    for attempt in range(3):
        try:
            r = S.get(url, timeout=30, **kw)
            if r.status_code == 200:
                return r
            print(f"  {url} -> HTTP {r.status_code}")
        except requests.RequestException as e:
            print(f"  {url} -> {e}")
        time.sleep(3 * (attempt + 1))
    return None

def update_nflverse():
    base = "https://github.com/nflverse/nflverse-data/releases/download"
    for name, path in [("schedule", "schedule/schedule.csv"),
                       ("rosters", "rosters/rosters.csv"),
                       ("nflverse_injuries", "injuries/injuries.csv")]:
        r = get(f"{base}/{path}")
        if r:
            df = pd.read_csv(r.text, dtype=str).fillna("")
            save(f"{name}.json", df.to_dict(orient="records"))

def update_espn_injuries():
    r = get("https://site.api.espn.com/apis/site/v2/sports/football/nfl/injuries")
    if not r:
        return
    out = []
    for team in r.json().get("injuries", []):
        for inj in team.get("injuries", []):
            out.append({
                "team": team.get("team", {}).get("abbreviation"),
                "team_id": team.get("team", {}).get("id"),
                "player": inj.get("name"),
                "position": inj.get("position"),
                "status": inj.get("status"),
                "type": inj.get("type"),
                "shortComment": inj.get("shortComment"),
                "longComment": inj.get("longComment"),
            })
    save("injuries.json", out)

def update_espn_transactions():
    r = get("https://site.api.espn.com/apis/site/v2/sports/football/nfl/transactions")
    if not r:
        return
    out = []
    for item in r.json().get("transactions", []):
        out.append({
            "date": item.get("date"),
            "type": item.get("type"),
            "player": item.get("player", {}).get("fullName") if item.get("player") else None,
            "team": item.get("team", {}).get("abbreviation") if item.get("team") else None,
        })
    save("transactions.json", out[:500])

def update_kalshi():
    r = get("https://api.elections.kalshi.com/trade-api/v2/markets",
            params={"limit": 1000, "status": "open"})
    if not r:
        return
    out = []
    for m in r.json().get("markets", []):
        if not m.get("series_ticker", "").startswith("KXNFL"):
            continue
        out.append({
            "ticker": m.get("ticker"),
            "title": m.get("title"),
            "subtitle": m.get("subtitle"),
            "yes_bid": m.get("yes_bid"),
            "yes_ask": m.get("yes_ask"),
            "no_bid": m.get("no_bid"),
            "no_ask": m.get("no_ask"),
            "volume": m.get("volume"),
            "close_time": m.get("close_time"),
            "implied_yes_pct": m.get("yes_bid", 0),
        })
    save("kalshi.json", out)

def update_odds():
    if not ODDS_API_KEY:
        print("  ODDS_API_KEY not set - skipping (add repo secret)")
        return
    r = get("https://api.the-odds-api.com/v4/sports/americanfootball_nfl/odds/",
            params={"apiKey": ODDS_API_KEY, "regions": "us",
                    "markets": "h2h,spreads,totals", "oddsFormat": "decimal",
                    "bookmakers": "draftkings,fanduel"})
    if not r:
        return
    save("odds.json", r.json())
    print(f"  remaining API calls: {r.headers.get('x-requests-remaining')}")

def update_news():
    items = []
    r = get("https://site.api.espn.com/apis/site/v2/sports/football/nfl/news")
    if r:
        for a in r.json().get("articles", []):
            items.append({
                "source": "ESPN",
                "headline": a.get("headline"),
                "description": a.get("description"),
                "link": a.get("links", {}).get("web", {}).get("href"),
                "published": a.get("published") or a.get("lastModified"),
            })
    feeds = {
        "PFT": "https://profootballtalk.nbcsports.com/feed/",
        "NFL.com": "https://www.nfl.com/rss/rsslanding?searchType=rssLoading&requestSource=homeField",
        "ESPN RSS": "https://www.espn.com/espn/rss/nfl/news",
    }
    for label, url in feeds.items():
        r = get(url)
        if not r:
            continue
        try:
            root = ET.fromstring(r.content)
            for it in root.iter("item"):
                g = lambda tag: (it.findtext(tag) or "").strip()
                items.append({
                    "source": label,
                    "headline": g("title"),
                    "description": re.sub("<[^>]+>", "", g("description"))[:400],
                    "link": g("link"),
                    "published": g("pubDate"),
                })
        except ET.ParseError:
            pass
    items.sort(key=lambda x: x.get("published") or "", reverse=True)
    seen, out = set(), []
    for i in items:
        h = (i["headline"] or "").lower()
        if h and h not in seen:
            seen.add(h)
            out.append(i)
    save("news.json", out[:150])

def update_depth_charts():
    r = get("https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams")
    if not r:
        return
    teams = [(t["team"]["abbreviation"], t["team"]["id"])
             for t in r.json()["sports"][0]["leagues"][0]["teams"]]
    charts = {}
    for abbr, tid in teams:
        d = get(f"https://site.web.api.espn.com/apis/v2/sports/football/nfl/{tid}/depth",
                params={"region": "us", "lang": "en"})
        if not d:
            continue
        pos = {}
        for group in d.json().get("depth", []):
            for entry in group.get("athletes", []):
                pos[group.get("abbreviation")] = {
                    "athlete": entry.get("athlete", {}).get("displayName"),
                    "abbr": entry.get("athlete", {}).get("abbrev"),
                    "starter": entry.get("starter"),
                }
        charts[abbr] = pos
        time.sleep(0.5)
    save("depth_charts.json", charts)

if __name__ == "__main__":
    print("=== NFL data update", datetime.datetime.utcnow().isoformat(), "===")
    update_nflverse()
    update_espn_injuries()
    update_espn_transactions()
    update_kalshi()
    update_odds()
    update_news()
    update_depth_charts()
    save("last_update.json", {"updated_at": datetime.datetime.utcnow().isoformat() + "Z"})
    print("=== done ===")
