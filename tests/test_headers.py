"""Tests for the individual ODF header models (cruise, event, history, quality, record, instrument, general cal)."""

import numpy as np
import pytest
from pydantic import ValidationError

from datashop_toolbox.basehdr import BaseHeader
from datashop_toolbox.cruisehdr import CruiseHeader
from datashop_toolbox.eventhdr import EventHeader
from datashop_toolbox.generalhdr import GeneralCalHeader
from datashop_toolbox.historyhdr import HistoryHeader
from datashop_toolbox.instrumenthdr import InstrumentHeader
from datashop_toolbox.qualityhdr import QualityHeader
from datashop_toolbox.recordhdr import RecordHeader

NULL_DATE = BaseHeader.SYTM_NULL_VALUE


# ---------------------------------------------------------------------------
# CruiseHeader
# ---------------------------------------------------------------------------
class TestCruiseHeader:
    def test_defaults(self):
        header = CruiseHeader()
        assert header.country_institute_code == 0
        assert header.cruise_number == ""
        assert header.start_date == NULL_DATE
        assert header.end_date == NULL_DATE

    def test_strings_are_stripped_of_quotes_and_spaces(self):
        header = CruiseHeader(cruise_number="  'CAR2023573' ", platform=" 'CCGS X' ")
        assert header.cruise_number == "CAR2023573"
        assert header.platform == "CCGS X"

    def test_dates_are_normalised(self):
        header = CruiseHeader(start_date="24-may-2023 00:00:00.00")
        assert header.start_date == "24-MAY-2023 00:00:00.00"

    def test_empty_date_becomes_null_value(self):
        # Compare ignoring the number of fractional digits (the date validators run in sequence).
        assert CruiseHeader(start_date="   ").start_date.startswith("17-NOV-1858 00:00:00.")

    def test_bad_date_raises(self):
        with pytest.raises(ValidationError, match="Invalid date format"):
            CruiseHeader(start_date="2023-05-24")

    def test_assignment_is_validated(self):
        header = CruiseHeader()
        header.cruise_number = "  'X'  "
        assert header.cruise_number == "X"
        with pytest.raises(ValidationError):
            header.start_date = "2023-05-24"

    def test_populate_object_sets_known_fields_and_ignores_unknown(self):
        header = CruiseHeader().populate_object(
            [
                "COUNTRY_INSTITUTE_CODE = 1810",
                "CRUISE_NUMBER = 'ABC123'",
                "START_DATE = '01-JAN-2020 00:00:00.00'",
                "NOT_A_FIELD = 7",
            ]
        )
        assert int(header.country_institute_code) == 1810
        assert header.cruise_number == "ABC123"
        assert header.start_date == "01-JAN-2020 00:00:00.00"
        assert not hasattr(header, "not_a_field")

    def test_print_object_v2_excludes_area_of_operation(self):
        text = CruiseHeader(cruise_number="X1").print_object()
        assert text.splitlines()[0] == "CRUISE_HEADER"
        assert "  CRUISE_NUMBER = 'X1'" in text
        assert "AREA_OF_OPERATION" not in text

    def test_print_object_v3_includes_area_of_operation(self):
        text = CruiseHeader(area_of_operation="LABRADOR SEA").print_object(3.0)
        assert "  AREA_OF_OPERATION = 'LABRADOR SEA'" in text

    def test_print_object_requires_float_version(self):
        with pytest.raises(AssertionError):
            CruiseHeader().print_object(2)

    def test_print_populate_round_trip(self):
        original = CruiseHeader(
            country_institute_code=1810,
            cruise_number="CAR2023573",
            organization="DFO BIO",
            chief_scientist="MARC RINGUETTE",
            start_date="24-MAY-2023 00:00:00.00",
            end_date="12-JUN-2023 00:00:00.00",
            platform="CAPT JACQUES CARTIER",
            cruise_name="LABRADOR SEA",
            cruise_description="AZOMP",
        )
        lines = original.print_object().splitlines()[1:]
        restored = CruiseHeader().populate_object(lines)
        assert restored.print_object() == original.print_object()

    def test_log_cruise_message_quotes_text_fields_only(self):
        header = CruiseHeader()
        header.log_cruise_message("platform", "A", "B")
        header.log_cruise_message("country_institute_code", 1, 2)
        assert BaseHeader.shared_history_messages == [
            'In Cruise Header field PLATFORM was changed from "A" to "B"',
            "In Cruise Header field COUNTRY_INSTITUTE_CODE was changed from 1 to 2",
        ]


