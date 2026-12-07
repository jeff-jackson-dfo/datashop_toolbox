"""Tests for datashop_toolbox.odfhdr.OdfHeader (reading, writing and housekeeping of whole ODF files)."""

import pandas as pd
import pytest
from pydantic import ValidationError

from datashop_toolbox.basehdr import BaseHeader
from datashop_toolbox.historyhdr import HistoryHeader
from datashop_toolbox.odfhdr import OdfHeader
from datashop_toolbox.parameterhdr import ParameterHeader


# ---------------------------------------------------------------------------
# Construction and validation
# ---------------------------------------------------------------------------
class TestConstruction:
    def test_defaults(self):
        odf = OdfHeader()
        assert odf.file_specification == ""
        assert odf.odf_specification_version == BaseHeader.NULL_VALUE
        assert odf.quality_header is None
        assert odf.meteo_header is None
        assert odf.parameter_headers == []
        assert odf.history_headers == []
        assert len(odf.data) == 0

    def test_each_instance_gets_its_own_sub_headers(self):
        a, b = OdfHeader(), OdfHeader()
        a.cruise_header.cruise_number = "A"
        assert b.cruise_header.cruise_number == ""
        a.parameter_headers.append(ParameterHeader())
        assert b.parameter_headers == []

    def test_blank_file_specification_is_rejected_on_assignment(self):
        odf = OdfHeader()
        with pytest.raises(ValidationError):
            odf.file_specification = "   "

    def test_list_headers_must_be_header_objects(self):
        odf = OdfHeader()
        with pytest.raises(ValidationError):
            odf.history_headers = ["just a string"]


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------
class TestReadOdf:
    def test_read_header_blocks(self, sample_odf):
        assert sample_odf.file_specification == "CTD_CAR2023573_039_1_DN"
        assert sample_odf.cruise_header.cruise_number == "CAR2023573"
        assert sample_odf.cruise_header.platform == "CAPT JACQUES CARTIER"
        assert sample_odf.event_header.event_number == "039"
        assert sample_odf.event_header.initial_latitude == 44.5
        assert sample_odf.event_header.event_comments == ["first comment", "second comment"]
        assert sample_odf.instrument_header.model == "SBE911PLUS"
        assert len(sample_odf.history_headers) == 1
        assert sample_odf.history_headers[0].processes == ["FIRST PROCESS", "SECOND PROCESS"]
        assert sample_odf.record_header.num_cycle == 3

    def test_read_parameter_headers(self, sample_odf):
        assert sample_odf.get_parameter_codes() == ["SYTM_01", "PRES_01", "TEMP_01"]
        assert sample_odf.get_parameter_names() == ["Time", "Pressure", "Temperature"]

    def test_read_data_records(self, sample_odf):
        data = sample_odf.data
        assert data.parameter_list == ["SYTM_01", "PRES_01", "TEMP_01"]
        assert len(data) == 3
        assert data.data_frame["PRES_01"].tolist() == [1.0, 2.0, 3.0]
        assert data.data_frame["TEMP_01"].tolist() == [3.1, 3.2, 3.3]

    def test_print_formats_are_width_dot_decimals_except_time(self, sample_odf):
        assert sample_odf.data.print_formats == {"SYTM_01": "24", "PRES_01": "11.3", "TEMP_01": "11.4"}

    def test_no_quality_or_meteo_header_in_sample(self, sample_odf):
        assert sample_odf.quality_header is None
        assert sample_odf.meteo_header is None

    def test_read_requires_path_object(self, sample_odf_path):
        with pytest.raises(AssertionError):
            OdfHeader().read_odf(str(sample_odf_path))

    def test_read_quality_header(self, tmp_path, sample_odf_text):
        text = sample_odf_text.replace(
            "RECORD_HEADER,",
            "QUALITY_HEADER,\n  QUALITY_DATE = '12-DEC-2024 12:14:46.00',\n  QUALITY_TESTS = 'Test 1',\n"
            "  QUALITY_COMMENTS = 'A comment',\nRECORD_HEADER,",
        )
        path = tmp_path / "q.ODF"
        path.write_text(text, encoding="cp1252")
        odf = OdfHeader().read_odf(path)
        assert odf.quality_header is not None
        assert odf.quality_header.quality_tests == ["Test 1"]
        assert odf.quality_header.quality_comments == ["A comment"]

    def test_repair_text_fixes_mojibake(self):
        assert OdfHeader.repair_text("CafÃ©") == "Café"

    def test_repair_text_leaves_normal_text_alone(self):
        assert OdfHeader.repair_text("plain ASCII text") == "plain ASCII text"


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------
class TestPrintAndWrite:
    def test_v2_output_structure(self, sample_odf):
        text = sample_odf.print_object()
        lines = text.splitlines()
        assert lines[0] == "ODF_HEADER,"
        assert lines[1] == "  FILE_SPECIFICATION = 'CTD_CAR2023573_039_1_DN',"
        assert "-- DATA --" in lines
        # Header lines end with commas in version 2; the end of the last header does not.
        assert "CRUISE_HEADER," in lines
        assert "  NUM_CYCLE = 3" in lines
        assert sample_odf.odf_specification_version == 2.0

    def test_v2_data_section(self, sample_odf):
        data_lines = sample_odf.print_object().split("-- DATA --\n")[1].splitlines()
        assert data_lines == [
            "'24-MAY-2023 10:00:00.00'       1.000      3.1000",
            "'24-MAY-2023 10:00:01.00'       2.000      3.2000",
            "'24-MAY-2023 10:00:02.00'       3.000      3.3000",
        ]

    def test_v3_output_structure(self, sample_odf):
        text = sample_odf.print_object(file_version=3.0)
        lines = text.splitlines()
        assert lines[0] == "ODF_HEADER"
        assert "  ODF_SPECIFICATION_VERSION = 3.0" in lines
        assert "CRUISE_HEADER" in lines
        assert not any(line.endswith(",") for line in lines[:5])
        assert lines[lines.index("-- DATA --") + 1].startswith("SYTM_01,PRES_01,TEMP_01")

    def test_print_object_requires_float_version(self, sample_odf):
        with pytest.raises(AssertionError):
            sample_odf.print_object(file_version=2)

    def test_print_object_moves_shared_log_into_history(self, sample_odf):
        sample_odf.add_to_log("In Cruise Header field PLATFORM was changed")
        text = sample_odf.print_object()
        assert "  PROCESS = 'In Cruise Header field PLATFORM was changed'" in text
        assert BaseHeader.shared_log_list == []

    def test_round_trip_is_stable(self, sample_odf, tmp_path):
        first = tmp_path / "first.ODF"
        second = tmp_path / "second.ODF"
        sample_odf.write_odf(first)
        reread = OdfHeader().read_odf(first)
        reread.write_odf(second)
        assert first.read_text(encoding="iso-8859-1") == second.read_text(encoding="iso-8859-1")

    def test_round_trip_preserves_data_and_headers(self, sample_odf, tmp_path):
        path = tmp_path / "out.ODF"
        sample_odf.write_odf(path)
        reread = OdfHeader().read_odf(path)
        pd.testing.assert_frame_equal(reread.data.data_frame, sample_odf.data.data_frame)
        assert reread.get_parameter_codes() == sample_odf.get_parameter_codes()
        assert reread.event_header.event_comments == sample_odf.event_header.event_comments
        assert reread.cruise_header.print_object() == sample_odf.cruise_header.print_object()

    def test_write_odf_uses_iso_8859_1(self, sample_odf, tmp_path):
        sample_odf.cruise_header.chief_scientist = "RENÉ"
        path = tmp_path / "accent.ODF"
        sample_odf.write_odf(path)
        assert "RENÉ".encode("iso-8859-1") in path.read_bytes()

    def test_write_odf_argument_checks(self, sample_odf, tmp_path):
        with pytest.raises(AssertionError):
            sample_odf.write_odf(str(tmp_path / "x.ODF"))
        with pytest.raises(AssertionError):
            sample_odf.write_odf(tmp_path / "x.ODF", version=2)


