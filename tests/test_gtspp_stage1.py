"""Tests for datashop_toolbox.gtspp_stage1 (GTSPP Stage 1 QC: tests 1.1 to 1.6).

The module is imported as a namespace on purpose: it defines functions named ``test_1_*`` and an enum called
``Test``, which pytest would otherwise try to collect as tests if they were imported by name.
"""

import math
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import xarray as xr

from datashop_toolbox import gtspp_stage1 as g1

QF = g1.QF
NOW = datetime(2024, 1, 1, 12, 0)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
class FakeBathymetry:
    """Bathymetry stub: returns a fixed depth (m, positive down) or a callable's result."""

    def __init__(self, depth):
        self.depth = depth
        self.calls = []

    def depth_at(self, lat, lon):
        self.calls.append((lat, lon))
        return self.depth(lat, lon) if callable(self.depth) else self.depth


def make_obs(**overrides):
    obs = {"year": 2020, "month": 5, "day": 24, "hour": 10, "minute": 30, "second": 0}
    obs.update(overrides)
    return obs


def make_station(**overrides) -> g1.Station:
    values = {
        "source": "CTD_X_001.ODF",
        "platform": "PLATFORM A",
        "cruise_number": "X",
        "event_number": "001",
        "data_type": "CTD",
        "obs": make_obs(),
        "latitude": 44.0,
        "longitude": -63.0,
        "sounding": None,
    }
    values.update(overrides)
    return g1.Station(**values)


def make_cfg(**overrides) -> g1.Stage1Config:
    values = {"known_platforms": {"PLATFORM A"}, "now": NOW, "max_speed_knots": {}}
    values.update(overrides)
    return g1.Stage1Config(**values)


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------
class TestEnums:
    def test_quality_flag_values_follow_ioc_scheme(self):
        assert [int(q) for q in (QF.UNCHECKED, QF.GOOD, QF.PROBABLY_GOOD, QF.DOUBTFUL, QF.ERRONEOUS, QF.CHANGED, QF.MISSING)] == [
            0, 1, 2, 3, 4, 5, 9,
        ]

    def test_test_flags_are_distinct_bits(self):
        values = [t.value for t in g1.Test if t.value]
        assert values == [1, 2, 4, 8, 16, 32]

    def test_bad_flags(self):
        assert set(g1.BAD) == {QF.ERRONEOUS, QF.MISSING}


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------
class TestNorm:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("  'capt  jacques cartier' ", "CAPT JACQUES CARTIER"),
            ('"ccgs hudson"', "CCGS HUDSON"),
            ("a\tb", "A B"),
            ("", None),
            ("   ", None),
            ("''", None),
            (None, None),
            (12, "12"),
        ],
    )
    def test_norm(self, raw, expected):
        assert g1._norm(raw) == expected


class TestToFloat:
    @pytest.mark.parametrize(
        ("raw", "expected"), [("1.5", 1.5), (" '2.5' ", 2.5), (3, 3.0), (-0.0, -0.0), ("1e3", 1000.0)]
    )
    def test_valid(self, raw, expected):
        assert g1._to_float(raw) == expected

    @pytest.mark.parametrize("raw", [None, "", "abc", "nan", float("nan"), float("inf"), "inf", [1]])
    def test_invalid_gives_none(self, raw):
        assert g1._to_float(raw) is None


class TestParseDatetimeParts:
    def test_odf_format_with_quotes_and_fraction(self):
        assert g1.parse_datetime_parts("'24-MAY-2023 10:15:30.50'") == {
            "year": 2023, "month": 5, "day": 24, "hour": 10, "minute": 15, "second": 30,
        }

    def test_odf_format_is_case_insensitive_and_seconds_optional(self):
        parts = g1.parse_datetime_parts("4-may-2023 1:05")
        assert parts == {"year": 2023, "month": 5, "day": 4, "hour": 1, "minute": 5, "second": 0}

    def test_hour_24_is_parsed_not_rejected(self):
        assert g1.parse_datetime_parts("24-MAY-2023 24:00:00.00")["hour"] == 24

    def test_iso_format(self):
        assert g1.parse_datetime_parts("2023-05-24T10:15:30Z") == {
            "year": 2023, "month": 5, "day": 24, "hour": 10, "minute": 15, "second": 30,
        }
        assert g1.parse_datetime_parts("2023-05-24 10:15")["minute"] == 15

    def test_datetime_and_timestamp_objects(self):
        expected = {"year": 2023, "month": 5, "day": 24, "hour": 10, "minute": 15, "second": 30}
        assert g1.parse_datetime_parts(datetime(2023, 5, 24, 10, 15, 30)) == expected
        assert g1.parse_datetime_parts(pd.Timestamp("2023-05-24 10:15:30")) == expected

    def test_odf_null_date_gives_none(self):
        assert g1.parse_datetime_parts("17-NOV-1858 00:00:00.00") is None

    @pytest.mark.parametrize("raw", [None, "", "garbage", "24-XXX-2023 10:00:00.00", "2023/05/24 10:00"])
    def test_unparseable_gives_none(self, raw):
        assert g1.parse_datetime_parts(raw) is None


class TestToDatetime:
    def test_valid(self):
        assert g1._to_datetime(make_obs(second=5)) == datetime(2020, 5, 24, 10, 30, 5)

    def test_second_is_optional(self):
        obs = make_obs()
        del obs["second"]
        assert g1._to_datetime(obs) == datetime(2020, 5, 24, 10, 30)

    @pytest.mark.parametrize("obs", [None, {}, make_obs(month=13), make_obs(day=31, month=4), {"year": 2020}])
    def test_invalid_gives_none(self, obs):
        assert g1._to_datetime(obs) is None


class TestDaysInMonth:
    @pytest.mark.parametrize(
        ("year", "month", "days"),
        [(2023, 2, 28), (2024, 2, 29), (1900, 2, 28), (2000, 2, 29), (2023, 4, 30), (2023, 12, 31)],
    )
    def test_valid(self, year, month, days):
        assert g1._days_in_month(year, month) == days

    @pytest.mark.parametrize(("year", "month"), [(2023, 0), (2023, 13), (0, 5), (10000, 5)])
    def test_out_of_range_returns_31(self, year, month):
        assert g1._days_in_month(year, month) == 31


