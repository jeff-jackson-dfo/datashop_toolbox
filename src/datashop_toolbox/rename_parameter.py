import logging

from rich.logging import RichHandler

from datashop_toolbox.odfhdr import OdfHeader

logging.basicConfig(level="INFO", format="%(message)s", handlers=[RichHandler(markup=True)])


def rename_parameter(odfobj: OdfHeader, code: str, new_code: str) -> OdfHeader:
    """
    Rename a parameter in the input OdfHeader object.

    Args:
        odfobj: The ODF header object containing the parameter to rename.
        code: Invalid or unknown code name (e.g. UNKN_01)
        new_code: A valid code string (e.g. 'PSAL_01').

    Returns:
        The same :class:`OdfHeader` object with modified parameter header in place.
    """

    from rich.console import Console
    from rich.logging import RichHandler

    console = Console(force_terminal=True)

    logging.basicConfig(
        level=logging.INFO,
        format="%(message)s",
        handlers=[RichHandler(console=console, markup=True)],
        force=True,
    )

    # Get the current list of parameter codes.
    parameter_list = odfobj.data.parameter_list

    # Check if specified code to rename exists in the input ODF object.
    # If it does not then return ODF object unchanged.
    if code not in parameter_list:
        logging.warning(f"Parameter {code} not found in current ODF object.\n")
        return odfobj

    # Find the index of the code to be renamed.
    idx = parameter_list.index(code)

    # Rename Parameter_Header code.
    odfobj.parameter_headers[idx].code = new_code
    parameter_list[idx] = new_code
    odfobj.data.print_formats = {new_code if k == code else k: v for k, v in odfobj.data.print_formats.items()}
    odfobj.data.data_frame = odfobj.data.data_frame.rename(columns={code: new_code})

    # Updated the associated OdfHeader object's attributes.
    odfobj.data.parameter_list = parameter_list
    odfobj.log_odf_message(f'The Parameter-Header with code "{code}" has been renamed as "{new_code}".', "base")

    logging.info("=" * 80)
    logging.info(f'The Parameter-Header with code "{code}" as been renamed as "{new_code}".')
    logging.info("=" * 80)
    print("\n")

    return odfobj


def main():
    """Demonstrate rename_parameter functionality and history tracking."""

    from pathlib import Path

    from datashop_toolbox.odfhdr import OdfHeader

    sample_odf = Path.cwd() / "tests/data/sample_odf_bad_parameter_name.txt"

    odf = OdfHeader()

    odf.read_odf(sample_odf)

    for p in odf.parameter_headers:
        print(p.print_object())

    odf_try_to_rename_nonexistent_parameter = rename_parameter(odf, "BAD_01", "TEMP_01")
    print(odf_try_to_rename_nonexistent_parameter.print_object())

    odf_rename_parameter = rename_parameter(odf, "UNKN_01", "TEMP_01")
    print(odf_rename_parameter.print_object())


if __name__ == "__main__":
    main()
