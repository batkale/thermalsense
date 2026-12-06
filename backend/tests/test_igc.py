"""
IGC flight logs as training rows (data/igc.py).

These pin that a log is read the way the feed is labelled: circling from the
turn rate (> 8 deg/s, OGN's threshold on `rot`), vario from the altitude
change across about one circle, and only what _label_for can label kept.
Then that the import puts those rows through the seed's own pipeline, and
imports each log once.
"""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import math
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

import config
import models.thermal_model as tm
from data import igc
from data import meteo_client as mc
from data import terrain_client as tc

START = datetime(2026, 7, 1, 9, 0, 0, tzinfo=timezone.utc)     # 12:00 in Türkiye
LAT0, LON0 = 39.80, 30.10                                        # İnönü

_METEO = {"temp_2m": 20.0, "humidity": 0.5, "wind_speed": 3.0, "wind_dir": 0.0,
          "cape": 800.0, "cin": 5.0, "solar_ghi": 700.0, "temp_850": 10.0,
          "temp_500": -12.0, "lapse_rate": 6.3, "cape_base": 3000,
          "pbl_height": 1500.0, "soil_temp": 22.0}


def _b(t, lat, lon, alt, valid="A", press=None, ext=""):
    la, lo = abs(lat), abs(lon)
    lat_s = f"{int(la):02d}{round((la - int(la)) * 60000):05d}{'N' if lat >= 0 else 'S'}"
    lon_s = f"{int(lo):03d}{round((lo - int(lo)) * 60000):05d}{'E' if lon >= 0 else 'W'}"
    p = int(round(alt - 40 if press is None else press))      # pressure alt, offset like a real QNH
    return f"B{t:%H%M%S}{lat_s}{lon_s}{valid}{p:05d}{int(round(alt)):05d}{ext}"


def _flight(start=START, glide_s=300, circle_s=240, dolphin_s=120, ext_fn=None):
    """
    Straight glide sinking 1 m/s (a true absence), a circle every 20 s climbing
    2.5 m/s (a thermal), then straight and climbing 2 m/s (ambiguous).  One fix
    a second.  Heights stay below the stub weather's thermal top.
    """
    lines = ["AXXX001", f"HFDTE{start:%d%m%y}", "HFPLTPILOTINCHARGE:Test Pilot"]
    if ext_fn:
        lines.append("I013638ENL")
    m_per_deg_lat = 111_320.0
    m_per_deg_lon = 111_320.0 * math.cos(math.radians(LAT0))
    x = y = 0.0
    alt = 1400.0
    t = start
    k = 0

    def put():
        lat = LAT0 + y / m_per_deg_lat
        lon = LON0 + x / m_per_deg_lon
        ext = ext_fn(k) if ext_fn else ""
        lines.append(_b(t, lat, lon, alt, ext=ext))

    for _ in range(glide_s):                       # east at 10 m/s
        put(); x += 10.0; alt -= 1.0; t += timedelta(seconds=1); k += 1
    cx, cy, r = x, y + 40.0, 40.0
    for s in range(circle_s):                      # 18 deg/s, radius 40 m
        a = -math.pi / 2 + 2 * math.pi * s / 20.0
        x, y = cx + r * math.cos(a), cy + r * math.sin(a)
        put(); alt += 2.5; t += timedelta(seconds=1); k += 1
    for _ in range(dolphin_s):                     # north at 12 m/s
        put(); y += 12.0; alt += 2.0; t += timedelta(seconds=1); k += 1
    return "\r\n".join(lines) + "\r\n"


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

def test_parse_reads_date_time_and_coordinates():
    fixes = igc.parse(_flight())
    assert len(fixes) == 300 + 240 + 120
    f = fixes[0]
    assert f.t == START
    assert f.lat == pytest.approx(LAT0, abs=2e-5)
    assert f.lon == pytest.approx(LON0, abs=2e-5)
    assert f.alt_gnss == 1400 and f.alt_press == 1360


def test_parse_drops_invalid_fixes_and_needs_a_date():
    text = _flight(glide_s=20, circle_s=0, dolphin_s=0)
    lines = text.splitlines()
    lines[5] = lines[5][:24] + "V" + lines[5][25:]
    assert len(igc.parse("\n".join(lines))) == 19
    no_date = "\n".join(l for l in lines if not l.startswith("HFDTE"))
    assert igc.parse(no_date) == [], "a guessed date would attach the wrong day's weather"