class TestHaversine:
    def test_same_point_is_zero(self):
        assert g1.haversine_m(44.0, -63.0, 44.0, -63.0) == 0.0

    def test_one_degree_of_latitude(self):
        assert g1.haversine_m(0.0, 0.0, 1.0, 0.0) == pytest.approx(111_195, rel=1e-3)

    def test_one_degree_of_longitude_shrinks_with_latitude(self):
        equator = g1.haversine_m(0.0, 0.0, 0.0, 1.0)
        at_60 = g1.haversine_m(60.0, 0.0, 60.0, 1.0)
        assert at_60 == pytest.approx(equator * 0.5, rel=1e-3)

    def test_antipodal_points_are_half_the_circumference(self):
        assert g1.haversine_m(0.0, 0.0, 0.0, 180.0) == pytest.approx(math.pi * 6371008.8)

    def test_symmetry(self):
        a = g1.haversine_m(44.6, -63.6, 47.5, -52.7)
        b = g1.haversine_m(47.5, -52.7, 44.6, -63.6)
        assert a == pytest.approx(b)

    def test_halifax_to_st_johns_is_about_897_km(self):
        assert g1.haversine_m(44.65, -63.57, 47.56, -52.71) / 1000 == pytest.approx(897, abs=5)


# ---------------------------------------------------------------------------
# Config and Station
# ---------------------------------------------------------------------------
class TestStage1Config:
    def test_defaults_when_given_explicit_lookups(self):
        cfg = make_cfg()
        assert cfg.unknown_platform_flag is QF.DOUBTFUL
        assert cfg.land_flag is QF.DOUBTFUL
        assert cfg.date_flag is QF.ERRONEOUS
        assert cfg.sounding_tolerance == 0.1
        assert cfg.sounding_null_values == (-99.0,)
        assert cfg.apply_rollover is True
        assert cfg.bathymetry is None

    def test_now_utc_naive_is_returned_unchanged(self):
        assert make_cfg(now=datetime(2024, 1, 1, 12, 0)).now_utc() == datetime(2024, 1, 1, 12, 0)

    def test_now_utc_converts_aware_datetimes_to_naive_utc(self):
        halifax = timezone(timedelta(hours=-4))
        assert make_cfg(now=datetime(2024, 1, 1, 8, 0, tzinfo=halifax)).now_utc() == datetime(2024, 1, 1, 12, 0)

    def test_now_utc_defaults_to_current_time(self):
        before = datetime.now(UTC).replace(tzinfo=None)
        value = make_cfg(now=None).now_utc()
        assert before <= value <= datetime.now(UTC).replace(tzinfo=None)
        assert value.tzinfo is None

    def test_missing_platforms_csv_falls_back_to_empty_known_platforms(self, monkeypatch, tmp_path):
        monkeypatch.setattr(g1, "_platforms_csv_path", lambda: tmp_path / "missing.csv")
        assert g1._default_known_platforms() == set()
        assert g1._default_max_speeds() == {}


class TestStation:
    def test_new_station_has_unchecked_flags_and_no_tests(self):
        s = g1.Station()
        assert all(flag is QF.UNCHECKED for flag in s.flags.values())
        assert set(s.flags) == set(g1.FLAG_KEYS)
        assert s.performed == s.failed == s.ran == g1.Test.NONE

    def test_flags_are_not_shared_between_stations(self):
        a, b = g1.Station(), g1.Station()
        a.flags["platform"] = QF.GOOD
        assert b.flags["platform"] is QF.UNCHECKED

    def test_fail_sets_bit_and_records_message(self):
        s = g1.Station()
        s.fail(g1.Test.LOCATION, "bad lat")
        s.fail(g1.Test.SPEED, "too fast")
        assert s.failed == g1.Test.LOCATION | g1.Test.SPEED
        assert s.messages == ["[LOCATION] bad lat", "[SPEED] too fast"]

    def test_any_bad(self):
        s = g1.Station()
        s.flags["year"] = QF.GOOD
        assert not s.any_bad("year", "month")
        s.flags["month"] = QF.MISSING
        assert s.any_bad("year", "month")

    def test_platform_key_is_normalised(self):
        assert g1.Station(platform=" 'capt x' ").platform_key == "CAPT X"

    def test_when_uses_obs_unless_date_flagged_bad(self):
        s = make_station()
        assert s.when == datetime(2020, 5, 24, 10, 30)
        s.flags["day"] = QF.ERRONEOUS
        assert s.when is None

    def test_position_ok(self):
        s = make_station()
        assert s.position_ok
        s.flags["latitude"] = QF.ERRONEOUS
        assert not s.position_ok
        assert not g1.Station(latitude=None, longitude=1.0).position_ok

    def test_hex_codes(self):
        s = g1.Station()
        s.performed = g1.Test.PLATFORM_ID | g1.Test.DATE_TIME | g1.Test.LOCATION | g1.Test.SOUNDING
        s.failed = g1.Test.SPEED | g1.Test.SOUNDING
        assert s.qcp_hex == "27"
        assert s.qcf_hex == "30"
        assert g1.Station().qcf_hex == "0"

    def test_label(self):
        assert make_station().label == "CTD_X_001"
        assert g1.Station(source="/data/some_file.ODF").label == "some_file.ODF"


# ---------------------------------------------------------------------------
# Test 1.1 platform identification
# ---------------------------------------------------------------------------
class TestPlatformId:
    def test_known_platform_is_good(self):
        s = make_station(platform="platform a")  # matching ignores case
        g1.test_1_1_platform_id([s], make_cfg())
        assert s.flags["platform"] is QF.GOOD
        assert s.performed & g1.Test.PLATFORM_ID
        assert not s.failed

    def test_missing_platform_is_missing_and_fails(self):
        s = make_station(platform=None)
        g1.test_1_1_platform_id([s], make_cfg())
        assert s.flags["platform"] is QF.MISSING
        assert s.failed & g1.Test.PLATFORM_ID

    def test_unknown_single_occurrence_uses_configured_flag(self):
        s = make_station(platform="MYSTERY SHIP")
        g1.test_1_1_platform_id([s], make_cfg())
        assert s.flags["platform"] is QF.DOUBTFUL
        assert s.failed & g1.Test.PLATFORM_ID

    def test_unknown_flag_is_configurable(self):
        s = make_station(platform="MYSTERY SHIP")
        g1.test_1_1_platform_id([s], make_cfg(unknown_platform_flag=QF.ERRONEOUS))
        assert s.flags["platform"] is QF.ERRONEOUS

    def test_unknown_platform_repeated_in_file_is_accepted_with_note(self):
        stations = [make_station(platform="MYSTERY SHIP"), make_station(platform="mystery ship")]
        g1.test_1_1_platform_id(stations, make_cfg())
        assert all(s.flags["platform"] is QF.GOOD for s in stations)
        assert not any(s.failed for s in stations)
        assert any("occurs 2x" in m for s in stations for m in s.messages)


