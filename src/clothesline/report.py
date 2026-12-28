from __future__ import annotations

import re
from datetime import datetime, time, timedelta
from typing import Sequence

from clothesline.config import Config, Thresholds
from clothesline.score import DayVerdict, Hour, Window, precip_prob

WEEKDAYS = ("seg", "ter", "qua", "qui", "sex", "sáb", "dom")
RAIN_TIMELINE_HOURS = 12
RAIN_BUCKET_HOURS = 2

_MD_SPECIAL = re.compile(r"([_*\[\]`])")


def _md(value: str) -> str:
    """Escapa o Markdown legado do Telegram em texto dinâmico (cidade, condições)."""
    return _MD_SPECIAL.sub(r"\\\1", value)


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:] if text else ""


def _n(value: float | None, digits: int = 0, suffix: str = "") -> str:
    if value is None:
        return "—"
    text = f"{value:.{digits}f}".replace(".", ",")
    return text + suffix


def _clock(value: datetime) -> str:
    return value.strftime("%Hh")


def _clock_end(value: datetime) -> str:
    return "24h" if value.hour == 0 and value.minute == 0 else _clock(value)


def _clock_late(value: datetime, anchor: datetime) -> str:
    if value.hour == 0 and value.minute == 0:
        return "24h"
    text = _clock(value)
    return f"{text} (madrugada)" if value.date() > anchor.date() else text


def _uv(value: float | None) -> str:
    if value is None:
        return "—"
    return _n(value, 0 if round(value, 1).is_integer() else 1)


def _span(window: Window) -> str:
    return f"{_clock(window.start)}–{_clock_late(window.end, window.start)}"


def _best_windows(windows: list[Window], limit: int = 2) -> list[Window]:
    # prefere janela diurna e em que a roupa seca; depois, a mais longa
    ordered = sorted(
        windows, key=lambda w: (w.kind == "night", w.dry_at is None, -w.hours)
    )
    return ordered[:limit]


def _window_line(window: Window) -> str:
    head = "🌙 Janela noturna" if window.kind == "night" else "🧺 Janela"
    if window.dry_at is None or window.hang_by is None:
        return f"{head} {_span(window)} · tempo insuficiente para secagem"
    # hang_by = último horário em que ainda dá tempo de secar até o fim da janela;
    # um único prazo evita misturar "pendurar no início" com "pendurar no limite".
    # A virada de dia fica marcada no span; aqui basta o relógio.
    until = _clock(window.hang_by)
    dry = _clock_end(window.end)
    return f"{head} {_span(window)} · pendurar até {until} (seca até {dry})"


def _temp_segment(tmin: float | None, tmax: float | None) -> str | None:
    if tmin is None and tmax is None:
        return None
    if tmin is None:
        return f"🌡️ máx {_n(tmax)} °C"
    if tmax is None:
        return f"🌡️ mín {_n(tmin)} °C"
    return f"🌡️ {_n(tmin)}–{_n(tmax)} °C"


def _humidity_segment(humidity: float | None) -> str | None:
    return f"💧 {_n(humidity)}%" if humidity is not None else None


def _wind_segment(wind: float | None, gust: float | None) -> str | None:
    if wind is not None and gust is not None:
        return f"💨 {_n(wind)} km/h (raj. {_n(gust)})"
    if wind is not None:
        return f"💨 {_n(wind)} km/h"
    if gust is not None:
        return f"💨 raj. {_n(gust)} km/h"
    return None


def _rain_line(
    prob: float | None,
    mm: float | None,
    cptec_desc: str | None = None,
    cptec_period: str | None = None,
) -> str | None:
    parts: list[str] = []
    if prob is not None:
        parts.append(f"máx {_n(prob)}%")
    if mm is not None and round(mm, 1) > 0:
        parts.append(f"{_n(mm, 1)} mm/h")
    desc: str | None = None
    if cptec_desc:
        period = f" ({cptec_period})" if cptec_period else ""
        desc = f"{_md(cptec_desc)}{period}"
    if parts and desc:
        return f"🌧️ Chuva: {' · '.join(parts)} · {desc}"
    if parts:
        return f"🌧️ Chuva: {' · '.join(parts)}"
    if desc:
        return f"🌧️ Previsão: {desc}"
    return None


