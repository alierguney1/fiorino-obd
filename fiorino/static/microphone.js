"use strict";

// macOS exposes Continuity microphones as ordinary audio inputs. Never send a
// personal device name or deviceId to the server. Preview audio is not recorded.
class Microphone {
  constructor(onChange, onLoss) {
    this.available = !!(
      window.isSecureContext && navigator.mediaDevices?.getUserMedia &&
      navigator.mediaDevices.enumerateDevices && window.MediaRecorder
    );
    this.onChange = onChange;
    this.onLoss = onLoss;
    this.input = document.getElementById("micInput");
    this.level = document.getElementById("micLevel");
    this.status = document.getElementById("micStatus");
    this.input.onchange = () => this.prepare(false);
    document.getElementById("micRefresh").onclick = () => this.prepare(true);
    window.addEventListener("pagehide", () => this.close());
  }

  get ready() {
    return this.track?.readyState === "live" && !this.track.muted &&
      this.track.enabled && this.input.value === this.deviceId;
  }

  message(text, error = false) {
    this.status.textContent = text;
    this.status.classList.toggle("error", error);
  }

  close() {
    clearInterval(this.timer);
    this.level.value = 0;
    this.context?.close().catch(() => {});
    this.context = null;
    this.stream?.getTracks().forEach((track) => track.stop());
    this.track = this.stream = null;
  }

  async list() {
    // Most browsers hide labels until permission has been granted.
    const permission = await navigator.mediaDevices.getUserMedia({ audio: true });
    try {
      const devices = await navigator.mediaDevices.enumerateDevices();
      const inputs = devices.filter((d) =>
        d.kind === "audioinput" && d.deviceId &&
        !["default", "communications"].includes(d.deviceId),
      );
      const phones = inputs.filter((d) => /iphone/i.test(d.label));
      const previous = this.input.value;
      this.input.replaceChildren(
        new Option("Mikrofon seçin", ""),
        ...inputs.map((d, i) => new Option(d.label || "Giriş " + (i + 1), d.deviceId)),
      );
      if (inputs.some((d) => d.deviceId === previous)) this.input.value = previous;
      else if (phones.length === 1) this.input.value = phones[0].deviceId;
    } finally {
      permission.getTracks().forEach((track) => track.stop());
    }
  }

  async prepare(refresh) {
    if (this.loading) return;
    this.loading = true;
    this.close();
    this.onChange();
    this.message("Mikrofon kontrol ediliyor…");
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) {
        this.context = new AC();
        this.context.resume().catch(() => {});
      }
      if (refresh) await this.list();
      const id = this.input.value;
      if (!id) {
        this.close();
        this.message("Kullanacağınız mikrofonu seçin. iPhone yoksa bağlantıyı kontrol edin.");
        return;
      }
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          deviceId: { exact: id },
          echoCancellation: false,
          noiseSuppression: false,
          autoGainControl: false,
        },
      });
      this.track = this.stream.getAudioTracks()[0];
      const actual = this.track?.getSettings().deviceId;
      if (!this.track || (actual && actual !== id)) throw Error("device");
      this.deviceId = id;
      this.label = this.track.label || this.input.selectedOptions[0].text;
      const track = this.track;
      track.onended = () => {
        if (track !== this.track) return;
        this.close();
        this.message("Mikrofon bağlantısı kesildi. Listeyi yenileyin.", true);
        this.onLoss();
        this.onChange();
      };
      track.onmute = () => {
        if (track !== this.track) return;
        this.message("Mikrofon sessizde. Girişi kontrol edin.", true);
        this.onLoss();
        this.onChange();
      };
      track.onunmute = () => {
        if (track !== this.track) return;
        this.preview();
        this.onChange();
      };
      this.preview();
      if (this.context) this.meter();
    } catch (err) {
      this.close();
      this.message(err.name === "NotAllowedError"
        ? "Mac’te tarayıcıya mikrofon izni verip listeyi yenileyin."
        : "Seçilen mikrofon açılamadı. Girişi kontrol edip listeyi yenileyin.", true);
    } finally {
      this.loading = false;
      this.onChange();
    }
  }

  preview() {
    this.message(this.ready
      ? "Dinleme açık · " + this.label + ". Seviye çubuğunu kontrol edin. Kayıt testle başlar."
      : "Mikrofondan ses bekleniyor…");
  }

  meter() {
    const analyser = this.context.createAnalyser();
    analyser.fftSize = 1024;
    this.context.createMediaStreamSource(this.stream).connect(analyser);
    const samples = new Float32Array(analyser.fftSize);
    this.timer = setInterval(() => {
      analyser.getFloatTimeDomainData(samples);
      let peak = 0;
      for (const x of samples) peak = Math.max(peak, Math.abs(x));
      this.level.value = Math.max(0, 1 + Math.log10(peak || 1e-6) / 3);
    }, 80);
  }
}
