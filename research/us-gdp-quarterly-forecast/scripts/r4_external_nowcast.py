"""Extract release-specific GDPNow component contributions from the frozen workbook."""
import csv
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook


ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/nowcast_raw/r4"
SOURCE = "https://www.atlantafed.org/research-and-data/data/gdpnow"
DATES = {datetime(2026, 11, 25), datetime(2026, 11, 27), datetime(2026, 12, 1)}
COMPONENTS = ("GDP", "PCE", "equipment", "IP", "nonres_structures",
              "residential", "government", "net_exports", "inventory")


def extract_nyfed():
    base = "https://www.newyorkfed.org/medialibrary/Research/Interactives/Data/NowCast/data"
    release_dates = {"27-Nov": "2026-11-27", "4-Dec": "2026-12-04"}
    fields = ("quarter", "vintage_date_et", "nowcast_saar_pct",
              "bound80_lower", "bound80_upper", "bound50_lower", "bound50_upper",
              "source_url")
    with (ROOT / "data/r4_nyfed_nowcast.csv").open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(fields)
        for quarter in ("2026Q4", "2027Q1"):
            with (RAW / f"nyfed_{quarter}.csv").open(newline="") as source:
                for row in csv.DictReader(source):
                    if (row["Update"] in release_dates and row["Nowcast"]
                            and not row["Data Series"]):
                        writer.writerow([quarter, release_dates[row["Update"]], row["Nowcast"],
                                         row["80_lb"], row["80_ub"], row["50_lb"], row["50_ub"],
                                         f"{base}/{quarter}.csv"])


def main():
    wb = load_workbook(RAW / "gdpnow.xlsx", data_only=True, read_only=True)
    records = []
    for row, cells in enumerate(wb["TableCont"].iter_rows(max_row=16, values_only=True), 1):
        date, label, *values = cells
        if row == 3 or (row > 3 and date in DATES):
            is_gdp_release = row == 3
            values = values[:len(COMPONENTS)]
            assert all(isinstance(value, (int, float)) for value in values)
            residual = values[0] - sum(values[1:])
            assert abs(residual) < 0.02
            records.append([date.date().isoformat(), "2026Q3" if is_gdp_release else "2026Q4",
                            "BEA_second" if is_gdp_release else "Atlanta_GDPNow",
                            label, *values, residual, f"TableCont!A{row}:K{row}", SOURCE])
    assert len(records) == 4
    wb.close()
    with (ROOT / "data/r4_external_nowcast_bridge.csv").open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["vintage_date_et", "quarter", "series", "release_context",
                         "GDP_saar_pct", *(f"{field}_pp" for field in COMPONENTS[1:]),
                         "rounding_residual_pp", "workbook_range", "source_url"])
        writer.writerows(records)
    extract_nyfed()


if __name__ == "__main__":
    main()
