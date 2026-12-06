"""Build the public, conditional 100 MW case and all common chart series."""
import argparse
import json
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument('output', type=Path)
args = parser.parse_args()

# USD million unless the label specifies otherwise. The baseline capex includes
# the existing connection payment. Nonrefundable capex and collateral are separate.
inputs = [
    ('IT容量 MW', 100, '情景规模'),
    ('PUE', 1.20, '高效园区情景，敏感变量'),
    ('小时/年', 8760, '普通年'),
    ('稳态电量负荷率', .75, '情景；接电负荷作分母'),
    ('原工程出资 百万美元', 20, '示例，已含在1200'),
    ('新增非退还出资 百万美元', 20, '示例；独立于年度收费所回收的资产'),
    ('原项目资本 百万美元', 1200, '项目假设，含原工程、不含GPU'),
    ('原稳态现金收益率', .117, 'Digital Realty 美洲在建预计稳定收益率参照'),
    ('原能源费 美元/MWh', 50, '示例综合电量费'),
    ('原固定与需量费 美元/kW月', 10, '示例，含价目内既有固定与容量回收'),
    ('新增净固定与需量费 美元/kW月', 8, '示例；已抵扣原有同项责任'),
    ('最低计费需量占比', .85, 'AEP Ohio保底参照，原制度已含'),
    ('稳态实际峰值/接电容量', 1, '月峰可高于均值'),
    ('新增担保面值 百万美元', 30, '只作增量情景'),
    ('担保现金质押比例', .25, '信用差异情景，可退还'),
    ('现金质押资金成本率', .08, '年度经济成本'),
    ('非现金部分保函费率', .015, '年度实际费用'),
    ('居民分担率', .60, '示例，同一回收区其他费率用户内归一'),
    ('居民户数', 1000000, '示例，同一回收区'),
    ('每户年用电 kWh', 11000, '示例'),
    ('原居民电价 美元/kWh', .16, '示例'),
    ('开发商转付率', .50, '情景'),
    ('GPU额外资本 百万美元', 1000, '示例，单独项目层级'),
    ('GPU满载年收入 百万美元', 300, '示例，由利用率与租金共同缩放'),
    ('GPU基准非电现金成本 百万美元', 125, '示例，含机房租金'),
    ('基准算力出租利用率', .80, '示例，独立于电量负荷率'),
    ('原年度购电最低保底电量 MWh', 0, '案例无购电量保底，仅需量保底'),
    ('资金成本率（工期）', .08, '建设期简化条件'),
    ('提速期间平均提前释放资金 百万美元', 600, '项目假设，非总投资'),
]
def cell(formula, value):
    return {'formula': '=' + formula, 'value': value}

sheets = [{'name':'Inputs','rows':[['输入','数值','口径'], *map(list,inputs)]}]
def add(name, rows):
    sheets.append({'name':name, 'rows':rows})
