from datetime import date, datetime, timedelta

from clothesline import report, score
from clothesline.sources import DailyPoint

DAY = date(2026, 11, 25)


def tomorrow_verdict(cfg, make_hours):
    day = DAY + timedelta(days=1)
    hours = make_hours(day, count=24, vpd=1.2, et0=0.6)
    return score.day_verdict(hours, day, cfg)


def test_report_has_score_and_windows(cfg, make_hours):
    overrides = {i: {"prob": 45.0} for i in list(range(0, 8)) + list(range(15, 24))}
    hours = make_hours(DAY, count=24, vpd=1.2, et0=0.5, overrides=overrides)
    cptec = DailyPoint(
        city_code=3656, day=DAY, condicao="ci", condicao_desc="Chuvas Isoladas"
    )
    verdict = score.day_verdict(hours, DAY, cfg, cptec)
    tomorrow = tomorrow_verdict(cfg, make_hours)
    text = report.render_report(verdict, cfg, tomorrow=tomorrow)
    assert "Varal em Osasco" in text
    assert f"Score {verdict.score}/100" in text
    assert "Janela 08h–15h" in text
    assert "Chuvas Isoladas" in text
    assert "🌧️ Chuva: máx 45% · Chuvas Isoladas" in text
    for forbidden in ("fontes", "CPTEC", "Open-Meteo", "MET Norway"):
        assert forbidden not in text
    assert "(raj. 10)" in text
    assert "☀️ UV 5" in text and "UV 5,0" not in text
    assert text.count("💨 ") == 2
    assert text.count("🌧️ Chuva: máx") == 1
    assert "🌧️ máx 0%" in text
    assert text.count("💧 ") == 1
    assert "Amanhã" in text
    assert f"Score {tomorrow.score}/100" in text


def test_report_without_cptec_never_mentions_sources(cfg, make_hours):
    hours = make_hours(DAY, count=24, vpd=1.2, et0=0.6)
    verdict = score.day_verdict(hours, DAY, cfg)
    text = report.render_report(
        verdict, cfg, tomorrow=tomorrow_verdict(cfg, make_hours)
    )
    for forbidden in ("fontes", "CPTEC", "Open-Meteo", "MET Norway", "fora do ar"):
        assert forbidden not in text


def test_report_without_tomorrow_data_says_so(cfg, make_hours):
    hours = make_hours(DAY, count=24, vpd=1.2, et0=0.6)
    verdict = score.day_verdict(hours, DAY, cfg)
    text = report.render_report(verdict, cfg)
    assert "Amanhã: sem previsão" in text


def test_evening_report_drops_windows_that_already_ended(cfg, make_hours):
    overrides = {i: {"prob": 45.0} for i in list(range(0, 8)) + list(range(15, 24))}
    hours = make_hours(DAY, count=24, vpd=1.2, et0=0.5, overrides=overrides)
    verdict = score.day_verdict(hours, DAY, cfg)
    now_local = datetime(2026, 11, 25, 16, 30, tzinfo=cfg.location.tz)
    text = report.render_report(verdict, cfg, evening=True, now_local=now_local)
    assert "fim de tarde" in text
    assert "Sem janela adequada no restante do dia" in text
    assert f"Score do dia {verdict.score}/100" in text
    assert "08h–15h" not in text


def test_evening_report_keeps_window_that_still_runs(cfg, make_hours):
    overrides = {i: {"prob": 45.0} for i in list(range(0, 17)) + list(range(20, 24))}
    hours = make_hours(DAY, count=24, vpd=1.2, et0=0.5, overrides=overrides)
    verdict = score.day_verdict(hours, DAY, cfg)
    now_local = datetime(2026, 11, 25, 16, 30, tzinfo=cfg.location.tz)
    text = report.render_report(verdict, cfg, evening=True, now_local=now_local)
    assert "fim de tarde" in text
    assert "Janela 17h–20h" in text


def test_report_renders_midnight_window_end_as_24h(cfg, make_hours):
    # 24h boas, eta 3h: janela 00h->24h, pendurar até 21h, seca até 24h
    hours = make_hours(DAY, count=24, vpd=1.2, et0=0.5)
    verdict = score.day_verdict(hours, DAY, cfg)
    text = report.render_report(verdict, cfg)
    assert "Janela 00h–24h" in text
    assert "Janela 00h–24h (madrugada)" not in text
    assert "pendurar até 21h (seca até 24h)" in text
    assert "00h–00h" not in text


