"""Independent numerical production-vs-expenditure reconciliation using native import tables."""
import csv
import io
from functools import lru_cache

import numpy as np

from calculate import ASSETS, fetch_coefficients, indexes, table_rows, sheet, number, member
from purchaser import MARGIN_MAP, margin_components, write

@lru_cache(None)
def components(year, detail):
    c,inds,ratios,req,mkt,use,impr,fd = fetch_coefficients(year,detail)
    level='Detail' if detail else 'Summary'
    dr=sheet('bea_dir',f'CxI_Domestic_DR_{level}.xlsx',year)
    use_table=sheet('bea_ar',f'IOUse_After_Redefinitions_PRO_{level}.xlsx',year)
    go=next(r for r in use_table if r[1]=='Total Industry Output')
    taxes=next(r for r in use_table if r[1]=='Taxes on production and imports, less subsidies')
    idx=indexes(use_table[5],2)
    denom=np.array([number(go[idx[k]]) for k in inds])
    dr_col=indexes(dr[4 if detail else 5],2)
    dr_rows=table_rows(dr,5 if detail else 7)
    domestic_B=np.array([[number(dr_rows[k][dr_col[j]]) for j in inds] for k in c])
    system=np.eye(len(inds))-mkt@domestic_B
    rebuilt=np.linalg.solve(system,mkt)
    imports=np.array([sum(number(row[idx[k]]) for row in impr.values()) for k in inds])/denom
    tax=np.array([number(taxes[idx[k]]) for k in inds])/denom
    return c,inds,ratios,req,mkt,use,impr,fd,rebuilt,imports,tax,domestic_B

def asset_check(year,detail,asset,col,cc,margin_cols=None):
    c,inds,ratios,req,mkt,use,impr,fd,rebuilt,imports,tax,bd = components(year,detail)
    gross=sum(number(use[k][fd[col]]) for k in cc)
    final_imports=sum(number(impr[k][fd[col]]) for k in cc)
    df=np.zeros(len(c))
    for k in cc:
        df[c.index(k)]=number(use[k][fd[col]])-number(impr[k][fd[col]])
    if margin_cols:
        pur=sheet('bea_ar','IOUse_After_Redefinitions_PUR_Detail.xlsx',year)
        purchaser=sum(number(r[fd[col]]) for r in pur[6:] if str(r[0]) in cc)
        weights=margin_components(margin_cols)[3]
        for j,w in weights.items():
            df[c.index(MARGIN_MAP[j])] += (purchaser-gross)*w
        gross=purchaser
    df/=gross
    x_pub=req@df
    x_rbl=rebuilt@df
    value_added, employee_comp=ratios@x_pub
    direct_m=final_imports/gross
    intermediate_m=imports@x_pub
    # Existing secondhand capital and scrap can appear in intermediate demand for
    # downstream commodities with no current market-share production column.
    # This is a price/asset-boundary adjustment, not an import.
    excluded=(1-mkt.sum(axis=0))*(bd@x_pub)
    existing_capital=sum(excluded[c.index(k)] for k in ('S00401','S00402','Used') if k in c)
    raw_spending=1-direct_m-intermediate_m
    spending=raw_spending-existing_capital
    return {
        'year':year,'asset':asset,'basis':'purchaser' if margin_cols else 'producer',
        'gross_per_dollar':1.0,'domestic_final_demand_total':sum(df),
        'direct_final_import_share':direct_m,'intermediate_import_matrix_share':intermediate_m,
        'taxes_on_production_and_imports_net_share_already_in_va':tax@x_pub,
        'nonproduced_scrap_used_capital_boundary_share':existing_capital,
        'production_va_share':value_added, 'expenditure_before_used_capital_adjustment_share':raw_spending,
        'expenditure_va_share':spending,
        'expenditure_minus_production_residual_pp':100*(spending-value_added),
        'rebuilt_va_share': ratios[0]@x_rbl,'rebuilt_minus_published_residual_pp':100*(ratios[0]@(x_rbl-x_pub)),
        'rebuilt_vs_published_max_output_gap_per_dollar':np.max(np.abs(x_rbl-x_pub)),
    }

def inventory_test():
    # A single asset receives imported finished equipment worth 1 in q1 and places it
    # into service in q3. GDP sees zero net contribution from the import itself.
    # Domestic final-use services and taxes would be additional separate records.
    import_receipt=np.array([1.,0.,0.,0.])
    fixed_placement=np.array([0.,0.,1.,0.])
    inventory_change=import_receipt-fixed_placement
    gdp=fixed_placement+inventory_change-import_receipt
    assert np.allclose(gdp,0)
    assert np.sum(inventory_change)==0
    # A 3/6/12-month shift changes transaction dates with no cancellation.
    f=np.array([11.,19.,27.,43.])
    for lag in (1,2,4):
        t=np.arange(len(f)+lag)
        base=np.bincount(t[:len(f)],weights=f,minlength=len(t))
        shift=np.bincount(t[lag:],weights=f,minlength=len(t))
        assert np.isclose(base.sum(),shift.sum())

def employment_test():
    em=np.loadtxt(io.BytesIO(member('bls_emp','Nominal_DOMEmpReq/NOMINAL_DOMEMPREQ_2025.csv')), delimiter=',',skiprows=1)[:,1:]
    total=np.loadtxt(io.BytesIO(member('bls_emp','Nominal_DOMTotReq/NOMINAL_DOMTOTREQ_2025.csv')), delimiter=',',skiprows=1)[:,1:]
    # BLS direct jobs/output ratios are common to each row across all final-demand shocks.
    # Ratio of diagonal entries recovers the row scaling, avoids mapping BEA firms to BLS industries.
    jobs_per_output=np.divide(em.diagonal(), total.diagonal(),out=np.zeros(len(em)),where=(total.diagonal()!=0))
    # This is a unit test of repeatability within the BLS matrix, not a second causal estimate.
    job_gap=np.max(np.abs(em-jobs_per_output[:,None]*total))
    assert job_gap<1.5e-8, job_gap
    return job_gap

if __name__=='__main__':
    rows=[]
    for k,(f,c,bls,_) in ASSETS.items():
        rows.append(asset_check(2017,True,k,f,c))
        if f=='F02E00':
            rows.append(asset_check(2017,True,k,f,c,(108,109,110)))
        elif k=='software':
            rows.append(asset_check(2017,True,k,f,c,(112,)))
    rows.append(asset_check(2025,False,'computers_electronics','Nonresidential private fixed investment in equipment',('334',)))
    write('io_reconciliation.csv',rows)
    inventory_test()
    max_r=max(abs(r['expenditure_minus_production_residual_pp']) for r in rows)
    max_d=max(abs(r['rebuilt_minus_published_residual_pp']) for r in rows)
    print(f'Max absolute production-expenditure residual {max_r:.6f} pp per investment dollar')
    print(f'Max absolute reconstruction-production residual {max_d:.6f} pp per investment dollar')
    print(f'Max BLS rounded table job coefficient residual {employment_test():.9f} thousand jobs per million dollars')
    assert max_r<0.025 and max_d<0.001
