"""Reader-facing page, chart and quotation tables for the published roadshow."""
import ast
import csv
from dataclasses import dataclass
from functools import cache
import json
import math
from pathlib import Path
import re

from xlsxwriter.utility import xl_col_to_name

import chart_delivery as charts
from claims_first import add_claims as first_pages
from claims_last import add_claims as last_pages
from investment_calculator import SHEET as CALCULATOR, write_calculator

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"
REVISION = "fe2a234074ba7cd1ba1ea753a0ed9db59a2301e3"
SOURCE_URL = f"https://github.com/harry1924/AI-data-center/blob/{REVISION}/research/us-gdp-quarterly-forecast/data/"
INDEX, NUMBERS, SERIES, INPUTS = "按页查阅", "正文数字", "配图数据", "正文取数"
HEAD = 3  # zero-based header row
START = HEAD + 1
STATE = {"actual":"历史", "nowcast":"即时估计", "forecast":"条件预测", "conditional":"条件情景"}
SCOPE = {
    "G13a":"八家 AI 股票", "G13b":"居民全部上市股票（含海外）",
    "G13c":"八家 AI 股票", "G13d":"居民全部上市股票（含海外）",
    "G13e":"仅美国上市股票", "P06R_US_GDP":"仅美国上市股票",
}


@cache
def csv_records(filename):
    with (DATA / filename).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def matches(actual, expected):
    if actual == str(expected):
        return True
    try:
        return math.isclose(float(actual), float(expected), rel_tol=0, abs_tol=1e-10)
    except (ValueError, TypeError):
        return False


@dataclass(frozen=True)
class Input:
    file: str
    field: str
    selection: str
    location: str
    value: float


@dataclass
class Claim:
    page: int
    label: str
    period: str
    case: str
    unit: str
    shown: str
    expression: str
    inputs: tuple
    value: float


def calculate(expression, inputs):
    tree = ast.parse(expression, mode="eval")
    allowed = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.UAdd, ast.USub, ast.Add, ast.Sub,
               ast.Div, ast.Mult, ast.Name, ast.Load, ast.Constant)
    if any(not isinstance(n, allowed) for n in ast.walk(tree)):
        raise ValueError(expression)
    values = {chr(97+i): source.value for i,source in enumerate(inputs)}
    return eval(compile(tree, "<workbook arithmetic>", "eval"), {"__builtins__":{}}, values)


class Claims:
    def __init__(self):
        self.items = []

    def _lookup(self, file, field, conditions, count):
        records = csv_records(file)
        subset = [(i, row) for i,row in enumerate(records, 2)
                  if all(matches(row[k],v) for k,v in conditions.items())]
        selector = "，".join(f"{k}={v}" for k,v in conditions.items()) or "全表"
        if count:
            if not subset:
                raise ValueError((file, selector))
            value = len({row[field] for _,row in subset if row[field]})
            return Input(file, field, selector+"；非空值去重计数", f"第 {subset[0][0]}-{subset[-1][0]} 行", value)
        if len(subset) != 1:
            raise ValueError((file, selector, len(subset)))
        line, row = subset[0]
        return Input(file, field, selector, f"第 {line} 行", float(row[field]))

    def ref(self, file, field, **conditions):
        return self._lookup(file, field, conditions, False)

    def count(self, file, field, **conditions):
        return self._lookup(file, field, conditions, True)

    def param(self, file, path):
        value = json.loads((DATA / file).read_text())
        for key in path.split("."):
            value = value[int(key)] if isinstance(value, list) else value[key]
        if isinstance(value, list):
            return Input(file, path, "数组元素个数", path, len(value))
        return Input(file, path, "中心设定", path, float(value))

    def add(self, page, label, period, scenario, unit, displayed, expression, *refs):
        value = calculate(expression, refs)
        if not math.isclose(round(value, len(displayed.partition(".")[2])), float(displayed), abs_tol=1e-9):
            raise ValueError(f"Slide {page}: {label}, computed {value}, printed {displayed}")
        self.items.append(Claim(page,label,period,scenario,unit,displayed,expression,refs,value))


def formats(book):
    base = {"font_name":"Microsoft YaHei", "font_size":10, "valign":"vcenter"}
    def style(**kwargs):
        return book.add_format({**base, **kwargs})
    return {
        "title":style(font_size=16,bold=True,font_color="FFFFFF",bg_color="003296"),
        "note":style(font_color="335277",text_wrap=True),
        "header":style(bg_color="DDEBFA",font_color="003296",bold=True,text_wrap=True),
        "text":style(text_wrap=True),
        "link":style(font_color="003296",underline=True,text_wrap=True),
        "number":style(num_format="0.000000;[Red](0.000000);0.000000"),
        "input":style(num_format="0.000000;[Red](0.000000);0.000000",font_color="005AA0"),
        "flag":style(bg_color="E5F3FA",font_color="003296"),
    }


