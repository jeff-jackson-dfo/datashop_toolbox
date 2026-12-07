"""Tests for datashop_toolbox.gtspp_stage2 (GTSPP Stage 2 profile QC: tests 2.1 to 2.12).

The module is imported as a namespace because it defines ``test_2_*`` functions, ``test_enabled`` and a ``Test2``
enum that pytest would otherwise try to collect.
"""

import importlib.util
import logging

import numpy as np
import pandas as pd
import pytest

from datashop_toolbox import gtspp_stage1 as g1
from datashop_toolbox import gtspp_stage2 as g2

QF = g1.QF
nan = float("nan")

needs_gsw = pytest.mark.skipif(importlib.util.find_spec("gsw") is None, reason="gsw (TEOS-10) is not installed")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
@pytest.fixture
def no_gsw(monkeypatch):
    """Force the 'gsw not installed' code paths (pressure == depth, density test skipped)."""
    monkeypatch.setattr(g2.Profile, "_gsw", lambda self: None)


class FakeBathymetry:
    def __init__(self, depth):
        self.depth = depth

    def depth_at(self, lat, lon):
        return self.depth


def prof(columns, lat=45.0, lon=-63.0, sounding=None, station=None) -> g2.Profile:
    p = g2.profile_from_arrays("TEST", lat, lon, columns, sounding=sounding)
    p.station = station
    return p


def flags(p, col):
    return p.flags[col].tolist()


def cfg(**kw) -> g2.Stage2Config:
    return g2.Stage2Config(**kw)


# ---------------------------------------------------------------------------
# Constants and small helpers
# ---------------------------------------------------------------------------
class TestConstants:
    def test_test_flags_are_distinct_powers_of_two_above_stage1(self):
        values = [t.value for t in g2.Test2 if t.value]
        assert len(values) == len(set(values)) == 12
        assert all(v & (v - 1) == 0 for v in values)
        assert min(values) > max(t.value for t in g1.Test)

    def test_test_flag_values_match_gtspp_manual_numbers(self):
        assert g2.Test2.GLOBAL_RANGE == 64
        assert g2.Test2.SPIKE == 4096
        assert g2.Test2.BOTTOM == 0x800000
        assert g2.Test2.TEMPERATURE_INVERSION == 0x1000000

    def test_envelope_is_sorted_by_depth(self):
        depths = [row[0] for row in g2.ENVELOPE]
        assert depths == sorted(depths)

    def test_one_stage2_entry_per_test(self):
        assert {t for t, _ in g2.STAGE2_TESTS} == {t for t in g2.Test2 if t}
        assert len(g2.STAGE2_TESTS) == 12


class TestKindOf:
    @pytest.mark.parametrize(
        ("code", "kind"),
        [("TEMP", "temperature"), ("TE90", "temperature"), ("TE68", "temperature"), ("PSAL", "salinity"),
         ("PRES", "pressure"), ("DEPH", "depth"), ("DOXY", None), ("", None)],
    )
    def test_kind_of(self, code, kind):
        assert g2.kind_of(code) == kind


class TestInPolygon:
    SQUARE = [(0.0, 0.0), (0.0, 10.0), (10.0, 10.0), (10.0, 0.0)]  # (lat, lon)

    def test_inside_and_outside(self):
        assert g2._in_polygon(5.0, 5.0, self.SQUARE)
        assert not g2._in_polygon(15.0, 5.0, self.SQUARE)
        assert not g2._in_polygon(5.0, 15.0, self.SQUARE)
        assert not g2._in_polygon(-1.0, -1.0, self.SQUARE)

    def test_concave_polygon(self):
        concave = [(0, 0), (0, 10), (10, 10), (10, 6), (4, 5), (10, 4), (10, 0)]
        assert g2._in_polygon(2.0, 5.0, concave)
        assert not g2._in_polygon(8.0, 5.0, concave)  # inside the notch

    def test_mediterranean_and_atlantic_points(self):
        med = g2.REGIONS[0].polygon
        assert g2._in_polygon(35.0, 15.0, med)
        assert not g2._in_polygon(45.0, -63.0, med)


class TestEnvelopeFor:
    @pytest.mark.parametrize(
        ("depth", "upper"),
        [(0, 25), (10, 25), (25, 25), (25.1, 50), (100, 100), (1100, 1100), (1100.5, 3000), (12000, 12000)],
    )
    def test_row_selection(self, depth, upper):
        assert g2._envelope_for(depth, g2.ENVELOPE)[0] == upper

    def test_deeper_than_table_gives_none(self):
        assert g2._envelope_for(12001, g2.ENVELOPE) is None

    def test_custom_table(self):
        table = [(10, 0, 1, 0, 1)]
        assert g2._envelope_for(5, table) == (10, 0, 1, 0, 1)
        assert g2._envelope_for(11, table) is None


class TestFreezingPoint:
    def test_standard_seawater_at_surface(self):
        assert g2.freezing_point_ipts68(35.0, 0.0) == pytest.approx(-1.9223, abs=1e-3)

    def test_decreases_with_pressure_and_salinity(self):
        assert g2.freezing_point_ipts68(35.0, 1000.0) < g2.freezing_point_ipts68(35.0, 0.0)
        assert g2.freezing_point_ipts68(38.0, 0.0) < g2.freezing_point_ipts68(30.0, 0.0)

    def test_works_on_arrays(self):
        out = g2.freezing_point_ipts68([0.0, 35.0], [0.0, 0.0])
        assert out.shape == (2,)
        assert out[0] == 0.0