p = 120
energy = p * 8760 * .75
original_demand = p * 1000 * 10 * 12 / 1e6
extra_demand = p * 1000 * 8 * 12 / 1e6
original_energy = energy * 50 / 1e6
cash_collateral = 30 * .25
fees = (30 - cash_collateral) * .015
opportunity = cash_collateral * .08
cf0 = 1200 * .117
developers_cash = (cf0 - extra_demand * .5 - fees) / 1220 * 100
add('Bridge', [
    ['指标','数值','口径'],
    ['园区接电 MW',cell('Inputs!B2*Inputs!B3',p),'IT × PUE'],
    ['稳态年度电量 MWh',cell('B2*Inputs!B4*Inputs!B5',energy),'年度均值按电量负荷率'],
    ['原固定现金 百万美元',cell('B2*1000*12*Inputs!B11*MAX(Inputs!B13,Inputs!B14)/1000000',original_demand),'含既有固定、需量、容量回收'],
    ['原能源现金 百万美元',cell('MAX(B3,Inputs!B28)*Inputs!B10/1000000',original_energy),'不再叠加计入已有容量'],
    ['原购电合计 百万美元',cell('SUM(B4:B5)',original_demand+original_energy),'同负荷反事实'],
    ['新增固定现金 百万美元',cell('B2*1000*12*Inputs!B12*MAX(Inputs!B13,Inputs!B14)/1000000',extra_demand),'增量净价差；满峰值时保底不触发'],
    ['新增电费 美元/kWh',cell('B7*1000/B3',extra_demand*1000/energy),'仅增量电费，不含工程与担保'],
    ['新增电费 美元/kW月',cell('B7*1000000/(B2*1000*12)',8),'接电容量分母'],
    ['新增电费 美元/MW年',cell('B7*1000000/B2',96000),'接电容量分母'],
    ['原年度经营现金 百万美元',cell('Inputs!B8*Inputs!B9',cf0),'不另扣一次原电费'],
    ['可退还质押 百万美元',cell('Inputs!B15*Inputs!B16',cash_collateral),'融资流，与投资回报分母分开'],
    ['年度保函费 百万美元',cell('(Inputs!B15-B12)*Inputs!B18',fees),'真实现金经营扣减'],
    ['年度质押机会成本 百万美元',cell('B12*Inputs!B17',opportunity),'经济敏感性；不计实际经营现金'],
    ['原资本 百万美元',cell('Inputs!B8',1200),'含既有接网'],
    ['新资本 百万美元',cell('B15+Inputs!B7',1220),'年度电费与此额不重叠'],
    ['原现金回报率 %',cell('B11/B15*100',11.7),'税前无杠杆，不扣维持性资本（条件）'],
    ['新现金回报率 %',cell('(B11-B7*(1-Inputs!B23)-B13)/B16*100',developers_cash),'开发商按默认转付率'],
    ['下降 百分点',cell('B17-B18',11.7-developers_cash),'按同一稳定年度'],
    ['居民收入需求变化 百万美元',cell('-B7*Inputs!B19',-.6*extra_demand),'假设新增年收费全额抵扣同区'],
    ['其他工商收入需求变化 百万美元',cell('-B7-B20',-.4*extra_demand),'余额，公共工程资本的分摊另列'],
    ['居民月均账单变化 美元',cell('B20*1000000/Inputs!B20/12',-.6*extra_demand/12),'居民户数为100万'],
    ['居民电价变化 美元/kWh',cell('B20*1000000/(Inputs!B20*Inputs!B21)',-.6*extra_demand/11000),'假定固定用电量'],
    ['居民账单变化 %',cell('B23/Inputs!B22*100',-.6*extra_demand/11000/.16*100),'同比政策反事实，非同比物价'],
    ['三方平衡 百万美元',cell('SUM(B7,B20:B21)',0),'应为零'],
    ['新增电费后总额 百万美元',cell('SUM(B6:B7)',original_demand+original_energy+extra_demand),'同项目年度，未含担保'],
    ['六个月工期占用节省 百万美元',cell('Inputs!B29*Inputs!B30/2',24),'单独经济估计；不与现金回报重复'],
])
charts=[]
def chart(id,title,unit,labels,series,source,note,kind='line'):
    charts.append(dict(id=id,title=title,unit=unit,labels=labels,series=series,source=source,note=note,type=kind))
def series(name, values, formulas):
    return dict(name=name,values=values,formulas=formulas)
def source_rows(sheet, column, start, count):
    return [f'={sheet}!{column}{row}' for row in range(start, start+count)]
base = '联邦公法119-155；AEP Ohio；Digital Realty；本研究条件测算'
chart('P03','稳态年度电费按原支付与净增拆分','百万美元',['原能源','原固定及需量','新增净收费','新电费合计'],
      [series('年度电费',[original_energy,original_demand,extra_demand,original_energy+original_demand+extra_demand],
              ['=Bridge!B5','=Bridge!B4','=Bridge!B7','=Bridge!B26'])],base,
      '100 MW IT；工程和担保现金另列；净增8美元/kW月是假设。','bar')
load_rows=[['电量负荷率','月峰值比率','MWh','法前 美元/MWh','分摊后 美元/MWh']]
for row, load in enumerate([.25,.35,.45,.55,.65,.75,.85],2):
    peak=min(1,load+.25)
    k=max(peak,.85)
    e=p*8760*load
    load_rows.append([load,cell(f'MIN(1,A{row}+0.25)',peak),cell(f'Bridge!B2*Inputs!B4*A{row}',e),
                      cell(f'Inputs!B10+Bridge!B2*12000*Inputs!B11*MAX(B{row},Inputs!B13)/C{row}',50+p*12000*10*k/e),
                      cell(f'D{row}+Bridge!B2*12000*Inputs!B12*MAX(B{row},Inputs!B13)/C{row}',50+p*12000*18*k/e)])
