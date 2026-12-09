"""Tests for datashop_toolbox.parameterhdr.ParameterHeader."""

import pytest

from datashop_toolbox.basehdr import BaseHeader
from datashop_toolbox.parameterhdr import ParameterHeader


def populate(*lines: str) -> ParameterHeader:
    return ParameterHeader().populate_object(list(lines))


class TestDefaultsAndValidation:
    def test_defaults(self):
        header = ParameterHeader()
        assert header.type == ""
        assert header.print_field_width == -999
        assert header.depth == BaseHeader.NULL_VALUE
        assert header.minimum_value is None
        assert (header.number_valid, header.number_null) == (0, 0)

    def test_strings_are_stripped_on_construction_and_assignment(self):
        header = ParameterHeader(name=" 'Pressure' ")
        assert header.name == "Pressure"
        header.units = " 'decibars' "
        assert header.units == "decibars"

    @pytest.mark.parametrize(
        ("value", "expected"), [("3", True), ("3.0", True), (4.0, True), ("3.5", False), ("x", False)]
    )
    def test_is_float_and_int(self, value, expected):
        assert ParameterHeader.is_float_and_int(value) is expected


class TestPopulateObject:
    def test_basic_double_parameter(self):
        header = populate(
            "TYPE = 'DOUB'",
            "NAME = 'Pressure'",
            "UNITS = 'decibars'",
            "CODE = 'PRES_01'",
            "NULL_VALUE = -99",
            "PRINT_FIELD_ORDER = 2",
            "PRINT_FIELD_WIDTH = 11",
            "PRINT_DECIMAL_PLACES = 3",
            "ANGLE_OF_SECTION = -999.0",
            "DEPTH = 0.0",
            "MINIMUM_VALUE = 1.0",
            "MAXIMUM_VALUE = 10.0",
            "NUMBER_VALID = 10",
            "NUMBER_NULL = 0",
        )
        assert header.type == "DOUB"
        assert header.code == "PRES_01"
        assert header.null_string == "-99.0"
        assert header.print_field_order == 2
        assert header.print_field_width == 11
        assert header.print_decimal_places == 3
        assert header.depth == 0.0
        assert header.minimum_value == 1.0
        assert header.maximum_value == 10.0
        assert header.number_valid == 10

    def test_unknown_keys_are_ignored(self):
        header = populate("SOMETHING_ELSE = 1")
        assert header.type == ""

    def test_wmo_code_fills_empty_code(self):
        header = populate("WMO_CODE = 'PRESPR01'")
        assert header.wmo_code == "PRESPR01"
        assert header.code == "PRESPR01"

    def test_wmo_code_does_not_override_existing_code(self):
        header = populate("CODE = 'PRES_01'", "WMO_CODE = 'PRESPR01'")
        assert header.code == "PRES_01"

    def test_integer_type_converts_min_max_to_int(self):
        header = populate("TYPE = 'INTE'", "MINIMUM_VALUE = 3.0", "MAXIMUM_VALUE = 9")
        assert header.minimum_value == 3
        assert isinstance(header.minimum_value, int)
        assert header.maximum_value == 9

    def test_integer_type_rejects_non_integral_value(self):
        with pytest.raises(ValueError, match="Invalid integer value"):
            populate("TYPE = 'INTE'", "MINIMUM_VALUE = 3.5")

    def test_unknown_type_sets_min_max_to_null_value(self):
        header = populate("TYPE = 'CHAR'", "MINIMUM_VALUE = 1", "MAXIMUM_VALUE = 2")
        assert header.minimum_value == BaseHeader.NULL_VALUE
        assert header.maximum_value == BaseHeader.NULL_VALUE

    def test_sytm_values_are_normalised(self):
        header = populate(
            "TYPE = 'SYTM'",
            "NULL_VALUE = '17-NOV-1858 00:00:00.00'",
            "MINIMUM_VALUE = '24-MAY-2023 10:00:00.00'",
            "MAXIMUM_VALUE = '25-MAY-2023 10:00:00.00'",
        )
        assert header.null_string == "17-NOV-1858 00:00:00.00"
        assert header.minimum_value == "24-MAY-2023 10:00:00.00"
        assert header.maximum_value == "25-MAY-2023 10:00:00.00"

    def test_sytm_unparseable_value_falls_back_to_null_date(self):
        header = populate("TYPE = 'SYTM'", "MINIMUM_VALUE = garbage")
        assert header.minimum_value == BaseHeader.SYTM_NULL_VALUE

    def test_fortran_exponent_in_depth(self):
        assert populate("DEPTH = 1.5D+01").depth == 15.0