def test_parse_handles_the_long_hfdte_form_and_southwest():
    text = (f"HFDTEDATE:010726,01\n"
            + _b(START, -33.5, -70.25, 900) + "\n"
            + _b(START + timedelta(seconds=1), -33.5001, -70.2501, 901) + "\n")
    fixes = igc.parse(text)
    assert len(fixes) == 2
    assert fixes[0].lat == pytest.approx(-33.5, abs=2e-5)
    assert fixes[0].lon == pytest.approx(-70.25, abs=2e-5)


def test_a_flight_across_utc_midnight_moves_to_the_next_day():
    late = datetime(2026, 7, 1, 23, 59, 58, tzinfo=timezone.utc)
    text = "HFDTE010726\n" + "\n".join(
        _b(late + timedelta(seconds=s), LAT0, LON0 + s * 1e-4, 1000) for s in range(4))
    ts = [f.t for f in igc.parse(text)]
    assert ts[-1] == datetime(2026, 7, 2, 0, 0, 1, tzinfo=timezone.utc)
    assert ts == sorted(ts)


def test_an_impossible_jump_is_dropped():
    lines = _flight(glide_s=30, circle_s=0, dolphin_s=0).splitlines()
    t = START + timedelta(seconds=10)
    lines[3 + 10] = _b(t, LAT0 + 1.0, LON0, 1390)              # 111 km in a second
    fixes = igc.parse("\n".join(lines))
    assert len(fixes) == 29
    assert max(f.lat for f in fixes) < LAT0 + 0.01


# ---------------------------------------------------------------------------
# Deriving the feed's fields
# ---------------------------------------------------------------------------

def test_a_thermal_is_circling_and_climbing_and_a_glide_is_neither():
    rows = igc.derive(igc.parse(_flight()))
    by_t = {datetime.fromisoformat(r[0]): r for r in rows}
    glide = by_t[START + timedelta(seconds=150)]
    circle = by_t[START + timedelta(seconds=300 + 120)]
    dolphin = by_t[START + timedelta(seconds=300 + 240 + 60)]
    assert glide[5] is False and glide[4] == pytest.approx(-1.0, abs=0.05)
    assert circle[5] is True and circle[4] == pytest.approx(2.5, abs=0.05)
    assert dolphin[5] is False and dolphin[4] == pytest.approx(2.0, abs=0.05)
    assert circle[3] == pytest.approx(1400 - 300 + 120 * 2.5, abs=1), "GNSS altitude, AMSL"


def test_gnss_altitude_is_used_when_there_is_no_pressure_altitude():
    lines = _flight(glide_s=60, circle_s=0, dolphin_s=0).splitlines()
    lines = [l[:25] + "00000" + l[30:] if l.startswith("B") else l for l in lines]
    rows = igc.derive(igc.parse("\n".join(lines)))
    assert rows and all(r[4] == pytest.approx(-1.0, abs=0.05) for r in rows)


def test_a_log_with_no_altitude_gives_nothing():
    lines = _flight(glide_s=60, circle_s=0, dolphin_s=0).splitlines()
    lines = [l[:25] + "0000000000" + l[35:] if l.startswith("B") else l for l in lines]
    assert igc.derive(igc.parse("\n".join(lines))) == []


def test_a_gap_is_never_bridged():
    """Ten minutes without fixes and 500 m higher on the far side: a window
    that reached across would read a climb out of the glide on each side."""
    fixes = igc.parse(_flight(glide_s=60, circle_s=0, dolphin_s=0))
    later = [igc.Fix(f.t + timedelta(minutes=10), f.lat, f.lon + 0.05, f.alt_gnss + 500,
                     f.alt_press + 500, False) for f in fixes]
    rows = igc.derive(fixes + later)
    assert len(rows) == 120
    assert all(r[4] == pytest.approx(-1.0, abs=0.05) for r in rows)


def test_a_log_too_sparse_for_a_window_gives_nothing():
    fixes = igc.parse(_flight(glide_s=300, circle_s=0, dolphin_s=0))[::15]
    assert igc.derive(fixes) == []


# ---------------------------------------------------------------------------
# Training rows
# ---------------------------------------------------------------------------

def test_training_rows_keep_only_labelable_fixes_one_a_minute():
    rows = igc.training_rows(_flight())
    labels = [tm._label_for(bool(c), v) for _, _, _, _, v, c in rows]
    assert None not in labels, "the ambiguous straight climb is never kept"
    assert labels.count(1) >= 3 and labels.count(0) >= 4
    ts = [datetime.fromisoformat(r[0]) for r in rows]
    assert all((b - a).total_seconds() >= 60 for a, b in zip(ts, ts[1:]))
    assert len(rows) <= (300 + 240) // 60 + 1


