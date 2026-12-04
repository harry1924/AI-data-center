"""Download and compare 1995-present non-AI-specific US technology-cycle indicators."""
import csv
import json
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from statistics import mean
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from calculate import HERE
from purchaser import write

BEA_ENDPOINT='https://apps.bea.gov/iTable/core/data/app/GetSteps'
BEA_PAGE='https://apps.bea.gov/iTable/?reqid=19&step=2&Categories=Survey&isURI=1'

TABLES = {
    2:('1.1.2','Q'),5:('1.1.5','Q'),6:('1.1.6','Q'),
    32:('1.5.2','Q'),141:('5.3.1','Q'),145:('5.3.5','Q'),146:('5.3.6','Q'),
    151:('5.4.5','A'),152:('5.4.6','A'),157:('5.5.5','A'),158:('5.5.6','A'),
    331:('5.6.5','A'),332:('5.6.6','A'),
    432:('4.2.5A','Q'),427:('4.2.5B','Q'),428:('4.2.6B','Q'),
}

CUTOFF_BEA='December 04, 2026'
FRED_SERIES=('BAA10YM','FEDFUNDS','NASDAQCOM','BAMLH0A0HYM2')
FRED_ENDPOINT='https://fred.stlouisfed.org/graph/fredgraph.csv'

def data_path():
    raw=HERE/'cycle_raw'
    raw.mkdir(exist_ok=True)
    return raw

def request_bea(key, scale='-6', freq=None):
    table,freq_default=TABLES[key]
    freq=freq or freq_default
    cache=data_path()/f'nipa_{table.replace(".","_")}_{freq}.json'
    if not cache.exists():
        data=[['categories','Survey'],['nipa_table_list',str(key)],['first_year','1995'],
              ['last_year','2026'],['series',freq],['scale',scale]]
        req=Request(BEA_ENDPOINT, json.dumps({'appid':19,'steps':[1,2,3],'data':data}).encode(),
                    {'Content-Type':'application/json'})
        with urlopen(req,timeout=36) as response:
            payload=response.read()
        obj=json.loads(payload)
        result=json.loads(json.loads(obj['Steps'][-1]['Prompts'][0]['PromtData'])['Table'])
        cache.write_text(json.dumps(result),encoding='utf-8')
    return json.loads(cache.read_text(encoding='utf-8'))

def parse(key, freq=None):
    result=request_bea(key,freq=freq)
    table,freq_default=TABLES[key]
    freq=freq or freq_default
    rows=[[c['CV'] for c in r] for r in result['Data_Rows']]
    header_rows=int(result['Number_Of_Header_Rows'])
    periods=[(str(y)+str(q)) if freq=='Q' else str(y)
             for y,q in zip(rows[0][2:],rows[1][2:] if freq=='Q' else ['']*len(rows[0]))]
    scale=1000 if 'Millions' in result['Sub_Title'] else 1
    result_rows=[]
    release=result['Description'].split(' - ')[0].replace('Last Revised on: ','')
    for line,label,*data in rows[header_rows:]:
        if not str(line).isdigit():
            continue
        for period,v in zip(periods,data):
            if not re.fullmatch(r'20\d{2}(Q[1-4])?|19\d{2}(Q[1-4])?',period):
                continue
            try:
                value=float(v.replace(',',''))/scale
            except (ValueError, AttributeError):
                value=None
            result_rows.append({'table':table,'line':int(line),
                'label':re.sub(r'<[^>]+>','',label),'period':period,'frequency':freq,
                'value':value,'unit':result['Sub_Title'].replace('Millions','Billions'),
                'seasonal_adjustment':'SAAR' if freq=='Q' and 'annual rates' in result['Sub_Title'] else 'as displayed',
                'publisher':'BEA','release':release,'source_url':BEA_PAGE})
    return result_rows

def get_fred(code):
    cache=data_path()/f'{code}.csv'
    if not cache.exists():
        with urlopen(FRED_ENDPOINT+'?'+urlencode({'id':code,'cosd':'1995-01-01','coed':'2026-12-03'}),timeout=20) as r:
            cache.write_bytes(r.read())
    with cache.open() as f:
        return [(r['observation_date'],float(r[code])) for r in csv.DictReader(f) if r[code] not in ('','.','NA')]

