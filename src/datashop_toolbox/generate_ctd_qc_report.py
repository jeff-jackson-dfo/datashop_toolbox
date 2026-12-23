from __future__ import annotations

import base64
import datetime as dt
import math
import pickle
import re
from dataclasses import dataclass, field
from datetime import UTC
from pathlib import Path
from typing import Any, Literal

import gsw
import markdown
import matplotlib
import matplotlib.colors as mcolors
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns

from datashop_toolbox.odfhdr import OdfHeader

matplotlib.use("Agg")

LegendLoc = Literal["lower left", "lower right", "upper left", "upper right"]
PanelSpec = tuple[str, str, str, tuple[float, float], LegendLoc, bool]

OUT_DIR = Path("CTD_Quality_Overview_Files")
FIG_DIR = Path("CTD_Quality_Overview_Figures")

# High-contrast seed colors used first; additional unique colors are generated
# dynamically whenever a mission has more casts than BASE_COLS.
BASE_COLS = [
    "#00FF00",  # Lime
    "#FF0000",  # Red
    "#0000FF",  # Blue
    "#00BFFF",  # DeepSkyBlue
    "#A52A2A",  # Brown
    "#000000",  # Black
    "#FF00FF",  # Fuchsia
    "#FF69B4",  # Hot Pink
    "#FFA500",  # Orange
    "#808000",  # Olive
    "#800080",  # Purple
    "#228B22",  # ForestGreen
]

PARAMETERS = {
    "PRES_01": "pressure",
    "DEPH_01": "pressure",
    "TEMP_01": "temperature",
    "TE90_01": "temperature",
    "CNDC_01": "conductivity",
    "PSAL_01": "salinity",
    "SIGP_01": "sigmaTheta",
    "SIGT_01": "sigmaTheta",
    "DOXY_01": "oxygen_doxy",
    "OSAT_01": "oxygen_osat",
}

OXYGEN_SPECS: tuple[tuple[str, str, str, tuple[float, float]], ...] = (
    ("oxygen_doxy", "Oxygen", "Oxygen (ml/l)", (1.0, 10.0)),
    ("oxygen_osat", "Oxygen-Saturation", "Oxygen Saturation (%)", (70.0, 120.0)),
)


@dataclass
class CtdProfile:
    filename: str
    event_number: str = "NA"
    longitude: float = -63.5
    latitude: float = 44.3
    df: pd.DataFrame = field(default_factory=pd.DataFrame)


def _canonical_name(code: str) -> str:
    upper = code.strip().upper()
    return PARAMETERS.get(upper, upper.lower())


def _null_values_by_column(odf: OdfHeader) -> dict[str, float]:
    nulls: dict[str, float] = {}
    for ph in getattr(odf, "parameter_headers", None) or []:
        code = getattr(ph, "code", None)
        raw_null = getattr(ph, "null_value", None)
        if code is None or raw_null is None:
            continue
        try:
            nulls[_canonical_name(str(code))] = float(str(raw_null).strip().strip("'\""))
        except ValueError:
            continue
    return nulls


def _extract_dataframe(odf: OdfHeader) -> pd.DataFrame:
    df = odf.data.data_frame.copy()
    null_map = _null_values_by_column(odf)
    rename_map: dict[str, str] = {}
    seen: set[str] = set()
    for col in df.columns:
        canon = _canonical_name(str(col))
        if canon not in seen:
            rename_map[col] = canon
            seen.add(canon)
    df = df.rename(columns=rename_map)
    for col in seen:
        series = pd.to_numeric(df[col], errors="coerce")
        arr = np.asarray(series, dtype=float).copy()
        sentinel = null_map.get(col, -99.0)
        mask = np.isclose(arr, sentinel) | np.isclose(arr, -99.0)
        arr[mask] = np.nan
        df[col] = arr
    return df


def _extract_metadata(odf: Any) -> tuple[str, float, float]:
    event_header = getattr(odf, "event_header", None)
    event_no = str(getattr(event_header, "event_number", "NA"))
    lon = float(getattr(event_header, "initial_longitude", -63.5))
    lat = float(getattr(event_header, "initial_latitude", 44.3))
    return event_no, lon, lat


