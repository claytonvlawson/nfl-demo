#!/usr/bin/env python3
"""Week 15 prop picks from live DraftKings milestone lines + ESPN game logs.

The Odds API key on this repo expired (HTTP 401 since 2026-12-14), so the old
player_picks.py path is dead. This one takes its lines from the DraftKings board
that ~/nfl-claude-ui already scrapes (no key, no login) and keeps the same
model: recency-weighted mean of the last 5 games, normal errors, p(win) vs the
price. DraftKings sells ladders ("Receiving Yards 50+") rather than a single
number, so the threshold *is* the line and every pick is an Over.

    python3 picks_live.py              # write data/picks.json
    DK_CACHE=/path/draftkings.json     # override the board
"""
import json
import math
import os
import statistics
import sys

from espn_gamelog import athlete_id, build_roster_map, gamelog_games

DATA = "data"          # repo root copy (workflows, raw URLs)
SITE = "docs/data"     # what GitHub Pages actually serves (Pages root = /docs)
DK_CACHE = os.environ.get(
    "DK_CACHE",
    os.path.expanduser("~/nfl-claude-ui/server/cache/draftkings.json"),
)

# DraftKings prop label -> (stat keys summed per game, display label, slug)
PROPS = {
    "Receiving Yards": (["recYds"], "Rec Yds", "rec_yds"),
    "Receptions": (["rec"], "Receptions", "receptions"),
    "Rushing Yards": (["rushYds"], "Rush Yds", "rush_yds"),
    "Passing Yards": (["passYds"], "Pass Yds", "pass_yds"),
    "Passing Touchdowns": (["passTd"], "Pass TD", "pass_td"),
    "Rushing + Receiving Yards": (["rushYds", "recYds"], "Rush+Rec", "rush_rec_yds"),
}
MIN_GAMES = 5
MIN_PROB = 0.55
MIN_EDGE = 0.04
MAX_EDGE = 0.15
HOLD_FACTOR = 1.07      # one DraftKings milestone rung carries ~7 cents of margin
MAX_PICKS = 12
# Smallest rung worth printing: a "Rush Yds 1+" rung is free money for the book
# and says nothing about a player.
MIN_LINE = {"rec_yds": 15, "rush_yds": 10, "pass_yds": 100,
            "receptions": 2, "pass_td": 1, "rush_rec_yds": 20}