# ---------------------------------------------------------------------------
# EventHeader
# ---------------------------------------------------------------------------
class TestEventHeader:
    def test_defaults_are_null_sentinels(self):
        header = EventHeader()
        assert header.initial_latitude == BaseHeader.NULL_VALUE
        assert header.sounding == BaseHeader.NULL_VALUE
        assert header.creation_date == NULL_DATE
        assert header.event_comments == []

    def test_float_fields_accept_float_str_and_numpy(self):
        header = EventHeader(initial_latitude="44.5", initial_longitude=np.float64(-63.7), sounding=115.0)
        assert header.initial_latitude == 44.5
        assert header.initial_longitude == -63.7
        assert type(header.initial_longitude) is float
        assert header.sounding == 115.0

    def test_float_field_rejects_int(self):
        with pytest.raises(TypeError):
            EventHeader(initial_latitude=44)

    def test_float_field_rejects_non_numeric_string(self):
        with pytest.raises(ValueError, match="cannot be converted to float"):
            EventHeader(max_depth="deep")

    def test_strings_strip_quotes_asterisks_and_spaces(self):
        assert EventHeader(station_name=" '*AR7W_01*' ").station_name == "AR7W_01"

    def test_set_event_comment_appends_when_number_is_zero(self):
        header = EventHeader()
        header.set_event_comment("one")
        header.set_event_comment("two")
        assert header.event_comments == ["one", "two"]

    def test_set_event_comment_replaces_existing_comment(self):
        header = EventHeader()
        header.set_event_comment("one")
        header.set_event_comment("two")
        header.set_event_comment("TWO!", 2)
        assert header.event_comments == ["one", "TWO!"]

    def test_set_event_comment_appends_when_number_out_of_range(self):
        header = EventHeader()
        header.set_event_comment("one")
        header.set_event_comment("far", 9)
        assert header.event_comments == ["one", "far"]

    def test_set_event_comment_strips_quotes(self):
        header = EventHeader()
        header.set_event_comment(" 'quoted' ")
        assert header.event_comments == ["quoted"]

    def test_set_event_comment_type_checks(self):
        header = EventHeader()
        with pytest.raises(AssertionError):
            header.set_event_comment(5)  # type: ignore[arg-type]
        with pytest.raises(AssertionError):
            header.set_event_comment("x", "1")  # type: ignore[arg-type]

    def test_populate_object_accumulates_repeated_comments(self):
        header = EventHeader().populate_object(
            [
                "DATA_TYPE = 'CTD'",
                "EVENT_QUALIFIER1 = '1'",
                "INITIAL_LATITUDE = 44.5",
                "EVENT_COMMENTS = 'one'",
                "EVENT_COMMENTS = 'two'",
            ]
        )
        assert header.data_type == "CTD"
        assert header.event_qualifier1 == "1"
        assert header.initial_latitude == 44.5
        assert header.event_comments == ["one", "two"]

    def test_populate_object_requires_list(self):
        with pytest.raises(AssertionError):
            EventHeader().populate_object("DATA_TYPE = 'CTD'")  # type: ignore[arg-type]

    def test_print_object_formats_numbers(self):
        header = EventHeader(
            initial_latitude=44.5,
            initial_longitude=-63.7,
            min_depth=0.0,
            max_depth=100.0,
            sounding=115.0,
            depth_off_bottom=15.0,
            sampling_interval=0.125,
        )
        text = header.print_object()
        assert "  INITIAL_LATITUDE = 44.500000" in text
        assert "  INITIAL_LONGITUDE = -63.700000" in text
        assert "  MIN_DEPTH = 0.00" in text
        assert "  MAX_DEPTH = 100.00" in text
        assert "  SOUNDING = 115.00" in text
        assert "  DEPTH_OFF_BOTTOM = 15.00" in text
        assert "  SAMPLING_INTERVAL = 0.125" in text

    def test_print_object_leaves_null_values_unformatted(self):
        text = EventHeader().print_object()
        assert "  INITIAL_LATITUDE = -999.0" in text
        assert "  SOUNDING = -999.0" in text

    def test_print_object_empty_comment_placeholder(self):
        assert EventHeader().print_object().splitlines()[-1] == "  EVENT_COMMENTS = ''"

    def test_print_object_one_line_per_comment(self):
        header = EventHeader()
        header.set_event_comment("a")
        header.set_event_comment("b")
        lines = header.print_object().splitlines()
        assert lines[-2:] == ["  EVENT_COMMENTS = 'a'", "  EVENT_COMMENTS = 'b'"]

    def test_log_event_message_formats(self):
        header = EventHeader()
        header.log_event_message("station_name", "A", "B")
        header.log_event_message("sounding", 1.0, 2.0)
        assert BaseHeader.shared_history_messages == [
            'In Event Header field STATION_NAME was changed from "A" to "B"',
            "In Event Header field SOUNDING was changed from 1.0 to 2.0",
        ]

    def test_log_event_message_for_comments_points_to_setter(self):
        from unittest.mock import MagicMock

        header = EventHeader()
        header.logger = MagicMock()
        header.log_event_message("event_comments", [], ["x"])
        header.logger.info.assert_called_once()
        assert BaseHeader.shared_history_messages == []


