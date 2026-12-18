"use strict";

const SYSTEM_INPUT = "@system";
const isPhone = (device) => /[iİı]phone/i.test(device?.label || "");
const stopTracks = (stream) => stream?.getTracks().forEach((track) => track.stop());

function micProblem(err) {
  switch (err.name) {
    case "NotAllowedError":
    case "SecurityError":
      return "Mikrofon izni yok. Tarayıcının bu siteye ve Mac’in tarayıcıya verdiği mikrofon iznini kontrol edin.";
    case "NotFoundError":
    case "OverconstrainedError":
      return "Bu giriş artık kullanılamıyor. iPhone’u kilitleyip Mac’in yanında sabit tutun ve tekrar arayın.";
    case "NotReadableError":
    case "AbortError":
      return "Mikrofon açılamadı. Görüşmeleri ve mikrofonu kullanan uygulamaları kapatıp tekrar deneyin.";
    default:
      return "Ses girişi açılamadı. Mac’te Ses → Giriş’i kontrol edip tekrar deneyin.";
  }
}

function recorderFor(stream) {
  const type = ["audio/mp4", "audio/webm;codecs=opus", "audio/webm"].find((t) =>
    MediaRecorder.isTypeSupported?.(t),
  );
  return new MediaRecorder(stream, type ? { mimeType: type } : {});
}

// An open, verified stream stays open from preview through the actual test.
// Ignore results of permission prompts resolved after choosing another mode.
class Microphone {
  constructor(onChange, onLoss) {
    this.available = !!(
      window.isSecureContext &&
      navigator.mediaDevices?.getUserMedia &&
      window.MediaRecorder
    );
    this.onChange = onChange;
    this.onLoss = onLoss;
    this.mode = "iphone";
    this.generation = 0;
    this.input = $("micInput");
    this.input.onchange = () => this.prepare(this.input.value);
    $("micRefresh").onclick = () => this.prepare();
    $("systemInput").onclick = () => this.prepare(SYSTEM_INPUT);
    $("tryMic").onclick = () => this.sample();
    $("releaseMic").onclick = () => {
      this.close();
      this.message("Mikrofon kapalı. Tekrar arayabilir veya başka bir yöntem seçebilirsiniz.");
      this.onChange();
    };
    navigator.mediaDevices?.addEventListener?.("devicechange", () => this.discover());
    window.addEventListener("focus", () => this.discover());
    window.addEventListener("pagehide", () => this.close());
  }

  get ready() {
    return (
      this.track?.readyState === "live" &&
      !this.track.muted &&
      this.track.enabled &&
      this.input.value === this.deviceId
    );
  }

  message(text, error = false) {
    $("micStatus").textContent = text;
    $("micStatus").classList.toggle("error", error);
  }

  clearSample() {
    clearTimeout(this.sampleTimer);
    const sample = this.sampling;
    this.sampling = null;
    if (sample?.state === "recording") sample.stop();
    const player = $("playSample");
    if (this.sampleURL) {
      player.pause();
      player.removeAttribute("src");
      URL.revokeObjectURL(this.sampleURL);
      this.sampleURL = null;
    }
    player.hidden = true;
    $("sampleStatus").textContent = "";
  }

  close() {
    this.generation++;
    this.loading = this.watching = false;
    clearInterval(this.searchTimer);
    clearInterval(this.meterTimer);
    this.clearSample();
    this.context?.close().catch(() => {});
    this.context = null;
    const stream = this.stream;
    this.track = this.stream = null;
    stopTracks(stream);
    $("micLevel").value = 0;
    $("levelText").textContent = "Ses seviyesi";
    $("micLevel").hidden = false;
  }

  async inputs() {
    // Some browsers expose only the current track. Its label is still useful.
    const devices = await navigator.mediaDevices.enumerateDevices?.().catch(() => []);
    return (devices || []).filter(
      (d) => d.kind === "audioinput" && d.deviceId && d.deviceId !== "communications",
    );
  }

