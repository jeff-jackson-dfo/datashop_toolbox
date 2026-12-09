import logging

from rich.logging import RichHandler

from datashop_toolbox.odfhdr import OdfHeader

logging.basicConfig(level="INFO", format="%(message)s", handlers=[RichHandler(markup=True)])


def remove_parameter(odfobj: OdfHeader, code: str) -> OdfHeader:
    """
    Removes a parameter from the input OdfHeader object.

    Args:
        odfobj: The ODF header object to remove the parameter from.
        code: A valid GF3 code (ex: code='FFFF_01').

    Returns:
        The same :class:`OdfHeader` object, modified in place with the
        parameter's data column, parameter header, parameter code, and
        print format removed.
    """

    # Get the parameter headers and the data records.
    data = odfobj.data.data_frame

    parameter_headers = odfobj.parameter_headers
    parameter_list = odfobj.data.parameter_list
    print_formats = odfobj.data.print_formats

    if code not in parameter_list:
        logging.warning(f"Parameter {code} not found in current ODF object.\n")
        return odfobj

    # Phase A: Look through each ODF structure's Data channels to find the code to be removed.
    for i, parameter_header in enumerate(parameter_headers):
        # Phase B: Remove the parameter if present.
        if parameter_header.code == code:
            # Step 1) Remove the associated data column.
            data = data.drop(code, axis=1)

            # Step 2) Remove the associated Parameter_Header.
            del parameter_headers[i]

            # Step 3) Remove associated parameter code from parameter list.
            del parameter_list[i]

            # Step 4) Remove associated print format for parameter.
            del print_formats[code]

            # Updated the associated OdfHeader object's attributes.
            odfobj.data.data_frame = data
            odfobj.data.parameter_list = parameter_list
            odfobj.data.print_formats = print_formats
            odfobj.parameter_headers = parameter_headers
            odfobj.log_odf_message(f'The Parameter-Header with "{code}" was removed from this ODF object.', "base")

            logging.info("=" * 80)
            logging.info(f"The Parameter-Header with code {code} was removed from this ODF object.")
            logging.info("=" * 80)
            print("\n")

    return odfobj


def main():
    """Demonstrate remove_parameter functionality and history tracking."""

    from pathlib import Path

    from datashop_toolbox.odfhdr import OdfHeader

    sample_odf = Path.cwd() / "tests/data/sample_odf.txt"

    odf = OdfHeader()
    odf.read_odf(sample_odf)
    print(odf.print_object())

    odf_try_to_remove_nonexistent_parameter = remove_parameter(odf, "SIGP_01")
    print(odf_try_to_remove_nonexistent_parameter.print_object())

    odf_remove_parameter = remove_parameter(odf, "SYTM_01")
    print(odf_remove_parameter.print_object())


if __name__ == "__main__":
    main()
