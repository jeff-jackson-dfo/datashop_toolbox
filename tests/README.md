# datashop_toolbox test suite

A pytest suite of **709 tests** for the core of `datashop_toolbox`, the GTSPP quality-control modules and the `odf_oracle` loaders. It runs in about 20 seconds and needs no database, network connection, `.env` file, `platforms.csv` or display.

See [`TEST_REFERENCE.md`](TEST_REFERENCE.md) for a file-by-file, class-by-class description of what each test checks.

## Running the tests

From the repository root:

```
uv run pytest                                  # everything
uv run pytest tests/test_gtspp_stage2.py       # one file
uv run pytest tests/test_odfhdr.py -k round_trip   # tests whose name contains "round_trip"
uv run pytest -x                               # stop at the first failure
uv run pytest -v                               # list every test
uv run pytest --cov=datashop_toolbox --cov=odf_oracle --cov-report=term-missing   # coverage
```

Dependencies: `pytest` and `pytest-cov` (`uv add --dev pytest pytest-cov`). `gsw` (TEOS-10) is used by a handful of Stage 2 tests; they skip themselves if it is not installed.

## What is covered

| Area | Test file | Tests |
|---|---|---|
| Logging config, shared constants | `test_basehdr.py` | 30 |
| `validated_base` helper functions and `ValidatedBase` model | `test_validated_base_helpers.py` | 56 |
| Cruise, Event, History, Quality, Record, Instrument and GeneralCal headers | `test_headers.py` | 87 |
| `ParameterHeader` | `test_parameterhdr.py` | 25 |
| `DataRecords` | `test_records.py` | 17 |
| `OdfHeader`: read, write, round-trip, update, quality flags | `test_odfhdr.py` | 44 |
| GTSPP Stage 1 (tests 1.1 to 1.6) | `test_gtspp_stage1.py` | 198 |
| GTSPP Stage 2 (tests 2.1 to 2.12) | `test_gtspp_stage2.py` | 167 |
| `odf_oracle` loaders and `remove_parameter` | `test_odf_oracle.py` | 85 |
| **Total** | | **709** |

### Not covered

These parts of the package have no tests: `qc_odf_data.py`, `thermograph.py`, `multinet.py`, the PySide6/GUI modules (for example `QCWindow`), `odf_to_bufr.py`, `odf_to_exchange_format.py`, the Sea-Bird/RBR readers, the polynomial, compass and meteo header classes themselves (they are only touched through the Oracle loaders), and `odf_oracle/load_files_to_odf_archive_db.py` (it reads a `.env` from a hard-coded path and starts loading as soon as it is imported, so it cannot be imported safely in a test).

The Oracle tests check *what would be sent to Oracle* (tables, bind variables, commits), not that a real Oracle database accepts it.

## How the suite is organised

### Shared fixtures (`tests/conftest.py`)

| Fixture | Purpose |
|---|---|
| `clean_shared_log` (automatic) | `BaseHeader.shared_history_messages` is class-level state shared by every header. This fixture empties it before and after every test so tests cannot affect each other. |
| `sample_odf_text` | A small, valid ODF 2.0 file as a string: one cruise, event, instrument and history header, three parameters (time, pressure, temperature) and three data rows. |
| `sample_odf_path` | The sample text written to a temporary `.ODF` file (cp1252 encoded, like real files). |
| `sample_odf` | An `OdfHeader` already populated by reading that file. Used by the ODF, GTSPP and Oracle tests. |

`conftest.py` also sets `QT_QPA_PLATFORM=offscreen`, because the package imports PySide6 and nothing should try to open a window.

### Conventions

