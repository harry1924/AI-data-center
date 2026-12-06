import json, math, sys
from pathlib import Path
p=Path(sys.argv[1])
m=json.loads(p.read_text())
s={x['name']:x['rows'] for x in m['sheets']}
inp={r[0]:r[1] for r in s['Inputs'][1:]}
value=lambda a:a['value'] if isinstance(a,dict) else a
bridge={r[0]:value(r[1]) for r in s['Bridge'][1:]}
def verify(expected,actual,label):
    assert math.isclose(expected,actual,rel_tol=1e-10,abs_tol=1e-8), (label,expected,actual)
site=inp['IT容量 MW']*inp['PUE']
annual_mwh=site*inp['小时/年']*inp['稳态电量负荷率']
base_fixed=site*12*inp['原固定与需量费 美元/kW月']*max(inp['最低计费需量占比'],inp['稳态实际峰值/接电容量'])/1000
base_energy=max(annual_mwh,inp['原年度购电最低保底电量 MWh'])*inp['原能源费 美元/MWh']/1e6
fee=site*12*inp['新增净固定与需量费 美元/kW月']*max(inp['最低计费需量占比'],inp['稳态实际峰值/接电容量'])/1000
collateral=inp['新增担保面值 百万美元']*inp['担保现金质押比例']
lc=(inp['新增担保面值 百万美元']-collateral)*inp['非现金部分保函费率']
cf=inp['原项目资本 百万美元']*inp['原稳态现金收益率']
new_return=(cf-fee*(1-inp['开发商转付率'])-lc)/(inp['原项目资本 百万美元']+inp['新增非退还出资 百万美元'])*100
beneficiary=-fee*inp['居民分担率']
for label,result in {
    '园区接电 MW':site,'稳态年度电量 MWh':annual_mwh,'原固定现金 百万美元':base_fixed,'原能源现金 百万美元':base_energy,'原购电合计 百万美元':base_fixed+base_energy,'新增固定现金 百万美元':fee,'新增电费 美元/kWh':fee*1000/annual_mwh,'年度保函费 百万美元':lc,'可退还质押 百万美元':collateral,'新现金回报率 %':new_return,'下降 百分点':inp['原稳态现金收益率']*100-new_return,'居民收入需求变化 百万美元':beneficiary,'其他工商收入需求变化 百万美元':-fee-beneficiary,'居民月均账单变化 美元':beneficiary*1e6/inp['居民户数']/12,'三方平衡 百万美元':0,
}.items():
    verify(result,bridge[label],label)
    print(label,result)
Q=[list(map(value,row)) for row in s['Quarter'][1:]]
annual=[list(map(value,row)) for row in s['Annual'][1:]]
for i,name in enumerate(('基准','仅分摊','仅提速','联合')):
    rows=[r for r in Q if r[0]==name]
    assert len(rows)==12,(name,len(rows))
    print(name,'start/COD',[r[1] for r in rows if r[2]],[r[1] for r in rows if r[4]])
    for year in annual:
        group=[row for row in rows if str(row[1]).startswith(str(year[0]))]
        verify(sum(r[9] for r in group),year[1+i],(name,year[0],'invest'))
        verify(sum(r[10] for r in group),year[5+i],(name,year[0],'cash'))
        verify(group[-1][11],year[9+i],(name,year[0],'operational MW'))
for row in annual: print(row)
