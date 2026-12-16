/* The dashboard: price chart, verdict, signals, likely range and market strip.
   Loaded after app.js and before quant.js; functions from quant.js are only used once the page is ready. */
const MARKETS = { "^NSEI": "NIFTY 50", "^BSESN": "SENSEX", "^GSPC": "S&P 500", "^IXIC": "NASDAQ" };
const dash = document.getElementById("view-dashboard");
const dashEl = id => document.getElementById(id);

dash.innerHTML = `
  <div class="markets" id="dMarkets" aria-label="Markets">${Object.values(MARKETS).map(n => `<div class="market"><span>${n}</span><strong>…</strong></div>`).join("")}</div>
  <div class="dash-grid">
    <div class="dash-main">
      <section class="panel chart-panel" aria-label="Price chart">
        <div class="stock-head" id="dHead"><h1>Loading…</h1></div>
        <div class="chart-tools">
          <div class="seg" id="dPeriods" role="group" aria-label="Period">
            ${[["1M", 22], ["3M", 66], ["6M", 126], ["1Y", 252]].map(([n, d]) => `<button data-days="${d}" aria-pressed="${n === "6M"}">${n}</button>`).join("")}
          </div>
          <div class="seg" id="dLayers" role="group" aria-label="Show on chart">
            <button data-layer="ma" aria-pressed="true">Averages</button>
            <button data-layer="bands" aria-pressed="false">Bollinger</button>
            <button data-layer="range" aria-pressed="true">Likely range</button>
          </div>
        </div>
        <div class="legend" id="dLegend"></div>
        <div id="dChart" class="dash-chart"></div>
        <p class="muted" id="dChartNote"></p>
      </section>
      <div class="dash-pair">
        <section class="panel" aria-label="Trade setup"><h2>Trade setup</h2><div id="dSetup"></div></section>
        <section class="panel" aria-label="Practice portfolio"><h2>Practice portfolio</h2><div id="dHoldings"></div></section>
      </div>
    </div>
    <div class="dash-side">
      <section class="panel first" aria-label="Verdict"><h2>Verdict</h2><div id="dVerdict"></div></section>
      <section class="panel second" aria-label="Signals"><h2>Signals</h2><ul class="signals" id="dSignals"></ul></section>
      <section class="panel second" aria-label="Likely range"><h2>10-day outlook</h2><div id="dRange" class="signal-card plain"></div></section>
    </div>
  </div>`;

// ── Price chart ────────────────────────────────
let rsiLimits = [], chartRun = 0, chartApi = null, layers = {}, chartData = null, chartDays = 126, outlook = null;

function buildChart() {
  if (chartApi || !window.LightweightCharts) return !!chartApi;
  const L = LightweightCharts;
  chartApi = L.createChart(dashEl("dChart"), {
    autoSize: true, timeScale: { rightOffset: 1 }, crosshair: { mode: L.CrosshairMode.Normal }, handleScroll: { vertTouchDrag: false },
  });
  const quiet = { priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false };
  const line = (pane = 0, extra = {}) => chartApi.addSeries(L.LineSeries, { lineWidth: 1.5, ...quiet, ...extra }, pane);
  layers = {
    candles: chartApi.addSeries(L.CandlestickSeries, { borderVisible: false }),
    volume: chartApi.addSeries(L.HistogramSeries, { priceScaleId: "volume", priceFormat: { type: "volume" }, ...quiet }),
    ma20: line(), ma50: line(), upper: line(0, { lineWidth: 1, visible: false }), lower: line(0, { lineWidth: 1, visible: false }),
    high: line(0, { lineStyle: L.LineStyle.Dashed }), low: line(0, { lineStyle: L.LineStyle.Dashed }),
    hist: chartApi.addSeries(L.HistogramSeries, quiet, 1), macd: line(1), signal: line(1),
    rsi: line(2, { autoscaleInfoProvider: () => ({ priceRange: { minValue: 15, maxValue: 85 } }) }),
  };
  chartApi.priceScale("volume").applyOptions({ scaleMargins: { top: 0.84, bottom: 0 } });
  layers.candles.priceScale().applyOptions({ scaleMargins: { top: 0.06, bottom: 0.2 } });
  rsiLimits = [[70, "bear"], [30, "bull"]].map(([price, name]) =>
    [layers.rsi.createPriceLine({ price, lineWidth: 1, lineStyle: L.LineStyle.Dotted, axisLabelVisible: false }), name]);
  const panes = chartApi.panes();
  [6, 1.5, 1.5].forEach((f, i) => panes[i].setStretchFactor(f));
  chartApi.subscribeCrosshairMove(e => drawLegend(e.logical));
  paintChart();
  return true;
}

