// Unit tests for the lot size calculator math. Run: node tests/calculator.test.js
const assert = require("assert");
const C = require("../assets/calculator.js");
let pass = 0;
function t(name, fn) { try { fn(); pass++; console.log("PASS", name); } catch (e) { console.error("FAIL", name, "\n ", e.message); process.exitCode = 1; } }
const calc = C.calculate;

t("NAS100 $500, 1%, 25 pts @ $1/pt -> 0.20 lots, $5 risk", () => {
  const r = calc({ instrument: "NAS100", balance: 500, riskPct: 1, stop: 25 });
  assert.strictEqual(r.riskAmount, 5); assert.strictEqual(r.lots, 0.2); assert.strictEqual(r.lossAtStop, 5);
  assert.strictEqual(r.projections[0].profit, 5); assert.strictEqual(r.projections[1].profit, 10); assert.strictEqual(r.projections[2].profit, 15);
  assert.strictEqual(r.projections[1].targetDistance, 50);
});
t("EURUSD $1000, 1%, 20 pips -> 0.05 lots, $0.50/pip at size", () => {
  const r = calc({ instrument: "EURUSD", balance: 1000, riskPct: 1, stop: 20 });
  assert.strictEqual(r.riskAmount, 10); assert.strictEqual(r.lots, 0.05); assert.strictEqual(r.valuePerUnitPerLot, 10);
  assert.strictEqual(r.perUnitAtLots, 0.5); assert.strictEqual(r.lossAtStop, 10);
});
t("GBPUSD $5000, 2%, 50 pips -> 0.20 lots", () => {
  const r = calc({ instrument: "GBPUSD", balance: 5000, riskPct: 2, stop: 50 });
  assert.strictEqual(r.lots, 0.2); assert.strictEqual(r.riskAmount, 100);
});
t("Rounds DOWN to lot step: $1000, 1%, 15 pips EURUSD -> 0.0667 -> 0.06, loss $9", () => {
  const r = calc({ instrument: "EURUSD", balance: 1000, riskPct: 1, stop: 15 });
  assert.strictEqual(r.lots, 0.06); assert.strictEqual(r.lossAtStop, 9);
  assert.ok(r.lossAtStop <= r.riskAmount);
});
t("Floating point: $300, 1%, 10 pips -> exactly 0.03 (not 0.02)", () => {
  const r = calc({ instrument: "EURUSD", balance: 300, riskPct: 1, stop: 10 });
  assert.strictEqual(r.lots, 0.03);
});
t("USDJPY needs rate", () => {
  const r = calc({ instrument: "USDJPY", balance: 10000, riskPct: 1, stop: 25 });
  assert.strictEqual(r.ok, false); assert.strictEqual(r.error, "usdjpyRate");
});
t("USDJPY rate 150: pip = $6.6667/lot; $10,000 1% 25 pips -> 0.60 lots", () => {
  const r = calc({ instrument: "USDJPY", balance: 10000, riskPct: 1, stop: 25, usdjpyRate: 150 });
  assert.ok(Math.abs(r.valuePerUnitPerLot - 6.6667) < 1e-4);
  assert.strictEqual(r.lots, 0.6); assert.strictEqual(r.lossAtStop, 100);
});
t("XAUUSD $2000, 2% ($40), $4 move @ $100 per $1 per lot -> 0.10 lots", () => {
  const r = calc({ instrument: "XAUUSD", balance: 2000, riskPct: 2, stop: 4 });
  assert.strictEqual(r.lots, 0.1); assert.strictEqual(r.lossAtStop, 40); assert.strictEqual(r.unit, "usd");
});
t("US30 contract override $10/pt: $10,000 1% ($100), 50 pts -> 0.20 lots", () => {
  const r = calc({ instrument: "US30", balance: 10000, riskPct: 1, stop: 50, valuePerUnit: 10 });
  assert.strictEqual(r.lots, 0.2); assert.strictEqual(r.lossAtStop, 100);
});
t("SPX500 default $1/pt: $25,000 0.5% ($125), 10 pts -> 12.50 lots", () => {
  const r = calc({ instrument: "SPX500", balance: 25000, riskPct: 0.5, stop: 10 });
  assert.strictEqual(r.lots, 12.5);
});
t("Lot step 0.10: NAS100 $500 1% 25 pts -> raw 0.20 stays 0.20; $300 -> raw 0.12 -> 0.10", () => {
  assert.strictEqual(calc({ instrument: "NAS100", balance: 500, riskPct: 1, stop: 25, lotStep: 0.1 }).lots, 0.2);
  assert.strictEqual(calc({ instrument: "NAS100", balance: 300, riskPct: 1, stop: 25, lotStep: 0.1 }).lots, 0.1);
});
t("Below minimum lot flagged, lots 0", () => {
  const r = calc({ instrument: "EURUSD", balance: 100, riskPct: 0.5, stop: 100 });
  assert.strictEqual(r.belowMin, true); assert.strictEqual(r.lots, 0);
});
t("Custom target R:R 2.5 on $500 1% NAS100 -> $12.50", () => {
  const r = calc({ instrument: "NAS100", balance: 500, riskPct: 1, stop: 25, targetRR: 2.5 });
  assert.strictEqual(r.custom.rr, 2.5); assert.strictEqual(r.custom.profit, 12.5); assert.strictEqual(r.custom.targetDistance, 62.5);
});
t("US100 $1,000, 1%, 25 pts @ $1/pt -> 0.40 lots, $10 risk, 1:4 = $40", () => {
  const r = calc({ instrument: "US100", balance: 1000, riskPct: 1, stop: 25 });
  assert.strictEqual(r.riskAmount, 10); assert.strictEqual(r.lots, 0.4); assert.strictEqual(r.lossAtStop, 10);
  assert.strictEqual(r.miniLots, 4); assert.strictEqual(r.microLots, 40);
  assert.strictEqual(r.projections[3].rr, 4); assert.strictEqual(r.projections[3].profit, 40);
  assert.strictEqual(r.projections[3].targetDistance, 100);
});
t("US100 mini contract $0.10/pt: $1,000 1% 25 pts -> 4.00 lots", () => {
  const r = calc({ instrument: "US100", balance: 1000, riskPct: 1, stop: 25, valuePerUnit: C.us100ValuePerUnit("mini") });
  assert.strictEqual(r.lots, 4); assert.strictEqual(r.lossAtStop, 10);
});
t("XAUUSD $1 per 0.01 lot per $1 move: $2,000 1% $5 stop -> 0.04 lots", () => {
  const r = calc({ instrument: "XAUUSD", balance: 2000, riskPct: 1, stop: 5 });
  assert.strictEqual(r.lots, 0.04); assert.strictEqual(r.lossAtStop, 20);
});
t("CUSTOM requires value per unit", () => {
  const bad = calc({ instrument: "CUSTOM", balance: 1000, riskPct: 1, stop: 20 });
  assert.strictEqual(bad.ok, false); assert.strictEqual(bad.error, "valuePerUnit");
  const r = calc({ instrument: "CUSTOM", balance: 1000, riskPct: 1, stop: 20, valuePerUnit: 5 });
  assert.strictEqual(r.lots, 0.1); assert.strictEqual(r.riskAmount, 10);
});
t("Buying power 5x keeps 1% risk on real equity", () => {
  const ctx = C.buyingPowerContext({ balance: 1000, riskAmount: 10 });
  assert.strictEqual(ctx.ok, true);
  assert.strictEqual(ctx.bonusCredit, 4000);
  assert.strictEqual(ctx.buyingPower, 5000);
  assert.strictEqual(ctx.riskOnRealEquity, 10);
  assert.strictEqual(ctx.remainingEquityIfStopped, 990);
});
t("Risk bucket deep links stay URL-safe", () => {
  assert.strictEqual(C.riskBucket(1), "1pct");
  assert.strictEqual(C.riskBucket(0.5), "0_5pct");
  assert.strictEqual(C.riskBucket(1.5), "1_5pct");
  assert.strictEqual(C.riskBucket(2), "2pct");
  assert.strictEqual(C.checklistDeepLink("es", 1), "https://t.me/mercado930_bot?start=calc_es_1pct");
  assert.strictEqual(C.checklistDeepLink("en", 0.5), "https://t.me/mercado930_bot?start=calc_en_0_5pct");
  assert.strictEqual(C.checklistDeepLink("es", 2), "https://t.me/mercado930_bot?start=calc_es_2pct");
});
t("Invalid inputs rejected", () => {
  assert.strictEqual(calc({ instrument: "NAS100", balance: 0, riskPct: 1, stop: 25 }).error, "balance");
  assert.strictEqual(calc({ instrument: "NAS100", balance: 500, riskPct: 0, stop: 25 }).error, "riskPct");
  assert.strictEqual(calc({ instrument: "NAS100", balance: 500, riskPct: 1, stop: -3 }).error, "stop");
  assert.strictEqual(calc({ instrument: "NAS100", balance: "abc", riskPct: 1, stop: 25 }).error, "balance");
  assert.strictEqual(calc({ instrument: "BTCUSD", balance: 500, riskPct: 1, stop: 25 }).error, "instrument");
  assert.strictEqual(calc({ instrument: "NAS100", balance: 500, riskPct: 1, stop: 25, valuePerUnit: 0 }).error, "valuePerUnit");
});
t("Property: loss at stop never exceeds chosen risk (random cases)", () => {
  const insts = ["US30", "NAS100", "SPX500", "XAUUSD", "EURUSD", "GBPUSD"];
  for (let i = 0; i < 2000; i++) {
    const instrument = insts[i % insts.length];
    const balance = 10 + Math.random() * 100000, riskPct = 0.1 + Math.random() * 5, stop = 0.5 + Math.random() * 300;
    const r = calc({ instrument, balance, riskPct, stop });
    assert.ok(r.ok);
    assert.ok(r.lossAtStop <= r.riskAmount + 0.005 + 1e-9, JSON.stringify({ instrument, balance, riskPct, stop, r }));
    assert.ok(r.rawLots - r.lots < 0.01 + 1e-9 || r.belowMin);
  }
});
console.log(pass + " tests passed" + (process.exitCode ? " (with failures)" : ""));
