import pytest

from clothesline.config import load_config
from clothesline.score import Hour


@pytest.fixture
def cfg():
    return load_config()


@pytest.fixture
def make_hours(cfg):
    def build(  # overrides indexado pelo offset a partir de start_hour
        day,
        start_hour=0,
        count=24,
        *,
        vpd=1.0,
        et0=0.5,
        precip=0.0,
        prob=0.0,
        gust=10.0,
        wind=10.0,
        temp=25.0,
        rh=50.0,
        uv=5.0,
        overrides=None,
    ):
        th = cfg.thresholds
        tz = cfg.location.tz
        from datetime import datetime, timedelta, timezone

        base = datetime.combine(day, datetime.min.time(), tzinfo=tz) + timedelta(
            hours=start_hour
        )
        overrides = overrides or {}
        hours = []
        for offset in range(count):
            local = base + timedelta(hours=offset)
            o = overrides.get(offset, {})
            hours.append(
                Hour(
                    hour=local.astimezone(timezone.utc),
                    local=local,
                    cloud_pct=10.0,
                    temperature_c=o.get("temp", temp),
                    humidity_pct=o.get("rh", rh),
                    precip_mm=o.get("precip", precip),
                    precip_prob_pct=o.get("prob", prob),
                    wind_kmh=o.get("wind", wind),
                    gust_kmh=o.get("gust", gust),
                    uv_index=o.get("uv", uv),
                    vpd_kpa=o.get("vpd", vpd),
                    et0_mm=o.get("et0", et0),
                    is_day=th.day_start_hour <= local.hour < th.day_end_hour,
                    sources=("met_no", "open_meteo"),
                )
            )
        return hours

    return build
