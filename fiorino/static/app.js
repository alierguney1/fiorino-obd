"use strict";
const $ = (id) => document.getElementById(id);
const secret = location.hash.slice(1) || sessionStorage.getItem("fiorino");
if (location.hash) {
  sessionStorage.setItem("fiorino", secret);
  history.replaceState(null, "", location.pathname);
}
const sensors = [
  ["map_kpa", "MAP", "kPa"],
  ["maf_gps", "MAF", "g/s"],
  ["egr_cmd_pct", "EGR komutu", "%"],
  ["egr_err_pct", "EGR hatası", "%"],
  ["coolant_c", "Motor suyu", "°C"],
  ["volt", "Akü", "V"],
];
const groups = [
  [
    ["rpm", "Motor devri", "d/dk"],
    ["rail_bar", "Rail basıncı", "bar"],
  ],
  sensors.slice(0, 2),
  sensors.slice(2, 4),
];
const texts = {
  offline: "Bağlantı yok",
  live: "Kayıt açık",
  guided: "Test sürüyor",
  snapshot: "Taranıyor",
  connecting: "Bağlanıyor",
  closing: "Kaydediliyor",
};
const notes = {
  ble: "JFIND JF327’yi bulmak için tarayın. Mac’te Bluetooth izni verin.",
  serial:
    "Mac ile eşleşen adaptörü seçin. 38400 ve 115200 baud sırayla denenir.",
  wifi: "Mac’i adaptörün Wi-Fi ağına bağlayın. Tara düğmesi TCP bağlantısını kontrol eder.",
};
const guideIntro = $("guide").textContent,
  scanIntro = $("scanText").textContent;
let mode = "ble",
  group = 0,
  packet = null,
  points = [],
  phases = [],
  lastPhase = "",
  busy = false,
  online = false,
  ws,
  attempts = 0,
  zoom = false,
  packetAt = 0,
  rec = null;
const tr = (n, d = 2) =>
  n == null ? "null" : n.toLocaleString("tr-TR", { maximumFractionDigits: d });
const duration = (ms) =>
  [Math.floor(ms / 60000), Math.floor(ms / 1000) % 60]
    .map((n) => String(n).padStart(2, "0"))
    .join(":");
