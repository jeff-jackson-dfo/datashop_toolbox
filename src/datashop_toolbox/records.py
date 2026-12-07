import io
from typing import Self

import pandas as pd
from pydantic import ConfigDict, Field, field_validator

from datashop_toolbox.basehdr import BaseHeader
from datashop_toolbox.validated_base import (
    ValidatedBase,
    check_string,
    convert_dataframe,
    split_string_with_quotes,
)


class DataRecords(ValidatedBase, BaseHeader):
    """Represents the data records stored within an ODF object.

    Wraps the tabular cast/cycle data as a pandas ``DataFrame`` along
    with the parameter names and print-format metadata needed to
    reconstruct the ODF ``DATA`` section, and provides methods for
    populating the records from parsed ODF text and rendering them back
    to CSV or fixed-width ODF-formatted text.

    Attributes:
        data_frame: Tabular data, with one column per parameter.
        parameter_list: Parameter codes, in column order.
        print_formats: Mapping of parameter code to its ODF print
            format specification (e.g. field width).
    """

    data_frame: pd.DataFrame = Field(default_factory=pd.DataFrame)
    parameter_list: list[str] = Field(default_factory=list)
    print_formats: dict[str, str] = Field(default_factory=dict)

    model_config = ConfigDict(
        # from_attributes=True,
        # str_strip_whitespace=True,
        # populate_by_name=True,
        # extra="forbid",
        arbitrary_types_allowed=True  # allow pandas DataFrame
    )

    def __init__(self, config=None, **data):
        """Initialize the data records container.

        Args:
            config: Unused; accepted for interface consistency with
                :class:`~datashop_toolbox.basehdr.BaseHeader`. Call
                :meth:`set_logger_and_config` to attach a logger and
                config after construction.
            **data: Field values used to initialize the Pydantic model.
        """
        super().__init__(**data)  # Calls Pydantic's __init__

    def set_logger_and_config(self, logger, config):
        """Attach a shared logger and config to this object.

        Args:
            logger: Logger instance to use for this object.
            config: Logger configuration associated with ``logger``.
        """
        self.logger = logger
        self.config = config

    # ------------------------
    # Validators
    # ------------------------
    @field_validator("data_frame")
    @classmethod
    def validate_dataframe(cls, v: pd.DataFrame) -> pd.DataFrame:
        """Validate that ``data_frame`` is a pandas DataFrame.

        Args:
            v: Value assigned to ``data_frame``.

        Returns:
            The validated DataFrame.

        Raises:
            TypeError: If ``v`` is not a ``pandas.DataFrame``.
        """
        if not isinstance(v, pd.DataFrame):
            raise TypeError(f"Expected pandas DataFrame, got {type(v)}")
        return v

    @field_validator("parameter_list", mode="before")
    @classmethod
    def validate_parameters(cls, v: list[str]) -> list[str]:
        """Normalize each parameter code in ``parameter_list``.

        Args:
            v: Raw list of parameter codes assigned to
                ``parameter_list``.

        Returns:
            The list with each item passed through
            :func:`~datashop_toolbox.validated_base.check_string`.
        """
        return [check_string(p) for p in v]

    @field_validator("print_formats", mode="before")
    @classmethod
    def validate_print_formats(cls, v: dict[str, str]) -> dict[str, str]:
        """Validate and normalize the ``print_formats`` mapping.

        Args:
            v: Raw value assigned to ``print_formats``.

        Returns:
            The mapping with each key and value passed through
            :func:`~datashop_toolbox.validated_base.check_string`.

        Raises:
            TypeError: If ``v`` is not a ``dict``.
        """
        if not isinstance(v, dict):
            raise TypeError(f"Expected dict, got {type(v)}")
        return {check_string(k): check_string(val) for k, val in v.items()}

    # ------------------------
    # Methods
    # ------------------------
    def __len__(self) -> int:
        """Return the number of data rows.

        Returns:
            The number of rows in ``data_frame``.
        """
        return len(self.data_frame)

    def log_data_message(self, field: str, old_value, new_value) -> None:
        """Log a change made to a data field.

        Args:
            field: Name of the field that was changed.
            old_value: Value of the field before the change.
            new_value: Value of the field after the change.
        """
        message = f"In DataRecords field {field.upper()} was changed from '{old_value}' to '{new_value}'"
        # self.logger.info(message)
        self.shared_log_list.append(message)

    def populate_object(
        self,
        parameter_list: list[str],
        data_formats: dict[str, str],
        data_lines_list: list[str],
    ) -> Self:
        """Populate the data frame from parsed ODF data lines.

        Args:
            parameter_list: Parameter codes to use as the DataFrame's
                column names, in column order.
            data_formats: Mapping of parameter code to its ODF print
                format specification.
            data_lines_list: Raw ``DATA`` section lines from an ODF
                file, one per record, with values separated by commas
                and optionally quoted.

        Returns:
            This :class:`DataRecords` instance.
        """
        data_record_list = [split_string_with_quotes(s) for s in data_lines_list]
        df = pd.DataFrame(columns=parameter_list, data=data_record_list)
        df = convert_dataframe(df)

        if "SYTM_01" in df.columns:
            df["SYTM_01"] = df["SYTM_01"].apply(lambda x: f"'{x}'")

        self.data_frame = df
        self.parameter_list = parameter_list
        self.print_formats = data_formats
        return self

    def print_object(self) -> str:
        """Return V3 style CSV representation of the data."""
        df = self.data_frame.copy()

        # Convert Q-parameters to integer
        q_params = [p for p in self.parameter_list if p.startswith("Q")]
        if q_params:
            df = df.astype({p: "int" for p in q_params})

        buffer = io.StringIO()
        df.to_csv(buffer, index=False, sep=",", lineterminator="\n")
        return buffer.getvalue()

    def print_object_old_style(self) -> str:
        """Return V2 style fixed-width string representation of the data.

        Formats each parameter column per its entry in
        ``print_formats``: SYTM columns are right-aligned strings,
        CNTR/SNCN columns are right-aligned integers, and all other
        columns are right-aligned floats.

        Returns:
            The data rows rendered as fixed-width text, one row per
            line, with no header row.
        """
        formatters = {}
        for key, value in self.print_formats.items():
            width = value
            if key.startswith("SYTM"):
                fmt = "{:>" + str(width) + "}"
                formatters[key] = lambda x, f=fmt: f"{f.format(x)}"
            elif key.startswith("CNTR") or key.startswith("SNCN"):
                formatters[key] = lambda x, w=int(float(width)): f"{int(x):>{w}d}" if x is not None else ""
            else:
                formatters[key] = lambda x, w=width: f"{float(x): >{w}f}" if x is not None else ""

        return (
            self.data_frame.to_string(
                columns=self.parameter_list,
                index=False,
                header=False,
                formatters=formatters,
            )
            + "\n"
        )


def main():

    records = DataRecords()
    records.config = BaseHeader._default_config
    records.logger = BaseHeader._default_logger

    df = pd.DataFrame(
        {
            "PRES_01": [1, 4, 7],
            "TEMP_01": [8.2, 5.6, 2.45],
            "PSAL_01": [31.5, 32.0, 32.88],
        }
    )
    records.data_frame = df
    records.parameter_list = ["PRES_01", "TEMP_01", "PSAL_01"]
    records.print_formats = {"PRES_01": "10.1", "TEMP_01": "10.4", "PSAL_01": "10.4"}

    print(records.print_object())
    print(records.print_object_old_style())

    # Example log usage
    records.log_data_message("TEMP_01", 8.2, 9.1)
    for log_entry in BaseHeader.shared_log_list:
        print(log_entry)


if __name__ == "__main__":
    main()