def test_long_window_recommends_only_the_hang_deadline(cfg, make_hours):
    # janela 11h–24h, eta 3h: o único prazo mostrado é 21h (o fim da janela é 24h)
    hours = make_hours(DAY, start_hour=11, count=13, vpd=1.2, et0=0.5)
    verdict = score.day_verdict(hours, DAY, cfg)
    text = report.render_report(verdict, cfg)
    assert "Janela 11h–24h" in text
    assert "pendurar até 21h (seca até 24h)" in text
    assert "pendurar até 11h" not in text


def test_cptec_showers_lock_shows_disagreement(cfg, make_hours):
    hours = make_hours(DAY, count=24, vpd=1.2, et0=0.6)
    cptec = DailyPoint(
        city_code=3656, day=DAY, condicao="pc", condicao_desc="Pancadas de Chuva"
    )
    verdict = score.day_verdict(hours, DAY, cfg, cptec)
    text = report.render_report(verdict, cfg)
    assert "🌧️ Chuva: máx 0% · Pancadas de Chuva" in text
    assert "modelos horários" not in text
    assert text.startswith("🌧️")


def test_report_marks_drying_after_midnight_as_madrugada(cfg, make_hours):
    hours = make_hours(DAY, start_hour=21, count=6, vpd=1.2, et0=0.25)
    verdict = score.day_verdict(hours, DAY, cfg)
    text = report.render_report(verdict, cfg)
    assert "21h–03h (madrugada)" in text
    assert "pendurar até 21h (seca até 03h)" in text


def test_report_keeps_uv_decimal_when_not_zero(cfg, make_hours):
    hours = make_hours(DAY, count=24, vpd=1.2, et0=0.5, uv=5.5)
    verdict = score.day_verdict(hours, DAY, cfg)
    text = report.render_report(verdict, cfg)
    assert "☀️ UV 5,5" in text


def test_alert_names_first_rain_and_last_good_hour(cfg, make_hours):
    hours = make_hours(
        DAY, count=24, vpd=1.2, et0=0.5, overrides={15: {"prob": 85.0, "precip": 1.2}}
    )
    rain = next(h for h in hours if h.local.hour == 15)
    text = report.render_rain_alert(cfg=cfg, first_rain=rain, good_until=rain.local)
    assert "Recolha o varal" in text
    assert "15h" in text
    assert "85%" in text and "1,2 mm/h" in text
    assert "Recolha antes das 15h." in text


def test_alert_shows_full_good_window_when_streak_known(cfg, make_hours):
    hours = make_hours(
        DAY, count=24, vpd=1.2, et0=0.5, overrides={15: {"prob": 85.0, "precip": 1.2}}
    )
    rain = next(h for h in hours if h.local.hour == 15)
    text = report.render_rain_alert(
        cfg=cfg,
        first_rain=rain,
        good_from=rain.local - timedelta(hours=3),
        good_until=rain.local,
    )
    assert "Janela boa 12h–15h — recolha antes das 15h." in text
    assert "até 15h" not in text


def test_alert_without_good_window_tells_what_to_do(cfg, make_hours):
    hours = make_hours(
        DAY, count=24, vpd=1.2, et0=0.5, overrides={15: {"prob": 85.0, "precip": 1.2}}
    )
    rain = next(h for h in hours if h.local.hour == 15)
    text = report.render_rain_alert(cfg=cfg, first_rain=rain)
    assert "Sem janela boa antes da chuva — não pendure agora." in text


def test_missing_data_omits_segments_instead_of_dashes(cfg, make_hours):
    hours = make_hours(DAY, count=24, vpd=1.2, et0=0.5)
    for hour in hours:
        hour.temperature_c = None
        hour.humidity_pct = None
        hour.uv_index = None
        hour.gust_kmh = None
    verdict = score.day_verdict(hours, DAY, cfg)
    text = report.render_report(verdict, cfg)
    assert "—–—" not in text
    assert "raj. —" not in text
    assert "💧 —" not in text
    assert "UV —" not in text
    assert "💨 10 km/h" in text


def test_report_omits_zero_rain_peak(cfg, make_hours):
    hours = make_hours(DAY, count=24, vpd=1.2, et0=0.6)
    verdict = score.day_verdict(hours, DAY, cfg)
    text = report.render_report(verdict, cfg)
    assert "0,0 mm/h" not in text
    assert "🌧️ Chuva: máx 0%" in text