def wide(rows, raw_financial):
    main={'5.3.1':{9:'equipment_real_grow_saar_pct',11:'computers_real_grow_saar_pct',17:'software_real_grow_saar_pct',31:'it_and_software_real_grow_saar_pct'},'1.1.5':{1:'gdp_nominal'},'1.1.6':{1:'gdp_real'},'5.3.5':{
        2:'nonresidential_nominal',6:'power_communications_nominal',9:'equipment_nominal',
        10:'information_processing_nominal',11:'computers_nominal',16:'ipp_nominal',
        17:'software_nominal',18:'rd_nominal',31:'it_and_software_nominal'},'5.3.6':{
        6:'power_communications_real',9:'equipment_real',10:'information_processing_real',
        11:'computers_real',16:'ipp_real',17:'software_real',18:'rd_real',31:'it_and_software_real'}}
    data=defaultdict(dict)
    for r in rows:
        k=main.get(r['table'],{}).get(r['line']) if r['frequency']=='Q' else None
        if k:
            data[r['period']][k]=r['value']
    financial=defaultdict(dict)
    for code,points in raw_financial.items():
        for day,value in points:
            month=int(day[5:7])
            quarter=f'{day[:4]}Q{(month-1)//3+1}'
            financial[quarter].setdefault(code,[]).append(value)
    out=[]
    for period,s in sorted(data.items()):
        if 'gdp_nominal' not in s or s['gdp_nominal'] is None:
            continue
        g=s['gdp_nominal']
        def prop(k):
            return 100*s[k]/g if s.get(k) is not None else None
        w1=(s['equipment_nominal']+s['ipp_nominal'])/g*100
        w2=(s['computers_nominal']+s['software_nominal']+s['rd_nominal']+s['power_communications_nominal'])/g*100
        f=financial[period]
        out.append({'period':period,**s,'equipment_plus_ipp_pct_gdp':w1,
            'digital_power_proxy_pct_gdp':w2,
            'it_and_software_pct_gdp':prop('it_and_software_nominal'),
            'computers_pct_gdp':prop('computers_nominal'),'software_pct_gdp':prop('software_nominal'),
            'baacorporate_minus_10y_pp':mean(f['BAA10YM']) if len(f.get('BAA10YM',[]))==3 else None,
            'fed_funds_effective_pct':mean(f['FEDFUNDS']) if len(f.get('FEDFUNDS',[]))==3 else None,
            'nasdaq_endofquarter_close':f['NASDAQCOM'][-1] if f.get('NASDAQCOM') else None,
            'hy_oas_pp':mean(f['BAMLH0A0HYM2']) if len(f.get('BAMLH0A0HYM2',[]))>=50 else None})
    fields=list(dict.fromkeys(k for r in out for k in r))
    return [{k:r.get(k) for k in fields} for r in out]

def annual_table(wide_rows, annual_growth_rows):
    groups=defaultdict(list)
    for r in wide_rows:
        groups[int(r['period'][:4])].append(r)
    out=[]
    annual_growth={(int(r['period']),r['line']):r['value'] for r in annual_growth_rows}
    previous=None
    for year,rs in sorted(groups.items()):
        values={'year':year,'quarter_count': len(rs)}
        if len(rs)!=4:
            continue
        for k in ('gdp_nominal','gdp_real','equipment_nominal','ipp_nominal','it_and_software_nominal','it_and_software_real',
                  'software_nominal','computers_nominal','equipment_real','ipp_real',
                  'software_real','computers_real','rd_nominal','power_communications_nominal',
                  'baacorporate_minus_10y_pp','fed_funds_effective_pct'):
            valid=[r[k] for r in rs if r.get(k) is not None]
            values[k]=mean(valid) if len(valid)==4 else None
        values['equipment_plus_ipp_pct_gdp']=(values['equipment_nominal']+values['ipp_nominal'])/values['gdp_nominal']*100
        values['it_and_software_pct_gdp']=values['it_and_software_nominal']/values['gdp_nominal']*100
        values['digital_power_proxy_pct_gdp']=sum(values[k] for k in (
            'computers_nominal','software_nominal','rd_nominal','power_communications_nominal'))/values['gdp_nominal']*100
        values['nasdaq_endofyear_close']=rs[-1]['nasdaq_endofquarter_close']
        for key in ('gdp_real','it_and_software_real','equipment_real','software_real','computers_real','nasdaq_endofyear_close'):
            values[key+'_yoy_pct']=100*(values[key]/previous[key]-1) if previous and values[key] is not None and previous[key] is not None else None
        for key,line in [('equipment_real',9),('computers_real',11),('software_real',17),('it_and_software_real',31)]:
            values[key+'_yoy_pct']=annual_growth.get((year,line))
        previous=values
        out.append(values)
    return out

if __name__=='__main__':
    with ThreadPoolExecutor(max_workers=5) as pool:
        rows=[r for group in pool.map(parse,TABLES) for r in group]
        fred=dict(zip(FRED_SERIES,pool.map(get_fred,FRED_SERIES)))
    annual_growth=parse(141,'A')
    write('nipa_selected_tables_1995_present.csv',rows+annual_growth)
    broad=wide(rows,fred)
    write('technology_cycle_quarterly.csv',broad)
    write('technology_cycle_annual.csv',annual_table(broad,annual_growth))
