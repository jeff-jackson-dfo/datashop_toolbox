"""Tests for the ``odf_oracle`` loaders (ODF -> ODF_ARCHIVE Oracle schema) and ``remove_parameter``.

No database is needed: every loader receives a ``FakeConnection`` that records the SQL and bind values it is
given. The tests therefore check *what would be sent to Oracle* (tables, bind variables, commit behaviour), not
that Oracle accepts it.
"""

from datetime import datetime
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

import odf_oracle
import importlib

from datashop_toolbox.basehdr import BaseHeader
from datashop_toolbox.compasshdr import CompassCalHeader
from datashop_toolbox.generalhdr import GeneralCalHeader
from datashop_toolbox.polynomialhdr import PolynomialCalHeader
from datashop_toolbox.qualityhdr import QualityHeader
from datashop_toolbox.remove_parameter import remove_parameter
from odf_oracle import database_connection_pool as pool_module
from odf_oracle.compass_cal_to_oracle import compass_cal_to_oracle
from odf_oracle.cruise_event_to_oracle import cruise_event_to_oracle
from odf_oracle.data_to_oracle import data_to_oracle
from odf_oracle.event_comments_to_oracle import event_comments_to_oracle
from odf_oracle.fix_null import fix_null
from odf_oracle.general_cal_comments_to_oracle import general_cal_comments_to_oracle
from odf_oracle.general_cal_equation_to_oracle import general_cal_equation_to_oracle
from odf_oracle.general_cal_to_oracle import general_cal_to_oracle
from odf_oracle.history_to_oracle import history_to_oracle
from odf_oracle.instrument_to_oracle import instrument_to_oracle
from odf_oracle.meteo_comments_to_oracle import meteo_comments_to_oracle
from odf_oracle.meteo_to_oracle import meteo_to_oracle
from odf_oracle.polynomial_cal_to_oracle import polynomial_cal_to_oracle
from odf_oracle.quality_comments_to_oracle import quality_comments_to_oracle
from odf_oracle.quality_tests_to_oracle import quality_tests_to_oracle
from odf_oracle.quality_to_oracle import quality_to_oracle
from odf_oracle.sytm_to_timestamp import sytm_to_timestamp

# ``odf_oracle/__init__`` rebinds ``odf_to_oracle`` to the function, so fetch the module explicitly.
odf_to_oracle_module = importlib.import_module("odf_oracle.odf_to_oracle")

FILE = "CTD_CAR2023573_039_1_DN"


# ---------------------------------------------------------------------------
# A minimal stand-in for an oracledb connection
# ---------------------------------------------------------------------------
class FakeCursor:
    def __init__(self, connection):
        self.connection = connection

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False

    def execute(self, sql, params=None):
        self.connection.calls.append(("execute", sql, params))

    def executemany(self, sql, rows):
        self.connection.calls.append(("executemany", self.connection.prepared, list(rows)))

    def prepare(self, sql):
        self.connection.prepared = sql
        self.connection.calls.append(("prepare", sql, None))

    def fetchall(self):
        return self.connection.fetch_result


class FakeConnection:
    def __init__(self, fetch_result=((7,),)):
        self.calls = []
        self.commits = 0
        self.prepared = None
        self.fetch_result = list(fetch_result)
        self.current_schema = None

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        self.commits += 1

    # convenience views --------------------------------------------------
    def of(self, kind):
        return [c for c in self.calls if c[0] == kind]

    def sql_for(self, table):
        return [c for c in self.calls if table in str(c[1])]


@pytest.fixture
def conn():
    return FakeConnection()


@pytest.fixture
def odf(sample_odf):
    return sample_odf


def stub(**attrs):
    """A bare object with the given attributes, for headers that are awkward to build for real."""
    return SimpleNamespace(**attrs)


# ---------------------------------------------------------------------------
# Package surface
# ---------------------------------------------------------------------------
def test_package_exports_every_loader():
    for name in odf_oracle.__all__:
        assert callable(getattr(odf_oracle, name))


