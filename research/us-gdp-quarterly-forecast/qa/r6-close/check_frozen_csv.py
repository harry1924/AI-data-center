"""Proof that the visual revision leaves all 141 reviewed data files unchanged."""
from hashlib import sha256
from pathlib import Path
from subprocess import check_output

ref = '6f3aa45b36b62ba54f2cf18ad69e04a575d9edf1'
prefix = 'research/us-gdp-quarterly-forecast/data/'
project = Path(__file__).resolve().parents[2]
repo = Path(check_output(['git','-C',project,'rev-parse','--show-toplevel'],text=True).strip())
paths = check_output(['git','-C',repo,'ls-tree','-r','--full-tree','--name-only',ref,prefix],text=True).splitlines()
paths = [name for name in paths if name.endswith('.csv')]
assert len(paths) == 141,len(paths)
for name in paths:
    before = check_output(['git','-C',repo,'show',f'{ref}:{name}'])
    after = (repo/name).read_bytes()
    assert before == after,name
    print(sha256(after).hexdigest(),name)
print(len(paths),'data CSVs byte identical to',ref)