def test_report_prefers_window_that_actually_dries(cfg, make_hours):
    # 06h–09h existe mas não seca (et0 0,2); 11h–13h seca (et0 1,0)
    overrides = {i: {"prob": 45.0} for i in (0, 1, 2, 3, 4, 5, 9, 10, *range(13, 24))}
    hours = make_hours(
        DAY,
        count=24,
        vpd=1.2,
        et0=1.0,
        overrides=overrides,
    )
    for hour in hours:
        if hour.local.hour < 9:
            hour.et0_mm = 0.2
    verdict = score.day_verdict(hours, DAY, cfg)
    text = report.render_report(verdict, cfg)
    assert text.index("Janela 11h–13h") < text.index("Janela 06h–09h")


def test_today_notes_stay_in_today_section(cfg, make_hours):
    hours = make_hours(DAY, count=24, vpd=1.2, et0=0.6, overrides={15: {"gust": 45.0}})
    verdict = score.day_verdict(hours, DAY, cfg)
    text = report.render_report(
        verdict, cfg, tomorrow=tomorrow_verdict(cfg, make_hours)
    )
    assert "Rajadas previstas de 45 km/h" in text
    assert text.index("⚠️") < text.index("🔮")


def test_morning_report_includes_2h_rain_timeline(cfg, make_hours):
    overrides = {
        9: {"prob": 0.0},
        10: {"prob": 0.0},
        11: {"prob": 20.0},
        12: {"prob": 30.0},
        13: {"prob": 40.0, "precip": 0.3},
        14: {"prob": 55.0, "precip": 0.4},
        15: {"prob": 60.0, "precip": 1.2},
        16: {"prob": 80.0, "precip": 2.1},
        17: {"prob": 45.0, "precip": 0.0},
        18: {"prob": 45.0, "precip": 0.0},
        19: {"prob": 10.0},
        20: {"prob": 10.0},
    }
    hours = make_hours(DAY, count=24, vpd=1.2, et0=0.6, overrides=overrides)
    verdict = score.day_verdict(hours, DAY, cfg)
    now_local = datetime(2026, 11, 25, 9, 0, tzinfo=cfg.location.tz)
    text = report.render_report(
        verdict,
        cfg,
        tomorrow=tomorrow_verdict(cfg, make_hours),
        now_local=now_local,
        hours=hours,
    )
    assert "🌧️ *Chuva nas próximas 12h*" in text
    for expected in (
        "☀️ 09h–11h · 0%",
        "⛅ 11h–13h · até 30%",
        "🌧️ 13h–15h · até 55% · 0,4 mm/h",
        "⛈️ 15h–17h · até 80% · 2,1 mm/h",
        "🌧️ 17h–19h · 45%",
        "🌙 19h–21h · 10%",
    ):
        assert expected in text
    assert text.index("Chuva nas próximas 12h") < text.index("🔮")
    for forbidden in ("fontes", "CPTEC", "Open-Meteo", "MET Norway"):
        assert forbidden not in text


def test_evening_report_timeline_crosses_midnight_with_night_icons(cfg, make_hours):
    overrides = {
        18: {"prob": 20.0},
        19: {"prob": 25.0},
        20: {"prob": 0.0},
        21: {"prob": 10.0},
        22: {"prob": 0.0},
        23: {"prob": 0.0},
        24: {"prob": 0.0},
        25: {"prob": 0.0},
        26: {"prob": 25.0},
        27: {"prob": 25.0},
        28: {"prob": 50.0, "precip": 0.3},
        29: {"prob": 70.0, "precip": 0.8},
    }
    hours = make_hours(DAY, count=48, vpd=1.2, et0=0.6, overrides=overrides)
    verdict = score.day_verdict(hours, DAY, cfg)
    now_local = datetime(2026, 11, 25, 18, 0, tzinfo=cfg.location.tz)
    text = report.render_report(
        verdict,
        cfg,
        tomorrow=tomorrow_verdict(cfg, make_hours),
        evening=True,
        now_local=now_local,
        hours=hours,
    )
    for expected in (
        "⛅ 18h–20h · até 25%",
        "🌙 20h–22h · até 10%",
        "🌙 22h–24h · 0%",
        "🌙 00h–02h · 0%",
        "☁️ 02h–04h · 25%",
        "⛈️ 04h–06h · até 70% · 0,8 mm/h",
    ):
        assert expected in text