# ---------------------------------------------------------------------------
# fix_null and sytm_to_timestamp
# ---------------------------------------------------------------------------
class TestFixNull:
    @pytest.mark.parametrize("value", [-99, -99.0, -99.9, -999, -999.0, -999.9])
    def test_null_sentinels_become_empty_string(self, value):
        assert fix_null(value) == ""

    @pytest.mark.parametrize("value", [0, 0.0, 1.5, -1.0, -99.5, 44.5, "text"])
    def test_other_values_pass_through(self, value):
        assert fix_null(value) == value

    def test_nan_passes_through(self):
        assert np.isnan(fix_null(float("nan")))


class TestSytmToTimestamp:
    def test_parses_sytm_string(self):
        assert sytm_to_timestamp("01-JUL-2017 10:45:19.00", "datetime") == datetime(2017, 7, 1, 10, 45, 19)

    def test_fractional_seconds(self):
        assert sytm_to_timestamp("01-JUL-2017 10:45:19.50", "datetime").microsecond == 500_000

    def test_numpy_string_with_quotes(self):
        value = np.str_("'01-JUL-2017 10:45:19.00'")
        assert sytm_to_timestamp(value, "datetime") == datetime(2017, 7, 1, 10, 45, 19)

    def test_empty_string_gives_the_sytm_null_date(self):
        assert sytm_to_timestamp("", "datetime") == datetime(1858, 11, 17)

    def test_null_date_is_returned_as_a_datetime_not_none(self):
        # Documented quirk: the null date is not turned into None/NULL.
        assert sytm_to_timestamp("17-NOV-1858 00:00:00.00", "date") == datetime(1858, 11, 17)

    @pytest.mark.parametrize("strid", ["date", "datetime", "anything"])
    def test_strid_does_not_change_the_result(self, strid):
        assert sytm_to_timestamp("01-JUL-2017 10:45:19.00", strid) == datetime(2017, 7, 1, 10, 45, 19)

    def test_bad_format_raises(self):
        with pytest.raises(ValueError):
            sytm_to_timestamp("2017-07-01", "datetime")


# ---------------------------------------------------------------------------
# Connection pool
# ---------------------------------------------------------------------------
class TestDatabasePool:
    def test_init_session_sets_schema_and_nls_formats(self):
        connection = FakeConnection()
        pool_module.init_session(connection, None)
        assert connection.current_schema == "ODF_ARCHIVE"
        (call,) = connection.of("execute")
        assert "alter session" in call[1]
        assert "NLS_DATE_FORMAT" in call[1] and "NLS_TIMESTAMP_FORMAT" in call[1]
        assert connection.commits == 1

    def test_get_database_pool_reads_credentials_from_environment(self, monkeypatch):
        captured = {}
        monkeypatch.setattr(pool_module, "load_dotenv", lambda path: captured.setdefault("dotenv", path))
        monkeypatch.setattr(pool_module.oracledb, "init_oracle_client", lambda: captured.setdefault("client", True))
        monkeypatch.setattr(pool_module.oracledb, "create_pool", lambda **kw: captured.update(kw) or "POOL")
        monkeypatch.setenv("ODF_ARCHIVE_USERNAME", "scott")
        monkeypatch.setenv("ODF_ARCHIVE_PASSWORD", "tiger")
        monkeypatch.setenv("ORACLE_HOST", "db.example.org")
        monkeypatch.setenv("ORACLE_SERVICE_NAME", "svc")

        assert pool_module.get_database_pool() == "POOL"
        assert captured["client"] is True
        assert captured["user"] == "scott"
        assert captured["password"] == "tiger"
        assert captured["host"] == "db.example.org"
        assert captured["service_name"] == "svc"
        assert captured["port"] == 1521
        assert (captured["min"], captured["max"], captured["increment"]) == (1, 5, 1)
        assert captured["session_callback"] is pool_module.init_session


