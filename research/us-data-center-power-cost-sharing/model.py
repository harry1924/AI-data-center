"""Build a common data model by recalculating the exact delivered Excel formulas."""
import argparse
import json
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import openpyxl

HERE = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("output", type=Path)
parser.add_argument("--parameters", type=Path, default=HERE / "parameters.json")
args = parser.parse_args()
parameters = json.loads(args.parameters.read_text(encoding="utf-8"))
inputs = {int(row): spec["value"] for row, spec in parameters.items()}
sheets = []
charts = []


def add(name, rows):
    sheets.append({"name": name, "rows": rows})


def cell(formula):
    return {"formula": "=" + formula}


def chart(id, title, unit, x_title, labels, specs, note, kind="line"):
    charts.append({
        "id": id, "title": title, "unit": unit, "x_title": x_title, "labels": labels,
        "series": [{"name": name, "formulas": formulas} for name, formulas in specs],
        "source": "联邦公法119-155；AEP Ohio；Digital Realty；本研究条件测算",
        "note": note, "type": kind,
    })


def references(sheet, column, first, count):
    return [f"={sheet}!{column}{row}" for row in range(first, first + count)]


def column_series(sheet, columns, size):
    return [(name, references(sheet, col, 2, size)) for name, col in columns]


def electric_load(utilization):
    return f"MIN(1,MAX(Inputs!B35,Inputs!B5+Inputs!B36*({utilization}-Inputs!B27)))"


def annual_energy_cost(load):
    return f"MAX(Bridge!B2*Inputs!B4*({load}),Inputs!B28)*Inputs!B10/1000000"


def annual_opex(total, variable, ramp):
    return f"Inputs!B{total}*(1-Inputs!B{variable}+Inputs!B{variable}*({ramp}))"


def recalc():
    office = shutil.which("soffice")
    if not office:
        raise RuntimeError("LibreOffice soffice is required to evaluate the model's Excel formulas.")
    with TemporaryDirectory(prefix="power-model-") as temp:
        root = Path(temp)
        source = openpyxl.Workbook()
        source.remove(source.active)
        for spec in sheets:
            worksheet = source.create_sheet(spec["name"])
            for row in spec["rows"]:
                worksheet.append([value["formula"] if isinstance(value, dict) else value for value in row])
        source.save(root / "formulas.xlsx")
        output = root / "calculated"
        command = [office, f"-env:UserInstallation={(root / 'profile').as_uri()}", "--headless",
                   "--convert-to", "xlsx", "--outdir", str(output), str(root / "formulas.xlsx")]
        subprocess.run(command, check=True, capture_output=True, timeout=80)
        workbook = openpyxl.load_workbook(output / "formulas.xlsx", data_only=True)
        if abs(workbook["Bridge"]["B2"].value - inputs[2]*inputs[3]) > 1e-8:
            raise RuntimeError("Calc did not recalculate the input capacity bridge.")
        for spec in sheets:
            worksheet = workbook[spec["name"]]
            for row_index, row in enumerate(spec["rows"], 1):
                for col_index, value in enumerate(row, 1):
                    if isinstance(value, dict):
                        computed = worksheet.cell(row_index, col_index)
                        if computed.data_type == "e" or computed.value is None:
                            raise ValueError(f"{worksheet.title}!{computed.coordinate}: {computed.value}")
                        value["value"] = computed.value
        for chart_spec in charts:
            for series in chart_spec["series"]:
                linked = [formula[1:].split("!") for formula in series["formulas"]]
                series["values"] = [workbook[sheet][coordinate].value for sheet, coordinate in linked]
            for annotation in chart_spec.get("annotations", []):
                value_sheet, value_ref = annotation["height_formula"][1:].split("!")
                label_sheet, label_ref = annotation["label_formula"][1:].split("!")
                annotation["value"] = workbook[value_sheet][value_ref].value
                annotation["text"] = annotation.get("prefix", "") + f"{workbook[label_sheet][label_ref].value:.2f}"


add("Inputs", [["输入", "数值", "口径"], *[
    [parameters[str(i)]["label"], inputs[i], parameters[str(i)]["note"]]
    for i in range(2, len(inputs) + 2)
]])

