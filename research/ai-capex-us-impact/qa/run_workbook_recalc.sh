#!/usr/bin/env bash
# Usage: qa/run_workbook_recalc.sh published.xlsx /absolute/new-work-directory
set -eu
dir=$(cd "$(dirname "$0")" && pwd)
source_path=$(realpath "$1")
scratch=$(realpath -m "$2")
mkdir -p "$scratch/input" "$scratch/recalculated"
cache_free="$scratch/input/$(basename "$source_path")"
recalculated="$scratch/recalculated/$(basename "$source_path")"
echo "Engine: $(soffice --version)"
echo "Source SHA-256: $(sha256sum "$source_path" | cut -d' ' -f1)"
python "$dir/clear_formula_cache.py" "$source_path" "$cache_free"
if ! soffice "-env:UserInstallation=file://$scratch/profile" --headless --convert-to xlsx --outdir "$scratch/recalculated" "$cache_free" > "$scratch/engine.log" 2>&1; then
    cat "$scratch/engine.log" >&2
    exit 1
fi
test -s "$recalculated"
grep 'as a Calc document' "$scratch/engine.log" || cat "$scratch/engine.log"
python "$dir/compare_recalc.py" "$source_path" "$recalculated"
