# Test reference

A file-by-file description of the 709 tests. Counts are the number of tests collected per class (a parametrised test counts once per parameter). See [`README.md`](README.md) for how to run the suite and how it is organised.

Contents: [test_basehdr](#test_basehdrpy-30) · [test_validated_base_helpers](#test_validated_base_helperspy-56) · [test_headers](#test_headerspy-87) · [test_parameterhdr](#test_parameterhdrpy-25) · [test_records](#test_recordspy-17) · [test_odfhdr](#test_odfhdrpy-44) · [test_gtspp_stage1](#test_gtspp_stage1py-198) · [test_gtspp_stage2](#test_gtspp_stage2py-167) · [test_odf_oracle](#test_odf_oraclepy-85)

---

## test_basehdr.py (30)

Module under test: `datashop_toolbox/basehdr.py`, the logging set-up and constants every header inherits.

| Class | Tests | What it checks |
|---|---|---|
| `TestLogLevel` | 2 | Every `LogLevel` member name exists in the standard `logging` module; the enum is a string enum. |
| `TestLoggerConfig` | 9 | Default level is `INFO`; invalid levels are rejected; `configure_logger` sets the right level for each of the five levels, leaves exactly one stream handler even when called twice, and formats messages as `[LEVEL] text`. |
| `TestBaseHeaderConstants` | 7 | `NULL_VALUE` is `-999.0`; `SYTM_NULL_VALUE` matches the SYTM format; `matches_sytm_format` accepts `17-NOV-1858 00:00:00.000000` and `24-MAY-2023 10:15:30.5` and rejects ISO dates, empty and arbitrary strings. |
| `TestBaseHeaderLogging` | 12 | Default and custom logger config; `log_message` appends to the shared list; the list is shared across subclasses and can be reset; `log()` calls the matching logger method for each level (and defaults to `INFO`); `reset_logging` rebuilds the logger. |

## test_validated_base_helpers.py (56)

Module under test: `datashop_toolbox/validated_base.py`, the Pydantic base model and the small helper functions used by every header.

| Class | Tests | What it checks |
|---|---|---|
| `TestValidatedBase` | 11 | A `None` float, int, date string or list becomes the null sentinel (`-999.0`, `-999`, the SYTM null date, `[]`); a `None` plain string is rejected; quotes and spaces are stripped; valid dates are upper-cased and normalised to two decimals; invalid date strings raise; non-date strings are left alone; extra fields are allowed; defaults are not validated. |
| `TestListAndStringHelpers` | 22 | `list_to_dict` (pairing, empty, non-list, odd length), `split_lines_into_dict`, `clean_strings`, `check_string` (Fortran `D` exponents to `E`, empty, `None`, non-string), `split_string_with_quotes`, `convert_to_float`, `convert_dataframe`, and `add_commas` including the final-line and `skip_last` cases. |
| `TestDateHelpers` | 12 | `check_datetime`, `is_valid_datetime`, `matches_datetime_format`, `coerce_datetime` and `get_current_date_time`: normalisation, empty and invalid input, unparseable input returned unchanged. |
| `TestReadFileLines` | 4 | Returns stripped, non-blank lines; decodes cp1252; a missing file or a non-`Path` argument returns an empty list and prints a message. |
| `TestFindLinesWithText` | 7 | Plain substring matching returns `(index, line)`; `_HEADER` matching only accepts lines that end in the header name; no matches; non-string lines are skipped; works on lines read from a file; argument type checks. |

## test_headers.py (87)

Modules under test: `cruisehdr.py`, `eventhdr.py`, `historyhdr.py`, `qualityhdr.py`, `recordhdr.py`, `instrumenthdr.py`, `generalhdr.py`. Each header follows the same pattern, so the same kinds of test repeat: defaults, validation, `populate_object` (reading `KEY = value` lines), `print_object` (writing them back), a log-message format check, and often a print-then-populate round trip.

| Class | Tests | Highlights |
|---|---|---|
| `TestCruiseHeader` | 12 | Quote/space stripping, date normalisation, validation on assignment, unknown keys ignored, version 2 vs 3 output (`AREA_OF_OPERATION` only in v3), version must be a float, round trip. |
| `TestEventHeader` | 18 | Floats accept `str` and NumPy values but reject plain ints; `set_event_comment` appends, replaces or appends out-of-range; repeated `EVENT_COMMENTS` lines accumulate; number formatting in `print_object` (`44.500000`, `115.00`, `0.125`); null values left as `-999.0`; empty-comment placeholder. |
| `TestHistoryHeader` | 12 | Creation date upper-cased on assignment; `None`/single-string processes; `add_process`, `set_process`, `find_process`; print format; populate. |
| `TestQualityHeader` | 13 | List coercion; adding tests and comments; `add_quality_codes` fills defaults, is idempotent and keeps existing values; `add_qcff_info`; print placeholders; round trip. |
| `TestRecordHeader` | 11 | Integer coercion (`"7"`, `" 7.0 "`, `7.9`, `None`), validation on assignment, populate, print order, log message. |
| `TestInstrumentHeader` | 5 | Stripping; `INST_TYPE` maps to `instrument_type`; print format; log message. |
| `TestGeneralCalHeader` | 16 | Parameter-code upper-casing; coefficients from strings and lists; `set_coefficient` (append, replace, argument checks, count update); comments helpers; populate (including quoted dates); scientific-notation output. |

## test_parameterhdr.py (25)

Module under test: `parameterhdr.py`.

| Class | Tests | What it checks |
|---|---|---|
| `TestDefaultsAndValidation` | 7 | Defaults; string stripping; `is_float_and_int`. |
| `TestPopulateObject` | 10 | A full double-type parameter; unknown keys ignored; `WMO_CODE` fills an empty `CODE` but never overrides one; integer type converts min/max and rejects non-integral values; unknown type sets min/max to null; SYTM values normalised, unparseable ones fall back to the null date; Fortran exponents. |
| `TestPrintObject` | 7 | Exact output for double, integer and SYTM parameters; `WMO_CODE` only when set; `PRINT_FIELD_ORDER` only in version 3; version below 2 rejected; print-then-populate round trip. |

## test_records.py (17)

Module under test: `records.py` (`DataRecords`, the data table of an ODF file).

| Class | Tests | What it checks |
|---|---|---|
| `TestConstruction` | 5 | Defaults are empty; the data frame must be a `DataFrame`; print formats must be a dict; parameter lists and format dicts are cleaned. |
| `TestPopulateObject` | 6 | Builds numeric columns, keeps SYTM strings in quotes, stores the parameter list and print formats, returns `self`, leaves non-numeric values as strings. |
| `TestPrinting` | 4 | CSV output with quality columns cast to int; printing does not modify stored data; old-style fixed-width output; counter columns print as integers. |
| module-level | 2 | Log-message format; the default data frame is a `DataFrame`. |

## test_odfhdr.py (44)

Module under test: `odfhdr.py`, the class that ties all headers and the data together. Most of these tests use the `sample_odf` fixture.

| Class | Tests | What it checks |
|---|---|---|
| `TestConstruction` | 4 | Defaults; each instance gets its own sub-headers (no shared state); blank file specification rejected on assignment; list headers must contain header objects. |
| `TestReadOdf` | 9 | Every header block is read correctly (cruise, event with both comments, instrument, history, record counts); parameter codes and names; data values; print formats (`24`, `11.3`, `11.4`); optional quality header; `Path` required; `repair_text` fixes mojibake. |
| `TestPrintAndWrite` | 9 | Version 2 structure (trailing commas, `-- DATA --`); exact data lines; version 3 structure; version must be a float; logged changes are moved into the history; write-read-write round trip is byte-for-byte stable; data and headers survive a round trip; files are written as ISO-8859-1; argument checks. |
| `TestUpdateOdf` | 3 | Counts in the record header are recalculated; parameter min/max recomputed from the data; the time parameter uses the first and last row. |
| `TestAddQualityFlags` | 4 | Adds a `Q...` column after each measured parameter, describes the parent in its header, creates the quality header, and raises on empty data. |
| `TestSmallHelpers` | 12 | File-spec generation, `is_parameter_code`, creation date, `add_history`, `add_to_history`, the shared log and `add_log_to_history`, `log_odf_message`, `null2empty`. |
| `TestKnownDefects` | 3 | Regression tests for bugs found while writing the suite: logged change with no history header, version 3 `AREA_OF_OPERATION`, reading a file with a `GENERAL_CAL_HEADER`. |

## test_gtspp_stage1.py (198)

Module under test: `gtspp_stage1.py`, the GTSPP Stage 1 (station) quality-control tests.

**Helpers and data model**

| Class | Tests | What it checks |
|---|---|---|
| `TestEnums` | 3 | Quality-flag values (0 to 5, 9); the six test flags are distinct bits; the "bad" set. |
| `TestNorm`, `TestToFloat`, `TestToDatetime`, `TestDaysInMonth` | 8 / 13 / 7 / 10 | Text normalisation, tolerant float conversion (NaN, inf and garbage become `None`), date construction, month lengths including leap years. |
| `TestParseDatetimeParts` | 11 | ODF and ISO date strings, `datetime` and `Timestamp` objects, hour 24, the ODF null date, unparseable input. |
| `TestHaversine` | 6 | Zero distance, one degree of latitude, longitude shrinking with latitude, antipodal points, symmetry, Halifax to St. John's. |
| `TestStage1Config` | 5 | Defaults, naive and timezone-aware "now", missing `platforms.csv` falls back to empty lookups. |
| `TestStation` | 9 | New stations are unchecked; flags are not shared between stations; `fail()` records the bit and message; `any_bad`; platform key; `when` and `position_ok` respect flags; hex `QCP`/`QCF` codes; labels. |

**The six tests**

| Test | Class | Tests | What it checks |
|---|---|---|---|
| 1.1 Platform ID | `TestPlatformId` | 5 | Known platform is good; missing is flagged missing; unknown uses the configured flag; an unknown platform that repeats in the file is accepted with a note. |
| 1.2 Date and time | `TestDateTime` | 23 | Valid dates; missing parts; future years/months/days/hours/minutes; impossible days (April 31, Feb 29 in non-leap years); hour 24 and minute 60 rollover (including across a year end) flagged as *changed* with the originals recorded; rollover can be disabled; real-time "too old" check. |
| 1.3 Location | `TestLocation` | 12 | Latitude limits; missing values; 0 to 360 longitudes converted and noted (or flagged when conversion is off); longitudes above 360 rejected; configurable flag. |
| 1.4 Position on land | `TestPositionOnLand` | 9 | Skipped without bathymetry or with unknown depth; ocean passes; zero or negative depth is land; configurable flag; skipped for bad positions; a sounding that disagrees with the bathymetry is flagged unless already bad. |
| 1.5 Impossible speed | `TestImpossibleSpeed` | 13 | One degree in an hour is 60 knots; slow movement passes; stations are ordered by time; platforms without limits are skipped; default limit; names matched after normalisation; platforms are never compared with each other; same time at different places is infinite speed; a failed station is skipped as the next reference; the previous station's end position is used when available. |
| 1.6 Impossible sounding | `TestImpossibleSounding` (+ `TestSoundingHelpers`) | 11 (+6) | Match within the tolerance is good, otherwise doubtful; tolerance and null values are configurable; missing sounding, unusable bathymetry and bad positions leave it unchecked. |

**Pipeline and input**

| Class | Tests | What it checks |
|---|---|---|
| `TestRunStage1` | 8 | A clean station passes; which tests actually ran depends on configuration; failures appear in the results frame with their flags, names and hex codes; one row per station; empty input; land, sounding and speed failures flow through. |
| `TestPos` | 8 | Null and invalid positions become `None`. |
| `TestStationFromOdf`, `TestStationFromRawText`, `TestLoadStations` | 5 / 3 / 5 | Building stations from an `OdfHeader`, from raw header text when the toolbox cannot read a file, and from a folder (sorted, raw-text fallback, pattern fallback, empty folder, end-to-end into `run_stage1`). |
| `TestPlatformLookups` | 5 | `get_platforms`, `get_platform_speeds` (blank and non-numeric speeds skipped, highest wins), missing columns raise, defaults reach `Stage1Config`, path is relative to the working directory. |
| `TestNetCDFBathymetry` | 13 | Real tiny NetCDF grids in a temp folder: elevation negated to depth, nearest cell, positive-down option, outside the grid or NaN gives `None`, batched lookups, shape mismatch, 0 to 360 longitude grids, alternate variable names, unrecognised variables raise, use inside the land test. |

## test_gtspp_stage2.py (167)

Module under test: `gtspp_stage2.py`, the GTSPP Stage 2 (profile) quality-control tests. Profiles are built from plain arrays with a small helper, so each test states its data in one line.

**Helpers and data model**

| Class | Tests | What it checks |
|---|---|---|
| `TestConstants`, `TestKindOf` | 4 / 8 | Twelve distinct test bits above Stage 1's; manual numbering; envelope table ordering; parameter-code to kind mapping. |
| `TestInPolygon`, `TestEnvelopeFor`, `TestFreezingPoint` | 3 / 10 / 3 | Point-in-polygon (inside, outside, concave, the Mediterranean region); depth-to-envelope-row selection at every boundary; freezing-point formula (about -1.92 °C for S=35 at the surface, falls with pressure and salinity). |
| `TestProfile` | 15 | Code/suffix helpers, partner columns, eligibility (NaN and bad flags excluded), depth column preference (pressure over depth), depth and pressure conversion with and without `gsw`, caching, ITS-90/IPTS-68 conversion, position checks. |
| `TestProfileFlag` | 7 | Worse flags win; good only replaces unchecked; *changed* ranks like probably-good; missing outranks everything; failures record the reason and set the bit. |

**The twelve tests**

| Test | Class | Tests | What it checks |
|---|---|---|---|
| 2.1 Global range | `TestGlobalRange` | 7 | Per-parameter limits, no limits for unknown parameters, configurable flag and limits, an impossible sounding flags the station. |
| 2.2 Regional range | `TestRegionalRange` | 6 | Skipped outside any region; Mediterranean temperature, salinity and depth limits; Red Sea minimum; sounding limits; missing position; custom regions. |
| 2.3 Increasing depth | `TestIncreasingDepth` | 6 | Non-increasing levels flagged, equal depths optionally allowed, bad levels skipped, needs two levels. |
| 2.4 Profile envelope | `TestProfileEnvelope` | 6 | Depth-dependent temperature and salinity limits; deeper than the table ignored; missing or bad depth. |
| 2.5 Constant profile | `TestConstantProfile` | 7 | Constant profile flagged, depth column excluded, digitised-at-inflection-points mode. |
| 2.6 Freezing point | `TestFreezingPointTest` | 6 | Below-freezing temperature flagged; ITS-90 conversion; needs salinity and a depth column; TEOS-10 method (needs `gsw`). |
| 2.7 Spike | `TestSpike` | 6 | Temperature and salinity thresholds, smooth gradients pass, needs three levels. |
| 2.8 Top and bottom spike | `TestTopBottomSpike` | 5 | Jump at the top or bottom, inclusive threshold, small jumps pass. |
| 2.9 Gradient | `TestGradient` | 5 | Steep gradient flagged; depth spacing matters; doubtful levels excluded; configurable limits. |
| 2.10 Density inversion | `TestDensityInversion` | 6 | Skipped with a note without `gsw`; lighter water below heavier water flagged (including a matching sigma-p column); stable profiles pass; configurable threshold. |
| 2.11 Bottom | `TestBottom` | 8 | Levels below the sea floor flagged, tolerance, skipped without usable bathymetry or position. |
| 2.12 Temperature inversion | `TestTemperatureInversion` | 5 | Off by default; inversion layer flagged; amplitude and layer-thickness limits; needs three levels. |

**Orchestration, summaries and input**

| Class | Tests | What it checks |
|---|---|---|
| `TestUpcastAndEnabled` | 5 | Upcasts are detected; depth-dependent tests are skipped on them; optional tests need their configuration; density inversion needs `gsw`. |
| `TestInheritDerivedFlags` | 6 | Derived parameters (for example sigma-t) take the worst flag from their sources, including through chains; good and missing flags are not inherited; an existing worse flag is kept; missing values are never flagged. |
| `TestRunStage2` | 9 | Clean profile is all good; which tests ran; problems reported in the summary; inheritance on and off; untested parameters good or unchecked; upcast handling; empty input; optional tests when configured. |
| `TestSummaries` | 6 | Combined Stage 1 plus Stage 2 hex codes; summary columns and counts; the flagged-values table (levels, values, tests, inherited-from); empty when everything is good. |
| `TestProfileFromArrays`, `TestProfileFromStation` | 1 / 9 | Building profiles from arrays and from a station's ODF data: measured columns only, null values become NaN and missing, header null strings, existing quality-flag columns, null sounding, entirely-null columns kept, non-numeric columns dropped. |
| `TestDataFrameHelpers`, `TestLoadProfiles` | 4 / 2 | Finding the data frame under its alternate attribute names; null values by parameter code; stations without data are skipped with a log message. |
| `TestEndToEnd` | 2 | A sample file through both stages; `main()` writes the three CSV files. |

## test_odf_oracle.py (85)

Modules under test: everything in `src/odf_oracle/` (apart from the import-time loader script) plus `remove_parameter.py`. A `FakeConnection` records every SQL statement and bind value, so no database is needed.

| Class | Tests | What it checks |
|---|---|---|
| module-level | 1 | Every name the package exports is callable. |
| `TestFixNull` | 14 | `-99`, `-99.9`, `-999` and `-999.9` (int and float) become `''`; other values, including 0, pass through. |
| `TestSytmToTimestamp` | 9 | Parsing, fractional seconds, NumPy strings with quotes, empty string and the null date both give 1858-11-17, the unused `strid` argument, bad formats raise. |
| `TestDatabasePool` | 2 | `init_session` sets the schema and NLS formats; `get_database_pool` reads credentials from the environment and creates the pool with the right arguments. |
| `TestCruiseEventToOracle` | 10 | Returned file name; one insert and one commit; all bind values; every `:placeholder` has a bind value; country/institute code split (invalid code defaults to 1810); null numbers sent as `''`; set-number handling for non-trawl and trawl cruises. |
| `TestEventComments`, `TestInstrument`, `TestHistory` | 3 / 2 / 5 | One insert per comment; instrument row and missing header; history processes batched per header, numbered per header, NLS formats set first. |
| `TestQuality`, `TestMeteo` | 5 / 4 | Missing headers insert nothing; quality date, tests and comments (numbered from zero, or from one for a single string); meteo row and comments with quotes stripped. |
| `TestGeneralCalPieces`, `TestGeneralCalToOracle` | 4 / 2 | Equation and comment loaders; loading a full general calibration header. |
| `TestPolynomialCal`, `TestCompassCal` | 3 / 2 | One row per coefficient or direction/correction pair, one batch and commit per header. |
| `TestDataToOracle` | 9 | Instrument-id lookup, one batch per measured parameter (the time column is not loaded as a parameter), exact row contents, one commit per parameter, quality flags attached to their parent, `FFFF_01` removed, no time column, sensor number from the code suffix, missing values after `null2empty`. |
| `TestOdfToOracle` | 6 | With the pool and all loaders replaced by recorders: every loader runs in order for each file, receives the file name and generated spec, pool released and closed (also when no files match), only matching files are loaded. |
| `TestRemoveParameter` | 4 | Removes the header, column, list entry and print format; logs the removal; unknown code leaves the data unchanged and is not logged as removed. |
