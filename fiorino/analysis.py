"""All times refer to measured reply completions on the Mac monotonic clock."""

from statistics import median

PHASES = (
    (0, "idle_baseline", "Gaza basmayın. Rölanti ölçülüyor."),
    (15, "hold_1800_2000", "Devri 1.800 ile 2.000 arasında sabit tutun."),
    (25, "decel_dip_1", "Gazı şimdi tamamen bırakın. Rölantiyi bekleyin."),
    (33, "snap_3000", "Devri 2.800 ile 3.000 arasına çıkarın."),
    (38, "decel_dip_2", "Gazı şimdi tamamen bırakın. İkinci düşüş ölçülüyor."),
    (50, "idle_final", "Gaza basmayın. Son rölanti ölçümü sürüyor."),
)
DURATION = 60000


def phase(ms):
    if ms is None or not 0 <= ms < DURATION:
        return "live"
    return next(key for start, key, _ in reversed(PHASES) if ms >= start * 1000)


def field_points(rows, name, tag):
    for row in rows:
        item = row["raw"].get(name)
        if item and item["phase"] == tag and item["value"] is not None:
            yield item["t_ms"], item["value"]


def summary(rows):
    idle = list(field_points(rows, "rpm", "idle_baseline"))
    baseline = median(v for _, v in idle) if len(idle) >= 5 else None
    out = []
    for tag in ("decel_dip_1", "decel_dip_2"):
        rpm = list(field_points(rows, "rpm", tag))
        rail = list(field_points(rows, "rail_bar", tag))
        t, low = min(rpm, key=lambda p: p[1], default=(None, None))
        recovered = enter = prev = start = None
        near = lag = None
        if t is not None and rail:
            stamp, v = min(rail, key=lambda p: abs(p[0] - t))
            if abs(stamp - t) <= 150:
                near, lag = v, stamp - t
        if baseline is not None and low is not None and low < baseline:
            for stamp, v in reversed(rpm):
                if stamp > t:
                    continue
                if v >= baseline:
                    break
                start = stamp
            for stamp, v in rpm:
                if stamp <= t:
                    continue
                if prev is None or stamp - prev > 300 or abs(v - baseline) > 10:
                    enter = None
                prev = stamp
                if abs(v - baseline) <= 10:
                    if enter is None:
                        enter = stamp
                    if stamp - enter >= 500:
                        recovered = enter
                        break
        minimum = min(
            (
                v
                for stamp, v in rail
                if start is not None
                and stamp >= start
                and (recovered is None or stamp <= recovered)
            ),
            default=None,
        )
        out.append(
            dict(
                phase=tag,
                baseline_idle_rpm=baseline,
                min_rpm=low,
                min_rpm_t_ms=t,
                undershoot_rpm=baseline - low
                if low is not None and baseline is not None
                else None,
                min_rail_bar_during_dip=minimum,
                rail_at_min_rpm_bar=near,
                rail_offset_ms=lag,
                recovery_time_ms=recovered - t if recovered is not None else None,
                valid_rpm_samples=len(rpm),
                valid_rail_samples=len(rail),
            )
        )
    return out