def layout(book, name, title, note, columns, widths, fmt):
    ws = charts.sheet(book,name)
    last = len(columns)-1
    ws.merge_range(0,0,0,last,title,fmt["title"])
    ws.set_row(0,34)
    ws.merge_range(1,0,1,last,note,fmt["note"])
    ws.set_row(1,35)
    if name != INDEX:
        jump(ws,2,0,INDEX,0,"返回目录",fmt)
    ws.write_row(HEAD,0,columns,fmt["header"])
    ws.set_row(HEAD,26)
    for col,width in enumerate(widths):
        ws.set_column(col,col,width)
    ws.freeze_panes(START,1)
    ws.set_landscape()
    ws.fit_to_pages(1,0)
    ws.repeat_rows(0,HEAD)
    return ws


def jump(ws, row, col, sheet, dest, label, fmt):
    ws.write_url(row,col,f"internal:'{sheet}'!A{dest+1}",fmt["link"],label)


def write_claims(book, guide, fmt):
    claims = Claims()
    first_pages(claims)
    last_pages(claims)
    ws = layout(book,NUMBERS,"正文数字与复算",
                "按 PPT 实际页码排列。原文列保留显示精度。复算值可显示更多小数，点击取数可查看字段、筛选条件和冻结来源。",
                ["页码","指标","期间","情景或范围","PPT 数字","单位与口径","复算值","取数入口","复算方式"],
                [9,39,21,37,15,33,19,17,52],fmt)
    raw = layout(book,INPUTS,"正文复算使用的输入",
                 "数值为冻结版本的研究输出或情景设定。文件链接指向出稿版本；CSV 表头计作第 1 行。",
                 ["输入号","来源文件","字段 / JSON 路径","筛选条件或取数方法","文件位置","输入数值"],
                 [12,46,45,68,26,21],fmt)
    sources = {}
    first = {}
    for i,c in enumerate(claims.items,START):
        first.setdefault(c.page,i)
        aliases = {}
        ref_desc = []
        for j,source in enumerate(c.inputs):
            if source not in sources:
                r = START + len(sources)
                sources[source] = r
                raw.write_number(r,0,r-START+1)
                raw.write_url(r,1,SOURCE_URL+source.file,fmt["link"],source.file)
                raw.write_row(r,2,[source.field,source.selection,source.location],fmt["text"])
                raw.write_number(r,5,source.value,fmt["input"])
                raw.set_row(r,33)
            r = sources[source]
            alias = chr(97+j)
            aliases[alias] = f"'{INPUTS}'!F{r+1}"
            ref_desc.append(f"{alias}=输入{r-START+1}")
        excel = re.sub(r"\b[a-z]\b",lambda m: aliases[m[0]],c.expression)
        jump(ws,i,0,INDEX,guide[c.page],str(c.page),fmt)
        ws.write_row(i,1,[c.label,c.period,c.case],fmt["text"])
        ws.write_number(i,4,float(c.shown),fmt["quoted"][len(c.shown.partition(".")[2])])
        ws.write(i,5,c.unit,fmt["text"])
        ws.write_formula(i,6,"="+excel,fmt["number"],c.value)
        jump(ws,i,7,INPUTS,sources[c.inputs[0]],"查看输入",fmt)
        ws.write(i,8,c.expression+"  ("+", ".join(ref_desc)+")",fmt["text"])
        ws.set_row(i,38)
    ws.autofilter(HEAD,0,START+len(claims.items)-1,8)
    raw.autofilter(HEAD,0,START+len(sources)-1,5)
    return first


def series_unit(cid, spec, series):
    key = series["key"]
    if cid in {"G03","G03b","G02"}:
        return "%" if key in {"gdp_qoq_saar_pct","gdp_calendar_pct"} else "百分点"
    if cid in {"G13a","G13b"}:
        return "%" if key=="price_return_pct" else "百分点"
    if cid=="G13e":
        return "名义万亿美元" if key=="wealth_trillion" else "实际十亿美元（2017价），全年"
    if cid in {"G09d","G09c","G07a"}:
        return ("名义十亿美元" if key=="ai_nominal_bn" else "实际十亿美元（2017价）")+"，季调折年"
    return spec["unit"]


def screenshot_label(cid, label, key, selected_capex):
    if cid == "G03b" and label in {"2027","2028","2029"}:
        return key in {"ai_total_pp","gdp_calendar_pct"}
    if cid in {"G13a","G13b"}:
        return label == "2026Q3"
    if cid in {"G13c","G13d","G13e","P06R_US_GDP"}:
        return float(label) == 10
    return cid == "G15a" and math.isclose(float(label),selected_capex)