# ---------------------------------------------------------------------------
# Test 1.2 date and time
# ---------------------------------------------------------------------------
def run_date_test(cfg=None, **obs_overrides):
    s = make_station(obs=make_obs(**obs_overrides))
    g1.test_1_2_date_time(s, cfg or make_cfg())
    return s


class TestDateTime:
    def test_valid_date_is_all_good(self):
        s = run_date_test()
        assert [s.flags[k] for k in g1.DATE_PARTS] == [QF.GOOD] * 5
        assert not s.failed
        assert s.performed & g1.Test.DATE_TIME

    @pytest.mark.parametrize("obs", [None, {}, {"year": 2020, "month": 5, "day": 1, "hour": 1, "minute": None}])
    def test_missing_date_flags_every_part_missing(self, obs):
        s = make_station(obs=obs)
        g1.test_1_2_date_time(s, make_cfg())
        assert all(s.flags[k] is QF.MISSING for k in g1.DATE_PARTS)
        assert s.failed & g1.Test.DATE_TIME

    def test_year_in_future(self):
        s = run_date_test(year=2025)
        assert s.flags["year"] is QF.ERRONEOUS
        assert s.failed & g1.Test.DATE_TIME

    def test_month_out_of_range(self):
        s = run_date_test(month=13)
        assert s.flags["month"] is QF.ERRONEOUS

    def test_month_in_future_within_current_year(self):
        s = run_date_test(year=2024, month=2, day=1)
        assert s.flags["year"] is QF.GOOD
        assert s.flags["month"] is QF.ERRONEOUS

    @pytest.mark.parametrize(("year", "month", "day"), [(2021, 4, 31), (2023, 2, 29), (2020, 2, 30)])
    def test_impossible_day_for_month(self, year, month, day):
        s = run_date_test(year=year, month=month, day=day)
        assert s.flags["day"] is QF.ERRONEOUS

    def test_leap_day_is_accepted(self):
        s = run_date_test(year=2020, month=2, day=29)
        assert s.flags["day"] is QF.GOOD

    def test_date_later_today_is_flagged_by_hour(self):
        s = run_date_test(year=2024, month=1, day=1, hour=13, minute=0)
        assert s.flags["day"] is QF.GOOD
        assert s.flags["hour"] is QF.ERRONEOUS

    def test_minute_later_this_hour_is_flagged(self):
        s = run_date_test(year=2024, month=1, day=1, hour=12, minute=30)
        assert s.flags["hour"] is QF.GOOD
        assert s.flags["minute"] is QF.ERRONEOUS

    def test_hour_and_minute_ranges(self):
        assert run_date_test(hour=25).flags["hour"] is QF.ERRONEOUS
        assert run_date_test(minute=75).flags["minute"] is QF.ERRONEOUS

    def test_hour_24_rolls_over_to_next_day_and_is_flagged_changed(self):
        s = run_date_test(day=24, hour=24, minute=0)
        assert s.obs["day"] == 25
        assert s.obs["hour"] == 0
        assert s.flags["day"] is QF.CHANGED
        assert s.flags["hour"] is QF.CHANGED
        assert s.flags["year"] is QF.GOOD
        assert s.original == {"day": 24, "hour": 24}
        assert not s.failed

    def test_minute_60_rolls_over_into_next_hour(self):
        s = run_date_test(hour=10, minute=60)
        assert (s.obs["hour"], s.obs["minute"]) == (11, 0)
        assert s.flags["hour"] is QF.CHANGED
        assert s.flags["minute"] is QF.CHANGED
        assert s.original == {"hour": 10, "minute": 60}

    def test_rollover_across_year_end(self):
        s = run_date_test(year=2019, month=12, day=31, hour=24, minute=0)
        assert (s.obs["year"], s.obs["month"], s.obs["day"]) == (2020, 1, 1)
        assert s.flags["year"] is QF.CHANGED
        assert s.flags["month"] is QF.CHANGED

    def test_rollover_can_be_disabled(self):
        s = run_date_test(cfg=make_cfg(apply_rollover=False), hour=24)
        assert s.obs["hour"] == 24
        assert s.flags["hour"] is QF.ERRONEOUS

    def test_bad_month_propagates_to_later_parts(self):
        s = run_date_test(month=13)
        assert s.flags["day"] is QF.ERRONEOUS or s.flags["day"] is QF.GOOD  # day check does not depend on month range
        assert s.flags["hour"] is QF.ERRONEOUS  # an earlier part is bad
        assert s.flags["minute"] is QF.ERRONEOUS

    def test_date_flag_is_configurable(self):
        s = run_date_test(cfg=make_cfg(date_flag=QF.DOUBTFUL), year=2025)
        assert s.flags["year"] is QF.DOUBTFUL

    def test_realtime_old_observation_gets_old_realtime_flag(self):
        cfg = make_cfg(realtime=True, old_realtime_flag=QF.DOUBTFUL)
        s = run_date_test(cfg=cfg, year=2023, month=11, day=1)
        assert s.flags["day"] is QF.DOUBTFUL
        assert s.failed & g1.Test.DATE_TIME

    def test_realtime_recent_observation_is_fine(self):
        cfg = make_cfg(realtime=True, old_realtime_flag=QF.DOUBTFUL)
        s = run_date_test(cfg=cfg, year=2023, month=12, day=25)
        assert s.flags["day"] is QF.GOOD
        assert not s.failed

    def test_realtime_check_needs_both_switches(self):
        s = run_date_test(cfg=make_cfg(realtime=True), year=2023, month=11, day=1)
        assert s.flags["day"] is QF.GOOD


