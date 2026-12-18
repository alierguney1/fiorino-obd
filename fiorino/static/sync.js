"use strict";
// Aligns an engine sound recording with the measured RPM trace.
// Engine loudness rises with RPM, so the audio level envelope correlates with
// the RPM curve. The lag with the highest Pearson correlation is the offset.
const BIN_MS = 100,
  MIN_R = 0.35;

async function envelope(blob) {
  const OAC = window.OfflineAudioContext || window.webkitOfflineAudioContext;
  // Decoding resamples to the context rate. 8 kHz keeps long files small.
  const ctx = new OAC(1, 1, 8000);
  const buf = await blob.arrayBuffer();
  const audio = await new Promise((ok, fail) =>
    ctx.decodeAudioData(buf, ok, fail),
  );
  const data = audio.getChannelData(0),
    n = Math.round((audio.sampleRate * BIN_MS) / 1000),
    out = [];
  for (let i = 0; i + n <= data.length; i += n) {
    let s = 0;
    for (let j = i; j < i + n; j++) s += data[j] * data[j];
    out.push(10 * Math.log10(s / n + 1e-12));
  }
  return out;
}

function shrink(values, f) {
  const out = [];
  for (let i = 0; i < values.length; i += f) {
    let s = 0,
      c = 0;
    for (let j = i; j < Math.min(i + f, values.length); j++)
      if (values[j] != null) {
        s += values[j];
        c++;
      }
    out.push(c ? s / c : null);
  }
  return out;
}

// Correlation of audio bin k with rpm bin k + lag.
function score(env, rpm, lag, minimum) {
  let n = 0,
    sx = 0,
    sy = 0,
    sxx = 0,
    syy = 0,
    sxy = 0;
  const k1 = Math.min(env.length, rpm.length - lag);
  for (let k = Math.max(0, -lag); k < k1; k++) {
    const y = rpm[k + lag];
    if (y == null) continue;
    const x = env[k];
    n++;
    sx += x;
    sy += y;
    sxx += x * x;
    syy += y * y;
    sxy += x * y;
  }
  if (n < minimum) return -1;
  const vx = sxx - (sx * sx) / n,
    vy = syy - (sy * sy) / n;
  if (vx <= 0 || vy <= 0) return -1;
  return (sxy - (sx * sy) / n) / Math.sqrt(vx * vy);
}

function search(env, rpm, from, to, minimum) {
  let best = { r: -1, lag: 0 };
  for (let lag = from; lag <= to; lag++) {
    const r = score(env, rpm, lag, minimum);
    if (r > best.r) best = { r, lag };
  }
  return best;
}

// series: { bin_ms, start_ms, values } from /api/rpm. Returns the session
// clock time of the first audio sample and the correlation.
function align(env, series) {
  const rpm = series.values,
    f = 5,
    // Most of the recording must overlap the session. Short partial overlaps
    // can score high by matching a single throttle event.
    overlap = Math.max(
      Math.min(env.length, 300),
      Math.round(0.6 * Math.min(env.length, rpm.length)),
    ),
    valid = rpm.filter((v) => v != null).length,
    minimum = Math.max(20, Math.round((overlap * valid) / rpm.length / 2));
  if (!env.length || valid < 40) return null;
  const ce = shrink(env, f),
    cr = shrink(rpm, f),
    co = Math.ceil(overlap / f);
  const coarse = search(
    ce,
    cr,
    -(ce.length - co),
    cr.length - co,
    Math.ceil(minimum / f),
  );
  const fine = search(
    env,
    rpm,
    coarse.lag * f - 2 * f,
    coarse.lag * f + 2 * f,
    minimum,
  );
  if (fine.r < MIN_R) return null;
  return {
    start_ms: series.start_ms + fine.lag * series.bin_ms,
    r: Math.round(fine.r * 1000) / 1000,
  };
}

if (typeof module !== "undefined") module.exports = { align, shrink };