# ---------------------------------------------------------------------------
# Profile helpers
# ---------------------------------------------------------------------------
class TestProfile:
    def test_code_cols_of_and_partner(self):
        p = prof({"PRES_01": [1, 2], "TEMP_01": [1, 2], "TEMP_02": [1, 2], "PSAL_01": [1, 2], "PSAL_02": [1, 2]})
        assert g2.Profile.code("TEMP_02") == "TEMP"
        assert p.cols_of("temperature") == ["TEMP_01", "TEMP_02"]
        assert p.partner("TEMP_02", "salinity") == "PSAL_02"
        assert p.partner("TEMP_01", "salinity") == "PSAL_01"

    def test_partner_falls_back_to_any_column_of_that_kind(self):
        p = prof({"TEMP_02": [1, 2], "PSAL_01": [1, 2]})
        assert p.partner("TEMP_02", "salinity") == "PSAL_01"
        assert p.partner("TEMP_02", "pressure") is None

    def test_n(self):
        assert prof({"PRES_01": [1, 2, 3]})._n() == 3
        assert g2.Profile(source="", label="", latitude=None, longitude=None, sounding=None, values={}, flags={})._n() == 0

    def test_eligible_excludes_nan_and_bad_flags(self):
        p = prof({"TEMP_01": [1.0, 2.0, nan, 4.0]})
        p.flags["TEMP_01"][1] = int(QF.ERRONEOUS)
        assert p.eligible("TEMP_01").tolist() == [True, False, False, True]
        assert p.eligible("TEMP_01", skip=()).tolist() == [True, True, False, True]

    def test_depth_column_prefers_pressure_over_depth(self):
        assert prof({"DEPH_01": [1, 2], "PRES_01": [1, 2]}).depth_col == "PRES_01"
        assert prof({"DEPH_01": [1, 2], "TEMP_01": [1, 2]}).depth_col == "DEPH_01"
        assert prof({"TEMP_01": [1, 2]}).depth_col is None

    def test_depth_m_from_depth_column(self):
        assert prof({"DEPH_01": [0.0, 10.0]}).depth_m().tolist() == [0.0, 10.0]

    def test_depth_m_without_depth_column_is_nan(self):
        assert np.isnan(prof({"TEMP_01": [1.0, 2.0]}).depth_m()).all()

    def test_depth_and_pressure_without_gsw_are_identity(self, no_gsw):
        p = prof({"PRES_01": [0.0, 100.0]})
        assert p.depth_m().tolist() == [0.0, 100.0]
        assert p.pressure_dbar().tolist() == [0.0, 100.0]

    @needs_gsw
    def test_depth_from_pressure_uses_teos10(self):
        p = prof({"PRES_01": [0.0, 100.0, 1000.0]}, lat=45.0)
        depth = p.depth_m()
        assert depth[0] == pytest.approx(0.0)
        assert depth[1] == pytest.approx(99.1, abs=0.3)
        assert depth[2] == pytest.approx(990.0, abs=5.0)

    @needs_gsw
    def test_pressure_from_depth_is_the_inverse(self):
        p = prof({"DEPH_01": [0.0, 100.0]}, lat=45.0)
        assert p.pressure_dbar()[1] == pytest.approx(100.9, abs=0.3)

    def test_pressure_from_depth_column_is_identity_for_pres(self):
        assert prof({"PRES_01": [5.0]}).pressure_dbar().tolist() == [5.0]

    def test_depth_is_cached(self):
        p = prof({"DEPH_01": [1.0, 2.0]})
        assert p.depth_m() is p.depth_m()

    def test_temperature_scale_conversion(self):
        p = prof({"TEMP_01": [10.0], "TE90_01": [10.0]})
        c = cfg()
        assert p.t90("TEMP_01", c)[0] == pytest.approx(10.0 / 1.00024)  # TEMP is IPTS-68 by default
        assert p.t90("TE90_01", c)[0] == 10.0
        assert p.t68("TEMP_01", c)[0] == 10.0
        assert p.t68("TE90_01", c)[0] == pytest.approx(10.0 * 1.00024)

    def test_position_ok_without_station(self):
        assert prof({"TEMP_01": [1.0]}).pos_ok
        assert not prof({"TEMP_01": [1.0]}, lat=None).pos_ok

    def test_position_ok_defers_to_station(self):
        station = g1.Station(latitude=1.0, longitude=2.0)
        station.flags["latitude"] = QF.ERRONEOUS
        assert not prof({"TEMP_01": [1.0]}, station=station).pos_ok


class TestProfileFlag:
    def make(self):
        return prof({"TEMP_01": [1.0, 2.0, 3.0]})

    def test_good_only_replaces_unchecked(self):
        p = self.make()
        p.flags["TEMP_01"][:] = [0, 3, 4]
        p.flag("TEMP_01", [0, 1, 2], QF.GOOD, g2.Test2.SPIKE)
        assert flags(p, "TEMP_01") == [1, 3, 4]
        assert not p.failed

    def test_worse_flags_win(self):
        p = self.make()
        p.flag("TEMP_01", 0, QF.DOUBTFUL, g2.Test2.SPIKE)
        p.flag("TEMP_01", 0, QF.ERRONEOUS, g2.Test2.GRADIENT)
        p.flag("TEMP_01", 0, QF.DOUBTFUL, g2.Test2.GLOBAL_RANGE)
        assert p.flags["TEMP_01"][0] == QF.ERRONEOUS

    def test_changed_flag_ranks_like_probably_good(self):
        p = self.make()
        p.flags["TEMP_01"][0] = int(QF.CHANGED)
        p.flag("TEMP_01", 0, QF.PROBABLY_GOOD, g2.Test2.SPIKE)
        assert p.flags["TEMP_01"][0] == QF.CHANGED
        p.flag("TEMP_01", 0, QF.DOUBTFUL, g2.Test2.SPIKE)
        assert p.flags["TEMP_01"][0] == QF.DOUBTFUL

    def test_missing_outranks_everything(self):
        p = self.make()
        p.flags["TEMP_01"][0] = int(QF.MISSING)
        p.flag("TEMP_01", 0, QF.ERRONEOUS, g2.Test2.SPIKE)
        assert p.flags["TEMP_01"][0] == QF.MISSING

    def test_failure_records_reason_and_sets_failed_bit(self):
        p = self.make()
        p.flag("TEMP_01", [0, 2], QF.DOUBTFUL, g2.Test2.SPIKE)
        assert p.failed == g2.Test2.SPIKE
        assert p.reasons == {("TEMP_01", 0): ["SPIKE"], ("TEMP_01", 2): ["SPIKE"]}

    def test_reasons_accumulate_even_when_flag_is_not_raised(self):
        p = self.make()
        p.flag("TEMP_01", 0, QF.ERRONEOUS, g2.Test2.GLOBAL_RANGE)
        p.flag("TEMP_01", 0, QF.DOUBTFUL, g2.Test2.SPIKE)
        assert p.reasons[("TEMP_01", 0)] == ["GLOBAL_RANGE", "SPIKE"]

    def test_empty_index_is_a_noop(self):
        p = self.make()
        p.flag("TEMP_01", np.array([], dtype=int), QF.ERRONEOUS, g2.Test2.SPIKE)
        assert not p.failed