  fill(inputs, selected = "") {
    const system = inputs.find((d) => d.deviceId === "default");
    const label = selected === SYSTEM_INPUT ? this.label : system?.label;
    const devices = inputs.filter(
      (d) => d.deviceId !== "default" && (this.mode !== "iphone" || isPhone(d)),
    );
    this.input.replaceChildren(
      new Option("Giriş seçin", ""),
      ...devices.map((d, i) => new Option(d.label || "Mikrofon " + (i + 1), d.deviceId)),
      new Option("Mac’te seçili giriş" + (label ? " · " + label : ""), SYSTEM_INPUT),
    );
    if (selected && ![...this.input.options].some((o) => o.value === selected))
      this.input.add(new Option(this.label, selected));
    this.input.value = selected;
  }

  // Only scan labels automatically after the user explicitly asked for iPhone.
  // Do not switch or reopen a live, stopped, denied or interrupted microphone.
  async discover() {
    if (!this.watching || this.loading || this.track || document.hidden) return;
    const generation = this.generation;
    const devices = await this.inputs();
    if (generation !== this.generation || !this.watching) return;
    const phones = devices.filter((d) => d.deviceId !== "default" && isPhone(d));
    if (phones.length === 1) return this.prepare(phones[0].deviceId);
    if (phones.length > 1) {
      this.watching = false;
      clearInterval(this.searchTimer);
      this.fill(devices);
      this.message("Birden fazla iPhone bulundu. Listeden seçin.");
      this.onChange();
    } else if (devices.some(isPhone)) return this.prepare(SYSTEM_INPUT);
  }

  watch() {
    this.watching = true;
    this.message(
      "Tarayıcı iPhone’u henüz görmüyor. Telefonu kilitleyip yakında tutun. 30 saniye boyunca tekrar arayacağım.",
    );
    let tries = 0;
    this.searchTimer = setInterval(() => {
      if (++tries >= 15) {
        clearInterval(this.searchTimer);
        this.watching = false;
        this.message(
          "iPhone bulunamadı. Mac’te Sistem Ayarları → Ses → Giriş’i kontrol edin. Gelince Tekrar ara’ya basın.",
          true,
        );
        $("micHelp").open = true;
        this.onChange();
      } else this.discover();
    }, 2000);
  }

