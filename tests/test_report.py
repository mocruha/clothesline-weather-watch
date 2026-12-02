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
    assert "janela 08h–15h" in text
    assert "Previsão: Chuvas Isoladas" in text
    for forbidden in ("fontes", "CPTEC", "Open-Meteo", "MET Norway"):
        assert forbidden not in text
    assert "(rajada 10 km/h)" in text
    assert "☀️ UV 5" in text and "UV 5,0" not in text
    assert text.count("💨 vento") == 2
    assert text.count("🌧️ chuva: prob máx") == 2
    assert text.count("💧 umidade") == 1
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
    assert "nenhuma janela boa no resto do dia" in text
    assert f"Score do dia {verdict.score}/100" in text
    assert "08h–15h" not in text


def test_evening_report_keeps_window_that_still_runs(cfg, make_hours):
    overrides = {i: {"prob": 45.0} for i in list(range(0, 17)) + list(range(20, 24))}
    hours = make_hours(DAY, count=24, vpd=1.2, et0=0.5, overrides=overrides)
    verdict = score.day_verdict(hours, DAY, cfg)
    now_local = datetime(2026, 11, 25, 16, 30, tzinfo=cfg.location.tz)
    text = report.render_report(verdict, cfg, evening=True, now_local=now_local)
    assert "fim de tarde" in text
    assert "janela 17h–20h" in text


def test_report_renders_midnight_window_end_as_24h(cfg, make_hours):
    # 24h boas, eta 3h: janela 00h->24h, pendurar até 21h, seca até 24h
    hours = make_hours(DAY, count=24, vpd=1.2, et0=0.5)
    verdict = score.day_verdict(hours, DAY, cfg)
    text = report.render_report(verdict, cfg)
    assert "janela 00h–24h" in text
    assert "janela 00h–24h (madrugada)" not in text
    assert "pendure até 21h para secar até 24h" in text
    assert "00h–00h" not in text


def test_long_window_recommends_only_the_hang_deadline(cfg, make_hours):
    # janela 11h–24h, eta 3h: o único prazo mostrado é 21h (o fim da janela é 24h)
    hours = make_hours(DAY, start_hour=11, count=13, vpd=1.2, et0=0.5)
    verdict = score.day_verdict(hours, DAY, cfg)
    text = report.render_report(verdict, cfg)
    assert "janela 11h–24h" in text
    assert "pendure até 21h para secar até 24h" in text
    assert "pendure 11h" not in text


def test_cptec_showers_lock_shows_disagreement(cfg, make_hours):
    hours = make_hours(DAY, count=24, vpd=1.2, et0=0.6)
    cptec = DailyPoint(
        city_code=3656, day=DAY, condicao="pc", condicao_desc="Pancadas de Chuva"
    )
    verdict = score.day_verdict(hours, DAY, cfg, cptec)
    text = report.render_report(verdict, cfg)
    assert "🌦️ Previsão: Pancadas de Chuva" in text
    assert "modelos horários" not in text
    assert text.startswith("🌧️")


def test_report_marks_drying_after_midnight_as_madrugada(cfg, make_hours):
    hours = make_hours(DAY, start_hour=21, count=6, vpd=1.2, et0=0.25)
    verdict = score.day_verdict(hours, DAY, cfg)
    text = report.render_report(verdict, cfg)
    assert "21h–03h (madrugada)" in text
    assert "pendure até 21h para secar até 03h" in text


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
    assert "rajada —" not in text
    assert "umidade —" not in text
    assert "UV —" not in text
    assert "💨 vento 10 km/h" in text


def test_report_omits_zero_rain_peak(cfg, make_hours):
    hours = make_hours(DAY, count=24, vpd=1.2, et0=0.6)
    verdict = score.day_verdict(hours, DAY, cfg)
    text = report.render_report(verdict, cfg)
    assert "pico 0,0 mm/h" not in text
    assert "prob máx 0%" in text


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
    assert text.index("janela 11h–13h") < text.index("janela 06h–09h")


def test_today_notes_stay_in_today_section(cfg, make_hours):
    hours = make_hours(DAY, count=24, vpd=1.2, et0=0.6, overrides={15: {"gust": 45.0}})
    verdict = score.day_verdict(hours, DAY, cfg)
    text = report.render_report(
        verdict, cfg, tomorrow=tomorrow_verdict(cfg, make_hours)
    )
    assert "rajadas de 45 km/h" in text
    assert text.index("⚠️") < text.index("🔮")
