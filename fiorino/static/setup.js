"use strict";

// Keep the four setup steps independent: sound can be tried before OBD,
// telemetry can be collected without audio, and files remain after disconnect.
class Setup {
  constructor(mic, local) {
    this.mic = mic;
    this.local = local;
    this.step = local ? "sound" : "vehicle";
    this.source = local ? "iphone" : "none";
    $("networkHint").hidden = local;
    $("livePanel").open = !local;
    $("steps").querySelector('[data-step="sound"]').hidden = !local;
    for (const el of document.querySelectorAll("[data-goto],[data-step]")) {
      if (!local && el.dataset.goto === "sound") el.hidden = true;
      el.onclick = () => this.go(el.dataset.goto || el.dataset.step);
    }
    for (const el of $("soundModes").children)
      el.onclick = () => this.source !== el.dataset.source && this.select(el.dataset.source);
    $("findMic").onclick = () => mic.prepare();
    const next = () => this.go(packet?.state === "live" ? "wizard" : "vehicle");
    $("soundNext").onclick = next;
    $("skipAudio").onclick = () => {
      this.select("none");
      next();
    };
    $("fixTest").onclick = () => this.go($("fixTest").dataset.target);
    $("toTest").onclick = () => this.go("wizard");
    $("driver").addEventListener("close", () => {
      this.go(packet?.test_status === "complete" && !driver.reason ? "delivery" : "wizard");
    });
    this.go(this.step, false);
  }

  get wantsMic() {
    return this.source === "iphone" || this.source === "other";
  }

  get audioLabel() {
    if (this.source === "file") return "Ses dosyası sonradan eklenecek";
    if (!this.wantsMic) return "Ses kaydı kapalı";
    if (this.mic.ready) return this.mic.label;
    return this.source === "iphone" ? "iPhone’u bağlayın" : "Mikrofon seçin";
  }

  go(step, focus = true) {
    if (step === "sound" && !this.local) return;
    if (step !== "sound") {
      this.mic.clearSample();
      if (this.mic.watching || this.mic.loading) {
        this.mic.close();
        this.mic.message("Arama durdu. Yeniden arayabilirsiniz.");
      }
    }
    this.step = step;
    for (const button of $("steps").children) {
      const current = step === button.dataset.step;
      $(button.dataset.step).hidden = !current;
      if (current) button.setAttribute("aria-current", "step");
      else button.removeAttribute("aria-current");
    }
    if (focus) {
      const heading = $(step).querySelector("h2");
      heading.focus({ preventScroll: true });
      if ($("steps").getBoundingClientRect().top < 0) $("steps").scrollIntoView({ block: "start" });
      controls();
    }
  }

  select(source) {
    this.mic.close();
    this.mic.mode = source;
    this.source = source;
    this.mic.attempted = false;
    this.mic.message("");
    this.mic.input.replaceChildren();
    $("micHelp").open = false;
    controls();
  }

  sound(locked, full, state) {
    const m = this.mic;
    const phone = this.source === "iphone";
    const using = this.wantsMic;
    const prepared = using && m.ready && !full;
    const wait = locked || !!m.sampling;
    for (const button of $("soundModes").children) {
      button.disabled = wait;
      const selected = String(button.dataset.source === this.source);
      if (button.getAttribute("aria-pressed") !== selected)
        button.setAttribute("aria-pressed", selected);
    }
    $("phonePrep").hidden = !phone || m.attempted;
    $("otherPrep").hidden = this.source !== "other" || m.attempted;
    $("filePrep").hidden = this.source !== "file";
    $("micHelp").hidden = !using;
    write(
      "helpTitle",
      phone ? "iPhone görünmüyor veya ses gelmiyor" : "Mikrofon görünmüyor veya ses gelmiyor",
    );
    $("micSetup").hidden = !using || (!m.attempted && m.available && !full);
    $("micPicker").hidden = !m.attempted || !m.input.options.length;
    $("micInput").disabled = $("micRefresh").disabled = wait || m.loading;
    $("micLimit").hidden = !full;
    $("systemInput").disabled = wait || m.loading || !m.available;
    $("findMic").hidden = !using || !m.available || !!m.track || !$("micPicker").hidden;
    $("findMic").disabled = wait || m.loading;
    write(
      "findMic",
      m.loading ? "Kontrol ediliyor…" : phone ? "iPhone’u bul" : "Mikrofonları göster",
    );
    if (!m.available && using)
      m.message(
        "Bu tarayıcı kayıt açamıyor. Mac’te Terminal’in verdiği 127.0.0.1 bağlantısını güncel Safari veya Chrome’da açın.",
        true,
      );
    $("listen").hidden = !m.track;
    $("tryMic").disabled = !m.ready || wait;
    $("releaseMic").disabled = locked;
    $("skipAudio").disabled = wait;
    $("soundNext").hidden = !prepared && this.source !== "file";
    $("noAudioPrep").hidden = this.source !== "none";
    $("soundNext").disabled = wait;
    write("soundNext", state === "live" ? "Test hazırlığına geç →" : "Araç bağlantısına geç →");
    write(
      "soundState",
      m.watching
        ? "iPhone aranıyor"
        : m.loading
          ? "Kontrol ediliyor"
          : prepared
            ? "Mikrofon bağlı"
            : this.source === "file"
              ? "Sonradan eklenecek"
              : this.source === "none"
                ? "Ses kaydı kapalı"
                : "Kaynak seçin",
    );
    $("inputBadge").hidden = !m.track;
    write("inputBadge", m.track ? (rec ? "Kayıt · " : "Mikrofon · ") + m.label : "");
  }

