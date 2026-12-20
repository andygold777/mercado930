(function () {
  "use strict";
  var cfg = window.MERCADO930 || {};
  var map = {
    vectorgames: cfg.whopUrl,
    crucial: cfg.crucialUrl,
    telegram: cfg.telegramUrl,
    pamm: cfg.pammUrl || cfg.crucialUrl
  };

  document.querySelectorAll("[data-link]").forEach(function (el) {
    var key = el.getAttribute("data-link");
    if (map[key]) el.setAttribute("href", map[key]);
  });

  var showPamm = !!cfg.showPamm && !!cfg.pammUrl;
  document.querySelectorAll("[data-pamm]").forEach(function (el) {
    el.hidden = !showPamm;
  });
  if (showPamm) {
    document.querySelectorAll("[data-pamm-note]").forEach(function (el) {
      el.hidden = false;
      el.textContent = document.documentElement.lang === "es"
        ? "El enlace PAMM del Coach Zuri está activo. Revisa condiciones antes de asignar capital."
        : "Coach Zuri's PAMM link is live. Review the terms before allocating capital.";
    });
  }
})();