# ---------------------------------------------------------------------------
# Test 2.1 global range
# ---------------------------------------------------------------------------
class TestGlobalRange:
    def test_out_of_range_values_are_erroneous_and_in_range_good(self):
        p = prof({"TEMP_01": [10.0, 50.0, -5.0, nan, 40.0, -2.0]})
        g2.test_2_1_global_range(p, cfg())
        assert flags(p, "TEMP_01") == [1, 4, 4, 9, 1, 1]
        assert p.performed & g2.Test2.GLOBAL_RANGE
        assert p.failed & g2.Test2.GLOBAL_RANGE

    def test_each_parameter_uses_its_own_limits(self):
        p = prof({"PSAL_01": [35.0, 45.0, -1.0], "PRES_01": [0.0, 5000.0, 20000.0]})
        g2.test_2_1_global_range(p, cfg())
        assert flags(p, "PSAL_01") == [1, 4, 4]
        assert flags(p, "PRES_01") == [1, 1, 4]

    def test_parameters_without_limits_are_left_unchecked(self):
        p = prof({"XXXX_01": [1.0, 2.0]})
        g2.test_2_1_global_range(p, cfg())
        assert flags(p, "XXXX_01") == [0, 0]
        assert not p.performed

    def test_range_flag_is_configurable(self):
        p = prof({"TEMP_01": [50.0]})
        g2.test_2_1_global_range(p, cfg(range_flag=QF.DOUBTFUL))
        assert flags(p, "TEMP_01") == [3]

    def test_custom_limits(self):
        p = prof({"TEMP_01": [5.0, 15.0]})
        g2.test_2_1_global_range(p, cfg(global_limits={"TEMP": (0.0, 10.0)}))
        assert flags(p, "TEMP_01") == [1, 4]

    def test_impossible_sounding_flags_the_station(self):
        station = g1.Station(sounding=-5.0)
        p = prof({"TEMP_01": [10.0]}, sounding=-5.0, station=station)
        g2.test_2_1_global_range(p, cfg())
        assert station.flags["sounding"] is QF.ERRONEOUS
        assert p.failed & g2.Test2.GLOBAL_RANGE
        assert any("sounding" in m for m in p.messages)

    def test_plausible_sounding_is_left_alone(self):
        station = g1.Station(sounding=500.0)
        p = prof({"TEMP_01": [10.0]}, sounding=500.0, station=station)
        g2.test_2_1_global_range(p, cfg())
        assert station.flags["sounding"] is QF.UNCHECKED
        assert not p.failed


# ---------------------------------------------------------------------------
# Test 2.2 regional range
# ---------------------------------------------------------------------------
class TestRegionalRange:
    MED = {"lat": 35.0, "lon": 15.0}

    def test_outside_any_region_does_nothing(self):
        p = prof({"TEMP_01": [1.0]})
        g2.test_2_2_regional_range(p, cfg())
        assert not p.performed
        assert flags(p, "TEMP_01") == [0]

    def test_mediterranean_limits_apply(self):
        p = prof(
            {"PRES_01": [10.0, 6000.0], "TEMP_01": [10.0, 20.0], "PSAL_01": [41.0, 38.0]}, **self.MED
        )
        g2.test_2_2_regional_range(p, cfg())
        assert p.performed & g2.Test2.REGIONAL_RANGE
        assert flags(p, "TEMP_01") == [4, 1]  # below the 13 C Mediterranean minimum
        assert flags(p, "PSAL_01") == [4, 1]  # above 40
        assert flags(p, "PRES_01") == [1, 4]  # deeper than 5200
        assert any("Mediterranean" in m for m in p.messages)

    def test_red_sea_temperature_minimum(self):
        p = prof({"TEMP_01": [20.0, 25.0]}, lat=15.0, lon=42.0)
        g2.test_2_2_regional_range(p, cfg())
        assert flags(p, "TEMP_01") == [4, 1]

    def test_sounding_outside_regional_depth_flags_station(self):
        station = g1.Station(sounding=9000.0, latitude=35.0, longitude=15.0)
        p = prof({"TEMP_01": [20.0]}, sounding=9000.0, station=station, **self.MED)
        g2.test_2_2_regional_range(p, cfg())
        assert station.flags["sounding"] is QF.ERRONEOUS

    def test_missing_position_skips_the_test(self):
        p = prof({"TEMP_01": [1.0]}, lat=None)
        g2.test_2_2_regional_range(p, cfg())
        assert not p.performed

    def test_custom_region(self):
        region = g2.Region("Box", [(0, 0), (0, 10), (10, 10), (10, 0)], {"temperature": (0.0, 5.0), "depth": (0, 100)})
        p = prof({"PRES_01": [10.0, 200.0], "TEMP_01": [3.0, 9.0]}, lat=5.0, lon=5.0)
        g2.test_2_2_regional_range(p, cfg(regions=[region]))
        assert flags(p, "TEMP_01") == [1, 4]
        assert flags(p, "PRES_01") == [1, 4]


# ---------------------------------------------------------------------------
# Test 2.3 increasing depth
# ---------------------------------------------------------------------------
class TestIncreasingDepth:
    def test_non_increasing_levels_are_flagged_doubtful(self):
        p = prof({"PRES_01": [0.0, 10.0, 10.0, 5.0, 20.0]})
        g2.test_2_3_increasing_depth(p, cfg())
        assert flags(p, "PRES_01") == [0, 1, 3, 3, 1]
        assert p.failed & g2.Test2.INCREASING_DEPTH

    def test_equal_depths_can_be_allowed(self):
        p = prof({"PRES_01": [0.0, 10.0, 10.0]})
        g2.test_2_3_increasing_depth(p, cfg(allow_equal_depth=True))
        assert flags(p, "PRES_01") == [0, 1, 1]

    def test_clean_profile_passes(self):
        p = prof({"DEPH_01": [0.0, 1.0, 2.0, 3.0]})
        g2.test_2_3_increasing_depth(p, cfg())
        assert not p.failed
        assert p.performed & g2.Test2.INCREASING_DEPTH

    def test_needs_two_eligible_levels(self):
        p = prof({"PRES_01": [5.0, nan]})
        g2.test_2_3_increasing_depth(p, cfg())
        assert not p.performed

    def test_no_depth_column(self):
        p = prof({"TEMP_01": [1.0, 2.0]})
        g2.test_2_3_increasing_depth(p, cfg())
        assert not p.performed

    def test_bad_levels_are_skipped_when_comparing(self):
        p = prof({"PRES_01": [0.0, 100.0, 10.0, 20.0]})
        p.flags["PRES_01"][1] = int(QF.ERRONEOUS)
        g2.test_2_3_increasing_depth(p, cfg())
        assert flags(p, "PRES_01") == [0, 4, 1, 1]


# ---------------------------------------------------------------------------
# Test 2.4 profile envelope
# ---------------------------------------------------------------------------
class TestProfileEnvelope:
    def test_values_outside_the_depth_dependent_envelope_are_doubtful(self):
        p = prof({"DEPH_01": [10.0, 1000.0], "TEMP_01": [30.0, 30.0], "PSAL_01": [35.0, 5.0]})
        g2.test_2_4_profile_envelope(p, cfg())
        assert flags(p, "TEMP_01") == [0, 3]  # 30 C is fine at 10 m, not at 1000 m
        assert flags(p, "PSAL_01") == [0, 3]  # 5 psu is too fresh at 1000 m
        assert p.performed & g2.Test2.PROFILE_ENVELOPE

    def test_values_inside_the_envelope_are_not_flagged(self):
        p = prof({"DEPH_01": [10.0, 1000.0], "TEMP_01": [5.0, 4.0], "PSAL_01": [35.0, 34.9]})
        g2.test_2_4_profile_envelope(p, cfg())
        assert not p.failed

    def test_deeper_than_table_is_ignored(self):
        p = prof({"DEPH_01": [20000.0], "TEMP_01": [-50.0]})
        g2.test_2_4_profile_envelope(p, cfg())
        assert not p.failed

    def test_no_depth_column(self):
        p = prof({"TEMP_01": [100.0]})
        g2.test_2_4_profile_envelope(p, cfg())
        assert not p.performed

    def test_levels_with_bad_depth_are_not_tested(self):
        p = prof({"DEPH_01": [1000.0], "TEMP_01": [30.0]})
        p.flags["DEPH_01"][0] = int(QF.ERRONEOUS)
        g2.test_2_4_profile_envelope(p, cfg())
        assert not p.failed

    def test_envelope_flag_is_configurable(self):
        p = prof({"DEPH_01": [1000.0], "TEMP_01": [30.0]})
        g2.test_2_4_profile_envelope(p, cfg(envelope_flag=QF.ERRONEOUS))
        assert flags(p, "TEMP_01") == [4]


