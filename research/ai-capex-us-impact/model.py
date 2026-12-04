"""Quarterly U.S. AI fixed-investment stress model. Flow units: 2027 USD bn."""
from pathlib import Path
from dataclasses import dataclass
import argparse
import csv
import json
import xlsxwriter
from xlsxwriter.utility import xl_rowcol_to_cell
from diagnostics import add_borrowers
from revision import investment_bridge, extra_experiments, version, STAMP

def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))

def write(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

@dataclass
class Number:
    value: float
    expression: str

    @staticmethod
    def as_number(n):
        return n if isinstance(n, Number) else Number(n, str(n))

    def combine(self, n, symbol, fn):
        n = self.as_number(n)
        return Number(fn(self.value, n.value), f"({self.expression}{symbol}{n.expression})")

    def __add__(self,n): return self.combine(n,"+",lambda x,y:x+y)
    def __sub__(self,n): return self.combine(n,"-",lambda x,y:x-y)
    def __mul__(self,n): return self.combine(n,"*",lambda x,y:x*y)
    def __truediv__(self,n): return self.combine(n,"/",lambda x,y:x/y)
    def __pow__(self,n): return self.combine(n,"^",lambda x,y:x**y)
    __radd__ = __add__
    __rmul__ = __mul__
    def __rsub__(self,n): return self.as_number(n)-self
    def __rpow__(self,n): return self.as_number(n)**self
    def __neg__(self): return self*(-1)

class Sheet:
    def __init__(self, book, name, headings):
        self.ws = book.add_worksheet(name)
        self.ws.hide_gridlines(2)
        self.ws.set_zoom(100)
        self.ws.freeze_panes(1,2)
        self.ws.set_column(0,len(headings)-1,17)
        self.ws.write_row(0,0,headings,book.add_format({"bold":True,"bg_color":"#E4EDF8","text_wrap":True}))
        self.ws.set_row(0,34)
        self.fmt = book.add_format({"num_format":"0.0000;[Red]-0.0000;0.0000"})
        self.row = 0

    def append(self, cells):
        self.row += 1
        return [self.put(i, cell) for i,cell in enumerate(cells)]

    def put(self, col, item):
        if isinstance(item, Number):
            self.ws.write_formula(self.row,col,"="+item.expression,self.fmt,item.value)
            value = item.value
        elif isinstance(item, (float,int)):
            self.ws.write_number(self.row,col,item,self.fmt)
            value = item
        elif item is None:
            self.ws.write_formula(self.row,col,'=NA()',None,'#N/A')
            return None
        else:
            self.ws.write_string(self.row,col,str(item))
            return item
        return Number(value,f"'{self.ws.name}'!{xl_rowcol_to_cell(self.row,col)}")

QUARTER_METRICS = ['baseline_gdp','investment','asset_construction','asset_equipment','asset_software',
 'asset_power','imports','inventory','first_round','checks_expenditure','wealth_target','wealth_pce',
 'wealth','credit','confidence','local','reallocation','capital_stock','productivity','other',
 'policy_effect','income','gdp_gap','labor_income','tax','pce_gap','jobs_k','gdp_level_pct','gdp_saar_pp','price_gap_nominal','service_pce','service_exports','service_va','capital_structure','capital_equipment','capital_software','capital_power','deferred_balance','first_round_labor','first_round_jobs','consumption_imports','io_direct_imports','io_intermediate_imports','io_nonproduced_gap','io_independent_residual','physical_resource_va']
ANNUAL_METRICS = ['investment','first_round','wealth','credit','income','policy_effect','other',
 'gdp_gap','gdp_growth_pp','pce_gap','jobs_k','gdp_level_pct','baseline_gdp','imports','inventory',
 'wealth_pce','confidence','local','reallocation','productivity','price_gap_nominal','service_pce','service_exports','service_va','deferred_balance','capital_stock','io_direct_imports','io_intermediate_imports','io_nonproduced_gap','io_independent_residual','physical_resource_va','first_round_labor','first_round_jobs']
LABELS = dict(zip(QUARTER_METRICS,['基准GDP季度流量','固定投资差','土建','设备','软件研发','电力',
 '隐含进口及边界差','存货差','首轮国内增加值','支出法差额','财富消费目标','财富消费差',
 '财富GDP贡献','信用','信心','地方需求','再配置','新增资本存量差','生产率',
 '其他渠道合计','政策','工资消费GDP贡献','GDP差','劳动收入差','直接税差',
 '消费差','就业差（千人）','GDP水平差（%）','GDP环比折年增速差（百分点）','名义投资价格差','存量服务居民消费','存量服务出口','存量服务GDP贡献','建筑资本存量差','设备资本存量差','软件资本存量差','电力资本存量差','期末递延投资余额','首轮劳动报酬','首轮就业（千人）','消费进口差','进口矩阵直接进口','进口矩阵间接进口','二手及非生产资产边界','独立支出法残差','物理资源变动对应增加值代理']))
LABELS['gdp_growth_pp'] = 'GDP年度增速差（百分点）'

def project(baseline, last, equity, spreads, investment, efficiency, price, p, responsive, save=None,
            equipment_only=False, service=None, delay=False, foreign_equity=0, quality_only=False):
    outputs = []
    shares = p['domestic_va']
    labor = p['labor_income_share']
    domestic_weight = shares[1]/p['equipment_va_reference']
    sector_labor = p['sector_labor'][:]
    sector_jobs = p['sector_jobs'][:]
    sector_labor[1] *= domestic_weight
    sector_jobs[1] *= domestic_weight
    trade = {key:p[key][:] for key in ('io_direct_import','io_intermediate_import','io_nonproduced')}
    original_direct = trade['io_direct_import'][1]
    trade['io_direct_import'][1] = 1-(1-original_direct)*domestic_weight
    for key in ('io_intermediate_import','io_nonproduced'):
        trade[key][1] *= domestic_weight
    after_tax = 1-p['effective_tax']
    domestic_c = p['consumption_domestic']
    feedback = p['mpc_income']*labor*after_tax
    for t, q in enumerate(investment):
        def lag(name, i=1):
            return outputs[t-i][name] if t>=i else 0
        assets = [0,q,0,0] if equipment_only else [q*w for w in p['asset_mix']]
        inventory = (lag('asset_equipment')-assets[1])*p['inventory_equipment']
        imports = sum(asset*(1-share) for asset,share in zip(assets,shares)) + inventory*(1-shares[1])
        first = sum(asset*share for asset,share in zip(assets,shares)) + inventory*shares[1]
        def io_flow(key):
            return sum(a*w for a,w in zip(assets,trade[key]))+inventory*trade[key][1]
        direct_imports = io_flow('io_direct_import')
        intermediate_imports = io_flow('io_intermediate_import')
        nonproduced = io_flow('io_nonproduced')
        independent_residual = q+inventory-direct_imports-intermediate_imports-nonproduced-first
        # The physical-input proxy shares the investment mix and stock timing
        # in the standard scenario. A pure quality gain holds both fixed.
        physical_assets, physical_inventory = ([0]*len(assets), 0) if quality_only else (assets, inventory)
        physical_resource_va = sum(a*w for a,w in zip(physical_assets,shares))+physical_inventory*shares[1]
        first_labor = sum(a*w for a,w in zip(physical_assets,sector_labor))+physical_inventory*sector_labor[1]
        first_jobs = 4*(sum(a*w for a,w in zip(physical_assets,sector_jobs))+physical_inventory*sector_jobs[1])
        wage_adjustment = first_labor-labor*first
        wealth_target = -p['equity_quarter_decay']**t*250*(
            equity*sum(w*m for w,m in zip(p['household_equity'],p['mpc_wealth']))+
            foreign_equity*sum(w*m for w,m in zip(p['household_foreign_equity'],p['mpc_wealth'])))
        wealth_c = sum(w*(wealth_target if i==0 else lag('wealth_target',i))
                       for i,w in enumerate(p['wealth_weights']))
        wealth = domestic_c * wealth_c
        credit = -p['credit_effect_per_100bp']/400*sum(
            w*(spreads[t-i] if isinstance(spreads,list) else spreads*p['credit_quarter_decay']**(t-i))
            for i,w in enumerate(p['credit_weights']) if t>=i)
        confidence = -equity*p['confidence_per_stock_100pct']*p['equity_quarter_decay']**t
        local = p['local_per_construction_gap']*lag('asset_construction',2)
        reallocation = -lag('physical_resource_va',4)*p['flex_reallocation']
        capital_parts = [lag(k)*(1-d)+a for k,d,a in zip(
            ('capital_structure','capital_equipment','capital_software','capital_power'),p['asset_depreciation_q'],assets)]
        capital = sum(capital_parts)
        productivity = lag('capital_stock',4)*p['capital_service_per_q']+efficiency[t]
        service_pce,service_export = service[t] if service else (0,0)
        service_va = p['service_pce_domestic']*service_pce+p['service_export_domestic']*service_export
        deferred_balance = lag('deferred_balance')-q if delay else 0
        other = confidence+local+reallocation+productivity*p['include_productivity']+service_va
        policy = (p['policy_decay']*lag('policy_effect')-p['policy_feedback']*lag('gdp_gap',2)) if responsive else 0
        income_lag = sum(w*lag('labor_income',i) for i,w in enumerate(p['income_weights']) if i>0)
        income_constant = p['mpc_income']*after_tax*(p['income_weights'][0]*wage_adjustment+income_lag)
        gdp = (first+wealth+credit+other+policy+domestic_c*income_constant)/(
            1-domestic_c*feedback*p['income_weights'][0])
        wages = labor*gdp+wage_adjustment
        income_c = feedback*p['income_weights'][0]*gdp+income_constant
        pce = income_c+wealth_c+service_pce
        previous_base = baseline[t-1] if t else last
        previous_gdp = previous_base+lag('gdp_gap')
        saar = 100*(((baseline[t]+gdp)/previous_gdp)**4-(baseline[t]/previous_base)**4)
        row = dict(zip(QUARTER_METRICS,[baseline[t],q,*assets,imports,inventory,first,q+inventory-imports-first,
                  wealth_target,wealth_c,wealth,credit,confidence,local,reallocation,capital,productivity,other,
                  policy,income_c*domestic_c,gdp,wages,wages*p['effective_tax'],pce,
                  first_jobs+(gdp-first)*4*p['employment_per_va'],100*gdp/baseline[t],saar,price[t],
                  service_pce,service_export,service_va,*capital_parts,deferred_balance,
                  first_labor,first_jobs,(income_c+wealth_c)*(1-domestic_c)+service_pce*(1-p['service_pce_domestic']),
                  direct_imports,intermediate_imports,nonproduced,independent_residual,physical_resource_va]))
        outputs.append(save(t,row) if save else row)
    return outputs

def annualize(q, previous_year):
    rows = []
    for i in range(0,20,4):
        window = q[i:i+4]
        a = {m:sum(row[m] for row in window) for m in ANNUAL_METRICS if m not in
             ('gdp_level_pct','gdp_growth_pp','deferred_balance','capital_stock')}
        a['deferred_balance'] = window[-1]['deferred_balance']
        a['capital_stock'] = window[-1]['capital_stock']
        a['jobs_k'] = a['jobs_k']/4
        a['first_round_jobs'] = a['first_round_jobs']/4
        a['gdp_level_pct'] = a['gdp_gap']/a['baseline_gdp']*100
        prev_gap = rows[-1]['gdp_gap'] if rows else 0
        prev_base = rows[-1]['baseline_gdp'] if rows else previous_year
        a['gdp_growth_pp'] = 100*((a['baseline_gdp']+a['gdp_gap'])/(prev_base+prev_gap)
                                   -a['baseline_gdp']/prev_base)
        rows.append(a)
    return rows

def make_path(p, data):
    years = [data[k] for k in ('2027系数','2028系数','2029系数','2030系数','2031系数')]
    weight_options = {'base':p['quarter_weights'], 'front':p['quarter_weights_front'], 'back':p['quarter_weights_back']}
    weights = weight_options[data.get('季度分布','base')]
    kind,size = data['投资源'],data['名义缺口或标准']
    ai_base = [p[f'baseline_ai_{year}'] for year in range(2027,2032)]
    price = [0]*20
    efficiency = [data['效率增量']*y*w for y in years for w in weights]
    service = [(-data['首年存量服务消费损失']*y*w,-data['首年存量服务出口损失']*y*w) for y in years for w in weights]
    if kind=='delay':
        scheduled = [size*w for w in weights]+[0]*16
        delay = int(val(data['延期季度']))
        arrivals = [0]*delay + scheduled[:-delay]
        investment = [Number.as_number(a)-s for a,s in zip(arrivals,scheduled)]
    elif kind=='efficiency':
        discount = data['设备价格跌幅']
        investment = []
        price = []
        for y,b in zip(years,ai_base):
            nominal_gap = -size*p['baseline_ai_2026']*y
            q_gap = (b*p['asset_mix'][1]+nominal_gap)/(1-discount*y)-b*p['asset_mix'][1]
            investment.extend(q_gap*w for w in weights)
            price.extend((nominal_gap-q_gap)*w for w in weights)
    else:
        if kind=='target_growth':
            size = p['baseline_ai_2027']-p['baseline_ai_2026']*(1+size)
        if kind in ('same_growth','rate'):
            size = size*p['baseline_ai_2026']
        if kind=='same_growth':
            years = [b/p['baseline_ai_2027'] for b in ai_base]
        investment = [-size*y*w for y in years for w in weights]
    return investment,efficiency,price,service

def val(x):
    return x.value if isinstance(x,Number) else x

def main(root):
    data_dir = root/'data'
    VERSION = version(data_dir)
    (data_dir/'run_metadata.json').write_text(json.dumps(dict(parameter_version=VERSION,model_revision='R2-01/R2-02',generated_at=STAMP+' UTC')))
    params = json.loads((data_dir/'parameters/core.json').read_text())
    scenarios = read(data_dir/'parameters/scenarios.csv')
    macro = read(data_dir/'raw/macro_quarterly.csv')
    with xlsxwriter.Workbook(root/'AI_CAPEX_美国经济影响_测算底稿.xlsx',{'strings_to_formulas':False}) as b:
        about = Sheet(b,'说明',['变量','定义'])
        about.ws.set_column(1,1,105)
        for row in [
            ('金额单位','2027年购买力十亿美元。季度金额为当季流量。价格情景的名义投资差单列。'),
            ('雇员数量','千人。以折年GDP缺口计算季度就业水平差，年度取四季平均。'),
            ('参数状态','研究者估计与外部来源对应见参数字典。底稿可修改蓝灰表头下的参数及场景。'),
            ('版本',VERSION),
            ('刷新','图表和诊断页的静态快照请修改CSV/JSON后运行 python rebuild.py。'),
            ('注释','执行附件 v1.1 与第二轮修订。结构变量（情景类型、延期季度数、季度分布选择）请修改情景 CSV 并重建。'),
            ('复算','基准及季度、年度模型含原生单元格公式和缓存。CSV由同一模型计算。'),
        ]:
            about.append(row)
        p = {}
        settings = Sheet(b,'参数',['变量','值1','值2','值3','值4','值5'])
        metadata = Sheet(b,'只读元数据',['字段','值'])
        metadata.append(['生成时间 UTC',STAMP])
        metadata.append(['参数版本',VERSION])
        for key,value in params.items():
            if key in ('as_of','gdp_quarter_anchor','asset_names'):
                metadata.append([key,', '.join(value) if isinstance(value,list) else value])
                continue
            if isinstance(value,list):
                p[key] = settings.append([key,*value])[1:]
            else:
                p[key] = settings.append([key,value])[1]
        inputs = Sheet(b,'情景',[*scenarios[0]])
        specifications = []
        for row in scenarios:
            row = {k:(v if i<3 or k in ('股票冲击类型','季度分布') else float(v)) for i,(k,v) in enumerate(row.items())}
            specifications.append(dict(zip(row,inputs.append(list(row.values())))))
        historic = Sheet(b,'历史锚点',['日期','实时GDP折年','名义GDP折年','实时消费折年'])
        anchor_rows = {}
        for row in macro:
            anchor_rows[row['observation_date']] = historic.append(
                [row['observation_date'],*[float(row[m]) if row[m] else None for m in ('GDPC1','GDP','PCECC96')]])
        anchor = anchor_rows[params['gdp_quarter_anchor']]
        deflator = anchor[2]/anchor[1]*(1+p['annual_gdp_inflation_2027'])
        q4 = anchor[1]*deflator*(1+p['annual_gdp_growth'][0])**0.25
        prior_year = sum(anchor_rows[d][1]*deflator/4 for d in ('2026-01-01','2026-04-01','2026-07-01'))+q4/4
        baselines = Sheet(b,'基准',['季度','实际GDP季度流量'])
        periods = [f'{y}Q{i}' for y in range(2027,2032) for i in range(1,5)]
        previous = baselines.append(['2026Q4',q4/4])[1]
        previous_year = baselines.append(['2026合计',prior_year])[1]
        baseline = []
        for t, period in enumerate(periods):
            value = (baseline[-1] if t else previous)*(1+p['annual_gdp_growth'][t//4])**0.25
            baseline.append(baselines.append([period,value])[1])
        quarter_sheet = Sheet(b,'季度',['情景','政策','季度',*[LABELS[m] for m in QUARTER_METRICS]])
        annual_sheet = Sheet(b,'年度',['情景','政策','年度',*[LABELS[m] for m in ANNUAL_METRICS]])
        all_quarters,all_years = [],[]
        references = {}
        for scenario in specifications:
            investment,efficiency,price,service = make_path(p,scenario)
            equity = scenario['股票跌幅']
            if scenario['股票冲击类型']=='ai':
                equity = equity*p['ai_equity_exposure_share']
            for policy in ('fixed','response'):
                def save(t,row):
                    prefix = [scenario['scenario'],policy,periods[t]]
                    cells = quarter_sheet.append(prefix+[row[m] for m in QUARTER_METRICS])
                    keyed = dict(zip(QUARTER_METRICS,cells[3:]))
                    references[('quarterly',*prefix)] = keyed
                    all_quarters.append(dict(zip(('scenario','policy','quarter',*keyed),prefix+[val(v) for v in keyed.values()])))
                    return keyed
                project_q = project(baseline,previous,equity,scenario['信用基点'],
                    investment,efficiency,price,p,policy=='response',save,
                    equipment_only=scenario['投资源']=='efficiency',service=service,delay=scenario['投资源']=='delay',
                    foreign_equity=scenario['海外股票跌幅'])
                for y, row in enumerate(annualize(project_q,previous_year),2027):
                    prefix = [scenario['scenario'],policy,y]
                    cells = annual_sheet.append(prefix+[row[m] for m in ANNUAL_METRICS])
                    keyed = dict(zip(ANNUAL_METRICS,cells[3:]))
                    references[('annual',prefix[0],prefix[1],str(y))] = keyed
                    all_years.append(dict(zip(('scenario','policy','year',*keyed),prefix+[val(v) for v in keyed.values()])))
        write(data_dir/'quarterly.csv',all_quarters)
        write(data_dir/'annual.csv',all_years)
        references.update(sensitivities(root,b,params,p,baseline,previous,previous_year))
        investment_bridge(data_dir,params,read,write)
        extra_experiments(data_dir,params,macro,list(map(val,baseline)),val(previous),val(previous_year))
        add_borrowers(b,data_dir,read)
        add_data_tables(b,data_dir)
        export_baseline(root,params,macro,list(map(val,baseline)),val(deflator),val(previous_year))
        try:
            from charts import append_charts, write_gallery
        except ImportError:
            pass
        else:
            def formula_ref(frequency,row,column):
                if frequency == 'threshold':
                    key = (frequency,row['policy'],row['target_type'],float(row['stock_drop']),float(row['spread_bp']))
                else:
                    key = (frequency,row.get('scenario'),row.get('policy'),row.get('year') or row.get('quarter'))
                cells = references.get(key,{})
                return cells[column].expression if column in cells else None
            append_charts(b,data_dir,formula_ref,parameter_version=VERSION,generated_at=STAMP+' UTC')
            write_gallery(data_dir,root/'AI_CAPEX_美国经济影响_图集.html',parameter_version=VERSION,generated_at=STAMP+' UTC')

def sensitivities(root,b,p,symbolic,base_refs,last_ref,prior_ref):
    base,last,prior_year = list(map(val,base_refs)),val(last_ref),val(prior_ref)
    zero = [0]*20
    flow = [-w for w in p['quarter_weights']]+[0]*16
    thresholds, peaks = [], []
    references = {}
    sheet = Sheet(b,'反向阈值',['政策','目标下调百分点','股价跌幅','信用基点','所需投资缺口','无缺口时增长降幅','2027投资上限','可实现性'])
    unit_sheet = Sheet(b,'阈值单位冲击',['政策','单位冲击','季度序号',*[LABELS[m] for m in QUARTER_METRICS]])
    unit_flow = [-weight for weight in symbolic['quarter_weights']]+[0]*16
    robust = []
    checks = []
    for policy in ('fixed','response'):
        respond = policy=='response'
        def run(q=zero, eq=0, bp=0, params=p):
            return project(base,last,eq,bp,q,zero,zero,params,respond)
        def reduction(q=zero, eq=0, bp=0):
            return -annualize(run(q,eq,bp),prior_year)[0]['gdp_growth_pp']
        def unit_reduction(label,q,eq,bp):
            def save(t,row):
                cells = unit_sheet.append([policy,label,t+1,*[row[m] for m in QUARTER_METRICS]])
                return dict(zip(QUARTER_METRICS,cells[3:]))
            rows = project(base_refs,last_ref,eq,bp,q,zero,zero,symbolic,respond,save)
            return -annualize(rows,prior_ref)[0]['gdp_growth_pp']
        investment = unit_reduction('投资少1十亿美元',unit_flow,0,0)
        equity = unit_reduction('股票跌100%',zero,1,0)
        credit = unit_reduction('利差升1基点',zero,0,1)
        for name, overrides in {
            'central':{},
            'equity_mpc_1pct':{'mpc_wealth':[m*.01/sum(w*m for w,m in zip(p['household_equity'],p['mpc_wealth']))*sum(p['household_equity']) for m in p['mpc_wealth']]},
            'equity_mpc_2pct':{'mpc_wealth':[m*.02/sum(w*m for w,m in zip(p['household_equity'],p['mpc_wealth']))*sum(p['household_equity']) for m in p['mpc_wealth']]},
            'equity_mpc_4pct':{'mpc_wealth':[m*.04/sum(w*m for w,m in zip(p['household_equity'],p['mpc_wealth']))*sum(p['household_equity']) for m in p['mpc_wealth']]},
            'wealth_faster':{'wealth_weights':[.25,.35,.25,.15]},
            'wealth_slower':{'wealth_weights':[0,.1,.3,.6]},
            'faster_reallocation':{'flex_reallocation':.2},
            'no_reallocation':{'flex_reallocation':0},
            'separate_confidence':{'confidence_per_stock_100pct':8},
            'equity_mpc_3_2pct':{'mpc_wealth':[m*.032/sum(w*m for w,m in zip(p['household_equity'],p['mpc_wealth']))*sum(p['household_equity']) for m in p['mpc_wealth']]},
            'equipment_va_25pct':{'domestic_va':[p['domestic_va'][0],.25,*p['domestic_va'][2:]]},
            'equipment_va_50pct':{'domestic_va':[p['domestic_va'][0],.50,*p['domestic_va'][2:]]},
            'credit_20bn_per_100bp':{'credit_effect_per_100bp':20},
            'credit_90bn_per_100bp':{'credit_effect_per_100bp':90},
        }.items():
            modified = {**p,**overrides}
            if name.startswith('equipment_va_'):
                package=run([100*x for x in flow],params=modified)
                assert all(abs(r['io_independent_residual']) <= .0004*(abs(r['investment'])+abs(r['inventory']))+1e-10 for r in package)
            else:
                package=None
            for experiment,q,eq,bp in [('investment',[100*x for x in flow],0,0),
                    ('financial',zero,.2,75),('joint',[100*x for x in flow],.2,75)]:
                result = annualize(run(q,eq,bp,modified),prior_year)[0]
                quarter_result=run(q,eq,bp,modified) if package is None or experiment!='investment' else package
                robust.append({'policy':policy,'case':name,'experiment':experiment,
                     'first_round_wages':sum(row['first_round_labor'] for row in quarter_result[:4]),
                     'first_round_jobs':sum(row['first_round_jobs'] for row in quarter_result[:4])/4,**result})
        first_annual = -annualize(run([100*x for x in flow]),prior_year)[0]['first_round']
        wealth_annual = -annualize(run(eq=1),prior_year)[0]['wealth']
        flat_growth = (sum(base[:4])/prior_year-1)*100
        growth_targets = (('low',.5),('high',1),('zero_growth',flat_growth))
        for label,target in growth_targets:
            for eq in (0,.05,.10,.20,.30):
                for bp in (0,50,75,100,150,200,300):
                    no_inv = eq*equity+bp*credit
                    required = (target-no_inv)/investment
                    assert abs(reduction([val(required)*x for x in flow],eq,bp)-target)<1e-9
                    sheet.row += 1
                    target_ref = ((sum(base_refs[:4])/prior_ref-1)*100 if label=='zero_growth' else target)
                    cells = [sheet.put(i,v) for i,v in enumerate((policy,target_ref,eq,bp))]
                    financial = cells[2]*equity+cells[3]*credit
                    row = cells+[sheet.put(4,(cells[1]-financial)/investment),sheet.put(5,financial)]
                    entry = dict(zip(('policy','target_pp','stock_drop','spread_bp','investment_gap','growth_loss_at_zero'),map(val,row)))
                    entry['target_type'] = label
                    cap = symbolic['baseline_ai_2027']
                    status = '金融冲击已达到目标' if val(required)<=0 else ('超出基准投资' if val(required)>p['baseline_ai_2027'] else '基准投资范围内')
                    sheet.put(6,cap)
                    sheet.ws.write_formula(sheet.row,7,f'=IF(E{sheet.row+1}<=0,"金融冲击已达到目标",IF(E{sheet.row+1}>G{sheet.row+1},"超出基准投资","基准投资范围内"))',None,status)
                    entry.update(cap_2027=p['baseline_ai_2027'],feasibility=status)
                    thresholds.append(entry)
                    references['threshold',policy,label,eq,bp] = dict(investment_gap=row[4],growth_loss_at_zero=row[5])
        for year in range(2027,2032):
            idx = (year-2027)*4
            for t in range(idx,idx+4):
                q1 = run([100*x for x in flow])[t]['first_round']
                w1 = run(eq=1)[t]['wealth']
                peaks.append({'policy':policy,'quarter':f'{year}Q{t%4+1}',
                 'stock_drop_for_wealth_to_exceed_first_round':abs(q1/w1),
                 'annual_2027_threshold':first_annual/wealth_annual if year==2027 else ''})
        assert all(not row['gdp_gap'] for row in run())
        import_only = {**p,'domestic_va':[0]*4,'sector_labor':[0]*4,'sector_jobs':[0]*4,'capital_service_per_q':0,'local_per_construction_gap':0}
        assert all(abs(row['gdp_gap'])<1e-12 for row in run(flow,params=import_only))
        delayed = [0]*4+[100*w for w in p['quarter_weights']]+[0]*12
        shifted = [a+100*f for a,f in zip(delayed,flow)]
        assert abs(sum(shifted))<1e-12
        out = run(shifted,.20,150)
        for i,r in enumerate(out):
            assert abs(r['checks_expenditure'])<1e-10
            assert abs(r['io_independent_residual'])<=.00022*(abs(r['investment'])+abs(r['inventory']))+1e-10
            assert abs(sum(r[k] for k in ('first_round','wealth','credit','income','other','policy_effect'))-r['gdp_gap'])<1e-10
            prior_b = base[i-1] if i else last
            prior_g = prior_b+(out[i-1]['gdp_gap'] if i else 0)
            assert abs((1+r['gdp_saar_pp']/100+(base[i]/prior_b)**4-1)**.25
                      -(base[i]+r['gdp_gap'])/prior_g)<1e-10
        assert abs(sum(x['gdp_gap'] for x in out)-sum(x['gdp_gap'] for x in annualize(out,prior_year)))<1e-10
        # One stable long-run feedback check with illustrative parameter draws fixed.
        assert (p['labor_income_share']*(1-p['effective_tax'])*p['consumption_domestic']*p['mpc_income']
                +p['policy_feedback']/(1-p['policy_decay']))<1
        assert abs(sum(p['wealth_weights'])-1)<1e-12
        fixed_stock = {**p,'equity_quarter_decay':1}
        persistent = run(eq=.1,params=fixed_stock)
        assert abs(sum(r['wealth_pce'] for r in persistent[4:8])+sum(
            e*m for e,m in zip(p['household_equity'],p['mpc_wealth']))*100)<1e-8
        checks.append(f'{policy}: zero/import-only/delay conservation/expenditure/channel sums/year-SAAR/linear root/stability passed')
    write(root/'data/robustness.csv',robust)
    write(root/'data/thresholds.csv',thresholds)
    grid = []
    for policy in ('fixed','response'):
        for rate in (0,.1,.2,.3):
            for eq in (0,.1,.2,.3):
                for bp in (0,50,150,300):
                    gap = rate*p['baseline_ai_2026']
                    out = annualize(project(base,last,eq,bp,[v*gap for v in flow],zero,zero,p,
                                 policy=='response'),prior_year)[0]
                    grid.append({'policy':policy,'rate_gap':rate,'stock_drop':eq,'spread_bp':bp,**out})
    write(root/'data/independent_grid.csv',grid)
    quarterly_rows=read(root/'data/quarterly.csv')
    annual_rows=read(root/'data/annual.csv')
    diagnostics_rows=[]
    for scenario in read(root/'data/parameters/scenarios.csv'):
        sc=scenario['scenario']
        for policy in ('fixed','response'):
            q=[r for r in quarterly_rows if r['scenario']==sc and r['policy']==policy]
            a=[r for r in annual_rows if r['scenario']==sc and r['policy']==policy]
            fields={'scenario':sc,'policy':policy,'cumulative_gdp_2027_29':sum(float(r['gdp_gap']) for r in a[:3]),
                    'deferred_2027':a[0]['deferred_balance'],'deferred_2031':a[-1]['deferred_balance']}
            for key in ('gdp_level_pct','gdp_saar_pp','investment','first_round','wealth','credit','income','policy_effect',
                        'service_va','local','reallocation','pce_gap','jobs_k'):
                row=max(q,key=lambda r:abs(float(r[key])))
                fields[f'{key}_peak_quarter']=row['quarter'] if float(row[key]) else ''
                fields[f'{key}_peak']=row[key]
            fields['first_near_recovery_after_peak']=''
            peak=max(range(len(q)),key=lambda i:abs(float(q[i]['gdp_level_pct'])))
            near=[r['quarter'] for r in q[peak+1:] if abs(float(r['gdp_level_pct']))<.05]
            if near: fields['first_near_recovery_after_peak']=near[0]
            diagnostics_rows.append(fields)
    write(root/'data/peaks.csv',diagnostics_rows)
    write(root/'data/wealth_crossover.csv',peaks)
    (root/'data/内置测试.txt').write_text('\n'.join(checks),encoding='utf8')
    return references

def add_data_tables(book,data_dir):
    tabs = {
        '来源字典':'metadata/来源字典.csv','参数字典':'metadata/参数字典.csv',
        'AI基准桥接':'ai_price_bridge.csv','财富参数口径':'metadata/wealth_specs.csv','金融联合敏感性':'joint_sensitivity.csv','融资服务拆分':'finance_decomposition.csv','设备联动敏感性':'equipment_sensitivity.csv','金融季度路径':'financial_paths.csv','财富交叉点':'wealth_crossover.csv','公司季度现金来源用途':'credit/quarterly_cash_sources_uses.csv','条件融资缺口区间':'credit/company_2027_conditional_funding_band.csv','传染条件':'credit/credit_scenario_annual.csv','契约披露':'credit/identified_commitments.csv','公开网络':'credit/network_edges.csv','债务与承诺期限':'credit/debt_and_commitment_wall.csv','逐季可分配区间':'credit/quarterly_commitment_allocation_bounds.csv','信用外部对照':'credit/credit_frbus_external_check.csv','岗位弹性':'employment_sensitivity.csv','传染宏观衔接':'credit_macro.csv','SEC公司投资':'evidence/company_bridge_quarterly.csv',
        '项目记录':'evidence/project_bridge_seed.csv','国内增加值参数':'io/purchaser_asset_shares.csv',
        '财富敞口':'wealth/exposure_2026Q2.csv','家庭分组':'wealth/wealth_groups_2026Q2.csv',
        '公司融资披露':'evidence/credit_latest_seed.csv','FRBUS平行':'evidence/frbus_check.csv',
        'IMF平行':'evidence/imf_box12_us_gdp_digitized.csv','IO双算法':'io/io_reconciliation.csv','地方财政观测':'io/local_fiscal.csv',
        '科技周期历史':'io/technology_cycle_quarterly.csv','公开研究对照':'evidence/public_comparators.csv','敏感性':'robustness.csv','季度峰值':'peaks.csv',
    }
    header=book.add_format({'bold':True,'text_wrap':True,'bg_color':'#E4EDF8'})
    for name,rel in tabs.items():
        path=data_dir/rel
        if not path.is_file():
            continue
        rows=read(path)
        if not rows:
            continue
        ws=book.add_worksheet(name)
        ws.hide_gridlines(2)
        ws.set_zoom(100)
        ws.freeze_panes(1,1)
        ws.set_column(0,len(rows[0])-1,21)
        banner = f'静态快照 | {version(data_dir)} | {STAMP} UTC | 刷新 python rebuild.py'
        ws.merge_range(0,0,0,max(1,len(rows[0])-1),banner,header)
        ws.write_row(1,0,list(rows[0]),header)
        ws.freeze_panes(2,1)
        ws.set_row(1,35)
        for i,r in enumerate(rows,2):
            for j,(k,v) in enumerate(r.items()):
                if v is None or v in ('','NA','#N/A'):
                    ws.write_formula(i,j,'=NA()',None,'#N/A')
                    continue
                try:
                    numeric=float(v)
                except (ValueError,TypeError):
                    ws.write_string(i,j,v)
                else:
                    if 'accession' in k or k in ('code','指标ID'):
                        ws.write_string(i,j,v)
                    else:
                        ws.write_number(i,j,numeric)

def export_baseline(root,p,macro,base,deflator,prior):
    anchor=next(r for r in macro if r['observation_date']==p['gdp_quarter_anchor'])
    employment=[r for r in read(root/'data/raw/macro_monthly.csv') if r['observation_date']<='2026-10-01']
    pce=float(anchor['PCECC96'])*deflator
    jobs=float(employment[-1]['PAYEMS'])
    rows=[]
    for y in range(2027,2032):
        gdp=sum(base[(y-2027)*4:(y-2026)*4])
        infl=(.024,.022,.020,.020,.020)[y-2027]
        pce*=1+p['baseline_pce_growth']
        jobs*=1+p['baseline_jobs_growth']
        ai=p[f'baseline_ai_{y}']
        rows.append({'year':y,'real_gdp_2027_usd_bn':gdp,'real_growth':gdp/prior-1,
             'real_pce_saar_approx':pce,'employment_thousands_approx':jobs,'gdp_deflator_growth':infl,
             'policy_rate_assumed':p['baseline_policy_rate'],
             'core_ai_real_2027_usd_bn':ai,
             'core_ai_nominal_usd_bn':sum(ai*weight*p[key+'_price_relative_2027'][y-2026] for weight,key in zip(p['asset_mix'],('structure','equipment','software','power'))),
             'equipment_quality_quantity_proxy_2027_100':100*ai/p['baseline_ai_2027'],
             'status':'宏观锚点后的研究者设定。设备质量量代理随不变资产份额，实际算力未观测。'})
        prior=gdp
    write(root/'data/baseline.csv',rows)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parent)
    main(parser.parse_args().root)