def source_for_point(cid, axis, label, file, key, plotted):
    # Point the reader to the actual frozen CSV column, including pivots,
    # unit conversions and sign conventions for the presentation-only views.
    file = file.split(";")[0]
    filters = {axis:label}
    scale = 1
    if cid in {"G03","G03b","G07a","G07b","G07c","G01","G02","P08R_ANNUAL_CHANGE"}:
        filters["scenario"] = "base"
    if cid in {"G13a","G13b","G13c","G13d","G13e","P06R_US_GDP"}:
        filters["scope"] = {"G13a":"ai_basket","G13b":"all_listed","G13c":"ai_basket",
                            "G13d":"all_listed"}.get(cid,"us_listed")
    if cid in {"G13c","G13d","P06R_US_GDP"}:
        filters["year"] = key.split("_")[-1]
        key = "gdp_growth_change_pp"
    if cid == "G13e":
        if key == "wealth_trillion":
            filters["year"] = "2027"
            key,scale = "shock_wealth_change_nominal_bn",0.001
        else:
            filters["year"] = key.split("_")[-1]
            key = "wealth_pce_gross_change_bn"
    if cid in {"G10a","G10b"}:
        _, year, drop = key.split("_")
        filters = {"ai_investment_growth_2027_pct":label,"year":year,"stock_drop_pct":drop}
        key = "gdp_calendar_pct" if cid=="G10a" else "gdp_level_diff_pct"
    if cid in {"G08b","G08e","P12R_CUMULATIVE_LOSS"}:
        filters["scenario"] = key.split("_")[0]
        key = {"G08b":"gdp_growth_diff_pp","G08e":"gdp_level_diff_pct",
               "P12R_CUMULATIVE_LOSS":"cumulative_real_output_diff_bn"}[cid]
        if cid=="P12R_CUMULATIVE_LOSS":
            scale = -1
    matches_found = [(i,r[key]) for i,r in enumerate(csv_records(file),2)
                     if all(matches(r[k],v) for k,v in filters.items())]
    if len(matches_found) != 1:
        raise ValueError((cid, file, filters, key, len(matches_found)))
    line, raw = matches_found[0]
    value = charts.num(raw)
    if (value is None) != (plotted is None) or (value is not None and
            not math.isclose(value * scale, plotted, abs_tol=1e-9)):
        raise ValueError((cid, key, filters, raw, plotted))
    field = key + {1:"",0.001:" ÷ 1000",-1:" × (−1)"}[scale]
    return file, field, line


def chart_table(book, pairs, ordered_figures, fmt):
    ws = layout(book,SERIES,"24 幅配图的绘图数据",
                "筛选页码、图号、系列或“截图标注”。横轴百分数按百分点数值录入，例如 10 表示 10%。#N/A 对应缺失。图号链接打开含可编辑图表的工作表。",
                ["页码","图号","期间 / 横轴值","系列","绘图数值","单位","状态","截图标注","原始字段及换算","来源文件","CSV 行号"],
                [9,19,21,32,19,36,32,15,41,47,13],fmt)
    index = {}
    row = START
    target = max(map(float,pairs["G15a"][2]["labels"])) - 10
    for cid,(page,panel, spec, path) in ordered_figures.items():
        index[cid] = row
        for i,label in enumerate(spec["labels"]):
            cell_row = i+2
            series = [(s,f"'{cid}'!{xl_col_to_name(j)}{cell_row}",s["values"][i])
                      for j,s in enumerate(spec["series"],1)]
            if cid == "G01":
                for j,(name,field,limit) in enumerate(zip(("下界","上界"),panel.band[:2],("low","high")),14):
                    series.append(({"label":"历史误差幅度带"+name,"key":field},f"'G01'!{xl_col_to_name(j)}{cell_row}",
                                   spec["band"][limit][i]))
            if cid == "G03b":
                series.append(({"label":"AI合计标注","key":"ai_total_pp"},f"'{cid}'!B{cell_row}+'{cid}'!C{cell_row}",
                               spec["annotation_ai_totals"][i]))
            status = spec["status_notes"][i] or STATE[spec["states"][i]]
            if spec["ai_estimates"][i] and spec["states"][i] == "actual" and not spec["status_notes"][i]:
                status = "历史期，AI 分项为估计"
            for s,ref,value in series:
                ws.write_number(row,0,page)
                jump(ws,row,1,cid,0,cid,fmt)
                if spec["mode"] in {"response","dual_response"}:
                    ws.write_number(row,2,float(label))
                else:
                    ws.write_string(row,2,label)
                ws.write(row,3,s["label"],fmt["text"])
                ws.write_formula(row,4,"="+ref,fmt["number"],value if value is not None else "#N/A")
                ws.write(row,5,series_unit(cid,spec,s),fmt["text"])
                ws.write(row,6,status,fmt["text"])
                if screenshot_label(cid,label,s["key"],target):
                    ws.write(row,7,"图中读数",fmt["flag"])
                file,field,line = source_for_point(cid,panel.period,label,path,s["key"],value)
                ws.write(row,8,field)
                ws.write_url(row,9,SOURCE_URL+file,fmt["link"],file)
                ws.write_number(row,10,line)
                row+=1
    ws.autofilter(HEAD,0,row-1,10)
    return index