add("Bridge", [
    ["指标", "数值", "口径"],
    ["园区接电 MW", cell("Inputs!B2*Inputs!B3"), "IT × PUE"],
    ["稳态年度电量 MWh", cell("B2*Inputs!B4*Inputs!B5"), "接电容量 × 小时 × 电量负荷率"],
    ["原固定现金 百万美元", cell("B2*12000*Inputs!B11*MAX(Inputs!B13,Inputs!B14)/1000000"), "GPU运营方直接支付"],
    ["原能源现金 百万美元", cell("MAX(B3,Inputs!B28)*Inputs!B10/1000000"), "GPU运营方直接支付"],
    ["原购电合计 百万美元", cell("SUM(B4:B5)"), "同负荷反事实"],
    ["新增固定现金 百万美元", cell("B2*12000*Inputs!B12*MAX(Inputs!B13,Inputs!B14)/1000000"), "开发商先付再按租约转付"],
    ["新增电费 美元/kWh", cell("B7*1000/B3"), "不含工程与担保"],
    ["新增电费 美元/kW月", cell("B7*1000000/(B2*12000)"), "接电容量分母"],
    ["新增电费 美元/MW年", cell("B7*1000000/B2"), "接电容量分母"],
    ["原年度经营现金 百万美元", cell("Inputs!B8*Inputs!B9"), "机房租金减外部机房运维"],
    ["可退还质押 百万美元", cell("Inputs!B15*Inputs!B16"), "融资流，单列于资产投资"],
    ["年度保函费 百万美元", cell("(Inputs!B15-B12)*Inputs!B18"), "实际付现"],
    ["年度质押机会成本 百万美元", cell("B12*Inputs!B17"), "经济成本，非经营付款"],
    ["原资本 百万美元", cell("Inputs!B8"), "含既有接网"],
    ["新资本 百万美元", cell("B15+Inputs!B7"), "同一工程费用不进年度电费"],
    ["原现金回报率 %", cell("B11/B15*100"), "稳定年度税前无杠杆"],
    ["新现金回报率 %", cell("(B11-B7*(1-Inputs!B23)-B13)/B16*100"), "由机房运营方承担留存部分"],
    ["下降 百分点", cell("B17-B18"), "同一稳定年度"],
    ["居民收入需求变化 百万美元", cell("-B7*Inputs!B19"), "通用情景，假定全额抵扣"],
    ["其他工商收入需求变化 百万美元", cell("-B7-B20"), "通用情景，回收区内余额"],
    ["居民月均账单变化 美元", cell("B20*1000000/Inputs!B20/12"), "通用情景"],
    ["居民电价变化 美元/kWh", cell("B20*1000000/(Inputs!B20*Inputs!B21)"), "用电量固定"],
    ["居民账单变化 %", cell("B23/Inputs!B22*100"), "政策反事实"],
    ["三方平衡 百万美元", cell("SUM(B7,B20:B21)"), "零"],
    ["新增电费后总额 百万美元", cell("SUM(B6:B7)"), "含原电费与净增"],
    ["工期资金占用节省 百万美元", cell("Inputs!B29*Inputs!B30*Inputs!B38/4"), "经济成本估计，另列"],
])

add("Cash_Ledger", [
    ["稳态各方现金 百万美元", "开发商原", "GPU商原", "园区原", "开发商新", "GPU商新", "园区新"],
    ["对外算力收入", 0, cell("Inputs!B25*Inputs!B27"), cell("SUM(B2:C2)"), 0, cell("C2"), cell("SUM(E2:F2)")],
    ["内部机房合同租金", cell("Bridge!B11+Inputs!B31"), cell("-B3"), cell("SUM(B3:C3)"), cell("B3"), cell("-E3"), cell("SUM(E3:F3)")],
    ["机房外部运维", cell("-Inputs!B31"), 0, cell("SUM(B4:C4)"), cell("B4"), 0, cell("SUM(E4:F4)")],
    ["GPU外部运维", 0, cell("-Inputs!B26"), cell("SUM(B5:C5)"), 0, cell("C5"), cell("SUM(E5:F5)")],
    ["原电力采购", 0, cell("-Bridge!B6"), cell("SUM(B6:C6)"), 0, cell("C6"), cell("SUM(E6:F6)")],
    ["新增电网付款", 0, 0, 0, cell("-Bridge!B7"), 0, cell("SUM(E7:F7)")],
    ["内部电费转付", 0, 0, 0, cell("Bridge!B7*Inputs!B23"), cell("-E8"), cell("SUM(E8:F8)")],
    ["外部保函费", 0, 0, 0, cell("-Bridge!B13"), 0, cell("SUM(E9:F9)")],
    ["现金收益", *[cell(f"SUM({col}2:{col}9)") for col in "BCDEFG"]],
    ["投入资本", cell("Bridge!B15"), cell("Inputs!B24"), cell("SUM(B11:C11)"), cell("Bridge!B16"), cell("C11"), cell("SUM(E11:F11)")],
    ["现金收益率 %", *[cell(f"{col}10/{col}11*100") for col in "BCDEFG"]],
    ["内部租金与转付抵销", 0, 0, cell("SUM(D3,D8)"), 0, 0, cell("SUM(G3,G8)")],
])