# ---------------------------------------------------------------------------
# Housekeeping
# ---------------------------------------------------------------------------
class TestUpdateOdf:
    def test_counts_are_recalculated(self, sample_odf):
        sample_odf.record_header.num_param = 99
        sample_odf.record_header.num_cycle = 99
        sample_odf.record_header.num_history = 99
        sample_odf.update_odf()
        assert sample_odf.record_header.num_param == 3
        assert sample_odf.record_header.num_cycle == 3
        assert sample_odf.record_header.num_history == 1
        assert sample_odf.record_header.num_calibration == 0
        assert sample_odf.record_header.num_swing == 0

    def test_parameter_min_max_are_recalculated(self, sample_odf):
        sample_odf.data.data_frame.loc[0, "PRES_01"] = 0.5
        sample_odf.update_odf()
        pres = sample_odf.parameter_headers[1]
        assert pres.minimum_value == 0.5
        assert pres.maximum_value == 3.0

    def test_time_parameter_uses_first_and_last_row(self, sample_odf):
        sample_odf.update_odf()
        sytm = sample_odf.parameter_headers[0]
        # ParameterHeader strips the quotes the data lines carry when the value is assigned.
        assert sytm.minimum_value == "24-MAY-2023 10:00:00.00"
        assert sytm.maximum_value == "24-MAY-2023 10:00:02.00"


