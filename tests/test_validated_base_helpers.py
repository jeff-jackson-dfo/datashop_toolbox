"""Tests for the helper functions and ValidatedBase model in datashop_toolbox.validated_base.

Note: ``tests/test_validated_base.py`` and ``tests/test_file_handling.py`` hold older tests; this module
covers the same module as it currently behaves (see the notes on defaults and ``X | None`` annotations below).
"""

import pandas as pd
import pytest
from pydantic import ValidationError

from datashop_toolbox.basehdr import BaseHeader
from datashop_toolbox.validated_base import (
    ValidatedBase,
    add_commas,
    check_datetime,
    check_string,
    clean_strings,
    coerce_datetime,
    convert_dataframe,
    convert_to_float,
    find_lines_with_text,
    get_current_date_time,
    is_valid_datetime,
    list_to_dict,
    matches_datetime_format,
    read_file_lines,
    split_lines_into_dict,
    split_string_with_quotes,
)


# ---------------------------------------------------------------------------
# ValidatedBase
# ---------------------------------------------------------------------------
class Model(ValidatedBase):
    # Plain (non-Optional) annotations: the null-filling validator compares the annotation with
    # ``float``/``int``/``str``/``list`` directly, so ``float | None`` would not be recognised.
    temperature: float = 0.0
    station_id: int = 0
    notes: str = ""
    cruise_date: str = ""
    values: list = []


class TestValidatedBase:
    def test_none_float_becomes_null_value(self):
        assert Model(temperature=None).temperature == BaseHeader.NULL_VALUE

    def test_none_int_becomes_int_null_value(self):
        station_id = Model(station_id=None).station_id
        assert station_id == -999
        assert isinstance(station_id, int)

    def test_none_date_str_becomes_sytm_null_value(self):
        assert Model(cruise_date=None).cruise_date == BaseHeader.SYTM_NULL_VALUE

    def test_none_list_becomes_empty_list(self):
        assert Model(values=None).values == []

    def test_none_plain_str_is_not_replaced(self):
        # A non-date ``str`` field has no sentinel, so ``None`` fails normal str validation.
        with pytest.raises(ValidationError):
            Model(notes=None)

    def test_quotes_and_spaces_are_stripped(self):
        assert Model(notes="  'quoted text'  ").notes == "quoted text"

    def test_valid_date_is_normalised_to_two_decimal_places_uppercase(self):
        assert Model(cruise_date="10-sep-2023 10:45:43.123456").cruise_date == "10-SEP-2023 10:45:43.12"

    def test_invalid_date_format_raises(self):
        with pytest.raises(ValidationError, match="Invalid date format"):
            Model(cruise_date="2023-09-10 10:45:43")

    def test_non_date_string_fields_are_not_date_checked(self):
        assert Model(notes="2023-09-10").notes == "2023-09-10"

    def test_extra_fields_are_allowed(self):
        assert Model(extra_field=5).extra_field == 5

    def test_defaults_are_not_validated(self):
        # Pydantic skips validators for defaults, so no normalisation happens for an untouched field.
        assert Model().cruise_date == ""


# ---------------------------------------------------------------------------
# Small conversion helpers
# ---------------------------------------------------------------------------
class TestListAndStringHelpers:
    def test_list_to_dict_pairs_elements(self):
        assert list_to_dict(["a", 1, "b", 2]) == {"a": 1, "b": 2}

    def test_list_to_dict_empty(self):
        assert list_to_dict([]) == {}

    def test_list_to_dict_rejects_non_list(self):
        with pytest.raises(TypeError):
            list_to_dict("ab")

    def test_list_to_dict_odd_length_raises(self):
        with pytest.raises(IndexError):
            list_to_dict(["a"])

    def test_split_lines_into_dict(self):
        assert split_lines_into_dict(["KEY", "VALUE"]) == {"KEY": "VALUE"}

    def test_split_lines_into_dict_requires_list(self):
        with pytest.raises(AssertionError):
            split_lines_into_dict("KEY=VALUE")

    def test_clean_strings(self):
        assert clean_strings(["a, ", " b,,", "c"]) == ["a", "b", "c"]

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("1.5D+02", "1.5E+02"),
            ("-2.0D-3", "-2.0E-3"),
            ("HELLO D1", "HELLO D1"),
            ("", ""),
            (None, ""),
        ],
    )
    def test_check_string(self, value, expected):
        assert check_string(value) == expected

    def test_check_string_rejects_non_string(self):
        with pytest.raises(TypeError):
            check_string(5)

    def test_split_string_with_quotes_keeps_quoted_token_together(self):
        tokens = split_string_with_quotes("'24-MAY-2023 10:00:00.00' 1.0 2.0")
        assert tokens == ["24-MAY-2023 10:00:00.00", "1.0", "2.0"]

    def test_split_string_with_quotes_rejects_non_string(self):
        with pytest.raises(TypeError):
            split_string_with_quotes(["a"])

    def test_convert_to_float(self):
        assert convert_to_float("1.5") == 1.5
        assert convert_to_float(3) == 3.0
        assert convert_to_float("abc") == "abc"
        assert convert_to_float(None) is None

    def test_convert_dataframe_converts_where_possible(self):
        df = pd.DataFrame({"a": ["1", "x"], "b": ["2.5", "3"]})
        assert convert_dataframe(df).values.tolist() == [[1.0, 2.5], ["x", 3.0]]

    def test_convert_dataframe_rejects_non_dataframe(self):
        with pytest.raises(TypeError):
            convert_dataframe([1, 2])

    def test_add_commas_adds_comma_to_each_line_that_ends_in_newline(self):
        assert add_commas("a\nb\n") == "a,\nb,\n"

    def test_add_commas_final_line_without_newline_gets_no_comma(self):
        assert add_commas("a\nb") == "a,\nb\n"

    def test_add_commas_skip_last(self):
        assert add_commas("a\nb\n", skip_last=True) == "a,\nb\n"

    def test_add_commas_rejects_non_string(self):
        with pytest.raises(TypeError):
            add_commas(["a"])


