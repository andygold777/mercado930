(function () {
  "use strict";
  var form = document.getElementById("calc-form");
  if (!form || !window.LotCalc) return;

  var es = document.documentElement.lang === "es";
  var $ = function (id) { return document.getElementById(id); };
  var instrument = $("instrument");
  var usdjpyWrap = $("usdjpy-wrap");
  var stopUnit = $("stop-unit");
  var valueInput = $("value");
  var err = $("calc-error");

  var units = {
    US30: es ? "puntos" : "points",
    NAS100: es ? "puntos" : "points",
    SPX500: es ? "puntos" : "points",
    XAUUSD: es ? "dólares de movimiento" : "dollars of price move",
    EURUSD: "pips",
    GBPUSD: "pips",
    USDJPY: "pips"
  };

  function money(n) {
    return "$" + Number(n).toLocaleString(es ? "es-US" : "en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function syncInstrument() {
    var spec = LotCalc.INSTRUMENTS[instrument.value];
    stopUnit.textContent = units[instrument.value] || "";
    usdjpyWrap.hidden = instrument.value !== "USDJPY";
    if (spec && spec.defaultValue != null && !valueInput.dataset.touched) {
      valueInput.placeholder = String(spec.defaultValue);
    }
    if (instrument.value === "USDJPY" && !valueInput.dataset.touched) {
      valueInput.placeholder = es ? "se calcula con el precio" : "derived from the rate";
    }
  }

  function setOut(id, text) { $(id).textContent = text; }

  function clearResults() {
    ["out-lots", "out-risk", "out-loss", "out-unit",
     "p1-dist", "p1-profit", "p1-loss",
     "p2-dist", "p2-profit", "p2-loss",
     "p3-dist", "p3-profit", "p3-loss",
     "pc-label", "pc-dist", "pc-profit", "pc-loss"].forEach(function (id) {
      setOut(id, "—");
    });
    $("custom-row").hidden = true;
    $("below-min").hidden = true;
  }

  function run() {
    err.textContent = "";
    $("below-min").hidden = true;
    var input = {
      instrument: instrument.value,
      balance: $("balance").value,
      riskPct: $("risk").value,
      stop: $("stop").value,
      lotStep: $("lotstep").value,
      targetRR: $("rr").value
    };
    if (valueInput.value !== "") input.valuePerUnit = valueInput.value;
    if (instrument.value === "USDJPY") input.usdjpyRate = $("usdjpy").value;

    var r = LotCalc.calculate(input);
    if (!r.ok) {
      var messages = es ? {
        instrument: "Elige un instrumento válido.",
        balance: "Escribe un balance mayor que 0.",
        riskPct: "El riesgo debe estar entre 0 y 100%.",
        stop: "El stop loss debe ser mayor que 0.",
        valuePerUnit: "El valor por pip/punto debe ser mayor que 0.",
        lotStep: "El paso de lote debe ser mayor que 0.",
        minLot: "El lote mínimo debe ser mayor que 0.",
        usdjpyRate: "Escribe el precio actual de USD/JPY."
      } : {
        instrument: "Choose a valid instrument.",
        balance: "Enter a balance greater than 0.",
        riskPct: "Risk must be between 0 and 100%.",
        stop: "Stop loss must be greater than 0.",
        valuePerUnit: "Value per pip/point must be greater than 0.",
        lotStep: "Lot step must be greater than 0.",
        minLot: "Minimum lot must be greater than 0.",
        usdjpyRate: "Enter the current USD/JPY price."
      };
      err.textContent = messages[r.error] || (es ? "Revisa los datos." : "Check the inputs.");
      clearResults();
      return;
    }

    setOut("out-lots", r.lots.toFixed(2));
    setOut("out-risk", money(r.riskAmount));
    setOut("out-loss", money(r.lossAtStop));
    setOut("out-unit", money(r.perUnitAtLots) + (es ? " por pip/punto con ese lotaje · " : " per pip/point at that size · ")
      + money(r.valuePerUnitPerLot) + (es ? " por 1.00 lote" : " per 1.00 lot"));

    if (r.belowMin) {
      $("below-min").hidden = false;
      $("below-min").textContent = es
        ? "El lotaje calculado queda por debajo del mínimo (" + r.minLot + "). Reduce el stop, aumenta el riesgo con cuidado, o no operes este setup."
        : "The calculated size is below the minimum lot (" + r.minLot + "). Tighten the stop, raise risk carefully, or skip this setup.";
    }

    r.projections.forEach(function (p, i) {
      var n = i + 1;
      setOut("p" + n + "-dist", String(p.targetDistance));
      setOut("p" + n + "-profit", money(p.profit));
      setOut("p" + n + "-loss", money(r.lossAtStop));
    });

    if (r.custom) {
      $("custom-row").hidden = false;
      setOut("pc-label", "1:" + r.custom.rr);
      setOut("pc-dist", String(r.custom.targetDistance));
      setOut("pc-profit", money(r.custom.profit));
      setOut("pc-loss", money(r.lossAtStop));
    } else {
      $("custom-row").hidden = true;
    }
  }

  instrument.addEventListener("change", function () { syncInstrument(); run(); });
  valueInput.addEventListener("input", function () { valueInput.dataset.touched = "1"; run(); });
  form.addEventListener("input", run);
  form.addEventListener("change", run);
  document.querySelectorAll(".presets button").forEach(function (btn) {
    btn.addEventListener("click", function () {
      $("risk").value = btn.getAttribute("data-risk");
      document.querySelectorAll(".presets button").forEach(function (b) {
        b.setAttribute("aria-pressed", b === btn ? "true" : "false");
      });
      run();
    });
  });

  syncInstrument();
  run();
})();