- **Plain pytest functions and classes**, grouped by the thing under test (`TestCruiseHeader`, `TestSpike`, ...). The older `unittest`-style tests were replaced by this suite.
- **Parametrisation** is used where one rule has many input/output pairs (for example the null-value sentinels in `fix_null`, the month lengths in `_days_in_month`).
- **The GTSPP tests import the modules as namespaces** (`from datashop_toolbox import gtspp_stage1 as g1`). Those modules define functions called `test_1_1_platform_id` ... and an enum called `Test`; importing them by name would make pytest try to collect them as tests.
- **`gtspp_stage1` tests pass `known_platforms` and `max_speed_knots` explicitly.** The defaults read `platforms.csv` relative to the current working directory, which would make the tests depend on where you run them.
- **Fakes instead of mocks where behaviour matters.** The Oracle tests use a small `FakeConnection`/`FakeCursor` that records every `execute`, `executemany`, `prepare` and `commit`. The land and sounding tests use a `FakeBathymetry`. The `NetCDFBathymetry` tests build tiny real NetCDF files in `tmp_path`.
- **Strict xfail for known bugs.** When a test exposed a real bug, it was marked `@pytest.mark.xfail(strict=True, reason=...)`. If the bug was fixed the test would "unexpectedly pass", which `strict=True` reports as a failure so the marker is not forgotten. All seven such tests have now had their markers removed and run as ordinary regression tests (see below).

## Bugs the suite found

Writing the tests surfaced seven defects. Each is now covered by a regular test that fails if the bug returns:

| Where | Defect | Test |
|---|---|---|
| `GeneralCalHeader` | Rejected the quoted dates used in real ODF files (`CALIBRATION_DATE = '01-JAN-2020 ...'`) | `test_headers.py::TestGeneralCalHeader::test_populate_object_accepts_quoted_dates` |
| `OdfHeader.read_odf` | Failed on any file with a `GENERAL_CAL_HEADER` (same cause) | `test_odfhdr.py::TestKnownDefects::test_read_odf_with_general_cal_header` |
| `OdfHeader.add_to_history` | Appended a bare string when no history header existed, so `print_object` later crashed | `TestKnownDefects::test_logged_change_without_history_header_can_be_printed` |
| `OdfHeader.print_object` | Version 3 output never contained `AREA_OF_OPERATION` (version was not passed to `CruiseHeader.print_object`) | `TestKnownDefects::test_v3_output_includes_area_of_operation` |
| `data_to_oracle` | Crashed with `float(None)` on any file containing a missing value (after `null2empty`) | `test_odf_oracle.py::TestDataToOracle::test_missing_values_after_null2empty` |
| `general_cal_to_oracle` | Called getter methods that no longer exist on the Pydantic `GeneralCalHeader` | `TestGeneralCalToOracle::test_loads_a_general_cal_header` |
| `remove_parameter` | Logged "was removed" even for a code that did not exist | `TestRemoveParameter::test_unknown_code_is_not_logged_as_removed` |

## Current behaviour the tests pin down

A few tests describe behaviour that is surprising but was deliberately left as it is. If you change it on purpose, update the test:

- Pydantic does not run validators on **default** values, so `Model()` is not normalised; only values passed in are.
- The null-filling in `ValidatedBase` compares annotations with plain `float`, `int`, `str` and `list`; an annotation such as `float | None` is not recognised.
- `sytm_to_timestamp` returns `datetime(1858, 11, 17)` for null dates, not `None`.
- `add_commas` adds a comma to every line that ends in a newline, so a final line with no newline gets none.
- In `gtspp_stage2.profile_from_station`, a column that is entirely `-99` is kept as an all-missing column; only columns that are non-numeric to begin with are dropped.
- Date and time normalisation in `ValidatedBase` keeps two fractional digits (`.12`), while `coerce_datetime` and the null date use six.

## Maintaining the suite

- **Adding a test for a bug:** write the failing test first, mark it `xfail(strict=True)` with a clear `reason`, fix the code, then remove the marker.
- **Changing an ODF print format:** `test_odfhdr.py` has an exact-output test for the data section and a round-trip test (write, read, write again, compare); update the exact-output test deliberately and let the round-trip test confirm nothing else moved.
- **Adding a new header or QC test:** follow the existing pattern of one test class per feature and build the object with the smallest data that exercises the rule (see the helpers `prof(...)`, `make_station(...)` and `make_cfg(...)` in the GTSPP test files).