/* Colours come from the theme, so this runs again when it changes. */
function paintChart() {
  if (!chartApi) return;
  const c = themeColor, cross = { color: c("text-dim"), labelBackgroundColor: c("solid-ink") };
  chartApi.applyOptions({
    layout: { background: { color: "transparent" }, textColor: c("text-dim"), fontFamily: '"Plus Jakarta Sans", sans-serif', fontSize: 11,
              panes: { separatorColor: c("line"), separatorHoverColor: c("line") } },
    grid: { vertLines: { color: "transparent" }, horzLines: { color: c("grid") } },
    rightPriceScale: { borderVisible: false }, timeScale: { borderVisible: false }, crosshair: { vertLine: cross, horzLine: cross },
  });
  const up = c("bull"), down = c("bear");
  layers.candles.applyOptions({ upColor: up, downColor: down, wickUpColor: up, wickDownColor: down });
  const lines = { ma20: "ma20", ma50: "ma50", upper: "text-muted", lower: "text-muted", high: "text", low: "text", macd: "ma20", signal: "ma50", rsi: "ma20" };
  for (const [k, name] of Object.entries(lines)) layers[k].applyOptions({ color: c(name) });
  rsiLimits.forEach(([limit, name]) => limit.applyOptions({ color: c(name) }));
  fillChart();
}

function fillChart() {
  const d = chartData;
  if (!d) return;
  const up = themeColor("bull-soft"), down = themeColor("bear-soft");
  const series = (key, color) => d.dates.map((time, i) => (d[key][i] == null ? { time } : { time, value: d[key][i], ...(color ? { color: color(i) } : {}) }));
  layers.candles.setData(d.dates.map((time, i) => ({ time, open: d.open[i], high: d.high[i], low: d.low[i], close: d.close[i] })));
  layers.volume.setData(series("volume", i => (d.close[i] >= d.open[i] ? up : down)));
  for (const k of ["ma20", "ma50", "upper", "lower", "macd", "signal", "rsi"]) layers[k].setData(series(k));
  layers.hist.setData(series("hist", i => (d.hist[i] >= 0 ? up : down)));
}
document.addEventListener("themechange", paintChart);

function drawLegend(at) {
  if (!chartData) return;
  const d = chartData, i = Number.isInteger(at) && at >= 0 && at < d.dates.length ? at : d.dates.length - 1;
  const fmt = v => fmtPrice(v, d.currency);
  const key = (color, name, v) => `<span><i style="background:${color}"></i>${name} ${v == null ? "—" : fmt(v)}</span>`;
  const rise = d.close[i] >= (d.close[i - 1] ?? d.open[i]);  // against the day before, like “today”
  dashEl("dLegend").innerHTML = `<span>${d.dates[i]}</span>
    <span>Open ${fmt(d.open[i])}</span><span>High ${fmt(d.high[i])}</span><span>Low ${fmt(d.low[i])}</span>
    <span class="${rise ? "good" : "bad"}">Close ${fmt(d.close[i])} ${rise ? "▲" : "▼"}</span>
    ${key("var(--ma20)", "20-day", d.ma20[i])}${key("var(--ma50)", "50-day", d.ma50[i])}
    <span>RSI ${d.rsi[i] == null ? "—" : d.rsi[i].toFixed(1)}</span><span>MACD ${d.macd[i] == null ? "—" : d.macd[i].toFixed(2)}</span>`;
}

