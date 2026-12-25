(function () {
  "use strict";
  var form = document.getElementById("risk-form");
  if (!form || !window.LotCalc) return;

  var es = document.documentElement.lang === "es";
  var $ = function (id) { return document.getElementById(id); };
  var instrument = $("instrument");
  var err = $("calc-error");

  var units = {
    US100: es ? "puntos" : "points",
    XAUUSD: es ? "dólares de movimiento" : "dollars of price move",
    EURUSD: "pips",
    GBPUSD: "pips",
    USDJPY: "pips",
    CUSTOM: es ? "pips o puntos" : "pips or points"
  };

  function money(n) {
    return "$" + Number(n).toLocaleString(es ? "es-US" : "en-US", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2
    });
  }

  function setOut(id, text) {
    var node = $(id);
    if (node) node.textContent = text;
  }

  function syncPills(attr, value) {
    document.querySelectorAll("[" + attr + "]").forEach(function (btn) {
      btn.setAttribute("aria-pressed", btn.getAttribute(attr) === String(value) ? "true" : "false");
    });
  }

  function currentValuePerUnit() {
    var key = instrument.value;
    if (key === "US100") {
      var contract = ($("us100-contract") && $("us100-contract").value) || "standard";
      return LotCalc.us100ValuePerUnit(contract);
    }
    if (key === "CUSTOM") return $("custom-value") ? $("custom-value").value : "";
    if (key === "USDJPY") {
      var override = $("jpy-pip-value");
      if (override && override.value !== "") return override.value;
      return "";
    }
    var spec = LotCalc.INSTRUMENTS[key];
    return spec && spec.defaultValue != null ? spec.defaultValue : "";
  }

  function syncInstrument() {
    var key = instrument.value;
    if ($("stop-unit")) $("stop-unit").textContent = units[key] || "";
    if ($("us100-wrap")) $("us100-wrap").hidden = key !== "US100";
    if ($("usdjpy-wrap")) $("usdjpy-wrap").hidden = key !== "USDJPY";
    if ($("custom-wrap")) $("custom-wrap").hidden = key !== "CUSTOM";
    syncPills("data-instrument", key);
    if ($("us100-contract")) syncPills("data-contract", $("us100-contract").value);
  }

  function updateRiskWarning(pct) {
    var badge = $("risk-warning");
    if (!badge) return;
    var over = isFinite(pct) && pct > 2;
    badge.hidden = !over;
  }

  function clearResults() {
    ["out-risk", "out-lots", "out-mini", "out-micro", "out-loss",
      "rr2-pts", "rr2-usd", "rr3-pts", "rr3-usd", "rr4-pts", "rr4-usd",
      "bp-equity", "bp-bonus", "bp-power", "bp-risk", "bp-remain"].forEach(function (id) {
      setOut(id, "—");
    });
    if ($("below-min")) $("below-min").hidden = true;
  }

  function fillBuyingPower(balance, riskAmount) {
    var panel = $("buying-power-panel");
    var toggle = $("buying-power-toggle");
    if (!panel || !toggle) return;
    panel.hidden = !toggle.checked;
    if (!toggle.checked) return;
    var ctx = LotCalc.buyingPowerContext({ balance: balance, riskAmount: riskAmount });
    if (!ctx.ok) return;
    setOut("bp-equity", money(ctx.realEquity));
    setOut("bp-bonus", money(ctx.bonusCredit));
    setOut("bp-power", money(ctx.buyingPower));
    setOut("bp-risk", money(ctx.riskOnRealEquity));
    setOut("bp-remain", money(ctx.remainingEquityIfStopped));
  }

  function run() {
    if (err) err.textContent = "";
    if ($("below-min")) $("below-min").hidden = true;
    var riskPct = Number($("risk").value);
    updateRiskWarning(riskPct);
    syncPills("data-balance", $("balance").value);
    syncPills("data-risk", $("risk").value);

    var input = {
      instrument: instrument.value,
      balance: $("balance").value,
      riskPct: $("risk").value,
      stop: $("stop").value,
      lotStep: 0.01
    };
    var value = currentValuePerUnit();
    if (value !== "" && value != null) input.valuePerUnit = value;
    if (instrument.value === "USDJPY") input.usdjpyRate = $("usdjpy").value;

    var r = LotCalc.calculate(input);
    if (!r.ok) {
      var messages = es ? {
        instrument: "Elige un instrumento válido.",
        balance: "Escribe un balance mayor que 0.",
        riskPct: "El riesgo debe estar entre 0 y 100%.",
        stop: "La distancia del stop debe ser mayor que 0.",
        valuePerUnit: "El valor por pip o punto debe ser mayor que 0.",
        lotStep: "El paso de lote debe ser mayor que 0.",
        minLot: "El lote mínimo debe ser mayor que 0.",
        usdjpyRate: "Escribe el precio actual de USD/JPY."
      } : {
        instrument: "Choose a valid instrument.",
        balance: "Enter a balance greater than 0.",
        riskPct: "Risk must be between 0 and 100%.",
        stop: "Stop distance must be greater than 0.",
        valuePerUnit: "Value per pip or point must be greater than 0.",
        lotStep: "Lot step must be greater than 0.",
        minLot: "Minimum lot must be greater than 0.",
        usdjpyRate: "Enter the current USD/JPY price."
      };
      if (err) err.textContent = messages[r.error] || (es ? "Revisa los datos." : "Check the inputs.");
      clearResults();
      fillBuyingPower($("balance").value, 0);
      return;
    }

    setOut("out-risk", money(r.riskAmount));
    setOut("out-lots", r.lots.toFixed(2));
    setOut("out-mini", r.miniLots.toFixed(2));
    setOut("out-micro", r.microLots.toFixed(2));
    setOut("out-loss", money(r.lossAtStop));

    var wanted = { 2: true, 3: true, 4: true };
    r.projections.forEach(function (p) {
      if (!wanted[p.rr]) return;
      setOut("rr" + p.rr + "-pts", String(p.targetDistance));
      setOut("rr" + p.rr + "-usd", money(p.profit));
    });

    if (r.belowMin && $("below-min")) {
      $("below-min").hidden = false;
      $("below-min").textContent = es
        ? "El lotaje calculado queda por debajo del mínimo (0.01). Reduce la distancia del stop o no operes este escenario."
        : "The calculated size is below the minimum lot (0.01). Tighten the stop or skip this setup.";
    }

    fillBuyingPower($("balance").value, r.riskAmount);
    syncChecklistLink(riskPct);
  }

  function syncChecklistLink(pct) {
    var link = $("calc-funnel-link");
    if (!link || !window.LotCalc || !LotCalc.checklistDeepLink) return;
    var lang = es ? "es" : "en";
    link.setAttribute("href", LotCalc.checklistDeepLink(lang, pct));
    link.setAttribute("data-risk-bucket", LotCalc.riskBucket(pct));
  }

  function tickClock() {
    if (!window.NyOpen) return;
    var now = new Date();
    var clock = NyOpen.countdownHms(now);
    var session = NyOpen.sessionLabel(now, es ? "es" : "en");
    setOut("ny-countdown", clock.stamp);
    var badge = $("ny-session-badge");
    if (badge) {
      badge.textContent = session.label;
      badge.setAttribute("data-state", session.state);
    }
    document.querySelectorAll("[data-ny-session]").forEach(function (el) {
      el.textContent = session.label;
      el.setAttribute("data-state", session.state === "open" || session.state === "session" ? "open" : (session.state === "pre" ? "pre" : "closed"));
    });
  }

  instrument.addEventListener("change", function () { syncInstrument(); run(); });
  form.addEventListener("input", run);
  form.addEventListener("change", run);

  document.querySelectorAll("[data-instrument]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      instrument.value = btn.getAttribute("data-instrument");
      instrument.dispatchEvent(new Event("change", { bubbles: true }));
    });
  });
  document.querySelectorAll("[data-balance]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      $("balance").value = btn.getAttribute("data-balance");
      run();
    });
  });
  document.querySelectorAll("[data-risk]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      $("risk").value = btn.getAttribute("data-risk");
      run();
    });
  });
  document.querySelectorAll("[data-contract]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      if ($("us100-contract")) $("us100-contract").value = btn.getAttribute("data-contract");
      syncInstrument();
      run();
    });
  });
  if ($("buying-power-toggle")) {
    $("buying-power-toggle").addEventListener("change", run);
  }

  syncInstrument();
  run();
  tickClock();
  setInterval(tickClock, 1000);
})();
