/* panels.js - self-injecting NFL data hub. Exposes window.NFLPanels. */
(function () {
  "use strict";
  const D = { news: [], injuries: [], odds: [], kalshi: [], depth: {}, tx: [] };
  const $ = (id) => document.getElementById(id);
  const esc = (s) => (s ?? "").toString().replace(/[&<>"]/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  async function fetchJSON(name) {
    const r = await fetch("data/" + name + ".json?t=" + Date.now(), { cache: "no-store" });
    if (!r.ok) throw new Error(name + ": HTTP " + r.status);
    return r.json();
  }
  async function loadPanel(name, fn) {
    try { D[name] = await fetchJSON(name); fn(); }
    catch (e) { console.warn("[NFLPanels]", name, e); }
  }
  function relTime(iso) {
    if (!iso) return "";
    const t = new Date(iso).getTime();
    if (isNaN(t)) return iso;
    const mins = Math.round((Date.now() - t) / 60000);
    if (mins < 1) return "just now";
    if (mins < 60) return mins + "m ago";
    const hrs = Math.round(mins / 60);
    if (hrs < 24) return hrs + "h ago";
    return Math.round(hrs / 24) + "d ago";
  }

  /* ---------- renderers ---------- */
  function renderNews() {
    const el = $("news-grid"); if (!el) return;
    const b = $("cnt-news"); if (b) b.textContent = D.news.length;
    el.innerHTML = D.news.map((n) =>
      '<div class="news-card"><div class="news-meta"><span class="src">' + esc(n.source) +
      '</span><span class="muted">' + esc(relTime(n.published)) + '</span></div>' +
      '<a href="' + esc(n.link) + '" target="_blank" rel="noopener">' + esc(n.headline) + '</a>' +
      '<div class="news-desc">' + esc(n.description || "") + "</div></div>"
    ).join("") || '<div class="skeleton">No news</div>';
  }
  function statusClass(s) {
    s = (s || "").toLowerCase();
    if (s.includes("out") && !s.includes("doubtful")) return "st-out";
    if (s.includes("doubtful")) return "st-doubtful";
    if (s.includes("questionable")) return "st-q";
    return "st-other";
  }
  function renderInjuries() {
    const sel = $("inj-team"); if (!sel) return;
    const teams = [...new Set(D.injuries.map((i) => i.team).filter(Boolean))].sort();
    const cur = sel.value;
    sel.innerHTML = '<option value="">All teams</option>' +
      teams.map((t) => "<option>" + esc(t) + "</option>").join("");
    sel.value = cur;
    const b = $("cnt-injuries"); if (b) b.textContent = D.injuries.length;
    drawInjuryTable();
    sel.onchange = drawInjuryTable;
    $("inj-search").oninput = drawInjuryTable;
  }
  function drawInjuryTable() {
    const team = $("inj-team").value, q = $("inj-search").value.toLowerCase();
    const rows = D.injuries.filter((i) =>
      (!team || i.team === team) && (!q || (i.player || "").toLowerCase().includes(q)));
    $("inj-table").innerHTML = rows.length ? "<table>" +
      "<tr><th>Team</th><th>Player</th><th>Pos</th><th>Status</th><th>Type</th><th>Detail</th></tr>" +
      rows.map((i) => "<tr><td><b>" + esc(i.team) + "</b></td><td>" + esc(i.player) +
        "</td><td>" + esc(i.position) + '</td><td><span class="status ' + statusClass(i.status) +
        '">' + esc(i.status) + '</span></td><td>' + esc(i.type) +
        '</td><td class="muted">' + esc(i.shortComment || "") + "</td></tr>").join("") +
      "</table>" : '<div class="skeleton">No injuries match</div>';
  }
  function renderOdds() {
    const el = $("odds-body"); if (!el) return;
    if (!D.odds.length) {
      el.innerHTML = '<div class="panel err">No odds data (check ODDS_API_KEY / quota)</div>';
      return;
    }
    el.innerHTML = D.odds.map((g) => {
      const best = {};
      g.bookmakers.forEach((b) => (b.markets || []).forEach((m) =>
        (m.outcomes || []).forEach((o) => {
          const key = m.key + "|" + o.name;
          if (!best[key] || o.price > best[key].price) best[key] = { price: o.price, book: b.title };
        })));
      const cell = (label, key, fmt) => {
        const b = best[key];
        return '<div class="odds-cell ' + (b ? "best" : "") + '"><div class="book">' + esc(label) +
          (b ? " · " + esc(b.book) : "") + '</div><div class="val">' + (b ? fmt(b.price) : "—") + "</div></div>";
      };
      const fmtO = (p) => (p > 0 ? "+" + p : "" + p);
      const keys = Object.keys(best);
      let rows = '<div class="odds-row">' +
        cell("Moneyline " + g.away_team, "h2h|" + g.away_team, fmtO) +
        cell("Moneyline " + g.home_team, "h2h|" + g.home_team, fmtO) + "</div>";
      keys.filter((k) => k.startsWith("spreads|")).forEach((k) => {
        rows += '<div class="odds-row">' + cell("Spread " + k.split("|")[1], k, (p) => (p > 0 ? "+" : "") + p) + "</div>";
      });
      keys.filter((k) => k.startsWith("totals|")).forEach((k) => {
        rows += '<div class="odds-row">' + cell("Total " + k.split("|")[1], k, (p) => p) + "</div>";
      });
      return '<div class="panel odds-game"><h3>' + esc(g.away_team) + " @ " + esc(g.home_team) +
        ' <span class="muted" style="font-weight:400;font-size:12px">' + esc(relTime(g.commence_time)) +
        "</span></h3>" + rows + "</div>";
    }).join("");
  }
  function renderKalshi() {
    const el = $("kalshi-body"); if (!el) return;
    const mkts = D.kalshi.slice().sort((a, b) => (b.volume || 0) - (a.volume || 0)).slice(0, 40);
    el.innerHTML = mkts.length ? mkts.map((m) => {
      const pct = m.implied_yes_pct ?? m.yes_bid ?? 0;
      return '<div class="kbar-row"><div class="kbar-label" title="' + esc(m.title) + '">' +
        esc(m.title || m.ticker) + '</div><div class="kbar-pct">' + pct + '%</div>' +
        '<div class="kbar-track"><div class="kbar-fill" style="width:' + Math.min(pct, 100) + '%"></div></div></div>';
    }).join("") : '<div class="skeleton">No open NFL markets</div>';
  }
  function renderDepth() {
    const sel = $("depth-team"); if (!sel) return;
    sel.innerHTML = Object.keys(D.depth).sort().map((t) => "<option>" + esc(t) + "</option>").join("");
    drawDepth();
    sel.onchange = drawDepth;
  }
  function drawDepth() {
    const chart = D.depth[$("depth-team").value] || {};
    $("depth-body").innerHTML = Object.entries(chart).map(([pos, a]) =>
      '<div class="depth-pos"><h4>' + esc(pos) + '</h4><div class="player ' +
      (a.starter ? "starter" : "") + '">' + esc(a.athlete || a.abbr || "—") + "</div></div>"
    ).join("") || '<div class="skeleton">No depth chart</div>';
  }
  function renderTx() {
    const el = $("tx-body"); if (!el) return;
    const b = $("cnt-tx"); if (b) b.textContent = D.tx.length;
    el.innerHTML = D.tx.slice(0, 100).map((t) =>
      '<div class="tx-item"><span class="tx-type">' + esc(t.type) + "</span><span>" +
      esc(t.player || "") + (t.team ? ' <span class="muted">→ ' + esc(t.team) + "</span>" : "") +
      '</span><span class="tx-date">' + esc(relTime(t.date)) + "</span></div>"
    ).join("") || '<div class="skeleton">No transactions</div>';
  }

  /* ---------- edge / arb ---------- */
  const kalshiFee = (p) => 0.07 * p * (1 - p);
  function implied(am) { am = +am; return am > 0 ? am / (am + 100) : -am / (-am + 100); }
  const norm = (s) => (s || "").toLowerCase().replace(/[^a-z0-9 ]/g, " ").replace(/\s+/g, " ").trim();
  const nick = (s) => { const w = norm(s).split(" "); return w[w.length - 1]; };
  function matchKalshi(game) {
    const hn = nick(game.home_team), an = nick(game.away_team);
    return D.kalshi.find((m) => {
      const t = norm(m.title);
      return t.includes(hn) && t.includes(an);
    }) || null;
  }
  function yesTeam(m, game) {
    const title = m.title || "";
    const mt = title.match(/will the (.+?) beat/i);
    if (mt) {
      const cand = norm(mt[1]);
      if (cand.includes(nick(game.home_team))) return game.home_team;
      if (cand.includes(nick(game.away_team))) return game.away_team;
    }
    const t = norm(title);
    return t.indexOf(nick(game.home_team)) < t.indexOf(nick(game.away_team))
      ? game.home_team : game.away_team;
  }
  function bestML(game, team) {
    let best = null;
    game.bookmakers.forEach((b) => (b.markets || []).forEach((m) => {
      if (m.key !== "h2h") return;
      (m.outcomes || []).forEach((o) => {
        if (o.name === team && (!best || o.price > best.price))
          best = { price: o.price, book: b.title };
      });
    }));
    return best;
  }
  function renderEdge() {
    const el = $("edge-body"); if (!el) return;
    if (!D.odds.length) { el.innerHTML = '<div class="skeleton">No odds data to compare</div>'; return; }
    const rows = D.odds.map((g) => {
      const m = matchKalshi(g);
      if (!m) return { game: g, mkt: null };
      const yes = yesTeam(m, g);
      const no = yes === g.home_team ? g.away_team : g.home_team;
      const yesAskC = m.yes_ask ?? 50;
      const noAskC = m.no_ask ?? (100 - (m.yes_bid ?? yesAskC));
      const yesEff = yesAskC / 100 + kalshiFee(yesAskC / 100);
      const noEff = noAskC / 100 + kalshiFee(noAskC / 100);
      const bookYes = bestML(g, yes), bookNo = bestML(g, no);
      const out = { game: g, mkt: m, yes, no, yesEff, noEff, bookYes, bookNo, edges: [], arbs: [] };
      if (bookYes) {
        const e = implied(bookYes.price) - yesEff;
        if (e > 0.01) out.edges.push({ side: yes, pct: e,
          detail: "Kalshi " + Math.round(yesEff * 100) + "c vs " + bookYes.book + " " + (bookYes.price > 0 ? "+" : "") + bookYes.price });
      }
      if (bookNo) {
        const e = implied(bookNo.price) - noEff;
        if (e > 0.01) out.edges.push({ side: no, pct: e,
          detail: "Kalshi " + Math.round(noEff * 100) + "c vs " + bookNo.book + " " + (bookNo.price > 0 ? "+" : "") + bookNo.price });
      }
      if (bookNo) {
        const sum = yesEff + implied(bookNo.price);
        if (sum < 0.99) out.arbs.push({ margin: 1 - sum,
          detail: "Kalshi YES " + yes + " (" + Math.round(yesEff * 100) + "c) + " + bookNo.book + " " + no + " = " + (sum * 100).toFixed(1) + "%" });
      }
      if (bookYes) {
        const sum = noEff + implied(bookYes.price);
        if (sum < 0.99) out.arbs.push({ margin: 1 - sum,
          detail: "Kalshi NO/" + no + " (" + Math.round(noEff * 100) + "c) + " + bookYes.book + " " + yes + " = " + (sum * 100).toFixed(1) + "%" });
      }
      return out;
    });
    rows.sort((a, b) => {
      const sa = (b.mkt ? b.arbs.length : 0) * 10 + (b.edges?.length ? Math.max(...b.edges.map((e) => e.pct)) : 0);
      const sb = (a.mkt ? a.arbs.length : 0) * 10 + (a.edges?.length ? Math.max(...a.edges.map((e) => e.pct)) : 0);
      return sb - sa;
    });
    el.innerHTML = rows.map((r) => {
      if (!r.mkt) {
        return '<div class="edge-game"><div class="edge-team"><div class="lbl">Game</div>' +
          '<div class="v">' + esc(r.game.away_team) + " @ " + esc(r.game.home_team) + '</div></div>' +
          '<div class="edge-team"><span class="pill pill-nomkt">NO KALSHI MARKET</span></div>' +
          "<div></div><div></div><div></div></div>";
      }
      const cls = r.arbs.length ? "has-arb" : r.edges.length ? "has-edge" : "";
      const flags = [
        ...r.arbs.map((a) => '<span class="pill pill-arb" title="' + esc(a.detail) + '">ARB +' + (a.margin * 100).toFixed(1) + "%</span>"),
        ...r.edges.map((e) => '<span class="pill pill-edge" title="' + esc(e.detail) + '">EDGE ' + esc(e.side) + " +" + (e.pct * 100).toFixed(1) + "%</span>"),
      ].join("") || '<span class="pill pill-nomkt">ALIGNED</span>';
      return '<div class="edge-game ' + cls + '">' +
        '<div class="edge-team"><div class="lbl">Game</div><div class="v">' + esc(r.game.away_team) +
        " @ " + esc(r.game.home_team) + '</div><div class="sub">' + esc(relTime(r.game.commence_time)) + "</div></div>" +
        '<div class="edge-team"><div class="lbl">Kalshi YES: ' + esc(r.yes) + '</div><div class="v">' +
        Math.round(r.yesEff * 100) + '%</div><div class="sub">ask ' + (r.mkt.yes_ask ?? "—") +
        'c + fee · vol ' + (r.mkt.volume ?? "—") + "</div></div>" +
        '<div class="edge-team"><div class="lbl">Book: ' + esc(r.yes) + '</div><div class="v">' +
        (r.bookYes ? (implied(r.bookYes.price) * 100).toFixed(1) + "%" : "—") + '</div><div class="sub">' +
        (r.bookYes ? esc(r.bookYes.book) + " " + (r.bookYes.price > 0 ? "+" : "") + r.bookYes.price : "no line") + "</div></div>" +
        '<div class="edge-team"><div class="lbl">Book: ' + esc(r.no) + '</div><div class="v">' +
        (r.bookNo ? (implied(r.bookNo.price) * 100).toFixed(1) + "%" : "—") + '</div><div class="sub">' +
        (r.bookNo ? esc(r.bookNo.book) + " " + (r.bookNo.price > 0 ? "+" : "") + r.bookNo.price : "no line") + "</div></div>" +
        '<div class="edge-flags">' + flags + "</div></div>";
    }).join("") || '<div class="skeleton">No games</div>';
  }

  /* ---------- injected UI ---------- */
  function injectUI() {
    if ($("nfl-hub")) return;
    const style = document.createElement("style");
    style.textContent = [
      "#nfl-hub{max-width:1200px;margin:40px auto 60px;padding:0 20px;color:#e6edf3;font:14px/1.5 -apple-system,'Segoe UI',Roboto,sans-serif}",
      "#nfl-hub .hub-head{display:flex;align-items:center;gap:14px;flex-wrap:wrap;padding:14px 16px;background:#161b22;border:1px solid #2d333b;border-radius:8px 8px 0 0}",
      "#nfl-hub .hub-head h2{font-size:16px;margin:0}",
      "#nfl-hub #last-updated{color:#8b949e;font-size:12px}",
      "#nfl-hub #last-updated .dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:#3fb950;margin-right:5px;animation:nflpulse 2s infinite}",
      "@keyframes nflpulse{50%{opacity:.4}}",
      "#nfl-hub #refresh-btn{margin-left:auto;background:#1c2330;color:#e6edf3;border:1px solid #2d333b;border-radius:6px;padding:6px 14px;cursor:pointer;font-size:13px}",
      "#nfl-hub #refresh-btn:hover{border-color:#58a6ff}",
      "#nfl-hub nav{display:flex;gap:4px;padding:8px 12px 0;background:#161b22;border:1px solid #2d333b;border-top:none;flex-wrap:wrap}",
      "#nfl-hub nav button{background:none;border:none;border-bottom:2px solid transparent;color:#8b949e;padding:8px 12px;cursor:pointer;font-size:13px}",
      "#nfl-hub nav button.active{color:#e6edf3;border-bottom-color:#3fb950}",
      "#nfl-hub nav button .badge{background:#1c2330;border-radius:10px;padding:1px 7px;font-size:11px;margin-left:5px}",
      "#nfl-hub .hub-body{background:#0d1117;border:1px solid #2d333b;border-top:none;border-radius:0 0 8px 8px;padding:16px}",
      "#nfl-hub .tab{display:none}#nfl-hub .tab.active{display:block}",
      "#nfl-hub .panel{background:#161b22;border:1px solid #2d333b;border-radius:8px;padding:16px;margin-bottom:16px}",
      "#nfl-hub .panel h2{font-size:15px;margin:0 0 12px;color:#58a6ff}",
      "#nfl-hub .muted{color:#8b949e}#nfl-hub .err{color:#f85149}",
      "#nfl-hub .skeleton{color:#8b949e;padding:20px;text-align:center}",
      "#nfl-hub .news-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:12px}",
      "#nfl-hub .news-card{background:#161b22;border:1px solid #2d333b;border-radius:8px;padding:14px;display:flex;flex-direction:column;gap:8px}",
      "#nfl-hub .news-card:hover{border-color:#58a6ff}",
      "#nfl-hub .news-card a{color:#e6edf3;text-decoration:none;font-weight:600}",
      "#nfl-hub .news-card a:hover{color:#58a6ff}",
      "#nfl-hub .news-meta{display:flex;gap:8px;align-items:center;font-size:11px}",
      "#nfl-hub .src{background:#1c2330;border:1px solid #2d333b;border-radius:4px;padding:1px 7px;color:#8b949e}",
      "#nfl-hub .news-desc{font-size:13px;color:#8b949e}",
      "#nfl-hub table{width:100%;border-collapse:collapse;font-size:13px}",
      "#nfl-hub th,#nfl-hub td{text-align:left;padding:7px 10px;border-bottom:1px solid #2d333b}",
      "#nfl-hub th{color:#8b949e;font-size:11px;text-transform:uppercase}",
      "#nfl-hub tr:hover td{background:#1c2330}",
      "#nfl-hub .status{border-radius:4px;padding:1px 8px;font-size:11px;font-weight:600}",
      "#nfl-hub .st-out{background:rgba(248,81,73,.15);color:#f85149}",
      "#nfl-hub .st-q,#nfl-hub .st-doubtful{background:rgba(210,153,34,.15);color:#d29922}",
      "#nfl-hub .st-other{background:rgba(88,166,255,.15);color:#58a6ff}",
      "#nfl-hub select,#nfl-hub input[type=text]{background:#1c2330;color:#e6edf3;border:1px solid #2d333b;border-radius:6px;padding:6px 10px;font-size:13px}",
      "#nfl-hub .controls{display:flex;gap:10px;margin-bottom:12px;flex-wrap:wrap}",
      "#nfl-hub .odds-game{margin-bottom:18px}#nfl-hub .odds-game h3{font-size:14px;margin:0 0 8px}",
      "#nfl-hub .odds-row{display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px;margin-bottom:6px}",
      "#nfl-hub .odds-cell{background:#1c2330;border:1px solid #2d333b;border-radius:6px;padding:8px 10px;font-size:13px}",
      "#nfl-hub .odds-cell .book{font-size:10px;color:#8b949e;text-transform:uppercase}",
      "#nfl-hub .odds-cell .val{font-weight:700}#nfl-hub .odds-cell.best{border-color:#3fb950}",
      "#nfl-hub .kbar-row{display:grid;grid-template-columns:1fr 60px;gap:10px;align-items:center;margin-bottom:8px}",
      "#nfl-hub .kbar-label{font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}",
      "#nfl-hub .kbar-track{grid-column:1/-1;background:#1c2330;border-radius:4px;height:18px;margin-top:-4px}",
      "#nfl-hub .kbar-fill{background:linear-gradient(90deg,#1f6feb,#58a6ff);height:100%;border-radius:4px;min-width:2px}",
      "#nfl-hub .kbar-pct{font-weight:700;font-size:13px;text-align:right}",
      "#nfl-hub .depth-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px}",
      "#nfl-hub .depth-pos{background:#1c2330;border:1px solid #2d333b;border-radius:6px;padding:10px}",
      "#nfl-hub .depth-pos h4{font-size:12px;color:#58a6ff;margin:0 0 6px}",
      "#nfl-hub .depth-pos .player{font-size:12px;padding:2px 0}",
      "#nfl-hub .depth-pos .player.starter{font-weight:700}",
      "#nfl-hub .depth-pos .player.starter::before{content:'\\25CF ';color:#3fb950;font-size:9px}",
      "#nfl-hub .tx-item{display:flex;gap:10px;padding:8px 0;border-bottom:1px solid #2d333b;font-size:13px;align-items:baseline}",
      "#nfl-hub .tx-type{background:#1c2330;border-radius:4px;padding:1px 8px;font-size:11px;color:#58a6ff;white-space:nowrap}",
      "#nfl-hub .tx-date{color:#8b949e;font-size:11px;white-space:nowrap;margin-left:auto}",
      "#nfl-hub .pill{display:inline-block;border-radius:4px;padding:1px 7px;font-size:10px;font-weight:700}",
      "#nfl-hub .pill-edge{background:rgba(63,185,80,.15);color:#3fb950}",
      "#nfl-hub .pill-arb{background:rgba(210,153,34,.2);color:#d29922}",
      "#nfl-hub .pill-nomkt{background:#1c2330;color:#8b949e}",
      "#nfl-hub .edge-game{border:1px solid #2d333b;border-radius:8px;padding:12px 14px;margin-bottom:10px;display:grid;grid-template-columns:1.2fr 1fr 1fr 1fr auto;gap:10px;align-items:center}",
      "#nfl-hub .edge-game.has-arb{border-color:#d29922}#nfl-hub .edge-game.has-edge{border-color:#3fb950}",
      "#nfl-hub .edge-team{font-size:13px}",
      "#nfl-hub .edge-team .lbl{font-size:10px;text-transform:uppercase;color:#8b949e}",
      "#nfl-hub .edge-team .v{font-weight:700}#nfl-hub .edge-team .sub{font-size:11px;color:#8b949e}",
      "#nfl-hub .edge-flags{display:flex;flex-direction:column;gap:4px;align-items:flex-end}",
      "@media (max-width:700px){#nfl-hub .edge-game{grid-template-columns:1fr}#nfl-hub .edge-flags{align-items:flex-start}#nfl-hub .odds-row{grid-template-columns:1fr}}"
    ].join("\n");
    document.head.appendChild(style);

    const hub = document.createElement("div");
    hub.id = "nfl-hub";
    hub.innerHTML =
      '<div class="hub-head"><h2>📊 Live Data Hub</h2>' +
      '<span id="last-updated"><span class="dot"></span>loading…</span>' +
      '<button id="refresh-btn">↻ Refresh</button></div>' +
      '<nav id="tabs">' +
      '<button data-tab="news" class="active">News <span class="badge" id="cnt-news"></span></button>' +
      '<button data-tab="injuries">Injuries <span class="badge" id="cnt-injuries"></span></button>' +
      '<button data-tab="odds">Odds</button>' +
      '<button data-tab="kalshi">Kalshi</button>' +
      '<button data-tab="depth">Depth Charts</button>' +
      '<button data-tab="tx">Transactions <span class="badge" id="cnt-tx"></span></button>' +
      '<button data-tab="edge">⚡ Edge / Arb</button></nav>' +
      '<div class="hub-body">' +
      '<section class="tab active" id="tab-news"><div class="news-grid" id="news-grid"><div class="skeleton">Loading news…</div></div></section>' +
      '<section class="tab" id="tab-injuries"><div class="panel"><div class="controls">' +
      '<select id="inj-team"><option value="">All teams</option></select>' +
      '<input type="text" id="inj-search" placeholder="Search player…"></div>' +
      '<div id="inj-table"></div></div></section>' +
      '<section class="tab" id="tab-odds"><div id="odds-body"><div class="skeleton">Loading odds…</div></div></section>' +
      '<section class="tab" id="tab-kalshi"><div class="panel"><h2>Kalshi — NFL markets (implied probability)</h2>' +
      '<div id="kalshi-body"><div class="skeleton">Loading…</div></div></div></section>' +
      '<section class="tab" id="tab-depth"><div class="panel"><div class="controls">' +
      '<select id="depth-team"></select></div><div id="depth-body" class="depth-grid"></div></div></section>' +
      '<section class="tab" id="tab-tx"><div class="panel"><div id="tx-body"><div class="skeleton">Loading…</div></div></div></section>' +
      '<section class="tab" id="tab-edge"><div class="panel"><h2>Cross-Market: Kalshi vs FanDuel / DraftKings</h2>' +
      '<p class="muted" style="font-size:12px;margin-bottom:12px">Kalshi implied % (fee-adjusted) vs best book moneyline. ' +
      '<span class="pill pill-edge">EDGE</span> = Kalshi side cheaper than book implied. ' +
      '<span class="pill pill-arb">ARB</span> = Kalshi one side + book other side &lt; 100%.</p>' +
      '<div id="edge-body"><div class="skeleton">Loading…</div></div></div></section>' +
      "</div>";
    document.body.appendChild(hub);

    $("tabs").addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-tab]");
      if (!btn) return;
      document.querySelectorAll("#nfl-hub nav button[data-tab]").forEach((b) => b.classList.toggle("active", b === btn));
      document.querySelectorAll("#nfl-hub .tab").forEach((t) =>
        t.classList.toggle("active", t.id === "tab-" + btn.dataset.tab));
    });
  }

  /* ---------- orchestrator ---------- */
  async function refresh() {
    const btn = $("refresh-btn");
    if (btn) btn.textContent = "↻ Refreshing…";
    try {
      const lu = await fetchJSON("last_update");
      const el = $("last-updated");
      if (el) el.innerHTML = '<span class="dot"></span>updated ' + esc(relTime(lu.updated_at));
    } catch {}
    await Promise.all([
      loadPanel("news", renderNews),
      loadPanel("injuries", renderInjuries),
      loadPanel("odds", renderOdds),
      loadPanel("kalshi", renderKalshi),
      loadPanel("depth_charts", renderDepth),
      loadPanel("transactions", renderTx),
    ]);
    try { renderEdge(); } catch (e) { console.warn("[NFLPanels] edge", e); }
    if (btn) btn.textContent = "↻ Refresh";
  }

  window.NFLPanels = { refresh, renderEdge, data: D };

  function boot() { injectUI(); refresh(); setInterval(refresh, 5 * 60 * 1000); }
  if (document.readyState === "loading")
    document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
