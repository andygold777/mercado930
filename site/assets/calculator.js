/* Lot Size & Risk Calculator — pure math, shared by the browser UI and Node tests. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.LotCalc = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  // Default $ value of a 1-unit move (1 pip / 1 point / $1 gold move) for 1.00 lot.
  // Forex: standard lot = 100,000 units. USD/JPY depends on the USD/JPY rate.
  // Indices: contract size varies by broker/platform (1, 10 or 100 units per lot) — editable in the UI.
  // Gold: 1.00 lot commonly = 100 oz, so a $1.00 move = $100 — editable in the UI.
  var INSTRUMENTS = {
    US30:   { kind: "index", unit: "points", defaultValue: 1 },
    NAS100: { kind: "index", unit: "points", defaultValue: 1 },
    US100:  { kind: "index", unit: "points", defaultValue: 1 },
    SPX500: { kind: "index", unit: "points", defaultValue: 1 },
    XAUUSD: { kind: "gold",  unit: "usd",    defaultValue: 100 },
    EURUSD: { kind: "forex", unit: "pips",   defaultValue: 10 },
    GBPUSD: { kind: "forex", unit: "pips",   defaultValue: 10 },
    USDJPY: { kind: "jpy",   unit: "pips",   defaultValue: null },
    CUSTOM: { kind: "custom", unit: "points", defaultValue: null }
  };

  // US100 / Nasdaq CFD contract presets: $ per point per 1.00 lot.
  var US100_CONTRACTS = {
    standard: 1,
    mini: 0.1,
    micro: 0.01
  };

  function round(n, d) {
    var f = Math.pow(10, d);
    return Math.round((n + Number.EPSILON) * f) / f;
  }

  function floorToStep(n, step) {
    // small epsilon guards against floating point like 0.29999999
    return round(Math.floor(n / step + 1e-9) * step, 8);
  }

  function usdjpyPipValuePerLot(rate) {
    // 1 pip = 0.01 JPY; 1 lot = 100,000 USD -> 1,000 JPY per pip per lot -> USD = 1000 / rate
    return 1000 / rate;
  }

  /**
   * input: { instrument, balance, riskPct, stop, valuePerUnit?, usdjpyRate?, lotStep?, minLot?, targetRR? }
   */
  function calculate(input) {
    var spec = INSTRUMENTS[input.instrument];
    if (!spec) return { ok: false, error: "instrument" };

    var balance = Number(input.balance);
    var riskPct = Number(input.riskPct);
    var stop = Number(input.stop);
    var lotStep = input.lotStep != null && input.lotStep !== "" ? Number(input.lotStep) : 0.01;
    var minLot = input.minLot != null && input.minLot !== "" ? Number(input.minLot) : lotStep;

    var valuePerUnit;
    if (input.valuePerUnit != null && input.valuePerUnit !== "") {
      valuePerUnit = Number(input.valuePerUnit);
    } else if (spec.kind === "jpy") {
      var rate = Number(input.usdjpyRate);
      if (!isFinite(rate) || rate <= 0) return { ok: false, error: "usdjpyRate" };
      valuePerUnit = usdjpyPipValuePerLot(rate);
    } else {
      valuePerUnit = spec.defaultValue;
    }

    if (!isFinite(balance) || balance <= 0) return { ok: false, error: "balance" };
    if (!isFinite(riskPct) || riskPct <= 0 || riskPct > 100) return { ok: false, error: "riskPct" };
    if (!isFinite(stop) || stop <= 0) return { ok: false, error: "stop" };
    if (!isFinite(valuePerUnit) || valuePerUnit <= 0) return { ok: false, error: "valuePerUnit" };
    if (!isFinite(lotStep) || lotStep <= 0) return { ok: false, error: "lotStep" };
    if (!isFinite(minLot) || minLot <= 0) return { ok: false, error: "minLot" };

    var riskAmount = balance * riskPct / 100;
    var rawLots = riskAmount / (stop * valuePerUnit);
    var lots = floorToStep(rawLots, lotStep);
    var belowMin = lots < minLot - 1e-12;
    if (belowMin) lots = 0;

    var perUnitAtLots = lots * valuePerUnit;         // $ per pip/point at the recommended lot size
    var lossAtStop = lots * stop * valuePerUnit;     // actual $ lost at stop with rounded lots

    function proj(rr) {
      return { rr: rr, targetDistance: round(stop * rr, 4), profit: round(lossAtStop * rr, 2) };
    }
    var projections = [1, 2, 3, 4].map(proj);

    var custom = null;
    if (input.targetRR != null && input.targetRR !== "") {
      var rr = Number(input.targetRR);
      if (isFinite(rr) && rr > 0) custom = proj(rr);
    }

    return {
      ok: true,
      instrument: input.instrument,
      unit: spec.unit,
      riskAmount: round(riskAmount, 2),
      valuePerUnitPerLot: round(valuePerUnit, 4),
      rawLots: round(rawLots, 6),
      lots: round(lots, 2),
      belowMin: belowMin,
      minLot: minLot,
      perUnitAtLots: round(perUnitAtLots, 4),
      lossAtStop: round(lossAtStop, 2),
      projections: projections,
      custom: custom,
      miniLots: round(lots * 10, 2),
      microLots: round(lots * 100, 2)
    };
  }

  /**
   * 400% deposit bonus = 5× buying power. Risk stays sized on real equity.
   * input: { balance, riskAmount }
   */
  function buyingPowerContext(input) {
    var balance = Number(input.balance);
    var riskAmount = Number(input.riskAmount);
    if (!isFinite(balance) || balance <= 0) return { ok: false, error: "balance" };
    if (!isFinite(riskAmount) || riskAmount < 0) return { ok: false, error: "riskAmount" };
    var bonusCredit = round(balance * 4, 2);
    var buyingPower = round(balance * 5, 2);
    return {
      ok: true,
      realEquity: round(balance, 2),
      bonusCredit: bonusCredit,
      buyingPower: buyingPower,
      riskOnRealEquity: round(riskAmount, 2),
      riskPctOfBuyingPower: buyingPower > 0 ? round(riskAmount / buyingPower * 100, 4) : 0,
      remainingEquityIfStopped: round(balance - riskAmount, 2)
    };
  }

  function us100ValuePerUnit(contract) {
    var key = String(contract || "standard").toLowerCase();
    return US100_CONTRACTS[key] != null ? US100_CONTRACTS[key] : US100_CONTRACTS.standard;
  }

  /**
   * Telegram /start payload bucket from the selected risk %.
   * 1 -> 1pct, 0.5 -> 0_5pct, 1.5 -> 1_5pct, 2 -> 2pct.
   */
  function riskBucket(pct) {
    var n = Number(pct);
    if (!isFinite(n) || n <= 0) n = 1;
    var raw = String(Math.round(n * 100) / 100);
    if (raw.indexOf(".") >= 0) raw = raw.replace(".", "_");
    return raw + "pct";
  }

  function checklistDeepLink(lang, pct) {
    var code = String(lang || "es").toLowerCase() === "en" ? "en" : "es";
    return "https://t.me/mercado930_bot?start=calc_" + code + "_" + riskBucket(pct);
  }

  return {
    INSTRUMENTS: INSTRUMENTS,
    US100_CONTRACTS: US100_CONTRACTS,
    calculate: calculate,
    floorToStep: floorToStep,
    usdjpyPipValuePerLot: usdjpyPipValuePerLot,
    buyingPowerContext: buyingPowerContext,
    us100ValuePerUnit: us100ValuePerUnit,
    riskBucket: riskBucket,
    checklistDeepLink: checklistDeepLink
  };
});