# ---------------------------------------------------------------------------
# Date helpers
# ---------------------------------------------------------------------------
class TestDateHelpers:
    def test_check_datetime_normalises(self):
        assert check_datetime("24-may-2023 10:00:00.123456") == "24-MAY-2023 10:00:00.12"

    @pytest.mark.parametrize("value", [None, ""])
    def test_check_datetime_empty_gives_null(self, value):
        assert check_datetime(value) == BaseHeader.SYTM_NULL_VALUE

    def test_check_datetime_invalid_raises(self):
        with pytest.raises(ValueError, match="Invalid date format"):
            check_datetime("2023-05-24")

    @pytest.mark.parametrize(
        ("value", "expected"),
        [("2023-05-24", True), ("24-MAY-2023 10:00:00.00", True), ("garbage", False), (None, False)],
    )
    def test_is_valid_datetime(self, value, expected):
        assert is_valid_datetime(value) is expected

    def test_matches_datetime_format(self):
        assert matches_datetime_format("2023-05-24", "%Y-%m-%d")
        assert not matches_datetime_format("24/05/2023", "%Y-%m-%d")

    def test_coerce_datetime_reformats_to_sytm(self):
        assert coerce_datetime("2023-05-24 10:00:00") == "24-MAY-2023 10:00:00.000000"

    def test_coerce_datetime_returns_unparseable_input_unchanged(self):
        assert coerce_datetime("nonsense") == "nonsense"

    def test_get_current_date_time_matches_sytm_shape(self):
        text = get_current_date_time()
        assert text == text.upper()
        assert len(text) == len("24-MAY-2023 10:00:00.00")
        assert BaseHeader.matches_sytm_format(text)


# ---------------------------------------------------------------------------
# File helpers
# ---------------------------------------------------------------------------
class TestReadFileLines:
    def test_reads_non_blank_stripped_lines(self, tmp_path):
        path = tmp_path / "f.txt"
        path.write_text("  one  \n\n two\n   \nthree\n", encoding="cp1252")
        assert read_file_lines(path) == ["one", "two", "three"]

    def test_decodes_cp1252(self, tmp_path):
        path = tmp_path / "f.txt"
        path.write_bytes("caf\xe9\n".encode("cp1252"))
        assert read_file_lines(path) == ["caf\xe9"]

    def test_missing_file_returns_empty_list(self, tmp_path, capsys):
        assert read_file_lines(tmp_path / "missing.txt") == []
        assert "File not found" in capsys.readouterr().out

    def test_non_path_argument_returns_empty_list(self, capsys):
        assert read_file_lines("a_string.txt") == []
        assert "must be Path" in capsys.readouterr().out


class TestFindLinesWithText:
    def test_plain_substring_match_returns_index_and_line(self):
        lines = ["alpha", "beta keyword", "gamma", "keyword again  "]
        assert find_lines_with_text(lines, ["keyword"]) == [(1, "beta keyword"), (3, "keyword again")]

    def test_header_substring_only_matches_lines_ending_in_header(self):
        lines = ["CRUISE_HEADER,", "EVENT_HEADER", "  CRUISE_HEADER_X = 1", "x = 1"]
        assert find_lines_with_text(lines, ["_HEADER"]) == [(0, "CRUISE_HEADER"), (1, "EVENT_HEADER")]

    def test_no_matches(self):
        assert find_lines_with_text(["a", "b"], ["zzz"]) == []

    def test_non_string_lines_are_skipped(self):
        assert find_lines_with_text(["abc", 5, None], ["abc"]) == [(0, "abc")]

    def test_works_on_lines_read_from_a_file(self, tmp_path):
        path = tmp_path / "f.txt"
        path.write_text("Line one\nLine two with keyword\nLine three\nAnother keyword line\n", encoding="utf-8")
        matches = find_lines_with_text(read_file_lines(path), ["keyword"])
        assert matches == [(1, "Line two with keyword"), (3, "Another keyword line")]

    def test_substrings_must_be_list_of_str(self):
        with pytest.raises(TypeError):
            find_lines_with_text(["a"], "a")
        with pytest.raises(TypeError):
            find_lines_with_text(["a"], [1])

    def test_lines_must_be_list(self):
        with pytest.raises(TypeError):
            find_lines_with_text("abc", ["a"])