def test_engine_fixes_are_never_rows():
    text = _flight(ext_fn=lambda k: "850" if 300 <= k < 540 else "020")
    rows = igc.training_rows(text)
    assert rows, "the glide is still there"
    assert all(c == 0 for *_, c in rows), "circling under power is not a thermal"
    # Including the seconds after shutdown, whose window still holds the
    # powered circle (the case the window-wide engine flag exists for).
    t_off = START + timedelta(seconds=540)
    assert all(abs((datetime.fromisoformat(r[0]) - t_off).total_seconds()) > 10
               or r[5] == 0 for r in rows)


def test_the_pilot_name_does_not_reach_the_rows():
    assert "Test Pilot" not in repr(igc.training_rows(_flight()))


# ---------------------------------------------------------------------------
# The import
# ---------------------------------------------------------------------------

@pytest.fixture
def stubs(monkeypatch):
    monkeypatch.setattr(tm, "_SEED_PACE_S", 0.0)
    weather_for = []

    async def range_f(lat, lon, dts):
        return 0

    async def hist_f(lat, lon, dt, strict=False):
        weather_for.append(dt)
        return dict(_METEO)

    async def terrain(lat, lon, radius=None, strict=False):
        return np.full(tc.grid_shape(), 800.0)

    monkeypatch.setattr(mc, "fetch_meteo_historical_range", range_f)
    monkeypatch.setattr(mc, "fetch_meteo_historical", hist_f)
    monkeypatch.setattr(tc, "fetch_elevation_grid", terrain)
    return weather_for


async def test_import_adds_rows_through_the_seed_pipeline_and_marks_the_file(stubs):
    d = config.IGC_DIR
    d.mkdir(parents=True)
    (d / "flight1.igc").write_text(_flight(), encoding="ascii")
    m = tm.ThermalModel()
    out = await igc.import_pending(m, d, max_files=5)
    assert out["files"] == 1 and out["rows"] > 0
    assert out["added"] == out["rows"] == len(m._buffer_X)
    assert set(m._buffer_y) == {0, 1}
    assert min(np.array(m._buffer_X)[:, 21]) >= tm._MIN_SAMPLE_AGL
    assert all(dt.date() == START.date() for dt in stubs), "weather for the log's own day"
    assert out["pending_files"] == 0
    assert igc.status(d) == {"imported_files": 1, "imported_rows": out["rows"],
                             "pending_files": 0}

    again = await igc.import_pending(m, d, max_files=5)
    assert again["files"] == 0 and len(m._buffer_X) == out["added"], "imported once"


async def test_the_same_log_under_another_name_is_not_imported_twice(stubs):
    d = config.IGC_DIR
    d.mkdir(parents=True)
    (d / "a.igc").write_text(_flight(), encoding="ascii")
    m = tm.ThermalModel()
    await igc.import_pending(m, d, max_files=5)
    (d / "copy of a.IGC").write_text(_flight(), encoding="ascii")
    assert igc.pending(d) == []


async def test_a_batch_takes_at_most_max_files(stubs):
    d = config.IGC_DIR
    d.mkdir(parents=True)
    for i in range(3):
        (d / f"f{i}.igc").write_text(_flight(start=START + timedelta(days=i)), encoding="ascii")
    m = tm.ThermalModel()
    out = await igc.import_pending(m, d, max_files=2)
    assert out["files"] == 2 and out["pending_files"] == 1


async def test_a_night_flight_adds_nothing(stubs, monkeypatch):
    async def dark(lat, lon, dt, strict=False):
        return {**_METEO, "solar_ghi": 0.0}
    monkeypatch.setattr(mc, "fetch_meteo_historical", dark)
    d = config.IGC_DIR
    d.mkdir(parents=True)
    (d / "night.igc").write_text(_flight(), encoding="ascii")
    m = tm.ThermalModel()
    out = await igc.import_pending(m, d, max_files=5)
    assert out["added"] == 0 and out["skipped_dark"] == out["rows"] > 0


async def test_missing_weather_is_skipped_not_invented(stubs, monkeypatch):
    async def none(lat, lon, dt, strict=False):
        assert strict, "anything that trains fetches strictly"
        return None
    monkeypatch.setattr(mc, "fetch_meteo_historical", none)
    d = config.IGC_DIR
    d.mkdir(parents=True)
    (d / "old.igc").write_text(_flight(), encoding="ascii")
    m = tm.ThermalModel()
    out = await igc.import_pending(m, d, max_files=5)
    assert out["added"] == 0 and out["skipped_no_meteo"] == out["rows"]