class TestAddQualityFlags:
    def test_adds_a_flag_column_after_each_measured_parameter(self, sample_odf):
        sample_odf.add_quality_flags()
        assert sample_odf.get_parameter_codes() == ["SYTM_01", "PRES_01", "QPRES_01", "TEMP_01", "QTEMP_01"]
        assert list(sample_odf.data.data_frame.columns) == sample_odf.get_parameter_codes()
        assert sample_odf.data.data_frame["QPRES_01"].tolist() == [0, 0, 0]

    def test_flag_parameter_headers_describe_the_parent(self, sample_odf):
        sample_odf.add_quality_flags()
        qpres = next(p for p in sample_odf.parameter_headers if p.code == "QPRES_01")
        assert qpres.name == "Quality Flag for Parameter: PRES_01"
        assert qpres.units == "none"
        assert qpres.number_valid == 3

    def test_creates_quality_header_with_codes(self, sample_odf):
        sample_odf.add_quality_flags()
        assert sample_odf.quality_header is not None
        assert sample_odf.quality_header.quality_comments[0] == "QUALITY CODES"

    def test_empty_data_raises(self):
        with pytest.raises(ValueError, match="empty"):
            OdfHeader().add_quality_flags()


class TestSmallHelpers:
    def test_generate_file_spec(self, sample_odf):
        assert sample_odf.generate_file_spec() == "CTD_CAR2023573_039_1_DN"

    def test_generate_set_file_spec_uses_set_number(self, sample_odf):
        sample_odf.event_header.set_number = "007"
        assert sample_odf.generate_set_file_spec() == "CTD_CAR2023573_007_1_DN"

    def test_is_parameter_code(self, sample_odf):
        assert sample_odf.is_parameter_code("PRES_01")
        assert not sample_odf.is_parameter_code("PSAL_01")
        with pytest.raises(AssertionError):
            sample_odf.is_parameter_code(5)

    def test_generate_creation_date_is_sytm_shaped(self):
        date = OdfHeader.generate_creation_date()
        assert date == date.upper()
        assert BaseHeader.matches_sytm_format(date)

    def test_add_history_appends_history_header_with_date(self):
        odf = OdfHeader()
        odf.add_history()
        assert len(odf.history_headers) == 1
        assert isinstance(odf.history_headers[0], HistoryHeader)
        assert odf.history_headers[0].creation_date != BaseHeader.SYTM_NULL_VALUE

    def test_add_to_history_appends_process_to_latest_header(self):
        odf = OdfHeader()
        odf.add_history()
        odf.add_history()
        odf.add_to_history("a process")
        assert odf.history_headers[0].processes == []
        assert odf.history_headers[1].processes == ["a process"]

    def test_add_to_history_ignores_none(self):
        odf = OdfHeader()
        odf.add_history()
        odf.add_to_history(None)
        assert odf.history_headers[0].processes == []

    def test_add_to_log_and_add_log_to_history(self):
        odf = OdfHeader()
        odf.add_history()
        odf.add_to_log("one")
        odf.add_to_log("two")
        odf.add_log_to_history()
        assert odf.history_headers[0].processes == ["one", "two"]
        assert BaseHeader.shared_log_list == []

    def test_add_to_log_requires_string(self):
        with pytest.raises(AssertionError):
            OdfHeader().add_to_log(5)

    def test_log_odf_message_self_and_base(self):
        odf = OdfHeader()
        odf.log_odf_message("FILE_SPECIFICATION changed")
        odf.log_odf_message("plain message", type="base")
        assert BaseHeader.shared_log_list == ["In ODF Header field FILE_SPECIFICATION changed", "plain message"]

    def test_null2empty_replaces_null_value_with_none(self):
        df = pd.DataFrame({"a": [1.0, -999.0, 3.0]})
        result = OdfHeader.null2empty(df)
        assert result["a"].isna().tolist() == [False, True, False]
        assert df["a"].tolist() == [1.0, -999.0, 3.0]  # original untouched

    def test_null2empty_requires_dataframe(self):
        with pytest.raises(AssertionError):
            OdfHeader.null2empty([1, 2])