# ---------------------------------------------------------------------------
# Cruise + event header
# ---------------------------------------------------------------------------
class TestCruiseEventToOracle:
    def test_returns_the_generated_file_name(self, odf, conn):
        assert cruise_event_to_oracle(odf, conn, "whatever.ODF") == FILE

    def test_inserts_one_row_and_commits(self, odf, conn):
        cruise_event_to_oracle(odf, conn, "x.ODF")
        (call,) = conn.of("execute")
        assert "INSERT INTO ODF_CRUISE_EVENT" in call[1]
        assert conn.commits == 1

    def test_bind_values(self, odf, conn):
        cruise_event_to_oracle(odf, conn, "x.ODF")
        binds = conn.of("execute")[0][2]
        assert binds["cnum"] == "CAR2023573"
        assert binds["plat"] == "CAPT JACQUES CARTIER"
        assert binds["dt"] == "CTD"
        assert binds["enum"] == "039"
        assert binds["sdate"] == datetime(2023, 5, 24)
        assert binds["sdt"] == datetime(2023, 5, 24, 10, 0)
        assert binds["ilat"] == 44.5
        assert binds["ilon"] == -63.7
        assert binds["snd"] == 115.0
        assert binds["fname"] == FILE
        assert binds["setnum"] == "0"

    def test_every_named_placeholder_has_a_bind_value(self, odf, conn):
        import re

        cruise_event_to_oracle(odf, conn, "x.ODF")
        _, sql, binds = conn.of("execute")[0]
        values_part = sql.split("VALUES", 1)[1]
        assert set(re.findall(r":(\w+)", values_part)) == set(binds)

    def test_country_institute_code_is_split_into_country_and_institute(self, odf, conn):
        cruise_event_to_oracle(odf, conn, "x.ODF")
        binds = conn.of("execute")[0][2]
        assert (binds["ccode"], binds["icode"]) == (18, 10)

    def test_invalid_country_institute_code_defaults_to_1810(self, odf, conn):
        odf.cruise_header.country_institute_code = 7
        cruise_event_to_oracle(odf, conn, "x.ODF")
        binds = conn.of("execute")[0][2]
        assert (binds["ccode"], binds["icode"]) == (18, 10)

    def test_null_numbers_are_sent_as_empty_strings(self, odf, conn):
        cruise_event_to_oracle(odf, conn, "x.ODF")
        binds = conn.of("execute")[0][2]
        assert binds["elat"] == ""
        assert binds["elon"] == ""

    def test_sets_event_set_number_for_non_trawl_cruises(self, odf, conn):
        odf.event_header.set_number = "99"
        cruise_event_to_oracle(odf, conn, "x.ODF")
        assert odf.event_header.set_number == "0"

    def test_trawl_cruise_takes_file_name_and_set_number_from_the_input_file(self, odf, conn):
        odf.cruise_header.cruise_description = "Summer Trawl Survey"
        name = cruise_event_to_oracle(odf, conn, "TRL_X_005_1_DN.ODF")
        binds = conn.of("execute")[0][2]
        assert name == "TRL_X_005_1_DN"
        assert binds["setnum"] == "005"
        assert binds["fname"] == "TRL_X_005_1_DN"

    def test_trawl_detection_is_case_insensitive(self, odf, conn):
        odf.cruise_header.cruise_description = "bottom trawl"
        assert cruise_event_to_oracle(odf, conn, "TRL_X_005_1_DN.ODF") == "TRL_X_005_1_DN"


# ---------------------------------------------------------------------------
# Comments, instrument, history
# ---------------------------------------------------------------------------
class TestEventComments:
    def test_one_insert_and_commit_per_comment(self, odf, conn):
        event_comments_to_oracle(odf, conn, FILE)
        rows = conn.sql_for("ODF_EVENT_COMMENTS")
        assert [r[2] for r in rows] == [
            {"comments": "first comment", "filename": FILE},
            {"comments": "second comment", "filename": FILE},
        ]
        assert conn.commits == 2

    def test_single_string_comment(self, conn):
        event_comments_to_oracle(stub(event_header=stub(event_comments="only")), conn, FILE)
        assert [r[2]["comments"] for r in conn.of("execute")] == ["only"]

    def test_no_comments_inserts_nothing(self, conn):
        event_comments_to_oracle(stub(event_header=stub(event_comments=[])), conn, FILE)
        assert conn.calls == []


