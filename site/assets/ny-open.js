/* Live NY 9:30 AM cash-open clock. Pure JS, America/New_York via Intl. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.NyOpen = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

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
    var seconds = +p.second;
    var target = { year: y, month: m, day: d, weekday: p.weekday };

    if (wd === 0) target = addNyDays(y, m, d, 1);
    else if (wd === 6) target = addNyDays(y, m, d, 2);
    else if (minutes > 9 * 60 + 30 || (minutes === 9 * 60 + 30 && seconds > 0)) {
      var step = wd === 5 ? 3 : 1;
      target = addNyDays(y, m, d, step);
    }
    return nyWallToUtc(target.year, target.month, target.day, 9, 30);
  }

  function pad(n) {
    return String(n).padStart(2, "0");
  }

  function countdownHms(now) {
    var target = nextBellUtc(now);
    var diff = Math.max(0, target - now.getTime());
    var total = Math.floor(diff / 1000);
    var h = Math.floor(total / 3600);
    var m = Math.floor((total % 3600) / 60);
    var s = total % 60;
    return {
      hours: h,
      minutes: m,
      seconds: s,
      totalSeconds: total,
      stamp: pad(h) + ":" + pad(m) + ":" + pad(s),
      targetUtc: target
    };
  }

  function sessionState(now) {
    var p = nyParts(now);
    var wd = WEEKDAY[p.weekday];
    var minutes = (+p.hour) * 60 + (+p.minute);
    if (wd === 0 || wd === 6) return "weekend";
    if (minutes < 9 * 60 + 30) return "pre";
    if (minutes < 10 * 60) return "open";
    if (minutes < 16 * 60) return "session";
    return "after";
  }

  var LABELS = {
    en: {
      weekend: "Weekend",
      pre: "Pre-Market",
      open: "NY Open Active",
      session: "NY Session",
      after: "NY Close"
    },
    es: {
      weekend: "Fin de semana",
      pre: "Pre-mercado",
      open: "Apertura NY Activa",
      session: "Sesión NY",
      after: "Cierre NY"
    }
  };

  function sessionLabel(now, lang) {
    var state = sessionState(now);
    var pack = lang === "es" ? LABELS.es : LABELS.en;
    return { state: state, label: pack[state] };
  }

  return {
    NY: NY,
    nyParts: nyParts,
    nextBellUtc: nextBellUtc,
    countdownHms: countdownHms,
    sessionState: sessionState,
    sessionLabel: sessionLabel,
    LABELS: LABELS
  };
});