# ---------------------------------------------------------------------------
# Known defects (strict xfail: these start failing the suite as soon as the bug is fixed)
# ---------------------------------------------------------------------------
class TestKnownDefects:
    @pytest.mark.xfail(
        strict=True,
        raises=AttributeError,
        reason="Known bug: add_to_history appends the bare string to history_headers when there is no history "
        "header yet, so print_object (which calls add_log_to_history) later fails with "
        "\"'str' object has no attribute 'print_object'\".",
    )
    def test_logged_change_without_history_header_can_be_printed(self):
        odf = OdfHeader(file_specification="CTD_X_001_1_DN")
        odf.add_to_log("In Cruise Header field PLATFORM was changed")
        odf.print_object()

    @pytest.mark.xfail(
        strict=True,
        reason="Probable bug: CruiseHeader.print_object(3.0) emits AREA_OF_OPERATION, but OdfHeader.print_object "
        "calls it without passing file_version, so version 3 output never contains that line.",
    )
    def test_v3_output_includes_area_of_operation(self, sample_odf):
        assert "  AREA_OF_OPERATION = ''" in sample_odf.print_object(file_version=3.0).splitlines()

    @pytest.mark.xfail(
        strict=True,
        raises=ValidationError,
        reason="Known bug: GeneralCalHeader rejects the quoted dates used in real ODF GENERAL_CAL_HEADER blocks, "
        "so read_odf fails on any file containing one.",
    )
    def test_read_odf_with_general_cal_header(self, tmp_path, sample_odf_text):
        text = sample_odf_text.replace(
            "INSTRUMENT_HEADER,",
            "GENERAL_CAL_HEADER,\n  PARAMETER_CODE = 'PRES_01',\n  CALIBRATION_TYPE = 'LINEAR',\n"
            "  CALIBRATION_DATE = '01-JAN-2020 00:00:00.00',\n  APPLICATION_DATE = '02-JAN-2020 00:00:00.00',\n"
            "  NUMBER_OF_COEFFICIENTS = 2,\n  COEFFICIENTS = 0.0 1.0,\n  CALIBRATION_EQUATION = 'y=a+bx',\n"
            "INSTRUMENT_HEADER,",
        )
        path = tmp_path / "cal.ODF"
        path.write_text(text, encoding="cp1252")
        odf = OdfHeader().read_odf(path)
        assert len(odf.general_cal_headers) == 1
