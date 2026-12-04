// SharpLab Wrapped — server year in review + a personal card for every regular. Data comes from the
// members-only /api/v1/wrapped (built offline by scripts/wrapped_build.py).
(function () {
  "use strict";
  const app = document.getElementById("app");
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const num = (n) => Number(n || 0).toLocaleString();
  const hour = (h) => `${h % 12 || 12}${h < 12 ? "am" : "pm"}`;
  const day = (d) => new Date(d + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" });
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  // Custom server emoji arrive as names (no image id kept) — show them as :name:.
  const emo = (e) => (/^\w+$/.test(e) ? `:${esc(e)}:` : esc(e));

  const card = (k, body, cls = "") => `<div class="wr-card ${cls}"><div class="wr-k">${esc(k)}</div>${body}</div>`;
  const list = (rows, fmt = (r) => [esc(r[0]), num(r[1])]) =>
    `<ul class="wr-list">${rows.map((r) => { const [a, b] = fmt(r); return `<li><span>${a}</span><b>${b}</b></li>`; }).join("")}</ul>`;
  const bars = (vals, hot) => {
    const max = Math.max(1, ...vals);
    return `<div class="wr-bars">${vals.map((v, i) => `<div class="${i === hot ? "hot" : ""}" style="height:${(100 * v) / max}%" title="${num(v)}"></div>`).join("")}</div>`;
  };
  const chips = (xs, cls = "") => `<div class="wr-chips">${xs.map((x) => `<span class="wr-chip ${cls}">${x}</span>`).join("")}</div>`;
  const quote = (q) => `<div class="wr-quote"><p>${esc(q.text) || "<i>(an attachment)</i>"}</p>
      <div class="wr-sub">${esc(q.name)} · #${esc(q.ch)} · ${day(q.date)} · ${num(q.reacts)} reactions ${q.emoji.map(emo).join(" ")}</div></div>`;

  function server(S, year) {
    const L = S.llm || {};
    const months = S.months.map(([m, n]) => [MON[+m.slice(5) - 1], n]);
    const peakH = S.hours.indexOf(Math.max(...S.hours));
    return `
      <section class="wr-hero">
        <div class="eyebrow">SharpLab · ${esc(year)}</div>
        <h1>SharpLab <span>Wrapped</span></h1>
        <p class="wr-blurb">${esc(L.blurb || "Your server's year, in numbers.")}</p>
      </section>
      <div class="wr-grid">
        ${card("Messages", `<div class="wr-big">${num(S.messages)}</div><div class="wr-sub">from ${num(S.members)} people, ${day(S.from)} – ${day(S.to)}</div>`, "feature")}
        ${card("Reactions", `<div class="wr-big">${num(S.reactions)}</div><div class="wr-sub">${num(S.files)} files and memes shared</div>`)}
        ${card("Busiest day", `<div class="wr-mid">${day(S.busiest_day[0])}</div><div class="wr-sub">${num(S.busiest_day[1])} messages in one day</div>`)}
      </div>
      ${L.topics ? `<div class="wr-sec">What we talked about</div><div class="wr-card wide">${chips(L.topics.map(esc), "lg")}
        ${L.months ? `<div class="wr-months">${Object.entries(L.months).map(([m, t]) => `<div><b>${esc(m)}</b><span>${esc(t)}</span></div>`).join("")}</div>` : ""}</div>` : ""}
      <div class="wr-sec">The year</div>
      <div class="wr-grid">
        ${card("Messages per month", bars(months.map((m) => m[1]), months.findIndex((m) => m[1] === Math.max(...months.map((x) => x[1])))) + `<div class="wr-axis">${months.map((m) => `<span>${m[0][0]}</span>`).join("")}</div>`, "wide")}
        ${card("When we talk", bars(S.hours, peakH) + `<div class="wr-axis"><span>12am</span><span>6am</span><span>12pm</span><span>6pm</span><span>11pm</span></div><div class="wr-sub" style="margin-top:8px">Peak: ${hour(peakH)} ET</div>`, "wide")}
        ${card("Top talkers", list(S.top_talkers))}
        ${card("Top channels", list(S.channels, (r) => ["#" + esc(r[0]), num(r[1])]))}
        ${card("Best duos (replies)", list(S.duos, (r) => [`${esc(r[0])} & ${esc(r[1])}`, num(r[2])]))}
        ${card("Top emoji", chips(S.emoji.map((e) => `${emo(e[0])} ${num(e[1])}`)))}
        ${card("Most-used words", chips(S.words.slice(0, 18).map((w) => esc(w[0]))), "wide")}
      </div>
      <div class="wr-sec">Hall of fame</div>
      <div class="wr-card wide">${S.top_messages.map(quote).join("")}</div>`;
  }

  function person(P, S) {
    const L = P.llm || {};
    const X = P.sharplab || {};
    const lab = [];
    if (X.casino) lab.push(card("Casino", `<div class="wr-mid">${num(X.casino.hands)} hands</div><div class="wr-sub">mostly ${esc(X.casino.top_game)} · net ${X.casino.net >= 0 ? "+" : ""}${num(X.casino.net)} 🪙 · best hit +${num(X.casino.best)}</div>`));
    if (X.dailies) lab.push(card("Daily puzzles", `<div class="wr-mid">${num(X.dailies.solved)} solved</div><div class="wr-sub">${num(X.dailies.played)} played</div>`));
    if (X.pickem) lab.push(card("Pick'em", `<div class="wr-mid">${num(X.pickem.hits)}/${num(X.pickem.graded)}</div><div class="wr-sub">${X.pickem.graded ? Math.round((100 * X.pickem.hits) / X.pickem.graded) : 0}% right · ${num(X.pickem.picks)} picks</div>`));
    if (X.stocks) lab.push(card("Stocks", `<div class="wr-mid">${num(X.stocks.trades)} trades</div><div class="wr-sub">${num(X.stocks.tickers)} tickers · most traded ${esc(X.stocks.top_ticker)}</div>`));
    if (X.bets) lab.push(card("Bets logged", `<div class="wr-mid">${num(X.bets.bets)}</div><div class="wr-sub">${X.bets.clv != null ? `avg CLV ${(X.bets.clv * 100).toFixed(1)}%` : "no CLV yet"}</div>`));
    if (X.achievements) lab.push(card("Achievements", `<div class="wr-mid">${num(X.achievements.n)}</div><div class="wr-sub">unlocked this year</div>`));
    return `
      <div class="wr-card wide feature">
        <div class="wr-k">${esc(P.name)}'s ${esc(S.year)}</div>
        <div class="wr-persona">${esc(L.persona || P.name)}</div>
        ${L.blurb ? `<p class="wr-blurb" style="margin:0">${esc(L.blurb)}</p>` : ""}
        ${L.topics ? chips(L.topics.map(esc), "lg") : ""}
      </div>
      <div class="wr-grid" style="margin-top:14px">
        ${card("Messages", `<div class="wr-big">${num(P.messages)}</div><div class="wr-sub">#${P.rank} in the server · ${P.share}% of everything said</div>`)}
        ${card("Longest streak", `<div class="wr-big">${num(P.streak)} days</div><div class="wr-sub">showed up ${num(P.active_days)} days this year</div>`)}
        ${card("Reactions received", `<div class="wr-big">${num(P.reactions)}</div><div class="wr-sub">${num(P.files)} files shared</div>`)}
        ${card("When you talk", bars(P.hours, P.peak_hour) + `<div class="wr-axis"><span>12am</span><span>6am</span><span>12pm</span><span>6pm</span><span>11pm</span></div><div class="wr-sub" style="margin-top:8px">Peak ${hour(P.peak_hour)} ET${P.night_owl >= 10 ? ` · ${P.night_owl}% after midnight 🦉` : ""}</div>`, "wide")}
        ${card("Your channels", list(P.channels, (r) => ["#" + esc(r[0]), num(r[1])]))}
        ${P.replies_to.length ? card("You reply to", list(P.replies_to)) : ""}
        ${P.replied_by.length ? card("Replies to you", list(P.replied_by)) : ""}
        ${P.words.length ? card("Words that are so you", chips(P.words.map(esc))) : ""}
        ${P.emoji.length ? card("Your emoji", chips(P.emoji.map((e) => `${emo(e[0])} ${num(e[1])}`))) : ""}
        ${card("Biggest day", `<div class="wr-mid">${day(P.busiest_day[0])}</div><div class="wr-sub">${num(P.busiest_day[1])} messages · avg ${num(P.avg_len)} characters each</div>`)}
        ${P.top_message ? card("Your biggest hit", quote(P.top_message), "wide") : ""}
        ${card("Where it started", `<div class="wr-quote"><p>${esc(P.first.text) || "<i>(an attachment)</i>"}</p><div class="wr-sub">your first message of the year · ${day(P.first.date)}</div></div>`, "wide")}
      </div>
      ${lab.length ? `<div class="wr-sec">Around SharpLab</div><div class="wr-grid">${lab.join("")}</div>` : ""}`;
  }

  function render(D) {
    const people = Object.values(D.people).sort((a, b) => a.name.localeCompare(b.name));
    const pickId = (location.hash.slice(1) && D.people[location.hash.slice(1)]) ? location.hash.slice(1)
      : D.people[D.me] ? D.me : (D.server.top_talkers[0] || [])[2];
    app.innerHTML = server(D.server, D.year) + `
      <div class="wr-sec" id="you">${pickId === D.me ? "Your Wrapped" : "Wrapped for"}</div>
      <div class="wr-pick"><select id="who">${people.map((p) => `<option value="${esc(p.uid)}" ${p.uid === pickId ? "selected" : ""}>${esc(p.name)}${p.uid === D.me ? " (you)" : ""}</option>`).join("")}</select>
        ${D.people[D.me] ? "" : `<span class="wr-sub">You didn't post enough this year for your own card, so here's someone else's.</span>`}</div>
      <div id="personArea">${pickId ? person(D.people[pickId], D) : ""}</div>
      <p class="wr-sub" style="margin:40px 0">Public channels only. Built ${day(D.built.slice(0, 10))}. Topics and personas were written by Claude from a sample of each person's messages.</p>`;
    document.getElementById("who").onchange = (e) => {
      const id = e.target.value;
      history.replaceState(null, "", "#" + id);
      document.getElementById("you").textContent = id === D.me ? "Your Wrapped" : "Wrapped for";
      document.getElementById("personArea").innerHTML = person(D.people[id], D);
    };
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
    render(j);
  })();
})();
