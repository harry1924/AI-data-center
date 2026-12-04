"""Historical broad BEA final-use proxy series, producer-price nominal shares."""
from calculate import calculate, fetch_coefficients, number
from purchaser import write

ASSETS = {
    'construction':('structures','23'),
    'computers_and_electronics':('equipment','334'),
    'electrical_equipment':('equipment','335'),
    'publishing_includes_software':('intellectual property products','511'),
    'computer_systems_design':('intellectual property products','5415'),
}

history=[]
for year in range(1997,2026):
    *_,use,imp,fd=fetch_coefficients(year,False)
    for asset,(category,code) in ASSETS.items():
        final='Nonresidential private fixed investment in '+category
        gross=number(use[code][fd[final]])
        imports=number(imp[code][fd[final]])
        status='ok'
        share=None
        if gross>0 and 0<=imports<=gross:
            row,_=calculate(year,False,asset,final,(code,))
            share=row['domestic_va_share']
        else:
            status='published negative or out-of-bounds direct import; ratio withheld'
        history.append(dict(year=year,asset=asset,bea_summary_code=code,
            gross_producer_mil_nominal=gross,final_direct_import_mil_nominal=imports,
            domestic_va_per_producer_dollar=share,
            domestic_va_mil_nominal=gross*share if share is not None else None,status=status))
write('bea_proxy_history.csv',history)