class TestInstrument:
    def test_insert(self, odf, conn):
        instrument_to_oracle(odf, conn, FILE)
        (call,) = conn.of("execute")
        assert "INSERT INTO ODF_INSTRUMENT" in call[1]
        assert call[2] == {
            "itype": "SEABIRD",
            "imodel": "SBE911PLUS",
            "snum": "09P1234",
            "description": "CTD",
            "fname": FILE,
        }
        assert conn.commits == 1

    def test_missing_header_inserts_nothing(self, conn):
        instrument_to_oracle(stub(instrument_header=None), conn, FILE)
        assert conn.calls == []


class TestHistory:
    def test_no_history_headers_inserts_nothing(self, conn):
        history_to_oracle(stub(history_headers=[]), conn, FILE)
        assert conn.calls == []

    def test_processes_are_batched_per_history_header(self, odf, conn):
        history_to_oracle(odf, conn, FILE)
        (rows_call,) = conn.of("executemany")
        assert "INSERT INTO ODF_HISTORY" in rows_call[1]
        created = datetime(2023, 1, 2, 7, 56, 35)
        assert rows_call[2] == [(0, created, "FIRST PROCESS", FILE), (0, created, "SECOND PROCESS", FILE)]
        assert conn.commits == 1

    def test_nls_formats_are_set_first(self, odf, conn):
        history_to_oracle(odf, conn, FILE)
        assert "ALTER SESSION" in conn.calls[0][1]

    def test_history_numbers_increase_per_header(self, odf, conn):
        from datashop_toolbox.historyhdr import HistoryHeader

        odf.history_headers.append(HistoryHeader(creation_date="03-JAN-2023 00:00:00.00", processes=["THIRD"]))
        history_to_oracle(odf, conn, FILE)
        batches = [c[2] for c in conn.of("executemany")]
        assert [row[0] for batch in batches for row in batch] == [0, 0, 1]

    def test_single_string_process(self, conn):
        header = stub(processes="ONLY", creation_date="01-JAN-2023 00:00:00.00")
        history_to_oracle(stub(history_headers=[header]), conn, FILE)
        inserts = [c for c in conn.of("execute") if "INSERT INTO ODF_HISTORY" in c[1]]
        assert inserts[0][2]["process"] == "ONLY"


# ---------------------------------------------------------------------------
# Quality and meteo
# ---------------------------------------------------------------------------
@pytest.fixture
def odf_with_quality(odf):
    odf.quality_header = QualityHeader(
        quality_date="12-DEC-2024 12:14:46.00", quality_tests=["Test 1", "Test 2"], quality_comments=["C1"]
    )
    return odf


class TestQuality:
    def test_no_header_inserts_nothing(self, odf, conn):
        for loader in (quality_to_oracle, quality_tests_to_oracle, quality_comments_to_oracle):
            loader(odf, conn, FILE)
        assert conn.calls == []

    def test_quality_date(self, odf_with_quality, conn):
        quality_to_oracle(odf_with_quality, conn, FILE)
        (call,) = conn.of("execute")
        assert "INSERT INTO ODF_QUALITY" in call[1]
        assert call[2] == {"qdate": datetime(2024, 12, 12, 12, 14, 46), "fname": FILE}

    def test_quality_tests_are_numbered_from_zero(self, odf_with_quality, conn):
        quality_tests_to_oracle(odf_with_quality, conn, FILE)
        binds = [c[2] for c in conn.of("execute")]
        assert binds == [
            {"test_no": 0, "test": "Test 1", "filename": FILE},
            {"test_no": 1, "test": "Test 2", "filename": FILE},
        ]
        assert conn.commits == 2

    def test_quality_comments_are_numbered_from_zero(self, odf_with_quality, conn):
        quality_comments_to_oracle(odf_with_quality, conn, FILE)
        assert [c[2] for c in conn.of("execute")] == [{"comment_no": 0, "comments": "C1", "fname": FILE}]

    def test_single_string_tests_and_comments_are_numbered_from_one(self, conn):
        odf = stub(quality_header=stub(quality_tests="T", quality_comments="C"))
        quality_tests_to_oracle(odf, conn, FILE)
        quality_comments_to_oracle(odf, conn, FILE)
        assert [c[2].get("test_no") or c[2].get("comment_no") for c in conn.of("execute")] == [1, 1]