# ---------------------------------------------------------------------------
# HistoryHeader
# ---------------------------------------------------------------------------
class TestHistoryHeader:
    def test_defaults(self):
        header = HistoryHeader()
        assert header.creation_date == NULL_DATE
        assert header.processes == []

    def test_creation_date_is_uppercased_on_assignment(self):
        header = HistoryHeader()
        header.creation_date = "01-jun-2021 00:00:00.00"
        assert header.creation_date == "01-JUN-2021 00:00:00.00"

    def test_processes_none_becomes_empty_list(self):
        assert HistoryHeader(processes=None).processes == []

    def test_processes_single_string_becomes_list(self):
        assert HistoryHeader(processes="  'ONE' ").processes == ["ONE"]

    def test_add_process_strips_quotes(self):
        header = HistoryHeader()
        header.add_process(" 'FIRST' ")
        assert header.processes == ["FIRST"]

    def test_set_process_append_and_replace(self):
        header = HistoryHeader()
        header.set_process("a")
        header.set_process("b")
        header.set_process("B2", 2)
        header.set_process("far", 10)
        assert header.processes == ["a", "B2", "far"]

    def test_find_process_returns_zero_based_indices(self):
        header = HistoryHeader(processes=["read file", "edit variable", "edit header"])
        assert header.find_process("edit") == [1, 2]
        assert header.find_process("zzz") == []

    def test_populate_object(self):
        header = HistoryHeader().populate_object(
            ["CREATION_DATE = '01-jun-2021 00:00:00.00'", "PROCESS = 'A'", "PROCESS = 'B'", "OTHER = 'ignored'"]
        )
        assert header.creation_date == "01-JUN-2021 00:00:00.00"
        assert header.processes == ["A", "B"]

    def test_populate_object_requires_list(self):
        with pytest.raises(AssertionError):
            HistoryHeader().populate_object("PROCESS = 'A'")  # type: ignore[arg-type]

    def test_print_object_empty_process_placeholder(self):
        assert HistoryHeader().print_object().splitlines()[-1] == "  PROCESS = ''"

    def test_print_object_lists_each_process(self):
        header = HistoryHeader(creation_date="01-JUN-2021 00:00:00.00", processes=["A", "B"])
        assert header.print_object().splitlines() == [
            "HISTORY_HEADER",
            "  CREATION_DATE = '01-JUN-2021 00:00:00.00'",
            "  PROCESS = 'A'",
            "  PROCESS = 'B'",
        ]

    def test_log_history_message(self):
        HistoryHeader().log_history_message("process", "old", "new")
        assert BaseHeader.shared_history_messages == ['In History Header field PROCESS was changed from "old" to "new"']


