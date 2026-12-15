const test = require("node:test");
const assert = require("node:assert");
const P = require("../frontend/portfolio.js");

const bought = (extra = {}) => P.buy(P.fresh(), { ticker: "TCS.NS", qty: 10, price: 100, stop: 90, target: 130, ...extra });

test("buying moves cash into shares and averages the price", () => {
  const s = P.buy(bought(), { ticker: "TCS.NS", qty: 10, price: 200 });
  assert.equal(s.cash.INR, 1000000 - 3000);
  assert.equal(s.cash.USD, 10000);
  assert.deepEqual([s.positions["TCS.NS"].qty, s.positions["TCS.NS"].avg], [20, 150]);
});

test("bad orders are refused with a reason", () => {
  const s = P.fresh();
  for (const qty of [0, -1, 1.5, NaN]) assert.throws(() => P.buy(s, { ticker: "AAPL", qty, price: 10 }), /whole number/);
  assert.throws(() => P.buy(s, { ticker: "AAPL", qty: 101, price: 100 }), /more than your practice cash/);
  assert.throws(() => P.buy(s, { ticker: "AAPL", qty: 1, price: 100, stop: 100 }), /below the price/);
  assert.throws(() => P.buy(s, { ticker: "AAPL", qty: 1, price: undefined }), /No live price/);
  assert.throws(() => P.buy(s, { ticker: "005930.KS", qty: 1, price: 10 }), /Indian and US/);
  assert.throws(() => P.sell(bought(), { ticker: "TCS.NS", qty: 11, price: 100 }), /cannot sell 11/);
  assert.throws(() => P.sell(s, { ticker: "AAPL", qty: 1, price: 100 }), /do not hold/);
});

test("selling records the profit and closes the position", () => {
  const s = P.sell(bought(), { ticker: "TCS.NS", qty: 10, price: 120 });
  assert.equal(s.cash.INR, 1000200);
  assert.equal(s.history.at(-1).profit, 200);
  assert.deepEqual(s.positions, {});
});

test("stop and target sell on their own; a missing price does nothing", () => {
  assert.equal(P.applyExits(bought(), { "TCS.NS": 85 }).history.at(-1).reason, "Stop loss reached");
  assert.equal(P.applyExits(bought(), { "TCS.NS": 131 }).history.at(-1).reason, "Target reached");
  assert.equal(P.applyExits(bought(), {}).positions["TCS.NS"].qty, 10);
});

test("position size respects risk, cash and the quarter limit", () => {
  assert.equal(P.sizeForRisk({ account: 100000, cash: 100000, price: 100, stop: 90 }), 100);
  assert.equal(P.sizeForRisk({ account: 100000, cash: 100000, price: 100, stop: 99 }), 250);
  assert.equal(P.sizeForRisk({ account: 100000, cash: 500, price: 100, stop: 90 }), 5);
  assert.equal(P.sizeForRisk({ account: 100000, cash: 500, price: 100, stop: 100 }), 0);
});

test("damaged saved data starts fresh", () => {
  for (const t of [null, "", "{", "{}", '{"cash":{}}']) assert.deepEqual(P.parse(t), P.fresh());
  assert.deepEqual(P.parse(JSON.stringify(bought())).cash, bought().cash);
});