add('Load',load_rows)
chart('P04','低负荷抬高单位电量的固定费用','美元/MWh',[f'{r[0]:.0%}' for r in load_rows[1:]],
      [series(n,[r[c]['value'] for r in load_rows[1:]],source_rows('Load',letter,2,7))
       for n,c,letter in [('原制度',3,'D'),('费用分摊后',4,'E')]],base,'横轴是电量负荷率；月峰值率比它高25个百分点，最高100%；旧费率已经有85%保底。')
yield_rows=[['电费转付率','原现金回报 %','新现金回报 %','新经济回报 %']]
for row, pct in enumerate([0,.2,.4,.5,.6,.8,1],2):
    num=cf0-extra_demand*(1-pct)-fees
    yield_rows.append([pct,cell('Bridge!B17',11.7),cell(f'(Bridge!B11-Bridge!B7*(1-A{row})-Bridge!B13)/Bridge!B16*100',num/1220*100),
                       cell(f'C{row}-Bridge!B14/Bridge!B16*100',(num-opportunity)/1220*100)])
add('Yield',yield_rows)
chart('P06','电费转付后开发商仍承担工程与信用成本','%',[f'{r[0]:.0%}' for r in yield_rows[1:]],
      [series(n,[r[c]['value'] for r in yield_rows[1:]],source_rows('Yield',letter,2,7))
       for n,c,letter in [('原现金回报',1,'B'),('新现金回报',2,'C')]],base,'100 MW IT；税前无杠杆。转付本金可变，新增非退还接网资本和保函费留在开发商。')
gpu_rows=[['出租利用率','电量负荷率','法前现金回报 %','政策后现金回报 %','政策后租价下降10% %']]
for row,u in enumerate([.4,.5,.6,.7,.8,.9,.95],2):
    load=.25+.625*u
    old=p*8760*load*50/1e6+original_demand
    gpu_rows.append([u,cell(f'0.25+0.625*A{row}',load),
                     cell(f'(Inputs!B25*A{row}-Inputs!B26-Bridge!B4-Bridge!B2*Inputs!B4*B{row}*Inputs!B10/1000000)/Inputs!B24*100',(300*u-125-old)/10),
                     cell(f'C{row}-Bridge!B7*Inputs!B23/Inputs!B24*100',(300*u-125-old-extra_demand*.5)/10),
                     cell(f'D{row}-Inputs!B25*A{row}*0.1/Inputs!B24*100',(270*u-125-old-extra_demand*.5)/10)])
add('GPU',gpu_rows)
chart('P07','出租率和租价决定算力商能否吸收电费','%',[f'{r[0]:.0%}' for r in gpu_rows[1:]],
      [series(n,[r[c]['value'] for r in gpu_rows[1:]],source_rows('GPU',letter,2,7))
       for n,c,letter in [('原制度',2,'C'),('费用分摊后',3,'D'),('分摊后租价下降10%',4,'E')]],base,
      'GPU资本及收入为假设；原电费及转付额由GPU运营方支付。设施层与算力层收益率不能相加。')

