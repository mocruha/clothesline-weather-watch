"""Rendering das mensagens PT-BR (relatório diário e alerta de chuva)."""

from __future__ import annotations

from datetime import datetime

from clothesline.config import Config
from clothesline.score import DayVerdict, Hour, Window, precip_prob

WEEKDAYS = ("seg", "ter", "qua", "qui", "sex", "sáb", "dom")


def _n(value: float | None, digits: int = 0, suffix: str = "") -> str:
    if value is None:
        return "—"
    text = f"{value:.{digits}f}".replace(".", ",")
    return text + suffix


def _clock(value: datetime) -> str:
    return value.strftime("%Hh")


def _clock_end(value: datetime) -> str:
    """Hora 0 como fim de janela/intervalo é meia-noite: renderiza 24h."""
    return "24h" if value.hour == 0 and value.minute == 0 else _clock(value)


def _clock_late(value: datetime, anchor: datetime) -> str:
    """Hora no dia seguinte ao início da janela ganha o sufixo (madrugada)."""
    text = _clock(value)
    return f"{text} (madrugada)" if value.date() > anchor.date() else text


def _uv(value: float | None) -> str:
    """UV sem decimal quando ele é 0: 5 em vez de 5,0; 5,5 continua 5,5."""
    if value is None:
        return "—"
    return _n(value, 0 if round(value, 1).is_integer() else 1)


def _span(window: Window) -> str:
    return f"{_clock(window.start)}–{_clock_end(window.end)}"


def _best_windows(windows: list[Window], limit: int = 2) -> list[Window]:
    ordered = sorted(
        windows,
        key=lambda w: (w.kind == "night", -w.hours),
    )
    return ordered[:limit]


def _window_line(window: Window, th) -> str:
    head = "🌙 janela noturna" if window.kind == "night" else "🧺 janela"
    # hang_by >= start é invariante; sem dry_at/hang_by não há o que recomendar
    if window.dry_at is None or window.hang_by is None:
        return f"{head} {_span(window)} · a roupa não seca antes do fim da janela"
    dry = _clock_late(window.dry_at, window.start)
    if window.hang_by > window.start:
        hang = (
            f"pendure {_clock(window.start)}–{_clock_end(window.hang_by)} "
            f"— a roupa deve secar até ~{dry}"
        )
    else:
        hang = (
            f"pendure a partir das {_clock(window.start)} "
            f"— a roupa deve secar até ~{dry}"
        )
    return f"{head} {_span(window)} · {hang}"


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
        f"🌡️ {_n(tomorrow.tmin_c)}–{_n(tomorrow.tmax_c)} °C · "
        f"💨 vento {_n(tomorrow.wind_max_kmh)} km/h "
        f"(rajada {_n(tomorrow.gust_max_kmh)} km/h)",
        f"🌧️ chuva: prob máx {_n(tomorrow.precip_prob_max)}% · "
        f"pico {_n(tomorrow.precip_mm_max, 1)} mm/h",
        _window_line(best[0], th) if best else "🧺 nenhuma janela boa amanhã",
    ]
    if tomorrow.cptec_desc:
        period = f" ({tomorrow.cptec_period})" if tomorrow.cptec_period else ""
        lines.append(f"🌧️ Previsão: {tomorrow.cptec_desc}{period}")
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
    city = cfg.location.name
    when = f"{WEEKDAYS[verdict.day.weekday()]} {verdict.day:%d/%m}"
    lines = [
        f"{_headline(verdict, th)} *Varal em {city} — "
        f"{f'fim de tarde {when}' if evening else when}*",
        f"Score {verdict.score}/100 · {verdict.label}",
        "",
        f"🌡️ {_n(verdict.tmin_c)}–{_n(verdict.tmax_c)} °C · "
        f"💧 umidade {_n(verdict.humidity_mean)}% · "
        f"💨 vento {_n(verdict.wind_max_kmh)} km/h "
        f"(rajada {_n(verdict.gust_max_kmh)} km/h) · "
        f"☀️ UV {_uv(verdict.uv_max)}",
        f"🌧️ chuva: prob máx {_n(verdict.precip_prob_max)}% · "
        f"pico {_n(verdict.precip_mm_max, 1)} mm/h",
        "",
    ]

    candidates = verdict.windows
    if evening and now_local is not None:
        candidates = [w for w in candidates if w.end > now_local]
    best = _best_windows(candidates)
    if best:
        lines.extend(_window_line(window, th) for window in best)
    elif evening:
        lines.append("🧺 nenhuma janela boa no resto do dia")
    else:
        lines.append("🧺 nenhuma janela boa hoje — melhor não pendurar")

    if verdict.cptec_desc:
        period = f" ({verdict.cptec_period})" if verdict.cptec_period else ""
        lines.append(f"🌧️ Previsão: {verdict.cptec_desc}{period}")
    lines.append("")
    lines.extend(_tomorrow_block(tomorrow, th))
    for note in verdict.notes:
        lines.append(f"⚠️ {note}")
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
            f"Janela boa {_clock(good_from)}–{_clock_end(good_until)} — recolha antes."
        )
    elif good_until:
        lines.append(f"Janela boa até {_clock(good_until)} — recolha antes.")
    return "\n".join(lines)