def read_odf_with_toolbox(filepath: Path) -> CtdProfile:
    """Read a DFO ODF file with datashop_toolbox and normalize columns."""
    odf = OdfHeader()
    odf = odf.read_odf(filepath)
    df = _extract_dataframe(odf)
    event_no, lon, lat = _extract_metadata(odf)

    if "salinity" not in df.columns and {"pressure", "temperature", "conductivity"}.issubset(df.columns):
        cond = np.asarray(df["conductivity"], dtype=float)
        temp = np.asarray(df["temperature"], dtype=float)
        pres = np.asarray(df["pressure"], dtype=float)
        sp = np.full(pres.shape, np.nan, dtype=float)
        valid_c = np.isfinite(cond) & np.isfinite(temp) & np.isfinite(pres) & (cond > 0)
        if np.any(valid_c):
            sp[valid_c] = gsw.SP_from_C(cond[valid_c], temp[valid_c], pres[valid_c])
        df["salinity"] = sp

    if "sigmaTheta" not in df.columns and {"pressure", "temperature", "salinity"}.issubset(df.columns):
        sp = np.asarray(df["salinity"], dtype=float)
        temp = np.asarray(df["temperature"], dtype=float)
        pres = np.asarray(df["pressure"], dtype=float)
        sigma0 = np.full(pres.shape, np.nan, dtype=float)
        valid_s = np.isfinite(sp) & np.isfinite(temp) & np.isfinite(pres) & (sp >= 0) & (pres >= -10)
        if np.any(valid_s):
            sa = gsw.SA_from_SP(sp[valid_s], pres[valid_s], lon, lat)
            ct = gsw.CT_from_t(sa, temp[valid_s], pres[valid_s])
            sigma0[valid_s] = gsw.sigma0(sa, ct)
        df["sigmaTheta"] = sigma0

    if "conductivity" not in df.columns and {"pressure", "temperature", "salinity"}.issubset(df.columns):
        sal = np.asarray(df["salinity"], dtype=float)
        temp = np.asarray(df["temperature"], dtype=float)
        pres = np.asarray(df["pressure"], dtype=float)
        cond = np.full(pres.shape, np.nan, dtype=float)
        valid_c = np.isfinite(sal) & np.isfinite(temp) & np.isfinite(pres) & (sal >= 0) & (pres >= -10)
        if np.any(valid_c):
            # Convert mS/cm from gsw.C_from_SP to S/m to match the 0.02 jump threshold
            cond[valid_c] = gsw.C_from_SP(sal[valid_c], temp[valid_c], pres[valid_c]) / 10.0
        df["conductivity"] = cond

    return CtdProfile(
        filename=filepath.name,
        event_number=event_no,
        longitude=lon,
        latitude=lat,
        df=df,
    )


def _find_odf_files(data_dir: Path, mission: str, suffix: str) -> list[Path]:
    pattern = re.compile(rf"CTD_{mission}.*_{suffix}\.ODF$", re.IGNORECASE)
    if not data_dir.exists():
        return []
    return sorted(p for p in data_dir.iterdir() if p.is_file() and pattern.search(p.name))


def _load_or_cache(
    year: int,
    mission: str,
    suffix: str,
    cache_path: Path,
    data_dir: Path,
    force_reload: bool = False,
) -> tuple[list[CtdProfile], list[str]]:
    logs: list[str] = []
    if not force_reload and cache_path.exists():
        with cache_path.open("rb") as f:
            profiles = pickle.load(f)
        logs.append(f"CTD {suffix} profiles loaded from cache (`{cache_path.name}`).")
        return profiles, logs

    files = _find_odf_files(data_dir, mission, suffix)
    logs.append(f"Found {len(files)} `{suffix}` ODF file(s) for {year}.")
    profiles = [read_odf_with_toolbox(p) for p in files]
    if files:
        with cache_path.open("wb") as f:
            pickle.dump(profiles, f)
    return profiles, logs


