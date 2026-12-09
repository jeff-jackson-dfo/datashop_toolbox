"""Tests for datashop_toolbox.basehdr (logging config and shared constants)."""

import logging
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from datashop_toolbox.basehdr import BaseHeader, LoggerConfig, LogLevel


class TestLogLevel:
    def test_members_match_stdlib_names(self):
        for level in LogLevel:
            assert hasattr(logging, level.value)

    def test_is_string_enum(self):
        assert LogLevel.INFO == "INFO"


class TestLoggerConfig:
    def test_default_level_is_info(self):
        assert LoggerConfig().log_level is LogLevel.INFO

    def test_invalid_level_rejected(self):
        with pytest.raises(ValidationError):
            LoggerConfig(log_level="LOUD")

    @pytest.mark.parametrize("level", list(LogLevel))
    def test_configure_logger_sets_level(self, level):
        logger = LoggerConfig(log_level=level).configure_logger()
        assert logger.level == getattr(logging, level.value)

    def test_configure_logger_leaves_exactly_one_handler(self):
        config = LoggerConfig()
        config.configure_logger()
        logger = config.configure_logger()
        assert len(logger.handlers) == 1
        assert isinstance(logger.handlers[0], logging.StreamHandler)

    def test_handler_format(self):
        logger = LoggerConfig().configure_logger()
        record = logging.LogRecord("x", logging.WARNING, __file__, 1, "hello", None, None)
        assert logger.handlers[0].format(record) == "[WARNING] hello"


class TestBaseHeaderConstants:
    def test_null_value(self):
        assert BaseHeader.NULL_VALUE == -999.0

    def test_sytm_null_value_matches_sytm_format(self):
        assert BaseHeader.matches_sytm_format(BaseHeader.SYTM_NULL_VALUE)

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("17-NOV-1858 00:00:00.000000", True),
            ("24-MAY-2023 10:15:30.5", True),
            ("2023-05-24 10:15:30", False),
            ("", False),
            ("not a date", False),
        ],
    )
    def test_matches_sytm_format(self, text, expected):
        assert BaseHeader.matches_sytm_format(text) is expected


class TestBaseHeaderLogging:
    def test_init_uses_default_config(self):
        header = BaseHeader()
        assert header.config is BaseHeader._default_config
        assert isinstance(header.logger, logging.Logger)

    def test_init_accepts_custom_config(self):
        config = LoggerConfig(log_level=LogLevel.ERROR)
        header = BaseHeader(config)
        assert header.config is config
        assert header.logger.level == logging.ERROR

    def test_log_message_appends_to_shared_list(self):
        BaseHeader().log_message("first")
        BaseHeader().log_message("second")
        assert BaseHeader.shared_history_messages == ["first", "second"]

    def test_shared_list_is_shared_across_subclasses(self):
        class A(BaseHeader):
            pass

        class B(BaseHeader):
            pass

        A().log_message("from a")
        B().log_message("from b")
        assert A.shared_history_messages == B.shared_history_messages == ["from a", "from b"]

    def test_reset_history_messages(self):
        BaseHeader().log_message("x")
        BaseHeader.reset_history_messages()
        assert BaseHeader.shared_history_messages == []

    @pytest.mark.parametrize(
        ("level", "method"),
        [
            (LogLevel.DEBUG, "debug"),
            (LogLevel.INFO, "info"),
            (LogLevel.WARNING, "warning"),
            (LogLevel.ERROR, "error"),
            (LogLevel.CRITICAL, "critical"),
        ],
    )
    def test_log_dispatches_to_matching_logger_method(self, level, method):
        header = BaseHeader()
        header.logger = MagicMock()
        header.log("message", level)
        getattr(header.logger, method).assert_called_once_with("message")

    def test_log_defaults_to_info(self):
        header = BaseHeader()
        header.logger = MagicMock()
        header.log("message")
        header.logger.info.assert_called_once_with("message")

    def test_reset_logging_rebuilds_logger_from_config(self):
        header = BaseHeader(LoggerConfig(log_level=LogLevel.DEBUG))
        header.logger = MagicMock()
        header.reset_logging()
        assert isinstance(header.logger, logging.Logger)
        assert header.logger.level == logging.DEBUG
