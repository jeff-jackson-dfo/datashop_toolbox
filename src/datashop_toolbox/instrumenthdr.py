from pydantic import ConfigDict, field_validator

from datashop_toolbox.basehdr import BaseHeader
from datashop_toolbox.validated_base import ValidatedBase, list_to_dict


class InstrumentHeader(ValidatedBase, BaseHeader):
    """A class to represent an Instrument Header in an ODF object.

    Records identifying information about the instrument used to
    collect an ODF file's data, and provides methods for populating the
    header from parsed ODF text, logging field changes, and rendering
    the header back to ODF-formatted text.

    Attributes:
        instrument_type: Type of instrument, e.g. ``"CTD"``.
        model: Model name or number of the instrument.
        serial_number: Serial number of the instrument.
        description: Free-text description of the instrument.
    """

    model_config = ConfigDict(validate_assignment=True)

    instrument_type: str = ""
    model: str = ""
    serial_number: str = ""
    description: str = ""

    @field_validator("*", mode="before")
    @classmethod
    def strip_strings(cls, v):
        """Strip surrounding quotes and whitespace from string fields.

        Args:
            v: Raw value assigned to any field on this model.

        Returns:
            The stripped string if ``v`` is a string, otherwise ``v``
            unchanged.
        """
        if isinstance(v, str):
            return v.strip("' ").strip()
        return v

    def log_instrument_message(self, field: str, old_value: str, new_value: str) -> None:
        """Record a instrument-header modification.

        Args:
            field:
                Name of the field that was modified.

            old_value:
                Previous field value.

            new_value:
                Replacement field value.
        """

        field = field.upper()
        words = field.split("_")
        field_string = ""
        for i, w in enumerate(words):
            if i > 0:
                field_string = field_string + "-"
            field_string = field_string + w.capitalize()

        message = f'In the Cruise-Header field {field_string} was changed from "{old_value}" to "{new_value}"'

        self.record_change(message)

    def populate_object(self, instrument_fields: list):
        """Populate fields from parsed ODF instrument header lines.

        Args:
            instrument_fields: Raw header lines of the form
                ``"KEY = VALUE"`` taken from the ``INSTRUMENT_HEADER``
                section of an ODF file.

        Returns:
            This :class:`InstrumentHeader` instance.

        Raises:
            AssertionError: If ``instrument_fields`` is not a list.
        """
        assert isinstance(instrument_fields, list), "Input argument 'instrument_fields' must be a list."
        for header_line in instrument_fields:
            tokens = header_line.split("=", maxsplit=1)
            instrument_dict = list_to_dict(tokens)
            for key, value in instrument_dict.items():
                key = key.strip().lower()
                value = value.strip("' ")
                match key:
                    case "inst_type":
                        self.instrument_type = value
                    case "model":
                        self.model = value
                    case "serial_number":
                        self.serial_number = value
                    case "description":
                        self.description = value
        return self

    def print_object(self) -> str:
        """Serialize the instrument header to ODF-formatted text.

        Returns:
            The ``INSTRUMENT_HEADER`` section as ODF-formatted text.
        """
        lines = [
            "INSTRUMENT_HEADER",
            f"  INST_TYPE = '{self.instrument_type}'",
            f"  MODEL = '{self.model}'",
            f"  SERIAL_NUMBER = '{self.serial_number}'",
            f"  DESCRIPTION = '{self.description}'",
        ]
        return "\n".join(lines)


def main():
    """Demonstrate InstrumentHeader history tracking."""

    instrument_header = InstrumentHeader()

    BaseHeader.reset_history_messages()

    print(instrument_header.print_object())

    instrument_header.log_instrument_message("instrument_type", instrument_header.instrument_type, "CTD")
    instrument_header.instrument_type = "CTD"

    instrument_header.log_instrument_message("model", instrument_header.model, "SBE 9")
    instrument_header.model = "SBE 9"

    instrument_header.log_instrument_message("serial_number", instrument_header.serial_number, "12345")
    instrument_header.serial_number = "12345"

    instrument_header.log_instrument_message("description", instrument_header.description, "SeaBird CTD")
    instrument_header.description = "SeaBird CTD"

    print(instrument_header.print_object())

    for entry in BaseHeader.shared_history_messages:
        print(entry)


if __name__ == "__main__":
    main()