def _unique_hex_colors(count: int) -> list[str]:
    """Return `count` distinct hex colors without cycling/reusing entries."""
    colors: list[str] = [c.upper() for c in BASE_COLS[:count]]
    used: set[str] = set(colors)

    # Golden-angle hue stepping with varied saturation/value keeps adjacent
    # profiles visually distinct even for missions with 20-100+ casts.
    golden_ratio = 0.618033988749895
    sv_tiers = (
        (0.88, 0.78),
        (0.62, 0.92),
        (0.95, 0.56),
        (0.48, 0.72),
    )
    step = 0
    while len(colors) < count:
        hue = (0.11 + step * golden_ratio) % 1.0
        sat, val = sv_tiers[step % len(sv_tiers)]
        r, g, b = mcolors.hsv_to_rgb((hue, sat, val))
        rgb: tuple[float, float, float] = (float(r), float(g), float(b))
        hex_color = mcolors.to_hex(rgb).upper()
        step += 1
        if hex_color not in used:
            used.add(hex_color)
            colors.append(hex_color)
    return colors


def _palette_for_profiles(profiles: list[CtdProfile]) -> dict[str, str]:
    unique_names = list(dict.fromkeys(prof.filename for prof in profiles))
    colors = _unique_hex_colors(len(unique_names))
    return dict(zip(unique_names, colors, strict=True))


def _nice_tenth_step(span: float) -> float:
    """Round `span / 10` to the nearest clean 1/2/5 * 10^k increment."""
    raw = span / 10.0
    if raw <= 0.0 or not math.isfinite(raw):
        return 1.0
    exponent = math.floor(math.log10(raw))
    base = 10.0**exponent
    candidates = (1.0 * base, 2.0 * base, 5.0 * base, 10.0 * base)
    return min(candidates, key=lambda c: abs(c - raw))


def _compute_padded_limits(
    values: np.ndarray,
    fallback: tuple[float, float],
    pad_fraction: float = 0.05,
    clamp_min: float | None = None,
) -> tuple[tuple[float, float], np.ndarray]:
    """Return rounded (low, high) limits and 11 tick positions (~1/10 scale steps)."""
    finite = values[np.isfinite(values)]
    if finite.size == 0:
        low, high = fallback
    else:
        vmin = float(np.min(finite))
        vmax = float(np.max(finite))
        span = vmax - vmin
        pad = max(abs(vmin) * pad_fraction, 0.5) if span == 0.0 else span * pad_fraction
        low = vmin - pad
        high = vmax + pad

    if clamp_min is not None:
        low = clamp_min

    step = _nice_tenth_step(high - low)
    if clamp_min is not None:
        snapped_low = clamp_min
    else:
        snapped_low = round(math.floor(low / step + 1e-9) * step, 10)
    snapped_high = round(math.ceil(high / step - 1e-9) * step, 10)
    if snapped_high <= snapped_low:
        snapped_high = round(snapped_low + 10.0 * step, 10)

    n_steps = max(1, int(round((snapped_high - snapped_low) / step)))
    ticks = np.round(snapped_low + np.arange(n_steps + 1, dtype=float) * step, 10)
    return (snapped_low, float(ticks[-1])), ticks


def _has_finite_column(profiles: list[CtdProfile], col_name: str) -> bool:
    for prof in profiles:
        if col_name in prof.df.columns and "pressure" in prof.df.columns:
            vals = np.asarray(prof.df[col_name], dtype=float)
            pres = np.asarray(prof.df["pressure"], dtype=float)
            if np.any(np.isfinite(vals) & np.isfinite(pres)):
                return True
    return False