def norm_cdf(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def load_board(path):
    with open(path) as f:
        return json.load(f)


def lines_by_player(board):
    """{(player, prop): {event, thresholds:[(line, decimal, american)]}}"""
    out = {}
    for m in board.get("markets", []):
        player, prop = m.get("player"), m.get("prop")
        if not player or prop not in PROPS:
            continue
        line = m.get("line")
        dec = m.get("decimal")
        if line is None or dec is None:
            continue
        key = (player, prop)
        rec = out.setdefault(key, {
            "event": m.get("event"), "eventId": m.get("eventId"),
            "closeTime": m.get("closeTime"), "rows": [],
        })
        rec["rows"].append({"line": float(line), "dec": float(dec),
                            "american": m.get("american"), "status": m.get("status")})
    return out


def series(games, keys):
    vals = []
    for g in games:
        parts = [g.get(k) for k in keys]
        if any(p is None for p in parts):
            continue
        vals.append(float(sum(parts)))
    return vals


def project(vals):
    """Recency-weighted last-5 mean blended with the last-8 median, plus a sigma
    that reflects real week-to-week spread (sample sd over the last 8 games,
    floored at 45% of the projection).

    Two corrections over the original pipeline, both measured against the 229
    player ladders on the 2026-12-15 DraftKings board:
      * the sample sd floor was 25% of the projection, which turned every ladder
        rung into a 95%+ "lock" and produced 30-point fake edges;
      * the pure recency-weighted mean let one spike game (a 219-yard afternoon)
        become the whole projection. The median blend keeps the median ratio of
        projection to the book's implied median at ~1.02 instead of scattering.
    """
    if len(vals) < MIN_GAMES:
        return None
    v = vals[-5:]
    w = list(range(1, len(v) + 1))
    recent = sum(a * b for a, b in zip(v, w)) / float(sum(w))
    wide = vals[-8:]
    proj = 0.65 * recent + 0.35 * statistics.median(wide)
    if proj <= 0:
        return None
    sigma = max(statistics.pstdev(wide) if len(wide) > 1 else 0.0, 0.45 * proj, 1.0)
    return proj, sigma


def build():
    board = load_board(DK_CACHE)
    board_at = board.get("fetchedAt")
    events = {(g["eventId"]): g for g in board.get("games", [])}
    by_player = lines_by_player(board)
    print("board %s: %d markets, %d players with mapped props"
          % (board_at, len(board.get("markets", [])), len(by_player)))

    build_roster_map()
    picks, misses, skipped = [], 0, 0
    for (player, prop), rec in sorted(by_player.items()):
        keys, label, slug = PROPS[prop]
        if rec.get("eventId") not in events:
            skipped += 1
            continue
        aid = athlete_id(player)
        if not aid:
            misses += 1
            continue
        games = gamelog_games(aid, player)
        pj = project(series(games, keys))
        if not pj:
            continue
        proj, sigma = pj

        best = None
        for row in rec["rows"]:
            if row.get("status") not in (None, "OPEN"):
                continue
            line = row["line"]
            # P(X >= line) with a continuity correction at the half point
            p = 1.0 - norm_cdf((line - 0.5 - proj) / sigma)
            raw_implied = 1.0 / row["dec"]
            # A DraftKings milestone rung carries the book's margin, roughly 7
            # cents a rung. Compare against the devigged number, or every pick
            # would "beat the market" by the hold alone.
            implied = min(0.98, raw_implied / HOLD_FACTOR)
            edge = p - implied
            # Ladders are re-priced rungs of one distribution: the deep rungs are
            # always "won" by a projection that is merely right. Only count a rung
            # near a coin flip, where the model and the book can actually differ,
            # and treat a double-digit gap as model error, not a market gift.
            if line < MIN_LINE.get(slug, 0):
                continue
            if not (0.55 <= p <= 0.75) or edge < MIN_EDGE or edge > MAX_EDGE:
                continue
            if best is None or edge > best["edge"]:
                best = {
                    "player": player, "market": slug, "label": label,
                    "side": "Over", "line": line, "proj": round(proj, 1),
                    "sigma": round(sigma, 1), "prob": round(p, 3),
                    "edge": round(edge, 3), "implied": round(implied, 3),
                    "price": row["dec"], "american": row["american"],
                    "book": "draftkings", "game": rec["event"],
                    "n_games": len(series(games, keys)),
                }
        if best:
            best["score"] = round(best["edge"] * min(best["prob"], 1 - best["prob"]), 4)
            picks.append(best)

    picks.sort(key=lambda p: -p["score"])
    seen, out = set(), []
    for p in picks:                     # one pick per player, best score wins
        if p["player"] in seen:
            continue
        seen.add(p["player"])
        out.append(p)
        if len(out) >= MAX_PICKS:
            break
    for i, p in enumerate(out, 1):
        p["rank"] = i
    print("players skipped (not on a Week 15 board): %d, unmatched to ESPN: %d"
          % (skipped, misses))
    return out, board_at


def main():
    picks, board_at = build()
    if not picks:
        print("no picks produced - leaving data/picks.json alone")
        sys.exit(1)
    doc = {
        "generated_at": board_at,
        "week": 15,
        "window": "Week 15 (Dec 17-21, 2026)",
        "source": "DraftKings board (live) + ESPN game logs",
        "model": "recency-weighted last-5 mean, normal errors, p(win) vs price",
        "n_picks": len(picks),
        "picks": picks,
    }
    for d in (DATA, SITE):
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "picks.json"), "w") as f:
            json.dump(doc, f, indent=1)
    print("wrote %s/picks.json - %d picks" % (DATA, len(picks)))
    for p in picks:
        print("  #%d %-22s %-12s %.1f+ (proj %.1f) p=%.3f edge=%+.3f %s"
              % (p["rank"], p["player"], p["label"], p["line"], p["proj"],
                 p["prob"], p["edge"], p["game"]))


if __name__ == "__main__":
    main()