async def test_the_job_does_nothing_without_files_and_fits_after_an_import(stubs, monkeypatch):
    import main
    assert await main._igc_import_job() is None
    assert main._igc_status() == {"imported_files": 0, "imported_rows": 0, "pending_files": 0}

    fits = []

    async def fake_retrain():
        fits.append(1)
    monkeypatch.setattr(main.model, "retrain", fake_retrain)
    monkeypatch.setattr(main.model, "_buffer_X", [])
    monkeypatch.setattr(main.model, "_buffer_y", [])
    monkeypatch.setattr(main.model, "_save_buffer", lambda: None)
    config.IGC_DIR.mkdir(parents=True)
    (config.IGC_DIR / "f.igc").write_text(_flight(), encoding="ascii")
    out = await main._igc_import_job()
    assert out["added"] > 0 and fits == [1]
    assert main.model.last_igc_import["added"] == out["added"]
    assert "f.igc" not in repr(main.model.last_igc_import), "names stay on the node"


# ---------------------------------------------------------------------------
# Movebank exports (data/movebank.py)
# ---------------------------------------------------------------------------

def _movebank_csv(every=1, animals=("stork-1",), hidden=()):
    from data import igc as _igc
    fixes = _igc.parse(_flight())[::every]
    lines = ["event-id,visible,timestamp,location-long,location-lat,height-above-ellipsoid,"
             "individual-local-identifier"]
    k = 0
    for a in animals:
        for f in fixes:
            vis = "false" if k in hidden else "true"
            lines.append(f"{k},{vis},{f.t:%Y-%m-%d %H:%M:%S.000},{f.lon:.7f},{f.lat:.7f},"
                         f"{f.alt_gnss:.1f},{a}")
            k += 1
    return "\n".join(lines) + "\n"


def test_a_burst_mode_stork_gives_the_same_rows_as_a_logger():
    from data import movebank
    rows = movebank.training_rows(_movebank_csv())
    ref = igc.training_rows(_flight())
    assert [(r[0], r[4], r[5]) for r in rows] == [(r[0], r[4], r[5]) for r in ref], \
        "same fixes, same times, varios and labels"
    assert np.allclose([r[1:4] for r in rows], [r[1:4] for r in ref], atol=1e-6), \
        "positions differ only by the export's 7 decimals"


def test_a_tag_that_fixes_every_ten_minutes_gives_nothing():
    from data import movebank
    assert movebank.training_rows(_movebank_csv(every=600)) == []


def test_animals_are_separate_tracks_and_hidden_fixes_are_dropped():
    from data import movebank
    two = movebank.tracks(_movebank_csv(animals=("a", "b")))
    assert len(two) == 2 and all(len(t) == 660 for t in two)
    one = movebank.tracks(_movebank_csv(hidden=set(range(0, 660, 2))))
    assert sum(len(t) for t in one) == 330


def test_a_csv_that_is_not_movebank_is_unreadable_not_guessed(stubs):
    d = config.IGC_DIR
    d.mkdir(parents=True)
    (d / "random.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    out = asyncio_run_import(d)
    assert out["unreadable_files"] == 1 and out["rows"] == 0


async def test_import_takes_movebank_exports_too(stubs):
    d = config.IGC_DIR
    d.mkdir(parents=True)
    (d / "study_123_storks.csv").write_text(_movebank_csv(), encoding="utf-8")
    m = tm.ThermalModel()
    out = await igc.import_pending(m, d, max_files=5)
    assert out["files"] == 1 and out["added"] > 0 and set(m._buffer_y) == {0, 1}


def asyncio_run_import(d):
    import asyncio
    return asyncio.run(igc.import_pending(tm.ThermalModel(), d, max_files=5))


def test_the_dry_run_writes_only_its_csv(tmp_path, capsys):
    f = tmp_path / "f.igc"
    f.write_text(_flight(), encoding="ascii")
    out = tmp_path / "rows.csv"
    assert igc._dry_run([str(f)], 60.0, str(out)) == 0
    assert "positive 5, negative 5" in capsys.readouterr().out
    assert len(out.read_text(encoding="utf-8").splitlines()) == 11
    assert sorted(p.name for p in tmp_path.iterdir()) == ["f.igc", "rows.csv"], "no ledger"