def _plot_profile_panel(
    profiles: list[CtdProfile],
    var_name: str,
    xlabel: str,
    title: str,
    default_xlim: tuple[float, float],
    legend_loc: LegendLoc,
    fig_path: Path,
    check_cond_jumps: bool = False,
) -> tuple[bool, list[int], list[str]]:
    flagged: list[int] = []
    notes: list[str] = []
    printed_note = False
    frames: list[pd.DataFrame] = []

    for i, prof in enumerate(profiles):
        if var_name not in prof.df.columns or "pressure" not in prof.df.columns:
            continue
        x_vals = np.asarray(prof.df[var_name], dtype=float)
        p_vals = np.asarray(prof.df["pressure"], dtype=float)
        valid = np.isfinite(x_vals) & np.isfinite(p_vals)
        if not np.any(valid):
            continue

        x_clean = x_vals[valid]
        p_clean = p_vals[valid]

        if check_cond_jumps and x_clean.size >= 2:
            diffs = np.diff(x_clean)
            if np.any(np.abs(diffs) > 0.02):
                if not printed_note:
                    notes.append(
                        f"Conductivity for Event Number {prof.event_number} needs visual "
                        "inspection because at least one point differed by more than 0.02 "
                        "from the previous value."
                    )
                    printed_note = True
                flagged.append(i)

        sub = pd.DataFrame(
            {
                var_name: x_clean,
                "pressure": p_clean,
                "filename": prof.filename,
            }
        )
        frames.append(sub)

    if not frames:
        return False, flagged, notes

    combined = pd.concat(frames, ignore_index=True)
    palette = _palette_for_profiles(profiles)
    xlim, xticks = _compute_padded_limits(
        np.asarray(combined[var_name], dtype=float),
        fallback=default_xlim,
    )
    ylim, yticks = _compute_padded_limits(
        np.asarray(combined["pressure"], dtype=float),
        fallback=(0.0, 100.0),
        clamp_min=0.0,
    )

    sns.set_theme(style="ticks", context="talk")
    fig, ax = plt.subplots(figsize=(20, 15))
    sns.lineplot(
        data=combined,
        x=var_name,
        y="pressure",
        hue="filename",
        palette=palette,
        linewidth=2.5,
        sort=False,
        estimator=None,
        ax=ax,
    )
    ax.legend(loc=legend_loc, fontsize=12, frameon=False, title=None, ncol=1)

    ax.set_xlim(*xlim)
    ax.set_xticks(xticks)
    ax.set_ylim(ylim[1], 0.0)
    ax.set_yticks(yticks)
    ax.set_xlabel(xlabel, fontsize=20)
    ax.set_ylabel("Pressure", fontsize=20)
    ax.set_title(title, fontsize=24)
    ax.tick_params(labelsize=18)

    fig.tight_layout()
    fig.savefig(fig_path, dpi=100)
    plt.close(fig)
    return True, flagged, notes


def _plot_ts(
    profiles: list[CtdProfile],
    mission: str,
    fig_path: Path,
) -> tuple[bool, list[str]]:
    notes: list[str] = []
    frames: list[pd.DataFrame] = []
    valid_t: list[np.ndarray] = []
    valid_s: list[np.ndarray] = []

    for i, prof in enumerate(profiles):
        if not {"temperature", "salinity"}.issubset(prof.df.columns):
            continue
        t = np.asarray(prof.df["temperature"], dtype=float)
        s = np.asarray(prof.df["salinity"], dtype=float)

        valid_t.append(t[(t > -2) & (t < 30)])
        valid_s.append(s[(s > 0) & (s < 36)])

        bad = np.where(s < 0)[0]
        if bad.size > 0:
            idx_str = ", ".join(str(int(k)) for k in bad)
            notes.append(f"Event {i + 1} has suspect salinity values at indices: {idx_str}")

        keep = (s >= 0) & (s > 30) & np.isfinite(t)
        if np.any(keep):
            frames.append(
                pd.DataFrame(
                    {
                        "salinity": s[keep],
                        "temperature": t[keep],
                        "filename": prof.filename,
                    }
                )
            )

    if not frames:
        return False, notes

    t_all = np.concatenate(valid_t) if valid_t else np.array([0.0, 15.0])
    s_all = np.concatenate(valid_s) if valid_s else np.array([30.0, 35.0])
    t_lim, t_ticks = _compute_padded_limits(t_all, fallback=(0.0, 15.0))
    s_lim, s_ticks = _compute_padded_limits(s_all[s_all > 30], fallback=(30.0, 35.0))

    sns.set_theme(style="ticks", context="talk")
    fig, ax = plt.subplots(figsize=(20, 15))

    s_grid, t_grid = np.meshgrid(
        np.linspace(s_lim[0], s_lim[1], 100),
        np.linspace(t_lim[0], t_lim[1], 100),
    )
    sigma_grid = gsw.sigma0(s_grid, t_grid)
    cs = ax.contour(s_grid, t_grid, sigma_grid, colors="0.7", linestyles="--", linewidths=1.0)
    ax.clabel(cs, fmt="%.1f", fontsize=12)

    combined = pd.concat(frames, ignore_index=True)
    palette = _palette_for_profiles(profiles)
    sns.scatterplot(
        data=combined,
        x="salinity",
        y="temperature",
        hue="filename",
        palette=palette,
        edgecolor="black",
        s=45,
        linewidth=0.6,
        legend="full",
        ax=ax,
    )
    leg = ax.legend(
        loc="upper left",
        bbox_to_anchor=(1.02, 1.0),
        borderaxespad=0.0,
        fontsize=12,
        frameon=False,
        title=None,
        ncol=1,
        markerscale=1.4,
    )
    if leg is not None:
        for handle in leg.legend_handles:
            if handle is not None:
                handle.set_alpha(1.0)

    ax.set_xlim(*s_lim)
    ax.set_xticks(s_ticks)
    ax.set_ylim(*t_lim)
    ax.set_yticks(t_ticks)
    ax.set_xlabel("Salinity", fontsize=20)
    ax.set_ylabel("Temperature", fontsize=20)
    ax.set_title(f"TS Diagrams for all {mission} CTD Down Profiles", fontsize=24)
    ax.tick_params(labelsize=18)

    fig.tight_layout()
    fig.savefig(fig_path, dpi=100, bbox_inches="tight")
    plt.close(fig)
    return True, notes


