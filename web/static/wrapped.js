// SharpLab Wrapped — Spotify-style story decks: one for the server, one per regular. Data comes from the
// members-only /api/v1/wrapped (built offline by scripts/wrapped_build.py).
(function () {
  "use strict";
  const app = document.getElementById("app");
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const num = (n) => Number(n || 0).toLocaleString();
  const hour = (h) => `${h % 12 || 12}${h < 12 ? "am" : "pm"}`;
  const day = (d) => new Date(d + "T12:00:00").toLocaleDateString(undefined, { month: "long", day: "numeric" });
  const MON = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  // Custom server emoji arrive as names (no image id kept) — show them as :name:.
  const emo = (e) => (/^\w+$/.test(e) ? `:${esc(e)}:` : esc(e));
  let D;

  // ---- slide building blocks ----
  const slide = (c, body, last = false) => ({ c, body, last });
  const k = (t) => `<div class="st-k">${t}</div>`;
  // Shrink long text (channel names, duos) so it fits on one line instead of breaking mid-word.
  const big = (t) => {
    const n = t.replace(/<[^>]+>|&\w+;/g, "x").length;
    return `<div class="st-big"${n > 7 ? ` style="font-size:${Math.max(30, Math.floor(540 / n))}px"` : ""}>${t}</div>`;
  };
  const sub = (t) => `<p class="st-sub">${t}</p>`;
  const rank = (rows, fmt) => `<ol class="st-rank">${rows.map((r, i) => {
    const [a, b] = fmt(r);
    return `<li style="--i:${i}"><em>${i + 1}</em><span>${a}</span><b>${b}</b></li>`;
  }).join("")}</ol>`;
  const bars = (vals, hot) => {
    const max = Math.max(1, ...vals);
    return `<div class="st-bars">${vals.map((v, i) => `<div class="${i === hot ? "hot" : ""}" style="height:${(100 * v) / max}%;--i:${i}"></div>`).join("")}</div>`;
  };
  const hourAxis = `<div class="st-axis"><span>12am</span><span>6am</span><span>12pm</span><span>6pm</span><span>11pm</span></div>`;
  const quote = (q, line) => `<blockquote class="st-quote"><p>${esc(q.text) || "<i>(an attachment)</i>"}</p>
    <footer>${line}</footer></blockquote>`;

  function serverDeck(S, year) {
    const L = S.llm || {};
    const months = S.months.map(([m, n]) => [+m.slice(5) - 1, n]);
    const topM = months.reduce((a, b) => (b[1] > a[1] ? b : a), months[0]);
    const peakH = S.hours.indexOf(Math.max(...S.hours));
    const out = [
      slide(1, `${k(`SharpLab · ${esc(year)}`)}<h1 class="st-title">The server's<br>year, wrapped.</h1>${sub("Tap to start.")}`),
      slide(2, `${k("This year we sent")}${big(num(S.messages))}<div class="st-unit">messages</div>
        ${sub(`${num(S.members)} people, from ${day(S.from)} to ${day(S.to)}. Plus ${num(S.reactions)} reactions.`)}`),
      slide(3, `${k("Busiest month")}${big(MON[topM[0]])}${sub(`${num(topM[1])} messages`)}
        ${bars(months.map((m) => m[1]), months.indexOf(topM))}
        <div class="st-axis">${months.map((m) => `<span>${MON[m[0]][0]}</span>`).join("")}</div>`),
      slide(4, `${k("The single loudest day")}${big(day(S.busiest_day[0]))}${sub(`${num(S.busiest_day[1])} messages in one day. Something happened.`)}`),
    ];
    if (L.topics) out.push(slide(5, `${k("What we talked about")}${rank(L.topics.slice(0, 6), (t) => [esc(t), ""])}`));
    if (L.months) out.push(slide(6, `${k("Month by month")}<div class="st-months">${Object.entries(L.months).map(([m, t]) =>
      `<div><b>${esc(m)}</b><span>${esc(t)}</span></div>`).join("")}</div>`));
    out.push(
      slide(7, `${k("Peak hour")}${big(hour(peakH))}${sub("ET. That's when the server is loudest.")}${bars(S.hours, peakH)}${hourAxis}`),
      slide(8, `${k("Top talkers")}${rank(S.top_talkers.slice(0, 5), (r) => [esc(r[0]), num(r[1])])}`),
      slide(1, `${k("Where it happened")}${rank(S.channels.slice(0, 5), (r) => ["#" + esc(r[0]), num(r[1])])}`),
    );
    if (S.duos.length) out.push(slide(2, `${k("Best duos")}${big(`${esc(S.duos[0][0])} <span class="st-amp">&amp;</span> ${esc(S.duos[0][1])}`)}
      ${sub(`${num(S.duos[0][2])} replies to each other.`)}${rank(S.duos.slice(1, 4), (r) => [`${esc(r[0])} &amp; ${esc(r[1])}`, num(r[2])])}`));
    out.push(
      slide(3, `${k("Top emoji")}<div class="st-emoji">${S.emoji.slice(0, 5).map((e, i) => `<div style="--i:${i}"><span>${emo(e[0])}</span><b>${num(e[1])}</b></div>`).join("")}</div>`),
      slide(4, `${k("Words we couldn't stop saying")}<div class="st-chips">${S.words.slice(0, 14).map((w, i) => `<span style="--i:${i}">${esc(w[0])}</span>`).join("")}</div>`),
    );
    if (S.top_messages[0]) {
      const q = S.top_messages[0];
      out.push(slide(5, `${k("Message of the year")}${quote(q, `${esc(q.name)} · #${esc(q.ch)} · ${num(q.reacts)} reactions ${q.emoji.map(emo).join(" ")}`)}`));
    }
    if (S.top_messages.length > 1) out.push(slide(6, `${k("Honourable mentions")}${S.top_messages.slice(1, 4).map((q) =>
      quote(q, `${esc(q.name)} · ${num(q.reacts)} reactions`)).join("")}`));
    out.push(slide(7, `${k(`SharpLab Wrapped ${esc(year)}`)}${L.blurb ? `<p class="st-blurb">${esc(L.blurb)}</p>` : ""}
      <div class="st-sum">
        <div><span>Messages</span><b>${num(S.messages)}</b></div>
        <div><span>People</span><b>${num(S.members)}</b></div>
        <div><span>Top talker</span><b>${esc((S.top_talkers[0] || [])[0])}</b></div>
        <div><span>Top emoji</span><b>${emo((S.emoji[0] || [""])[0])}</b></div>
        <div><span>Busiest month</span><b>${MON[topM[0]]}</b></div>
        <div><span>Peak hour</span><b>${hour(peakH)}</b></div>
      </div>`, true));
    return out;
  }

  function personDeck(P, year) {
    const L = P.llm || {};
    const X = P.sharplab || {};
    const first = P.name.split(/\s+/)[0];
    const out = [
      slide(4, `${k(`${esc(year)} Wrapped`)}<h1 class="st-title">${esc(first)},<br>this was<br>your year.</h1>${sub("Tap to start.")}`),
      slide(1, `${k("You sent")}${big(num(P.messages))}<div class="st-unit">messages</div>
        ${sub(`That's #${P.rank} in the server and ${P.share}% of everything anyone said.`)}`),
      slide(2, `${k("Longest streak")}${big(num(P.streak))}<div class="st-unit">days in a row</div>
        ${sub(`You showed up on ${num(P.active_days)} different days this year.`)}`),
      slide(3, `${k("You're most yourself at")}${big(hour(P.peak_hour))}
        ${sub(P.night_owl >= 10 ? `${P.night_owl}% of your messages came after midnight. Certified night owl 🦉` : "ET, give or take.")}
        ${bars(P.hours, P.peak_hour)}${hourAxis}`),
    ];
    if (P.channels.length) out.push(slide(5, `${k("Your home channel")}${big("#" + esc(P.channels[0][0]))}
      ${sub(`${num(P.channels[0][1])} messages there.`)}${rank(P.channels.slice(1, 4), (r) => ["#" + esc(r[0]), num(r[1])])}`));
    if (P.words.length) out.push(slide(6, `${k("Words that are so you")}<div class="st-chips">${P.words.slice(0, 10).map((w, i) => `<span style="--i:${i}">${esc(w)}</span>`).join("")}</div>
      ${sub("Words you used way more than everyone else.")}`));
    if (P.emoji.length) out.push(slide(7, `${k("Your emoji")}<div class="st-emoji">${P.emoji.slice(0, 5).map((e, i) => `<div style="--i:${i}"><span>${emo(e[0])}</span><b>${num(e[1])}</b></div>`).join("")}</div>`));
    if (P.replies_to.length || P.replied_by.length) {
      const bff = (P.replies_to[0] || P.replied_by[0])[0];
      out.push(slide(8, `${k("Your person")}${big(esc(bff))}${sub("The one you went back and forth with most.")}
        <div class="st-two">
          ${P.replies_to.length ? `<div>${k("You reply to")}${rank(P.replies_to.slice(0, 3), (r) => [esc(r[0]), num(r[1])])}</div>` : ""}
          ${P.replied_by.length ? `<div>${k("Replies to you")}${rank(P.replied_by.slice(0, 3), (r) => [esc(r[0]), num(r[1])])}</div>` : ""}
        </div>`));
    }
    if (P.top_message) out.push(slide(1, `${k("Your biggest hit")}${quote(P.top_message, `#${esc(P.top_message.ch)} · ${day(P.top_message.date)} · ${num(P.top_message.reacts)} reactions ${P.top_message.emoji.map(emo).join(" ")}`)}`));
    out.push(slide(2, `${k("Where it all started")}${quote(P.first, `Your first message of the year · ${day(P.first.date)}`)}`));
    const lab = [];
    if (X.casino) lab.push(["🎰 Casino", `${num(X.casino.hands)} hands`, `mostly ${esc(X.casino.top_game)} · net ${X.casino.net >= 0 ? "+" : ""}${num(X.casino.net)} 🪙`]);
    if (X.dailies) lab.push(["🧩 Dailies", `${num(X.dailies.solved)} solved`, `of ${num(X.dailies.played)} played`]);
    if (X.pickem) lab.push(["🏀 Pick'em", `${num(X.pickem.hits)}/${num(X.pickem.graded)}`, `${X.pickem.graded ? Math.round((100 * X.pickem.hits) / X.pickem.graded) : 0}% right`]);
    if (X.stocks) lab.push(["📈 Stocks", `${num(X.stocks.trades)} trades`, `most traded ${esc(X.stocks.top_ticker)}`]);
    if (X.bets) lab.push(["🎯 Bets", `${num(X.bets.bets)} logged`, X.bets.clv != null ? `avg CLV ${X.bets.clv.toFixed(1)}%` : ""]);
    if (X.achievements) lab.push(["🏆 Achievements", `${num(X.achievements.n)}`, "unlocked"]);
    if (lab.length) out.push(slide(3, `${k("Around SharpLab")}<div class="st-lab">${lab.map(([a, b, c], i) =>
      `<div style="--i:${i}"><span>${a}</span><b>${b}</b><small>${c}</small></div>`).join("")}</div>`));
    if (L.persona) out.push(slide(4, `${k("Your 2026 persona")}<h1 class="st-title st-persona">${esc(L.persona)}</h1>
      ${L.blurb ? `<p class="st-blurb">${esc(L.blurb)}</p>` : ""}`));
    out.push(slide(5, `${k(`${esc(P.name)} · Wrapped ${esc(year)}`)}${L.persona ? `<div class="st-mid">${esc(L.persona)}</div>` : ""}
      <div class="st-sum">
        <div><span>Messages</span><b>${num(P.messages)}</b></div>
        <div><span>Rank</span><b>#${P.rank}</b></div>
        <div><span>Streak</span><b>${num(P.streak)}d</b></div>
        <div><span>Peak hour</span><b>${hour(P.peak_hour)}</b></div>
        <div><span>Home</span><b>#${esc((P.channels[0] || [""])[0])}</b></div>
        <div><span>Emoji</span><b>${emo((P.emoji[0] || [""])[0])}</b></div>
      </div>
      ${L.topics ? `<div class="st-chips sm">${L.topics.slice(0, 4).map((t) => `<span>${esc(t)}</span>`).join("")}</div>` : ""}`, true));
    return out;
  }

  // ---- story player ----
  let deck = [], at = 0;
  function play(slides, hash) {
    deck = slides; at = 0;
    history.replaceState(null, "", "#" + hash);
    const el = document.createElement("div");
    el.className = "st";
    el.innerHTML = `<div class="st-frame"><div class="st-prog">${deck.map(() => "<i><b></b></i>").join("")}</div>
      <button class="st-x" aria-label="Close">✕</button><div class="st-body"></div>
      <div class="st-nav"><button class="st-prev" aria-label="Previous">‹</button><button class="st-next" aria-label="Next">›</button></div></div>`;
    document.body.appendChild(el);
    document.body.style.overflow = "hidden";
    const close = () => { el.remove(); document.body.style.overflow = ""; document.removeEventListener("keydown", key); history.replaceState(null, "", location.pathname); };
    const go = (d) => {
      if (at + d < 0) return;
      if (at + d >= deck.length) return close();
      at += d; show();
    };
    const key = (e) => {
      if (e.key === "ArrowRight" || e.key === " ") { e.preventDefault(); go(1); }
      else if (e.key === "ArrowLeft") go(-1);
      else if (e.key === "Escape") close();
    };
    function show() {
      const s = deck[at];
      el.querySelector(".st-frame").style.setProperty("--bg", `var(--cat-${s.c})`);
      const body = el.querySelector(".st-body");
      body.innerHTML = `<div class="st-in">${s.body}${s.last ? `<button class="st-again ui-btn">Watch again</button>` : ""}</div>`;
      el.querySelectorAll(".st-prog i").forEach((p, i) => p.classList.toggle("on", i <= at));
      const again = body.querySelector(".st-again");
      if (again) again.onclick = (e) => { e.stopPropagation(); at = 0; show(); };
    }
    el.querySelector(".st-x").onclick = close;
    el.querySelector(".st-prev").onclick = (e) => { e.stopPropagation(); go(-1); };
    el.querySelector(".st-next").onclick = (e) => { e.stopPropagation(); go(1); };
    el.querySelector(".st-body").onclick = (e) => {
      if (getSelection().toString()) return;
      const r = e.currentTarget.getBoundingClientRect();
      go(e.clientX - r.left < r.width * 0.3 ? -1 : 1);
    };
    let x0 = null;
    el.addEventListener("touchstart", (e) => { x0 = e.touches[0].clientX; }, { passive: true });
    el.addEventListener("touchend", (e) => {
      const dx = e.changedTouches[0].clientX - x0;
      if (x0 != null && Math.abs(dx) > 50) { e.preventDefault(); go(dx < 0 ? 1 : -1); }
      x0 = null;
    });
    document.addEventListener("keydown", key);
    show();
  }

  const playServer = () => play(serverDeck(D.server, D.year), "server");
  const playPerson = (id) => D.people[id] && play(personDeck(D.people[id], D.year), "u=" + id);

  function landing() {
    const me = D.people[D.me];
    const people = Object.values(D.people).sort((a, b) => a.name.localeCompare(b.name));
    app.innerHTML = `
      <section class="wr-land">
        <div class="eyebrow">SharpLab · ${esc(D.year)}</div>
        <h1>Wrapped</h1>
        <div class="wr-tiles">
          <button class="wr-tile" data-c="1" id="goServer"><small>The server</small><b>Our year</b><span>${num(D.server.messages)} messages, ${num(D.server.members)} people</span></button>
          ${me ? `<button class="wr-tile" data-c="4" id="goMe"><small>Just you</small><b>Your year</b><span>${num(me.messages)} messages · #${me.rank}</span></button>`
            : `<div class="wr-tile off" data-c="4"><small>Just you</small><b>Not enough</b><span>You needed 40+ messages this year for your own Wrapped.</span></div>`}
        </div>
        <label class="wr-other">Watch someone else's
          <select id="who"><option value="">Pick a person…</option>${people.map((p) => `<option value="${esc(p.uid)}">${esc(p.name)}${p.uid === D.me ? " (you)" : ""}</option>`).join("")}</select>
        </label>
        <p class="wr-foot">Public channels only. Built ${esc(D.built.slice(0, 10))}. Personas and topics were written by Claude from a sample of each person's messages.</p>
      </section>`;
    document.getElementById("goServer").onclick = playServer;
    if (me) document.getElementById("goMe").onclick = () => playPerson(D.me);
    document.getElementById("who").onchange = (e) => { if (e.target.value) playPerson(e.target.value); e.target.value = ""; };
  }

  (async function () {
    let r, j;
    try {
      r = await fetch("/api/v1/wrapped", { credentials: "include" });
      j = await r.json();
    } catch (_) {
      app.innerHTML = `<div class="wr-gate"><p class="muted">Couldn't load Wrapped. Try again in a bit.</p></div>`;
      return;
    }
    if (r.status === 401) {
      app.innerHTML = `<div class="wr-gate"><h1>SharpLab <span style="color:var(--accent)">Wrapped</span></h1>
        <p class="muted">Members only.</p><a class="btn" href="/api/v1/auth/discord/login?next=/wrapped.html">Sign in with Discord</a></div>`;
      return;
    }
    if (!r.ok) {
      app.innerHTML = `<div class="wr-gate"><p class="muted">${esc(j.error || "Wrapped isn't ready yet.")}</p></div>`;
      return;
    }
    D = j;
    landing();
    const h = location.hash.slice(1);
    if (h === "server") playServer();
    else if (h.startsWith("u=")) playPerson(h.slice(2));
  })();
})();
