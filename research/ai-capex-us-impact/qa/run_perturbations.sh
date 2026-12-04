#!/usr/bin/env bash
# Usage: qa/run_perturbations.sh published.xlsx /absolute/new-work-directory
set -eu
dir=$(cd "$(dirname "$0")" && pwd)
source_path=$(realpath "$1")
scratch=$(realpath -m "$2")
mkdir -p "$scratch/input" "$scratch/recalculated"
echo "Engine: $(soffice --version)"
echo "Source SHA-256: $(sha256sum "$source_path" | cut -d' ' -f1)"
python "$dir/parameter_perturbations.py" prepare "$source_path" "$scratch/input"
# Run one profile at a time to cap peak resident memory.
for file in "$scratch/input/"*.xlsx; do
    name=$(basename "$file" .xlsx)
    soffice "-env:UserInstallation=file://$scratch/profile-$name" --headless --convert-to xlsx --outdir "$scratch/recalculated" "$file" > "$scratch/$name.engine.log" 2>&1
done
grep 'as a Calc document' "$scratch/"*.engine.log
python "$dir/parameter_perturbations.py" verify "$source_path" "$scratch/recalculated"