case = f"{inputs[2]:g}MW IT条件"
add("Power_Bridge", [
    ["项目", "隐藏起点", "既有电量费", "既有固定与需量费", "净增固定与需量费", "柱顶", "图内金额"],
    ["原电费", 0, cell("Bridge!B5"), cell("Bridge!B4"), 0, cell("SUM(B2:E2)"), cell("Bridge!B6")],
    ["扣除旧责任后的净增", cell("Bridge!B6"), 0, 0, cell("Bridge!B7"), cell("SUM(B3:E3)"), cell("Bridge!B7")],
    ["新电费", 0, cell("Bridge!B5"), cell("Bridge!B4"), cell("Bridge!B7"), cell("SUM(B4:E4)"), cell("Bridge!B26")],
])
chart("P03", f"{case}：年度电费成本桥", "年度电费（百万美元）", "",
      ["原电费", "抵扣后净增", "新电费"], column_series("Power_Bridge", [
          ("桥接起点", "B"), ("原能源费", "C"), ("原固定与需量费", "D"), ("净增固定与需量费", "E")
      ], 3), "净增为已扣除旧责任后的条件费率。图中净增从原电费起点向上叠加，工程出资和担保另计。", "waterfall")
charts[-1]["series"][0]["hidden"] = True
for spec, color in zip(charts[-1]["series"][1:], ("#0070C0", "#62A7D3", "#C00000")):
    spec["color"] = color
charts[-1]["annotations"] = [
    {"index": index, "height_formula": f"=Power_Bridge!F{index+2}",
     "label_formula": f"=Power_Bridge!G{index+2}", "prefix": "+" if index == 1 else ""}
    for index in range(3)
]
load = [["电量负荷率", "月峰比率", "MWh", "原单位电费", "新单位电费"]]
for row, fraction in enumerate(range(25, 86, 10), 2):
    load.append([fraction / 100, cell(f"MIN(1,A{row}+0.25)"), cell(f"Bridge!B2*Inputs!B4*A{row}"),
                 cell(f"(MAX(C{row},Inputs!B28)*Inputs!B10+Bridge!B2*12000*Inputs!B11*MAX(B{row},Inputs!B13))/C{row}"),
                 cell(f"D{row}+Bridge!B2*12000*Inputs!B12*MAX(B{row},Inputs!B13)/C{row}")])
add("Load", load)
chart("P04", f"{case}：低负荷抬高单位电费", "单位电量电费（美元/MWh）", "电量负荷率（%）",
      [str(round(r[0]*100)) for r in load[1:]], column_series("Load", [("原制度", "D"), ("分摊后", "E")], 7),
      "月峰率比年电量负荷率高25个百分点且不超过100%；两组均有既有需量保底。")
yields = [["转付率", "原回报 %", "新现金回报 %", "新经济回报 %"]]
for row, fraction in enumerate(range(0, 101, 20), 2):
    yields.append([fraction/100, cell("Bridge!B17"),
                   cell(f"(Bridge!B11-Bridge!B7*(1-A{row})-Bridge!B13)/Bridge!B16*100"),
                   cell(f"C{row}-Bridge!B14/Bridge!B16*100")])
