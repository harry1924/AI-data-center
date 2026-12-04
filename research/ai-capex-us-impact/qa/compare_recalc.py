"""Compare formula caches with an independently recalculated XLSX.

Every formula cell in every worksheet is discovered from the source workbook.
Literal =NA() is the sole permitted calculated error. Confirm retained formulas
and actual recalculated values, including the two A01 ranges specifically.
"""
from argparse import ArgumentParser
from itertools import zip_longest
from pathlib import Path
import math
import re

from openpyxl import load_workbook

EXPLICIT_NA = re.compile(r"=\s*(?:_xlfn\.)?NA\s*\(\s*\)\s*", re.IGNORECASE)
BORROWER_SHEET = "贷款压力示例"

def compare(before_path, after_path):
    workbooks = [
        load_workbook(path, data_only=data_only, read_only=True)
        for path, data_only in [(before_path, False), (before_path, True),
                                (after_path, False), (after_path, True)]
    ]
    before_f, before, after_f, after = workbooks
    failures = []
    counts = dict(formulas=0, numerical=0, missing=0, other=0)
    largest = 0.0
    details = {}
    try:
        if before_f.sheetnames != after_f.sheetnames:
            failures.append(("worksheet order / membership changed", before_f.sheetnames, after_f.sheetnames))
        for name in before_f.sheetnames:
            if name not in after_f:
                continue
            sheet_counts = dict.fromkeys(counts, 0)
            for rows in zip_longest(*(book[name].iter_rows() for book in workbooks), fillvalue=()):
                for original_f, old, actual_f, actual in zip_longest(*rows):
                    if getattr(original_f, "data_type", "") != "f":
                        if getattr(actual_f, "data_type", "") == "f":
                            failures.append((name, actual_f.coordinate, "unexpected formula"))
                        continue
                    addr = original_f.coordinate
                    formula = original_f.value
                    a, b = getattr(old, "value", None), getattr(actual, "value", None)
                    old_error = getattr(old, "data_type", "") == "e"
                    new_error = getattr(actual, "data_type", "") == "e"
                    sheet_counts["formulas"] += 1
                    if getattr(actual_f, "data_type", "") != "f":
                        failures.append((name, addr, "formula did not survive recalculation", formula, b))
                    if isinstance(formula, str) and EXPLICIT_NA.fullmatch(formula):
                        sheet_counts["missing"] += 1
                        if not (old_error and new_error and a == b == "#N/A"):
                            failures.append((name, addr, "expected true #N/A", a, b))
                    elif old_error or new_error or a is None or b is None:
                        failures.append((name, addr, "unexpected absent result or error", formula, a, b))
                    elif (isinstance(a, (int, float)) and not isinstance(a, bool)
                          and isinstance(b, (int, float)) and not isinstance(b, bool)):
                        sheet_counts["numerical"] += 1
                        largest = max(largest, abs(a - b))
                        if not math.isfinite(a) or not math.isfinite(b) or not math.isclose(a, b, rel_tol=1e-11, abs_tol=1e-11):
                            failures.append((name, addr, "numerical discrepancy", a, b))
                    else:
                        sheet_counts["other"] += 1
                        if type(a) != type(b) or a != b:
                            failures.append((name, addr, "non-numerical discrepancy", a, b))
                    if name == BORROWER_SHEET and re.fullmatch(r"[UV][3-7]", addr):
                        details[addr] = (a, b)
            if sheet_counts["formulas"]:
                print(f"{name}: {sheet_counts}")
                for key, value in sheet_counts.items():
                    counts[key] += value
        expected = {f"{col}{row}" for col in "UV" for row in range(3, 8)}
        if set(details) != expected:
            failures.append(("A01 expected formula cells missing", sorted(expected - set(details))))
        for address, (cache, engine) in sorted(details.items()):
            print(f"A01 {BORROWER_SHEET}!{address}: workbook={cache!r}, recalculated={engine!r}")
        print(f"All formula worksheets: {counts}; max absolute numerical discrepancy: {largest:.17g}")
        print(f"Failures: {len(failures)}")
        for failure in failures[:50]:
            print(failure)
        return not failures
    finally:
        for book in workbooks:
            book.close()

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    arguments = parser.parse_args()
    raise SystemExit(0 if compare(arguments.before, arguments.after) else 1)
