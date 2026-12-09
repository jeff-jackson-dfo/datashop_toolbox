import json
import os
import shutil
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, cast

import numpy as np
import pandas as pd
from numpy.typing import NDArray
from PySide6.QtWidgets import QApplication

from datashop_toolbox import select_metadata_file_and_data_folder
from datashop_toolbox.thermograph import ThermographHeader


@dataclass(frozen=True)
class Candidate:
    time: pd.Timestamp
    severity: float
    magnitude: float  # abs temperature change (°C) at this timestamp


@dataclass
class DialogResult:
    finished: bool = False
    input: str | None = None
    output: str | None = None
    operator: str | None = None


GeoFeature = dict[str, Any]
Climatology = dict[str, dict[str, list[float]]]  # bioregion -> season -> [tmin, tmax]


def best_candidate(
    index: pd.DatetimeIndex,
    mask: NDArray[np.bool_],
    severity: NDArray[np.float64],
    magnitude: NDArray[np.float64],
) -> Candidate | None:
    positions = np.flatnonzero(mask)
    if positions.size == 0:
        return None
    best = int(positions[np.argmax(severity[positions])])
    mag = float(magnitude[best])
    return Candidate(cast(pd.Timestamp, index[best]), float(severity[best]), 0.0 if np.isnan(mag) else mag)


def pick_event_time(
    rate: Candidate | None,
    jump: Candidate | None,
    fallback: pd.Timestamp,
    *,
    later_on_tie: bool,
) -> pd.Timestamp:
    if rate is None:
        return jump.time if jump is not None else fallback
    if jump is None or rate.time == jump.time:
        return rate.time
    if jump.magnitude > rate.magnitude:
        return jump.time
    if jump.magnitude < rate.magnitude:
        return rate.time
    return max(rate.time, jump.time) if later_on_tie else min(rate.time, jump.time)


def regional_meta_bioregions() -> list[GeoFeature]:
    bioregions: list[GeoFeature] = []
    base_dir = Path(__file__).resolve().parent
    bioregions_file_path = (base_dir / "map" / "All_Federal_Marine_bioregions.geojson").resolve()
    try:
        with bioregions_file_path.open(encoding="utf-8") as f:
            bioregions = json.load(f)["features"]
    except FileNotFoundError:
        print(f"Error: The file '{bioregions_file_path}' was not found.")
    except json.JSONDecodeError:
        print(f"Error: Could not decode JSON from the file '{bioregions_file_path}'. Check file format.")
    return bioregions


def regional_meta_temp_climatology() -> Climatology:
    """Load the seasonal surface-temperature climatology lookup file.

    Returns:
        The parsed contents of the packaged ``map/temp_climatology.txt``
        JSON file, mapping bioregion name to seasonal temperature
        limits. May be left undefined and raise ``NameError`` on
        return if the file is missing or not valid JSON (an error
        message is printed in either case).
    """
    temp_climatology: Climatology = {}
    base_dir = Path(Path(__file__).resolve()).parent

    temp_climatology_path = Path(base_dir / "map" / "temp_climatology.txt")
    try:
        with Path.open(temp_climatology_path) as file:
            temp_climatology = json.load(file)
    except FileNotFoundError:
        print(f"Error: The file '{temp_climatology_path}' was not found.")
    except json.JSONDecodeError:
        print(f"Error: Could not decode JSON from the file '{temp_climatology_path}'. Check file format.")
    return temp_climatology


def point_in_polygon(lon: float, lat: float, polygon: Sequence[Sequence[float]]) -> bool:
    """Check whether a point lies inside a polygon (ray-casting test).

    Args:
        lon: Longitude of the point to test.
        lat: Latitude of the point to test.
        polygon: Sequence of ``(lon, lat)`` vertices describing the
            polygon's ring.

    Returns:
        ``True`` if the point is inside ``polygon``, ``False``
        otherwise.
    """
    inside = False
    n = len(polygon)

    for i in range(n):
        x1, y1 = polygon[i]
        x2, y2 = polygon[(i + 1) % n]

        if (y1 > lat) != (y2 > lat):
            xinters = (lat - y1) * (x2 - x1) / (y2 - y1 + 1e-12) + x1
            if lon < xinters:
                inside = not inside

    return inside


