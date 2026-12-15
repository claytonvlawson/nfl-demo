# Sunday · NFL lineup reasoning, static demo

Live: https://claytonvlawson.github.io/nfl-demo/

This repo holds only the built demo (no application source). It is a mirror of
a private repository, republished on every change so a link can be handed to a
prospective client without a hosting account behind it.

- The page is a Vite/React build served from a GitHub Pages project site.
- There is no API host any more. The 2026 snapshot ships with the page as
  `assets/snapshot-*.json`, and every route - leaderboard, player history,
  schedule, injuries, transactions, news, roster import, and the chat stream -
  runs in the browser from `src/demo/api.js` in the source repo. The old Vercel
  function (nfl-demo-api.vercel.app) was disabled with the account and is gone.
- Answers are computed by the same reasoning engine the server runs
  (`server/agent.js`), against the same projection pool, so the demo is the
  product rather than a mock of it.
- Two things a static page cannot do, and both say so instead of failing:
  reading an ESPN Fantasy league (CORS plus server-held cookies) and refreshing
  live feeds (there is nothing to refresh; the snapshot is fixed at build time).

Rebuild (from the private source repo):

    npm run build:pages          # PAGES_BASE=/nfl-demo/ + VITE_STATIC_DEMO=1
    rsync -a --exclude .git --exclude .nojekyll --exclude README.md --exclude 404.html \
      --delete dist/ <this repo>/
    cp index.html 404.html && git commit -am "rebuild"

Careful with `--delete`: `.nojekyll` and this README are not in `dist/`, so
exclude them (a plain `rsync -a --delete dist/ ./` deletes both).

The 404.html is a copy of index.html so any deep link lands on the app instead
of GitHub's 404 page. `.nojekyll` keeps every file served byte for byte.

First-visit behaviour: the static build seeds a legal starting lineup for a
visitor who has no saved roster, using the in-page leaderboard, then reloads
once (`src/demo/seed.js` in the source repo). Without it every lineup question
answers "set your roster first". It only runs in the static build, and only on
a *.github.io host or localhost.

## What GitHub Pages actually serves

Pages is configured as `main` + `/docs` (legacy build), so the live page is
`docs/index.html`, not the React build at the repo root. Since 2026-12-15 it is a
one-page Week 15 desk: the weekend slate with DraftKings lines, model prop picks,
and the playoff picture. It reads three files, all written into `docs/data/`:

    build_week_data.py    -> docs/data/week15.json, docs/data/playoffs.json
    picks_live.py         -> docs/data/picks.json   (mirrored to data/picks.json)

Sources are ESPN (standings, scoreboard, athlete game logs) and the DraftKings
board that `~/nfl-claude-ui` scrapes, both free and keyless. The page data is
static: nothing refetches in the browser except the three JSON files.

    python3 build_week_data.py && python3 picks_live.py && git commit -am "week N refresh"

### The Odds API key is dead

`update_nfl_data.py` and `player_picks.py` (and the two GitHub Actions) still
call The Odds API, which returns **HTTP 401** as of 2026-12-14: the key is
expired or out of quota. They fail safe (they keep the last-good file), so the
workflows go green while `data/odds.json` and `odds_players.json` quietly freeze.
`picks_live.py` exists because of that, and takes the DraftKings board instead.

`picks_live.py` scrapes `~/nfl-claude-ui/server/cache/draftkings.json` by default
(`DK_CACHE` overrides the path). Refresh that board first if it is more than a
few hours old:

    cd ~/nfl-claude-ui && node -e "import('./server/data/draftkings.js').then(m=>m.loadDraftkings({fresh:true}))"

### Two model bugs worth remembering

* `espn_gamelog.gamelog_games()` now reverses ESPN's event list. The JSON gamelog
  feed returns games newest-first, while every caller indexes `games[-5:]` as
  "the last five". Before the fix the projections were built from Weeks 1 to 5.
* The sigma floor was 25% of the projection, which made every DraftKings ladder
  rung a 95%+ lock and printed 30-point "edges". It is now the sample sd over the
  last eight games with a 45% floor, the projection is a median-blended recency
  mean, and edges are measured against a devigged price and capped at 15 points.