function setPeriod() {
  if (!chartApi || !chartData) return;
  const n = chartData.dates.length, ahead = layers.high.options().visible && outlook ? 10 : 0;
  chartApi.timeScale().setVisibleLogicalRange({ from: Math.max(0, n - chartDays) - 0.5, to: n + ahead + 0.5 });
}

/* The tested 80% range, drawn from today to 10 trading days ahead. */
function drawOutlook() {
  if (!chartApi || !chartData) return;
  if (!outlook) { layers.high.setData([]); layers.low.setData([]); setPeriod(); return; }
  const last = chartData.dates.at(-1), day = new Date(last + "T00:00:00Z"), days = [last];
  while (days.length <= outlook.horizon_days) {
    day.setUTCDate(day.getUTCDate() + 1);
    if (day.getUTCDay() % 6) days.push(day.toISOString().slice(0, 10));
  }
  const to = pctMove => days.map((time, k) => ({ time, value: outlook.price * (1 + (pctMove / 100) * Math.sqrt(k / outlook.horizon_days)) }));
  layers.high.setData(to(outlook.range.high_pct));
  layers.low.setData(to(outlook.range.low_pct));
  setPeriod();
}

async function loadChart(ticker) {
  const note = dashEl("dChartNote"), run = ++chartRun;  // a newer run makes this one stop
  chartData = null; outlook = null;
  note.textContent = "";
  if (!buildChart()) { note.textContent = "The chart could not load. Check your connection and refresh the page."; return; }
  Object.values(layers).forEach(s => s.setData([]));
  dashEl("dLegend").textContent = "Loading the chart…";
  try {
    const d = await getJson(`/api/chart/${encodeURIComponent(ticker)}`);
    if (run !== chartRun) return;
    chartData = d;
    dashEl("dChart").hidden = false;
    fillChart();
    drawLegend();
    drawOutlook();
  } catch (e) {
    if (run !== chartRun) return;
    dashEl("dLegend").textContent = "";
    dashEl("dChart").hidden = true;
    note.innerHTML = `${escapeHtml(e.message)} <button class="link-btn" id="dRetry">Try again</button>`;
    dashEl("dRetry").addEventListener("click", () => loadChart(ticker));
  }
}

dashEl("dPeriods").addEventListener("click", e => {
  const b = e.target.closest("button");
  if (!b) return;
  chartDays = +b.dataset.days;
  dashEl("dPeriods").querySelectorAll("button").forEach(x => x.setAttribute("aria-pressed", x === b));
  setPeriod();
});
dashEl("dLayers").addEventListener("click", e => {
  const b = e.target.closest("button");
  if (!b || !chartApi) return;
  const on = b.getAttribute("aria-pressed") !== "true";
  b.setAttribute("aria-pressed", on);
  ({ ma: ["ma20", "ma50"], bands: ["upper", "lower"], range: ["high", "low"] })[b.dataset.layer].forEach(k => layers[k].applyOptions({ visible: on }));
  setPeriod();
});

// ── Stock panels (called by loadStockPanel in app.js) ──
function showStockLoading(ticker) {
  dashEl("dHead").innerHTML = `<h1>${escapeHtml(ticker)}</h1><span class="muted">Loading…</span>`;
  for (const id of ["dVerdict", "dSignals", "dSetup", "dRange"]) dashEl(id).innerHTML = `<span class="muted">Loading…</span>`;
  document.querySelectorAll(".qpick").forEach(q => q.classList.toggle("current", q.querySelector(".qpick-sym").textContent === ticker));
  loadChart(ticker);
}

function showStockError(message) {
  dashEl("dHead").innerHTML = `<h1>${escapeHtml(currentTicker)}</h1><span class="bad">${escapeHtml(message)}</span>`;
  for (const id of ["dVerdict", "dSignals", "dSetup", "dRange"]) dashEl(id).innerHTML = `<span class="muted">No data for this stock.</span>`;
}