# ---------------------------------------------------------------------------
# Test 2.5 constant profile
# ---------------------------------------------------------------------------
class TestConstantProfile:
    def test_constant_profile_is_flagged_everywhere(self):
        p = prof({"PRES_01": [0.0, 1.0, 2.0], "TEMP_01": [5.0, 5.0, 5.0]})
        g2.test_2_5_constant_profile(p, cfg())
        assert flags(p, "TEMP_01") == [3, 3, 3]
        assert any("constant" in m for m in p.messages)

    def test_varying_profile_is_not_flagged(self):
        p = prof({"PRES_01": [0.0, 1.0, 2.0], "TEMP_01": [5.0, 5.0, 5.1]})
        g2.test_2_5_constant_profile(p, cfg())
        assert not p.failed
        assert p.performed & g2.Test2.CONSTANT_PROFILE

    def test_depth_column_itself_is_not_tested(self):
        p = prof({"PRES_01": [5.0, 5.0, 5.0], "TEMP_01": [1.0, 2.0, 3.0]})
        g2.test_2_5_constant_profile(p, cfg())
        assert flags(p, "PRES_01") == [0, 0, 0]

    def test_parameters_without_global_limits_are_not_tested(self):
        p = prof({"PRES_01": [0.0, 1.0], "XXXX_01": [1.0, 1.0]})
        g2.test_2_5_constant_profile(p, cfg())
        assert not p.failed

    def test_needs_two_levels(self):
        p = prof({"PRES_01": [0.0], "TEMP_01": [5.0]})
        g2.test_2_5_constant_profile(p, cfg())
        assert not p.performed

    def test_digitized_mode_flags_only_the_middle_of_three_equal_values(self):
        p = prof({"PRES_01": [0.0, 1.0, 2.0, 3.0], "TEMP_01": [5.0, 5.0, 5.0, 6.0]})
        g2.test_2_5_constant_profile(p, cfg(digitized_at_inflection_points=True))
        assert flags(p, "TEMP_01") == [0, 3, 0, 0]

    def test_digitized_mode_needs_three_levels(self):
        p = prof({"PRES_01": [0.0, 1.0], "TEMP_01": [5.0, 5.0]})
        g2.test_2_5_constant_profile(p, cfg(digitized_at_inflection_points=True))
        assert not p.performed


# ---------------------------------------------------------------------------
# Test 2.6 freezing point
# ---------------------------------------------------------------------------
class TestFreezingPointTest:
    def columns(self, temp):
        return {"PRES_01": [0.0, 0.0], "TEMP_01": temp, "PSAL_01": [35.0, 35.0]}

    def test_temperature_below_freezing_is_erroneous(self, no_gsw):
        p = prof(self.columns([-2.0, -1.5]))
        g2.test_2_6_freezing_point(p, cfg())
        assert flags(p, "TEMP_01") == [4, 0]
        assert p.failed & g2.Test2.FREEZING_POINT
        assert p.performed & g2.Test2.FREEZING_POINT

    def test_freezing_flag_is_configurable(self, no_gsw):
        p = prof(self.columns([-2.0, -1.5]))
        g2.test_2_6_freezing_point(p, cfg(freezing_flag=QF.DOUBTFUL))
        assert flags(p, "TEMP_01")[0] == 3

    def test_its90_temperatures_are_converted_to_ipts68_first(self, no_gsw):
        # -1.9225 C (ITS-90) is -1.9229 C (IPTS-68): below the -1.9223 freezing point only after conversion.
        columns = {"PRES_01": [0.0], "TE90_01": [-1.9220], "PSAL_01": [35.0]}
        p = prof(columns)
        g2.test_2_6_freezing_point(p, cfg())
        assert flags(p, "TE90_01") == [4]

    def test_needs_salinity_partner(self, no_gsw):
        p = prof({"PRES_01": [0.0], "TEMP_01": [-5.0]})
        g2.test_2_6_freezing_point(p, cfg())
        assert not p.performed

    def test_needs_depth_column(self, no_gsw):
        p = prof({"TEMP_01": [-5.0], "PSAL_01": [35.0]})
        g2.test_2_6_freezing_point(p, cfg())
        assert not p.performed

    @needs_gsw
    def test_teos10_method(self):
        p = prof(self.columns([-2.1, -1.5]))
        g2.test_2_6_freezing_point(p, cfg(freezing_method="teos10"))
        assert flags(p, "TEMP_01") == [4, 0]


# ---------------------------------------------------------------------------
# Tests 2.7 / 2.8 / 2.9 spikes and gradients
# ---------------------------------------------------------------------------
class TestSpike:
    def test_temperature_spike(self):
        p = prof({"TEMP_01": [10.0, 10.0, 15.0, 10.0, 10.0]})
        g2.test_2_7_spike(p, cfg())
        assert flags(p, "TEMP_01") == [0, 0, 3, 0, 0]
        assert p.failed & g2.Test2.SPIKE

    def test_salinity_uses_its_own_threshold(self):
        p = prof({"PSAL_01": [35.0, 35.0, 35.4, 35.0, 35.0]})
        g2.test_2_7_spike(p, cfg())
        assert flags(p, "PSAL_01") == [0, 0, 3, 0, 0]

    def test_smooth_gradient_is_not_a_spike(self):
        p = prof({"TEMP_01": [1.0, 2.0, 3.0, 4.0, 5.0]})
        g2.test_2_7_spike(p, cfg())
        assert not p.failed
        assert p.performed & g2.Test2.SPIKE

    def test_thresholds_are_configurable(self):
        p = prof({"TEMP_01": [10.0, 10.0, 11.0, 10.0]})
        g2.test_2_7_spike(p, cfg(spike_thresholds={"temperature": 0.5, "salinity": 0.3}))
        assert flags(p, "TEMP_01")[2] == 3

    def test_needs_three_levels(self):
        p = prof({"TEMP_01": [10.0, 30.0]})
        g2.test_2_7_spike(p, cfg())
        assert not p.performed

    def test_other_parameters_are_ignored(self):
        p = prof({"DOXY_01": [1.0, 1.0, 100.0, 1.0]})
        g2.test_2_7_spike(p, cfg())
        assert not p.performed