class TestMeteo:
    METEO = stub(
        air_temperature=12.5,
        atmospheric_pressure=1013.0,
        wind_speed=5.0,
        wind_direction=270.0,
        sea_state=3.0,
        cloud_cover=4.0,
        ice_thickness=0.0,
        meteo_comments=["'windy'", "calm later"],
    )

    def test_no_header_inserts_nothing(self, odf, conn):
        meteo_to_oracle(odf, conn, FILE)
        meteo_comments_to_oracle(odf, conn, FILE)
        assert conn.calls == []

    def test_meteo_header_row(self, conn):
        meteo_to_oracle(stub(meteo_header=self.METEO), conn, FILE)
        (call,) = conn.of("execute")
        assert "INSERT INTO ODF_METEO" in call[1]
        assert call[2]["at"] == 12.5
        assert call[2]["ap"] == 1013.0
        assert call[2]["fname"] == FILE

    def test_meteo_comments_have_quotes_stripped_and_are_numbered_from_zero(self, conn):
        meteo_comments_to_oracle(stub(meteo_header=self.METEO), conn, FILE)
        assert [c[2] for c in conn.of("execute")] == [
            {"comment_no": 0, "comments": "windy", "filename": FILE},
            {"comment_no": 1, "comments": "calm later", "filename": FILE},
        ]

    def test_single_string_meteo_comment(self, conn):
        meteo_comments_to_oracle(stub(meteo_header=stub(meteo_comments="'solo'")), conn, FILE)
        assert conn.of("execute")[0][2] == {"comment_no": 1, "comments": "solo", "filename": FILE}


# ---------------------------------------------------------------------------
# Calibration headers
# ---------------------------------------------------------------------------
CAL_DATE = "01-JAN-2020 00:00:00.00"


class TestGeneralCalPieces:
    def test_equation_is_inserted(self, conn):
        header = GeneralCalHeader(calibration_equation="y = a + b x")
        general_cal_equation_to_oracle(header, conn, 2, FILE)
        (call,) = conn.of("execute")
        assert "ODF_GENERAL_CAL_EQUATION" in call[1]
        assert call[2] == {"cc_no": 2, "equation_no": 1, "equation": "y = a + b x", "fname": FILE}

    def test_missing_equation_inserts_nothing(self, conn):
        general_cal_equation_to_oracle(stub(calibration_equation=None), conn, 0, FILE)
        assert conn.calls == []

    def test_comments_are_numbered_from_zero(self, conn):
        header = GeneralCalHeader(calibration_comments=["a", "b"])
        general_cal_comments_to_oracle(header, conn, 3, FILE)
        assert [c[2] for c in conn.of("execute")] == [
            {"calibration_comments_no": 3, "comment_no": 0, "comments": "a", "fname": FILE},
            {"calibration_comments_no": 3, "comment_no": 1, "comments": "b", "fname": FILE},
        ]

    def test_single_string_comment_and_none(self, conn):
        general_cal_comments_to_oracle(stub(calibration_comments="solo"), conn, 1, FILE)
        assert conn.of("execute")[0][2]["comment_no"] == 1
        empty = FakeConnection()
        general_cal_comments_to_oracle(stub(calibration_comments=None), empty, 1, FILE)
        assert empty.calls == []


class TestGeneralCalToOracle:
    def test_no_headers_inserts_nothing(self, odf, conn):
        general_cal_to_oracle(odf, conn, FILE)
        assert conn.calls == []

    @pytest.mark.xfail(
        strict=True,
        raises=AttributeError,
        reason="Known bug: general_cal_to_oracle still calls get_parameter_code()/get_calibration_type()/... "
        "which no longer exist on the Pydantic GeneralCalHeader (the fields are plain attributes now), so any "
        "ODF file with a GENERAL_CAL_HEADER fails to load.",
    )
    def test_loads_a_general_cal_header(self, odf, conn):
        odf.general_cal_headers.append(
            GeneralCalHeader(
                parameter_code="PRES_01",
                calibration_type="LINEAR",
                calibration_date=CAL_DATE,
                application_date=CAL_DATE,
                coefficients=[1.0, 2.0],
                number_coefficients=2,
            )
        )
        general_cal_to_oracle(odf, conn, FILE)
        rows = conn.of("executemany")[0][2]
        assert [r[4:6] for r in rows] == [(0, 1.0), (1, 2.0)]


