import sqlite3
from importlib import resources
from typing import TypedDict

from odf_oracle.database_connection_pool import get_database_pool


class ParamInfo(TypedDict):
    """Metadata describing an ODF parameter code.

    Attributes:
        description: Descriptive name of the parameter.
        units: Units in which the parameter is recorded.
        print_field_width: Field width used when printing the
            parameter.
        print_decimal_places: Number of decimal places used when
            printing the parameter.
    """

    description: str
    units: str
    print_field_width: int
    print_decimal_places: int


DEFAULT_PARAM_INFO: ParamInfo = {
    "description": "Unknown",
    "units": "Unknown",
    "print_field_width": 0,
    "print_decimal_places": 0,
}


def _fill_param_info(cursor, row) -> ParamInfo:
    description = cursor.description
    if description is None:
        return DEFAULT_PARAM_INFO.copy()
    column_names = [desc[0].lower() for desc in description]
    pinfo = dict(zip(column_names, row, strict=True))
    return {
        "description": pinfo.get("description", "Unknown"),
        "units": pinfo.get("units", "Unknown"),
        "print_field_width": pinfo.get("print_field_width", 0),
        "print_decimal_places": pinfo.get("print_decimal_places", 0),
    }


def lookup_parameter(database: str, parameter: str) -> ParamInfo:
    """Get the parameter information from the a database.

    Args:
        database: Which database backend to query — ``"oracle"`` to
            use the ODF Oracle connection pool, or ``"sqlite"`` to
            query the packaged ``parameters.db`` SQLite database. Any
            other value returns the default "Unknown" info unchanged.
        parameter: Parameter code to look up, e.g. ``"TEMP"``.

    Returns:
        A :class:`ParamInfo` dict with the parameter's description,
        units, and print formatting. Fields default to ``"Unknown"``
        or ``0`` if the parameter is not found or ``database`` is not
        recognized.
    """

    parameter_info = DEFAULT_PARAM_INFO.copy()

    match database:
        case "oracle":
            # Acquire a connection from the pool (will always have the new date and timestamp formats).
            pool = get_database_pool()
            connection = pool.acquire()

            try:
                with connection.cursor() as cursor:
                    cursor.execute(
                        "select * from ODF_PARAMETERS where code = :code",
                        code=parameter,
                    )
                    row = cursor.fetchone()
                    if row is not None:
                        parameter_info = _fill_param_info(cursor, row)
            finally:
                # Release the connection back to the pool and close the pool.
                pool.drop(connection)
                pool.close()

        case "sqlite":
            with resources.as_file(resources.files("datashop_toolbox.database").joinpath("parameters.db")) as db_path:
                with sqlite3.connect(db_path) as conn:
                    cursor = conn.execute(
                        "select * from ODF_PARAMETERS where code = ?",
                        (parameter,),
                    )
                    row = cursor.fetchone()
                    if row is not None:
                        parameter_info = _fill_param_info(cursor, row)

    return parameter_info


def main():

    # Get parameter information for TE90 from the Oracle ODF_ARCHIVE database.
    parameter1 = "TE90"
    pinfo1 = lookup_parameter("oracle", parameter1)
    print(pinfo1)

    # Get parameter information for SIGP from the sqlite "parameters.db" database.
    parameter2 = "SIGP"
    pinfo2 = lookup_parameter("sqlite", parameter2)
    print(pinfo2)


if __name__ == "__main__":
    main()