# ---------------------------------------------------------------------------
# Test 1.3 location
# ---------------------------------------------------------------------------
def run_location_test(cfg=None, **overrides):
    s = make_station(**overrides)
    g1.test_1_3_location(s, cfg or make_cfg())
    return s


class TestLocation:
    def test_valid_position(self):
        s = run_location_test()
        assert s.flags["latitude"] is QF.GOOD
        assert s.flags["longitude"] is QF.GOOD
        assert not s.failed
        assert s.performed & g1.Test.LOCATION

    @pytest.mark.parametrize("lat", [90.0, -90.0, 0.0])
    def test_latitude_limits_inclusive(self, lat):
        assert run_location_test(latitude=lat).flags["latitude"] is QF.GOOD

    @pytest.mark.parametrize("lat", [90.01, -91.0])
    def test_latitude_out_of_range(self, lat):
        s = run_location_test(latitude=lat)
        assert s.flags["latitude"] is QF.ERRONEOUS
        assert s.failed & g1.Test.LOCATION

    def test_missing_latitude_and_longitude(self):
        s = run_location_test(latitude=None, longitude=None)
        assert s.flags["latitude"] is QF.MISSING
        assert s.flags["longitude"] is QF.MISSING

    def test_longitude_0_360_is_converted(self):
        s = run_location_test(longitude=297.0)
        assert s.longitude == -63.0
        assert s.original == {"longitude": 297.0}
        assert s.flags["longitude"] is QF.GOOD
        assert any("converted" in m for m in s.messages)

    def test_longitude_conversion_can_be_disabled(self):
        s = run_location_test(cfg=make_cfg(convert_lon_0_360=False), longitude=297.0)
        assert s.longitude == 297.0
        assert s.flags["longitude"] is QF.ERRONEOUS

    def test_longitude_180_is_not_converted(self):
        assert run_location_test(longitude=180.0).longitude == 180.0

    def test_longitude_above_360_is_erroneous(self):
        s = run_location_test(longitude=400.0)
        assert s.flags["longitude"] is QF.ERRONEOUS

    def test_position_flag_is_configurable(self):
        s = run_location_test(cfg=make_cfg(position_flag=QF.DOUBTFUL), latitude=95.0)
        assert s.flags["latitude"] is QF.DOUBTFUL


# ---------------------------------------------------------------------------
# Tests 1.4 (position on land) and 1.6 (impossible sounding)
# ---------------------------------------------------------------------------
def located(**overrides) -> g1.Station:
    """A station that has already passed the location test (as in run_stage1)."""
    s = make_station(**overrides)
    g1.test_1_3_location(s, make_cfg())
    return s


class TestSoundingHelpers:
    def test_sounding_value_ignores_null_values_and_none(self):
        cfg = make_cfg()
        assert g1._sounding_value(make_station(sounding=None), cfg) is None
        assert g1._sounding_value(make_station(sounding=-99.0), cfg) is None
        assert g1._sounding_value(make_station(sounding=250.0), cfg) == 250.0

    def test_sounding_null_values_are_configurable(self):
        cfg = make_cfg(sounding_null_values=(-999.0,))
        assert g1._sounding_value(make_station(sounding=-999.0), cfg) is None
        assert g1._sounding_value(make_station(sounding=-99.0), cfg) == -99.0

    @pytest.mark.parametrize(("sounding", "depth", "tol", "ok"), [(100, 100, 0.1, True), (109, 100, 0.1, True),
                                                                 (111, 100, 0.1, False), (89, 100, 0.1, False)])
    def test_sounding_agrees(self, sounding, depth, tol, ok):
        assert g1._sounding_agrees(sounding, depth, tol) is ok


class TestPositionOnLand:
    def test_no_bathymetry_means_test_is_skipped(self):
        s = located()
        g1.test_1_4_position_on_land(s, make_cfg())
        assert not s.performed & g1.Test.ON_LAND

    def test_ocean_position_passes(self):
        s = located()
        g1.test_1_4_position_on_land(s, make_cfg(bathymetry=FakeBathymetry(500.0)))
        assert s.performed & g1.Test.ON_LAND
        assert not s.failed
        assert s.flags["latitude"] is QF.GOOD

    @pytest.mark.parametrize("depth", [0.0, -120.0])
    def test_land_position_is_flagged(self, depth):
        s = located()
        g1.test_1_4_position_on_land(s, make_cfg(bathymetry=FakeBathymetry(depth)))
        assert s.failed & g1.Test.ON_LAND
        assert s.flags["latitude"] is QF.DOUBTFUL
        assert s.flags["longitude"] is QF.DOUBTFUL
        assert any("on land" in m for m in s.messages)

    def test_land_flag_is_configurable(self):
        s = located()
        g1.test_1_4_position_on_land(s, make_cfg(bathymetry=FakeBathymetry(-5.0), land_flag=QF.ERRONEOUS))
        assert s.flags["latitude"] is QF.ERRONEOUS

    def test_unknown_depth_skips_the_test(self):
        s = located()
        g1.test_1_4_position_on_land(s, make_cfg(bathymetry=FakeBathymetry(None)))
        assert not s.performed & g1.Test.ON_LAND

    def test_not_run_when_position_is_bad(self):
        bathy = FakeBathymetry(500.0)
        s = located(latitude=95.0)
        g1.test_1_4_position_on_land(s, make_cfg(bathymetry=bathy))
        assert bathy.calls == []

    def test_disagreeing_sounding_is_flagged(self):
        s = located(sounding=1000.0)
        s.flags["sounding"] = QF.GOOD
        g1.test_1_4_position_on_land(s, make_cfg(bathymetry=FakeBathymetry(500.0)))
        assert s.flags["sounding"] is QF.DOUBTFUL
        assert s.failed & g1.Test.ON_LAND

    def test_sounding_already_bad_is_left_alone(self):
        s = located(sounding=1000.0)
        s.flags["sounding"] = QF.ERRONEOUS
        g1.test_1_4_position_on_land(s, make_cfg(bathymetry=FakeBathymetry(500.0)))
        assert s.flags["sounding"] is QF.ERRONEOUS
        assert not s.failed