# ---------------------------------------------------------------------------
# QualityHeader
# ---------------------------------------------------------------------------
class TestQualityHeader:
    def test_defaults(self):
        header = QualityHeader()
        assert header.quality_date == NULL_DATE
        assert header.quality_tests == []
        assert header.quality_comments == []

    def test_lists_accept_none_and_single_string(self):
        assert QualityHeader(quality_tests=None).quality_tests == []
        assert QualityHeader(quality_comments="one").quality_comments == ["one"]

    def test_set_and_add_tests(self):
        header = QualityHeader()
        header.add_quality_test("Test 1")
        header.set_quality_test("Test 2")
        header.set_quality_test("Test 1b", 1)
        assert header.quality_tests == ["Test 1b", "Test 2"]

    def test_set_and_add_comments(self):
        header = QualityHeader()
        header.add_quality_comment("c1")
        header.set_quality_comment("c2")
        header.set_quality_comment("c1b", 1)
        assert header.quality_comments == ["c1b", "c2"]

    def test_add_quality_codes_fills_in_defaults(self):
        header = QualityHeader()
        header.add_quality_codes()
        assert header.quality_date != NULL_DATE
        assert header.quality_tests == ["No quality tests performed"]
        assert header.quality_comments[0] == "QUALITY CODES"
        assert len(header.quality_comments) == 8
        assert any("Value seems erroneous" in c for c in header.quality_comments)

    def test_add_quality_codes_is_idempotent(self):
        header = QualityHeader()
        header.add_quality_codes()
        header.add_quality_codes()
        assert len(header.quality_comments) == 8
        assert len(header.quality_tests) == 1

    def test_add_quality_codes_keeps_existing_date_and_tests(self):
        header = QualityHeader(quality_date="12-DEC-2024 12:14:46.00", quality_tests=["Test 2.1"])
        header.add_quality_codes()
        assert header.quality_date == "12-DEC-2024 12:14:46.00"
        assert header.quality_tests == ["Test 2.1"]

    def test_add_qcff_info(self):
        header = QualityHeader()
        header.add_qcff_info()
        assert header.quality_comments[0] == "QCFF CHANNEL"
        assert header.quality_tests == ["No quality tests performed"]
        header.add_qcff_info()
        assert header.quality_comments.count("QCFF CHANNEL") == 1

    def test_populate_object(self):
        header = QualityHeader().populate_object(
            [
                "QUALITY_DATE = '12-DEC-2024 12:14:46.00'",
                "QUALITY_TESTS = 'Test 1'",
                "QUALITY_TESTS = 'Test 2'",
                "QUALITY_COMMENTS = 'A comment'",
            ]
        )
        assert header.quality_date == "12-DEC-2024 12:14:46.00"
        assert header.quality_tests == ["Test 1", "Test 2"]
        assert header.quality_comments == ["A comment"]

    def test_print_object_placeholders_when_empty(self):
        lines = QualityHeader().print_object().splitlines()
        assert lines[-2:] == ["  QUALITY_TESTS = ''", "  QUALITY_COMMENTS = ''"]

    def test_print_object_round_trip(self):
        original = QualityHeader(
            quality_date="12-DEC-2024 12:14:46.00", quality_tests=["T1", "T2"], quality_comments=["C1"]
        )
        restored = QualityHeader().populate_object(original.print_object().splitlines()[1:])
        assert restored.print_object() == original.print_object()

    def test_bad_date_raises(self):
        with pytest.raises(ValidationError):
            QualityHeader(quality_date="yesterday")

    def test_log_quality_message(self):
        QualityHeader().log_quality_message("quality_date", "a", "b")
        assert BaseHeader.shared_history_messages == [
            "In Quality Header field QUALITY_DATE was changed from 'a' to 'b'"
        ]