add("Yield", yields)
chart("P06", f"{case}：转付缓释机房回报降幅", "机房年度现金投资回报率（%）", "新增电费转付率（%）",
      [str(round(r[0]*100)) for r in yields[1:]], column_series("Yield", [("原现金回报", "B"), ("新现金回报", "C")], 6),
      "税前无杠杆的稳定年度。新增工程出资进入分母，现金保函费及留存电费进入分子。")

gpu = [["出租率", "电量负荷率", "原经营回报 %", "新经营回报 %", "新经营且降价 %", "新扣准备后 %", "原扣准备后 %"]]
for row, fraction in enumerate(range(40, 101, 10), 2):
    operating_cost = annual_opex(26, 46, f"A{row}/Inputs!B27")
    gpu.append([fraction/100, cell(electric_load(f"A{row}")),
                cell(f"(Inputs!B25*A{row}+Cash_Ledger!C3-{operating_cost}-Bridge!B4-{annual_energy_cost(f'B{row}')})/Inputs!B24*100"),
                cell(f"C{row}-Cash_Ledger!E8/Inputs!B24*100"),
                cell(f"D{row}-Inputs!B25*A{row}*Inputs!B34/Inputs!B24*100"),
                cell(f"D{row}-GPU_Capital!B2/Inputs!B24*100"),
                cell(f"C{row}-GPU_Capital!B2/Inputs!B24*100")])
add("GPU", gpu)
chart("P07", f"{case}：GPU现金回报（{inputs[32]:g}年·残值{inputs[33]:.0%}）", "GPU年度现金收益占投入（%）", "GPU出租率（%）",
      [str(round(r[0]*100)) for r in gpu[1:]],
      column_series("GPU", [("原经营", "C"), ("新经营", "D"), (f"新经营·降价{inputs[34]:.0%}", "E"),
                            ("原扣回收准备", "G"), ("新扣回收准备", "F")], 7),
      "机房合同租金固定。两条扣准备线使用同一设备寿命和残值，未贴现，不重复扣会计折旧。")
for spec, color in zip(charts[-1]["series"], ("#0070C0", "#C00000", "#21A38C", "#7030A0", "#E38B12")):
    spec["color"] = color

add("IREN_Reference", [
    ["Childress 200 MW IT 综合项目（百万美元）", "金额或比例", "范围"],
    ["IT容量 MW", 200, "公司2025-11-03披露，微软合同"],
    ["预计全投产年收入", 1940, "公司预计，不是已实现"],
    ["预计项目现金EBITDA率", .85, "公司预计，含场址直接运营费用"],
    ["隐含年度直接现金成本", cell("B3*(1-B4)"), "含项目披露已计电力及直接运维"],
    ["综合年度项目经营现金代理", cell("B3-B5"), "公司项目现金 EBITDA 代理"],
    ["GPU及附属设备投入", 5800, "公司预计"],
    ["机房成本下限 USDm/MW", 14, "公司预计"],
    ["机房成本上限 USDm/MW", 16, "公司预计"],
    ["综合资本下限", cell("B7+B2*B8"), "设备与同场址机房均入分母"],
    ["综合资本上限", cell("B7+B2*B9"), "设备与同场址机房均入分母"],
    ["设备回收年限", 5, "合同平均期限情景；零残值"],
    ["年度设备回收准备", cell("B7/B12"), "不与折旧叠加，不含再融资"],
    ["机房和GPU结合年度原现金回报区间下限 %", cell("B6/B11*100"), "预测经营现金代理"],
    ["机房和GPU结合年度原现金回报区间上限 %", cell("B6/B10*100"), "预测经营现金代理"],
    ["原年度扣设备准备后现金", cell("B6-B13"), "零残值的压力测试"],
    ["原扣设备准备后回报区间下限 %", cell("B16/B11*100"), "同资产范围"],
    ["原扣设备准备后回报区间上限 %", cell("B16/B10*100"), "同资产范围"],
    ["同单位电费冲击 百万美元", cell("Bridge!B7*B2/Inputs!B2"), "100 MW 条件价差按 IT 容量线性放缩；不预测得州适用和真实电价"],
    ["反事实扣准备后的年度现金", cell("B16-B19"), "综合项目内部不重复转付"],
    ["反事实回报下降下限 百分点", cell("B19/B11*100"), "同样的资本范围，纯年度电费敏感性"],
    ["反事实回报下降上限 百分点", cell("B19/B10*100"), "同样的资本范围，纯年度电费敏感性"],
])

