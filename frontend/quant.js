/* Signal card, practice trading and track record.
   Loaded after app.js and portfolio.js; uses their helpers. */
const CURRENCY = { INR: "₹", USD: "$" };
const SERIES = {
  hold: ["Just holding", "line-hold"],
  model: ["Following the model", "line-model"],
  verdict: ["Following the BUY/SELL verdict", "line-verdict"],
};
const pct = (x, digits = 0) => `${(x * 100).toFixed(digits)}%`;
const signed = (x, digits = 1) => `${x > 0 ? "+" : x < 0 ? "−" : ""}${Math.abs(x).toFixed(digits)}%`;
const tone = x => (x > 0 ? "bull" : x < 0 ? "bear" : "");
const money = (n, currency) => (n < 0 ? "−" : "") + fmtPrice(Math.abs(n), currency);

async function getJson(path) {
  const res = await fetch(API + path);
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.detail || "The server did not answer. Try again in a minute.");
  return body;
}

Chart.defaults.font.family = '"Plus Jakarta Sans", sans-serif';

// ── Tabs ───────────────────────────────────────
const views = {
  dashboard: [document.getElementById("view-dashboard")],
  chat: [messagesEl, document.querySelector(".chips-bar"), document.querySelector(".input-bar")],
  record: [document.getElementById("view-record")],
  portfolio: [document.getElementById("view-portfolio")],
};

let currentView = "dashboard";
function showView(name) {
  currentView = document.body.dataset.view = name;
  for (const [v, els] of Object.entries(views)) els.forEach(el => el.classList.toggle("hidden", v !== name));
  document.querySelectorAll(".tab").forEach(t => {
    t.classList.toggle("active", t.dataset.view === name);
    t.setAttribute("aria-current", t.dataset.view === name ? "page" : "false");
  });
  history.replaceState(null, "", name === "dashboard" ? location.pathname + location.search : `#${name}`);
  if (name === "record") loadRecord();
  if (name === "portfolio") loadPortfolio();
}
window.addEventListener("hashchange", () => {
  const view = location.hash.slice(1) || "dashboard";
  if (views[view]) showView(view);
});
// Links such as /#record and /?stock=TCS.NS open straight on that screen.
window.addEventListener("DOMContentLoaded", () => {
  const view = location.hash.slice(1), stock = new URLSearchParams(location.search).get("stock");
  showView(views[view] ? view : "dashboard");
  openStock(/^[A-Za-z0-9.&-]{1,15}$/.test(stock || "") ? stock.toUpperCase() : "RELIANCE.NS");
});
document.querySelectorAll(".tab").forEach(t => t.addEventListener("click", () => showView(t.dataset.view)));

// Picking a stock or asking something from another tab returns to the chat.
const sendFromChat = sendMessage;
sendMessage = function () { showView("chat"); return sendFromChat(); };

// On the dashboard, picking a stock shows it there. Elsewhere it still asks the chat.
const askAboutStock = quickAnalyze;
quickAnalyze = function (ticker) { return currentView === "dashboard" ? openStock(ticker) : askAboutStock(ticker); };