class TestTopBottomSpike:
    def test_top_and_bottom_jumps(self):
        p = prof({"TEMP_01": [30.0, 10.0, 10.0, 10.0, 25.0]})
        g2.test_2_8_top_bottom_spike(p, cfg())
        assert flags(p, "TEMP_01") == [3, 0, 0, 0, 3]
        assert p.failed & g2.Test2.TOP_BOTTOM_SPIKE

    def test_threshold_is_inclusive(self):
        p = prof({"TEMP_01": [20.0, 10.0, 10.0]})
        g2.test_2_8_top_bottom_spike(p, cfg())
        assert flags(p, "TEMP_01")[0] == 3

    def test_small_jumps_pass(self):
        p = prof({"TEMP_01": [11.0, 10.0, 10.0, 9.0]})
        g2.test_2_8_top_bottom_spike(p, cfg())
        assert not p.failed
        assert p.performed & g2.Test2.TOP_BOTTOM_SPIKE

    def test_needs_two_levels(self):
        p = prof({"TEMP_01": [1.0]})
        g2.test_2_8_top_bottom_spike(p, cfg())
        assert not p.performed

    def test_salinity_threshold(self):
        p = prof({"PSAL_01": [35.0, 29.0, 29.0]})
        g2.test_2_8_top_bottom_spike(p, cfg())
        assert flags(p, "PSAL_01")[0] == 3


class TestGradient:
    def test_steep_gradient_is_flagged(self):
        p = prof({"PRES_01": [0.0, 1.0, 2.0, 3.0, 4.0], "TEMP_01": [10.0, 10.0, 40.0, 10.0, 10.0]})
        g2.test_2_9_gradient(p, cfg())
        assert flags(p, "TEMP_01")[2] == 3
        assert p.failed & g2.Test2.GRADIENT

    def test_gentle_gradient_passes(self):
        p = prof({"PRES_01": [0.0, 10.0, 20.0, 30.0], "TEMP_01": [10.0, 10.0, 10.5, 10.0]})
        g2.test_2_9_gradient(p, cfg())
        assert not p.failed

    def test_depth_spacing_matters(self):
        # The same 25-degree anomaly is a steep gradient over 2 dbar but gentle over 200 dbar.
        tight = prof({"PRES_01": [0.0, 1.0, 2.0], "TEMP_01": [10.0, 35.0, 10.0]})
        wide = prof({"PRES_01": [0.0, 100.0, 200.0], "TEMP_01": [10.0, 35.0, 10.0]})
        g2.test_2_9_gradient(tight, cfg())
        g2.test_2_9_gradient(wide, cfg())
        assert tight.failed and not wide.failed

    def test_already_doubtful_levels_are_excluded(self):
        p = prof({"PRES_01": [0.0, 1.0, 2.0, 3.0], "TEMP_01": [10.0, 40.0, 10.0, 10.0]})
        p.flags["TEMP_01"][1] = int(QF.DOUBTFUL)
        g2.test_2_9_gradient(p, cfg())
        assert not p.failed

    def test_gradient_limits_are_configurable(self):
        p = prof({"PRES_01": [0.0, 1.0, 2.0], "TEMP_01": [10.0, 11.0, 10.0]})
        g2.test_2_9_gradient(p, cfg(gradient_limits={"temperature": 0.1, "salinity": 5.0}))
        assert flags(p, "TEMP_01")[1] == 3


# ---------------------------------------------------------------------------
# Test 2.10 density inversion
# ---------------------------------------------------------------------------
class TestDensityInversion:
    COLUMNS = {
        "PRES_01": [0.0, 10.0, 20.0, 30.0],
        "TEMP_01": [10.0, 10.0, 10.0, 10.0],
        "PSAL_01": [35.0, 35.0, 30.0, 35.0],
    }

    def test_skipped_with_a_note_when_gsw_is_missing(self, no_gsw):
        p = prof(dict(self.COLUMNS))
        g2.test_2_10_density_inversion(p, cfg())
        assert not p.performed
        assert any("gsw" in m for m in p.messages)

    @needs_gsw
    def test_lighter_water_beneath_heavier_water_is_flagged(self):
        p = prof(dict(self.COLUMNS))
        g2.test_2_10_density_inversion(p, cfg())
        assert p.performed & g2.Test2.DENSITY_INVERSION
        assert flags(p, "TEMP_01")[2] == 3
        assert flags(p, "PSAL_01")[2] == 3
        assert flags(p, "PSAL_01")[3] != 3  # density increases again afterwards

    @needs_gsw
    def test_stable_profile_passes(self):
        p = prof({"PRES_01": [0.0, 10.0, 20.0], "TEMP_01": [12.0, 10.0, 8.0], "PSAL_01": [34.0, 34.5, 35.0]})
        g2.test_2_10_density_inversion(p, cfg())
        assert not p.failed
        assert p.performed & g2.Test2.DENSITY_INVERSION

    @needs_gsw
    def test_matching_sigma_p_column_is_flagged_too(self):
        columns = dict(self.COLUMNS, SIGP_01=[1.0, 1.0, 1.0, 1.0])
        p = prof(columns)
        g2.test_2_10_density_inversion(p, cfg())
        assert flags(p, "SIGP_01")[2] == 3

    @needs_gsw
    def test_threshold_is_configurable(self):
        p = prof(dict(self.COLUMNS))
        g2.test_2_10_density_inversion(p, cfg(density_inversion_threshold=1e6))
        assert not p.failed

    @needs_gsw
    def test_needs_salinity_partner(self):
        p = prof({"PRES_01": [0.0, 10.0], "TEMP_01": [10.0, 10.0]})
        g2.test_2_10_density_inversion(p, cfg())
        assert not p.performed


# ---------------------------------------------------------------------------
# Test 2.11 bottom
# ---------------------------------------------------------------------------
class TestBottom:
    def columns(self):
        return {"DEPH_01": [10.0, 500.0, 1200.0], "TEMP_01": [10.0, 5.0, 4.0], "XXXX_01": [1.0, 2.0, 3.0]}

    def test_levels_deeper_than_the_sea_floor_are_flagged(self):
        p = prof(self.columns())
        g2.test_2_11_bottom(p, cfg(bathymetry=FakeBathymetry(1000.0)))
        assert flags(p, "DEPH_01") == [0, 0, 3]
        assert flags(p, "TEMP_01") == [0, 0, 3]
        assert flags(p, "XXXX_01") == [0, 0, 0]  # parameters without global limits are untouched
        assert p.performed & g2.Test2.BOTTOM
        assert any("deeper than bathymetry" in m for m in p.messages)

    def test_tolerance(self):
        p = prof(self.columns())
        g2.test_2_11_bottom(p, cfg(bathymetry=FakeBathymetry(1000.0), bottom_tolerance=0.25))
        assert not p.failed

    def test_no_bathymetry_does_nothing(self):
        p = prof(self.columns())
        g2.test_2_11_bottom(p, cfg())
        assert not p.performed

    @pytest.mark.parametrize("water", [None, 0.0, -5.0, nan])
    def test_unusable_bathymetry_does_nothing(self, water):
        p = prof(self.columns())
        g2.test_2_11_bottom(p, cfg(bathymetry=FakeBathymetry(water)))
        assert not p.performed

    def test_no_position_does_nothing(self):
        p = prof(self.columns(), lat=None)
        g2.test_2_11_bottom(p, cfg(bathymetry=FakeBathymetry(1000.0)))
        assert not p.performed