const write = (id, text) => {
  if ($(id).textContent !== String(text)) $(id).textContent = text;
};
function notice(s) {
  write("notice", s || "");
  $("notice").hidden = !s;
}
for (const [key, title, unit] of sensors) {
  const el = document.createElement("div");
  el.className = "sensor";
  el.innerHTML =
    "<span>" +
    title +
    '</span><b id="s-' +
    key +
    '">null</b><small>' +
    unit +
    "</small>";
  $("sensors").append(el);
}
async function api(path, data) {
  const r = await fetch("/api/" + path, {
    method: data ? "POST" : "GET",
    headers: { "X-Fiorino-Key": secret, "Content-Type": "application/json" },
    body: data ? JSON.stringify(data) : undefined,
  });
  if (!r.ok) {
    if (r.status === 403)
      throw Error(
        "Bağlantı anahtarı geçersiz. Terminaldeki yeni bağlantıyı açın.",
      );
    const e = await r.json();
    throw Error(
      typeof e.detail === "string" ? e.detail : "İstek kabul edilmedi.",
    );
  }
  return r;
}
function controls() {
  const state = packet?.state || "offline",
    free = online && !busy && state === "offline";
  for (const el of document.querySelectorAll("#modes button,#scan,#focus"))
    el.disabled = !free;
  $("device").disabled = !free || mode === "wifi";
  $("link").disabled =
    !online ||
    busy ||
    packet?.stopping ||
    state === "closing" ||
    (free && !$("device").value);
  $("link").classList.toggle("danger", state !== "offline");
  write(
    "link",
    packet?.stopping || state === "closing"
      ? "Durduruluyor…"
      : state === "offline"
        ? "Bağlan ve kaydet"
        : "Kaydı bitir ve ayır",
  );
  for (const [id, kind] of [
    ["test", "guided"],
    ["snapshot", "snapshot"],
  ]) {
    $(id).disabled =
      !online ||
      busy ||
      packet?.stopping ||
      !(state === "live" || state === kind);
    $(id).classList.toggle("danger", state === kind);
  }
  write("test", state === "guided" ? "Testi durdur" : "Güdümlü testi başlat");
  write(
    "snapshot",
    state === "snapshot" ? "Taramayı durdur" : "Derin taramayı başlat",
  );
  $("advanced").disabled = !online || state !== "live";
  $("bundle").disabled = $("more").disabled = $("aiExport").disabled = !online;
  $("attach").disabled =
    !online || busy || !packet?.meta.started_at || packet?.audio >= 6;
  $("record").disabled = !micReady || state === "guided";
}
function choose(m) {
  mode = m;
  for (const b of $("modes").children)
    b.classList.toggle("on", b.dataset.mode === mode);
  write(
    "deviceLabel",
    { wifi: "TCP adresi", ble: "Bluetooth LE cihazı", serial: "Seri port" }[
      mode
    ],
  );
  $("device").replaceChildren(
    mode === "wifi"
      ? new Option("192.168.0.10:35000", "wifi")
      : new Option("Cihaz seçin", ""),
  );
  write("deviceNote", notes[mode]);
  controls();
}
$("modes").onclick = (e) => {
  if (e.target.dataset.mode) choose(e.target.dataset.mode);
};
$("device").onchange = controls;
$("scan").onclick = async () => {
  busy = true;
  controls();
  notice("");
  write("scan", "…");
  write("deviceNote", "Mac üzerinden taranıyor…");
  try {
    const devices = await (await api("scan/" + mode, {})).json();
    if (mode !== "wifi") {
      $("device").replaceChildren(
        new Option("Cihaz seçin", ""),
        ...devices.map((d) => new Option(d.name, d.id)),
      );
      if ((devices.length === 1 && mode === "serial") || devices[0]?.likely)
        $("device").value = devices[0].id;
    }
    write(
      "deviceNote",
      devices.length
        ? mode === "wifi"
          ? "TCP portu açık."
          : devices.length +
            " cihaz bulundu. Bağlanmadan önce seçimi kontrol edin."
        : "Cihaz bulunamadı. " + notes[mode],
    );
  } catch (err) {
    write("deviceNote", err.message);
  } finally {
    busy = false;
    write("scan", "Tara");
    controls();
  }
};
async function send(action, body) {
  busy = true;
  controls();
  notice("");
  try {
    await api(action, body);
  } catch (err) {
    notice(err.message);
  } finally {
    busy = false;
    controls();
  }
}
const action = (kind, advanced = false) => send("action", { kind, advanced });
$("link").onclick = () =>
  packet.state === "offline"
    ? send("connect", {
        mode,
        device: $("device").value,
        focus: $("focus").checked,
      })
    : action("disconnect");
let audio = null;
function speak(text) {
  if (!$("voice").checked || !online) return;
  if (audio?.state === "running") {
    const o = audio.createOscillator(),
      g = audio.createGain();
    o.connect(g);
    g.connect(audio.destination);
    o.frequency.value = 740;
    g.gain.value = 0.08;
    g.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + 0.16);
    o.start();
    o.stop(audio.currentTime + 0.17);
  }
  if (window.speechSynthesis) {
    const message = new SpeechSynthesisUtterance(
      text.replace(/(\d)\.(\d{3})/g, "$1$2"),
    );
    message.lang = "tr-TR";
    speechSynthesis.cancel();
    speechSynthesis.speak(message);
  }
}
$("voice").onchange = () => {
  if (!$("voice").checked) window.speechSynthesis?.cancel();
};
const micReady = !!(
  window.isSecureContext &&
  navigator.mediaDevices?.getUserMedia &&
  window.MediaRecorder
);
const audioTypes = {
  m4a: "audio/mp4",
  mp4: "video/mp4",
  mov: "video/quicktime",
  mp3: "audio/mpeg",
  wav: "audio/wav",
  aac: "audio/aac",
  webm: "audio/webm",
  ogg: "audio/ogg",
};
if (!micReady) {
  $("record").disabled = true;
  write(
    "audioNote",
    "Bu tarayıcı mikrofonu açamıyor. iPhone HTTP bağlantısında bu normaldir. " +
      "Testten önce Ses Kayıtları uygulamasında kaydı başlatın. Bitince dosyayı " +
      "Dosyalar’a kaydedip Ses dosyası ekle ile yükleyin. Sesli yönergeler " +
      "kayıtta zaman işareti olarak duyulur.",
  );
}
const serverNow = () =>
  packet ? Math.round(packet.clock + performance.now() - packetAt) : null;
