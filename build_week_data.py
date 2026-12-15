#!/usr/bin/env python3
"""Build data/week15.json + data/playoffs.json for the demo page.

Sources (both free, no key, verified 2026-12-15):
  ESPN standings   -> playoff seeds, records, clinch/elimination marks
  ESPN scoreboard  -> the Week 15 slate (with DraftKings spread/total), Week 14 results

Usage: python3 build_week_data.py
"""
import datetime
import json
import os

import requests
from zoneinfo import ZoneInfo

DATA = "data"          # repo root copy (workflows, raw URLs)
SITE = "docs/data"     # what GitHub Pages actually serves (Pages root = /docs)
os.makedirs(DATA, exist_ok=True)
os.makedirs(SITE, exist_ok=True)


def write(name, obj):
    for d in (DATA, SITE):
        with open(os.path.join(d, name), "w") as f:
            json.dump(obj, f, indent=1)
S = requests.Session()
S.headers.update({"User-Agent": "Mozilla/5.0 (nfl-demo page builder)"})
STD = "https://site.api.espn.com/apis/v2/sports/football/nfl/standings"
SB = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard"
SEASON = 2026

CLINCH = {
    "z": "home field", "y": "division", "x": "wild card", "p": "playoff berth",
    "e": "eliminated", "*": "berth", "c": "conference",
}


def get(url, **kw):
    r = S.get(url, timeout=30, **kw)
    r.raise_for_status()
    return r.json()


def statmap(entry):
    out = {}
    for s in entry.get("stats", []):
        out[s.get("name")] = s.get("displayValue")
    return out


def build_playoffs():
    d = get(STD, params={"season": SEASON})
    confs = {}
    for conf in d.get("children", []):
        rows = []
        for e in conf.get("standings", {}).get("entries", []):
            st = statmap(e)
            team = e["team"]
            seed = st.get("playoffSeed")
            clinch = (st.get("clincher") or "").strip().lower()
            rows.append({
                "seed": int(float(seed)) if seed not in (None, "") else None,
                "abbr": team.get("abbreviation"),
                "name": team.get("displayName") or team.get("name"),
                "short": team.get("shortDisplayName"),
                "logo": (team.get("logos") or [{}])[0].get("href"),
                "record": st.get("overall"),
                "conf": st.get("vs. Conf."),
                "div": st.get("vs. Div."),
                "streak": st.get("streak"),
                "diff": st.get("differential"),
                "clinch": clinch,
                "clinchText": CLINCH.get(clinch, ""),
                "clinchedDiv": st.get("lockedDivRank") == "1",
            })
        rows.sort(key=lambda r: (r["seed"] is None, r["seed"] or 99))
        key = "afc" if "American" in conf.get("name", "") else "nfc"
        confs[key] = rows
    return confs


def build_slate():
    d = get(SB, params={"dates": SEASON, "seasontype": 2, "week": 15})
    days = {}
    for ev in d.get("events", []):
        comp = ev["competitions"][0]
        sides = {c["homeAway"]: c for c in comp["competitors"]}
        odds = (comp.get("odds") or [{}])[0]
        g = {
            "id": ev.get("id"),
            "kickoff": ev.get("date"),
            "status": ev.get("status", {}).get("type", {}).get("state"),
            "detail": ev.get("status", {}).get("type", {}).get("detail"),
            "venue": comp.get("venue", {}).get("fullName"),
            "tv": ", ".join(
                n for b in comp.get("broadcasts", []) for n in b.get("names", [])
            ),
            "line": odds.get("details"),
            "total": odds.get("overUnder"),
            "provider": (odds.get("provider") or {}).get("name"),
        }
        for side in ("away", "home"):
            c = sides.get(side) or {}
            t = c.get("team") or {}
            g[side] = {
                "abbr": t.get("abbreviation"),
                "name": t.get("displayName") or t.get("shortDisplayName"),
                "logo": t.get("logo"),
                "record": next(
                    (r.get("summary") for r in c.get("records", [])
                     if r.get("type") == "total"), None),
                "score": c.get("score"),
                "winner": bool(c.get("winner")),
            }
        # Group by the Eastern calendar date, not the UTC one: a 01:15Z Thursday
        # kickoff is still Wednesday-night television in the US, and the page
        # prints ET, so a UTC key puts the game under the wrong day header.
        et = datetime.datetime.fromisoformat(
            ev["date"].replace("Z", "+00:00")).astimezone(ZoneInfo("America/New_York"))
        days.setdefault(et.date().isoformat(), []).append(g)
    for v in days.values():
        v.sort(key=lambda g: g["kickoff"])
    return days


def build_last_week(week=14):
    d = get(SB, params={"dates": SEASON, "seasontype": 2, "week": week})
    out = []
    for ev in d.get("events", []):
        comp = ev["competitions"][0]
        sides = {c["homeAway"]: c for c in comp["competitors"]}
        if ev.get("status", {}).get("type", {}).get("state") != "post":
            continue
        out.append({
            "away": (sides.get("away", {}).get("team") or {}).get("abbreviation"),
            "home": (sides.get("home", {}).get("team") or {}).get("abbreviation"),
            "awayScore": sides.get("away", {}).get("score"),
            "homeScore": sides.get("home", {}).get("score"),
            "awayWin": bool(sides.get("away", {}).get("winner")),
            "ot": "OT" in (ev.get("status", {}).get("type", {}).get("detail") or ""),
        })
    return out


def main():
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    confs = build_playoffs()
    days = build_slate()
    last = build_last_week()

    week = {
        "generated_at": now,
        "season": SEASON,
        "week": 15,
        "days": [
            {"date": day, "games": games} for day, games in sorted(days.items())
        ],
        "last_week": {"week": 14, "games": last},
    }
    write("week15.json", week)

    def pairings(rows):
        seeds = {r["seed"]: r for r in rows if r["seed"]}
        out = []
        for hi, lo in ((2, 7), (3, 6), (4, 5)):
            if hi in seeds and lo in seeds:
                out.append({"hi": seeds[hi], "lo": seeds[lo]})
        return out

    playoffs = {
        "generated_at": now,
        "season": SEASON,
        "as_of_week": 15,
        "afc": confs["afc"],
        "nfc": confs["nfc"],
        "afc_matchups": pairings(confs["afc"]),
        "nfc_matchups": pairings(confs["nfc"]),
    }
    write("playoffs.json", playoffs)

    print("week15: %d days, %d games" % (
        len(days), sum(len(v) for v in days.values())))
    print("last week: %d finals" % len(last))
    for k in ("afc", "nfc"):
        print("%s seeds: %s" % (k.upper(), ", ".join(
            "%s(%s)" % (r["abbr"], r["record"]) for r in confs[k][:7])))


if __name__ == "__main__":
    main()
