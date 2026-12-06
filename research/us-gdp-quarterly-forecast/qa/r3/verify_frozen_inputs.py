"""Verify R3 leaves the previously accepted model inputs and outputs unchanged."""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
BASE = 'bd2d792b758a40e78fece89612d39078346095b5'
PREFIX = 'research/us-gdp-quarterly-forecast/'

def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)

data_files = list(filter(None, git('ls-tree', '--full-tree', '-r', '-z', '--name-only', BASE, PREFIX+'data/').decode().split('\0')))
assert data_files
for name in data_files:
    live = ROOT / name.removeprefix(PREFIX)
    assert live.read_bytes() == git('show', f'{BASE}:{name}'), name
print(f'{len(data_files)} original inputs, parameters, and data deliverables match the reviewed commit byte for byte.')