def add_reader_sheets(book, pages, pairs, files):
    fmt = formats(book)
    # Reuse formats across all of the rounded quotations.
    fmt["quoted"] = {d:book.add_format({"num_format":"0"+("."+"0"*d if d else ""),
                                                  "font_name":"Microsoft YaHei"}) for d in range(7)}
    ws = layout(book,INDEX,"AI 投资与美国 GDP  |  PPT 数据底稿",
                "对应 2026 年 12 月 6 日演示稿。按实际页码选图，点击正文数字或配图数据可跳到相应行。金额、贡献和增速分别标注单位。封面不含测算数字。",
                ["页码","本页结论","图位","图题 / 打开原生图","查看图数","查看正文","横轴与时间范围","截图状态或基准"],
                [10,44,9,45,16,16,28,46],fmt)
    ws.write_url("B3", f"internal:'{CALCULATOR}'!B4", fmt["link"], "输入 AI 投资增速，查看 GDP 影响 →")
    ws.set_row(2, 24)
    source = "ai_stress_annual.csv"
    write_calculator(book, csv_records(source), SOURCE_URL + source, fmt)
    first_rows = {n:START+2*(n-2) for n in range(2,14)}
    first_claim = write_claims(book,first_rows,fmt)
    mapped = {cid:(n,pairs[cid][0],pairs[cid][2],files[cid]) for n,ids in enumerate(pages,2) for cid in ids}
    first_data = chart_table(book,pairs,mapped,fmt)
    with (HERE/"qa"/"html-chart-screenshots.csv").open(encoding="utf-8-sig") as stream:
        titles = {row["chart_id"]:row["title"] for row in csv.DictReader(stream)}
    manuscript = (HERE/"PPT_EXECUTION_BRIEF.md").read_text()
    slide_titles = re.findall(r"^### 正文页\d+｜(.+)$",manuscript,flags=re.M)
    assert len(slide_titles)==len(pages)==12
    for n,ids in enumerate(pages,2):
        for side,cid in enumerate(ids):
            r=first_rows[n]+side
            panel,_,spec = pairs[cid]
            note = SCOPE.get(cid,"")
            if cid in {"G13a","G13b"}: note+=" · 选中 2026Q3"
            if cid in {"G13e","P06R_US_GDP","G13c","G13d"}: note+=" · 2027Q1 额外涨 10%"
            if cid in {"G13c","G13d"}: note+=" · 纵轴 ±0.4 个百分点"
            if cid=="G15a": note="选中基准少 10 个百分点档，基准线为 87.3%"
            if cid=="G10a": note="2028 年全年增长，2% 为参考线"
            if cid=="G01": note="阴影为历史误差幅度带"
            if cid=="G08e": note="I 投资、W 财富、IW 联合，相对 B"
            if cid=="P12R_CUMULATIVE_LOSS": note="损失取正，源字段已逐季折算"
            xlabel=(spec.get("numeric_domain") or [None,None,None,"AI实际投资增速（%）"])[3]
            period=f'{float(spec["labels"][0]):g} 至 {float(spec["labels"][-1]):.6f}'.rstrip("0").rstrip(".") if spec["mode"] in {"response","dual_response"} else spec["labels"][0]+" 至 "+spec["labels"][-1]
            if spec["mode"] in {"response","dual_response"}: period=xlabel+"\n"+period
            ws.write_number(r,0,n)
            ws.write(r,1,slide_titles[n-2],fmt["text"])
            ws.write(r,2,("左图","右图")[side],fmt["text"])
            jump(ws,r,3,cid,0,titles[cid],fmt)
            jump(ws,r,4,SERIES,first_data[cid],"配图数据",fmt)
            jump(ws,r,5,NUMBERS,first_claim[n],"正文数字",fmt)
            ws.write(r,6,period,fmt["text"])
            ws.write(r,7,note or panel.note,fmt["text"])
            ws.set_row(r,54)
    ws.autofilter(HEAD,0,START+23,7)
    ws.activate()
