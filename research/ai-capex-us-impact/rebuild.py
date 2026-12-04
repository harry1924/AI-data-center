"""Build all numerical exhibits and the editable report in the current deliverable."""
from pathlib import Path
import runpy
from model import main
if __name__=='__main__':
    root=Path(__file__).resolve().parent
    credit_script=root/'data/credit/credit_paths.py'
    if credit_script.is_file():
        runpy.run_path(str(credit_script),run_name='__main__')
    main(root)
    runpy.run_path(str(root/'生成内容稿.py'),run_name='__main__')