# ---------------------------------------------------------------------------
# RecordHeader
# ---------------------------------------------------------------------------
class TestRecordHeader:
    def test_defaults_are_zero(self):
        header = RecordHeader()
        assert (header.num_calibration, header.num_swing, header.num_history) == (0, 0, 0)
        assert (header.num_cycle, header.num_param) == (0, 0)

    @pytest.mark.parametrize(("raw", "expected"), [("7", 7), (" 7.0 ", 7), (7.9, 7), (None, 0)])
    def test_ints_are_coerced(self, raw, expected):
        assert RecordHeader(num_cycle=raw).num_cycle == expected

    def test_assignment_is_validated(self):
        header = RecordHeader()
        header.num_param = "17"  # type: ignore[arg-type]
        assert header.num_param == 17

    def test_populate_object(self):
        header = RecordHeader().populate_object(
            ["NUM_CALIBRATION = 1", "NUM_HISTORY = 3", "NUM_SWING = 0", "NUM_PARAM = 5", "NUM_CYCLE = 1000"]
        )
        assert (header.num_calibration, header.num_history, header.num_swing) == (1, 3, 0)
        assert (header.num_param, header.num_cycle) == (5, 1000)

    def test_populate_object_requires_list(self):
        with pytest.raises(AssertionError):
            RecordHeader().populate_object("NUM_CYCLE = 1")  # type: ignore[arg-type]

    def test_print_object_order(self):
        header = RecordHeader(num_calibration=1, num_history=2, num_swing=3, num_param=4, num_cycle=5)
        assert header.print_object().splitlines() == [
            "RECORD_HEADER",
            "  NUM_CALIBRATION = 1",
            "  NUM_HISTORY = 2",
            "  NUM_SWING = 3",
            "  NUM_PARAM = 4",
            "  NUM_CYCLE = 5",
        ]

    def test_log_record_message(self):
        RecordHeader().log_record_message("num_param", 5, 17)
        assert BaseHeader.shared_history_messages == ["In Record Header field NUM_PARAM was changed from 5 to 17"]

    def test_log_record_message_requires_string_field(self):
        with pytest.raises(AssertionError):
            RecordHeader().log_record_message(5, 1, 2)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# InstrumentHeader
# ---------------------------------------------------------------------------
class TestInstrumentHeader:
    def test_strips_quotes_and_spaces(self):
        header = InstrumentHeader(model=" 'SBE911PLUS' ")
        assert header.model == "SBE911PLUS"

    def test_assignment_is_validated(self):
        header = InstrumentHeader()
        header.serial_number = " '09P1234' "
        assert header.serial_number == "09P1234"

    def test_populate_object_maps_inst_type_to_instrument_type(self):
        header = InstrumentHeader().populate_object(
            ["INST_TYPE = 'SEABIRD'", "MODEL = 'SBE911PLUS'", "SERIAL_NUMBER = '09P1234'", "DESCRIPTION = 'CTD'"]
        )
        assert header.instrument_type == "SEABIRD"
        assert header.model == "SBE911PLUS"
        assert header.serial_number == "09P1234"
        assert header.description == "CTD"

    def test_print_object(self):
        header = InstrumentHeader(instrument_type="SEABIRD", model="SBE911PLUS", serial_number="1", description="CTD")
        assert header.print_object().splitlines() == [
            "INSTRUMENT_HEADER",
            "  INST_TYPE = 'SEABIRD'",
            "  MODEL = 'SBE911PLUS'",
            "  SERIAL_NUMBER = '1'",
            "  DESCRIPTION = 'CTD'",
        ]

    def test_log_instrument_message_quotes_empty_old_value(self):
        InstrumentHeader().log_instrument_message("model", "", "SBE9")
        assert BaseHeader.shared_history_messages == ["In Instrument Header field MODEL was changed from '' to 'SBE9'"]


