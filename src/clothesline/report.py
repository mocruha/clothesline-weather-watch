from __future__ import annotations

import re
from datetime import datetime

from clothesline.config import Config
from clothesline.score import DayVerdict, Hour, Window, precip_prob

WEEKDAYS = ("seg", "ter", "qua", "qui", "sex", "sáb", "dom")

_MD_SPECIAL = re.compile(r"([_*\[\]`])")


def _md(value: str) -> str:
    """Escapa o Markdown legado do Telegram em texto dinâmico (cidade, condições)."""
    return _MD_SPECIAL.sub(r"\\\1", value)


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
    head = "🌙 janela noturna" if window.kind == "night" else "🧺 janela"
    if window.dry_at is None or window.hang_by is None:
        return f"{head} {_span(window)} · a roupa não seca antes do fim da janela"
    # hang_by = último horário em que ainda dá tempo de secar até o fim da janela;
    # um único prazo evita misturar "pendurar no início" com "pendurar no limite".
    # A virada de dia fica marcada no span; aqui basta o relógio.
    until = _clock(window.hang_by)
    dry = _clock_end(window.end)
    return f"{head} {_span(window)} · pendure até {until} para secar até {dry}"


def _temp_segment(tmin: float | None, tmax: float | None) -> str | None:
    if tmin is None and tmax is None:
        return None
    if tmin is None:
        return f"🌡️ máx {_n(tmax)} °C"
    if tmax is None:
        return f"🌡️ mín {_n(tmin)} °C"
    return f"🌡️ {_n(tmin)}–{_n(tmax)} °C"


def _wind_segment(wind: float | None, gust: float | None) -> str | None:
    if wind is not None and gust is not None:
        return f"💨 vento {_n(wind)} km/h (rajada {_n(gust)} km/h)"
    if wind is not None:
        return f"💨 vento {_n(wind)} km/h"
    if gust is not None:
        return f"💨 rajada {_n(gust)} km/h"
    return None


def _rain_segment(prob: float | None, mm: float | None) -> str | None:
    parts: list[str] = []
    if prob is not None:
        parts.append(f"prob máx {_n(prob)}%")
    if mm is not None and mm > 0:
        parts.append(f"pico {_n(mm, 1)} mm/h")
    return f"🌧️ chuva: {' · '.join(parts)}" if parts else None


def _join(*segments: str | None) -> str | None:
    present = [segment for segment in segments if segment]
    return " · ".join(present) if present else None


def _headline(verdict: DayVerdict, th) -> str:
    if verdict.cptec_lock or (verdict.precip_prob_max or 0) >= th.rain_alert_prob_pct:
        return "🌧️"
    if verdict.score >= th.label_good_min:
        return "☀️"
    return "🌦️"


def _tomorrow_block(tomorrow: DayVerdict | None, th) -> list[str]:
    if tomorrow is None:
        return ["🔮 Amanhã: sem previsão"]
    best = _best_windows(tomorrow.windows, limit=1)
    lines = [
        f"🔮 *Amanhã — {WEEKDAYS[tomorrow.day.weekday()]} {tomorrow.day:%d/%m}*",
        f"Score {tomorrow.score}/100 · {tomorrow.label}",
    ]
    stats = _join(
        _temp_segment(tomorrow.tmin_c, tomorrow.tmax_c),
        _wind_segment(tomorrow.wind_max_kmh, tomorrow.gust_max_kmh),
    )
    if stats:
        lines.append(stats)
    rain = _rain_segment(tomorrow.precip_prob_max, tomorrow.precip_mm_max)
    if rain:
        lines.append(rain)
    lines.append(_window_line(best[0]) if best else "🧺 nenhuma janela boa amanhã")
    if tomorrow.cptec_desc:
        period = f" ({tomorrow.cptec_period})" if tomorrow.cptec_period else ""
        lines.append(f"🌦️ Previsão: {_md(tomorrow.cptec_desc)}{period}")
    return lines


def render_report(
    verdict: DayVerdict,
    cfg: Config,
    *,
    tomorrow: DayVerdict | None = None,
    evening: bool = False,
    now_local: datetime | None = None,
) -> str:
    th = cfg.thresholds
    city = _md(cfg.location.name)
    when = f"{WEEKDAYS[verdict.day.weekday()]} {verdict.day:%d/%m}"
    title = f"fim de tarde {when}" if evening else when
    score = (
        f"Score do dia {verdict.score}/100 · {verdict.label}"
        if evening
        else f"Score {verdict.score}/100 · {verdict.label}"
    )
    lines = [
        f"{_headline(verdict, th)} *Varal em {city} — {title}*",
        score,
        "",
    ]

    stats = _join(
        _temp_segment(verdict.tmin_c, verdict.tmax_c),
        f"💧 umidade {_n(verdict.humidity_mean)}%"
        if verdict.humidity_mean is not None
        else None,
        _wind_segment(verdict.wind_max_kmh, verdict.gust_max_kmh),
        f"☀️ UV {_uv(verdict.uv_max)}" if verdict.uv_max is not None else None,
    )
    if stats:
        lines.append(stats)
    rain = _rain_segment(verdict.precip_prob_max, verdict.precip_mm_max)
    if rain:
        lines.append(rain)
    if stats or rain:
        lines.append("")

    candidates = verdict.windows
    if evening and now_local is not None:
        candidates = [w for w in candidates if w.end > now_local]
    best = _best_windows(candidates)
    if best:
        lines.extend(_window_line(window) for window in best)
    elif evening:
        lines.append("🧺 nenhuma janela boa no resto do dia")
    else:
        lines.append("🧺 nenhuma janela boa hoje")

    if verdict.cptec_desc:
        period = f" ({verdict.cptec_period})" if verdict.cptec_period else ""
        lines.append(f"🌦️ Previsão: {_md(verdict.cptec_desc)}{period}")
    for note in verdict.notes:
        lines.append(f"⚠️ {_md(note)}")
    lines.append("")
    lines.extend(_tomorrow_block(tomorrow, th))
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