def get_bioregion(lat: float, lon: float) -> str | None:
    """Determine which DFO marine bioregion contains a point.

    Args:
        lat: Latitude of the point to test.
        lon: Longitude of the point to test.

    Returns:
        The ``"NAME_E"`` property of the first bioregion feature (from
        :func:`regional_meta_bioregions`) whose polygon or
        multipolygon contains the point, or ``None`` if no bioregion
        matches.
    """
    bioregions = regional_meta_bioregions()
    for feature in bioregions:
        geom = feature["geometry"]
        name = feature["properties"].get("NAME_E")

        if geom["type"] == "Polygon":
            rings = geom["coordinates"]
            if point_in_polygon(lon, lat, rings[0]):
                return name

        elif geom["type"] == "MultiPolygon":
            for poly in geom["coordinates"]:
                if point_in_polygon(lon, lat, poly[0]):
                    return name

    return None


def get_surface_temp_profile(lat: float, lon: float) -> dict[str, Any]:
    temp_climatology = regional_meta_temp_climatology()
    region = get_bioregion(lat, lon)
    if region is None:
        region = "DFO-Special Region"
    return {
        "Latitude": lat,
        "Longitude": lon,
        "Bioregion": region,
        "SurfaceTemperatureProfile": temp_climatology.get(region, {}),
    }


def get_season(dt: datetime) -> str:
    """Return climatological season name for a datetime.

    Args:
        dt: Datetime-like object with a ``month`` attribute.

    Returns:
        ``"Winter"`` (Dec-Feb), ``"Spring"`` (Mar-May), ``"Summer"``
        (Jun-Aug), or ``"Fall"`` (Sep-Nov).
    """
    month = dt.month
    if month in (12, 1, 2):
        return "Winter"
    elif month in (3, 4, 5):
        return "Spring"
    elif month in (6, 7, 8):
        return "Summer"
    else:
        return "Fall"


def prepare_output_folder(in_folder_path: str, out_folder_path: str) -> Path:
    in_dir = Path(in_folder_path).resolve()
    out_odf_path = (Path(out_folder_path).resolve() / "Step_2_Assign_QFlag").resolve()

    if "step_1_create_odf" in str(in_dir).lower():
        if not out_odf_path.exists() and out_odf_path != in_dir:
            print("Initial QC Mode: No existing output folder found. Creating new folder, name : Step_2_Assign_QFlag")
            out_odf_path.mkdir(parents=True)
            print(f"Created output folder: {out_odf_path}")
        else:
            print("Initial QC Mode: Overwriting existing output folder, name : Step_2_Assign_QFlag")
            shutil.rmtree(out_odf_path)
            out_odf_path.mkdir(parents=True)
            print(f"Overwriting existing folder: {out_odf_path}")

    return out_odf_path


