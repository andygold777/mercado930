// Unit tests for the NY 9:30 open clock. Run: node site/tests/ny-open.test.js
const assert = require("assert");
const Ny = require("../assets/ny-open.js");

let pass = 0;
function t(name, fn) {
  try { fn(); pass++; console.log("PASS", name); }
  catch (e) { console.error("FAIL", name, "\n ", e.message); process.exitCode = 1; }
}

function nyDate(isoUtc) { return new Date(isoUtc); }

t("Weekday pre-market counts down to today's 9:30 NY", () => {
  // Monday 2026-12-21 14:00 UTC = 09:00 EST
  const now = nyDate("2026-12-21T14:00:00Z");
  const clock = Ny.countdownHms(now);
  assert.strictEqual(Ny.sessionState(now), "pre");
  assert.strictEqual(clock.stamp, "00:30:00");
});

t("Exactly 9:30:00 stays at the open with 00:00:00", () => {
  const now = nyDate("2026-12-21T14:30:00Z");
  const clock = Ny.countdownHms(now);
  assert.strictEqual(clock.stamp, "00:00:00");
  assert.strictEqual(Ny.sessionState(now), "open");
});

t("After the open, countdown rolls to the next weekday 9:30", () => {
  const now = nyDate("2026-12-21T14:30:01Z");
  const clock = Ny.countdownHms(now);
  assert.ok(clock.totalSeconds > 23 * 3600);
  assert.strictEqual(Ny.sessionState(now), "open");
});

t("Friday after 9:30 rolls to Monday", () => {
  // Friday 2026-12-18 15:00 UTC = 10:00 EST
  const now = nyDate("2026-12-18T15:00:00Z");
  const target = new Date(Ny.nextBellUtc(now));
  const parts = Ny.nyParts(target);
  assert.strictEqual(parts.weekday, "Mon");
  assert.strictEqual(parts.hour, "09");
  assert.strictEqual(parts.minute, "30");
  assert.strictEqual(Ny.sessionState(now), "session");
});

t("Saturday is weekend and rolls to Monday 9:30", () => {
  const now = nyDate("2026-12-19T17:00:00Z");
  assert.strictEqual(Ny.sessionState(now), "weekend");
  const parts = Ny.nyParts(new Date(Ny.nextBellUtc(now)));
  assert.strictEqual(parts.weekday, "Mon");
  assert.strictEqual(Ny.sessionLabel(now, "es").label, "Fin de semana");
  assert.strictEqual(Ny.sessionLabel(now, "en").label, "Weekend");
});

t("DST spring-forward Monday still opens at 9:30 New York", () => {
  // 2026-03-09 is the Monday after US DST starts on 2026-03-08. 9:30 EDT = 13:30 UTC
  const now = nyDate("2026-03-09T13:00:00Z");
  const clock = Ny.countdownHms(now);
  assert.strictEqual(Ny.sessionState(now), "pre");
  assert.strictEqual(clock.stamp, "00:30:00");
  const parts = Ny.nyParts(new Date(Ny.nextBellUtc(now)));
  assert.strictEqual(parts.hour, "09");
  assert.strictEqual(parts.minute, "30");
});

t("Spanish session labels stay Spanish", () => {
  assert.strictEqual(Ny.LABELS.es.pre, "Pre-mercado");
  assert.strictEqual(Ny.LABELS.es.open, "Apertura NY Activa");
  assert.strictEqual(Ny.LABELS.es.session, "Sesión NY");
  assert.strictEqual(Ny.LABELS.es.weekend, "Fin de semana");
});

console.log(pass + " tests passed" + (process.exitCode ? " (with failures)" : ""));