class TestImpossibleSounding:
    def test_no_bathymetry_does_nothing(self):
        s = located(sounding=500.0)
        g1.test_1_6_impossible_sounding(s, make_cfg())
        assert s.flags["sounding"] is QF.UNCHECKED
        assert not s.performed & g1.Test.SOUNDING

    def test_matching_sounding_is_good(self):
        s = located(sounding=505.0)
        g1.test_1_6_impossible_sounding(s, make_cfg(bathymetry=FakeBathymetry(500.0)))
        assert s.flags["sounding"] is QF.GOOD
        assert s.performed & g1.Test.SOUNDING

    def test_mismatching_sounding_is_flagged_and_fails(self):
        s = located(sounding=900.0)
        g1.test_1_6_impossible_sounding(s, make_cfg(bathymetry=FakeBathymetry(500.0)))
        assert s.flags["sounding"] is QF.DOUBTFUL
        assert s.failed & g1.Test.SOUNDING

    def test_tolerance_is_configurable(self):
        s = located(sounding=550.0)
        g1.test_1_6_impossible_sounding(s, make_cfg(bathymetry=FakeBathymetry(500.0), sounding_tolerance=0.2))
        assert s.flags["sounding"] is QF.GOOD

    @pytest.mark.parametrize("sounding", [None, -99.0])
    def test_missing_or_null_sounding_is_skipped(self, sounding):
        bathy = FakeBathymetry(500.0)
        s = located(sounding=sounding)
        g1.test_1_6_impossible_sounding(s, make_cfg(bathymetry=bathy))
        assert bathy.calls == []
        assert s.flags["sounding"] is QF.UNCHECKED

    @pytest.mark.parametrize("depth", [None, 0.0, -10.0, float("nan")])
    def test_unusable_bathymetry_leaves_sounding_unchecked(self, depth):
        s = located(sounding=500.0)
        g1.test_1_6_impossible_sounding(s, make_cfg(bathymetry=FakeBathymetry(depth)))
        assert s.flags["sounding"] is QF.UNCHECKED
        assert not s.performed & g1.Test.SOUNDING

    def test_bad_position_leaves_sounding_unchecked(self):
        s = located(sounding=500.0, latitude=None)
        g1.test_1_6_impossible_sounding(s, make_cfg(bathymetry=FakeBathymetry(500.0)))
        assert s.flags["sounding"] is QF.UNCHECKED