class TestPrintObject:
    @pytest.fixture
    def double_header(self):
        return ParameterHeader(
            type="DOUB",
            name="Pressure",
            units="decibars",
            code="PRES_01",
            null_string="-99.0",
            print_field_width=11,
            print_decimal_places=3,
            minimum_value=1.0,
            maximum_value=10.0,
            number_valid=10,
        )

    def test_double_parameter_output(self, double_header):
        assert double_header.print_object().splitlines() == [
            "PARAMETER_HEADER",
            "  TYPE = 'DOUB'",
            "  NAME = 'Pressure'",
            "  UNITS = 'decibars'",
            "  CODE = 'PRES_01'",
            "  NULL_VALUE = -99.0",
            "  PRINT_FIELD_WIDTH = 11",
            "  PRINT_DECIMAL_PLACES = 3",
            "  ANGLE_OF_SECTION = -999.0",
            "  MAGNETIC_VARIATION = -999.0",
            "  DEPTH = -999.0",
            "  MINIMUM_VALUE = 1.000",
            "  MAXIMUM_VALUE = 10.000",
            "  NUMBER_VALID = 10",
            "  NUMBER_NULL = 0",
        ]

    def test_wmo_code_only_printed_when_set(self, double_header):
        assert "WMO_CODE" not in double_header.print_object()
        double_header.wmo_code = "PRESPR01"
        assert "  WMO_CODE = 'PRESPR01'" in double_header.print_object()

    def test_print_field_order_only_for_version_3(self, double_header):
        double_header.print_field_order = 2
        assert "PRINT_FIELD_ORDER" not in double_header.print_object()
        assert "  PRINT_FIELD_ORDER = 2" in double_header.print_object(3.0)

    def test_integer_parameter_prints_integers(self):
        header = ParameterHeader(type="INTE", code="CNTR_01", null_string="-99", minimum_value=1.0, maximum_value=5.0)
        text = header.print_object()
        assert "  MINIMUM_VALUE = 1" in text.splitlines()
        assert "  MAXIMUM_VALUE = 5" in text.splitlines()

    def test_sytm_parameter_prints_quoted_dates(self):
        header = ParameterHeader(
            type="SYTM",
            code="SYTM_01",
            units="GMT",
            null_string="17-NOV-1858 00:00:00.00",
            minimum_value="24-MAY-2023 10:00:00.00",
            maximum_value="24-MAY-2023 10:00:02.00",
        )
        lines = header.print_object().splitlines()
        assert "  NULL_VALUE = '17-NOV-1858 00:00:00.00'" in lines
        assert "  MINIMUM_VALUE = '24-MAY-2023 10:00:00.00'" in lines
        assert "  MAXIMUM_VALUE = '24-MAY-2023 10:00:02.00'" in lines

    def test_version_below_two_is_rejected(self, double_header):
        with pytest.raises(AssertionError):
            double_header.print_object(1.0)

    def test_populate_print_round_trip(self, double_header):
        text = double_header.print_object()
        restored = ParameterHeader().populate_object(text.splitlines()[1:])
        assert restored.print_object() == text


def test_log_parameter_message():
    ParameterHeader().log_parameter_message("units", "a", "b")
    assert BaseHeader.shared_history_messages == ["In Parameter Header field UNITS was changed from 'a' to 'b'"]