def _rain_slot_icon(
    prob_max: float, mm_max: float, *, is_day: bool, th: Thresholds
) -> str:
    if prob_max >= th.rain_alert_prob_pct or mm_max >= th.rain_alert_mm:
        return "⛈️"
    if prob_max >= th.precip_prob_max_pct or mm_max >= th.precip_mm_max:
        return "🌧️"
    if prob_max >= 20.0 or round(mm_max, 1) > 0:
        return "⛅" if is_day else "☁️"
    return "☀️" if is_day else "🌙"


def _rain_timeline_block(
    hours: Sequence[Hour],
    now_local: datetime,
    th: Thresholds,
    *,
    horizon_hours: int = RAIN_TIMELINE_HOURS,
    step_hours: int = RAIN_BUCKET_HOURS,
) -> list[str]:
    upcoming = [
        h
        for h in sorted(hours, key=lambda h: h.hour)
        if h.local + timedelta(hours=1) > now_local
    ][:horizon_hours]
    if not upcoming:
        return []
    lines = ["🌧️ *Chuva nas próximas 12h*"]
    for i in range(0, len(upcoming), step_hours):
        bucket = upcoming[i : i + step_hours]
        span = f"{_clock(bucket[0].local)}–{_clock_end(bucket[-1].local + timedelta(hours=1))}"
        probs = [precip_prob(h, th) for h in bucket]
        prob_min, prob_max = min(probs), max(probs)
        mm_max = max((h.precip_mm or 0.0) for h in bucket)
        icon = _rain_slot_icon(prob_max, mm_max, is_day=bucket[0].is_day, th=th)
        if round(prob_max) == 0:
            prob_text = "0%"
        elif round(prob_min) == round(prob_max):
            prob_text = f"{_n(prob_max)}%"
        else:
            prob_text = f"até {_n(prob_max)}%"
        mm_suffix = f" · {_n(mm_max, 1)} mm/h" if round(mm_max, 1) > 0 else ""
        lines.append(f"{icon} {span} · {prob_text}{mm_suffix}")
    return lines


def _join(*segments: str | None) -> str | None:
    present = [segment for segment in segments if segment]
    return " · ".join(present) if present else None


def _headline(verdict: DayVerdict, th: Thresholds) -> str:
    if verdict.cptec_lock or (verdict.precip_prob_max or 0) >= th.rain_alert_prob_pct:
        return "🌧️"
    if verdict.score >= th.label_good_min:
        return "☀️"
    return "🌦️"


def _tomorrow_block(
    tomorrow: DayVerdict | None, th: Thresholds, *, detailed: bool = False
) -> list[str]:
    if tomorrow is None:
        return ["🔮 Amanhã: sem previsão"]
    best = _best_windows(tomorrow.windows, limit=1)
    lines = [
        f"🔮 *Amanhã — {WEEKDAYS[tomorrow.day.weekday()]} {tomorrow.day:%d/%m}*",
        f"Score {tomorrow.score}/100 · {_cap(tomorrow.label)}",
        _window_line(best[0]) if best else "🧺 Sem janela adequada amanhã",
    ]
    if detailed:
        for note in tomorrow.notes:
            lines.append(f"⚠️ {_md(note)}")
        stats = _join(
            _temp_segment(tomorrow.tmin_c, tomorrow.tmax_c),
            _humidity_segment(tomorrow.humidity_mean),
            _wind_segment(tomorrow.wind_max_kmh, tomorrow.gust_max_kmh),
            f"☀️ UV {_uv(tomorrow.uv_max)}" if tomorrow.uv_max is not None else None,
        )
        if stats:
            lines.append(stats)
        rain = _rain_line(
            tomorrow.precip_prob_max,
            tomorrow.precip_mm_max,
            tomorrow.cptec_desc,
            tomorrow.cptec_period,
        )
        if rain:
            lines.append(rain)
        return lines

    has_rain_detail = bool(tomorrow.cptec_desc) or (
        tomorrow.precip_mm_max is not None and round(tomorrow.precip_mm_max, 1) > 0
    )
    if has_rain_detail:
        stats = _join(
            _temp_segment(tomorrow.tmin_c, tomorrow.tmax_c),
            _wind_segment(tomorrow.wind_max_kmh, tomorrow.gust_max_kmh),
        )
        if stats:
            lines.append(stats)
        rain = _rain_line(
            tomorrow.precip_prob_max,
            tomorrow.precip_mm_max,
            tomorrow.cptec_desc,
            tomorrow.cptec_period,
        )
        if rain:
            lines.append(rain)
    else:
        compact = _join(
            _temp_segment(tomorrow.tmin_c, tomorrow.tmax_c),
            _wind_segment(tomorrow.wind_max_kmh, tomorrow.gust_max_kmh),
            f"🌧️ máx {_n(tomorrow.precip_prob_max)}%"
            if tomorrow.precip_prob_max is not None
            else None,
        )
        if compact:
            lines.append(compact)
    return lines


