"use strict";

// Phase boundaries come from the recorder. Never advance a pedal instruction
// using a browser timer, even when a WebSocket packet is late.
const steps = {
  idle_baseline: ["Gaza basmayın", "Rölanti ölçülüyor", "Rölanti"],
  hold_1800_2000: ["Gaz verin", "1.800–2.000 d/dk", "1.800–2.000 d/dk", 1800, 2000],
  decel_dip_1: ["Gazı bırakın", "Ayağınızı gazdan tamamen çekin", "Gazı bırakma"],
  snap_3000: ["Gaz verin", "2.800–3.000 d/dk", "2.800–3.000 d/dk", 2800, 3000],
  decel_dip_2: ["Gazı bırakın", "Ayağınızı gazdan tamamen çekin", "Gazı bırakma"],
  idle_final: ["Gaza basmayın", "Son rölanti ölçümü", "Son rölanti"],
};

function driverCue(d, phases, durationMs) {
  const index = phases.findIndex((p) => p[1] === d.phase);
  if (d.stopping || d.aborting) return { stop: "Test durduruluyor." };
  if (d.elapsed == null) return { waiting: "Rölanti kontrol ediliyor…" };
  if (d.elapsed >= durationMs) return { waiting: "Ölçüm tamamlanıyor…" };
  if (index < 0 || !steps[d.phase]) return { stop: "Test adımı doğrulanamadı." };
  if (d.last_rpm_ms == null || d.clock - d.last_rpm_ms > 2000)
    return { stop: "Devir ölçümü kesildi." };

  const next = phases[index + 1];
  const until = next ? next[0] * 1000 : durationMs;
  const rpm = d.latest.rpm.value;
  const [title, target, , low, high] = steps[d.phase];
  const release = d.phase.startsWith("decel");
  let instruction = title;
  let tone = release ? "release" : "idle";
  if (low) {
    if (!Number.isFinite(rpm) || rpm <= 0) return { stop: "Motor devri doğrulanamadı." };
    if (rpm > high) {
      instruction = "Gazı azaltın";
      tone = "release";
    } else if (rpm >= low) {
      instruction = "Sabit tutun";
    } else {
      tone = "power";
    }
  }
  return {
    instruction, tone, target, rpm, index,
    seconds: Math.ceil((until - d.elapsed) / 1000),
    next: next ? steps[next[1]]?.[2] : "Test sonu",
    speech: low && rpm > high ? instruction : phases[index][2],
  };
}

class Driver {
  constructor(cancel, speak) {
    this.dialog = $("driver");
    this.speak = speak;
    this.cancel = cancel;
    this.active = false;
    const stop = () => {
      if (this.active && this.reason) this.cancel();
      else if (this.active) this.halt("Test durduruluyor.");
      else this.dialog.close();
    };
    $("driverStop").onclick = stop;
    this.dialog.oncancel = (event) => {
      event.preventDefault();
      stop();
    };
  }

  sound(message, recording = false) {
    write("driverAudio", message);
    $("driverAudio").classList.toggle("recording", recording);
  }

  basic(title, detail, tone = "release") {
    this.dialog.dataset.tone = tone;
    write("instruction", title);
    write("target", detail);
    $("stepTime").hidden = true;
    write("upcoming", "");
    write("driverRpm", "—");
  }

  halt(reason, request = true) {
    if (!this.active || this.reason) return;
    this.reason = reason;
    this.basic("Gazı bırakın", reason);
    write("stepNumber", "Test kesildi");
    window.speechSynthesis?.cancel();
    this.speak("Gazı bırakın.");
    if (request) this.cancel();
  }

  finish(d) {
    if (!this.active) return;
    this.active = false;
    this.requireMic = false;
    clearTimeout(this.watchdog);
    const completed = !this.reason && this.started && d.test_status === "complete";
    const error = this.reason === "Test durduruluyor." ? "" : this.reason;
    write("stepNumber", completed ? "Güdümlü test · 60 sn" : "Güdümlü test");
    if (completed) {
      $("testProgress").value = $("testProgress").max;
      this.basic("Test tamamlandı", "Ayağınızı gazdan çekili tutun.", "idle");
    } else {
      this.basic("Gazı bırakın", error || d.error ||
        (this.started ? "Test durduruldu." : "Test başlatılamadı."));
    }
    if (!this.reason) this.speak("Gazı bırakın. Test sona erdi.");
    write("driverNote", "Sonuçlar ve ses kaydının durumu Mac panelinde.");
    write("driverStop", "Panele dön");
  }

  update(d, phases, durationMs, clip) {
    if (d.state !== "guided") {
      this.finish(d);
      return;
    }
    if (!this.active) {
      this.active = true;
      this.reason = this.lastPhase = "";
      this.started = false;
      if (!this.dialog.open) this.dialog.showModal();
      $("testProgress").max = durationMs;
      write("driverStop", "Testi durdur · Esc");
      write("driverNote", "Anormal ses veya ikazda gazı bırakın.");
      this.sound(clip ? "Kayıtta · " + clip.label : "Ses kaydı kapalı", !!clip);
    }
    if (this.reason) return;
    if (this.requireMic && (!clip || clip.interrupted || clip.stopping)) {
      this.halt("Mikrofon bağlantısı kesildi.");
      return;
    }
    clearTimeout(this.watchdog);
    this.watchdog = setTimeout(() => this.halt("Veri akışı durdu."), 1500);
    const cue = driverCue(d, phases, durationMs);
    $("testProgress").value = d.elapsed || 0;
    if (cue.stop) {
      this.halt(cue.stop, !d.aborting && !d.stopping);
      return;
    }
    if (cue.waiting) {
      write("stepNumber", "Güdümlü test");
      this.basic("Gaza basmayın", cue.waiting, "idle");
      return;
    }
    this.started = true;
    this.dialog.dataset.tone = cue.tone;
    write("stepNumber", "Adım " + (cue.index + 1) + " / " + phases.length);
    write("instruction", cue.instruction);
    write("target", cue.target);
    write("driverRpm", cue.rpm == null ? "—" : tr(cue.rpm, 0));
    $("stepTime").hidden = false;
    write("countdown", cue.seconds);
    write("upcoming", "Sırada · " + cue.next);
    if (this.lastPhase !== d.phase) {
      this.speak(cue.speech);
      this.lastPhase = d.phase;
    }
  }
}

if (typeof module !== "undefined") module.exports = { driverCue };