# Project spending weights follow construction milestones, GPU outlay follows
# energization. The cost-related delay represents a financing sensitivity.
scenarios=[('基准',0,0),('仅分摊',1,0),('仅提速',0,1),('联合',1,1)]
quarterly=[['情景','季度','开始施工','土建完成','园区投运','GPU上架','机房基准投资','新增电网出资','GPU投资','总投资','经营现金','营运接电MW','年份','季度索引','开工索引','土建完成索引','投运索引','上架索引','分摊开关','提速开关','经营爬坡','计费需量率']]
for index,(name,cost,speed) in enumerate(scenarios):
    for q in range(12):
        row=len(quarterly)+1
        start=1+cost*2
        build=start+5
        live=start+8-speed*2
        install=live
        weights=(.15,.20,.20,.20,.15,.10)
        basic=1200*weights[q-start] if start<=q<=build else 0
        grid=20 if cost and q==start else 0
        gpu=1000 if q==install else 0
        ramp=max(0,min(1,(q-live+1)/4))
        billed = max(.85,ramp) if q>=live else 0
        op=((cf0+original_demand)*ramp-original_demand*billed
            -cost*extra_demand*.5*billed-cost*fees*int(q>=start))/4
        quarterly.append([name,f'{2027+q//4}Q{q%4+1}',cell(f'--(N{row}=O{row})',int(q==start)),cell(f'--(N{row}=P{row})',int(q==build)),cell(f'--(N{row}=Q{row})',int(q==live)),
                          cell(f'--(N{row}=R{row})',int(q==install)),
                          cell(f'IFERROR(CHOOSE(N{row}-O{row}+1,0.15,0.2,0.2,0.2,0.15,0.1)*Inputs!B8,0)',basic),
                          cell(f'C{row}*S{row}*Inputs!B7',grid),cell(f'F{row}*Inputs!B24',gpu),cell(f'SUM(G{row}:I{row})',basic+grid+gpu),
                          cell(f'((Bridge!B11+Bridge!B4)*U{row}-Bridge!B4*V{row}-S{row}*(Bridge!B7*(1-Inputs!B23)*V{row}+Bridge!B13*--(N{row}>=O{row})))/4',op),
                          cell(f'IF(N{row}>=Q{row},Bridge!B2,0)',p if q>=live else 0),2027+q//4,q,
                          cell(f'1+2*S{row}',start),cell(f'O{row}+5',build),cell(f'O{row}+8-2*T{row}',live),cell(f'Q{row}',install),cost,speed,cell(f'MAX(0,MIN(1,(N{row}-Q{row}+1)/4))',ramp),cell(f'IF(N{row}>=Q{row},MAX(Inputs!B13,U{row}),0)',billed)])
add('Quarter',quarterly)
annual=[['年份','基准投资','仅分摊投资','仅提速投资','联合投资','基准现金','仅分摊现金','仅提速现金','联合现金','基准投运MW','仅分摊投运MW','仅提速投运MW','联合投运MW']]
for year in range(2027,2030):
    cells=[]
    for column,idx in [('J',9),('K',10),('L',11)]:
        for i in range(4):
            row_start=2+i*12+(year-2027)*4
            colvals=[row[idx]['value'] for row in quarterly[row_start-1:row_start+3]]
            cells.append(cell(f'Quarter!{column}{row_start+3}',colvals[-1]) if idx==11 else cell(f'SUM(Quarter!{column}{row_start}:{column}{row_start+3})',sum(colvals)))
    annual.append([year,*cells])
add('Annual',annual)
for id,title,unit,start,kind in [('P08','提速改变项目投资的发生年度','百万美元',1,'bar'),('P09','提速增加投运初期的经营现金','百万美元',5,'line')]:
    chart(id,title,unit,[str(y) for y in range(2027,2030)],
          [series(s[0],[row[start+i]['value'] for row in annual[1:]],source_rows('Annual',chr(65+start+i),2,3)) for i,s in enumerate(scenarios)],
          base,'同一个项目情景。融资条件延后两个季度开工；许可及接入交付提前两个季度。设备采购与上架同季。','bar' if start==1 else 'line')
# Extra audit sheets keep cash timing, guarantee arrangements and rate sensitivity
# reproducible without construing any scenario as a filed regional tariff.
add('Incidence', [
    ['年度稳态项目资本与费用（百万美元）','项目运营方','居民','其他工商业','净额'],
    ['同回收区年度收入需求变化',cell('Bridge!B7',11.52),cell('Bridge!B20',-6.912),
     cell('Bridge!B21',-4.608),cell('SUM(B2:D2)',0)],
    ['新工程一次性现金',cell('Inputs!B7',20),'待核','待核','独立工程成本，不能推定居民节省'],
    ['原工程一次性现金',cell('Inputs!B6',20),'待核','待核','已包括在原资本内'],
    ['可退还资金占用',cell('Bridge!B12',7.5),None,None,'不是对居民的抵扣'],
])
guarantees = [['信用条件','质押比例','面额 百万美元','质押资金 百万美元',
               '保函费 百万美元/年','机会成本 百万美元/年','合计经济成本 百万美元/年']]
