"use strict";

const assert = require("node:assert/strict");
const test = require("node:test");
const { readFileSync } = require("node:fs");
const vm = require("node:vm");
const source = readFileSync(require.resolve("../obdlogger/static/microphone.js"), "utf8");

function setup(options = {}) {
  const streams = [],
    losses = [],
    controls = {},
    events = {};
  const input = {
    value: "",
    options: [],
    add(option) {
      this.options.push(option);
    },
    replaceChildren(...items) {
      this.options = items;
      this.value = items[0]?.value || "";
    },
  };
  controls.micInput = input;
  const $ = (id) => (controls[id] ??= { classList: { toggle() {} } });
  const mac = { kind: "audioinput", deviceId: "mac", label: "MacBook" };
  const phone = { kind: "audioinput", deviceId: "phone", label: "Ali iPhone" };
  const mediaDevices = {
    addEventListener(name, callback) {
      events[name] = callback;
    },
    async enumerateDevices() {
      if (options.redacted && !streams.length) return [];
      if (options.onlyDefault) return [{ ...phone, deviceId: "default", label: "Default iPhone" }];
      return [mac, ...(options.absent ? [] : [phone])];
    },
    async getUserMedia({ audio }) {
      if (options.deny) throw new DOMException("Denied", "NotAllowedError");
      if (options.wait) await options.wait;
      const id = audio.deviceId?.exact || options.system || "mac";
      const device = id === "phone" && !options.wrong ? phone : mac;
      const track = {
        label: device.label,
        readyState: "live",
        enabled: true,
        getSettings: () => ({ deviceId: device.deviceId }),
        stop() {
          this.readyState = "ended";
        },
      };
      streams.push(track);
      return { getAudioTracks: () => [track], getTracks: () => [track] };
    },
  };
  class MediaRecorder {
    static isTypeSupported(mime) {
      return mime === "audio/mp4";
    }
    constructor(stream, config) {
      this.mimeType = config.mimeType;
    }
    start() {
      this.state = "recording";
    }
    stop() {
      this.state = "inactive";
      this.ondataavailable({ data: new Blob(["test"]) });
      this.onstop();
    }
  }
  controls.playSample = { pause() {}, removeAttribute() {} };
  const Microphone = vm.runInNewContext(source + "\nMicrophone", {
    $,
    clearTimeout,
    clearInterval,
    MediaRecorder,
    Blob,
    URL: {
      createObjectURL: () => "blob:preview",
      revokeObjectURL(url) {
        events.revoked = url;
      },
    },
    setTimeout(callback, delay) {
      events.finish = callback;
      events.delay = delay;
    },
    setInterval(callback) {
      events.timer = callback;
    },
    navigator: { mediaDevices },
    document: { hidden: false },
    window: { isSecureContext: true, MediaRecorder: {}, addEventListener() {} },
    Option: class {
      constructor(text, value) {
        this.value = value;
      }
    },
  });
  const mic = new Microphone(
    () => {},
    () => losses.push("lost"),
  );
  return { mic, streams, losses, controls, events };
}

test("open an already visible iPhone once, with no Mac probe", async () => {
  const { mic, streams, losses } = setup();
  await mic.prepare();
  assert.ok(mic.ready);
  assert.equal(mic.deviceId, "phone");
  assert.equal(streams.length, 1);
  assert.equal(streams[0].label, "Ali iPhone");
  streams[0].onended();
  assert.ok(!mic.ready);
  assert.deepEqual(losses, ["lost"]);
  assert.equal(streams[0].readyState, "ended");
});

test("keep an iPhone exposed only as the default, even with redacted labels", async () => {
  const { mic, streams } = setup({ onlyDefault: true, redacted: true, system: "phone" });
  await mic.prepare();
  assert.ok(mic.ready);
  assert.equal(mic.label, "Ali iPhone");
  assert.equal(streams.length, 1);
  assert.equal(streams[0].readyState, "live");
  mic.close();
});

test("if permission reveals a physical phone, release the Mac and switch once", async () => {
  const { mic, streams } = setup({ redacted: true });
  await mic.prepare();
  assert.ok(mic.ready);
  assert.equal(streams.length, 2);
  assert.equal(streams[0].readyState, "ended");
  assert.equal(streams[1].label, "Ali iPhone");
});

test("never accept an unverified default or a different physical device as iPhone", async () => {
  for (const opts of [{ wrong: true }, { absent: true }, { onlyDefault: true }]) {
    const { mic, streams } = setup(opts);
    await mic.prepare();
    assert.ok(!mic.ready);
    assert.ok(streams.every((t) => t.readyState === "ended"));
  }
});

test("permission denial is actionable and never retried automatically", async () => {
  const { mic, controls, events } = setup({ deny: true });
  await mic.prepare();
  assert.ok(!mic.ready);
  assert.match(controls.micStatus.textContent, /Mikrofon izni yok/);
  assert.ok(controls.micHelp.open);
  assert.equal(mic.watching, false);
  assert.equal(events.timer, undefined);
});

test("late arrival via devicechange binds once and cannot reopen a closed mic", async () => {
  const options = { absent: true };
  const { mic, streams, events } = setup(options);
  await mic.prepare();
  assert.ok(mic.watching);
  options.absent = false;
  await events.devicechange();
  assert.ok(mic.ready);
  assert.equal(mic.deviceId, "phone");
  await events.devicechange();
  assert.equal(streams.length, 2);
  mic.close();
  await events.devicechange();
  assert.equal(streams.length, 2);
  assert.ok(!mic.ready);
});

test("search times out without reopening any phone or computer microphone", async () => {
  const { mic, streams, events } = setup({ absent: true });
  await mic.prepare();
  for (let i = 0; i < 15; i++) events.timer();
  assert.equal(mic.watching, false);
  assert.equal(streams.length, 1);
  assert.equal(streams[0].readyState, "ended");
});

test("another input can be selected explicitly and mute is reported", async () => {
  const { mic, streams, losses } = setup({ absent: true });
  mic.mode = "other";
  await mic.prepare("mac");
  assert.ok(mic.ready);
  const track = streams.at(-1);
  track.muted = true;
  track.onmute();
  assert.ok(!mic.ready);
  assert.deepEqual(losses, ["lost"]);
  mic.close();
  assert.equal(track.readyState, "ended");
});

test("a late permission result cannot reactivate a cancelled preview", async () => {
  let resolve;
  const wait = new Promise((done) => {
    resolve = done;
  });
  const { mic, streams } = setup({ wait });
  const pending = mic.prepare();
  await new Promise(setImmediate);
  mic.close();
  resolve();
  await pending;
  assert.equal(streams.length, 1);
  assert.equal(streams[0].readyState, "ended");
  assert.ok(!mic.ready);
});

test("the three second sound check is local and is discarded before recording", async () => {
  const { mic, events, controls } = setup();
  await mic.prepare();
  mic.sample();
  assert.equal(events.delay, 3000);
  assert.ok(mic.sampling);
  events.finish();
  assert.ok(mic.ready);
  assert.equal(controls.playSample.src, "blob:preview");
  assert.equal(controls.playSample.hidden, false);
  mic.clearSample();
  assert.equal(events.revoked, "blob:preview");
  assert.ok(controls.playSample.hidden);
  assert.ok(mic.ready);
});