def render_report(
    verdict: DayVerdict,
    cfg: Config,
    *,
    tomorrow: DayVerdict | None = None,
    evening: bool = False,
    now_local: datetime | None = None,
    hours: Sequence[Hour] | None = None,
) -> str:
    th = cfg.thresholds
    city = _md(cfg.location.name)
    when = f"{WEEKDAYS[verdict.day.weekday()]} {verdict.day:%d/%m}"

    if evening:
        lines = [
            f"🌙 *Varal em {city} — fim de tarde {when}*",
            f"Score do dia {verdict.score}/100 · {_cap(verdict.label)}",
        ]
        candidates = (
            [w for w in verdict.windows if w.end > now_local]
            if now_local is not None
            else verdict.windows
        )
        best = _best_windows(candidates)
        if best:
            lines.extend(_window_line(window) for window in best)
        else:
            lines.append("🧺 Sem janela adequada no restante do dia")
        if hours:
            anchor = now_local or datetime.combine(
                verdict.day, time(cfg.report.evening_start_hour), tzinfo=cfg.location.tz
            )
            timeline = _rain_timeline_block(hours, anchor, th)
            if timeline:
                lines.append("")
                lines.extend(timeline)
        lines.append("")
        lines.extend(_tomorrow_block(tomorrow, th, detailed=True))
        return "\n".join(lines)

    lines = [
        f"{_headline(verdict, th)} *Varal em {city} — {when}*",
        f"Score {verdict.score}/100 · {_cap(verdict.label)}",
    ]
    best = _best_windows(verdict.windows)
    if best:
        lines.extend(_window_line(window) for window in best)
    else:
        lines.append("🧺 Sem janela adequada hoje")
    for note in verdict.notes:
        lines.append(f"⚠️ {_md(note)}")

    stats = _join(
        _temp_segment(verdict.tmin_c, verdict.tmax_c),
        _humidity_segment(verdict.humidity_mean),
        _wind_segment(verdict.wind_max_kmh, verdict.gust_max_kmh),
        f"☀️ UV {_uv(verdict.uv_max)}" if verdict.uv_max is not None else None,
    )
    rain = _rain_line(
        verdict.precip_prob_max,
        verdict.precip_mm_max,
        verdict.cptec_desc,
        verdict.cptec_period,
    )
    if stats or rain:
        lines.append("")
        if stats:
            lines.append(stats)
        if rain:
            lines.append(rain)

    if hours:
        anchor = now_local or datetime.combine(
            verdict.day, time(cfg.report.start_hour), tzinfo=cfg.location.tz
        )
        timeline = _rain_timeline_block(hours, anchor, th)
        if timeline:
            lines.append("")
            lines.extend(timeline)

    lines.append("")
    lines.extend(_tomorrow_block(tomorrow, th, detailed=False))
    return "\n".join(lines)


def render_rain_alert(
    *,
    cfg: Config,
    first_rain: Hour,
    good_from: datetime | None = None,
    good_until: datetime | None = None,
) -> str:
    th = cfg.thresholds
    prob = precip_prob(first_rain, th)
    lines = [
        "🌧️ *Recolha o varal — chuva a caminho*",
        f"Primeira chuva às {_clock(first_rain.local)} "
        f"(prob {_n(prob)}%, {_n(first_rain.precip_mm, 1)} mm/h).",
    ]
    if good_from and good_until:
        lines.append(
            f"Janela boa {_clock(good_from)}–{_clock_end(good_until)} — "
            f"recolha antes das {_clock_end(good_until)}."
        )
    elif good_until:
        lines.append(f"Recolha antes das {_clock_end(good_until)}.")
    else:
        lines.append("Sem janela boa antes da chuva — não pendure agora.")
    return "\n".join(lines)