// ── Market hours (regular sessions; holidays are not tracked) ──
function marketHours() {
  const open = (zone, from, to) => {
    const parts = new Intl.DateTimeFormat("en-US", { timeZone: zone, weekday: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23" })
      .formatToParts(new Date());
    const p = Object.fromEntries(parts.map(x => [x.type, x.value]));
    const now = +p.hour * 60 + +p.minute;
    return !["Sat", "Sun"].includes(p.weekday) && now >= from && now < to;
  };
  const india = open("Asia/Kolkata", 555, 930), us = open("America/New_York", 570, 960);
  document.getElementById("mktLabel").textContent = `India ${india ? "open" : "closed"}, US ${us ? "open" : "closed"}`;
  document.getElementById("mktStatus").classList.toggle("closed", !india && !us);
}
marketHours();
setInterval(marketHours, 60000);

// ── Signal card in the side panel ──────────────
async function loadSignalCard(d, card) {
  if (!card) return;
  card.innerHTML = `<div class="muted">Working out the 10-day range…</div>`;
  let s;
  try { s = await getJson(`/api/predict/${encodeURIComponent(d.ticker)}`); }
  catch (e) { s = { covered: false, reason: e.message }; }
  if (!card.isConnected) return;

  const buyBtn = Portfolio.walletOf(d.ticker) ? `<button class="buy-btn" data-buy>Buy with practice money</button>` : "";
  if (!s.covered) {
    card.innerHTML = `<div class="muted">${escapeHtml(s.reason)}</div>${buyBtn}`;
  } else {
    const at = Math.min(96, Math.max(4, ((s.price - s.range.low) / (s.range.high - s.range.low)) * 100));
    const label = { none: "No clear edge", up: "Leans up", down: "Leans down" }[s.edge];
    const row = (name, value) => `<div class="card-row"><span>${name}</span><strong>${value}</strong></div>`;
    card.innerHTML = `
      <div class="card-label">Likely range, next ${s.horizon_days} trading days</div>
      <div class="range-ends"><span>${fmtPrice(s.range.low)}</span><span>${fmtPrice(s.range.high)}</span></div>
      <div class="range-bar"><i style="left:${at}%"></i></div>
      <div class="range-ends small"><span>${signed(s.range.low_pct)}</span><span>${signed(s.range.high_pct)}</span></div>
      <div class="muted">Ranges like this held ${pct(s.range.held_in_testing)} of the time in testing.</div>
      ${row("Chance it rises", pct(s.prob_up))}
      ${row("On a usual day", pct(s.usual_up))}
      ${row("Model's view", label)}
      <details><summary>What moved the estimate</summary>
        ${s.drivers.map(x => row(escapeHtml(x.name), x.direction === "up" ? "▲ higher" : "▼ lower")).join("")}
      </details>
      ${buyBtn}`;
  }
  card.querySelector("[data-buy]")?.addEventListener("click", () => openTicket(d, s));
  return s;
}

// ── Saved portfolio ────────────────────────────
const SAVE_KEY = "practice-portfolio-v1";

function loadSaved() {
  try { return Portfolio.parse(localStorage.getItem(SAVE_KEY)); } catch { return Portfolio.fresh(); }
}

function save(state) {
  try { localStorage.setItem(SAVE_KEY, JSON.stringify(state)); }
  catch { throw new Error("Your browser is blocking storage, so the portfolio cannot be saved."); }
}

// ── Order ticket ───────────────────────────────
const ticketEl = document.getElementById("ticket");

function openTicket(d, signal) {
  const wallet = Portfolio.walletOf(d.ticker), cur = CURRENCY[wallet], state = loadSaved();
  const cash = state.cash[wallet], account = Portfolio.value(state, wallet);
  const stop = d.sl > 0 && d.sl < d.price ? d.sl : +(d.price * 0.95).toFixed(2);
  const target = d.tp1 > d.price ? d.tp1 : +(d.price * 1.08).toFixed(2);
  const suggested = Portfolio.sizeForRisk({ account, cash, price: d.price, stop });

  ticketEl.innerHTML = `
    <form method="dialog" id="ticketForm" novalidate>
      <h2 id="ticketTitle">Buy ${escapeHtml(d.ticker)}</h2>
      <p class="muted">Practice money only. No real order is placed.</p>
      <div class="card-row"><span>Latest price</span><strong>${fmtPrice(d.price, cur)}</strong></div>
      <div class="card-row"><span>Practice cash</span><strong>${fmtPrice(cash, cur)}</strong></div>
      <label>Shares <input id="tQty" type="number" min="1" step="1" inputmode="numeric" value="${suggested || 1}"></label>
      <div class="two">
        <label>Stop loss <input id="tStop" type="number" step="any" inputmode="decimal" value="${stop}"></label>
        <label>Target <input id="tTarget" type="number" step="any" inputmode="decimal" value="${target}"></label>
      </div>
      <button type="button" class="link-btn" id="tSize">Size it to risk 1%, using at most a quarter of my account</button>
      <div id="tSummary" class="ticket-summary"></div>
      <div id="tWarn" class="ticket-warn"></div>
      <div id="tError" class="ticket-error" role="alert"></div>
      <div class="two">
        <button type="button" class="ghost-btn" id="tCancel">Cancel</button>
        <button type="submit" class="buy-btn">Buy</button>
      </div>
    </form>`;
  const $ = id => document.getElementById(id);
  const num = id => ($(id).value.trim() === "" ? null : Number($(id).value));

  function refresh() {
    const qty = num("tQty") || 0, st = num("tStop"), tg = num("tTarget");
    const loss = st !== null ? qty * (d.price - st) : null;
    const row = (name, value) => `<div class="card-row"><span>${name}</span><strong>${value}</strong></div>`;
    $("tSummary").innerHTML =
      row("Cost", fmtPrice(qty * d.price, cur)) +
      row("Loss if the stop is hit", loss === null ? "No stop set" : `${money(loss, cur)} (${pct(loss / account, 1)} of account)`) +
      row("Gain if the target is hit", tg === null ? "No target set" : money(qty * (tg - d.price), cur));
    const warn = [];
    if (d.verdict === "SELL") warn.push("The app's verdict on this stock is SELL.");
    if (signal.covered && st !== null && st > signal.range.low) warn.push("This stop is inside the likely 10-day range, so ordinary moves could trigger it.");
    if (loss !== null && loss > account * 0.02) warn.push("This risks more than 2% of your account on one trade.");
    $("tWarn").innerHTML = warn.map(w => `<div>⚠ ${w}</div>`).join("");
    $("tError").textContent = "";
  }

  ["tQty", "tStop", "tTarget"].forEach(id => $(id).addEventListener("input", refresh));
  $("tSize").addEventListener("click", () => {
    $("tQty").value = Portfolio.sizeForRisk({ account, cash, price: d.price, stop: num("tStop") ?? 0 });
    refresh();
  });
  $("tCancel").addEventListener("click", () => ticketEl.close());
  $("ticketForm").addEventListener("submit", e => {
    e.preventDefault();
    try {
      save(Portfolio.buy(loadSaved(), { ticker: d.ticker, qty: num("tQty"), price: d.price, stop: num("tStop"), target: num("tTarget") }));
      ticketEl.close();
      showView("portfolio");
    } catch (err) { $("tError").textContent = err.message; }
  });
  refresh();
  ticketEl.showModal();
}

// ── Portfolio view ─────────────────────────────
const portfolioEl = views.portfolio[0];

async function loadPortfolio() {
  let state = loadSaved();
  drawPortfolio(state, null);
  const held = Object.keys(state.positions);
  if (!held.length) return;
  const prices = {};
  await Promise.all(held.map(async t => {
    try { prices[t] = (await getJson(`/api/quote/${encodeURIComponent(t)}`)).price; } catch { /* shown as unavailable */ }
  }));
  const before = loadSaved();  // the visitor may have traded while prices loaded
  state = Portfolio.applyExits(before, prices);
  if (state !== before) save(state);
  drawPortfolio(state, prices);
}

function drawPortfolio(state, prices) {
  const positions = Object.entries(state.positions);
  const walletTile = w => {
    const v = Portfolio.value(state, w, prices || {}), gain = v / Portfolio.START[w] - 1;
    return `<div class="stat"><div class="stat-label">${w === "INR" ? "India account" : "US account"}</div>
      <div class="stat-num">${fmtPrice(v, CURRENCY[w])}</div>
      <div class="muted">${signed(gain * 100, 2)} since you started · ${fmtPrice(state.cash[w], CURRENCY[w])} in cash</div></div>`;
  };
  const holding = ([t, p]) => {
    const cur = CURRENCY[Portfolio.walletOf(t)], now = prices?.[t];
    const gain = now ? now / p.avg - 1 : null;
    return `<tr><td>${escapeHtml(t)}</td><td>${p.qty}</td><td>${fmtPrice(p.avg, cur)}</td>
      <td>${now ? fmtPrice(now, cur) : prices ? "Unavailable" : "Loading…"}</td>
      <td class="${tone(gain)}">${gain === null ? "—" : `${money(p.qty * (now - p.avg), cur)} (${signed(gain * 100)})`}</td>
      <td>${p.stop === null ? "—" : fmtPrice(p.stop, cur)}</td><td>${p.target === null ? "—" : fmtPrice(p.target, cur)}</td>
      <td><button class="ghost-btn" data-sell="${escapeHtml(t)}" ${now ? "" : "disabled"}>Sell all</button></td></tr>`;
  };
  const trade = h => {
    const cur = CURRENCY[Portfolio.walletOf(h.ticker)];
    return `<tr><td>${new Date(h.when).toLocaleDateString()}</td><td>${h.side === "BUY" ? "Bought" : "Sold"} ${escapeHtml(h.ticker)}</td><td>${h.qty}</td>
      <td>${fmtPrice(h.price, cur)}</td><td class="${tone(h.profit)}">${h.profit === undefined ? "—" : money(h.profit, cur)}</td><td>${escapeHtml(h.reason || "—")}</td></tr>`;
  };

  portfolioEl.innerHTML = `
    <div class="view-inner">
      <h1>Practice portfolio</h1>
      <p class="lead">Try ideas with pretend money at real prices. It is saved in this browser only.</p>
      <div class="stats">${walletTile("INR")}${walletTile("USD")}</div>
      <h2>Holdings</h2>
      ${positions.length ? `
        <div class="table-wrap"><table><thead><tr><th>Stock</th><th>Shares</th><th>Bought at</th><th>Now</th><th>Gain or loss</th><th>Stop</th><th>Target</th><th></th></tr></thead>
        <tbody>${positions.map(holding).join("")}</tbody></table></div>
        <p class="muted">Stops and targets are checked when you open this page, and fill at the latest price.</p>`
      : `<p class="empty">Nothing here yet. Open a stock and choose “Buy with practice money”.</p>`}
      <div id="pError" class="ticket-error" role="alert"></div>
      ${state.history.length ? `<h2>Trades</h2>
        <div class="table-wrap"><table><thead><tr><th>Date</th><th>Trade</th><th>Shares</th><th>Price</th><th>Result</th><th>Why</th></tr></thead>
        <tbody>${[...state.history].reverse().slice(0, 100).map(trade).join("")}</tbody></table></div>
        <button class="link-btn" id="resetBtn">Start again with fresh practice money</button>` : ""}
    </div>`;

  portfolioEl.querySelectorAll("[data-sell]").forEach(b => b.addEventListener("click", () => {
    try {
      const s = loadSaved(), t = b.dataset.sell;
      const next = Portfolio.sell(s, { ticker: t, qty: s.positions[t]?.qty ?? 1, price: prices[t] });
      save(next);
      drawPortfolio(next, prices);
    } catch (err) { document.getElementById("pError").textContent = err.message; }
  }));
  document.getElementById("resetBtn")?.addEventListener("click", () => {
    if (confirm("Delete all practice holdings and trades and start again?")) { save(Portfolio.fresh()); loadPortfolio(); }
  });
}

// ── Track record view ──────────────────────────
const recordEl = views.record[0];
let record = null;

const drawnLines = {};
document.addEventListener("themechange", () => {
  for (const args of Object.values(drawnLines)) if (args[1].isConnected) lineChart(...args);
});

function lineChart(id, canvas, dates, series) {
  drawnLines[id] = [id, canvas, dates, series];
  destroyChart(id);
  charts[id] = new Chart(canvas, {
    type: "line",
    data: {
      labels: dates,
      datasets: Object.entries(series).map(([k, data]) => ({
        label: SERIES[k][0], data, borderColor: themeColor(SERIES[k][1]), backgroundColor: themeColor(SERIES[k][1]),
        borderWidth: 2, pointRadius: 0, pointHoverRadius: 4, tension: 0,
      })),
    },
    options: {
      responsive: true, maintainAspectRatio: false, animation: false, interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { position: "top", align: "start", labels: { color: themeColor("text"), boxWidth: 14, boxHeight: 2, font: { size: 12 } } },
        tooltip: { backgroundColor: themeColor("solid"), titleColor: themeColor("text"), bodyColor: themeColor("text"), borderColor: themeColor("border2"), borderWidth: 1, callbacks: { label: c => ` ${c.dataset.label}: ${c.parsed.y.toFixed(2)}` } },
      },
      scales: {
        x: { ticks: { color: themeColor("text-dim"), maxTicksLimit: 7, maxRotation: 0, callback(v) { return this.getLabelForValue(v).slice(0, 7); } }, grid: { display: false } },
        y: { ticks: { color: themeColor("text-dim"), callback: v => v.toFixed(1) }, grid: { color: themeColor("grid") } },
      },
    },
  });
}

async function loadRecord() {
  if (recordEl.childElementCount && record) return;  // already drawn
  recordEl.innerHTML = `<div class="view-inner"><p class="muted">Loading the test results…</p></div>`;
  try { record = record || (await getJson("/api/track-record")); }
  catch (e) { recordEl.innerHTML = `<div class="view-inner"><p class="ticket-error">${escapeHtml(e.message)}</p></div>`; return; }
  drawRecord(record);
}

/* Other models, market indexes, random trading and what the model relies on. */
function comparisonHtml(c, m, table) {
  if (!c?.models) return "";
  const models = Object.values(c.models), s = m.strategies;
  const edge = models.filter(x => x.holdout.auc_range[0] > 0.5), steady = edge.filter(x => x.choosing.auc > 0.5);
  const names = list => escapeHtml(list.map(x => x.name).join(" and "));
  const pays = edge.some(x => x.holdout.strategy.cagr > s.hold.cagr);
  const range = r => `${r[0].toFixed(3)} to ${r[1].toFixed(3)}`;
  const line = (name, r) => [name, pct(r.cagr, 1), r.sharpe.toFixed(2), r.max_drawdown === undefined ? "—" : pct(r.max_drawdown)];
  const beats = c.random.model_beats;
  const signal = c.importance.filter(x => x.range[0] > 0);
  return `
    <h2>${steady.length ? `${names(steady)} ranked days better than chance in both periods` : edge.length ? "More complex models show a hint since 2020, but not a dependable edge" : "More complex models do not find an edge either"}</h2>
    <p class="muted">The ranking score is 0.500 for a coin flip and 1.000 for perfect. ${edge.length && !steady.length ? `Since 2020, ${names(edge)} scored a little above chance, but below it in 2017–2019${pays ? "" : ", and trading on them still earned far less than holding"}. ` : ""}The tree models were added after the 2020+ results were known, so treat their scores as a second look, not a fresh test.</p>
    ${table(["Model", "Score 2017–2019", `Score ${m.period[0].slice(0, 4)} on`, "Likely range", "Direction correct", "Return a year"],
      models.map(x => [escapeHtml(x.name), x.choosing.auc.toFixed(3), x.holdout.auc.toFixed(3), range(x.holdout.auc_range), pct(x.holdout.accuracy, 1), pct(x.holdout.strategy.cagr, 1)]))}

    <h2>Against the market and random trading</h2>
    <p class="muted">Random trading spends the same time in the market and trades as often as the model, repeated ${c.random.runs} times. The model did better than ${pct(beats)} of those runs${beats >= 0.975 ? ", which is more than luck would usually give" : ", so its timing could be luck"}. Random runs switch each share at different times, which smooths their total and lifts their Sharpe. Index figures leave out dividends and costs.</p>
    ${table(["", "Return a year", "Return for risk (Sharpe)", "Worst fall"], [
      line(`Holding these ${m.stocks} shares`, s.hold),
      ...Object.entries(c.indexes).map(([k, v]) => line(escapeHtml(k), v)),
      line("Following the model", s.model),
      line("Random trading, average", { cagr: c.random.cagr_mean, sharpe: c.random.sharpe_mean }),
      line("Following the BUY/SELL verdict", s.verdict)])}

    <h2>What the live model relies on</h2>
    <p class="muted">Each input is scrambled in turn to see how far the ranking score falls. ${signal.length ? `Only ${signal.length} of ${c.importance.length} inputs ${signal.length === 1 ? "makes" : "make"} a difference that is clearly above zero.` : "No input makes a difference that is clearly above zero, which fits a model with no reliable edge."}</p>
    ${table(["Input", "Fall in score", "Likely range"], c.importance.slice(0, 8).map(x => [escapeHtml(x.name), x.auc_drop.toFixed(4), `${x.range[0].toFixed(4)} to ${x.range[1].toFixed(4)}`]))}`;
}

/* Predictions saved on GitHub before the outcome existed. */
async function drawLive(table) {
  const box = document.getElementById("liveRecord");
  let r = {};
  try { r = await getJson("/api/live-record"); } catch { /* handled below */ }
  if (!r.predictions) { box.innerHTML = `<p class="muted">The live record is not available right now.</p>`; return; }
  const source = `<a href="https://github.com/krissa05/ai-stock-analyst/commits/live-record" target="_blank" rel="noopener">See every entry and its timestamp on GitHub</a>.`;
  const since = `${r.predictions.toLocaleString("en-US")} predictions on ${r.stocks} shares, saved since ${r.first_day}. Latest: ${r.last_day}. ${source}`;
  if (!r.scored) {
    box.innerHTML = `<p class="muted">${since}</p><p>No results yet. Each prediction is scored ${r.horizon_days} trading days after it was made.</p>`;
    return;
  }
  box.innerHTML = `<p class="muted">${since} ${r.scored.toLocaleString("en-US")} have been scored. Nearby days overlap, so a few weeks of results say little.</p>
    ${table(["Measure", "Live", "Compare with"], [
      ["Price stayed in the range", pct(r.inside), "80% is the aim"],
      ["Direction called correctly", pct(r.correct), `${pct(r.up)} if always saying “up”`]])}
    ${table(["Date", "Stock", "Range given", "What happened", "Held?"], r.recent.slice(0, 10).map(x =>
      [x.as_of, escapeHtml(x.ticker), `${x.low_pct}% to +${x.high_pct}%`, `${x.move_pct}%`, x.inside ? "Yes" : "No"]))}`;
}

function drawRecord({ metrics: m, curves, tickers, benchmark, comparison, engine }) {
  const s = m.strategies, g = m.range;
  const holdWins = s.hold.cagr > Math.max(s.model.cagr, s.verdict.cagr);
  const headline = m.direction_edge ? "The price ranges hold up, and direction shows a small edge." : "The price ranges hold up. The up-or-down calls do not beat chance.";
  const table = (heads, rows) => `<div class="table-wrap"><table><thead><tr>${heads.map(h => `<th>${h}</th>`).join("")}</tr></thead>
    <tbody>${rows.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  const stat = (label, num, note) => `<div class="stat"><div class="stat-label">${label}</div><div class="stat-num">${num}</div><div class="muted">${note}</div></div>`;
  const name = k => `<i class="key" style="background:var(--${SERIES[k][1]})"></i>${SERIES[k][0]}`;
  const chosen = tickers.includes(currentTicker) ? currentTicker : "RELIANCE.NS";

  recordEl.innerHTML = `
    <div class="view-inner">
      <h1>${headline}</h1>
      <p class="lead">${m.predictions.toLocaleString("en-US")} predictions on ${m.stocks} large Indian and US shares, ${m.period[0]} to ${m.period[1]}. The model had never seen any of these days when it made them.</p>
      <div class="stats">
        ${stat("Price stayed in the range", pct(g.inside), `The aim is ${pct(g.target)}`)}
        ${stat("Direction called correctly", pct(m.model.accuracy), `Always saying “up” scores ${pct(m.any_day_up)}`)}
        ${stat("Rose after a BUY verdict", pct(m.verdict.buy_up), `After a SELL: ${pct(m.verdict.sell_up)}. Any day: ${pct(m.any_day_up)}`)}
      </div>

      <h2>Live record</h2>
      <div id="liveRecord"><p class="muted">Loading…</p></div>

      <h2>${holdWins ? "Holding beat both strategies" : "Strategies against holding"}</h2>
      <p class="muted">Growth of 1.00 spread equally over all ${m.stocks} shares, after a ${pct(m.cost, 1)} cost on each trade.</p>
      <div class="big-chart"><canvas id="curveChart" role="img" aria-label="Growth of the three strategies; the table below has the figures"></canvas></div>
      ${table(["Strategy", "Return a year", "Return for risk (Sharpe)", "Worst fall", "Trades per stock a year"],
        ["hold", "model", "verdict"].map(k => [name(k), pct(s[k].cagr, 1), s[k].sharpe.toFixed(2), pct(s[k].max_drawdown), s[k].trades_per_stock_year.toFixed(1)]))}

      ${comparisonHtml(comparison, m, table)}

      <h2>Why the range is useful</h2>
      <p class="muted">It widens when a stock turns wild, which is when a fixed range misses most. The aim is ${pct(g.target)} in every row.</p>
      ${table(["Recent behaviour of the stock", "This model's range held", "A fixed range held"],
        ["calm", "normal", "wild"].map(k => [k[0].toUpperCase() + k.slice(1), pct(g.by_volatility[k]), pct(g.fixed_range_by_volatility[k])]))}

      <h2>Check past predictions yourself</h2>
      <p class="muted">One prediction every ${m.horizon_days} trading days, right or wrong.</p>
      <label class="pick">Stock <select id="recordPick">${tickers.map(t => `<option ${t === chosen ? "selected" : ""}>${escapeHtml(t)}</option>`).join("")}</select></label>
      <div id="recordRows"></div>

      <h2>Test the verdict on any stock</h2>
      <p class="muted">Five years of following the app's BUY/SELL verdict, worked out live by the ${escapeHtml(engine)} engine.</p>
      <form id="btForm" class="bt-form"><label>Ticker <input id="btTicker" value="${escapeHtml(currentTicker || "TCS.NS")}" autocomplete="off" spellcheck="false"></label><button class="ghost-btn">Run the test</button></form>
      <div id="btResult"></div>

      ${benchmark.rows ? `<h2>C++ engine speed</h2>
        <p class="muted">${benchmark.days.toLocaleString("en-US")} days of prices for ${benchmark.stocks} shares, against the ${escapeHtml(benchmark.compared_with)}. ${escapeHtml(benchmark.machine)}.</p>
        ${table(["Task", "C++", "Python", "Faster by"], benchmark.rows.map(r => [escapeHtml(r.task), `${r.cpp_ms.toFixed(0)} ms`, `${Math.round(r.python_ms).toLocaleString("en-US")} ms`, `${r.speedup.toFixed(0)}×`]))}` : ""}

      <h2>Limits of this test</h2>
      <ul class="limits">
        <li>The shares were picked from today's large companies, so ones that failed are missing. That flatters holding most of all.</li>
        <li>The verdict is tested without its company-fundamentals point, because past values are not available.</li>
        <li>Past results do not tell you what happens next. This is an educational project, not investment advice.</li>
      </ul>
    </div>`;

  drawLive(table);
  lineChart("curve", document.getElementById("curveChart"), curves.dates, { hold: curves.hold, model: curves.model, verdict: curves.verdict });
  const pick = document.getElementById("recordPick");
  pick.addEventListener("change", () => loadRows(pick.value));
  loadRows(pick.value);
  document.getElementById("btForm").addEventListener("submit", e => { e.preventDefault(); runBacktest(document.getElementById("btTicker").value.trim()); });
}

async function loadRows(ticker) {
  const box = document.getElementById("recordRows");
  try {
    const { rows } = await getJson(`/api/track-record/${encodeURIComponent(ticker)}`);
    if (document.getElementById("recordPick").value !== ticker) return;
    const cur = CURRENCY[Portfolio.walletOf(ticker)];
    const hit = r => r[5] >= r[3] && r[5] <= r[4];
    box.innerHTML = `<p><strong>${rows.filter(hit).length} of ${rows.length}</strong> ended inside the range.</p>
      <div class="table-wrap tall"><table><thead><tr><th>Date</th><th>Price</th><th>Chance of a rise</th><th>Predicted range</th><th>What happened</th><th>In range?</th></tr></thead><tbody>
      ${[...rows].reverse().map(r => `<tr><td>${r[0]}</td><td>${fmtPrice(r[1], cur)}</td><td>${pct(r[2])}</td><td>${signed(r[3] * 100)} to ${signed(r[4] * 100)}</td>
        <td class="${tone(r[5])}">${signed(r[5] * 100)}</td><td>${hit(r) ? "✓ Yes" : "✗ No"}</td></tr>`).join("")}</tbody></table></div>`;
  } catch (e) { box.innerHTML = `<p class="ticket-error">${escapeHtml(e.message)}</p>`; }
}

async function runBacktest(ticker) {
  const box = document.getElementById("btResult");
  if (!ticker) return;
  box.innerHTML = `<p class="muted">Running…</p>`;
  try {
    const b = await getJson(`/api/backtest/${encodeURIComponent(ticker)}`);
    const row = (k, r) => `<tr><td><i class="key" style="background:var(--${SERIES[k][1]})"></i>${SERIES[k][0]}</td><td>${pct(r.cagr, 1)}</td><td>${pct(r.max_drawdown)}</td><td>${r.trades}</td></tr>`;
    box.innerHTML = `<p><strong>${escapeHtml(b.ticker)}:</strong> ${b.verdict.cagr > b.hold.cagr ? "the verdict beat holding here. One stock can be luck, so weigh it against the full test above." : "holding did better than following the verdict."}</p>
      <div class="big-chart small"><canvas id="btChart" role="img" aria-label="Growth of following the verdict against holding; the table below has the figures"></canvas></div>
      <div class="table-wrap"><table><thead><tr><th>Strategy</th><th>Return a year</th><th>Worst fall</th><th>Trades</th></tr></thead><tbody>${row("hold", b.hold)}${row("verdict", b.verdict)}</tbody></table></div>`;
    lineChart("bt", document.getElementById("btChart"), b.dates, { hold: b.hold.equity, verdict: b.verdict.equity });
  } catch (e) { box.innerHTML = `<p class="ticket-error">${escapeHtml(e.message)}</p>`; }
}