def test_rain_timeline_always_rendered_when_completely_dry(cfg, make_hours):
    hours = make_hours(DAY, count=24, vpd=1.2, et0=0.6, prob=0.0, precip=0.0)
    verdict = score.day_verdict(hours, DAY, cfg)
    now_local = datetime(2026, 11, 25, 9, 0, tzinfo=cfg.location.tz)
    text = report.render_report(verdict, cfg, now_local=now_local, hours=hours)
    assert "🌧️ *Chuva nas próximas 12h*" in text
    assert text.count("· 0%") == 6


def test_rain_timeline_omits_trace_precipitation_mm(cfg, make_hours):
    hours = make_hours(DAY, count=24, vpd=1.2, et0=0.6, prob=0.0, precip=0.02)
    verdict = score.day_verdict(hours, DAY, cfg)
    now_local = datetime(2026, 11, 25, 9, 0, tzinfo=cfg.location.tz)
    text = report.render_report(verdict, cfg, now_local=now_local, hours=hours)
    assert "0,0 mm/h" not in text
    assert "☀️ 09h–11h · 0%" in text


def test_rain_timeline_handles_partial_remaining_hours(cfg, make_hours):
    hours = make_hours(DAY, count=24, vpd=1.2, et0=0.6, prob=0.0, precip=0.0)
    verdict = score.day_verdict(hours, DAY, cfg)
    now_local = datetime(2026, 11, 25, 20, 0, tzinfo=cfg.location.tz)
    text = report.render_report(
        verdict, cfg, evening=True, now_local=now_local, hours=hours
    )
    assert "🌙 20h–22h · 0%" in text
    assert "🌙 22h–24h · 0%" in text
    assert "00h–02h" not in text


def test_evening_report_highlights_tomorrow_and_drops_expired_today_stats(
    cfg, make_hours
):
    today_hours = make_hours(
        DAY,
        count=24,
        vpd=1.2,
        et0=0.6,
        temp=31.0,
        rh=88.0,
        uv=9.0,
        overrides={15: {"gust": 45.0}},
    )
    tomorrow_day = DAY + timedelta(days=1)
    tomorrow_hours = make_hours(
        tomorrow_day, count=24, vpd=1.2, et0=0.6, temp=24.0, rh=55.0, uv=7.0
    )
    verdict = score.day_verdict(today_hours, DAY, cfg)
    tomorrow = score.day_verdict(
        tomorrow_hours,
        tomorrow_day,
        cfg,
        DailyPoint(
            city_code=3656,
            day=tomorrow_day,
            condicao="pn",
            condicao_desc="Parcialmente Nublado",
        ),
    )
    now_local = datetime(2026, 11, 25, 18, 0, tzinfo=cfg.location.tz)
    text = report.render_report(
        verdict,
        cfg,
        tomorrow=tomorrow,
        evening=True,
        now_local=now_local,
        hours=today_hours + tomorrow_hours,
    )
    today_section, tomorrow_section = text.split("🔮", 1)
    assert "💧 " not in today_section
    assert "☀️ UV" not in today_section
    assert "31 °C" not in today_section
    assert "Rajadas previstas" not in today_section
    assert "💧 55%" in tomorrow_section
    assert "☀️ UV 7" in tomorrow_section
    assert "Parcialmente Nublado" in tomorrow_section


def test_evening_tomorrow_rain_note_does_not_say_hoje(cfg, make_hours):
    today_hours = make_hours(DAY, count=24, vpd=1.2, et0=0.6)
    tomorrow_day = DAY + timedelta(days=1)
    tomorrow_hours = make_hours(tomorrow_day, count=24, vpd=1.2, et0=0.6)
    verdict = score.day_verdict(today_hours, DAY, cfg)
    tomorrow = score.day_verdict(
        tomorrow_hours,
        tomorrow_day,
        cfg,
        DailyPoint(
            city_code=3656,
            day=tomorrow_day,
            condicao="ci",
            condicao_desc="Chuvas Isoladas",
        ),
    )
    now_local = datetime(2026, 11, 25, 18, 0, tzinfo=cfg.location.tz)
    text = report.render_report(
        verdict,
        cfg,
        tomorrow=tomorrow,
        evening=True,
        now_local=now_local,
        hours=today_hours + tomorrow_hours,
    )
    _, tomorrow_section = text.split("🔮", 1)
    assert "Chuva prevista; recomenda-se antecipar a recolha" in tomorrow_section
    assert "Chuva prevista hoje" not in tomorrow_section
