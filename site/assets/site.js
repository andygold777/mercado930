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

  var showPamm = !!cfg.showPamm;
  document.querySelectorAll("[data-pamm]").forEach(function (el) {
    el.hidden = !showPamm;
  });
  if (showPamm) {
    document.querySelectorAll("[data-pamm-note]").forEach(function (el) {
      el.hidden = false;
    });
  }

  /* Live countdown to the next 9:30 AM America/New_York cash open.
     Weekends roll to Monday. DST is handled by Intl + America/New_York. */
  var NY = "America/New_York";
  var WEEKDAY = { Sun: 0, Mon: 1, Tue: 2, Wed: 3, Thu: 4, Fri: 5, Sat: 6 };

  function nyParts(date) {
    var bag = {};
    new Intl.DateTimeFormat("en-US", {
      timeZone: NY,
      weekday: "short",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      hourCycle: "h23"
    }).formatToParts(date).forEach(function (p) {
      if (p.type !== "literal") bag[p.type] = p.value;
    });
    bag.hour = bag.hour === "24" ? "00" : bag.hour;
    return bag;
  }

  function nyWallToUtc(year, month, day, hour, minute) {
    var utc = Date.UTC(year, month - 1, day, hour, minute, 0);
    for (var i = 0; i < 4; i++) {
      var p = nyParts(new Date(utc));
      var asUTC = Date.UTC(+p.year, +p.month - 1, +p.day, +p.hour, +p.minute, +p.second);
      var wanted = Date.UTC(year, month - 1, day, hour, minute, 0);
      utc += wanted - asUTC;
    }
    return utc;
  }

  function addNyDays(year, month, day, add) {
    var utc = Date.UTC(year, month - 1, day + add, 12, 0, 0);
    var p = nyParts(new Date(utc));
    return { year: +p.year, month: +p.month, day: +p.day, weekday: p.weekday };
  }

  function nextBellUtc(now) {
    var p = nyParts(now);
    var y = +p.year, m = +p.month, d = +p.day;
    var wd = WEEKDAY[p.weekday];
    var minutes = (+p.hour) * 60 + (+p.minute);
    var target = { year: y, month: m, day: d, weekday: p.weekday };

    if (wd === 0) target = addNyDays(y, m, d, 1);
    else if (wd === 6) target = addNyDays(y, m, d, 2);
    else if (minutes >= 9 * 60 + 30) {
      var step = wd === 5 ? 3 : 1;
      target = addNyDays(y, m, d, step);
    }
    return nyWallToUtc(target.year, target.month, target.day, 9, 30);
  }

  function pad(n) { return String(n).padStart(2, "0"); }

  function fillDatePill() {
    var pill = document.querySelector("[data-ny-date]");
    if (!pill) return;
    var es = document.documentElement.lang === "es";
    var now = new Date();
    var weekday = new Intl.DateTimeFormat(es ? "es-US" : "en-US", { timeZone: NY, weekday: "long" }).format(now);
    var day = new Intl.DateTimeFormat(es ? "es-US" : "en-US", { timeZone: NY, day: "numeric" }).format(now);
    var month = new Intl.DateTimeFormat(es ? "es-US" : "en-US", { timeZone: NY, month: "short" }).format(now);
    var year = new Intl.DateTimeFormat("en-US", { timeZone: NY, year: "numeric" }).format(now);
    var top = pill.querySelector(".d-top");
    var main = pill.querySelector(".d-main");
    var bot = pill.querySelector(".d-bot");
    if (top) top.textContent = weekday;
    if (main) main.textContent = es ? (day + " " + month) : (month + " " + day);
    if (bot) bot.textContent = year;
  }

  function tickCountdown() {
    var el = document.getElementById("bell-countdown");
    if (!el) return;
    var es = document.documentElement.lang === "es";
    var now = Date.now();
    var target = nextBellUtc(new Date(now));
    var diff = Math.max(0, target - now);
    var total = Math.floor(diff / 1000);
    var h = Math.floor(total / 3600);
    var m = Math.floor((total % 3600) / 60);
    var s = total % 60;
    var stamp = pad(h) + "h " + pad(m) + "m " + pad(s) + "s";
    el.textContent = stamp;
    var wrap = document.getElementById("bell-countdown-label");
    if (wrap) {
      wrap.textContent = es
        ? "Próxima campana de NY en"
        : "Next NY opening bell in";
    }
  }

  function sessionState(now) {
    var p = nyParts(now);
    var wd = WEEKDAY[p.weekday];
    var minutes = (+p.hour) * 60 + (+p.minute);
    if (wd === 0 || wd === 6) return "closed";
    if (minutes < 9 * 60 + 30) return "pre";
    if (minutes < 16 * 60) return "open";
    return "closed";
  }

  function fillSessionBadge() {
    if (document.getElementById("ny-session-badge")) return;
    var nodes = document.querySelectorAll("[data-ny-session]");
    if (!nodes.length) return;
    var es = document.documentElement.lang === "es";
    var state = sessionState(new Date());
    var labels = es ? {
      pre: "PRE-MERCADO NY",
      open: "SESIÓN NY ABIERTA",
      closed: "CIERRE NY"
    } : {
      pre: "PRE-MARKET NY",
      open: "NY SESSION OPEN",
      closed: "NY CLOSE"
    };
    nodes.forEach(function (el) {
      el.setAttribute("data-state", state);
      el.textContent = labels[state];
    });
  }

  function initReveal() {
    var nodes = document.querySelectorAll(".reveal");
    if (!nodes.length) return;
    var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduce || !("IntersectionObserver" in window)) {
      nodes.forEach(function (el) { el.classList.add("is-in"); });
      return;
    }
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-in");
          io.unobserve(entry.target);
        }
      });
    }, { threshold: 0.12, rootMargin: "0px 0px -8% 0px" });
    nodes.forEach(function (el) { io.observe(el); });
  }

  function initDiscipline() {
    var root = document.querySelector("[data-discipline]");
    if (!root) return;
    var boxes = root.querySelectorAll("input[type='checkbox']");
    var seal = root.querySelector("[data-seal]");
    function sync() {
      var ready = boxes.length > 0 && Array.prototype.every.call(boxes, function (box) { return box.checked; });
      if (seal) {
        seal.classList.toggle("is-ready", ready);
        seal.setAttribute("aria-live", "polite");
        var wait = seal.querySelector(".seal-wait");
        if (wait) wait.hidden = ready;
      }
    }
    boxes.forEach(function (box) { box.addEventListener("change", sync); });
    sync();
  }


  function preserveUtms() {
    var search = window.location && window.location.search;
    if (!search) return;
    var incoming = new URLSearchParams(search);
    var keys = ["utm_source", "utm_medium", "utm_campaign", "utm_content"];
    var carry = [];
    keys.forEach(function (k) {
      var v = incoming.get(k);
      if (v) carry.push([k, v]);
    });
    if (!carry.length) return;
    document.querySelectorAll("a[href]").forEach(function (el) {
      var raw = el.getAttribute("href");
      if (!raw || raw.charAt(0) === "#" || /^(mailto:|tel:|javascript:)/i.test(raw)) return;
      try {
        var url = new URL(raw, window.location.href);
        if (url.origin !== window.location.origin) return;
        carry.forEach(function (pair) {
          if (!url.searchParams.has(pair[0])) url.searchParams.set(pair[0], pair[1]);
        });
        el.setAttribute("href", url.pathname + url.search + url.hash);
      } catch (_err) {
        /* ignore malformed href */
      }
    });
  }

  preserveUtms();
  fillDatePill();
  tickCountdown();
  fillSessionBadge();
  initReveal();
  initDiscipline();
  if (document.getElementById("bell-countdown")) {
    setInterval(tickCountdown, 1000);
  }
  if (document.querySelector("[data-ny-session]")) {
    setInterval(fillSessionBadge, 30000);
  }
})();