# Thresholds solve the electricity floor, linear load and capped load segments
# together. Rows in the threshold table can be above 100% (infeasible).
def threshold(row):
    return (f'IF(B{row}<=0,"不可达",MAX(0,(C{row}+MAX(Inputs!B28,Bridge!B2*Inputs!B4*Inputs!B35)*Inputs!B10/1000000)/B{row},'
            f'MIN((C{row}+Bridge!B2*Inputs!B4*(Inputs!B5-Inputs!B36*Inputs!B27)*Inputs!B10/1000000)/MAX(B{row}-Bridge!B2*Inputs!B4*Inputs!B36*Inputs!B10/1000000,0.000001),'
            f'(C{row}+MAX(Inputs!B28,Bridge!B2*Inputs!B4)*Inputs!B10/1000000)/B{row})))')


add("GPU_Capital", [
    ["条件测算", "数值", "说明"],
    ["年度设备回收准备 百万美元", cell("Inputs!B24*(1-Inputs!B33)/Inputs!B32+Inputs!B44"), "设备资本减残值除以年限，额外维护只记未重复部分"],
    ["基准出租率新GPU经营现金 百万美元", cell("Cash_Ledger!F10"), "基准出租率见Inputs"],
    ["基准出租率回收准备后现金 百万美元", cell("B3-B2"), "未考虑债务与贴现"],
    ["4年、零残值回收准备", cell("Inputs!B24/4+Inputs!B44"), "短寿命压力测试"],
    ["6年、20%残值回收准备", cell("Inputs!B24*0.8/6+Inputs!B44"), "高残值敏感性，非观察价格"],
])
threshold_rows = [["出租率阈值", "满租年收入", "固定外部与合约成本", "所需出租率"]]
for row, (name, price, incremental, capital) in enumerate([
    ("原经营收支", "1", False, False), ("新经营收支", "1", True, False),
    ("新经营收支且下游降价", "1-Inputs!B34", True, False),
    ("新经营及资本回收", "1", True, True), ("新经营及资本回收且下游降价", "1-Inputs!B34", True, True),
], 2):
    fixed = "Cash_Ledger!B3+Inputs!B26*(1-Inputs!B46)+Bridge!B4"
    if incremental:
        fixed += "+Cash_Ledger!E8"
    if capital:
        fixed += "+GPU_Capital!B2"
    threshold_rows.append([name, cell(f"Inputs!B25*({price})-Inputs!B26*Inputs!B46/Inputs!B27"), cell(fixed), cell(threshold(row))])
add("Thresholds", threshold_rows)
replacement_rows = [["服务年限", "残值率", "设备年度回收准备 百万美元", "满租后的回收差额 百万美元"]]
for life in (4, 5, 6):
    for salvage in (0, 0.1, 0.2):
        row = len(replacement_rows)+1
        replacement_rows.append([life, salvage, cell(f"Inputs!B24*(1-B{row})/A{row}+Inputs!B44"),
                                 cell(f"GPU!D8*Inputs!B24/100-C{row}")])
add("GPU_Replacement", replacement_rows)


scenarios = [("基准", 0, 0), ("仅分摊", 1, 0), ("仅提速", 0, 1), ("联合", 1, 1)]
scenario_colors = dict(zip((name for name, *_ in scenarios), ("#0070C0", "#C00000", "#21A38C", "#7030A0")))
quarters_per_case = 16  # Include a 2030 transition check, while plots and Annual stop at 2029.
quarterly = [["情景","季度","开工","土建完成","通电","GPU验收","机房基准投资","新增接网出资","GPU付款","总投资",
              "开发商净经营现金","通电MW","年份","季度索引","开工索引","土建完成索引","通电索引","GPU验收索引",
              "分摊开关","提速开关","经营爬坡","计费率","GPU净经营现金","园区净经营现金","累计总投资","累计园区净经营现金","机房租金","电费转付","原电费","新增电费","保函费","出租率","电量负荷率","原能源费","原固定费","机房外部运维","GPU外部运维","对外算力收入","GPU已验收资本"]]