def qc_ai_thermograph_data(in_folder_path: str, wildcard: str, out_folder_path: str, qc_operator: str) -> None:
    """Automatically quality-flag a batch of thermograph ODF files.

    For each ODF file matching ``wildcard`` in ``in_folder_path``,
    reads the thermograph data, derives an in-water time window (from
    the event header for FSRS files, or from detected temperature
    rate/jump signals for DFO BIO files), flags data outside that
    window as missing (flag 4), flags temperature values outside the
    seasonal climatology range for the cast's bioregion as
    questionable (flag 3), flags points with high rolling-standard-
    deviation instability as inconsistent (flag 2), flags the
    remaining in-water points as good (flag 1), updates the ODF
    object's history and quality flags accordingly, and writes the
    result to the ``Step_2_Assign_QFlag`` output folder as both a new
    ODF file and a CSV file.

    Args:
        in_folder_path: Path to the folder containing the input ODF
            files.
        wildcard: Glob pattern used to select which files in
            ``in_folder_path`` to process, e.g. ``"*.ODF"``.
        out_folder_path: Parent path under which the
            ``Step_2_Assign_QFlag`` output folder is created (see
            :func:`prepare_output_folder`).
        qc_operator: Name of the operator performing the QC, recorded
            in the ODF history.
    """

    cwd = Path.cwd()

    try:
        os.chdir(in_folder_path)
        print(f"Changed working dir to the input directory: {in_folder_path}")
    except Exception as e:
        print(f"Cannot change directory: {e}")

    mtr_files = sorted(Path(in_folder_path).glob(wildcard))
    if not mtr_files:
        print("No ODF files found in selected folder.")
        return

    out_odf_path = prepare_output_folder(in_folder_path, out_folder_path)
    print(f"Path for Step_2_Quality_Flagging: {out_odf_path}")
    os.chdir(cwd)

    for idx, mtr_file_path in enumerate(mtr_files, start=1):
        print(f"Reading file {idx} of {len(mtr_files)}: {mtr_file_path}")
        print("Please wait...reading ODF file for QC visualization...")

        try:
            mtr = ThermographHeader()
            mtr.read_odf(mtr_file_path)
        except Exception as e:
            print(f"Failed to read ODF {mtr_file_path}: {e}")
            continue

        orig_df = mtr.data.data_frame
        # orig_df_stored = orig_df.copy()
        orig_df = orig_df.copy()
        orig_df.reset_index(drop=True, inplace=True)
        orig_df = pd.DataFrame(orig_df)

        initial_lat = mtr.event_header.initial_latitude
        initial_lon = mtr.event_header.initial_longitude
        start_datetime = mtr.event_header.start_date_time
        end_datetime = mtr.event_header.end_date_time
        organization = mtr.cruise_header.organization
        list_organization = ["DFO BIO", "FSRS"]

        # Extract temperature and time
        temp = orig_df["TE90_01"].to_numpy()
        sytm = orig_df["SYTM_01"].str.lower().str.strip("'")

        if "QTE90_01" in orig_df.columns:
            qflag = orig_df["QTE90_01"].to_numpy().astype(int)
        else:
            orig_df["QTE90_01"] = np.zeros(len(orig_df), dtype=int)
            qflag = orig_df["QTE90_01"].to_numpy().astype(int)

        try:
            dt = pd.to_datetime(sytm, format="%d-%b-%Y %H:%M:%S.%f")
        except (ValueError, TypeError):
            dt = pd.to_datetime(sytm, errors="coerce")

        # Create a DataFrame with Temperature as the variable and DateTime as the index.
        dt_index = pd.DatetimeIndex(dt)
        df = pd.DataFrame({"Temperature": temp, "qualityflag": qflag}, index=dt_index)
        df["qualityflag"] = np.where(df["Temperature"].isna(), 4, df["qualityflag"])

        if organization == list_organization[0]:
            dt_minutes = df.index.to_series().diff().dt.total_seconds() / 60.0
            temp_rate = df["Temperature"].diff() / dt_minutes
            temp_rate = temp_rate.replace([np.inf, -np.inf], np.nan)
            temp_diff = df["Temperature"].diff()
            df["temp_rate"] = temp_rate
            df["temp_diff"] = temp_diff

            drop_threshold = -0.2  # °C per sample minute (deployment)
            rise_threshold = 0.2  # °C per sample minute (recovery)
            temp_jump_mag = 2.0  # °C jump per sample interval

            rate_arr = temp_rate.to_numpy(dtype=float)
            diff_arr = temp_diff.to_numpy(dtype=float)
            abs_rate, abs_diff = np.abs(rate_arr), np.abs(diff_arr)

            first_ts = cast(pd.Timestamp, dt_index[0])
            last_ts = cast(pd.Timestamp, dt_index[-1])

            best_rate = best_candidate(dt_index, rate_arr < drop_threshold, abs_rate, abs_diff)
            best_jump = best_candidate(dt_index, diff_arr <= -rise_threshold, abs_diff, abs_diff)
            start_in_water = pick_event_time(best_rate, best_jump, first_ts, later_on_tie=False)

            best_rate = best_candidate(dt_index, rate_arr > rise_threshold, abs_rate, abs_diff)
            best_jump = best_candidate(dt_index, diff_arr >= temp_jump_mag, abs_diff, abs_diff)
            end_in_water = pick_event_time(best_rate, best_jump, last_ts, later_on_tie=True)

            if end_in_water <= start_in_water:
                start_in_water = df.index[0]
                end_in_water = df.index[-1]

            ## In Water Mask
            df.loc[df.index < start_in_water, "qualityflag"] = 4
            df.loc[df.index > end_in_water, "qualityflag"] = 4
            in_water_mask = (df.index >= start_in_water) & (df.index <= end_in_water)

            # Seasonal temperature limits
            sst_location = get_surface_temp_profile(initial_lat, initial_lon)
            seasonal_limits1: dict[str, list[float]] = sst_location["SurfaceTemperatureProfile"]
            df["Season"] = df.index.to_series().apply(get_season)
            for season, (tmin, tmax) in seasonal_limits1.items():
                mask_season = df["Season"] == season
                mask_low = df["Temperature"] < tmin
                mask_high = df["Temperature"] > tmax
                mask_3 = in_water_mask & mask_season & (mask_low | mask_high)
                flagged = df.loc[mask_3, ["Season", "Temperature", "qualityflag"]]
                df.loc[mask_3, "qualityflag"] = 3
                if not flagged.empty:
                    print(f"\n🚩 Season: {season}")
                    print(f"Allowed range: {tmin} to {tmax}")
                    print(flagged)

            # Adaptive rolling STD limits for unstable data
            dt_minutes = df.index.to_series().diff().dt.total_seconds() / 60.0
            sample_minutes = dt_minutes.median()
            n_samples = 3
            rolling_minutes = sample_minutes * n_samples
            rolling_window = f"{int(round(rolling_minutes))}min"
            min_periods = n_samples - 1
            df["T_std_adaptive"] = df["Temperature"].rolling(rolling_window, min_periods=min_periods).std()
            base_std_threshold = 2.0
            base_sample_min = 60.0
            stable_std_threshold = base_std_threshold * (sample_minutes / base_sample_min) ** 0.5
            mask_unstable = df["T_std_adaptive"] > stable_std_threshold
            df.loc[mask_unstable, "qualityflag"] = 2
            df.loc[mask_unstable & ~df["qualityflag"].isin([3, 4]), "qualityflag"] = 2

            # Stable data points
            stable_mask = ~mask_unstable & in_water_mask
            df.loc[stable_mask & ~df["qualityflag"].isin([2, 3, 4]), "qualityflag"] = 1

            qc_df = pd.DataFrame(
                {
                    "SYTM_01": dt_index.strftime("'%d-%b-%Y %H:%M:%S.00'").str.upper(),
                    "TE90_01": df["Temperature"].to_numpy(),
                    "QTE90_01": df["qualityflag"].astype(int).to_numpy(),
                }
            )
            if len(qc_df) != len(orig_df):
                raise ValueError(f"Row count mismatch: original={len(orig_df)}, updated={len(qc_df)}")

            # 2. Required columns check
            required_cols = {"SYTM_01", "TE90_01", "QTE90_01"}
            if not required_cols.issubset(orig_df.columns):
                missing = required_cols - set(orig_df.columns)
                raise KeyError(f"Missing required columns in original data: {missing}")

            # 3. Safe column update (preserves everything else)
            orig_df.loc[:, "SYTM_01"] = qc_df["SYTM_01"].astype(str).values
            orig_df.loc[:, "TE90_01"] = qc_df["TE90_01"].values
            orig_df.loc[:, "QTE90_01"] = qc_df["QTE90_01"].values

            # 4. Enforce integer QC flags
            orig_df["QTE90_01"] = orig_df["QTE90_01"].astype(int)

        if organization == list_organization[1]:
            ## In Water Mask
            df.loc[df.index < start_datetime, "qualityflag"] = 4
            df.loc[df.index > end_datetime, "qualityflag"] = 4
            in_water_mask = (df.index >= start_datetime) & (df.index <= end_datetime)

            # Seasonal temperature limits
            sst_location = get_surface_temp_profile(initial_lat, initial_lon)
            seasonal_limits2: dict[str, list[float]] = sst_location["SurfaceTemperatureProfile"]
            df["Season"] = df.index.to_series().apply(get_season)
            for season, (tmin, tmax) in seasonal_limits2.items():
                mask_season = df["Season"] == season
                mask_low = df["Temperature"] < tmin
                mask_high = df["Temperature"] > tmax
                mask_3 = in_water_mask & mask_season & (mask_low | mask_high)
                flagged = df.loc[mask_3, ["Season", "Temperature", "qualityflag"]]
                df.loc[mask_3, "qualityflag"] = 3
                if not flagged.empty:
                    print(f"\n🚩 Season: {season}")
                    print(f"Allowed range: {tmin} to {tmax}")
                    print(flagged)

            # Adaptive rolling STD limits for unstable data
            dt_minutes = df.index.to_series().diff().dt.total_seconds() / 60.0
            sample_minutes = float(dt_minutes.median())
            n_samples = 3
            rolling_minutes = sample_minutes * n_samples
            rolling_window = f"{int(round(rolling_minutes))}min"
            min_periods = n_samples - 1
            df["T_std_adaptive"] = df["Temperature"].rolling(rolling_window, min_periods=min_periods).std()
            base_std_threshold = 6.0
            base_sample_min = 60.0
            stable_std_threshold = base_std_threshold * (sample_minutes / base_sample_min) ** 0.5
            mask_unstable = df["T_std_adaptive"] > stable_std_threshold
            df.loc[mask_unstable, "qualityflag"] = 2
            df.loc[mask_unstable & ~df["qualityflag"].isin([3, 4]), "qualityflag"] = 2

            # Stable data points
            stable_mask = ~mask_unstable & in_water_mask
            df.loc[stable_mask & ~df["qualityflag"].isin([2, 3, 4]), "qualityflag"] = 1

            qc_df = pd.DataFrame(
                {
                    "SYTM_01": dt_index.strftime("'%d-%b-%Y %H:%M:%S.00'").str.upper(),
                    "TE90_01": df["Temperature"].to_numpy(),
                    "QTE90_01": df["qualityflag"].astype(int).to_numpy(),
                }
            )
            if len(qc_df) != len(orig_df):
                raise ValueError(f"Row count mismatch: original={len(orig_df)}, updated={len(qc_df)}")

            # 2. Required columns check
            required_cols = {"SYTM_01", "TE90_01", "QTE90_01"}
            if not required_cols.issubset(orig_df.columns):
                missing = required_cols - set(orig_df.columns)
                raise KeyError(f"Missing required columns in original data: {missing}")

            # 3. Safe column update (preserves everything else)
            orig_df.loc[:, "SYTM_01"] = qc_df["SYTM_01"].astype(str).values
            orig_df.loc[:, "TE90_01"] = qc_df["TE90_01"].values
            orig_df.loc[:, "QTE90_01"] = qc_df["QTE90_01"].values

            # 4. Enforce integer QC flags
            orig_df["QTE90_01"] = orig_df["QTE90_01"].astype(int)

        try:
            mtr.data.data_frame = orig_df
            mtr.add_history()
            mtr.add_to_history(f"REVIEWED AND UPDATED QUALITY CODE FLAGGING BY {qc_operator.upper()}")
            mtr.update_odf()
            file_spec = mtr.generate_file_spec()
            mtr.file_specification = file_spec
            print(f"Writing file {idx} of {len(mtr_files)}: {mtr_file_path}")
            print("Please wait...writing QC ODF file...")
            out_file = Path(out_odf_path) / f"{file_spec}.ODF"
            mtr.write_odf(out_file, version=2.0)
            out_file_csv = Path(out_odf_path) / f"{file_spec}.csv"
            df.to_csv(out_file_csv)
            print(f"QC completed for [{idx}/{len(mtr_files)}]: {mtr_file_path}")
            print(f"Saved [{idx}/{len(mtr_files)}]: {out_file}")
        except Exception as e:
            print(f"Failed writing QC ODF for {mtr_file_path}: {e}")


