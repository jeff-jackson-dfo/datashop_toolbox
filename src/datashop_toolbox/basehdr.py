import logging
from datetime import datetime
from typing import ClassVar


class BaseHeader:
    """Base class providing shared history tracking and logging support.

    Subclasses inherit a common logger along with a shared history
    message list that is used to build ODF HISTORY_HEADER entries.

    The logger is obtained from the ``datashop_toolbox`` namespace
    logger and does not configure handlers itself. Logging output is
    therefore controlled by the application consuming the package.

    Attributes:
        shared_history_messages:
            Shared collection of modification-history messages that
            will later be written to an ODF HISTORY_HEADER.

        logger:
            Package-level logger obtained from the
            ``datashop_toolbox`` logging namespace.

        SYTM_FORMAT:
            Standard ODF date/time format.

        NULL_VALUE:
            Sentinel value used to represent missing numeric data.

        SYTM_NULL_VALUE:
            Sentinel value used to represent missing SYTM values.
    """

    shared_history_messages: ClassVar[list[str]] = []

    logger: ClassVar[logging.Logger] = logging.getLogger("datashop_toolbox")

    SYTM_FORMAT: ClassVar[str] = "%d-%b-%Y %H:%M:%S.%f"
    NULL_VALUE: ClassVar[float] = -999.0
    SYTM_NULL_VALUE: ClassVar[str] = "17-NOV-1858 00:00:00.000000"

    def log(self, message: str) -> None:
        """Write a message to the configured logger.

        Args:
            message:
                Message to write to the application log.
        """

        self.logger.info(message)

    def record_change(self, message: str) -> None:
        """Record a modification for later HISTORY_HEADER output.

        The message is stored in the shared history-message list
        and can subsequently be transferred to a HISTORY_HEADER
        object using methods such as
        :meth:`~datashop_toolbox.odfhdr.OdfHeader.add_log_to_history`.

        Args:
            message:
                Modification message to record.
        """

        self.shared_history_messages.append(message)

    @classmethod
    def reset_history_messages(cls) -> None:
        """Clear all pending history messages."""

        cls.shared_history_messages.clear()

    @staticmethod
    def matches_sytm_format(date_str: str) -> bool:
        """Check whether a string matches the standard ODF SYTM format.

        Args:
            date_str:
                Date/time string to validate.

        Returns:
            ``True`` if the input matches
            :attr:`SYTM_FORMAT`; otherwise ``False``.
        """

        try:
            datetime.strptime(
                date_str,
                BaseHeader.SYTM_FORMAT,
            )
            return True

        except ValueError:
            return False


def main() -> None:
    """Demonstrate BaseHeader history tracking and logging."""

    import logging

    from rich.console import Console
    from rich.logging import RichHandler

    console = Console(force_terminal=True)

    logging.basicConfig(
        level=logging.INFO,
        format="%(message)s",
        handlers=[
            RichHandler(
                console=console,
                markup=True,
            )
        ],
        force=True,
    )

    base_header = BaseHeader()

    base_header.log("[bold green]This is a console logging message.[/]")

    base_header.record_change('Changed EVENT_HEADER.STATION_NAME from "AR7W_14" to "AR7W_15".')

    base_header.record_change('Renamed parameter "UNKN_01" to "TEMP_01".')

    print("\nRecorded history messages:")

    for message in BaseHeader.shared_history_messages:
        print(f"  - {message}")

    BaseHeader.reset_history_messages()

    print(f"\nHistory message count after reset: {len(BaseHeader.shared_history_messages)}")


if __name__ == "__main__":
    main()
