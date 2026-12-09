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