# ---------------------------------------------------------------------------
# GeneralCalHeader
# ---------------------------------------------------------------------------
class TestGeneralCalHeader:
    def test_parameter_code_is_uppercased(self):
        assert GeneralCalHeader(parameter_code=" 'pres_01' ").parameter_code == "PRES_01"

    def test_coefficients_from_whitespace_string(self):
        assert GeneralCalHeader(coefficients="1 2.5").coefficients == [1.0, 2.5]

    @pytest.mark.parametrize("raw", [None, "", "   "])
    def test_empty_coefficients(self, raw):
        assert GeneralCalHeader(coefficients=raw).coefficients == []

    def test_coefficients_from_list_are_floats(self):
        coefficients = GeneralCalHeader(coefficients=[1, "2"]).coefficients
        assert coefficients == [1.0, 2.0]
        assert all(isinstance(c, float) for c in coefficients)

    def test_number_coefficients_coercion(self):
        assert GeneralCalHeader(number_coefficients="3.0").number_coefficients == 3
        assert GeneralCalHeader(number_coefficients=None).number_coefficients == 0

    def test_comments_coercion(self):
        assert GeneralCalHeader(calibration_comments=None).calibration_comments == []
        assert GeneralCalHeader(calibration_comments=" 'one' ").calibration_comments == ["one"]

    def test_set_coefficient_appends_replaces_and_updates_count(self):
        header = GeneralCalHeader()
        header.set_coefficient(1.0)
        header.set_coefficient(2.0)
        assert header.number_coefficients == 2
        header.set_coefficient(9.0, 1)
        assert header.coefficients == [9.0, 2.0]
        assert header.number_coefficients == 2

    def test_set_coefficient_validates_arguments(self):
        header = GeneralCalHeader()
        with pytest.raises(AssertionError):
            header.set_coefficient(1)  # int, not float
        with pytest.raises(AssertionError):
            header.set_coefficient(1.0, "1")  # type: ignore[arg-type]
        with pytest.raises(AssertionError):
            header.set_coefficient(1.0, -1)

    def test_calibration_comments_helpers(self):
        header = GeneralCalHeader()
        header.add_calibration_comment(" 'a' ")
        header.set_calibration_comment("b")
        header.set_calibration_comment("a2", 1)
        assert header.calibration_comments == ["a2", "b"]

    def test_populate_object(self):
        header = GeneralCalHeader().populate_object(
            [
                "PARAMETER_CODE = 'tv290c'",
                "CALIBRATION_TYPE = 'Linear'",
                "CALIBRATION_DATE = 01-JAN-2020 00:00:00.00",
                "APPLICATION_DATE = 02-JAN-2020 00:00:00.00",
                "COEFFICIENTS = 1.0 2.0 3.0",
                "CALIBRATION_EQUATION = 'y = a + b x'",
                "CALIBRATION_COMMENTS = 'note'",
            ]
        )
        assert header.parameter_code == "TV290C"
        assert header.calibration_type == "Linear"
        assert header.calibration_date == "01-JAN-2020 00:00:00.00"
        assert header.coefficients == [1.0, 2.0, 3.0]
        assert header.number_coefficients == 3
        assert header.calibration_equation == "y = a + b x"
        assert header.calibration_comments == ["note"]

    def test_populate_object_accepts_quoted_dates(self):
        header = GeneralCalHeader().populate_object(["CALIBRATION_DATE = '01-JAN-2020 00:00:00.00'"])
        assert header.calibration_date == "01-JAN-2020 00:00:00.00"

    def test_print_object_uses_scientific_notation_for_coefficients(self):
        header = GeneralCalHeader(coefficients=[1.0, 2.5])
        assert "  COEFFICIENTS = 1.00000000e+00 2.50000000e+00" in header.print_object()

    def test_print_object_lists_comments(self):
        header = GeneralCalHeader(calibration_comments=["a", "b"])
        assert header.print_object().splitlines()[-2:] == [
            "  CALIBRATION_COMMENTS = 'a'",
            "  CALIBRATION_COMMENTS = 'b'",
        ]

    def test_log_general_message(self):
        GeneralCalHeader().log_general_message("parameter_code", "a", "b")
        assert BaseHeader.shared_history_messages == [
            "In General Cal Header field PARAMETER_CODE was changed from 'a' to 'b'"
        ]
