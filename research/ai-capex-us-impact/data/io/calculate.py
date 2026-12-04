"""Published BEA domestic industry-by-commodity requirements applied to capital proxies."""
import csv
import io
import zipfile
from functools import lru_cache
from pathlib import Path
from urllib.request import urlretrieve

import numpy as np
import openpyxl

HERE = Path(__file__).resolve().parent
SOURCES = {
    'bea_ar': 'https://apps.bea.gov/industry/release/zip/MAKE-USE-IMPORTS%20%28AFTER%20REDEFINITIONS%29.zip',
    'bea_req': 'https://apps.bea.gov/industry/release/zip/TOTAL%20AND%20DOMESTIC%20REQUIREMENTS.zip',
    'bea_dir': 'https://apps.bea.gov/industry/release/zip/DIRECT%20REQUIREMENTS%20AND%20MARKET%20SHARE%20MATRICES.zip',
    'bls_emp': 'https://www.bls.gov/emp/emp-requirements/emp-requirements.zip',
}

ASSETS = {
    'structure': ('F02S00', ('2332A0',), 15, '23'),
    'server': ('F02E00', ('334111',), 58, '334'),
    'storage_and_peripherals': ('F02E00', ('334112', '334118'), 58, '334'),
    'network': ('F02E00', ('334220',), 59, '334'),
    'power_structure': ('F02S00', ('233240',), 15, '23'),
    'power_equipment': ('F02E00', ('335311', '335312', '335313', '335314'), 66, '335'),
    'software': ('F02N00', ('511200', '541511'), None, None),
    'research': ('F02N00', ('541700',), 115, None),
}

def key(value):
    return str(value).strip()

def number(value):
    # BEA workbooks omit displayed zero values. Abort on any unexpected mark.
    if value is None or value == '...':
        return 0.0
    return float(value)

@lru_cache(None)
def member(source, name):
    path = HERE / f'{source}.zip'
    if not path.exists():
        urlretrieve(SOURCES[source], path)
    with zipfile.ZipFile(path) as archive:
        return archive.read(name)

@lru_cache(None)
def sheet(source, name, year):
    wb = openpyxl.load_workbook(io.BytesIO(member(source, name)), read_only=True, data_only=True)
    rows = tuple(wb[str(year)].values)
    wb.close()
    return rows

def indexes(values, offset):
    return {key(value): i for i, value in enumerate(values) if i >= offset and value is not None}

def table_rows(rows, offset):
    return {key(row[0]): row for row in rows[offset:] if row[0] is not None and row[1] is not None}

def fetch_coefficients(year, detail):
    level = 'Detail' if detail else 'Summary'
    use = sheet('bea_ar', f'IOUse_After_Redefinitions_PRO_{level}.xlsx', year)
    imports = sheet('bea_ar', f'ImportMatrices_After_Redefinitions_{level}.xlsx', year)
    req = sheet('bea_req', f'IxC_Domestic_{level}.xlsx', year)
    share = sheet('bea_dir', f'IxC_MS_{level}.xlsx', year)
    req_header = 4 if detail else 5
    req_starts = 5 if detail else 7
    use_header = 5
    use_starts = 6 if detail else 7
    req_idx = indexes(req[req_header], 2)
    share_idx = indexes(share[use_header], 2)
    use_idx = indexes(use[use_header], 2)
    codes = tuple(c for c in req_idx if c in share_idx and c != 'T001')
    # Restrict industries to matched positive gross output rows.
    allowed = table_rows(share, use_starts)
    req_rows = table_rows(req, req_starts)
    go = next(r for r in use if r[1] == 'Total Industry Output')
    va = next(r for r in use if r[1] == 'Total Value Added')
    comp = next(r for r in use if r[1] == 'Compensation of employees')
    industries = tuple(c for c in req_rows if c in allowed and c in use_idx and number(go[use_idx[c]]) > 0)
    ratios = np.array([[number(row[use_idx[c]]) / number(go[use_idx[c]]) for c in industries] for row in (va, comp)])
    domestic = np.array([[number(req_rows[c][req_idx[k]]) for k in codes] for c in industries])
    first = np.array([[number(allowed[c][share_idx[k]]) for k in codes] for c in industries])
    assert np.max(np.minimum(np.abs(first.sum(axis=0) - 1), np.abs(first.sum(axis=0)))) < 0.01
    uses = table_rows(use, use_starts)
    import_rows = table_rows(imports, use_starts)
    fd = indexes(use[6] if not detail else use[5], 2)
    return codes, industries, ratios, domestic, first, uses, import_rows, fd