for row,(name,ratio) in enumerate([('不要求现金质押的保函',0),('基准混合质押',.25),('全现金质押',1)],2):
    c = 30*ratio
    fee = (30-c)*.015
    opp = c*.08
    guarantees.append([name,ratio,cell('Inputs!B15',30),cell(f'B{row}*C{row}',c),
                      cell(f'(C{row}-D{row})*Inputs!B18',fee),cell(f'D{row}*Inputs!B17',opp),
                      cell(f'SUM(E{row}:F{row})',fee+opp)])
add('Guarantee',guarantees)
add('Firmness', [
    ['非保障服务及替代供电折算','数值','说明'],
    ['费率下降比例', .25, '新收费的折扣，假设，无全国统一折扣'],
    ['限电时段损失 百万美元/小时', .075, '包含可避免的贡献利润净额及服务赔付，情景'],
    ['年备援现金成本 百万美元', .8, '燃料/运维/燃料输送，条件；不含新增设备投入'],
    ['年净现金可承受限电小时',cell('(Bridge!B7*B2-B4)/B3',(11.52*.25-.8)/.075),'固定费节省可抵负荷中断和备援'],
    ['工期敏感性 临界月份',cell('(Inputs!B7+Bridge!B7/2)/(Inputs!B29*Inputs!B30)*12',(20+11.52/2)/48*12),
     '只比较资本加首半年电费与工期资金占用；现金收益与年度成本的持续性另算'],
    ['GPU年度经营现金盈亏平衡利用率',cell('(Inputs!B26+Bridge!B4+Bridge!B2*Inputs!B4*0.25*Inputs!B10/1000000+Bridge!B7*Inputs!B23)/(Inputs!B25-Bridge!B2*Inputs!B4*0.625*Inputs!B10/1000000)',(125+14.4+13.14+5.76)/(300-32.85)),
     '假定满需量和25%最低电量负荷；无债务或设备更新'],
    ['租金下跌10%时同一盈亏平衡利用率',cell('(Inputs!B26+Bridge!B4+Bridge!B2*Inputs!B4*0.25*Inputs!B10/1000000+Bridge!B7*Inputs!B23)/(Inputs!B25*0.9-Bridge!B2*Inputs!B4*0.625*Inputs!B10/1000000)',(125+14.4+13.14+5.76)/(270-32.85)),
     '相同合同转付及电费'],
])
add('AEP_Ohio', [
    ['俄亥俄旧制度公开分项','数值','口径'],
    ['合同接电 MW',125,'情景'],
    ['峰值 MW',100,'情景'],
    ['年度电量负荷率',.75,'情景'],
    ['最低计费需量率',.85,'DCT Sheet 223；使用稳态最高档，忽略更高历史峰值'],
    ['基础输电需求 USD/kW月',6.63,'已公布的输电电压等级分项，价目表第155页'],
    ['基础输电电量 USD/kWh',.0003716,'0.03716 美分/kWh，价目表第155页'],
    ['固定客户费 USD/月',26800,'6800+20000，价目表第115页'],
    ['年度实际电量 kWh',cell('B2*1000*B4*Inputs!B4',821250000),'普通年'],
    ['当月基础计费需量 kW',cell('MAX(B3,B2*B5)*1000',106250),'不含更高过去11个月峰值'],
    ['可识别输电旧费 百万美元/年',cell('(B10*B6*12+B9*B7)/1000000',(106250*6.63*12+821250000*.0003716)/1000000),'能源、容量及其他附加费另计'],
    ['客户固定旧费 百万美元/年',cell('B8*12/1000000',.3216),'未计税及其他分项'],
    ['公开分项小计 百万美元/年',cell('SUM(B11:B12)',(106250*6.63*12+821250000*.0003716)/1000000+.3216),'并非全口径账单；法后差额待核'],
])
args.output.write_text(json.dumps({'sheets':sheets,'charts':charts},ensure_ascii=False,indent=2),encoding='utf-8')
