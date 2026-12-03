// SharpLab — Evens renderer. Registers window.DailyRenderers["evens"]:
//   mount(boardEl, board, { onSolved, onMove })
//   getMoves()   -> grabs in order, each a list of card values
//   teardown()
//
// Board from the server: { k, deck }. Cards are k-bit numbers (bit b = colour b); the first k+1
// deck cards are the opening table. Rules mirror shared/daily_games/evens.py: a grab is any set of
// table cards whose XOR is 0 (every colour an even number of times). It clears the moment the
// lights go dark, and each slot refills from the deck. Solved = table and deck both empty.
//
// Keys: 1-7 toggle a slot, Esc clears the selection.
(function () {
  "use strict";

  window.DailyRenderers = window.DailyRenderers || {};

  const COLS = ["--cat-1", "--cat-2", "--cat-3", "--cat-4", "--cat-5", "--cat-6"];
  const STUCK_MS = 25000;

  let k = 6, table = [], rest = [], grabs = [], sel = new Set(), cbs = {}, rootEl = null;
  let fresh = new Set(), nudge = null, lastGrabAt = 0, stuckTimer = null, done = false;

  const xor = (cards) => cards.reduce((x, c) => x ^ c, 0);

  // Smallest grab on the table (for the "stuck?" hint). ≤ 7 cards → ≤ 127 subsets.
  function findGrab() {
    const cards = table.filter(Boolean);
    let best = null;
    for (let m = 1; m < 1 << cards.length; m++) {
      const pick = cards.filter((_, i) => (m >> i) & 1);
      if (xor(pick) === 0 && (!best || pick.length < best.length)) best = pick;
    }
    return best;
  }

  function dots(v) {
    let h = "";
    for (let b = 0; b < k; b++) h += (v >> b) & 1 ? `<i style="background:var(${COLS[b]})"></i>` : "<i></i>";
    return h;
  }

  function render() {
    const x = xor([...sel]);
    const lights = COLS.slice(0, k).map((c, b) => {
      const on = (x >> b) & 1;
      return `<span class="ev-light${on ? " on" : ""}" style="${on ? `background:var(${c});border-color:var(${c});color:var(${c})` : ""}"></span>`;
    }).join("");
    const cards = table.map((v, i) => {
      const cls = ["ev-card", v ? "" : "empty", sel.has(v) ? "sel" : "", fresh.has(v) ? "fresh" : "",
                   nudge === v && !sel.has(v) ? "nudge" : ""].join(" ");
      return `<button class="${cls}" data-v="${v}" aria-label="card ${i + 1}">${dots(v)}<b>${i + 1}</b></button>`;
    }).join("");
    const left = rest.length ? `${rest.length} in the deck` : table.some(Boolean) ? "last cards!" : "cleared!";
    rootEl.innerHTML = `<div class="ev-lights">${lights}</div>
      <div class="ev-table k${k}">${cards}</div>
      <div class="ev-foot"><span class="ev-left">${left}</span>
        <button class="btn ghost ev-stuck${!done && !nudge && Date.now() - lastGrabAt > STUCK_MS ? "" : " hidden"}">stuck? show me one card</button></div>`;
    rootEl.querySelectorAll(".ev-card").forEach((el) => (el.onpointerdown = (e) => { e.preventDefault(); tap(+el.dataset.v); }));
    rootEl.querySelector(".ev-stuck").onclick = () => { const g = findGrab(); nudge = g && g[0]; render(); };
    fresh.clear();
  }

  function tap(v) {
    if (done || !v) return;
    sel.has(v) ? sel.delete(v) : sel.add(v);
    if (sel.size && xor([...sel]) === 0) grab();
    render();
  }

  function grab() {
    const cards = [...sel];
    grabs.push(cards);
    for (const c of cards) {
      const next = rest.length ? rest.shift() : 0;
      table[table.indexOf(c)] = next;
      if (next) fresh.add(next);
    }
    sel.clear(); nudge = null; lastGrabAt = Date.now();
    if (navigator.vibrate) try { navigator.vibrate(12); } catch (_) {}
    if (cbs.onMove) cbs.onMove(grabs.reduce((n, g) => n + g.length, 0));
    if (!table.some(Boolean)) {
      done = true;
      rootEl.classList.add("solved");
      if (cbs.onSolved) setTimeout(cbs.onSolved, 0);
    }
  }

  function onKey(e) {
    if (e.target && /INPUT|TEXTAREA/.test(e.target.tagName)) return;
    const i = Number(e.key) - 1;
    if (i >= 0 && i < table.length) { e.preventDefault(); tap(table[i]); }
    else if (e.key === "Escape") { sel.clear(); render(); }
  }

  function styles() {
    if (document.getElementById("ev-styles")) return;
    const s = document.createElement("style");
    s.id = "ev-styles";
    s.textContent = `
      .ev-board { display:flex; flex-direction:column; align-items:center; gap:14px; user-select:none; touch-action:manipulation; }
      .ev-lights { display:flex; gap:12px; }
      .ev-light { width:24px; height:24px; border-radius:50%; border:2px solid var(--line-2); transition:background .2s, box-shadow .2s; }
      .ev-light.on { box-shadow:0 0 14px currentColor; }
      .ev-table { display:flex; flex-wrap:wrap; justify-content:center; gap:10px; max-width:440px; width:100%; }
      .ev-table .ev-card { flex:0 0 calc((100% - 30px) / 4); }
      .ev-table.k4 .ev-card, .ev-table.k5 .ev-card { flex-basis:calc((100% - 30px) / 3.4); }
      .ev-card { position:relative; aspect-ratio:4/5; border-radius:var(--radius-lg, 14px); background:var(--surface);
                 border:2px solid var(--line); display:grid; grid-template-columns:1fr 1fr; grid-auto-rows:1fr;
                 padding:12px; gap:6px; place-items:center; cursor:pointer; color:inherit; font:inherit;
                 transition:transform .15s ease, border-color .15s, background .2s; }
      .ev-card i { width:clamp(14px, 4.5vw, 22px); aspect-ratio:1; border-radius:50%; display:block; }
      .ev-card b { position:absolute; top:4px; left:7px; font:600 10px var(--font-mono, monospace); color:var(--muted); }
      .ev-card.sel { transform:translateY(-6px); border-color:var(--text); background:var(--surface-2); }
      .ev-card.nudge { border-color:var(--accent); }
      .ev-card.empty { visibility:hidden; }
      .ev-card.fresh { animation:ev-arrive .45s ease; }
      @keyframes ev-arrive { from { opacity:0; transform:scale(.9); } to { opacity:1; transform:none; } }
      .ev-foot { display:flex; flex-direction:column; align-items:center; gap:8px; }
      .ev-left { font:600 13px var(--font-mono, monospace); color:var(--muted); }
      .ev-stuck.hidden { display:none; }
      .ev-board.solved .ev-left { color:var(--ok); }
      @media (prefers-reduced-motion: reduce) { .ev-card, .ev-card.fresh { transition:none; animation:none; } }`;
    document.head.appendChild(s);
  }

  window.DailyRenderers.evens = {
    mount(boardEl, board, callbacks) {
      styles();
      k = board.k;
      table = board.deck.slice(0, k + 1);
      rest = board.deck.slice(k + 1);
      grabs = []; sel = new Set(); fresh = new Set(); nudge = null; done = false;
      cbs = callbacks || {};
      lastGrabAt = Date.now();
      rootEl = document.createElement("div");
      rootEl.className = "ev-board";
      boardEl.innerHTML = "";
      boardEl.appendChild(rootEl);
      document.addEventListener("keydown", onKey);
      stuckTimer = setInterval(() => { if (!done && !nudge && Date.now() - lastGrabAt > STUCK_MS && rootEl.querySelector(".ev-stuck.hidden")) render(); }, 1000);
      render();
    },
    getMoves: () => grabs.map((g) => g.slice()),
    teardown() {
      document.removeEventListener("keydown", onKey);
      clearInterval(stuckTimer);
      rootEl = null;
    },
  };
})();