def calculate(year, detail, asset, final_col, asset_codes, bls_sect=None):
    (codes, industries, ratios, domestic, first, use, imports, fd) = fetch_coefficients(year, detail)
    slot = fd[final_col]
    gross = np.array([number(use[c][slot]) for c in asset_codes])
    imported = np.array([number(imports[c][slot]) for c in asset_codes])
    assert np.all(imported >= 0) and np.all(imported <= gross)
    total = gross.sum()
    producer_vector = np.zeros(len(codes))
    for i, c in enumerate(asset_codes):
        producer_vector[codes.index(c)] = (gross[i] - imported[i]) / total
    tx = domestic @ producer_vector
    dx = first @ producer_vector
    value, compensation = ratios @ tx
    direct, direct_comp = ratios @ dx
    output_ratio = tx.sum()
    job_ratio = ''
    if bls_sect:
        # 2025 current USD BLS jobs per million 2025 USD of domestic commodity final demand.
        ratios_bls = np.loadtxt(io.BytesIO(member('bls_emp','Nominal_DOMEmpReq/NOMINAL_DOMEMPREQ_2025.csv')), delimiter=',', skiprows=1)
        job_ratio = ratios_bls[:,bls_sect].sum() * 1000 * producer_vector.sum()
    row = {
        'year': year, 'resolution': 'detail' if detail else 'summary', 'asset':asset,
        'commodity_codes':';'.join(asset_codes),'final_use':final_col,
        'gross_source_millions_usd':total,'direct_import_source_millions_usd':imported.sum(),
        'direct_import_share': imported.sum()/total,
        'domestic_intermediate_import_residual_share':1-imported.sum()/total-value,
        'domestic_va_share': value, 'first_producer_va_share':direct,
        'upstream_domestic_va_share':value-direct,'employee_comp_share':compensation,
        'first_producer_employee_comp_share':direct_comp,'domestic_gross_output_ratio':output_ratio,
        'bls_jobs_per_million_2025_usd_proxy':job_ratio,
    }
    vectors = zip([year]*len(industries),[asset]*len(industries),industries,tx,dx,ratios[0],ratios[1])
    return row, list(vectors)

if __name__ == '__main__':
    numerics = []
    vectors = []
    for asset,(f,detail_codes,bls,summary_code) in ASSETS.items():
        years = [(2017,True,f,detail_codes)]
        if summary_code is not None:
            summary_f = {'F02S00':'Nonresidential private fixed investment in structures',
                         'F02E00':'Nonresidential private fixed investment in equipment',
                         'F02N00':'Nonresidential private fixed investment in intellectual property products'}[f]
            years.append((2025,False,summary_f,(summary_code,)))
        for year,detail,fd,codes in years:
            line, rows = calculate(year,detail,asset,fd,codes,bls)
            numerics.append(line)
            vectors.extend(rows)
    for asset,(code,bls) in {'software_publisher':('511',94),'software_custom':('5415',113)}.items():
        line,rows=calculate(2025,False,asset,'Nonresidential private fixed investment in intellectual property products',(code,),bls)
        numerics.append(line)
        vectors.extend(rows)
    for asset,(codes,bls) in {'software_publisher':(('511200',),94),'software_custom':(('541511',),113)}.items():
        line,rows=calculate(2017,True,asset,'F02N00',codes,bls)
        numerics.append(line)
        vectors.extend(rows)
    with (HERE/'asset_shares.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(numerics[0]))
        writer.writeheader()
        writer.writerows(numerics)
    with (HERE/'industry_contributions.csv').open('w',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(['year','asset','industry_code','domestic_output_per_gross_investment','first_producer_output_per_gross_investment','va_per_industry_output','employee_comp_per_industry_output'])
        writer.writerows(vectors)