  update(d, locked, full) {
    const state = d?.state || "offline";
    const live = online && state === "live" && !d.stopping;
    const linked = online && state !== "offline";
    const rpm = linked ? d.latest.rpm.value : null;
    const speed = rpm == null ? "Devir bekleniyor" : tr(rpm, 0) + " d/dk";
    const ready = !this.wantsMic || (this.mic.ready && !full);
    const hasData = online && !!d?.meta.started_at;
    this.sound(locked, full, state);
    for (const button of $("steps").children) button.disabled = !!this.mic.sampling;
    $("adapterForm").hidden = $("vehicleIntro").hidden = linked;
    $("connectedInfo").hidden = !linked;
    $("toTest").hidden = !live;
    $("disconnect").hidden = !linked;
    $("disconnect").disabled = busy || !!rec || !!d?.stopping || state === "closing";
    $("sessionStats").hidden = !hasData;
    write("connectedLabel", live ? "Bağlantı kuruldu. Araç verileri kaydediliyor." : texts[state]);
    write(
      "connectedRpm",
      live
        ? "Motor devri · " + speed
        : state === "connecting"
          ? "Adaptör ve araçla iletişim kuruluyor. Lütfen bekleyin."
          : "",
    );
    write("liveValue", rpm == null ? "" : speed);
    write("readyCar", !online ? "Sunucuya ulaşılamıyor" : live ? speed : texts[state]);
    write("readyAudio", this.local ? this.audioLabel : "Mac’ten yönetilir");
    write("carState", live ? "Bağlı · " + speed : linked ? texts[state] : "Bağlı değil");
    write(
      "testState",
      state === "guided"
        ? "Sürüyor"
        : d?.test_status === "complete"
          ? "Tamamlandı"
          : d?.test_status === "cancelled"
            ? "Durduruldu"
            : "60 saniye",
    );
    write("fileState", hasData ? tr(d.audio) + " ses dosyası" : "Rapor ve kayıtlar");
    const running = state === "guided";
    const needsMic = this.local && !ready;
    const fix = needsMic ? "sound" : !linked ? "vehicle" : "";
    $("fixTest").hidden = !fix || !this.local || running || !!rec;
    $("fixTest").dataset.target = fix;
    write("fixTest", needsMic ? "Ses kaydını ayarla" : "Araca bağlan");
    write(
      "testHint",
      !this.local || running
        ? ""
        : rec
          ? "Ses dosyası hazırlanıyor…"
          : needsMic
            ? full
              ? "Ses kaydı sınırına ulaşıldı. Ses kaydını atlayabilir veya yeni oturum açabilirsiniz."
              : "Mikrofonu doğrulayın veya ses kaydı olmadan devam edin."
            : !linked
              ? "Önce adaptöre bağlanın."
              : !live
                ? "Devam eden işlemin bitmesini bekleyin."
                : this.source === "file"
                  ? "Başlatmadan önce iPhone’da Ses Kayıtları’nı açıp kaydı başlatın."
                  : this.wantsMic
                    ? "Testle birlikte motor sesi kaydı da başlayacak."
                    : "Yalnızca araç verileri kaydedilecek.",
    );
    if (!running && (!this.local || !ready || rec || this.mic.sampling)) $("test").disabled = true;
    $("finishNote").hidden = !live;
    write(
      "outcome",
      !online
        ? "Mac’te uygulama bağlantısını kontrol edin."
        : !hasData
          ? "Henüz kayıt yok. Önce araca bağlanın."
          : d.test_status === "complete"
            ? "Test tamamlandı. Son ölçümleri aşağıda inceleyebilirsiniz."
            : d.test_status === "cancelled"
              ? "Son test durduruldu. Toplanan verileri indirebilirsiniz."
              : "Oturumda " + tr(d.count) + " ölçüm var.",
    );
    write(
      "audioCount",
      rec
        ? "Ses hazırlanıyor. İndirmeden önce bekleyin."
        : d?.audio
          ? tr(d.audio) + " ses dosyası pakette."
          : this.source === "file"
            ? "iPhone’daki kaydı AirDrop ile Mac’e gönderip Ses dosyası ekle’ye basın."
            : "Henüz ses dosyası eklenmedi.",
    );
  }
}