  async prepare(requested = "") {
    if (!this.available || this.loading || this.sampling) return;
    this.close();
    const generation = this.generation;
    const phone = this.mode === "iphone";
    this.attempted = this.loading = true;
    this.message("Tarayıcı sorarsa mikrofon izni verin. Giriş kontrol ediliyor…");
    this.onChange();
    let stream;
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) {
        try {
          this.context = new AC();
          this.context.resume().catch(() => {});
        } catch {
          this.context = null;
        }
      }
      let devices = await this.inputs();
      if (this.generation !== generation) return;
      const matched = devices.filter((d) => isPhone(d) && d.deviceId !== "default");
      // Prefer an already visible physical iPhone. Request the current input
      // once to reveal redacted labels if permission has not been granted yet.
      let id = requested || (phone && matched.length === 1 ? matched[0].deviceId : SYSTEM_INPUT);
      const open = (device) =>
        navigator.mediaDevices.getUserMedia({
          audio: {
            ...(device !== SYSTEM_INPUT && { deviceId: { exact: device } }),
            echoCancellation: false,
            noiseSuppression: false,
            autoGainControl: false,
          },
        });
      stream = await open(id);
      if (this.generation !== generation) return;
      devices = await this.inputs();
      if (this.generation !== generation) return;
      this.fill(devices);
      let track = stream.getAudioTracks()[0];
      const phones = devices.filter((d) => isPhone(d) && d.deviceId !== "default");
      if (
        !requested &&
        phone &&
        id === SYSTEM_INPUT &&
        !isPhone(track) &&
        phones.length === 1 &&
        track?.getSettings?.().deviceId !== phones[0].deviceId
      ) {
        stopTracks(stream);
        id = phones[0].deviceId;
        stream = await open(id);
        if (this.generation !== generation) return;
        track = stream.getAudioTracks()[0];
      }
      const actual = track?.getSettings?.().deviceId;
      if (!track || (id !== SYSTEM_INPUT && actual && actual !== id)) {
        this.message(
          "Tarayıcı farklı bir giriş açtı. Kayıt başlamadı. Mac’te doğru girişi seçip tekrar deneyin.",
          true,
        );
        return;
      }
      const knownPhone = phones.some((d) => d.deviceId === actual);
      if (phone && !isPhone(track) && !knownPhone) {
        if (!requested && !phones.length) this.watch();
        else if (!requested && phones.length > 1)
          this.message("Birden fazla iPhone bulundu. Listeden kullanacağınız telefonu seçin.");
        else {
          this.message(
            "Açılan giriş " +
              (track.label || "isimsiz mikrofon") +
              ". iPhone doğrulanamadı. Mac’te iPhone’u seçin veya Mac / diğer ile girişi kendiniz deneyin.",
            true,
          );
          $("micHelp").open = true;
        }
        return;
      }
      this.label =
        track.label || devices.find((d) => d.deviceId === actual)?.label || "Seçili mikrofon";
      this.deviceId = id;
      this.fill(devices, id);
      this.track = track;
      this.stream = stream;
      stream = null;
      $("micHelp").open = false;
      track.onended = () => {
        if (track !== this.track) return;
        this.close();
        this.message("Mikrofon bağlantısı kesildi. Tekrar arayın.", true);
        this.onLoss();
        this.onChange();
      };
      track.onmute = () => {
        if (track !== this.track) return;
        this.message(
          "Mikrofon duraklatıldı. Telefonun kilidini ve açık görüşmeleri kontrol edin.",
          true,
        );
        this.onLoss();
        this.onChange();
      };
      track.onunmute = () => {
        if (track !== this.track) return;
        this.preview();
        this.onChange();
      };
      this.preview();
      if (!this.context) {
        $("micLevel").hidden = true;
        $("levelText").textContent = "Deneme kaydını dinleyin.";
      } else {
        try {
          this.meter();
        } catch {
          $("levelText").textContent = "Seviye okunamadı. Deneme kaydını dinleyin.";
        }
      }
    } catch (err) {
      if (this.generation !== generation) return;
      this.message(micProblem(err), true);
      $("micHelp").open = true;
    } finally {
      stopTracks(stream);
      if (this.generation === generation) {
        if (!this.track) {
          this.context?.close().catch(() => {});
          this.context = null;
        }
        this.loading = false;
        this.onChange();
      }
    }
  }

  preview() {
    this.message(this.ready ? "Bağlı · " + this.label : "Ses girişi bekleniyor…");
  }

  meter() {
    const analyser = this.context.createAnalyser();
    analyser.fftSize = 1024;
    this.context.createMediaStreamSource(this.stream).connect(analyser);
    const samples = new Float32Array(analyser.fftSize);
    let silent = 0;
    this.meterTimer = setInterval(() => {
      analyser.getFloatTimeDomainData(samples);
      let peak = 0;
      for (const x of samples) peak = Math.max(peak, Math.abs(x));
      $("micLevel").value = Math.max(0, 1 + Math.log10(peak || 1e-6) / 3);
      silent = peak > 0.0001 ? 0 : silent + 1;
      const label = silent > 36 ? "Ses algılanmadı" : "Ses seviyesi";
      if ($("levelText").textContent !== label) $("levelText").textContent = label;
    }, 80);
  }

  sample() {
    if (!this.ready || this.sampling) return;
    this.clearSample();
    const status = $("sampleStatus");
    try {
      const sample = recorderFor(this.stream);
      const chunks = [];
      sample.ondataavailable = (e) => e.data.size && chunks.push(e.data);
      sample.onstop = () => {
        if (sample !== this.sampling) return;
        this.sampling = null;
        const blob = new Blob(chunks, { type: sample.mimeType || chunks[0]?.type });
        if (blob.size) {
          this.sampleURL = URL.createObjectURL(blob);
          $("playSample").src = this.sampleURL;
          $("playSample").hidden = false;
          status.textContent = "Oynat’a basıp doğru mikrofondan ses geldiğini kontrol edin.";
        } else status.textContent = "Ses alınamadı. Girişi kontrol edip tekrar deneyin.";
        this.onChange();
      };
      sample.start();
      this.sampling = sample;
      status.textContent = "Şimdi konuşun. 3 saniye kaydediliyor…";
      this.sampleTimer = setTimeout(() => {
        if (sample.state === "recording") sample.stop();
      }, 3000);
      this.onChange();
    } catch {
      status.textContent = "Deneme kaydı açılamadı. Mikrofonu yeniden seçin.";
    }
  }
}