def _embed_images_base64(html_body: str, base_dir: Path) -> str:
    def repl(match: re.Match[str]) -> str:
        src = match.group(1)
        img_path = (base_dir / src).resolve()
        if not img_path.exists():
            return match.group(0)
        b64 = base64.b64encode(img_path.read_bytes()).decode("ascii")
        return f'src="data:image/png;base64,{b64}"'

    return re.sub(r'src="([^"]+\.png)"', repl, html_body)


def render_year(
    year: int,
    mission: str,
    has_up: bool = False,
    data_dir: Path = Path("C:/"),
    out_dir: Path = OUT_DIR,
    fig_dir: Path = FIG_DIR,
    force_reload: bool = False,
) -> tuple[list[int], list[int]]:
    out_dir = data_dir / out_dir
    fig_dir = data_dir / fig_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    fig_dir.mkdir(parents=True, exist_ok=True)

    current_datetime = dt.datetime.now(tz=UTC)
    md_parts: list[str] = [
        f"# {mission} CTD Quality Check",
        "",
        "**Author:** Jeff Jackson  ",
        f"**Date:** {current_datetime:%d-%b-%Y}",
        "",
        "## Load the CTD data",
        "",
    ]

    down_cache = out_dir / f"{mission}_CTD_Down.pkl"
    down_profs, down_logs = _load_or_cache(
        year,
        mission,
        "DN",
        down_cache,
        data_dir,
        force_reload=force_reload,
    )
    md_parts.extend(down_logs)

    if has_up:
        up_cache = out_dir / f"{mission}_CTD_Up.pkl"
        up_profs, up_logs = _load_or_cache(
            year,
            mission,
            "UP",
            up_cache,
            data_dir,
            force_reload=force_reload,
        )
        md_parts.extend(up_logs)
    else:
        up_profs = []
        md_parts.append("Skipping CTD up profiles (`has_up` is `False`).")

    profs_to_check_down: list[int] = []
    profs_to_check_up: list[int] = []

    panels: list[PanelSpec] = [
        ("Temperature", "temperature", "Temperature", (0.0, 20.0), "lower right", False),
        ("Conductivity", "conductivity", "Conductivity", (2.0, 5.0), "lower left", True),
        ("SigmaTheta", "sigmaTheta", "SigmaTheta", (23.0, 26.0), "lower left", False),
    ]

    all_profs = [*down_profs, *up_profs]
    active_oxygen_panels: list[PanelSpec] = [
        (label, var, xlabel, default_xlim, "lower left", False)
        for var, label, xlabel, default_xlim in OXYGEN_SPECS
        if _has_finite_column(all_profs, var)
    ]
    if active_oxygen_panels:
        panels.extend(active_oxygen_panels)
    else:
        panels.append(("Oxygen", "oxygen_doxy", "Oxygen (ml/l)", (1.0, 10.0), "lower left", False))

    for label, var, xlabel, xlim, loc, check_cond in panels:
        heading = label.replace("-", " ")
        title_param = xlabel if var in {"oxygen_doxy", "oxygen_osat"} else heading
        fig_name = f"{mission}-{label}-Down-Profiles-1.png"
        plotted, flagged, notes = _plot_profile_panel(
            down_profs,
            var,
            xlabel,
            f"Plot of all {mission} CTD Down Profiles for {title_param}",
            xlim,
            loc,
            fig_dir / fig_name,
            check_cond_jumps=check_cond,
        )
        if check_cond:
            profs_to_check_down.extend(flagged)
        md_parts.extend(["", f"## {heading} Down Profiles", "", *notes])
        if plotted:
            md_parts.append(f"![{heading} Down Profiles](../{fig_dir.name}/{fig_name})")
        else:
            md_parts.append(f"No valid data available to plot for {title_param} (Down profiles); figure omitted.")

        if has_up and up_profs:
            up_fig_name = f"{mission}-{label}-Up-Profiles-1.png"
            up_plotted, up_flagged, up_notes = _plot_profile_panel(
                up_profs,
                var,
                xlabel,
                f"Plot of all {mission} CTD Up Profiles for {title_param}",
                xlim,
                loc,
                fig_dir / up_fig_name,
                check_cond_jumps=check_cond,
            )
            if check_cond:
                profs_to_check_up.extend(up_flagged)
            md_parts.extend(["", f"## {heading} Up Profiles", "", *up_notes])
            if up_plotted:
                md_parts.append(f"![{heading} Up Profiles](../{fig_dir.name}/{up_fig_name})")
            else:
                md_parts.append(f"No valid data available to plot for {title_param} (Up profiles); figure omitted.")

    if down_profs:
        ts_name = f"{mission}-TS-Plot-1.png"
        ts_plotted, ts_notes = _plot_ts(down_profs, mission, fig_dir / ts_name)
        md_parts.extend(["", "## TS Plot", "", *ts_notes])
        if ts_plotted:
            md_parts.append(f"![TS Plot](../{fig_dir.name}/{ts_name})")
        else:
            md_parts.append("No valid data available to plot for TS Diagram (Down profiles); figure omitted.")

    md_text = "\n".join(md_parts) + "\n"
    md_file = out_dir / f"{mission}_CTD_QC.md"
    md_file.write_text(md_text, encoding="utf-8")

    body = markdown.markdown(md_text, extensions=["tables", "fenced_code"])
    body = _embed_images_base64(body, out_dir)
    html_doc = (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        f"<title>{mission} CTD Quality Check</title>\n"
        "<style>"
        "body{font-family:sans-serif;max-width:1200px;margin:2rem auto;padding:0 1rem;}"
        "img{max-width:100%;height:auto;}"
        "</style>\n"
        "</head>\n"
        "<body>\n"
        f"{body}\n"
        "</body>\n"
        "</html>\n"
    )
    html_file = out_dir / f"{mission}_CTD_QC.html"
    html_file.write_text(html_doc, encoding="utf-8")

    return profs_to_check_down, profs_to_check_up


def main():

    YEARS = range(2026, 2027)
    HAS_UP = True
    FORCE_RELOAD = True
    DATA_DIR = Path("C:/DFO-MPO/DEV/Data/2026/JC291/CTD/DATASHOP_PROCESSING/Step_8_Final_Metadata_Update/")
    errors: dict[int, str] = {}

    for year in YEARS:
        mission = "JC291"
        print(f"Rendering {mission} (has_up = {HAS_UP}, force_reload = {FORCE_RELOAD})...")
        try:
            render_year(
                year=year,
                mission=mission,
                has_up=HAS_UP,
                data_dir=DATA_DIR,
                force_reload=FORCE_RELOAD,
            )
        except Exception as exc:
            errors[year] = str(exc)
            print(f"Failed for {year}: {exc}")

    if errors:
        print("\nSummary of failed years:")
        for yr, msg in errors.items():
            print(f"  {yr}: {msg}")
    else:
        print("\nAll years rendered without error.")


if __name__ == "__main__":
    main()