for name, cost, speed in scenarios:
    for q in range(quarters_per_case):
        r = len(quarterly)+1
        quarterly.append([
            name, f"{2027+q//4}Q{q%4+1}",
            *[cell(f"--(N{r}={col}{r})") for col in "OPQR"],
            cell(f"IFERROR(CHOOSE(N{r}-O{r}+1,0.15,0.2,0.2,0.2,0.15,0.1)*Inputs!B8,0)"),
            cell(f"C{r}*S{r}*Inputs!B7"),
            cell(f"Inputs!B24*(Inputs!B39*--(N{r}=MAX(O{r},R{r}-2))+Inputs!B40*--(N{r}=MAX(O{r},R{r}-1))+(1-Inputs!B39-Inputs!B40)*F{r})"),
            cell(f"SUM(G{r}:I{r})"),
            cell(f"AA{r}-AJ{r}+AB{r}-AD{r}-AE{r}"),
            cell(f"IF(N{r}>=Q{r},Bridge!B2,0)"), 2027+q//4, q,
            cell(f"Inputs!B41+Inputs!B37*S{r}"), cell(f"O{r}+Inputs!B42"),
            cell(f"MAX(P{r},O{r}+Inputs!B43-Inputs!B38*T{r})"), cell(f"Q{r}"), cost, speed,
            cell(f"MAX(0,MIN(1,(N{r}-Q{r}+1)/4))"), cell(f"IF(N{r}>=Q{r},MAX(Inputs!B13,Inputs!B14),0)"),
            cell(f"AL{r}-AK{r}-AA{r}-AB{r}-AC{r}"),
            cell(f"K{r}+W{r}"), cell(f"SUM(J{r-q}:J{r})"), cell(f"SUM(X{r-q}:X{r})"),
            cell(f"IF(N{r}>=R{r},Cash_Ledger!B3/4,0)"), cell(f"AD{r}*Inputs!B23"),
            cell(f"SUM(AH{r}:AI{r})"),
            cell(f"Bridge!B2*12000*Inputs!B12*V{r}*S{r}/4000000"),
            cell(f"Bridge!B13*S{r}*--(N{r}>=O{r})/4"),
            cell(f"Inputs!B27*U{r}"),
            cell(f"IF(N{r}>=Q{r},{electric_load(f'AF{r}')},0)"),
            cell(f"IF(N{r}>=Q{r},{annual_energy_cost(f'AG{r}')}/4,0)"),
            cell(f"Bridge!B2*12000*Inputs!B11*V{r}/4000000"),
            cell(f"IF(N{r}>=Q{r},{annual_opex(31,45,f'U{r}')}/4,0)"),
            cell(f"IF(N{r}>=R{r},{annual_opex(26,46,f'U{r}')}/4,0)"),
            cell(f"Inputs!B25*AF{r}/4"),
            cell(f"IF(N{r}>=R{r},Inputs!B24,0)"),
        ])
add("Quarter", quarterly)
annual = [["年份"] + [name + metric for metric in ("投资", "开发商现金", "接电MW", "园区现金") for name, *_ in scenarios]]
for year in range(2027, 2030):
    first = [2+i*quarters_per_case+(year-2027)*4 for i in range(4)]
    annual.append([year] + [
        cell(f"Quarter!{col}{r+3}" if col=="L" else f"SUM(Quarter!{col}{r}:{col}{r+3})")
        for col in "JKLX" for r in first
    ])
add("Annual", annual)
q_labels = [f"{str(2027+q//4)[2:]}Q{q%4+1}" for q in range(12)]
quarter_chart = [["季度"] + [name+metric for metric in ("累计投资差", "累计园区现金") for name, *_ in scenarios]]
for q, label in enumerate(q_labels):
    quarter_chart.append([label, *[cell(f"Quarter!Y{2+q+i*quarters_per_case}-Quarter!Y{2+q}") for i in range(4)],
                          *[cell(f"Quarter!Z{2+q+i*quarters_per_case}") for i in range(4)]])