# ---------------------------------------------------------------------------
# Test 1.5 impossible speed
# ---------------------------------------------------------------------------
def track_station(hours: float, lat: float, lon: float = -63.0, platform="PLATFORM A", **kw) -> g1.Station:
    """A located, date-checked station ``hours`` after midnight on 2020-05-24."""
    minutes = int(round(hours * 60))
    obs = make_obs(day=24 + minutes // (24 * 60), hour=(minutes // 60) % 24, minute=minutes % 60)
    s = make_station(obs=obs, latitude=lat, longitude=lon, platform=platform, **kw)
    g1.test_1_2_date_time(s, make_cfg())
    g1.test_1_3_location(s, make_cfg())
    return s


class TestImpossibleSpeed:
    def test_one_degree_in_one_hour_is_60_knots(self):
        a, b = track_station(0, 44.0), track_station(1, 45.0)
        g1.test_1_5_impossible_speed([a, b], make_cfg(max_speed_knots={"PLATFORM A": 20.0}))
        assert b.failed & g1.Test.SPEED
        assert b.flags["latitude"] is QF.DOUBTFUL
        assert b.flags["longitude"] is QF.DOUBTFUL
        assert b.performed & g1.Test.SPEED
        assert not a.failed

    def test_slow_movement_passes(self):
        a, b = track_station(0, 44.0), track_station(10, 44.5)  # 30 nm in 10 h = 3 kn
        g1.test_1_5_impossible_speed([a, b], make_cfg(max_speed_knots={"PLATFORM A": 20.0}))
        assert not b.failed
        assert b.performed & g1.Test.SPEED

    def test_stations_are_ordered_by_time_not_by_list_position(self):
        a, b = track_station(0, 44.0), track_station(1, 45.0)
        g1.test_1_5_impossible_speed([b, a], make_cfg(max_speed_knots={"PLATFORM A": 20.0}))
        assert b.failed & g1.Test.SPEED
        assert not a.failed

    def test_platform_without_limit_is_skipped(self):
        a, b = track_station(0, 44.0), track_station(1, 45.0)
        g1.test_1_5_impossible_speed([a, b], make_cfg(max_speed_knots={}))
        assert not a.performed & g1.Test.SPEED
        assert not b.performed & g1.Test.SPEED

    def test_default_limit_applies_to_unlisted_platforms(self):
        a, b = track_station(0, 44.0), track_station(1, 45.0)
        g1.test_1_5_impossible_speed([a, b], make_cfg(default_max_speed_knots=20.0))
        assert b.failed & g1.Test.SPEED

    def test_platform_limits_are_matched_after_normalisation(self):
        a, b = track_station(0, 44.0), track_station(1, 45.0)
        g1.test_1_5_impossible_speed([a, b], make_cfg(max_speed_knots={" platform a ": 20.0}))
        assert b.failed & g1.Test.SPEED

    def test_different_platforms_are_not_compared(self):
        a = track_station(0, 44.0, platform="PLATFORM A")
        b = track_station(1, 45.0, platform="PLATFORM B")
        g1.test_1_5_impossible_speed([a, b], make_cfg(max_speed_knots={"PLATFORM A": 20.0, "PLATFORM B": 20.0}))
        assert not a.failed and not b.failed

    def test_single_station_per_platform_is_skipped(self):
        a = track_station(0, 44.0)
        g1.test_1_5_impossible_speed([a], make_cfg(max_speed_knots={"PLATFORM A": 20.0}))
        assert not a.performed & g1.Test.SPEED

    def test_same_time_different_place_is_infinite_speed(self):
        a, b = track_station(0, 44.0), track_station(0, 45.0)
        g1.test_1_5_impossible_speed([a, b], make_cfg(max_speed_knots={"PLATFORM A": 20.0}))
        assert b.failed & g1.Test.SPEED
        assert any("infinite" in m for m in b.messages)

    def test_same_time_same_place_is_not_a_failure(self):
        a, b = track_station(0, 44.0), track_station(0, 44.0)
        g1.test_1_5_impossible_speed([a, b], make_cfg(max_speed_knots={"PLATFORM A": 20.0}))
        assert not b.failed

    def test_failed_station_is_skipped_as_reference_for_the_next(self):
        a, bad, c = track_station(0, 44.0), track_station(1, 50.0), track_station(2, 44.2)
        g1.test_1_5_impossible_speed([a, bad, c], make_cfg(max_speed_knots={"PLATFORM A": 20.0}))
        assert bad.failed & g1.Test.SPEED
        assert not c.failed  # compared with ``a`` (12 nm in 2 h), not with ``bad``

    def test_end_position_of_previous_station_is_used_when_available(self):
        # Station a ends 1 degree north at 01:00 (end_obs); b starts there 30 min later -> slow.
        a = track_station(0, 44.0, end_latitude=45.0, end_longitude=-63.0, end_obs=make_obs(hour=1, minute=0))
        b = track_station(1.5, 45.0)
        g1.test_1_5_impossible_speed([a, b], make_cfg(max_speed_knots={"PLATFORM A": 130.0}))
        assert not b.failed
        # Without the end position the same pair would need 60 nm in 1.5 h = 40 kn:
        a2, b2 = track_station(0, 44.0), track_station(1.5, 45.0)
        g1.test_1_5_impossible_speed([a2, b2], make_cfg(max_speed_knots={"PLATFORM A": 20.0}))
        assert b2.failed & g1.Test.SPEED

    def test_stations_with_bad_position_or_date_are_ignored(self):
        a, b = track_station(0, 44.0), track_station(1, 95.0)  # impossible latitude
        g1.test_1_5_impossible_speed([a, b], make_cfg(max_speed_knots={"PLATFORM A": 20.0}))
        assert not b.performed & g1.Test.SPEED


# ---------------------------------------------------------------------------
# run_stage1 / results_frame
# ---------------------------------------------------------------------------
class TestRunStage1:
    def test_clean_station_passes_everything(self):
        s = make_station()
        df = g1.run_stage1([s], make_cfg())
        assert df.loc[0, "QCF"] == "0"
        assert df.loc[0, "failed_tests"] == ""
        assert s.performed == g1.Test.PLATFORM_ID | g1.Test.DATE_TIME | g1.Test.LOCATION

    def test_ran_reflects_configuration(self):
        plain, with_speed, with_bathy = make_station(), make_station(), make_station()
        g1.run_stage1([plain], make_cfg())
        assert plain.ran == g1.Test.PLATFORM_ID | g1.Test.DATE_TIME | g1.Test.LOCATION
        g1.run_stage1([with_speed], make_cfg(max_speed_knots={"PLATFORM A": 20.0}))
        assert with_speed.ran & g1.Test.SPEED
        g1.run_stage1([with_bathy], make_cfg(bathymetry=FakeBathymetry(500.0)))
        assert with_bathy.ran & g1.Test.ON_LAND and with_bathy.ran & g1.Test.SOUNDING

    def test_failures_are_reported_in_the_results_frame(self):
        bad = make_station(platform="MYSTERY SHIP", latitude=95.0)
        df = g1.run_stage1([bad], make_cfg())
        row = df.iloc[0]
        assert row["qf_platform"] == int(QF.DOUBTFUL)
        assert row["qf_latitude"] == int(QF.ERRONEOUS)
        assert row["failed_tests"] == "PLATFORM_ID,LOCATION"
        assert row["QCF"] == "5"
        assert row["QCP"] == "7"
        assert "[LOCATION]" in row["messages"] and "[PLATFORM_ID]" in row["messages"]

    def test_results_frame_columns_and_identity(self):
        df = g1.run_stage1([make_station()], make_cfg())
        expected = ["file", "station", "platform", "datetime", "latitude", "longitude", "sounding"]
        expected += [f"qf_{k}" for k in g1.FLAG_KEYS] + ["QCP", "QCF", "failed_tests", "messages"]
        assert list(df.columns) == expected
        assert df.loc[0, "file"] == "CTD_X_001.ODF"
        assert df.loc[0, "station"] == "CTD_X_001"
        assert df.loc[0, "datetime"] == datetime(2020, 5, 24, 10, 30)

    def test_one_row_per_station(self):
        stations = [make_station(event_number=str(i)) for i in range(4)]
        assert len(g1.run_stage1(stations, make_cfg())) == 4

    def test_empty_input(self):
        assert len(g1.run_stage1([], make_cfg())) == 0

    def test_land_and_sounding_flow_through_the_pipeline(self):
        s = make_station(sounding=2000.0)
        df = g1.run_stage1([s], make_cfg(bathymetry=FakeBathymetry(500.0)))
        assert "SOUNDING" in df.loc[0, "failed_tests"]
        assert df.loc[0, "qf_sounding"] == int(QF.DOUBTFUL)

    def test_speed_failure_flows_through_the_pipeline(self):
        a, b = track_station(0, 44.0), track_station(1, 45.0)
        df = g1.run_stage1([a, b], make_cfg(max_speed_knots={"PLATFORM A": 20.0}))
        assert df.loc[0, "QCF"] == "0"
        assert "SPEED" in df.loc[1, "failed_tests"]


# ---------------------------------------------------------------------------
# Reading ODF files into stations
# ---------------------------------------------------------------------------
class TestPos:
    @pytest.mark.parametrize("raw", [-99.0, -99.9, -999.0, -999.9, "-999.0", None, "abc"])
    def test_null_or_invalid_positions_become_none(self, raw):
        assert g1._pos(raw) is None

    def test_real_position_is_kept(self):
        assert g1._pos("44.5") == 44.5
        assert g1._pos(-63.7) == -63.7


class TestStationFromOdf:
    def test_fields_are_taken_from_the_headers(self, sample_odf):
        s = g1.station_from_odf(sample_odf, "some/path.ODF")
        assert s.source == "some/path.ODF"
        assert s.platform == "CAPT JACQUES CARTIER"
        assert s.cruise_number == "CAR2023573"
        assert s.event_number == "039"
        assert s.data_type == "CTD"
        assert s.latitude == 44.5
        assert s.longitude == -63.7
        assert s.sounding == 115.0
        assert s.obs == {"year": 2023, "month": 5, "day": 24, "hour": 10, "minute": 0, "second": 0}
        assert s.odf is sample_odf

    def test_null_end_position_becomes_none(self, sample_odf):
        s = g1.station_from_odf(sample_odf)
        assert s.end_latitude is None and s.end_longitude is None

    def test_null_sytm_dates_become_none(self, sample_odf):
        sample_odf.event_header.end_date_time = "17-NOV-1858 00:00:00.00"
        assert g1.station_from_odf(sample_odf).end_obs is None

    def test_fetch_supports_mapping_sections(self):
        class FakeOdf:
            cruise_header = {"platform": "SHIP"}
            event_header = {"INITIAL_LATITUDE": 1.0}

        assert g1._fetch(FakeOdf(), "platform") == "SHIP"
        assert g1._fetch(FakeOdf(), "latitude") == 1.0
        assert g1._fetch(FakeOdf(), "longitude") is None

    def test_fetch_missing_section_gives_none(self):
        class FakeOdf:
            cruise_header = None

        assert g1._fetch(FakeOdf(), "platform") is None


RAW_HEADER = """\
ODF_HEADER,
CRUISE_HEADER,
  CRUISE_NUMBER = 'ABC1',
  PLATFORM = 'SHIP ONE',
EVENT_HEADER,
  DATA_TYPE = 'CTD',
  EVENT_NUMBER = '012',
  START_DATE_TIME = '01-JUN-2020 12:00:00.00',
  INITIAL_LATITUDE = 44.25,
  INITIAL_LONGITUDE = -63.5,
  END_LATITUDE = -999.0,
  SOUNDING = 150.0,
-- DATA --
  PLATFORM = 'NOT A HEADER FIELD'
"""


class TestStationFromRawText:
    def test_reads_header_fields_without_the_toolbox(self, tmp_path):
        path = tmp_path / "bad.ODF"
        path.write_text(RAW_HEADER)
        s = g1.station_from_raw_text(path)
        assert (s.platform, s.cruise_number, s.event_number, s.data_type) == ("SHIP ONE", "ABC1", "012", "CTD")
        assert (s.latitude, s.longitude, s.sounding) == (44.25, -63.5, 150.0)
        assert s.end_latitude is None
        assert s.obs["year"] == 2020
        assert s.odf is None
        assert any("raw text" in m for m in s.messages)

    def test_stops_at_data_marker(self, tmp_path):
        path = tmp_path / "bad.ODF"
        path.write_text(RAW_HEADER)
        assert g1.station_from_raw_text(path).platform == "SHIP ONE"

    def test_unparseable_start_date_is_noted(self, tmp_path):
        path = tmp_path / "bad.ODF"
        path.write_text(RAW_HEADER.replace("01-JUN-2020 12:00:00.00", "soon"))
        s = g1.station_from_raw_text(path)
        assert s.obs is None
        assert any("could not be parsed" in m for m in s.messages)


class TestLoadStations:
    def test_loads_toolbox_readable_files_sorted_by_name(self, tmp_path, sample_odf_text):
        for name in ("B.ODF", "A.ODF"):
            (tmp_path / name).write_text(sample_odf_text, encoding="cp1252")
        stations = g1.load_stations(tmp_path)
        assert [Path(s.source).name for s in stations] == ["A.ODF", "B.ODF"]
        assert all(s.odf is not None for s in stations)

    def test_falls_back_to_raw_text_when_toolbox_rejects_a_file(self, tmp_path, sample_odf_text):
        (tmp_path / "good.ODF").write_text(sample_odf_text, encoding="cp1252")
        (tmp_path / "bad.ODF").write_text(RAW_HEADER)
        stations = {Path(s.source).name: s for s in g1.load_stations(tmp_path)}
        assert stations["good.ODF"].odf is not None
        assert stations["bad.ODF"].odf is None
        assert stations["bad.ODF"].platform == "SHIP ONE"

    def test_pattern_and_lowercase_fallback(self, tmp_path, sample_odf_text):
        (tmp_path / "lower.odf").write_text(sample_odf_text, encoding="cp1252")
        assert len(g1.load_stations(tmp_path, "*.ODF")) == 1  # falls back to the lower-case pattern

    def test_empty_folder(self, tmp_path):
        assert g1.load_stations(tmp_path) == []

    def test_end_to_end_with_run_stage1(self, tmp_path, sample_odf_text):
        (tmp_path / "A.ODF").write_text(sample_odf_text, encoding="cp1252")
        stations = g1.load_stations(tmp_path)
        cfg = make_cfg(known_platforms={"CAPT JACQUES CARTIER"}, now=datetime(2024, 1, 1))
        df = g1.run_stage1(stations, cfg)
        assert df.loc[0, "QCF"] == "0"
        assert df.loc[0, "platform"] == "CAPT JACQUES CARTIER"


# ---------------------------------------------------------------------------
# platforms.csv lookups
# ---------------------------------------------------------------------------
class TestPlatformLookups:
    @pytest.fixture
    def platforms_csv(self, tmp_path, monkeypatch):
        path = tmp_path / "platforms.csv"
        path.write_text(
            "platform_name,call_sign,max_velocity\n"
            "SHIP A,AAA,12.5\n"
            "SHIP B,BBB,\n"
            "SHIP C,CCC,not-a-number\n"
            "SHIP A,AAA,15.0\n"
            "SHIP D,DDD,8\n"
        )
        monkeypatch.setattr(g1, "_platforms_csv_path", lambda: path)
        return path

    def test_get_platforms_returns_first_column(self, platforms_csv):
        assert g1.get_platforms() == ["SHIP A", "SHIP B", "SHIP C", "SHIP A", "SHIP D"]

    def test_get_platform_speeds_skips_blank_and_non_numeric_and_keeps_the_highest(self, platforms_csv):
        assert g1.get_platform_speeds() == {"SHIP A": 15.0, "SHIP D": 8.0}

    def test_missing_columns_raise(self, tmp_path, monkeypatch):
        path = tmp_path / "platforms.csv"
        path.write_text("platform_name,call_sign\nSHIP A,AAA\n")
        monkeypatch.setattr(g1, "_platforms_csv_path", lambda: path)
        with pytest.raises(ValueError, match="max_velocity"):
            g1.get_platform_speeds()

    def test_defaults_are_loaded_into_config(self, platforms_csv):
        cfg = g1.Stage1Config()
        assert cfg.known_platforms == {"SHIP A", "SHIP B", "SHIP C", "SHIP D"}
        assert cfg.max_speed_knots == {"SHIP A": 15.0, "SHIP D": 8.0}

    def test_csv_path_is_relative_to_working_directory(self, monkeypatch, tmp_path):
        monkeypatch.chdir(tmp_path)
        assert g1._platforms_csv_path() == tmp_path / "src/datashop_toolbox/lookups/platforms.csv"


# ---------------------------------------------------------------------------
# NetCDFBathymetry
# ---------------------------------------------------------------------------
def write_grid(path, lat, lon, elevation, lat_name="lat", lon_name="lon", var="elevation"):
    ds = xr.Dataset({var: ((lat_name, lon_name), np.asarray(elevation, dtype=float))},
                    coords={lat_name: np.asarray(lat, dtype=float), lon_name: np.asarray(lon, dtype=float)})
    ds.to_netcdf(path)
    return path


@pytest.fixture
def grid_path(tmp_path):
    # 3 x 3 grid at 1 degree spacing; elevation (m, positive up): ocean is negative.
    elevation = [[-100.0, -200.0, -300.0],
                 [-400.0, 50.0, -600.0],
                 [np.nan, -800.0, -900.0]]
    return write_grid(tmp_path / "grid.nc", [44.0, 45.0, 46.0], [-64.0, -63.0, -62.0], elevation)


class TestNetCDFBathymetry:
    def test_depth_is_negated_elevation(self, grid_path):
        with g1.NetCDFBathymetry(grid_path) as bathy:
            assert bathy.depth_at(44.0, -64.0) == 100.0
            assert bathy.depth_at(45.0, -63.0) == -50.0  # land: negative depth

    def test_nearest_cell_is_used(self, grid_path):
        with g1.NetCDFBathymetry(grid_path) as bathy:
            assert bathy.depth_at(44.4, -63.6) == 100.0
            assert bathy.depth_at(44.6, -63.6) == 400.0

    def test_depth_positive_down_option(self, tmp_path):
        path = write_grid(tmp_path / "d.nc", [0.0, 1.0], [0.0, 1.0], [[10.0, 20.0], [30.0, 40.0]], var="depth")
        with g1.NetCDFBathymetry(path, elevation_positive_up=False) as bathy:
            assert bathy.depth_at(0.0, 0.0) == 10.0

    def test_outside_the_grid_is_none(self, grid_path):
        with g1.NetCDFBathymetry(grid_path) as bathy:
            assert bathy.depth_at(60.0, -63.0) is None
            assert bathy.depth_at(45.0, 10.0) is None

    def test_nan_cell_is_none(self, grid_path):
        with g1.NetCDFBathymetry(grid_path) as bathy:
            assert bathy.depth_at(46.0, -64.0) is None

    def test_depths_at_handles_many_points_and_mixed_results(self, grid_path):
        with g1.NetCDFBathymetry(grid_path) as bathy:
            result = bathy.depths_at([44.0, 99.0, 46.0], [-64.0, -63.0, -62.0])
        assert result == [100.0, None, 900.0]

    def test_depths_at_batches_large_requests(self, grid_path):
        with g1.NetCDFBathymetry(grid_path) as bathy:
            n = bathy._BATCH * 2 + 7
            result = bathy.depths_at([44.0] * n, [-64.0] * n)
        assert result == [100.0] * n

    def test_shape_mismatch_raises(self, grid_path):
        with g1.NetCDFBathymetry(grid_path) as bathy, pytest.raises(ValueError, match="same length"):
            bathy.depths_at([44.0, 45.0], [-64.0])

    def test_longitudes_are_converted_for_0_360_grids(self, tmp_path):
        path = write_grid(tmp_path / "g360.nc", [44.0, 45.0], [296.0, 297.0], [[-100.0, -200.0], [-300.0, -400.0]])
        with g1.NetCDFBathymetry(path) as bathy:
            assert bathy.depth_at(44.0, -64.0) == 100.0  # -64 -> 296
            assert bathy.depth_at(45.0, -63.0) == 400.0

    def test_alternate_variable_names(self, tmp_path):
        path = write_grid(tmp_path / "alt.nc", [44.0, 45.0], [-64.0, -63.0], [[-1.0, -2.0], [-3.0, -4.0]],
                          lat_name="latitude", lon_name="longitude", var="topo")
        with g1.NetCDFBathymetry(path) as bathy:
            assert (bathy.lat_name, bathy.lon_name, bathy.var) == ("latitude", "longitude", "topo")
            assert bathy.depth_at(45.0, -63.0) == 4.0

    def test_explicit_variable_name(self, tmp_path):
        ds = xr.Dataset(
            {"elevation": (("lat", "lon"), np.ones((2, 2))), "other": (("lat", "lon"), np.full((2, 2), -7.0))},
            coords={"lat": [0.0, 1.0], "lon": [0.0, 1.0]},
        )
        path = tmp_path / "two.nc"
        ds.to_netcdf(path)
        with g1.NetCDFBathymetry(path, var="other") as bathy:
            assert bathy.depth_at(0.0, 0.0) == 7.0

    def test_unrecognised_variables_raise(self, tmp_path):
        ds = xr.Dataset({"foo": (("a", "b"), np.ones((2, 2)))}, coords={"a": [0, 1], "b": [0, 1]})
        path = tmp_path / "bad.nc"
        ds.to_netcdf(path)
        with pytest.raises(ValueError, match="Cannot identify"):
            g1.NetCDFBathymetry(path)

    def test_works_as_bathymetry_in_the_land_test(self, grid_path):
        s = located(latitude=45.0, longitude=-63.0)  # the +50 m (land) cell
        with g1.NetCDFBathymetry(grid_path) as bathy:
            g1.test_1_4_position_on_land(s, make_cfg(bathymetry=bathy))
        assert s.failed & g1.Test.ON_LAND