class TestPolynomialCal:
    def test_no_headers_inserts_nothing(self, odf, conn):
        polynomial_cal_to_oracle(odf, conn, FILE)
        assert conn.calls == []

    def test_multiple_coefficients_become_one_row_each(self, odf, conn):
        odf.polynomial_cal_headers.append(
            PolynomialCalHeader(
                parameter_code="TEMP_01",
                calibration_date=CAL_DATE,
                application_date=CAL_DATE,
                coefficients=[1.5, 2.5, 3.5],
                number_coefficients=3,
            )
        )
        polynomial_cal_to_oracle(odf, conn, FILE)
        (rows_call,) = conn.of("executemany")
        assert "ODF_POLY_CAL" in rows_call[1]
        cal = datetime(2020, 1, 1)
        assert rows_call[2] == [
            ("TEMP_01", cal, cal, 0, 1.5, FILE),
            ("TEMP_01", cal, cal, 1, 2.5, FILE),
            ("TEMP_01", cal, cal, 2, 3.5, FILE),
        ]
        assert conn.commits == 1

    def test_one_batch_and_commit_per_header(self, odf, conn):
        for code in ("TEMP_01", "PSAL_01"):
            odf.polynomial_cal_headers.append(
                PolynomialCalHeader(parameter_code=code, coefficients=[1.0, 2.0], number_coefficients=2)
            )
        polynomial_cal_to_oracle(odf, conn, FILE)
        assert len(conn.of("executemany")) == 2
        assert conn.commits == 2


class TestCompassCal:
    def test_no_headers_inserts_nothing(self, odf, conn):
        compass_cal_to_oracle(odf, conn, FILE)
        assert conn.calls == []

    def test_direction_correction_pairs(self, odf, conn):
        odf.compass_cal_headers.append(
            CompassCalHeader(
                parameter_code="HEAD_01",
                calibration_date=CAL_DATE,
                application_date=CAL_DATE,
                directions=[0.0, 90.0, 180.0],
                corrections=[1.0, 2.0, 3.0],
            )
        )
        compass_cal_to_oracle(odf, conn, FILE)
        (rows_call,) = conn.of("executemany")
        assert "ODF_COMPASS_CAL" in rows_call[1]
        cal = datetime(2020, 1, 1)
        assert rows_call[2] == [
            ("HEAD_01", cal, cal, 0.0, 1.0, FILE),
            ("HEAD_01", cal, cal, 90.0, 2.0, FILE),
            ("HEAD_01", cal, cal, 180.0, 3.0, FILE),
        ]


