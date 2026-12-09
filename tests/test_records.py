"""Tests for datashop_toolbox.records.DataRecords."""

import pandas as pd
import pytest
from pydantic import ValidationError

from datashop_toolbox.basehdr import BaseHeader
from datashop_toolbox.records import DataRecords

PARAMETERS = ["SYTM_01", "PRES_01", "QPRES_01"]
FORMATS = {"SYTM_01": "24", "PRES_01": "11.3", "QPRES_01": "1.0"}
LINES = [
    "'24-MAY-2023 10:00:00.00' 1.0 0",
    "'24-MAY-2023 10:00:01.00' 2.5 1",
]


@pytest.fixture
def records() -> DataRecords:
    return DataRecords().populate_object(PARAMETERS, FORMATS, LINES)


class TestConstruction:
    def test_defaults_are_empty(self):
        records = DataRecords()
        assert records.data_frame.empty
        assert records.parameter_list == []
        assert records.print_formats == {}
        assert len(records) == 0

    def test_data_frame_must_be_dataframe(self):
        with pytest.raises(ValidationError):
            DataRecords(data_frame=[1, 2, 3])

    def test_print_formats_must_be_dict(self):
        with pytest.raises(TypeError):
            DataRecords(print_formats=["a"])

    def test_parameter_list_is_cleaned(self):
        assert DataRecords(parameter_list=["PRES_01", "1.5D+2"]).parameter_list == ["PRES_01", "1.5E+2"]

    def test_print_formats_keys_and_values_are_cleaned(self):
        assert DataRecords(print_formats={"A": "1.5D+2"}).print_formats == {"A": "1.5E+2"}


class TestPopulateObject:
    def test_builds_dataframe_with_numeric_columns(self, records):
        df = records.data_frame
        assert list(df.columns) == PARAMETERS
        assert df["PRES_01"].tolist() == [1.0, 2.5]
        assert df["QPRES_01"].tolist() == [0.0, 1.0]

    def test_sytm_values_keep_their_quotes(self, records):
        assert records.data_frame["SYTM_01"].tolist() == [
            "'24-MAY-2023 10:00:00.00'",
            "'24-MAY-2023 10:00:01.00'",
        ]

    def test_stores_parameter_list_and_formats(self, records):
        assert records.parameter_list == PARAMETERS
        assert records.print_formats == FORMATS

    def test_len_counts_rows(self, records):
        assert len(records) == 2

    def test_returns_self(self):
        records = DataRecords()
        assert records.populate_object(PARAMETERS, FORMATS, LINES) is records

    def test_non_numeric_values_are_left_as_strings(self):
        records = DataRecords().populate_object(["A", "B"], {"A": "5.1", "B": "5.1"}, ["x 1.0"])
        assert records.data_frame.loc[0, "A"] == "x"
        assert records.data_frame.loc[0, "B"] == 1.0


class TestPrinting:
    def test_print_object_is_csv_and_casts_quality_columns_to_int(self, records):
        assert records.print_object() == (
            "SYTM_01,PRES_01,QPRES_01\n'24-MAY-2023 10:00:00.00',1.0,0\n'24-MAY-2023 10:00:01.00',2.5,1\n"
        )

    def test_print_object_does_not_modify_the_stored_data(self, records):
        records.print_object()
        assert records.data_frame["QPRES_01"].dtype == float

    def test_print_object_old_style_uses_fixed_widths(self, records):
        text = records.print_object_old_style()
        assert text.splitlines() == [
            "'24-MAY-2023 10:00:00.00'       1.000 0",
            "'24-MAY-2023 10:00:01.00'       2.500 1",
        ]
        assert text.endswith("\n")

    def test_print_object_old_style_counter_columns_are_integers(self):
        records = DataRecords().populate_object(["CNTR_01"], {"CNTR_01": "5"}, ["3.0", "4.0"])
        assert records.print_object_old_style().splitlines() == ["    3", "    4"]


def test_log_data_message():
    DataRecords().log_data_message("parameter_list", "a", "b")
    assert BaseHeader.shared_history_messages == ["In DataRecords field PARAMETER_LIST was changed from 'a' to 'b'"]


def test_empty_dataframe_is_a_dataframe():
    assert isinstance(DataRecords().data_frame, pd.DataFrame)
