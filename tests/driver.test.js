"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const { driverCue } = require("../obdlogger/static/driver.js");

const phases = [
  [0, "idle_baseline"],
  [15, "hold_1800_2000"],
  [25, "decel_dip_1"],
  [33, "snap_3000"],
  [38, "decel_dip_2"],
  [50, "idle_final"],
];

function at(elapsed, rpm = 805, extras = {}) {
  return driverCue(
    {
      elapsed,
      phase: phases.filter(([s]) => elapsed >= s * 1000).at(-1)[1],
      clock: 55000,
      last_rpm_ms: 54950,
      latest: { rpm: { value: rpm } },
      ...extras,
    },
    phases,
    60000,
  );
}

test("each countdown ends at the next recorder boundary", () => {
  for (const [time, seconds, instruction] of [
    [0, 15, "Gaza basmayın"],
    [14999, 1, "Gaza basmayın"],
    [15000, 10, "Gaz verin"],
    [24999, 1, "Gaz verin"],
    [25000, 8, "Gazı bırakın"],
    [33000, 5, "Gaz verin"],
    [38000, 12, "Gazı bırakın"],
    [50000, 10, "Gaza basmayın"],
    [59999, 1, "Gaza basmayın"],
  ]) {
    assert.equal(at(time).instruction, instruction);
    assert.equal(at(time).seconds, seconds);
  }
  assert.ok(at(60000).waiting);
  assert.ok(at(null).waiting);
});

test("live RPM changes the cue only inside the two target ranges", () => {
  for (const [time, low, high] of [[15000, 1800, 2000], [33000, 2800, 3000]]) {
    assert.equal(at(time, low - 1).instruction, "Gaz verin");
    assert.equal(at(time, low).instruction, "Sabit tutun");
    assert.equal(at(time, high).instruction, "Sabit tutun");
    assert.equal(at(time, high + 1).instruction, "Gazı azaltın");
  }
  assert.equal(at(25000, 1900).instruction, "Gazı bırakın");
  assert.equal(at(38000, 3000).instruction, "Gazı bırakın");
});

test("no throttle cue on missing RPM, stale data, unknown phase or cancellation", () => {
  assert.ok(at(15000, null).stop);
  assert.ok(at(15000, 0).stop);
  for (const extras of [
    { last_rpm_ms: 52999 }, { last_rpm_ms: null }, { phase: "unknown" },
    { stopping: true }, { aborting: true },
  ]) {
    assert.ok(at(33000, 805, extras).stop);
  }
});