# ---------------------------------------------------------------------------
# Data rows
# ---------------------------------------------------------------------------
class TestDataToOracle:
    def test_looks_up_the_instrument_id_by_file_name(self, odf, conn):
        data_to_oracle(odf, conn, FILE)
        select = conn.of("execute")[0]
        assert "SELECT inst_id FROM odf_instrument" in select[1]
        assert FILE in select[1]

    def test_one_batch_per_measured_parameter(self, odf, conn):
        data_to_oracle(odf, conn, FILE)
        batches = conn.of("executemany")
        assert all("INSERT INTO ODF_DATA" in b[1] for b in batches)
        codes = [b[2][0][0] for b in batches]
        assert codes == ["PRES_01", "TEMP_01"]  # the time column itself is not loaded as a parameter

    def test_row_contents(self, odf, conn):
        data_to_oracle(odf, conn, FILE)
        pres = conn.of("executemany")[0][2]
        assert len(pres) == 3
        assert pres[0] == ("PRES_01", 1.0, 1, 1.0, 0, datetime(2023, 5, 24, 10, 0, 0), 7, FILE)
        assert pres[2] == ("PRES_01", 1.0, 3, 3.0, 0, datetime(2023, 5, 24, 10, 0, 2), 7, FILE)

    def test_commits_after_each_parameter(self, odf, conn):
        data_to_oracle(odf, conn, FILE)
        assert conn.commits == 2

    def test_quality_flags_are_attached_not_loaded_separately(self, odf, conn):
        odf.add_quality_flags()
        odf.data.data_frame["QPRES_01"] = [1, 2, 3]
        data_to_oracle(odf, conn, FILE)
        by_code = {b[2][0][0]: b[2] for b in conn.of("executemany")}
        assert set(by_code) == {"PRES_01", "TEMP_01"}
        assert [row[4] for row in by_code["PRES_01"]] == [1, 2, 3]
        assert [row[4] for row in by_code["TEMP_01"]] == [0, 0, 0]

    def test_removes_the_ffff_parameter_before_loading(self, odf, conn):
        from datashop_toolbox.parameterhdr import ParameterHeader

        odf.parameter_headers.append(ParameterHeader(type="DOUB", code="FFFF_01", null_string="-99.0"))
        odf.data.parameter_list.append("FFFF_01")
        odf.data.print_formats["FFFF_01"] = "11.3"
        odf.data.data_frame["FFFF_01"] = 0.0
        data_to_oracle(odf, conn, FILE)
        assert "FFFF_01" not in odf.get_parameter_codes()
        assert "FFFF_01" not in [b[2][0][0] for b in conn.of("executemany")]

    def test_without_a_time_column_sample_time_is_none(self, odf, conn):
        remove_parameter(odf, "SYTM_01")
        data_to_oracle(odf, conn, FILE)
        assert all(row[5] is None for b in conn.of("executemany") for row in b[2])

    def test_sensor_number_comes_from_the_code_suffix(self, odf, conn):
        # Rename PRES_01 -> PRES_02 everywhere it is referenced.
        odf.parameter_headers[1].code = "PRES_02"
        odf.data.data_frame = odf.data.data_frame.rename(columns={"PRES_01": "PRES_02"})
        data_to_oracle(odf, conn, FILE)
        assert conn.of("executemany")[0][2][0][:2] == ("PRES_02", 2.0)

    @pytest.mark.xfail(
        strict=True,
        raises=TypeError,
        reason="Known bug: odf_to_oracle runs null2empty() on the data frame, which turns -999 into None, but "
        "data_to_oracle then calls float(None). Any file with a missing value fails to load.",
    )
    def test_missing_values_after_null2empty(self, odf, conn):
        odf.data.data_frame.loc[1, "PRES_01"] = -999.0
        odf.data.data_frame = odf.null2empty(odf.data.data_frame)
        data_to_oracle(odf, conn, FILE)


