/* Practice-money portfolio: the rules only, no page code.
   Runs in the browser (window.Portfolio) and in Node for the tests.
   Every function returns a new state; a refused order throws an Error the visitor can read. */
(function (root) {
  const START = { INR: 1000000, USD: 10000 };

  const fresh = () => ({ cash: { ...START }, positions: {}, history: [] });

  function walletOf(ticker) {
    if (/\.(NS|BO)$/.test(ticker)) return "INR";
    return /[.^=-]/.test(ticker) ? null : "USD";
  }

  function checkOrder(ticker, qty, price) {
    const wallet = walletOf(ticker);
    if (!wallet) throw new Error("Practice trading covers Indian and US shares only.");
    if (!Number.isInteger(qty) || qty < 1) throw new Error("Enter a whole number of shares, 1 or more.");
    if (!(price > 0) || !isFinite(price)) throw new Error("No live price right now. Try again in a minute.");
    return wallet;
  }

  function buy(state, { ticker, qty, price, stop = null, target = null, when = new Date().toISOString() }) {
    const wallet = checkOrder(ticker, qty, price);
    const cost = qty * price;
    if (cost > state.cash[wallet]) throw new Error("That costs more than your practice cash.");
    if (stop !== null && !(stop > 0 && stop < price)) throw new Error("The stop loss must be below the price.");
    if (target !== null && !(target > price)) throw new Error("The target must be above the price.");
    const old = state.positions[ticker];
    const total = (old ? old.qty : 0) + qty;
    const avg = ((old ? old.qty * old.avg : 0) + cost) / total;
    return {
      cash: { ...state.cash, [wallet]: state.cash[wallet] - cost },
      positions: { ...state.positions, [ticker]: { qty: total, avg, stop, target, opened: old ? old.opened : when } },
      history: [...state.history, { side: "BUY", ticker, qty, price, when }],
    };
  }

  function sell(state, { ticker, qty, price, reason = "You sold", when = new Date().toISOString() }) {
    const wallet = checkOrder(ticker, qty, price);
    const pos = state.positions[ticker];
    if (!pos) throw new Error(`You do not hold ${ticker}.`);
    if (qty > pos.qty) throw new Error(`You hold ${pos.qty} shares, so you cannot sell ${qty}.`);
    const positions = { ...state.positions };
    if (qty === pos.qty) delete positions[ticker];
    else positions[ticker] = { ...pos, qty: pos.qty - qty };
    return {
      cash: { ...state.cash, [wallet]: state.cash[wallet] + qty * price },
      positions,
      history: [...state.history, { side: "SELL", ticker, qty, price, when, reason, profit: qty * (price - pos.avg) }],
    };
  }

  /* Sells anything at or past its stop or target, at the latest price. */
  function applyExits(state, prices, when) {
    for (const [ticker, pos] of Object.entries(state.positions)) {
      const price = prices[ticker];
      if (!(price > 0)) continue;
      const reason = pos.stop !== null && price <= pos.stop ? "Stop loss reached"
        : pos.target !== null && price >= pos.target ? "Target reached" : null;
      if (reason) state = sell(state, { ticker, qty: pos.qty, price, reason, when });
    }
    return state;
  }

  /* Cash plus holdings. Uses the buy price where no live price is available. */
  function value(state, wallet, prices = {}) {
    return Object.entries(state.positions).filter(([t]) => walletOf(t) === wallet)
      .reduce((sum, [t, p]) => sum + p.qty * (prices[t] > 0 ? prices[t] : p.avg), state.cash[wallet]);
  }

  /* Shares to buy so that hitting the stop loses about riskPct of the account,
     without putting more than maxShare of the account into one stock. */
  function sizeForRisk({ account, cash, price, stop, riskPct = 1, maxShare = 0.25 }) {
    if (!(price > stop) || !(stop > 0)) return 0;
    return Math.max(0, Math.floor(Math.min((account * riskPct) / 100 / (price - stop), (account * maxShare) / price, cash / price)));
  }

  function parse(text) {
    try {
      const s = JSON.parse(text);
      const ok = s && s.positions && Array.isArray(s.history) && ["INR", "USD"].every(w => Number.isFinite(s.cash?.[w]));
      return ok ? s : fresh();
    } catch { return fresh(); }
  }

  const api = { START, fresh, walletOf, buy, sell, applyExits, value, sizeForRisk, parse };
  if (typeof module !== "undefined") module.exports = api;
  else root.Portfolio = api;
})(this);