const verdictTone = v => ({ BUY: "good", SELL: "bad" }[v] || "flat");
const change = x => `<span class="${x > 0 ? "good" : x < 0 ? "bad" : "flat"}">${x > 0 ? "▲" : x < 0 ? "▼" : ""} ${Math.abs(x).toFixed(2)}%</span>`;

function gauge(d) {
  const total = d.bull_signals + d.bear_signals, lean = total ? (d.bull_signals - d.bear_signals) / total : 0;
  const arc = (from, to) => {
    const at = a => `${(100 - 80 * Math.cos(Math.PI * a)).toFixed(2)} ${(96 - 80 * Math.sin(Math.PI * a)).toFixed(2)}`;
    return `M${at(from)} A80 80 0 0 1 ${at(to)}`;
  };
  const angle = -90 + 90 * (lean + 1);
  return `<svg viewBox="0 0 200 108" class="gauge" role="img" aria-label="${d.bull_signals} bullish points against ${d.bear_signals} bearish">
    <path d="${arc(0.02, 0.31)}" style="stroke:var(--bear)"/><path d="${arc(0.36, 0.64)}" style="stroke:var(--track)"/><path d="${arc(0.69, 0.98)}" style="stroke:var(--bull)"/>
    <g transform="rotate(${angle.toFixed(1)} 100 96)"><path class="needle" d="M100 96V34"/></g><circle cx="100" cy="96" r="5"/></svg>`;
}

function showStock(d) {
  const tone = verdictTone(d.verdict);
  dashEl("dHead").innerHTML = `
    <div><h1>${escapeHtml(d.name === d.ticker ? d.ticker : d.name)}</h1><span class="muted">${escapeHtml(d.ticker)}${d.asked && d.asked !== d.ticker ? `, shown for ${escapeHtml(d.asked)}` : ""}</span></div>
    <div class="head-price"><strong>${fmtPrice(d.price)}</strong><span>${change(d.change_1d)} today</span><span>${change(d.change_10d)} in 10 days</span></div>`;

  dashEl("dVerdict").innerHTML = `
    ${gauge(d)}
    <div class="verdict ${tone}">${d.verdict}</div>
    <div class="muted center">${d.bull_signals} bullish points, ${d.bear_signals} bearish</div>
    <p class="muted" id="dTested"></p>
    ${Portfolio.walletOf(d.ticker) ? `<button class="buy-btn wide" id="dBuy">Buy with practice money</button>` : ""}`;

  const mark = { good: "▲", bad: "▼", flat: "•" };
  dashEl("dSignals").innerHTML = (d.signals || []).map(s =>
    `<li><span>${escapeHtml(s.name)}</span><b>${escapeHtml(s.value)}</b><em class="${s.tone}">${mark[s.tone]} ${escapeHtml(s.text)}</em></li>`).join("");

  const cell = (name, value, t = "") => `<div><span>${name}</span><strong class="${t}">${value}</strong></div>`;
  dashEl("dSetup").innerHTML = `
    <div class="cells">
      ${cell("Entry", fmtPrice(d.entry))}${cell("Stop loss", fmtPrice(d.sl), "bad")}
      ${cell("Target 1", fmtPrice(d.tp1), "good")}${cell("Target 2", fmtPrice(d.tp2), "good")}
      ${cell("Support", fmtPrice(d.support))}${cell("Resistance", fmtPrice(d.resistance))}
    </div>
    <p class="muted">For a buy, aiming to gain ${d.rr1} for every 1 risked at target 1.${d.verdict === "SELL" ? " The verdict is SELL, so this is for reference." : ""}</p>`;

  let signal = { covered: false };
  dashEl("dBuy")?.addEventListener("click", () => openTicket(d, signal));
  loadSignalCard(d, dashEl("dRange")).then(s => {
    if (!s || d.ticker !== currentTicker) return;
    signal = s;
    outlook = s.covered ? s : null;
    drawOutlook();  // does nothing until the candles are in; loadChart draws it then
  });
  testedNote(d);
  showHoldings();
}

