from pathlib import Path

from datashop_toolbox.generate_ctd_qc_overview import render_year

YEARS = range(1993, 1999)
HAS_UP = False
FORCE_RELOAD = True
DATA_DIR = Path("C:/DFO-MPO/Temp/Student_Work/ODF_auto_qc/")
errors: dict[int, str] = {}

for year in YEARS:
    mission = f"BCD{year}667"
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
