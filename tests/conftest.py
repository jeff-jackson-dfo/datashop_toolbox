"""Shared pytest configuration and fixtures for the datashop_toolbox test suite."""

import os

# PySide6 is imported (but never instantiated) by the package; make sure that
# nothing tries to open a real display when tests run on a headless machine.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from datashop_toolbox.basehdr import BaseHeader  # noqa: E402

SAMPLE_ODF_TEXT = """\
ODF_HEADER,
  FILE_SPECIFICATION = 'CTD_CAR2023573_039_1_DN',
CRUISE_HEADER,
  COUNTRY_INSTITUTE_CODE = 1810,
  CRUISE_NUMBER = 'CAR2023573',
  ORGANIZATION = 'DFO BIO',
  CHIEF_SCIENTIST = 'MARC RINGUETTE',
  START_DATE = '24-MAY-2023 00:00:00.00',
  END_DATE = '12-JUN-2023 00:00:00.00',
  PLATFORM = 'CAPT JACQUES CARTIER',
  CRUISE_NAME = 'LABRADOR SEA',
  CRUISE_DESCRIPTION = 'AZOMP',
EVENT_HEADER,
  DATA_TYPE = 'CTD',
  EVENT_NUMBER = '039',
  EVENT_QUALIFIER1 = '1',
  EVENT_QUALIFIER2 = 'DN',
  CREATION_DATE = '02-JAN-2023 07:56:35.00',
  ORIG_CREATION_DATE = '02-JAN-2023 07:56:35.00',
  START_DATE_TIME = '24-MAY-2023 10:00:00.00',
  END_DATE_TIME = '24-MAY-2023 10:30:00.00',
  INITIAL_LATITUDE = 44.500000,
  INITIAL_LONGITUDE = -63.700000,
  END_LATITUDE = -999.0,
  END_LONGITUDE = -999.0,
  MIN_DEPTH = 1.00,
  MAX_DEPTH = 3.00,
  SAMPLING_INTERVAL = 0.125,
  SOUNDING = 115.00,
  DEPTH_OFF_BOTTOM = 112.00,
  STATION_NAME = 'AR7W_01',
  SET_NUMBER = '',
  EVENT_COMMENTS = 'first comment',
  EVENT_COMMENTS = 'second comment',
INSTRUMENT_HEADER,
  INST_TYPE = 'SEABIRD',
  MODEL = 'SBE911PLUS',
  SERIAL_NUMBER = '09P1234',
  DESCRIPTION = 'CTD',
HISTORY_HEADER,
  CREATION_DATE = '02-JAN-2023 07:56:35.00',
  PROCESS = 'FIRST PROCESS',
  PROCESS = 'SECOND PROCESS',
PARAMETER_HEADER,
  TYPE = 'SYTM',
  NAME = 'Time',
  UNITS = 'GMT',
  CODE = 'SYTM_01',
  NULL_VALUE = '17-NOV-1858 00:00:00.00',
  PRINT_FIELD_WIDTH = 24,
  PRINT_DECIMAL_PLACES = 0,
  ANGLE_OF_SECTION = -999.0,
  MAGNETIC_VARIATION = -999.0,
  DEPTH = -999.0,
  MINIMUM_VALUE = '24-MAY-2023 10:00:00.00',
  MAXIMUM_VALUE = '24-MAY-2023 10:00:02.00',
  NUMBER_VALID = 3,
  NUMBER_NULL = 0,
PARAMETER_HEADER,
  TYPE = 'DOUB',
  NAME = 'Pressure',
  UNITS = 'decibars',
  CODE = 'PRES_01',
  NULL_VALUE = -99.0,
  PRINT_FIELD_WIDTH = 11,
  PRINT_DECIMAL_PLACES = 3,
  ANGLE_OF_SECTION = -999.0,
  MAGNETIC_VARIATION = -999.0,
  DEPTH = -999.0,
  MINIMUM_VALUE = 1.000,
  MAXIMUM_VALUE = 3.000,
  NUMBER_VALID = 3,
  NUMBER_NULL = 0,
PARAMETER_HEADER,
  TYPE = 'DOUB',
  NAME = 'Temperature',
  UNITS = 'degrees Celsius (ITS-90)',
  CODE = 'TEMP_01',
  NULL_VALUE = -99.0,
  PRINT_FIELD_WIDTH = 11,
  PRINT_DECIMAL_PLACES = 4,
  ANGLE_OF_SECTION = -999.0,
  MAGNETIC_VARIATION = -999.0,
  DEPTH = -999.0,
  MINIMUM_VALUE = 3.1000,
  MAXIMUM_VALUE = 3.3000,
  NUMBER_VALID = 3,
  NUMBER_NULL = 0,
RECORD_HEADER,
  NUM_CALIBRATION = 0,
  NUM_HISTORY = 1,
  NUM_SWING = 0,
  NUM_PARAM = 3,
  NUM_CYCLE = 3,
-- DATA --
 '24-MAY-2023 10:00:00.00'       1.000      3.1000
 '24-MAY-2023 10:00:01.00'       2.000      3.2000
 '24-MAY-2023 10:00:02.00'       3.000      3.3000
"""


@pytest.fixture(autouse=True)
def clean_shared_log():
    """Isolate tests from each other: BaseHeader.shared_history_messages is class-level state."""
    BaseHeader.reset_history_messages()
    yield
    BaseHeader.reset_history_messages()


@pytest.fixture
def sample_odf_text() -> str:
    """A small, valid ODF 2.0 file (3 records: time, pressure, temperature)."""
    return SAMPLE_ODF_TEXT


@pytest.fixture
def sample_odf_path(tmp_path):
    """Write the sample ODF text to a temporary file and return its Path."""
    path = tmp_path / "CTD_CAR2023573_039_1_DN.ODF"
    path.write_text(SAMPLE_ODF_TEXT, encoding="cp1252")
    return path


@pytest.fixture
def sample_odf(sample_odf_path):
    """An OdfHeader populated by reading the sample ODF file."""
    from datashop_toolbox.odfhdr import OdfHeader

    odf = OdfHeader()
    odf.read_odf(sample_odf_path)
    return odf