# ---------------------------------------------------------------------------
# Test 2.12 temperature inversion
# ---------------------------------------------------------------------------
class TestTemperatureInversion:
    COLUMNS = {"DEPH_01": [0.0, 10.0, 20.0, 30.0, 40.0], "TEMP_01": [10.0, 8.0, 9.5, 9.0, 9.2]}

    def test_disabled_by_default(self):
        p = prof(dict(self.COLUMNS))
        g2.test_2_12_temperature_inversion(p, cfg())
        assert not p.performed

    def test_inversion_layer_is_flagged(self):
        p = prof(dict(self.COLUMNS))
        g2.test_2_12_temperature_inversion(p, cfg(inversion_amplitude_c=0.5))
        assert flags(p, "TEMP_01") == [0, 3, 3, 0, 0]
        assert p.performed & g2.Test2.TEMPERATURE_INVERSION

    def test_small_inversion_below_amplitude_passes(self):
        p = prof(dict(self.COLUMNS))
        g2.test_2_12_temperature_inversion(p, cfg(inversion_amplitude_c=5.0))
        assert not p.failed

    def test_inversion_thicker_than_the_layer_limit_passes(self):
        p = prof(dict(self.COLUMNS))
        g2.test_2_12_temperature_inversion(p, cfg(inversion_amplitude_c=0.5, inversion_layer_m=5.0))
        assert not p.failed

    def test_needs_three_levels(self):
        p = prof({"DEPH_01": [0.0, 10.0], "TEMP_01": [10.0, 8.0]})
        g2.test_2_12_temperature_inversion(p, cfg(inversion_amplitude_c=0.1))
        assert not p.performed


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
class TestUpcastAndEnabled:
    def test_is_upcast(self):
        assert g2.is_upcast(prof({"DEPH_01": [100.0, 50.0, 0.0]}))
        assert not g2.is_upcast(prof({"DEPH_01": [0.0, 50.0, 100.0]}))
        assert not g2.is_upcast(prof({"DEPH_01": [5.0]}))
        assert not g2.is_upcast(prof({"TEMP_01": [1.0, 2.0]}))

    def test_depth_dependent_tests_are_skipped_on_upcasts(self):
        up = prof({"DEPH_01": [100.0, 50.0, 0.0]})
        assert not g2.test_enabled(g2.Test2.INCREASING_DEPTH, up, cfg())
        assert g2.test_enabled(g2.Test2.GLOBAL_RANGE, up, cfg())
        assert g2.test_enabled(g2.Test2.INCREASING_DEPTH, up, cfg(skip_on_upcast=g2.Test2.NONE))

    def test_optional_tests_need_their_configuration(self):
        p = prof({"DEPH_01": [0.0, 1.0]})
        assert not g2.test_enabled(g2.Test2.BOTTOM, p, cfg())
        assert g2.test_enabled(g2.Test2.BOTTOM, p, cfg(bathymetry=FakeBathymetry(10.0)))
        assert not g2.test_enabled(g2.Test2.TEMPERATURE_INVERSION, p, cfg())
        assert g2.test_enabled(g2.Test2.TEMPERATURE_INVERSION, p, cfg(inversion_amplitude_c=0.5))

    def test_density_inversion_needs_gsw(self, no_gsw):
        assert not g2.test_enabled(g2.Test2.DENSITY_INVERSION, prof({"DEPH_01": [0.0, 1.0]}), cfg())

    @needs_gsw
    def test_density_inversion_enabled_when_gsw_is_available(self):
        assert g2.test_enabled(g2.Test2.DENSITY_INVERSION, prof({"DEPH_01": [0.0, 1.0]}), cfg())


class TestInheritDerivedFlags:
    def make(self):
        return prof(
            {
                "PRES_01": [0.0, 10.0, 20.0],
                "TEMP_01": [10.0, 10.0, 10.0],
                "PSAL_01": [35.0, 35.0, 35.0],
                "SIGT_01": [26.0, 26.0, 26.0],
            }
        )

    def test_derived_parameter_takes_the_worst_source_flag(self):
        p = self.make()
        p.flags["TEMP_01"][1] = int(QF.DOUBTFUL)
        p.flags["PSAL_01"][2] = int(QF.ERRONEOUS)
        g2.inherit_derived_flags(p, cfg())
        assert flags(p, "SIGT_01") == [0, 3, 4]
        # PSAL is itself derived from TEMP, so by the time SIGT is processed both sources carry the flag.
        assert p.inherited["SIGT_01", 1] == ["TEMP_01", "PSAL_01"]
        assert p.inherited["SIGT_01", 2] == ["PSAL_01"]

    def test_chain_of_derivation_uses_flags_set_earlier_in_the_loop(self):
        p = self.make()
        p.flags["TEMP_01"][0] = int(QF.ERRONEOUS)
        g2.inherit_derived_flags(p, cfg())
        # PSAL is derived from TEMP, and SIGT from PSAL and TEMP: both inherit the bad flag.
        assert p.flags["PSAL_01"][0] == QF.ERRONEOUS
        assert p.flags["SIGT_01"][0] == QF.ERRONEOUS

    def test_good_or_missing_source_flags_are_not_inherited(self):
        p = self.make()
        p.flags["TEMP_01"][:] = [int(QF.GOOD), int(QF.MISSING), int(QF.CHANGED)]
        g2.inherit_derived_flags(p, cfg())
        assert flags(p, "SIGT_01") == [0, 0, 0]

    def test_existing_worse_flag_is_kept(self):
        p = self.make()
        p.flags["SIGT_01"][1] = int(QF.ERRONEOUS)
        p.flags["TEMP_01"][1] = int(QF.DOUBTFUL)
        g2.inherit_derived_flags(p, cfg())
        assert p.flags["SIGT_01"][1] == QF.ERRONEOUS
        assert ("SIGT_01", 1) not in p.inherited

    def test_pressure_flags_are_inherited_from_any_suffix(self):
        p = prof({"PRES_02": [0.0, 10.0], "TEMP_01": [1.0, 1.0], "PSAL_01": [35.0, 35.0]})
        p.flags["PRES_02"][1] = int(QF.DOUBTFUL)
        g2.inherit_derived_flags(p, cfg())
        assert p.flags["PSAL_01"][1] == QF.DOUBTFUL

    def test_missing_values_are_not_flagged(self):
        p = prof({"TEMP_01": [nan, 1.0], "PSAL_01": [nan, 35.0]})
        p.flags["TEMP_01"][0] = int(QF.ERRONEOUS)
        g2.inherit_derived_flags(p, cfg())
        assert p.flags["PSAL_01"][0] == QF.MISSING


