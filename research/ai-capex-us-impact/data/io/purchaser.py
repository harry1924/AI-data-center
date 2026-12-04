"""Translate BEA 2017 detailed producer-price asset proxies to purchaser prices.

Margins are pooled and distributed over mapped providers using the BLS 2025 national
private equipment positive margin composition. This is a proxy for unknown AI-specific margins.
"""
import csv
from functools import lru_cache

import numpy as np

from calculate import ASSETS, HERE, SOURCES, calculate, fetch_coefficients, number, sheet

SOURCES['bls_io'] = 'https://www.bls.gov/emp/input-output/input-output.zip'
MARGIN_MAP = {
    80:'423A00', 81:'441000', 82:'445000', 83:'452000', 84:'4B0000',
    85:'481000', 86:'482000', 87:'483000', 88:'484000',
}

def write(name, rows):
    with (HERE/name).open('w',newline='') as f:
        writer = csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

@lru_cache(None)
def margin_components(cols):
    codes, industries, ratios, domestic, first, use, imports, fd = fetch_coefficients(2017,True)
    header = sheet('bls_io','IONom/NOMINAL_FD.xlsx',2025)
    mass = {}
    for r in header[1:]:
        if r[0] in MARGIN_MAP:
            total_positive = sum(max(number(r[i]), 0) for i in cols)
            if total_positive > 0:
                mass[r[0]] = total_positive
    total = sum(mass.values())
    shares = {c:v/total for c,v in mass.items()}
    columns = [codes.index(MARGIN_MAP[c]) for c in shares]
    weight = np.array(list(shares.values()))
    requirements = domestic[:,columns] @ weight
    direct = first[:,columns] @ weight
    margin_value, margin_comp = ratios @ requirements
    margin_direct, _ = ratios @ direct
    return margin_value, margin_comp, margin_direct, shares

def purchaser_rows():
    rows = []
    for asset,(f,details,bls,_) in ASSETS.items():
        producer, _ = calculate(2017,True,asset,f,details,bls)
        pur = sheet('bea_ar','IOUse_After_Redefinitions_PUR_Detail.xlsx',2017)
        col = pur[5].index(f)
        purchaser = sum(number(r[col]) for r in pur[6:] if str(r[0]) in details)
        g = producer['gross_source_millions_usd']
        assert purchaser >= g and purchaser > 0
        margin_share = 1-g/purchaser
        if margin_share > 0:
            cols = (108,109,110) if f=='F02E00' else (112,)
            md, mc, ma, shares = margin_components(cols)
        else:
            md,mc,ma,shares = 0,0,0,{}
        # BEA's import matrix describes producer-price imports. The wedge models US margins.
        # BLS jobs matrix is used against domestic commodity final demand, including margins.
        if producer['bls_jobs_per_million_2025_usd_proxy'] != '':
            jobs = producer['bls_jobs_per_million_2025_usd_proxy']
        else:
            jobs = sum(calculate(2017,True,asset,f,(k,),c)[0]['bls_jobs_per_million_2025_usd_proxy'] *
                       calculate(2017,True,asset,f,(k,),c)[0]['gross_source_millions_usd']/g
                       for k,c in [('511200',94),('541511',113)])
        from calculate import member
        import io
        bls_rows = np.loadtxt(io.BytesIO(member('bls_emp','Nominal_DOMEmpReq/NOMINAL_DOMEMPREQ_2025.csv')), delimiter=',',skiprows=1)
        margin_jobs = sum(bls_rows[:,c].sum() * 1000 * w for c,w in shares.items())
        domestic_value = producer['domestic_va_share']*(1-margin_share)+md*margin_share
        first_value = producer['first_producer_va_share']*(1-margin_share)+ma*margin_share
        first_import = producer['direct_import_share']*(1-margin_share)
        rows.append({'asset':asset,'purchaser_source_millions_usd':purchaser,
                     'domestic_margin_share_assumption':margin_share,
                     'margin_va_per_domestic_margin_dollar':md if margin_share else '',
                     'direct_import_share':first_import,
                     'intermediate_import_residual_share':1-first_import-domestic_value,
                     'domestic_va_share':domestic_value,
                     'first_producer_including_margin_va_share':first_value,
                     'upstream_domestic_va_share':domestic_value-first_value,
                     'employee_comp_share':producer['employee_comp_share']*(1-margin_share)+mc*margin_share,
                     'bls_jobs_per_million_2025_usd_proxy':jobs*(1-margin_share)+margin_jobs*margin_share})
    return rows

if __name__ == '__main__':
    write('purchaser_asset_shares.csv', purchaser_rows())