/* How the verdict really did, shown right beside it. */
async function testedNote(d) {
  if (!["BUY", "SELL"].includes(d.verdict)) return;
  try {
    const { metrics: m } = record || (record = await getJson("/api/track-record"));
    const up = d.verdict === "BUY" ? m.verdict.buy_up : m.verdict.sell_up, box = dashEl("dTested");
    if (box && d.ticker === currentTicker) box.textContent = `In testing, prices rose ${pct(up)} of the time after a ${d.verdict}, against ${pct(m.any_day_up)} on any day. Use it as one input.`;
  } catch { /* the Track record tab reports its own errors */ }
}

function showHoldings(prices) {
  const s = loadSaved(), held = Object.entries(s.positions);
  const worth = w => `<div><span>${w === "INR" ? "India account" : "US account"}</span><strong>${fmtPrice(Portfolio.value(s, w, prices || {}), CURRENCY[w])}</strong></div>`;
  dashEl("dHoldings").innerHTML = `<div class="cells">${worth("INR")}${worth("USD")}</div>
    ${held.length ? `<ul class="signals">${held.slice(0, 4).map(([t, p]) => {
      const gain = prices?.[t] ? (prices[t] / p.avg - 1) * 100 : null;
      return `<li><span>${escapeHtml(t)}</span><b>${p.qty} shares</b><em>${gain === null ? "—" : change(gain)}</em></li>`;
    }).join("")}</ul>` : `<p class="muted">No holdings yet. Buy a stock with practice money to start.</p>`}
    <button class="link-btn" onclick="showView('portfolio')">Open portfolio</button>`;
  if (!prices && held.length) {
    Promise.all(held.slice(0, 4).map(([t]) => getJson(`/api/quote/${encodeURIComponent(t)}`).then(q => [t, q.price], () => null)))
      .then(found => showHoldings(Object.fromEntries(found.filter(Boolean))));
  }
}

function openStock(ticker) {
  currentTicker = ticker;
  badgeEl.textContent = ticker;
  badgeEl.classList.remove("hidden");
  loadStockPanel(ticker);
}

// ── Market strip and watchlist prices ──────────
function sparkline(values, up) {
  const v = values.filter(x => x != null);
  if (v.length < 2) return "";
  const lo = Math.min(...v), span = Math.max(...v) - lo || 1;
  const points = v.map((x, i) => `${((i / (v.length - 1)) * 70).toFixed(1)},${(22 - ((x - lo) / span) * 20).toFixed(1)}`).join(" ");
  return `<svg viewBox="0 0 70 24" class="spark" aria-hidden="true"><polyline points="${points}" class="${up ? "up" : "down"}"/></svg>`;
}

async function loadMarkets() {
  const picks = [...document.querySelectorAll(".qpick")];
  const get = list => getJson(`/api/overview?tickers=${encodeURIComponent(list.join(","))}`).then(r => r.items);
  get(Object.keys(MARKETS)).then(items => {
    dashEl("dMarkets").innerHTML = items.map(x => `<div class="market"><span>${MARKETS[x.ticker]}</span>
      ${x.price == null ? `<strong class="muted">Not available</strong>` : `<strong>${x.price.toLocaleString("en-US", { maximumFractionDigits: 0 })}</strong>${change(x.change_1d)}${sparkline(x.line, x.line.at(-1) >= x.line[0])}`}</div>`).join("");
  }, () => { dashEl("dMarkets").innerHTML = `<p class="muted">Market prices are not available right now.</p>`; });
  get(picks.map(q => q.querySelector(".qpick-sym").textContent)).then(items => {
    const by = Object.fromEntries(items.map(x => [x.ticker, x]));
    picks.forEach(q => {
      const x = by[q.querySelector(".qpick-sym").textContent];
      if (x?.price == null) return;
      q.querySelector(".qpick-quote")?.remove();
      q.insertAdjacentHTML("beforeend", `<span class="qpick-quote"><b>${fmtPrice(x.price, x.currency)}</b>${change(x.change_1d)}</span>`);
    });
  }, () => {});
}
window.addEventListener("DOMContentLoaded", loadMarkets);
setInterval(() => { if (!document.hidden) loadMarkets(); }, 300000);