class TestRunStage2:
    def clean_columns(self):
        return {
            "PRES_01": [0.0, 10.0, 20.0, 30.0, 40.0],
            "TEMP_01": [12.0, 11.0, 10.0, 9.0, 8.0],
            "PSAL_01": [34.0, 34.2, 34.4, 34.6, 34.8],
        }

    def test_clean_profile_is_all_good(self):
        p = prof(self.clean_columns())
        summary = g2.run_stage2([p], cfg())
        assert summary.loc[0, "stage2_failed"] == ""
        assert summary.loc[0, "QCF"] == "0"
        assert all(flags(p, c) == [1] * 5 for c in p.values)

    def test_tests_that_ran_are_recorded(self, no_gsw):
        p = prof(self.clean_columns())
        g2.run_stage2([p], cfg())
        assert p.ran & g2.Test2.GLOBAL_RANGE
        assert p.ran & g2.Test2.SPIKE
        assert not p.ran & g2.Test2.BOTTOM
        assert not p.ran & g2.Test2.TEMPERATURE_INVERSION
        assert not p.ran & g2.Test2.DENSITY_INVERSION

    def test_problems_are_reported_in_the_summary(self):
        columns = self.clean_columns()
        columns["TEMP_01"] = [12.0, 11.0, 25.0, 9.0, 8.0]
        p = prof(columns)
        summary = g2.run_stage2([p], cfg())
        assert "SPIKE" in summary.loc[0, "stage2_failed"]
        assert summary.loc[0, "TEMP_01_doubtful"] >= 1
        assert summary.loc[0, "TEMP_01_erroneous"] == 0
        assert summary.loc[0, "QCF"] != "0"

    def test_failed_flag_is_inherited_by_derived_parameters(self):
        columns = self.clean_columns()
        columns["TEMP_01"] = [12.0, 11.0, 25.0, 9.0, 8.0]
        columns["SIGT_01"] = [26.0] * 5
        p = prof(columns)
        g2.run_stage2([p], cfg())
        assert p.flags["SIGT_01"][2] == QF.DOUBTFUL

    def test_inheritance_can_be_disabled(self):
        columns = self.clean_columns()
        columns["TEMP_01"] = [12.0, 11.0, 25.0, 9.0, 8.0]
        columns["SIGT_01"] = [26.0] * 5
        p = prof(columns)
        g2.run_stage2([p], cfg(inherit_derived_flags=False))
        assert p.flags["SIGT_01"][2] == QF.GOOD

    def test_untested_parameters_can_be_left_unchecked(self):
        p = prof({"PRES_01": [0.0, 1.0], "XXXX_01": [1.0, 2.0]})
        g2.run_stage2([p], cfg(untested_parameters_good=False))
        assert flags(p, "XXXX_01") == [0, 0]
        g2.run_stage2([p], cfg(untested_parameters_good=True))
        assert flags(p, "XXXX_01") == [1, 1]

    def test_upcast_skips_increasing_depth_test(self):
        p = prof({"PRES_01": [40.0, 30.0, 20.0, 10.0, 0.0], "TEMP_01": [8.0, 9.0, 10.0, 11.0, 12.0]})
        g2.run_stage2([p], cfg())
        assert not p.ran & g2.Test2.INCREASING_DEPTH
        assert not p.failed & g2.Test2.INCREASING_DEPTH

    def test_empty_input(self):
        assert len(g2.run_stage2([], cfg())) == 0

    def test_optional_tests_run_when_configured(self):
        p = prof({"DEPH_01": [0.0, 10.0, 20.0, 30.0, 40.0], "TEMP_01": [10.0, 8.0, 9.5, 9.0, 9.2]})
        g2.run_stage2([p], cfg(inversion_amplitude_c=0.5, bathymetry=FakeBathymetry(1000.0)))
        assert p.ran & g2.Test2.TEMPERATURE_INVERSION
        assert p.ran & g2.Test2.BOTTOM
        assert p.failed & g2.Test2.TEMPERATURE_INVERSION


class TestSummaries:
    def test_combined_codes_merge_stage1_and_stage2(self):
        station = g1.Station()
        station.performed = g1.Test.PLATFORM_ID | g1.Test.LOCATION
        station.failed = g1.Test.LOCATION
        p = prof({"TEMP_01": [1.0]})
        p.performed = g2.Test2.GLOBAL_RANGE
        p.failed = g2.Test2.SPIKE
        assert g2.combined_codes(station, p) == (f"{0x5 | 64:X}", f"{0x4 | 4096:X}")

    def test_combined_codes_without_a_station(self):
        p = prof({"TEMP_01": [1.0]})
        p.performed = g2.Test2.GLOBAL_RANGE
        assert g2.combined_codes(None, p) == ("40", "0")

    def test_profile_summary_columns_and_counts(self):
        p = prof({"PRES_01": [0.0, 1.0], "TEMP_01": [1.0, 2.0], "XXXX_01": [1.0, 2.0]})
        p.flags["TEMP_01"][:] = [3, 4]
        p.messages += ["a", "b"]
        row = g2.profile_summary([p]).iloc[0]
        assert row["station"] == "TEST"
        assert row["TEMP_01_doubtful"] == 1
        assert row["TEMP_01_erroneous"] == 1
        assert "PRES_01_doubtful" in row.index
        assert "XXXX_01_doubtful" not in row.index
        assert row["messages"] == "a | b"

    def test_flagged_values_lists_only_doubtful_and_erroneous_levels(self):
        p = prof({"DEPH_01": [0.0, 10.0, 20.0], "TEMP_01": [10.0, 99.0, 10.0]})
        g2.run_stage2([p], cfg())
        df = g2.flagged_values([p])
        assert list(df.columns) == ["station", "parameter", "level", "depth_m", "value", "flag", "tests", "inherited_from"]
        row = df[(df["parameter"] == "TEMP_01") & (df["level"] == 1)].iloc[0]
        assert row["value"] == 99.0
        assert row["depth_m"] == 10.0
        assert row["flag"] == int(QF.ERRONEOUS)
        assert "GLOBAL_RANGE" in row["tests"]
        assert set(df["flag"]) <= {int(QF.DOUBTFUL), int(QF.ERRONEOUS)}

    def test_flagged_values_shows_inheritance(self):
        p = prof({"DEPH_01": [0.0, 10.0], "TEMP_01": [10.0, 99.0], "PSAL_01": [35.0, 35.0]})
        g2.run_stage2([p], cfg())
        df = g2.flagged_values([p])
        psal = df[(df["parameter"] == "PSAL_01") & (df["level"] == 1)].iloc[0]
        assert psal["inherited_from"] == "TEMP_01"
        assert "GLOBAL_RANGE" in psal["tests"]

    def test_flagged_values_empty_when_everything_is_good(self):
        p = prof({"DEPH_01": [0.0, 10.0], "TEMP_01": [10.0, 9.0]})
        g2.run_stage2([p], cfg())
        assert len(g2.flagged_values([p])) == 0