add("Quarter_Charts", quarter_chart)
for id, title, unit, columns in [
    ("P08", "累计投资差额", "累计投资较基准差额（百万美元）", "CDE"),
    ("P09", "园区经营现金爬坡", "累计园区经营现金（百万美元）", "FGHI"),
]:
    names = [s[0] for s in (scenarios if id=="P09" else scenarios[1:])]
    chart(id, f"{case}：{title}", unit, "项目季度", q_labels,
          column_series("Quarter_Charts", list(zip(names, columns)), 12),
          "融资延后、供电提前和分期设备付款是时点敏感性设置。Quarter工作表显示每季开工、接电、验收和付款。")
    charts[-1]["tick_step"] = 3
    for spec in charts[-1]["series"]:
        spec["color"] = scenario_colors[spec["name"]]


add('Incidence', [['年度稳态项目资本与费用（百万美元）', '项目运营方', '居民', '其他工商业', '净额'], ['同回收区年度收入需求变化', cell('Bridge!B7'), cell('Bridge!B20'), cell('Bridge!B21'), cell('SUM(B2:D2)')], ['新工程一次性现金', cell('Inputs!B7'), '待核', '待核', '独立工程成本，不能推定居民节省'], ['原工程一次性现金', cell('Inputs!B6'), '待核', '待核', '已包括在原资本内'], ['可退还资金占用', cell('Bridge!B12'), None, None, '不是对居民的抵扣']])
guarantees = [['信用条件', '质押比例', '面额 百万美元', '质押资金 百万美元', '保函费 百万美元/年', '机会成本 百万美元/年', '合计经济成本 百万美元/年']]
for row, (name, ratio) in enumerate([('不要求现金质押的保函', 0), ('基准混合质押', 0.25), ('全现金质押', 1)], 2):
    guarantees.append([name, cell('Inputs!B16') if row == 3 else ratio, cell('Inputs!B15'), cell(f'B{row}*C{row}'), cell(f'(C{row}-D{row})*Inputs!B18'), cell(f'D{row}*Inputs!B17'), cell(f'SUM(E{row}:F{row})')])
add('Guarantee', guarantees)
add('Firmness', [['非保障服务及替代供电折算', '数值', '说明'], ['费率下降比例', 0.25, '新收费的折扣，假设，无全国统一折扣'], ['限电时段损失 百万美元/小时', 0.075, '包含可避免的贡献利润净额及服务赔付，情景'], ['年备援现金成本 百万美元', 0.8, '燃料/运维/燃料输送，条件；不含新增设备投入'], ['年净现金可承受限电小时', cell('(Bridge!B7*B2-B4)/B3'), '固定费节省可抵负荷中断和备援'], ['工期敏感性 临界月份', cell('(Inputs!B7+Bridge!B7/2)/(Inputs!B29*Inputs!B30)*12'), '只比较资本加首半年电费与工期资金占用；现金收益与年度成本的持续性另算']])
add('AEP_Ohio', [['俄亥俄旧制度公开分项', '数值', '口径'], ['合同接电 MW', 125, '情景'], ['峰值 MW', 100, '情景'], ['年度电量负荷率', 0.75, '情景'], ['最低计费需量率', 0.85, 'DCT Sheet 223；使用稳态最高档，忽略更高历史峰值'], ['基础输电需求 USD/kW月', 6.63, '已公布的输电电压等级分项，价目表第155页'], ['基础输电电量 USD/kWh', 0.0003716, '0.03716 美分/kWh，价目表第155页'], ['固定客户费 USD/月', 26800, '6800+20000，价目表第115页'], ['年度实际电量 kWh', cell('B2*1000*B4*Inputs!B4'), '普通年'], ['当月基础计费需量 kW', cell('MAX(B3,B2*B5)*1000'), '不含更高过去11个月峰值'], ['可识别输电旧费 百万美元/年', cell('(B10*B6*12+B9*B7)/1000000'), '能源、容量及其他附加费另计'], ['客户固定旧费 百万美元/年', cell('B8*12/1000000'), '未计税及其他分项'], ['公开分项小计 百万美元/年', cell('SUM(B11:B12)'), '并非全口径账单；法后差额待核']])

recalc()
args.output.write_text(json.dumps({"sheets": sheets, "charts": charts}, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