def main_select_inputs() -> tuple[str | None, str | None, str | None]:
    existing = QApplication.instance()
    app = existing if isinstance(existing, QApplication) else QApplication(sys.argv)
    app.setStyle("Fusion")

    select_inputs = select_metadata_file_and_data_folder.SubWindowOne(review_mode=False)
    select_inputs.show()
    result = DialogResult()

    def on_accept() -> None:
        operator = select_inputs.line_edit_text.strip()
        input_path = select_inputs.input_data_folder
        output_path = select_inputs.output_data_folder
        if not operator or not input_path or not output_path:
            print("❌ Missing required fields.")
            return
        result.operator, result.input, result.output = operator, input_path, output_path
        result.finished = True
        select_inputs.close()

    def on_reject() -> None:
        print("❌ QC cancelled by user.")
        select_inputs.close()

    select_inputs.buttonBox.accepted.connect(on_accept)
    select_inputs.buttonBox.rejected.connect(on_reject)

    while select_inputs.isVisible():
        app.processEvents()
        time.sleep(0.05)

    return (result.input, result.output, result.operator) if result.finished else (None, None, None)


def main():
    input_path, output_path, operator = main_select_inputs()
    wildcard = "*.ODF"
    if not input_path or not output_path or not operator:
        print("QC start aborted: missing input, output, or operator.")
        return
    print(
        "QC Inputs Selected:\n"
        f"  • QC Operator : {operator.strip().title()}\n"
        f"  • Input Path  : {input_path}\n"
        f"  • Output Path : {output_path}"
    )
    qc_ai_thermograph_data(input_path, wildcard, output_path, operator)
    print("Finished batch successfully")
    print("Please Start QC for new batch.")


if __name__ == "__main__":
    main()