# ---------------------------------------------------------------------------
# Building profiles
# ---------------------------------------------------------------------------
class TestProfileFromArrays:
    def test_copies_inputs_and_marks_nan_as_missing(self):
        source = [1.0, nan, 3.0]
        p = g2.profile_from_arrays("L", 44.0, -63.0, {"TEMP_01": source}, sounding=100.0)
        source[0] = 99.0
        assert p.values["TEMP_01"][0] == 1.0
        assert flags(p, "TEMP_01") == [0, 9, 0]
        assert (p.label, p.source, p.latitude, p.longitude, p.sounding) == ("L", "L", 44.0, -63.0, 100.0)
        assert p.station is None


class TestProfileFromStation:
    @pytest.fixture
    def station(self, sample_odf):
        return g1.station_from_odf(sample_odf, "sample.ODF")

    def test_extracts_measured_columns_only(self, station):
        p = g2.profile_from_station(station)
        assert list(p.values) == ["PRES_01", "TEMP_01"]  # SYTM_01 is skipped
        assert p.values["PRES_01"].tolist() == [1.0, 2.0, 3.0]
        assert p.depth_col == "PRES_01"
        assert p.station is station
        assert (p.latitude, p.longitude, p.sounding) == (44.5, -63.7, 115.0)

    def test_null_values_become_nan_and_missing(self, station):
        station.odf.data.data_frame.loc[1, "PRES_01"] = -99.0
        p = g2.profile_from_station(station)
        assert np.isnan(p.values["PRES_01"][1])
        assert flags(p, "PRES_01") == [0, 9, 0]

    def test_null_string_from_the_parameter_header_is_used(self, station):
        station.odf.parameter_headers[1].null_string = "-5.0"
        station.odf.data.data_frame.loc[0, "PRES_01"] = -5.0
        p = g2.profile_from_station(station)
        assert np.isnan(p.values["PRES_01"][0])

    def test_existing_quality_flag_columns_are_used(self, station):
        station.odf.data.data_frame["QTEMP_01"] = [0, 1, 4]
        p = g2.profile_from_station(station)
        assert flags(p, "TEMP_01") == [0, 1, 4]
        assert "QTEMP_01" not in p.values

    def test_sounding_null_becomes_none(self, station):
        station.sounding = -99.0
        assert g2.profile_from_station(station).sounding is None

    def test_columns_that_are_entirely_null_are_kept_as_all_missing(self, station):
        # Only columns that are NaN *before* null-value replacement are dropped; an all -99 column survives
        # as an all-NaN, all-MISSING column.
        station.odf.data.data_frame["DOXY_01"] = -99.0
        p = g2.profile_from_station(station)
        assert np.isnan(p.values["DOXY_01"]).all()
        assert flags(p, "DOXY_01") == [9, 9, 9]

    def test_columns_that_are_not_numeric_at_all_are_dropped(self, station):
        station.odf.data.data_frame["DOXY_01"] = ["x", "y", "z"]
        assert "DOXY_01" not in g2.profile_from_station(station).values

    def test_non_parameter_columns_are_ignored(self, station):
        station.odf.data.data_frame["notes"] = ["a", "b", "c"]
        station.odf.data.data_frame["CNTR_01"] = [1, 2, 3]
        assert set(g2.profile_from_station(station).values) == {"PRES_01", "TEMP_01"}

    def test_station_without_a_data_frame_raises(self):
        station = g1.Station(odf=object())
        with pytest.raises(AttributeError, match="DataFrame"):
            g2.profile_from_station(station)


class TestDataFrameHelpers:
    def test_get_dataframe_from_data_attribute(self):
        df = pd.DataFrame({"A": [1]})
        assert g2._get_dataframe(type("O", (), {"data": type("D", (), {"data_frame": df})()})()) is df

    def test_get_dataframe_from_alternate_names(self):
        df = pd.DataFrame({"A": [1]})
        assert g2._get_dataframe(type("O", (), {"data": type("D", (), {"df": df})()})()) is df
        assert g2._get_dataframe(type("O", (), {"data_frame": df})()) is df
        assert g2._get_dataframe(type("O", (), {"data": df})()) is df

    def test_null_values_by_parameter_code(self):
        headers = [
            type("H", (), {"code": "PRES_01", "null_string": "-99.0"})(),
            type("H", (), {"code": "'TEMP_01'", "null_string": "", "null_value": "-9.0"})(),
            type("H", (), {"code": "BAD_01", "null_string": "oops"})(),
        ]
        odf = type("O", (), {"parameter_headers": headers})()
        assert g2._null_values(odf) == {"PRES_01": -99.0, "TEMP_01": -9.0}

    def test_null_values_without_headers(self):
        assert g2._null_values(object()) == {}


class TestLoadProfiles:
    def test_skips_stations_without_data(self, sample_odf, caplog):
        good = g1.station_from_odf(sample_odf, "a.ODF")
        raw_only = g1.Station(source="b.ODF", odf=None)
        with caplog.at_level(logging.WARNING, logger="gtspp_stage2"):
            profiles = g2.load_profiles([good, raw_only])
        assert len(profiles) == 1
        assert any("no profile data" in r.message for r in caplog.records)

    def test_unreadable_station_is_logged_and_skipped(self, caplog):
        broken = g1.Station(source="c.ODF", odf=object())
        with caplog.at_level(logging.ERROR, logger="gtspp_stage2"):
            assert g2.load_profiles([broken]) == []
        assert any("No profile data" in r.message for r in caplog.records)


# ---------------------------------------------------------------------------
# End to end
# ---------------------------------------------------------------------------
class TestEndToEnd:
    def test_sample_file_through_both_stages(self, tmp_path, sample_odf_text):
        (tmp_path / "A.ODF").write_text(sample_odf_text, encoding="cp1252")
        stations = g1.load_stations(tmp_path)
        c1 = g1.Stage1Config(known_platforms={"CAPT JACQUES CARTIER"}, now=g1.datetime(2024, 1, 1), max_speed_knots={})
        g1.run_stage1(stations, c1)
        profiles = g2.load_profiles(stations)
        summary = g2.run_stage2(profiles, cfg())
        assert len(summary) == 1
        assert summary.loc[0, "stage2_failed"] == ""
        assert summary.loc[0, "QCP"] != "0"

    def test_main_writes_the_three_csv_files(self, tmp_path, sample_odf_text, monkeypatch, capsys):
        data = tmp_path / "odf"
        data.mkdir()
        (data / "A.ODF").write_text(sample_odf_text, encoding="cp1252")
        platforms = tmp_path / "platforms.txt"
        platforms.write_text("CAPT JACQUES CARTIER\n")
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(
            "sys.argv", ["gtspp_stage2", str(data), "--platforms", str(platforms), "--out-prefix", "out"]
        )
        g2.main()
        for suffix in ("_stage1.csv", "_stage2.csv", "_stage2_flagged_values.csv"):
            assert (tmp_path / f"out{suffix}").exists()
        assert pd.read_csv(tmp_path / "out_stage2.csv").shape[0] == 1
        assert "1 profiles" in capsys.readouterr().out

