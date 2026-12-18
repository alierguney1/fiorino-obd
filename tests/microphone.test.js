"use strict";

const assert = require("node:assert/strict");
const test = require("node:test");
const { readFileSync } = require("node:fs");
const vm = require("node:vm");
const source = readFileSync(require.resolve("../fiorino/static/microphone.js"), "utf8");

function setup({ phone = true, deny = false, wrongInput = false } = {}) {
  const streams = [];
  const input = {
    value: "",
    replaceChildren(...options) {
      this.value = options[0].value;
    },
  };
  const controls = {
    micInput: input,
    micRefresh: {},
    micLevel: {},
    micStatus: { classList: { toggle() {} } },
  };
  const mediaDevices = {
    async enumerateDevices() {
      return [
        { kind: "audioinput", deviceId: "default", label: "Default iPhone" },
        { kind: "audioinput", deviceId: "mac", label: "MacBook" },
        ...(phone ? [{ kind: "audioinput", deviceId: "phone", label: "iPhone" }] : []),
      ];
    },
    async getUserMedia({ audio }) {
      if (deny) throw new DOMException("Denied", "NotAllowedError");
      const id = audio.deviceId?.exact || "mac";
      const track = {
        label: id, readyState: "live", enabled: true,
        getSettings: () => ({ deviceId: wrongInput ? "mac" : id }),
        stop() { this.readyState = "ended"; },
      };
      streams.push(track);
      return { getAudioTracks: () => [track], getTracks: () => [track] };
    },
  };
  const Microphone = vm.runInNewContext(source + "\nMicrophone", {
    clearInterval,
    navigator: { mediaDevices },
    document: { getElementById: (id) => controls[id] },
    window: { isSecureContext: true, MediaRecorder: {}, addEventListener() {} },
    Option: class { constructor(text, value) { this.value = value; } },
  });
  const losses = [];
  const mic = new Microphone(() => {}, () => losses.push("lost"));
  return { mic, streams, losses };
}

test("preview selects the specific iPhone and releases all tracks on loss", async () => {
  const { mic, streams, losses } = setup();
  await mic.prepare(true);
  assert.ok(mic.ready);
  assert.equal(mic.deviceId, "phone");
  assert.equal(streams[0].readyState, "ended");
  assert.equal(streams[1].label, "phone");
  streams[1].onended();
  assert.ok(!mic.ready);
  assert.deepEqual(losses, ["lost"]);
  assert.ok(streams.every((t) => t.readyState === "ended"));
});

test("no fallback to the Mac on denial, missing phone or wrong input", async () => {
  for (const opts of [{ deny: true }, { phone: false }, { wrongInput: true }]) {
    const { mic, streams } = setup(opts);
    await mic.prepare(true);
    assert.ok(!mic.ready);
    assert.ok(streams.every((t) => t.readyState === "ended"));
  }
});

test("another input can be selected explicitly and mute is reported", async () => {
  const { mic, streams, losses } = setup({ phone: false });
  await mic.prepare(true);
  mic.input.value = "mac";
  await mic.prepare(false);
  assert.ok(mic.ready);
  const track = streams.at(-1);
  track.muted = true;
  track.onmute();
  assert.ok(!mic.ready);
  assert.deepEqual(losses, ["lost"]);
  mic.close();
  assert.equal(track.readyState, "ended");
});