async function upload(body, type, query) {
  const r = await fetch("/api/audio?" + new URLSearchParams(query), {
    method: "POST",
    headers: { "X-Fiorino-Key": secret, "Content-Type": type },
    body,
  });
  if (!r.ok) {
    const e = await r.json().catch(() => ({}));
    throw Error(
      typeof e.detail === "string" ? e.detail : "Ses kaydı yüklenemedi.",
    );
  }
  return r.json();
}
async function startRecording() {
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: false,
        noiseSuppression: false,
        autoGainControl: false,
      },
    });
  } catch {
    notice("Mikrofon izni alınamadı. Test ses kaydı olmadan sürecek.");
    return;
  }
  const type = ["audio/webm;codecs=opus", "audio/mp4", "audio/webm"].find(
    (t) => MediaRecorder.isTypeSupported(t),
  );
  const media = new MediaRecorder(stream, type ? { mimeType: type } : {});
  const clip = { media, chunks: [], start: null, ran: false };
  media.ondataavailable = (e) => e.data.size && clip.chunks.push(e.data);
  media.onstop = async () => {
    stream.getTracks().forEach((t) => t.stop());
    if (rec === clip) rec = null;
    if (!clip.ran) return;
    const blob = new Blob(clip.chunks, { type: media.mimeType || type });
    try {
      const info = await upload(blob, blob.type, {
        source: "mic",
        ...(clip.start != null && { start_ms: clip.start }),
      });
      write("audioNote", info.file + " oturuma eklendi.");
    } catch (err) {
      notice(err.message);
    }
  };
  await new Promise((done) => {
    media.onstart = () => {
      clip.start = serverNow();
      done();
    };
    media.start(1000);
  });
  rec = clip;
  write("audioNote", "Motor sesi kaydediliyor…");
}
function stopRecording() {
  const clip = rec;
  if (!clip || clip.stopping) return;
  clip.stopping = true;
  setTimeout(() => clip.media.state !== "inactive" && clip.media.stop(), 1500);
}
$("attach").onclick = () => $("audioFile").click();
$("audioFile").onchange = async () => {
  const file = $("audioFile").files[0];
  $("audioFile").value = "";
  if (!file) return;
  const ext = file.name.split(".").pop().toLowerCase();
  busy = true;
  controls();
  write("audioNote", file.name + " devir verisiyle eşleştiriliyor…");
  let match = null;
  try {
    const series = await (await api("rpm")).json();
    match = align(await envelope(file), series);
  } catch {
    match = null;
  }
  write("audioNote", file.name + " yükleniyor…");
  try {
    const info = await upload(file, file.type || audioTypes[ext] || "", {
      source: "file",
      name: file.name,
      ...(match && { start_ms: match.start_ms, sync_r: match.r }),
    });
    write(
      "audioNote",
      file.name +
        " oturuma " +
        info.file +
        " olarak eklendi. " +
        (info.start_ms != null
          ? "Ses devir verisiyle otomatik hizalandı · r " + tr(info.sync.r, 2) + "."
          : "Otomatik hizalama yapılamadı. Sesli yönergeler zaman işareti olarak kullanılabilir."),
    );
  } catch (err) {
    write("audioNote", "");
    notice(err.message);
  } finally {
    busy = false;
    controls();
  }
};
$("aiExport").onclick = () => download("ai");
function run(kind) {
  if (packet.state === kind) {
    action("cancel");
    return;
  }
  const advanced = kind === "snapshot" && $("advanced").checked;
  write(
    "confirmTitle",
    kind === "guided"
      ? "60 saniyelik test"
      : advanced
        ? "Gelişmiş Marelli taraması"
        : "Salt okunur Marelli taraması",
  );
  const dialog = $("confirm");
  dialog.returnValue = "";
  $("warning").hidden = !advanced;
  dialog.onclose = async () => {
    if (dialog.returnValue !== "go") return;
    if (kind === "guided" && $("record").checked && micReady && !rec) {
      await startRecording();
      const clip = rec;
      // Release the microphone if the test never starts.
      setTimeout(() => clip && !clip.seen && clip === rec && stopRecording(), 8000);
    }
    if (kind === "guided" && $("voice").checked) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) {
        audio ??= new AC();
        audio.resume().catch(() => {});
      }
      speak("Test hazırlanıyor.");
    }
    $("advanced").checked = false;
    action(kind, advanced);
  };
  dialog.showModal();
}
$("test").onclick = () => run("guided");
$("snapshot").onclick = () => run("snapshot");
$("traces").onclick = (e) => {
  if (e.target.dataset.group == null) return;
  group = +e.target.dataset.group;
  for (const b of $("traces").children)
    b.classList.toggle("on", Number(b.dataset.group) === group);
  meters();
  draw();
};
$("range").onchange = () => draw();
$("zoom").onclick = () => {
  zoom = !zoom;
  write("zoom", zoom ? "Tüm devirler" : "Rölantiye odaklan");
  draw();
};
function menu(show) {
  $("formats").hidden = !show;
  $("more").setAttribute("aria-expanded", String(show));
}
$("more").onclick = () => menu($("formats").hidden);
document.addEventListener("click", (e) => {
  if (!e.target.closest(".exports")) menu(false);
});
async function download(ext) {
  menu(false);
  try {
    const blob = await (await api("export/" + ext)).blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download =
      ext === "ai" ? "fiorino_ai_paketi.zip" : "fiorino_obd_session." + ext;
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 60000);
  } catch (err) {
    notice(err.message);
  }
}
$("bundle").onclick = () => download("zip");
$("formats").onclick = (e) => {
  if (e.target.dataset.ext) download(e.target.dataset.ext);
};
function meters() {
  const latest = online ? packet?.latest : null;
  groups[group].forEach(([key, name, unit], i) => {
    const id = i ? "right" : "left";
    write(id + "Name", name);
    write(id + "Unit", unit);
    write(id + "Val", tr(latest?.[key]?.value));
  });
  for (const [key] of sensors) write("s-" + key, tr(latest?.[key]?.value));
  $("legend").hidden = group !== 0;
  write("railType", packet?.meta.rail_pid || "");
}
function draw() {
  const canvas = $("canvas");
  const w = canvas.clientWidth,
    h = canvas.clientHeight,
    ratio = window.devicePixelRatio || 1;
  if (!w || !h) return;
  const c = canvas.getContext("2d");
  const cw = Math.round(w * ratio),
    ch = Math.round(h * ratio);
  if (canvas.width !== cw || canvas.height !== ch) {
    canvas.width = cw;
    canvas.height = ch;
  }
  c.setTransform(ratio, 0, 0, ratio, 0, 0);
  c.clearRect(0, 0, w, h);
  const L = w < 400 ? 35 : 45,
    R = w - L,
    T = 15,
    B = h - 24;
  const end = packet?.clock || 0,
    span = +$("range").value * 1000;
  const X = (t) => L + ((t - end + span) / span) * (R - L);
  const series = groups[group].map(([k]) =>
    points.map((p) => p[k]).filter((v) => v && v[0] >= end - span),
  );
  const has = series.some((a) => a.some((v) => v[1] != null));
  $("empty").hidden = has;
  write(
    "empty",
    !online
      ? "Sunucuya bağlı değil"
      : packet?.state === "offline"
        ? "Adaptör bağlantısı bekleniyor"
        : packet?.state === "snapshot"
          ? "Derin tarama sürüyor"
          : "Bu kanalda geçerli ölçüm yok",
  );
  const lim = series.map((a, i) => {
    const v = a.map((t) => t[1]).filter((n) => n != null);
    if (!group && !i && zoom) return [680, 940];
    if (!group && !i) v.push(780, 805);
    if (!v.length) return [0, 1];
    const min = Math.min(...v),
      max = Math.max(...v),
      gap = Math.max((max - min) * 0.15, !group && !i ? 55 : 1);
    return [min < 0 ? min - gap : Math.max(0, min - gap), max + gap];
  });
  const Y = (n, i) => B - ((B - T) * (n - lim[i][0])) / (lim[i][1] - lim[i][0]);
  function line(x, y, a, b, color) {
    c.beginPath();
    c.strokeStyle = color;
    c.moveTo(x, y);
    c.lineTo(a, b);
    c.stroke();
  }
  c.lineWidth = 1;
  c.font = "10px ui-monospace,Menlo,monospace";
  c.fillStyle = "#9bacba";
  c.textBaseline = "middle";
  const steps = w < 420 ? 3 : 6;
  for (let i = 0; i <= steps; i++) {
    const x = L + (i * (R - L)) / steps;
    line(x, T, x, B, "#233747");
    c.textAlign = "center";
    c.fillText(
      i === steps
        ? "şimdi"
        : "−" + tr((span / 1000) * (1 - i / steps), 1) + " s",
      x,
      B + 15,
    );
  }
  for (let j = 0; j <= 4; j++) {
    const y = B - (j * (B - T)) / 4;
    line(L, y, R, y, "#2b3d4d");
    for (let i = 0; i < 2; i++) {
      if (!series[i].some((r) => r[1] != null)) continue;
      c.textAlign = i ? "left" : "right";
      const [lo, hi] = lim[i];
      c.fillText(
        tr(lo + ((hi - lo) * j) / 4, hi - lo < 8 ? 1 : 0),
        i ? R + 5 : L - 5,
        y,
        L - 6,
      );
    }
  }
  if (!group) {
    const target = Y(805, 0);
    c.setLineDash([5, 5]);
    line(L, target, R, target, "#7997a9");
    c.setLineDash([]);
  }
  c.save();
  c.beginPath();
  c.rect(L, T, R - L, B - T);
  c.clip();
  for (let i = 0; i < 2; i++) {
    c.strokeStyle = i ? "#ffbc68" : "#59e1be";
    c.lineWidth = 2;
    c.lineJoin = "round";
    c.beginPath();
    let last = null;
    const dips = [];
    for (const [t, n] of series[i]) {
      if (n == null) {
        last = null;
        continue;
      }
      const x = X(t),
        y = Y(n, i);
      if (last == null || t - last > (group === 2 ? 4000 : 1000))
        c.moveTo(x, y);
      else c.lineTo(x, y);
      if (!i && !group && n < 780) dips.push([x, y]);
      last = t;
    }
    c.stroke();
    c.fillStyle = "#ff6c62";
    for (const [x, y] of dips) {
      c.beginPath();
      c.arc(x, y, 3, 0, Math.PI * 2);
      c.fill();
    }
  }
  c.restore();
}
new ResizeObserver(draw).observe($("canvas"));
function guide(d) {
  const running = d.state === "guided",
    scanning = d.state === "snapshot";
  if (rec) {
    if (running) rec.seen = true;
    if (running && d.phase !== "live") rec.ran = true;
    if (!running && rec.seen) stopRecording();
  }
  $("wizard").classList.toggle("active", running);
  const current = phases.findIndex((p) => p[1] === d.phase);
  const label =
    current >= 0
      ? phases[current][2]
      : running
        ? "Rölanti kontrol ediliyor…"
        : guideIntro;
  write("guide", label);
  write(
    "remaining",
    running
      ? Math.ceil(Math.max(0, 60000 - (d.elapsed || 0)) / 1000) + " sn"
      : "60 sn",
  );
  if (lastPhase !== d.phase) {
    if (current >= 0) {
      if (lastPhase === "live") $("wizard").scrollIntoView({ block: "center" });
      speak(label);
    } else if (lastPhase && lastPhase !== "live") {
      window.speechSynthesis?.cancel();
      speak("Gazı bırakın. Test sona erdi.");
    }
    lastPhase = d.phase;
  }
  [...$("phaseBars").children].forEach(
    (el, i) =>
      (el.className = i === current ? "active" : i < current ? "done" : ""),
  );
  const p = d.progress;
  $("progress").hidden = !scanning;
  $("progress").value = p?.current || 0;
  const outcome = {
    complete: "Tarama tamamlandı",
    cancelled: "Tarama durduruldu",
    failed: "Tarama kesildi",
  }[d.snapshot_status];
  write(
    "scanText",
    scanning
      ? p
        ? p.command +
          " · " +
          p.current +
          " / " +
          p.total +
          " blok · " +
          d.positives +
          " pozitif · " +
          p.pending +
          " tekrar bekliyor"
        : "29 bit CAN bağlantısı kontrol ediliyor…"
      : outcome
        ? outcome +
          " · " +
          d.positives +
          " pozitif blok. Ham sonuçları JSON kaydında inceleyin."
        : scanIntro,
  );
  $("results").hidden = !d.summary.length;
  const report = d.summary.map((s, i) => {
    const el = document.createElement("div");
    el.textContent = [
      i + 1 + ". gaz bırakma",
      "Baz rölanti  " + tr(s.baseline_idle_rpm) + " d/dk",
      "Minimum  " + tr(s.min_rpm) + " d/dk",
      "Düşüş  " + tr(s.undershoot_rpm) + " d/dk",
      "Minimum rail  " + tr(s.min_rail_bar_during_dip) + " bar",
      "En düşük devirde rail  " + tr(s.rail_at_min_rpm_bar) + " bar",
      "Toparlanma  " + tr(s.recovery_time_ms) + " ms",
    ].join("\n");
    return el;
  });
  if ($("report").textContent !== report.map((el) => el.textContent).join(""))
    $("report").replaceChildren(...report);
}
function render(d) {
  if (
    !packet ||
    d.meta.session_id !== packet.meta.session_id ||
    d.count < packet.count
  )
    points = [];
  if (d.error !== packet?.error) notice(d.error);
  packet = d;
  packetAt = performance.now();
  points.push(...d.points);
  points = points.filter((p) =>
    Object.values(p).some((t) => t[0] >= d.clock - 61000),
  );
  write("status", texts[d.state]);
  $("status").classList.toggle(
    "live",
    ["live", "guided", "snapshot"].includes(d.state),
  );
  write("time", duration(d.clock));
  write("rows", tr(d.count) + " örnek");
  write("hz", tr(d.hz.rpm, 1) + " Hz · RPM");
  write("protocol", d.meta.protocol || "MJD 6F3");
  write(
    "policy",
    d.state === "snapshot" && d.advanced ? "Gelişmiş oturum" : "Salt okunur",
  );
  if (d.state !== "live") $("advanced").checked = false;
  if ($("details").open)
    write(
      "raw",
      JSON.stringify(
        {
          latest: d.latest,
          meta: d.meta,
          supported_mode01_pids: d.pids,
          dtcs: d.dtcs,
          last_event: d.last_event,
          last_adapter_response: d.last_adapter_response,
          snapshot_last: d.snapshot_last,
        },
        null,
        2,
      ),
    );
  meters();
  guide(d);
  controls();
  draw();
}
function connect() {
  if (!secret) {
    notice("Terminaldeki tam bağlantıyı açın veya QR kodu okutun.");
    controls();
    draw();
    return;
  }
  ws = new WebSocket("ws://" + location.host + "/ws", ["fiorino", secret]);
  ws.onmessage = (e) => {
    const d = JSON.parse(e.data);
    if (d.phases) {
      phases = d.phases;
      $("phaseBars").replaceChildren(
        ...phases.map(() => document.createElement("span")),
      );
      return;
    }
    if (!online) {
      online = true;
      attempts = 0;
      notice("");
      packet = null;
    }
    render(d);
  };
  ws.onclose = () => {
    online = false;
    window.speechSynthesis?.cancel();
    points = [];
    write("status", "Sunucu çevrimdışı");
    $("status").classList.remove("live");
    controls();
    meters();
    draw();
    write("raw", "null");
    write("hz", "null Hz");
    if (packet?.state === "guided")
      write("guide", "Bağlantı koptu. Gazı bırakın ve testi sonlandırın.");
    notice("Sunucuya ulaşılamıyor. Mac’teki güncel bağlantıyı kontrol edin.");
    if (++attempts <= 12) setTimeout(connect, 2500);
  };
}
choose("ble");
connect();