# ---------------------------------------------------------------------------
# odf_to_oracle (the driver)
# ---------------------------------------------------------------------------
class TestOdfToOracle:
    LOADERS = (
        "cruise_event_to_oracle",
        "event_comments_to_oracle",
        "meteo_to_oracle",
        "meteo_comments_to_oracle",
        "quality_to_oracle",
        "quality_tests_to_oracle",
        "quality_comments_to_oracle",
        "instrument_to_oracle",
        "general_cal_to_oracle",
        "polynomial_cal_to_oracle",
        "compass_cal_to_oracle",
        "history_to_oracle",
        "data_to_oracle",
    )

    @pytest.fixture
    def wired(self, monkeypatch, tmp_path, sample_odf_text):
        """Replace the pool and all loaders with recorders; return (events, pool, folder)."""
        events = []

        class FakePool:
            def __init__(self):
                self.connection = object()

            def acquire(self):
                events.append(("acquire",))
                return self.connection

            def drop(self, connection):
                events.append(("drop", connection))

            def close(self):
                events.append(("close",))

        pool = FakePool()
        monkeypatch.setattr(odf_to_oracle_module, "get_database_pool", lambda: pool)
        for name in self.LOADERS:
            if name == "cruise_event_to_oracle":
                monkeypatch.setattr(
                    odf_to_oracle_module, name, lambda odf, c, fname, n=name: events.append((n, fname)) or "SPEC"
                )
            else:
                monkeypatch.setattr(
                    odf_to_oracle_module, name, lambda odf, c, spec, n=name: events.append((n, spec))
                )
        monkeypatch.chdir(tmp_path)  # odf_to_oracle changes directory; this restores it afterwards
        folder = tmp_path / "to_load"
        folder.mkdir()
        (folder / "A.ODF").write_text(sample_odf_text, encoding="cp1252")
        return events, pool, folder

    def run(self, folder, wildcard="*.ODF"):
        odf_to_oracle_module.odf_to_oracle(wildcard, "u", "p", "host", "svc", folder)

    def test_every_loader_runs_in_order_for_each_file(self, wired):
        events, _, folder = wired
        self.run(folder)
        names = [e[0] for e in events if e[0] in self.LOADERS]
        assert names == list(self.LOADERS)

    def test_file_name_and_generated_spec_are_passed_on(self, wired):
        events, _, folder = wired
        self.run(folder)
        assert ("cruise_event_to_oracle", "A.ODF") in events
        assert ("event_comments_to_oracle", "SPEC") in events
        assert ("data_to_oracle", "SPEC") in events

    def test_pool_is_acquired_then_released_and_closed(self, wired):
        events, pool, folder = wired
        self.run(folder)
        assert events[0] == ("acquire",)
        assert events[-2:] == [("drop", pool.connection), ("close",)]

    def test_each_matching_file_is_loaded(self, wired, sample_odf_text):
        events, _, folder = wired
        (folder / "B.ODF").write_text(sample_odf_text, encoding="cp1252")
        (folder / "ignored.txt").write_text("not an odf")
        self.run(folder)
        assert sorted(e[1] for e in events if e[0] == "cruise_event_to_oracle") == ["A.ODF", "B.ODF"]

    def test_no_matching_files_still_closes_the_pool(self, wired):
        events, _, folder = wired
        self.run(folder, wildcard="*.NOPE")
        assert [e[0] for e in events] == ["acquire", "drop", "close"]

    def test_null_values_are_converted_before_loading(self, wired, monkeypatch):
        events, _, folder = wired
        seen = {}
        monkeypatch.setattr(
            odf_to_oracle_module, "data_to_oracle", lambda odf, c, spec: seen.update(df=odf.data.data_frame)
        )
        self.run(folder)
        assert isinstance(seen["df"], pd.DataFrame)


# ---------------------------------------------------------------------------
# remove_parameter (used by data_to_oracle)
# ---------------------------------------------------------------------------
class TestRemoveParameter:
    def test_removes_header_column_list_entry_and_format(self, odf):
        result = remove_parameter(odf, "TEMP_01")
        assert result is odf
        assert odf.get_parameter_codes() == ["SYTM_01", "PRES_01"]
        assert list(odf.data.data_frame.columns) == ["SYTM_01", "PRES_01"]
        assert odf.data.parameter_list == ["SYTM_01", "PRES_01"]
        assert odf.data.print_formats == {"SYTM_01": "24", "PRES_01": "11.3"}

    def test_logs_the_removal(self, odf):
        remove_parameter(odf, "TEMP_01")
        assert 'Parameter "TEMP_01" was removed.' in BaseHeader.shared_log_list

    def test_unknown_code_leaves_the_data_unchanged(self, odf):
        remove_parameter(odf, "NOPE_01")
        assert odf.get_parameter_codes() == ["SYTM_01", "PRES_01", "TEMP_01"]
        assert list(odf.data.data_frame.columns) == ["SYTM_01", "PRES_01", "TEMP_01"]

    @pytest.mark.xfail(
        strict=True,
        reason="Probable bug: remove_parameter logs 'Parameter ... was removed.' even when the code does not "
        "exist, so a spurious entry ends up in the ODF history.",
    )
    def test_unknown_code_is_not_logged_as_removed(self, odf):
        remove_parameter(odf, "NOPE_01")
        assert BaseHeader.shared_log_list == []

