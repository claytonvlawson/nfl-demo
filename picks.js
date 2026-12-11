/* picks.js - adds a Picks tab to the NFL hub. */
(function () {
  "use strict";
  var D = { picks: [] };
  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return (s == null ? "" : String(s)).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }

  function addTab() {
    var nav = document.querySelector("#nfl-hub nav");
    if (!nav || $("tab-picks")) return;
    var style = document.createElement("style");
    style.textContent = [
      "#nfl-hub .pick-card{display:grid;grid-template-columns:36px 1.4fr auto auto 1fr;gap:12px;align-items:center;background:#161b22;border:1px solid #2d333b;border-radius:8px;padding:12px 14px;margin-bottom:10px}",
      "#nfl-hub .pick-card.hi{border-color:#3fb950}",
      "#nfl-hub .pick-card.mid{border-color:#d29922}",
      "#nfl-hub .pick-rank{color:#8b949e;font-weight:700}",
      "#nfl-hub .pick-player{font-weight:700}",
      "#nfl-hub .pick-market{font-size:12px;color:#8b949e}",
      "#nfl-hub .pick-pnum{font-size:20px;font-weight:800;color:#58a6ff}",
      "#nfl-hub .pick-plbl{font-size:10px;color:#8b949e;text-transform:uppercase}",
      "#nfl-hub .pick-detail{font-size:11px;color:#8b949e}",
      "#nfl-hub .pick-book{font-size:11px;color:#8b949e;text-align:right}",
      "@media (max-width:700px){#nfl-hub .pick-card{grid-template-columns:1fr;gap:6px}}"
    ].join("\n");
    document.head.appendChild(style);
    var btn = document.createElement("button");
    btn.setAttribute("data-tab", "picks");
    btn.textContent = "\u{1F3AF} Picks";
    nav.appendChild(btn);
    var sec = document.createElement("section");
    sec.className = "tab";
    sec.id = "tab-picks";
    sec.innerHTML = '<div class="panel"><h2>\u{1F3AF} Model Picks - past performance vs. current lines</h2>' +
      '<p class="muted" style="font-size:12px;margin-bottom:12px">Recency-weighted projection (last 5 games) vs. best DK/FD line. P(win) from a normal model on the player\'s game-log variance. Sorted by confidence x edge.</p>' +
      '<div id="picks-body"><div class="skeleton">Loading picks...</div></div></div>';
    $("nfl-hub").appendChild(sec);
  }

  function render() {
    var el = $("picks-body");
    if (!el) return;
    if (!D.picks.length) {
      el.innerHTML = '<div class="skeleton">No picks yet - run the picks workflow (needs ODDS_API_KEY + game logs)</div>';
      return;
    }
    el.innerHTML = D.picks.map(function (p, i) {
      var conf = p.p_win >= 0.65 ? "hi" : p.p_win >= 0.55 ? "mid" : "";
      var over = p.side === "OVER";
      return '<div class="pick-card ' + conf + '">' +
        '<div class="pick-rank">#' + (i + 1) + '</div>' +
        '<div><div class="pick-player">' + esc(p.player) + '</div>' +
        '<div class="pick-market">' + esc(p.market) + ' - line ' + p.line + '</div></div>' +
        '<div><span class="pill ' + (over ? "pill-edge" : "pill-arb") + '">' + p.side + '</span></div>' +
        '<div><div class="pick-pnum">' + Math.round(p.p_win * 100) + '%</div><div class="pick-plbl">win prob</div></div>' +
        '<div><div class="pick-detail">proj ' + p.proj + ' (sd ' + p.sd + ') - ' + p.games + ' games - last 5: ' + p.last5.join(", ") + '</div>' +
        '<div class="pick-book">' + esc(p.book) + ' ' + (p.odds > 0 ? "+" : "") + p.odds + ' - implied ' + Math.round(p.implied * 100) + '% - edge <b>' + (p.edge >= 0 ? "+" : "") + (p.edge * 100).toFixed(1) + '%</b></div></div>' +
        '</div>';
    }).join("");
  }

  async function load() {
    try {
      var r = await fetch("data/picks.json?t=" + Date.now(), { cache: "no-store" });
      if (r.ok) { D.picks = (await r.json()).picks || []; render(); }
    } catch (e) { console.warn("[NFLPicks]", e); }
  }

  function boot() {
    var tries = 0;
    (function wait() {
      if (document.querySelector("#nfl-hub nav")) {
        addTab();
        load();
        setInterval(load, 5 * 60 * 1000);
      } else if (++tries < 20) setTimeout(wait, 250);
    })();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
