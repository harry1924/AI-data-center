"""Generate the native chart workbook and the offline SVG forecast gallery."""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass, replace
from datetime import datetime
from hashlib import sha256
from html import escape
import json
from math import ceil, floor, isfinite, log10
from pathlib import Path
from types import MethodType

from capex_chart_data import ANNUAL_CSV, QUARTER_CSV, prepare as prepare_capex_charts

import xlsxwriter
from xlsxwriter.utility import xl_rowcol_to_cell

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
TITLE = "美国季度实际GDP预测"
BLUE = "#003296"
RED = "#E65F5F"
PALE = "#64D7FF"
CYAN = "#00AAEB"
DARK = "#9E0000"
GRAY = "#B8BEC6"
PINK = "#FAD5D5"
AXIS = "#5B9BD5"
AI_CAPEX = CYAN
AI_WEALTH = RED
NON_AI = "#C9F0FF"  # Light blue area support; keep the two AI components saturated.
SHOCK_LIGHT = "#EB9494"
GDP_BLUE = BLUE
HISTORY_STATUS = {
    "historical_price": "标普为实际行情，AI篮子按权重重建",
    "partial_quarter_price": "截至12月4日的未完季行情",
    "forecast_assumption": "AI篮子采用预测假设，标普缺测",
    "historical_model_estimate": "历史财富传导为研究估计",
    "nowcast_estimate": "财富传导为当季即时估计",
    "forecast_estimate": "财富传导为预测",
}
AI_STACKS = {"G03","G03b","G07c"}
FONT = "Microsoft YaHei"
US_WEALTH_SCALES = [{"min":-24,"max":24,"step":8},{"min":-180,"max":180,"step":60}]
US_WEALTH_ANNUAL = "wealth_response_us_listed_annual.csv"
US_WEALTH_QUARTERLY = "wealth_response_us_listed_quarterly.csv"
UA = "个百分点"
UP = "%"
GALLERY_JS = Path(__file__).with_name("gallery.js")


@dataclass(frozen=True)
class Curve:
    label: str
    color: str
    key: str
    kind: str = "line"
    dash: str | None = None


@dataclass(frozen=True)
class Panel:
    id: str
    group: str
    title: str
    unit: str
    table: str
    period: str
    curves: tuple[Curve, ...]
    note: str
    mode: str = "line"
    band: tuple[str, str, str] | None = None
    zoom: bool = False
    measures: bool = False
    secondary_unit: str | None = None


def num(value):
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if isfinite(result) else None


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def cell(sheet, index, column):
    return f"'{sheet}'!{xl_rowcol_to_cell(index, column)}"


def show_state(row):
    state = str(row.get("status") or row.get("statistical_status") or "").casefold()
    if state=="conditional":
        return "conditional"
    if "即时" in state or "nowcast" in state or "当前季" in state:
        return "nowcast"
    if "预测" in state or "forecast" in state or "外推" in state:
        return "forecast"
    return "actual"


def tick_indices(count, step):
    ticks = list(range(0, count, step))
    if count - 1 not in ticks:
        if count - 1 - ticks[-1] < max(2, step - 1):
            ticks.pop()
        ticks.append(count - 1)
    return ticks


def build_panel(panel, source):
    if not source:
        raise ValueError(f"{panel.id} 找不到图表序列")
    labels = [row[panel.period] for row in source]
    states = [show_state(row) for row in source]
    if panel.period == "quarter":
        if labels != sorted(labels) or len(set(labels)) != len(labels):
            raise ValueError(f"{panel.id} 季度顺序重复或逆向")
        ordinals = [int(label[:4])*4 + int(label[-1])-1 for label in labels]
        if any(x != y+1 for x,y in zip(ordinals[1:],ordinals)):
            raise ValueError(f"{panel.id} 季度不连续")
    series = [
        {"key":c.key,"color":c.color,"label":c.label,"kind":c.kind,"values":[num(row.get(c.key)) for row in source]}
        for c in panel.curves
    ]
    for render,curve in zip(series,panel.curves):
        if curve.dash:
            render["dash"]=curve.dash
        if panel.id in ("G03","G03b","G07c") and curve.kind=="line":
            render["emphasis"]=True
    absent = [c["key"] for c in series if not any(v is not None for v in c["values"])]
    if absent:
        raise ValueError(f"{panel.id} 缺少列 {', '.join(absent)}")
    if panel.mode == "stack":
        for i,label in enumerate(labels):
            bars = [c["values"][i] for c in series if c["kind"]=="column"]
            total = next(c["values"][i] for c in series if c["kind"]=="line")
            if total is not None and (any(v is None for v in bars) or abs(sum(bars)-total) > 3e-7):
                raise ValueError(f"{panel.id} {label} 增长贡献不闭合")
    band = None
    if panel.band:
        lower, upper, name = panel.band
        lo = [num(row.get(lower)) for row in source]
        hi = [num(row.get(upper)) for row in source]
        if not any(a is not None and b is not None for a,b in zip(lo,hi)):
            raise ValueError(f"{panel.id} 缺少区间")
        if any(a is not None and b is not None and a>b for a,b in zip(lo,hi)):
            raise ValueError(f"{panel.id} 区间端点反向")
        band = {"label":name,"low":lo,"high":hi,"color":panel.curves[0].color,"opacity":.18}
    step = 8 if panel.period=="quarter" and len(labels)>25 else 4 if panel.period=="quarter" and len(labels)>10 else (
        3 if len(labels)>14 else 2 if len(labels)>10 else 1
    )
    return {
        "id":panel.id,"group":panel.group,"title":panel.title,"unit":panel.unit,
        "labels":labels,"states":states,"series":series,"band":band,"mode":panel.mode,"zoom":panel.zoom,"measures":panel.measures,
        "secondary_unit":panel.secondary_unit,
        "numeric_domain": {
            "G13c":[-30,30,10,"股价额外涨跌幅（%）"],
            "G13d":[-30,30,10,"股价额外涨跌幅（%）"],
            "G13e":[-30,30,10,"2027Q1相对同季基准季末价的额外变化（%）"],
            "G15a":[-20,100,20,"2027年美国境内AI实际投资增速（%）"],
        }.get(panel.id),
        "y_scales":US_WEALTH_SCALES if panel.id=="G13e" else None,
        "ai_estimates":[bool(row.get("ai_estimate_status")) or panel.table=="AI年度贡献桥" for row in source],
        "status_notes":[HISTORY_STATUS.get(row.get("market_status" if panel.id=="G12a" else "wealth_status"),"")
                        for row in source] if panel.id.startswith("G12") else ["当前统计状态："+
                        {"actual":"实际行情与模型估计","nowcast":"即时估计","forecast":"预测","conditional":"反事实条件"}
                        [show_state(row)] for row in source] if panel.mode=="dual" else [""]*len(source),
        "saturated_columns":panel.id in AI_STACKS or panel.id=="G02",
        "annotation_ai_totals":[num(row.get("ai_total_pp")) for row in source] if panel.id=="G03b" else [],
        "ticks":tick_indices(len(labels),step),"step":step,"note":panel.note,
    }


def styles(book):
    return {
        "head":book.add_format({"font_name":FONT,"text_wrap":True,"valign":"vcenter",
                                "bold":True,"bg_color":BLUE,"font_color":"#FFFFFF"}),
        "num":book.add_format({"font_name":FONT,"num_format":"0.000"}),
        "notice":book.add_format({"font_name":FONT,"text_wrap":True,"valign":"vcenter",
                                  "font_color":BLUE,"bg_color":"#ECF3FA"}),
        "text":book.add_format({"font_name":FONT}),
    }


def sheet(book,name):
    ws=book.add_worksheet(name)
    ws.set_zoom(100)
    ws.hide_gridlines(2)

    def preserve_default_zoom(writer):
        def serialise(self, tag, attributes=()):
            if tag=="sheetView" and not any(key=="zoomScale" for key,_ in attributes):
                attributes=[*attributes,("zoomScale",100),("zoomScaleNormal",100)]
            return writer(tag,attributes)
        return MethodType(serialise,ws)

    # XlsxWriter normally omits the default zoom. This workbook declares it explicitly.
    ws._xml_start_tag=preserve_default_zoom(ws._xml_start_tag)
    ws._xml_empty_tag=preserve_default_zoom(ws._xml_empty_tag)
    return ws


def formula(ws,i,j,expr,cache,style):
    ws.write_formula(i,j,"="+expr.lstrip("="),style,"#N/A" if cache is None else cache)


def data_sheets(book,tables,fmt,version):
    columns={}
    for name,rows in tables.items():
        if not rows:
            continue
        ws=sheet(book,name)
        fields=list(rows[0])
        columns[name]={key:j for j,key in enumerate(fields)}
        for col,key in enumerate(fields):
            width=13 if key in {"quarter","year","scenario"} else 22
            ws.set_column(col,col,width)
        ws.set_row(0,24)
        ws.merge_range(0,0,0,max(min(len(fields),8)-1,1),
            f"数据快照 · 版本 {version} · 模型更新后重跑项目入口。",fmt["notice"])
        ws.set_row(1,37)
        field_labels={"hist_error_band_lower_pct":"历史误差幅度带下界（%）",
                      "hist_error_band_upper_pct":"历史误差幅度带上界（%）"}
        ws.write_row(1,0,[field_labels.get(key,key) for key in fields],fmt["head"])
        ws.freeze_panes(2,2)
        for i,row in enumerate(rows,2):
            for j,key in enumerate(fields):
                raw=row.get(key)
                numeric=num(raw)
                if key=="scope" and raw in AI_HISTORY_LABELS:
                    ws.write_string(i,j,AI_HISTORY_LABELS[raw],fmt["text"])
                elif numeric is not None:
                    ws.write_number(i,j,numeric,fmt["num"])
                elif raw in ("","NA","NaN","#N/A",None):
                    formula(ws,i,j,"NA()",None,fmt["num"])
                else:
                    ws.write_string(i,j,raw,fmt["text"])
        ws.autofilter(1,0,len(rows)+1,len(fields)-1)
    return columns


def native_units(chart,label,scatter=False,right=False,second=None):
    units=[(None,False),(label,right)] if scatter else [(label,right)]
    if second is not None:
        units.extend([(None,False),(second,True)])
    remaining=iter(units)
    def emit(self,_units,_visible):
        unit,on_right=next(remaining,(None,False))
        if unit is None:
            return
        self._xml_start_tag("c:dispUnits")
        self._xml_empty_tag("c:custUnit",[("val",1)])
        self._xml_start_tag("c:dispUnitsLbl")
        self._xml_start_tag("c:layout")
        self._xml_start_tag("c:manualLayout")
        for key,val in (("xMode","edge"),("yMode","edge"),("x",.66 if on_right else .014),("y",.19)):
            self._xml_empty_tag("c:"+key,[("val",val)])
        for tag in ("c:manualLayout","c:layout"):
            self._xml_end_tag(tag)
        for tag in ("c:tx","c:rich"):
            self._xml_start_tag(tag)
        self._xml_empty_tag("a:bodyPr",[("rot",0),("vert","horz")])
        self._xml_empty_tag("a:lstStyle")
        self._xml_start_tag("a:p")
        self._xml_empty_tag("a:pPr",[("algn","ctr")])
        self._xml_start_tag("a:r")
        self._xml_start_tag("a:rPr",[("lang","zh-CN"),("sz",1400)])
        self._xml_start_tag("a:solidFill")
        self._xml_empty_tag("a:srgbClr",[("val",BLUE[1:])])
        self._xml_end_tag("a:solidFill")
        self._xml_empty_tag("a:latin",[("typeface","Arial")])
        self._xml_empty_tag("a:ea",[("typeface",FONT)])
        self._xml_end_tag("a:rPr")
        self._xml_data_element("a:t",unit)
        for tag in ("a:r","a:p","c:rich","c:tx","c:dispUnitsLbl","c:dispUnits"):
            self._xml_end_tag(tag)
    chart._write_disp_units=MethodType(emit,chart)


def native_scale(spec):
    values=[] if spec["id"] in ("G10a","G15a","G15b") else [0.0]
    values.extend(v for c in spec["series"] for v in c["values"] if v is not None)
    if spec["band"]:
        values.extend(v for bound in ("low","high") for v in spec["band"][bound] if v is not None)
    if spec["mode"]=="stack":
        columns=[c["values"] for c in spec["series"] if c["kind"]=="column"]
        for cells in zip(*columns):
            values.append(sum(max(0,v) for v in cells if v is not None))
            values.append(sum(min(0,v) for v in cells if v is not None))
    lower,upper=min(values),max(values)
    target=(upper-lower)/6 or 1
    base=10**floor(log10(target))
    step=next(x*base for x in (1,2,2.5,5,10) if x*base>=target-1e-12)
    low=floor(lower/step+1e-12)
    high=max(low+1,ceil(upper/step-1e-12))
    digits=max(0,-floor(log10(step)))
    if abs(step*10**digits-round(step*10**digits))>1e-9:
        digits+=1
    return low*step,high*step,step,min(digits,1) if spec["id"] in {
        "G01","G02","G03","G04","G05a","G05b","G05c","G06a","G06b",
    } else digits


def aligned_dual_scales(spec):
    scales=[
        native_scale({**spec,"mode":"line","series":[c for c in spec["series"] if (c["kind"]=="column")==right]})
        for right in (False,True)
    ]
    positive=max(round(hi/step) for lo,hi,step,digits in scales)
    negative=max(round(-lo/step) for lo,hi,step,digits in scales)
    return [(-negative*step,positive*step,step,digits) for lo,hi,step,digits in scales]


def native_charts(book,pairs,columns,fmt,version):
    font={"name":FONT,"size":14,"color":BLUE,"rotation":0}
    axis={"color":AXIS,"width":.75}
    width,height=4320000/9525,2880000/9525
    for config,sources,spec in pairs:
        ws=sheet(book,spec["id"])
        series=spec["series"]
        n=len(spec["labels"])
        count=len(series)
        labels=spec["labels"]
        dual_response=config.mode=="dual_response"
        response=config.mode=="response" or dual_response
        dual=config.mode=="dual"
        dates_on_axis=config.period in ("quarter","year") and config.mode!="stack"
        native_quarter_labels=config.id in {"G03","G02","G07c","G09a"}
        legend_labels = (["名义财富差","2027消费增量","2028消费增量"] if dual_response else
                         ["股价（%，左轴）","GDP贡献（pp，右轴）"] if dual else [c["label"] for c in series])
        unit=spec["unit"]
        tick_suffix="%" if "%" in unit else "pp" if unit==UA else ""
        if unit=="百分点/%":
            legend_labels[-1]="GDP增速（%）"
            if config.id in ("G03","G03b"):
                legend_labels[:3]=["AI投资净额估计","AI财富估计","非AI"]
            tick_suffix="pp"
        amount_legends={
            "G07a":["实际投资（十亿美元，2017价）","名义投资"],
            "G09d":["少投（十亿美元）","进口减少","国内净量减少"],
            "G09b":["名义缺口（万亿美元）","实际缺口（2017价）"],
            "G09c":["完全传导（十亿美元）","消费减少","国内消费","GDP减少"],
            "G12a":["标普500（2022Q1=100）","AI篮子"],
            "G12b":["实际有效财富（十亿美元，2017价）"],
            "G12c":["含进口（十亿美元，2017价）","扣进口后"],
        }
        legend_labels=amount_legends.get(config.id,legend_labels)
        def axis_label(label):
            if "Q" not in label:
                return label
            return label[:4] if label.endswith("Q1") else label[2:]
        sparse=[float(label) for label in labels] if response else [
            axis_label(label) if i in spec["ticks"] else "" for i,label in enumerate(labels)
        ]
        if dates_on_axis:
            dates=[datetime(int(label[:4]),3*(int(label[-1])-1)+1 if config.period=="quarter" else 1,1) for label in labels]
            sparse=[(day-datetime(1899,12,30)).days for day in dates]
        chart_col=count+4
        aux_start=chart_col+9
        state_col=count+2
        ws.set_row(0,34)
        ws.set_row(1,24)
        ws.set_column(0,0,13)
        ws.set_column(1,count+1,14)
        ws.set_column(state_col,state_col,14)
        ws.freeze_panes(1,1)
        ws.write_row(0,0,["时期",*legend_labels,"横轴刻度","状态"],fmt["head"])
        ws.write_column(1,0,labels,fmt["text"])
        ws.write_column(1,count+1,sparse,book.add_format({"num_format":"yyyy-mm"}) if dates_on_axis else fmt["text"])
        states={"actual":"实际","nowcast":"即时估计","forecast":"预测","conditional":"条件规格"}
        status_labels=[detail or ("历史AI估计" if ai and phase=="actual" else states[phase])
                       for ai,phase,detail in zip(spec["ai_estimates"],spec["states"],spec["status_notes"])]
        ws.write_column(1,state_col,status_labels,fmt["text"])
        ws.merge_range(0,chart_col,0,chart_col+7,
                       f"{spec['id']} · 模型数据版 {version} · 绘图数据与本页联动",fmt["notice"])
        phases=[(tag, next((labels[i] for i,found in enumerate(spec["states"]) if found==phase),""))
                for tag,phase in (("即时估计","nowcast"),("预测","forecast"))]
        separator="".join(f" · {date} {tag}" for tag,date in phases if date)
        units=f"纵轴 {spec['unit']} · 横轴 {spec['numeric_domain'][3] if spec['numeric_domain'] else 'AI实际投资增速（%）'}" if response else f"纵轴单位 {spec['unit']}"
        if dual or dual_response:
            units+=f" · 右轴 {spec['secondary_unit']}"
        ws.merge_range(1,chart_col,1,chart_col+7,units+separator,fmt["notice"])
        for j,curve in enumerate(series,1):
            for i,((rownum,_row),val) in enumerate(zip(sources,curve["values"]),1):
                expr=cell(config.table,rownum,columns[config.table][curve["key"]]) if val is not None else "NA()"
                formula(ws,i,j,expr,val,fmt["num"])

        stack=config.mode=="stack"
        band=config.band is not None
        if stack:
            mode={"type":"column","subtype":"stacked"}
        elif band:
            mode={"type":"area","subtype":"stacked"}
        elif response:
            mode={"type":"scatter","subtype":"straight_with_markers"}
        else:
            mode={"type":"line"}
        chart=book.add_chart(mode)
        main_line=book.add_chart({"type":"line"}) if stack or band else chart
        secondary_bar=book.add_chart({"type":"column"}) if dual else None
        legend_hidden=[]
        def options(name_col,value_col,values):
            return {
                "name":[spec["id"],0,name_col],
                "categories":[spec["id"],1,count+1,n,count+1],"categories_data":sparse,
                "values":[spec["id"],1,value_col,n,value_col],"values_data":values,
            }

        def auxiliary(label,values,referenced_col=None,mask=None):
            nonlocal aux_start
            col=aux_start
            aux_start+=1
            ws.set_column(col,col,16)
            ws.write_string(0,col,label,fmt["head"])
            for i,v in enumerate(values,1):
                if v is None:
                    # The observable source above retains #N/A. Blank rows in
                    # this plotting mask prevent Calc from drawing false zeros.
                    continue
                if referenced_col is not None and (mask is None or mask[i-1]):
                    formula(ws,i,col,xl_rowcol_to_cell(i,referenced_col),v,fmt["num"])
                else:
                    ws.write_number(i,col,v,fmt["num"])
            return col

        if band:
            lower,upper,interval_label=config.band
            boundcols=[]
            for key,bounds in ((lower,spec["band"]["low"]),(upper,spec["band"]["high"])):
                bound_label="历史误差幅度带下界" if key==lower else "历史误差幅度带上界"
                col=auxiliary(bound_label,[None]*n)
                for i,((rownum,_row),v) in enumerate(zip(sources,bounds),1):
                    expr=cell(config.table,rownum,columns[config.table][key]) if v is not None else "NA()"
                    formula(ws,i,col,expr,v,fmt["num"])
                boundcols.append(col)
            # Signed stacking needs two bases and two widths. Formula-driven gaps stay #N/A.
            vectors=[]
            for tag in ("正向隐基","负向隐基",interval_label,"负向区间"):
                vectors.append((tag,auxiliary(tag,[None]*n),[]))
            for i,(lo,hi) in enumerate(zip(spec["band"]["low"],spec["band"]["high"]),1):
                values=[None]*4 if lo is None or hi is None else [max(0,lo),min(0,hi),max(0,hi)-max(0,lo),min(0,lo)-min(0,hi)]
                low,high=(xl_rowcol_to_cell(i,c) for c in boundcols)
                exprs=[f"MAX(0,{low})",f"MIN(0,{high})",f"MAX(0,{high})-MAX(0,{low})",f"MIN(0,{low})-MIN(0,{high})"]
                for (_tag,col,cached),v,expr in zip(vectors,values,exprs):
                    cached.append(v)
                    if v is not None:
                        formula(ws,i,col,expr,v,fmt["num"])
            for a,(tag,col,cached) in enumerate(vectors):
                opt=options(col,col,cached)
                opt["name_data"]=[tag]
                opt.update({"line":{"none":True},"fill":{"none":True} if a<2 else {"color":spec["band"]["color"],"transparency":100-round(100*spec["band"]["opacity"])}})
                chart.add_series(opt)
                if a!=2:
                    legend_hidden.append(a)

        forecast_start=next((i for i,v in enumerate(spec["states"]) if v in ("nowcast","forecast")),None)
        for j,c in enumerate(series,1):
            opt=options(j,j,c["values"])
            opt["name_data"]=[legend_labels[j-1]]
            line_width=2.0 if c.get("emphasis") else 1.55
            if response:
                if config.id in ("G13c","G13d"):
                    opt["name"] = f"{c['label']}（pp）"
                    opt["name_data"] = [opt["name"]]
                if config.id=="G15a":
                    opt["data_labels"]={"value":True,"position":"above","font":{**font,"color":c["color"]},
                        "custom":[{"value":f"{v:.3f}%"} if float(label)==50 else {"delete":True}
                                  for label,v in zip(labels,c["values"])]}
                line={"color":c["color"],"width":line_width}
                if dash:=c.get("dash"):
                    line["dash_type"]=dash
                if dual_response:
                    opt["y2_axis"]=j>1
                    line["dash_type"]=("dash","solid","dash_dot")[j-1]
                    opt["data_labels"]={"value":True,"position":("right","below","above")[j-1],
                        "font":{**font,"color":c["color"]},"fill":{"color":"white"},
                        "custom":[{"value":f"{v:+.2f}" if j==1 else f"{v:+.1f}","fill":{"color":"white"}} if float(label)==10 else {"delete":True}
                                  for label,v in zip(labels,c["values"])]}
                main_line.add_series({**opt,"line":line,
                    "marker":{"type":"circle","size":3,"fill":{"color":c["color"]},"border":{"none":True}}})
                continue
            if c["kind"] in ("column","mirror","hidden"):
                placement=secondary_bar if dual else chart
                points=[{} if state=="actual" or spec["saturated_columns"] else
                        {"fill":{"color":c["color"],"transparency":38},"border":{"none":True}}
                        for state in spec["states"]]
                bar_fill={"none":True} if c["kind"]=="hidden" else {"color":c["color"]}
                attrs={"fill":bar_fill,"border":{"none":True},"points":points,"gap":10 if dual else 45,"overlap":100}
                if c["kind"] in ("mirror","hidden"):
                    legend_hidden.append(len(placement.series))
                if dual:
                    attrs["y2_axis"]=True
                placement.add_series({**opt,**attrs})
                continue
            if c["kind"]=="point":
                render_col=auxiliary(f"{c['label']}绘图适用区",c["values"],j)
                opt=options(j,render_col,c["values"])
                opt["name_data"]=[legend_labels[j-1]]
                attributes={"line":{"none":True},
                    "marker":{"type":"diamond" if c["key"]=="NYNowcast" else "circle","size":4,
                              "fill":{"color":c["color"]},"border":{"none":True}}}
                if c["key"]=="base_turn":
                    attributes["data_labels"]={
                        "value":True,"position":"below","font":font,
                        "custom":[{"value":f"{label} {v:.1f}"} if v is not None else {"delete":True}
                                  for label,v in zip(labels,c["values"])],
                    }
                main_line.add_series({**opt,**attributes})
                continue
            if forecast_start is None or forecast_start==0:
                if any(v is None for v in c["values"]):
                    plot_col=auxiliary(f"{c['label']}绘图适用区",c["values"],j)
                    opt=options(j,plot_col,c["values"])
                    opt["name_data"]=[legend_labels[j-1]]
                main_line.add_series({**opt,"line":{"color":c["color"],"width":line_width,
                    "dash_type":c.get("dash") or ("dash" if forecast_start==0 else "solid")},"marker":{"type":"none"}})
                continue
            current_series=len(chart.series)+len(main_line.series) if main_line is not chart else len(chart.series)
            for k in range(2):
                mask=[idx<forecast_start if k==0 else idx>=forecast_start-1 for idx in range(n)]
                values=[v if m else None for v,m in zip(c["values"],mask)]
                col=auxiliary(f"{c['label']} {'已公布' if k==0 else '即时及预测'}",values,j,mask)
                info=options(j,col,values)
                info["name_data"]=[legend_labels[j-1]]
                annotated={}
                if config.id=="G03b" and k==1 and c["key"]=="gdp_calendar_pct":
                    annotated["data_labels"]={"value":True,"position":"below","font":font,
                         "custom":[{"value":f"{v:.2f}%"} if label in {"2027","2028","2029"} and v is not None else {"delete":True}
                                   for label,v in zip(labels,values)]}
                main_line.add_series({**info,**annotated,"line":{"color":c["color"],"width":line_width,
                    "dash_type":c.get("dash") or ("solid" if k==0 else "dash")},"marker":{"type":"none"}})
            legend_hidden.append(current_series+1)
        if dual_response:
            (low,high,step),(lo2,hi2,step2)=[(axis["min"],axis["max"],axis["step"]) for axis in US_WEALTH_SCALES]
            decimals=digits2=0
        elif dual:
            (low,high,step,decimals),(lo2,hi2,step2,digits2)=aligned_dual_scales(spec)
        else:
            low,high,step,decimals=native_scale(spec)
        if config.id=="G10a" and low<2<high:
            values=[2]*n
            col=auxiliary("2%参照",values)
            opt=options(col,col,values)
            opt["name_data"]=["2%参照"]
            legend_hidden.append(len(main_line.series))
            main_line.add_series({**opt,"line":{"color":GRAY,"width":.75,"dash_type":"dash"},"marker":{"type":"none"}})
        separators=[i for i,state in enumerate(spec["states"]) if i>0 and state!=spec["states"][i-1]
                    and state in ("nowcast","forecast")]
        if separators:
            middle=(high+low)/2
            half=(high-low)/2
            values=[middle if i in separators else None for i in range(n)]
            offsets=[half if i in separators else 0 for i in range(n)]
            mark=auxiliary("预测起点",values)
            off=auxiliary("分界线误差棒长度",offsets)
            side={"type":"custom","end_style":0,"plus_values":[spec["id"],1,off,n,off],
                  "minus_values":[spec["id"],1,off,n,off],"plus_data":offsets,"minus_data":offsets,
                  "line":{"color":AXIS,"width":1,"dash_type":"dash"}}
            bounds=options(mark,mark,values)
            bounds["name_data"]=["预测起点"]
            legend_hidden.append(len(main_line.series)+(len(chart.series) if main_line is not chart else 0))
            main_line.add_series({**bounds,"line":{"none":True},"marker":{"type":"none"},"y_error_bars":side})
        if config.id=="G03b":
            ai_total=spec["annotation_ai_totals"]
            marked=[v if period in {"2027","2028","2029"} else None for period,v in zip(labels,ai_total)]
            col=auxiliary("AI合计标注",marked)
            values=options(col,col,marked)
            values["name_data"]=["AI合计标注"]
            legend_hidden.append(len(chart.series)+len(main_line.series))
            main_line.add_series({**values,"line":{"none":True},"marker":{"type":"none"},
                "data_labels":{"value":True,"position":"above","font":font,
                    "custom":[{"value":f"AI {v:.2f}"} if v is not None else {"delete":True} for v in marked]}})
        if native_quarter_labels:
            # Category spacing preserves stacked bar widths. Visible native data labels
            # provide horizontal year ticks in renderers that wrap category labels.
            positions=[low if label else None for label in sparse]
            col=auxiliary("年份横排位置",positions)
            marker=options(col,col,positions)
            marker["name_data"]=["年份横排位置"]
            legend_hidden.append(len(chart.series)+len(main_line.series))
            main_line.add_series({**marker,"line":{"none":True},"marker":{"type":"none"},
                "data_labels":{"value":True,"position":"below","font":font,
                    "custom":[{"value":label} if label else {"delete":True} for label in sparse]}})
        if dual:
            chart.combine(secondary_bar)
        elif main_line is not chart:
            chart.combine(main_line)
        chart.show_blanks_as("gap")
        chart.show_na_as_empty_cell()
        chart.set_chartarea({"border":{"none":True},"fill":{"color":"white"}})
        top=.49 if config.id=="G15b" else .41 if dual_response else .42 if count>=3 else .39
        top={"G02":.62,"G03":.48,"G03b":.48,"G04":.48,"G05a":.52,"G07a":.48,
             "G09c":.56,"G13e":.445}.get(config.id,top)
        bottom=.78 if dual_response else .78 if config.id in ("G15b","G10a","G10b") else .84 if native_quarter_labels else .90
        chart.set_plotarea({"border":{"none":True},"fill":{"color":"white"},
                           "layout":{"x":.14 if dual_response else .18,"y":top,
                                     "width":.67 if dual_response else .785,"height":bottom-top}})
        titles={"G13e":"美股财富与消费（模型条件估计）\n财富万亿美元｜消费十亿美元（2017价）",
                "G15a":"2027年AI投资增速与全年GDP","G15b":"季度GDP环比折年：条件预测\n图例为2027全年AI实际投资增速",
                "G13c":"AI8股价冲击与全年GDP增速","G13d":"全市场（含海外）与GDP增速",
                "G12c":"AI财富消费支持（季调折年）"}
        if config.id=="G15a":
            baseline_x=float(labels[-1])
            base_x_col=auxiliary("基准X（%）",[baseline_x]*2)
            base_y_col=auxiliary("基准Y（%）",[low,high])
            chart.add_series({"name":f"基准{baseline_x:.1f}%",
                              "categories":[spec["id"],1,base_x_col,2,base_x_col],
                              "categories_data":[baseline_x]*2,
                              "values":[spec["id"],1,base_y_col,2,base_y_col],
                              "values_data":[low,high],
                              "line":{"color":GRAY,"dash_type":"dash","width":1},
                              "marker":{"type":"none"}})
        if config.id in ("G13e","G15b"):
            # Explicit DrawingML paragraphs retain the chart title color in each line in Calc.
            write_paragraph=chart._write_a_p_rich
            def paragraphs(self,text,font,ignore_rich_pr,write=write_paragraph):
                for idx,part in enumerate(text.split("\n")):
                    write(part,{**font,"size":1400} if idx else font,ignore_rich_pr)
            chart._write_a_p_rich=MethodType(paragraphs,chart)
        chart.set_title({"name":titles.get(config.id,spec["title"]),"name_font":{"name":FONT,"size":17,"color":BLUE,"bold":False}})
        legend={"position":"top","font":font,"delete_series":legend_hidden}
        if config.id in {"G03","G02","G03b","G04","G05a","G07a","G09c","G13e"}:
            legend_y=.252 if dual_response else .15
            legend_height={"G02":.40,"G09c":.36,"G13e":.22}.get(config.id,.24)
            legend["layout"]={"x":.025,"y":legend_y,"width":.95,"height":legend_height}
        chart.set_legend(legend)
        x_axis={
            "text_axis":not response,"position_axis":"between" if stack or dual else "on_tick","label_position":"low",
            "interval_unit":1,"interval_tick":spec["step"],"major_tick_mark":"outside",
            "major_gridlines":{"visible":False},"num_font":font,"line":axis,"crossing":"min",
        }
        if response:
            xlo,xhi,xstep,xname=spec["numeric_domain"] or (
                min(-20,20*floor(min(sparse)/20)),20*ceil(max(sparse)/20),20,"AI实际投资增速（%）")
            x_axis.update({"min":xlo,"max":xhi,
                           "major_unit":xstep,"num_format":"0","num_format_linked":False,
                           "name":xname,"name_font":font})
        if dates_on_axis:
            years=dates[-1].year-dates[0].year
            tick_format="yyyy"
            if config.period=="quarter" and years<=4 and labels[0][-1]!="1" and config.id!="G15b":
                tick_format+=f'"Q{labels[0][-1]}"'
            x_axis.update({"date_axis":True,"text_axis":False,"num_format":tick_format,
                           "num_format_linked":False,"major_unit":max(1,ceil((years+1)/6)),"major_unit_type":"years",
                           "min":dates[0],"max":dates[-1],"num_font":font})
        if config.id in ("G13c","G13d","G15a"):
            x_axis.pop("name",None)
            x_axis.update({"num_format":'0"%"'})
        if dual_response:
            x_axis.update({"name":"2027Q1较同季基准季末价的额外变动","num_format":'0"%"'})
        if config.id=="G15b":
            x_axis.update({"name":"2026Q4为共同即时估计起点","name_font":font})
        if native_quarter_labels:
            x_axis["label_position"]="none"
        chart.set_x_axis(x_axis)
        chart.set_y_axis({
            "crossing":0 if stack or dual_response else "min","major_tick_mark":"outside",
            "major_gridlines":{"visible":False},"num_font":font,"line":axis,
            "min":low,"max":high,"major_unit":step,
            "num_format":"0" + ("."+"0"*decimals if decimals else "") +
                         (f'"{tick_suffix}"' if tick_suffix else ""),
            "num_format_linked":False,
        })
        if dual:
            secondary_bar.set_x2_axis({**x_axis,"visible":False,"crossing":"max"})
            secondary_bar.set_y2_axis({"position":"right","crossing":"min","major_tick_mark":"outside",
                               "major_gridlines":{"visible":False},"num_font":font,"line":axis,
                               "min":lo2,"max":hi2,"major_unit":step2,
                               "num_format":"0"+("."+"0"*digits2 if digits2 else ""),
                               "num_format_linked":False})
            native_units(secondary_bar,spec["secondary_unit"],right=True)
        if dual_response:
            x2_axis={**x_axis,"visible":False,"crossing":"max"}
            x2_axis.pop("name",None)
            chart.set_x2_axis(x2_axis)
            chart.set_y2_axis({"position":"right","major_tick_mark":"outside",
                               "major_gridlines":{"visible":False},"num_font":font,"line":axis,
                               "min":lo2,"max":hi2,"major_unit":step2,
                               "num_format":"0","num_format_linked":False})
        chart.set_size({"width":width,"height":height})
        position=ws._position_object_emus
        def exact_position(self,col,row,x,y,_w,_h,anchor,saved=position):
            return saved(col,row,x,y,width,height,anchor)
        ws._position_object_emus=MethodType(exact_position,ws)
        native_units(chart,spec["unit"],response,second=spec["secondary_unit"] if dual_response else None)
        ws.insert_chart(2,chart_col,chart,{"description":f"{spec['id']} {spec['title']}"})


def sources_sheet(book,pairs,fmt,version,study_files):
    ws=sheet(book,"图表来源")
    ws.set_column("A:A",13)
    ws.set_column("B:B",37)
    ws.set_column("C:C",117)
    ws.set_column("D:D",26)
    ws.write_row(0,0,["图号","图表","口径","模型版本"],fmt["head"])
    for i,(panel,_,_) in enumerate(pairs,1):
        ws.write_row(i,0,[panel.id,panel.title,panel.note,version],fmt["text"])
    for i,source in enumerate(study_files,len(pairs)+3):
        ws.write_row(i,0,["数据文件",source["file"],source.get("note","")],fmt["text"])


Q4_NAMES={
    "consumption":"消费","pce":"消费","消费":"消费",
    "fixed_investment":"固定投资","fixed":"固定投资","固定投资":"固定投资",
    "inventory":"库存","inventories":"库存","库存":"库存",
    "government":"政府","政府":"政府",
    "net_exports":"净出口","净出口":"净出口",
    "chain_residual":"链式差","chain_link_residual":"链式差","链式余项":"链式差","链式余差":"链式差",
}
AI_HISTORY_LABELS={
    "ai_basket":"美国居民持有的AI八家公司股票篮子",
    "all_listed":"美国居民持有的全部上市股票（含海外）",
}


def load_inputs(directory):
    quarterly=read_csv(directory/"quarterly.csv")
    annual=read_csv(directory/"annual.csv")
    external=read_csv(directory/"external.csv")
    quarter_bridge=read_csv(directory/"quarterly_ai_bridge.csv")
    year_bridge=read_csv(directory/"annual_ai_bridge.csv")
    shock_quarters=read_csv(directory/"ai_shock_quarterly.csv")
    shock_years=read_csv(directory/"ai_shock_annual.csv")
    baseline=sorted((row for row in quarterly if row["scenario"]=="base"),key=lambda row:row["quarter"])
    base_annual=sorted((row for row in annual if row["scenario"]=="base"),key=lambda row:row["year"])
    core={row["quarter"]:row for row in baseline}
    comparators={(r["institution"],r["period"],r["metric"]):r["value"] for r in external}
    nyfed=read_csv(directory/"r4_nyfed_nowcast.csv")
    latest_ny={}
    for row in sorted(nyfed,key=lambda r:r["vintage_date_et"]):
        latest_ny[row["quarter"]]=row
    scenario_growth={(r["scenario"],r["quarter"]):r["gdp_qoq_saar_pct"] for r in quarterly}
    scenario_table=[
        {**r,"base_pct":r["gdp_qoq_saar_pct"],
         "up_pct":scenario_growth.get(("up",r["quarter"]), ""),
         "down_pct":scenario_growth.get(("down",r["quarter"]), "")}
        for r in baseline if "2026Q1" <= r["quarter"] <= "2029Q4"
    ]
    forecast_quarters=[r for r in scenario_table if show_state(r)=="forecast" and r["quarter"]<="2028Q4"]
    if forecast_quarters:
        peak=max(forecast_quarters,key=lambda r:float(r["base_pct"]))
        later=[r for r in forecast_quarters if r["quarter"]>peak["quarter"]]
        trough=min(later,key=lambda r:float(r["base_pct"])) if later else None
        markers={r["quarter"] for r in (peak,trough) if r}
        for r in scenario_table:
            r["base_turn"]=r["base_pct"] if r["quarter"] in markers else ""
    comparison_q=[
        {"quarter":r["quarter"],"status":r["status"],"author":r["gdp_qoq_saar_pct"],
         **{institution:comparators.get((institution,r["quarter"],"qoq_saar_pct"),"")
            for institution in ("SPF","CBO","GDPNow")},
         "NYNowcast":latest_ny.get(r["quarter"],{}).get("nowcast_saar_pct","")}
        for r in baseline if "2026Q3" <= r["quarter"] <= "2029Q4"
    ]
    def comparison_annual(metric,author,institutions):
        return [
            {"year":r["year"],"status":r["status"],"author":r[author],
             **{inst:comparators.get((inst,r["year"],metric),"") for inst in institutions}}
            for r in base_annual if "2026"<=r["year"]<="2029"
        ]
    def conditional_paths(rows, period, growth):
        by_period={}
        for row in rows:
            axis=row[period]
            target=by_period.setdefault(axis,{period:axis,"status":row["status"]})
            case=row["scenario"]
            target[f"{case}_growth"]=row[growth]
            target[f"{case}_difference"]=row["gdp_growth_diff_pp"]
            target[f"{case}_level_difference"]=row["gdp_level_diff_pct"]
        return [by_period[key] for key in sorted(by_period)]

    tables={
        "AI季度贡献桥":sorted((r for r in quarter_bridge if r["scenario"]=="base"),key=lambda r:r["quarter"]),
        "AI年度贡献桥":sorted((r for r in year_bridge if r["scenario"]=="base"),key=lambda r:r["year"]),
        "AI条件季度图数据":conditional_paths(shock_quarters,"quarter","gdp_qoq_saar_pct"),
        "AI条件年度图数据":conditional_paths(shock_years,"year","gdp_calendar_pct"),
        "AI条件季度原表":shock_quarters,
        "AI条件年度原表":shock_years,
        "季度基准":baseline,
        "年度基准":base_annual,
        "季度情景":scenario_table,
        "所有季度情景":quarterly,
        "所有年度情景":annual,
        "专业预测原表":external,
        "纽约联储即时估计原表":nyfed,
        "季度预测对照":comparison_q,
        "日历年预测对照":comparison_annual("calendar_yoy_pct","gdp_calendar_pct",("SPF","CBO","IMF","OECD")),
        "年末同比预测对照":comparison_annual("q4q4_pct","gdp_q4q4_pct",("SEP","CBO")),
    }
    snapshot_sheets={
        "expenditure.csv":"支出分项预测",
        "macro_consistency.csv":"宏观一致性",
        "annual_intervals.csv":"年度预测区间",
        "estimated_coefficients.csv":"分项模型参数",
        "contributions.csv":"贡献明细",
        "ai_decomposition.csv":"AI贡献明细",
        "policy_paths.csv":"政策与外生变量",
        "assumptions.csv":"假设原表",
        "model_backtest_summary.csv":"回测误差",
        "nowcast.csv":"当前季即时估计",
        "nowcast_component_backtest.csv":"即时估计分项回测",
        "sources.csv":"来源登记",
        "r4_external_nowcast_bridge.csv":"外部即时估计分项",
        "r4_gdp_revision.csv":"R4预测修订对照",
        "q4_ai_attribution_change.csv":"当前季AI贡献变化",
        "q4_q1_handoff_comparison.csv":"跨季联接对照",
        "nowcast_capital_delivery.csv":"当前季资本品交付",
        "nowcast_capital_delivery_sensitivity.csv":"资本品交付敏感性",
        "nowcast_capital_absorption.csv":"资本品互斥归宿",
        "nowcast_capital_normal_sensitivity.csv":"资本品正常趋势",
        "nowcast_capital_normal_replay.csv":"资本品正常趋势回测",
    }
    for file,tab in snapshot_sheets.items():
        if (directory/file).exists():
            tables[tab]=read_csv(directory/file)

    r2_inputs={
        US_WEALTH_ANNUAL:"美股财富全年情景",
        US_WEALTH_QUARTERLY:"美股财富季度情景",
        ANNUAL_CSV:"CAPEX年度六档",
        QUARTER_CSV:"CAPEX季度四档",
        "q4_growth_bridge.csv":"Q4增长重估原表",
        "wealth_history_comparison.csv":"股票回报历史对照",
        "wealth_response_annual.csv":"股票涨跌全年响应",
        "wealth_response_quarterly.csv":"股票涨跌季度响应",
        "ai_stress_annual.csv":"AI联合压力网格",
        "ai_gdp_sensitivity.csv":"AI全模型联动敏感性",
        "ai_investment_mechanism_quarterly.csv":"投资金额传导季度",
        "ai_investment_mechanism_annual.csv":"投资金额传导年度",
        "ai_investment_shock_mechanism_quarterly.csv":"投资冲击金额季度",
        "ai_wealth_basket_coverage.csv":"居民AI股票篮子",
        "ai_wealth_mechanism_quarterly.csv":"财富金额传导季度",
        "ai_wealth_mechanism_annual.csv":"财富金额传导年度",
        "ai_wealth_history_charts.csv":"股票财富连续传导",
        "ai_wealth_history_basket_weights.csv":"AI篮子季度权重",
    }
    for file,key in r2_inputs.items():
        tables[key]=read_csv(directory/file)
    for row in tables["财富金额传导季度"]:
        for money in ("nominal","real"):
            gap=num(row.get(f"wealth_gap_{money}_bn"))
            row[f"wealth_gap_{money}_trn"]="" if gap is None else str(gap/1000)

    for scope in AI_HISTORY_LABELS:
        rows=[row for row in tables["股票回报历史对照"] if row["scope"]==scope]
        tables[f"{scope}历史图"]=sorted(rows,key=lambda row:row["quarter"])
    for scope in AI_HISTORY_LABELS:
        response={}
        for row in tables["股票涨跌全年响应"]:
            if row["scope"]!=scope:
                continue
            shock=float(row["price_shock_pct"])
            subgroup=response.setdefault(shock,{"price_shock_pct":f"{shock:g}","status":"conditional"})
            subgroup[f"diff_{row['year']}"]=row["gdp_growth_change_pp"]
        tables[f"{scope}股价幅度响应"]=sorted(response.values(),key=lambda row:float(row["price_shock_pct"]))
    us_wealth={}
    for row in tables["美股财富全年情景"]:
        year=row["year"]
        if year not in ("2027","2028"):
            continue
        shock=row["price_shock_pct"]
        amounts=us_wealth.setdefault(shock,dict(price_shock_pct=shock,status="conditional",
                               wealth_trillion=str(float(row["shock_wealth_change_nominal_bn"])/1000)))
        amounts[f"pce_{year}"]=row["wealth_pce_gross_change_bn"]
        amounts[f"domestic_{year}"]=row["wealth_pce_domestic_change_bn"]
    tables["美股财富与消费金额"]=sorted(us_wealth.values(),key=lambda row:float(row["price_shock_pct"]))
    pressure={}
    for row in tables["AI联合压力网格"]:
        if row["year"] not in ("2028","2029"):
            continue
        level=row["ai_investment_growth_2027_pct"]
        stock=f'{float(row["stock_drop_pct"]):g}'
        group=pressure.setdefault(level,{"investment_growth":level,"status":"conditional"})
        group[f"pct_{row['year']}_{stock}"]=row["gdp_calendar_pct"]
        group[f"level_{row['year']}_{stock}"]=row["gdp_level_diff_pct"]
    tables["AI压力曲线"]=sorted(pressure.values(),key=lambda row:float(row["investment_growth"]))

    source_links=list(dict.fromkeys((r["institution"],r["vintage_date"],r["source_url"]) for r in external if r.get("source_url")))
    source_links.extend(("纽约联储即时估计",row["vintage_date_et"],row["source_url"]) for row in latest_ny.values())
    return tables,source_links,core


def make_panels(tables, pressure_note):
    growth=Curve("GDP增速",GDP_BLUE,"gdp_qoq_saar_pct")
    def c(key,name,color):
        return Curve(name,color,key,"column")
    def l(key,name,color,dash=None):
        return Curve(name,color,key,dash=dash)
    def ai_stack(total):
        return (
            c("ai_direct_pp","AI投资净额估计",AI_CAPEX),c("ai_wealth_pp","AI财富估计",AI_WEALTH),
            c("non_ai_pp","非AI余项",NON_AI),total,
        )
    def shock(suffix):
        return (
            l(f"B_{suffix}","B 基准",BLUE),l(f"I_{suffix}","I 投资",AI_CAPEX),
            l(f"W_{suffix}","W 财富",AI_WEALTH),l(f"IW_{suffix}","IW 联合",DARK),
        )
    conditional=("从共同起点运行同一模型。I的2027年实际AI投资增速较B少10个百分点。"
                 "W的2027Q1 AI股票价格水平较B额外降低20%。IW合并两项路径。")
    panels=[
        Panel("G03","AI与GDP增长","AI与非AI的季度增长贡献","百分点/%","AI季度贡献桥","quarter",
              ai_stack(growth),
              "投资为扣除对应进口后的净贡献，财富为模型估计。非AI为核算余项。三项柱的代数和等于GDP环比折年增长。",mode="stack"),
        Panel("G03b","AI与GDP增长","AI与非AI的年度增长贡献","百分点/%","AI年度贡献桥","year",
              ai_stack(l("gdp_calendar_pct","GDP增速",GDP_BLUE)),
              "日历年实际GDP增长。贡献按同一季度水平路径累计并包含跨年结转。采用AI贡献可靠年份，起点之前保留缺失。",mode="stack"),
        Panel("G07a","投资降速与净拉动","美国AI投资规模（季调折年）","十亿美元","AI季度贡献桥","quarter",(
            l("ai_real_bn","实际投资（2017价）",BLUE),l("ai_nominal_bn","名义投资",RED),
        ),"美国境内固定资本形成的研究估计。两条线均为季调折年。实际以2017年美元计。名义以当期美元计。",measures=True),
        Panel("G07c","投资降速与净拉动","AI投资与财富的净拉动",UA,"AI季度贡献桥","quarter",(
            c("ai_direct_pp","AI投资净额估计",AI_CAPEX),c("ai_wealth_pp","AI财富估计",AI_WEALTH),
            l("ai_total_pp","AI合计",GDP_BLUE),
        ),"柱项为当季实际GDP环比折年贡献。正负项分别堆叠，合计线等于两项有符号贡献之和。",mode="stack",zoom=True),
        Panel("G07b","投资降速与净拉动","美国AI投资的季度同比",UP,"AI季度贡献桥","quarter",(
            l("ai_real_yoy_pct","实际投资",BLUE),l("ai_nominal_yoy_pct","名义投资",RED),
        ),"同比按同一价格口径的季度水平相除。同比缺失表示对照季度资料不足。",measures=True),
        Panel("G09a","投资如何影响GDP","AI投资毛贡献与进口抵消",UA,"投资金额传导季度","quarter",(
            c("ai_investment_gross_pp","投资毛贡献",BLUE),c("ai_import_pp","进口抵消",RED),
            l("ai_direct_pp","AI投资净额估计",AI_CAPEX),
        ),"同季度AI相关投资毛贡献加有符号进口抵消等于净国内贡献。毛投入和进口都来自同一GDP模型。",mode="stack"),
        Panel("G09d","投资如何影响GDP","投资放缓与进口减少（季调折年）","十亿美元","投资冲击金额季度","quarter",(
            l("ai_investment_loss_saar_bn","少投",AI_CAPEX),l("ai_import_saving_saar_bn","进口减少",RED),
            l("ai_domestic_loss_saar_bn","国内净量减少",BLUE),
        ),"I情景相对B的当季实际金额，按季调折年列示。投资减少额减去相关进口减少额是国内净量减少额。"),
        Panel("G15a","AI投资增速敏感性","AI投资增速对应的美国全年GDP增速","全年实际GDP增速（%）",
              "CAPEX年度六档","ai_growth_2027_pct",(
            l("gdp_2027","2027年",GDP_BLUE),l("gdp_2028","2028年",RED),
        ),"六档2027年美国境内AI实际投资增速，对应2027和2028全年实际GDP增速。股价及财富输入保持基准。",mode="response"),
        Panel("G15b","AI投资增速敏感性","美国季度GDP增速：条件预测","实际GDP环比折年（%）",
              "CAPEX季度四档","quarter",(
            l("gdp_base","基准 87.3%",GDP_BLUE),l("gdp_50","50%",SHOCK_LIGHT,"dash"),
            l("gdp_25","25%",RED,"dash_dot"),l("gdp_0","0%",DARK,"long_dash"),
        ),"图例为2027全年美国境内AI实际投资增速。2026Q4为共同起点，随后为条件预测。"),
        Panel("G13a","涨跌幅与财富效应","AI篮子季度涨跌和GDP贡献","股价变化（%）","ai_basket历史图","quarter",(
            l("price_return_pct","AI篮子价格涨跌 · 左轴",GDP_BLUE),
            c("gdp_contribution_pp","AI财富贡献 · 右轴",AI_WEALTH),
        ),"AI篮子为居民持有的八家AI公司。GDP贡献包含先前季度价格的滞后效应。同季度涨跌幅与GDP贡献作并列对照。",
        mode="dual",secondary_unit="GDP贡献（百分点）"),
        Panel("G13e","涨跌幅与财富效应","美股财富与消费变化（模型条件估计）","名义财富差（万亿美元）",
              "美股财富与消费金额","price_shock_pct",(
            l("wealth_trillion","名义财富差（左）",DARK),l("pce_2027","2027消费增量（右）",BLUE),
            l("pce_2028","2028消费增量（右）",RED),
        ),"2027Q1同时冲击AI8与其他美国上市股票，海外沿基准。财富为相对基准的名义存量差。消费为各年实际PCE变化，含进口。",
        mode="dual_response",secondary_unit="全年实际消费变化（十亿美元，2017价）"),
        Panel("G13b","涨跌幅与财富效应","居民上市股票（含海外）与GDP","股价变化（%）","all_listed历史图","quarter",(
            l("price_return_pct","居民上市股票涨跌 · 左轴",GDP_BLUE),
            c("gdp_contribution_pp","居民上市股票财富贡献 · 右轴",AI_WEALTH),
        ),"价格折线为美国居民持有的全部上市股票（含海外）的VTI和ACWX代理。GDP柱为同范围的模型财富贡献。两条轴的单位不同。",
        mode="dual",secondary_unit="GDP贡献（百分点）"),
        Panel("G13c","涨跌幅与财富效应","股价额外涨跌对全年GDP增速的影响",UA,"ai_basket股价幅度响应","price_shock_pct",(
            l("diff_2027","2027年",GDP_BLUE),l("diff_2028","2028年",RED),
        ),"模型在同一2027Q1施加居民AI篮子额外价格水平差。横轴涨跌相对B，随后的价格增长沿B。纵轴为全年实际GDP增速差。",mode="response"),
        Panel("G12a","补充情景","股市与AI股票篮子的价格走势","2022Q1=100","股票财富连续传导","quarter",(
            l("sp500_price_index","标普500价格",GDP_BLUE),l("ai_basket_price_index","AI篮子价格估计",AI_WEALTH),
        ),"两条线以2022Q1为100。使用价格，不计分红。标普历史为实际行情；八家公司季初市值权重用于重建AI篮子。只有AI篮子延伸为现有预测假设。"),
        Panel("G12b","补充情景","居民AI有效财富存量估计","十亿美元（2017价）","股票财富连续传导","quarter",(
            l("wealth_ai_effective_real_bn","实际有效财富估计",BLUE),
        ),"居民AI归因的股价重估经持久及暂时成分处理后折为2017年价，展示模型累计有效财富存量。持有市场值、净买入、股息及其他交易不进入该序列。"),
        Panel("G12c","补充情景","AI财富支持的消费估计（季调折年）","十亿美元（2017价）","股票财富连续传导","quarter",(
            l("wealth_ai_pce_real_saar_bn","扣除进口前",CYAN),
            l("wealth_ai_pce_domestic_saar_bn","扣除进口后",RED),
        ),"2017年价、季调折年。六季度传导与1.5%年度股票财富消费倾向沿用已审模型。扣除进口的消费是国内贡献部分，两线不相加。负值表示消费减少。"),
        Panel("G12d","补充情景","AI股票财富对GDP增长的拉动",UA,"股票财富连续传导","quarter",(
            l("wealth_ai_gdp_growth_pp","AI财富估计",AI_WEALTH),
        ),"单位为实际GDP季度环比折年增速贡献的百分点。逐季等于G03、G07c和季度AI贡献桥。"),
        Panel("G09b","居民财富回撤","居民AI股票篮子财富缺口","万亿美元","财富金额传导季度","quarter",(
            l("wealth_gap_nominal_trn","名义缺口",RED),l("wealth_gap_real_trn","实际缺口（2017价）",BLUE),
        ),"W情景覆盖美国居民直接及穿透持有的八家公司股票。实际按价格平减。财富属于存量，金额为相对基准的正向缺口。"),
        Panel("G09c","居民财富回撤","财富回撤后的减少额（季调折年）","十亿美元（2017价）","财富金额传导季度","quarter",(
            l("wealth_full_pce_loss_saar_bn","完全传导消费减少",GRAY),l("wealth_real_pce_loss_saar_bn","消费减少",CYAN),
            l("wealth_domestic_pce_loss_saar_bn","国内消费减少",RED),l("gdp_level_loss_saar_bn","GDP减少",BLUE),
        ),"正值为相对B的消费或GDP减少额。季度流量采用2017年价格，按季调折年。完全传导线用于比较时滞，前三条不应相加。"),
        Panel("G10a","压力测试与增长后果","联合压力下的2028年GDP增速",UP,"AI压力曲线","investment_growth",(
            l("pct_2028_0","篮子回撤0%",BLUE),l("pct_2028_10","回撤10%",SHOCK_LIGHT,"dash"),
            l("pct_2028_20","回撤20%",RED,"dash_dot"),l("pct_2028_30","回撤30%",DARK,"long_dash"),
        ),"横轴为2027年AI实际投资全年增速。点为已运行条件，线段连接相邻点。全年GDP为日历年均值增长。"+pressure_note,mode="response"),
        Panel("G10b","压力测试与增长后果","联合压力下的2029年GDP水平差",UP,"AI压力曲线","investment_growth",(
            l("level_2029_0","篮子回撤0%",BLUE),l("level_2029_10","回撤10%",SHOCK_LIGHT,"dash"),
            l("level_2029_20","回撤20%",RED,"dash_dot"),l("level_2029_30","回撤30%",DARK,"long_dash"),
        ),"横轴为2027年AI实际投资增速。纵轴为2029全年GDP平均水平相对B的百分比差。",mode="response"),
        Panel("G08e","增长与水平","额外AI冲击的季度GDP水平差",UP,"AI条件季度图数据","quarter",shock("level_difference"),
              conditional+"各路径实际GDP季度水平相对B的差。"),
        Panel("G08f","增长与水平","额外AI冲击的全年GDP水平差",UP,"AI条件年度图数据","year",shock("level_difference"),
              conditional+"各路径实际GDP年度均值相对B的差。"),
        Panel("G08a","补充情景","额外AI冲击下GDP季度增长",UP,"AI条件季度图数据","quarter",shock("growth"),
              conditional+"单位为实际GDP季度环比折年率。"),
        Panel("G08b","增长与水平","额外AI冲击的季度增长差",UA,"AI条件季度图数据","quarter",shock("difference"),
              conditional+"各路径相对B的实际GDP环比折年增速差。"),
        Panel("G08c","补充情景","额外AI冲击下GDP全年增长",UP,"AI条件年度图数据","year",shock("growth"),
              conditional+"日历年按季度水平平均计算。"),
        Panel("G08d","增长与水平","额外AI冲击的全年增长差",UA,"AI条件年度图数据","year",shock("difference"),
              conditional+"各路径相对B的日历年实际GDP增速差。"),
        Panel("G01","预测与外部对照","美国实际GDP季度增长",UP,"季度基准","quarter",(growth,),
              "实际GDP环比折年率。阴影为修订历史滚动回测得到的误差幅度带。概率覆盖率尚未校准。最后实际与当前季分开显示。",
              band=("hist_error_band_lower_pct","hist_error_band_upper_pct","历史误差幅度带"),zoom=True),
        Panel("G02","AI与GDP增长","支出法季度增长贡献","百分点/%","季度基准","quarter",(
            c("pce_pp","消费",RED),c("fixed_pp","固定投资",CYAN),c("inventory_pp","库存",PINK),
            c("government_pp","政府",DARK),c("net_exports_pp","净出口",PALE),
            c("chain_residual_pp","链式余差",GRAY),growth,
        ),"柱为百分点，GDP线为环比折年%。正负项分别从零累计，各项代数和等于GDP。链式余差单列。",mode="stack"),
        Panel("G04","预测与外部对照","基准及条件情景增长路径",UP,"季度情景","quarter",(
            l("base_pct","基准",BLUE),l("up_pct","广义上行",CYAN),l("down_pct","广义下行",RED),
            Curve("基准拐点",BLUE,"base_turn","point"),
        ),"广义下行同时改变外需、关税、利率、信用和AI假设。圆点标2027-2028年基准预测高点及其后低点。"),
        Panel("G05a","预测与外部对照","季度增长的专业预测对照",UP,"季度预测对照","quarter",(
            l("author","本研究",BLUE),l("SPF","SPF",RED),l("CBO","CBO",CYAN),Curve("GDPNow",DARK,"GDPNow","point"),
            Curve("纽约联储",PALE,"NYNowcast","point"),
        ),"同口径为季调环比折年增长。SPF 2026-11-16，GDPNow 2026-12-01，纽约联储2026-12-04，CBO 2026-02-11。缺失保持空缺。"),
        Panel("G05b","预测与外部对照","日历年增长的专业预测对照",UP,"日历年预测对照","year",(
            l("author","本研究",BLUE),l("SPF","SPF",RED),l("CBO","CBO",CYAN),l("IMF","IMF",DARK),l("OECD","OECD",GRAY),
        ),"同口径为全年平均实际GDP增长。SPF、CBO、IMF和OECD的发布时间见原表。"),
        Panel("G05c","预测与外部对照","年末同比的专业预测对照",UP,"年末同比预测对照","year",(
            l("author","本研究",BLUE),l("SEP","SEP",RED),l("CBO","CBO",CYAN),
        ),"同口径为Q4/Q4。SEP为2026-09-16发布。CBO由2026-02-11版季度实际GDP水平计算。"),
        Panel("G06a","预测与外部对照","美国实际GDP季度同比",UP,"季度基准","quarter",(
            l("gdp_yoy_pct","季度同比",BLUE),
        ),"同一实际GDP水平的季度同比。当前季估计和未来预测用虚线。"),
        Panel("G06b","预测与外部对照","美国实际GDP年度增长",UP,"年度基准","year",(
            l("gdp_calendar_pct","日历年",BLUE),l("gdp_q4q4_pct","Q4/Q4",RED),
        ),"日历年使用四季平均。Q4/Q4只比较第四季度。历史从2010年开始。"),
    ]
    order=("G03","G02","G09a","G07c","G13a","G13e","G13b","G13c",
           "G03b","G07a","G07b","G09d","G15a","G15b","G09b","G09c","G10a","G10b",
           "G08b","G08e","G08d","G08f","G01","G04","G05a","G05b","G05c","G06a","G06b","G12a","G12b","G12c","G12d","G08a","G08c")
    panels.sort(key=lambda panel:order.index(panel.id))
    response=next(panel for panel in panels if panel.id=="G13c")
    panels.insert(order.index("G13c")+1,replace(response,id="G13d",table="all_listed股价幅度响应",
                  note="美国居民所持全部上市股票（含海外），同一时点对三组权益施加股价变化。"))
    pairs=[]
    for panel in panels:
        rows=list(enumerate(tables[panel.table],2))
        if panel.table in ("季度基准","AI季度贡献桥"):
            rows=[(i,row) for i,row in rows if "2022Q1" <= row["quarter"] <= "2029Q4"]
        elif panel.table=="年度基准":
            rows=[(i,row) for i,row in rows if "2010"<=row["year"]<="2029"]
        elif panel.table=="AI年度贡献桥":
            rows=[(i,row) for i,row in rows if all(num(row.get(c.key)) is not None for c in panel.curves)]
        pairs.append((panel,rows,build_panel(panel,[row for _,row in rows])))
    return pairs


def check_sheet(book,pairs,fmt):
    ws=sheet(book,"组合核算")
    ws.set_row(0,30)
    ws.set_column("A:B",14)
    ws.set_column("C:E",24)
    ws.write_row(0,0,["图号","季度","柱合计","GDP折线","差额"],fmt["head"])
    row=1
    # Keep formula addresses on the calculation sheet independent of gallery order.
    calculation_order = ("G03", "G02", "G03b", "G07c")
    stacks = {panel.id: (panel, spec) for panel, _, spec in pairs if spec["mode"] == "stack"}
    remaining = [chart_id for chart_id in stacks if chart_id not in calculation_order]
    for chart_id in (*calculation_order, *remaining):
        panel, spec = stacks[chart_id]
        independent=[c for c in spec["series"] if c["kind"]=="column"]
        line=next(c for c in spec["series"] if c["kind"]=="line")
        for i,label in enumerate(spec["labels"],1):
            contributions=sum(c["values"][i-1] for c in independent)
            total=line["values"][i-1]
            ws.write_row(row,0,[panel.id,label],fmt["text"])
            first=cell(panel.id,i,1)
            last=xl_rowcol_to_cell(i,len(independent))
            formula(ws,row,2,f"SUM({first}:{last})",contributions,fmt["num"])
            formula(ws,row,3,cell(panel.id,i,len(independent)+1),total,fmt["num"])
            formula(ws,row,4,f"{xl_rowcol_to_cell(row,2)}-{xl_rowcol_to_cell(row,3)}",contributions-total,fmt["num"])
            row+=1


CSS = """
:root{font-family:"Microsoft YaHei","Noto Sans CJK SC",Arial,sans-serif;color:#16293d;background:#f3f5f8}
*{box-sizing:border-box}
body{margin:0}
main,header>div{padding:0 18px;max-width:1320px;margin:auto}
header{padding:22px 0 14px;background:#fff;border-bottom:1px solid #d8e3ed}
h1,h2{color:#003296}
h1{font-size:25px;margin:0 0 14px}
h2{font-size:18px;margin:25px 0 11px}
nav,.actions{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
header .actions{margin-top:12px}
nav a,a{color:#003296}
nav a{font-size:14px}
figure{margin:0}
.cards{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
body.single .cards{grid-template-columns:1fr}
body.single article{max-width:790px}
article{background:#fff;border:1px solid #dbe3ed;border-radius:5px;padding:7px 6px;min-width:0}
article .actions{margin:4px 9px}
svg[data-report-chart]{width:100%;display:block;background:#fff;font-family:Arial,"Microsoft YaHei","Noto Sans CJK SC","PingFang SC",sans-serif;font-variant-numeric:tabular-nums}
svg[data-report-chart] text{fill:#003296;font-size:14pt;font-weight:400}
svg[data-report-chart] [data-chart-role=title]{font-size:17pt;font-weight:400}
svg[data-report-chart] [data-chart-role=axis],svg[data-report-chart] [data-chart-role=tick]{stroke:#5B9BD5;stroke-width:1.32;fill:none}
button{font:inherit;font-size:13px;color:#003296;background:#fff;border:1px solid #abc0d6;border-radius:4px;padding:6px 10px;cursor:pointer}
select{font:inherit;font-size:13px;color:#003296;background:#fff;border:1px solid #abc0d6;border-radius:4px;padding:5px}
article label{font-size:13px;color:#003296}
button:focus-visible,a:focus-visible,select:focus-visible{outline:2px solid #003296;outline-offset:2px}
[role=status]{color:#003296;font-size:13px}
.key-outlook{margin-top:17px;padding:11px 14px;background:#fff;border:1px solid #dbe3ed;border-radius:5px}
.key-outlook p{font-size:14px;line-height:1.55;color:#003296;margin:4px 0}
.analysis-block{min-width:0;margin:14px 0 5px;padding:5px 12px 11px;background:#fff;border:1px solid #dbe3ed;border-radius:5px}
.analysis-block h3{font-size:15px;color:#003296;margin:8px 0}
.analysis-block p,.analysis-block label,details summary{font-size:14px;line-height:1.55;color:#003296}
.analysis-block p{margin:8px 0 1px}
.analysis-block [hidden]{display:none}
details{margin:18px 0 0}
details summary{padding:5px 0 11px;cursor:pointer}
.summary td[data-under]{background:#FAD5D5;color:#9E0000}
.summary{margin:14px 0 4px;overflow:auto;background:#fff;border:1px solid #dbe3ed;border-radius:5px}
.summary table{width:100%;min-width:620px;border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums}
.readout-cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(170px,100%),1fr));gap:8px;margin:12px 0}.readout-cards div{padding:10px;border:1px solid #dbe3ed;border-radius:5px}.readout-cards dt{font-size:13px;color:#003296}.readout-cards dd{margin:3px 0 0;font-weight:650;font-variant-numeric:tabular-nums}.summary caption{padding:10px 12px;font-weight:600;text-align:left;color:#003296}
.summary td,.summary th{padding:8px 10px;border-top:1px solid #dbe3ed;text-align:right;white-space:nowrap}
.summary tbody th,.summary thead th:first-child{text-align:left}
.summary thead th{color:#003296;background:#f5f8fc}
.sources{padding:0 14px 17px;background:#fff;border:1px solid #dbe3ed;border-radius:5px;margin-top:20px}
.sources p,.sources li{font-size:14px;line-height:1.6}
.sources li{margin-bottom:5px}
footer{height:25px}
@media(max-width:800px){.cards{grid-template-columns:1fr}main,header>div{padding:0 9px}}
"""


def summary_table(title, columns, data, signed=()):
    header="".join(f'<th scope="col">{escape(name)}</th>' for name,_ in columns)
    lines=[]
    for row in data:
        values=[num(row.get(key)) for _,key in columns[1:]]
        first=escape(row[columns[0][1]])
        cells="".join(
            "<td>—</td>" if value is None else
            f"<td>{value:+.3f}</td>" if key in signed else f"<td>{value:.3f}</td>"
            for (_,key),value in zip(columns[1:],values)
        )
        lines.append(f'<tr><th scope="row">{first}</th>{cells}</tr>')
    return (f'<div class="summary"><table><caption>{escape(title)}</caption>'
            f'<thead><tr>{header}</tr></thead><tbody>{"".join(lines)}</tbody></table></div>')


def amount_tables(tables,group):
    schemas=(
        ("investment-bridge-year","投资降速金额桥","投资金额传导年度",(
            ("基准实际增速（%）","base_ai_investment_growth_pct"),("降速后实际增速（%）","scenario_ai_investment_growth_pct"),
            ("基准投资","base_ai_investment_bn"),("降速后投资","scenario_ai_investment_bn"),
            ("投资相对B变化（%）","ai_investment_level_change_pct"),
            ("少投资","ai_investment_loss_bn"),("进口减少","ai_import_saving_bn"),
            ("国内净量减少","ai_domestic_loss_bn"),("GDP水平少","gdp_level_loss_bn"),
            ("GDP增速少（百分点）","gdp_growth_loss_pp"),
        )),
        ("wealth-bridge-year","居民AI股票回撤金额桥","财富金额传导年度",(
            ("完全传导消费","wealth_full_pce_loss_bn"),("实际消费少","wealth_real_pce_loss_bn"),
            ("消费进口减少","wealth_pce_import_saving_bn"),("国内消费少","wealth_domestic_pce_loss_bn"),
            ("GDP水平少","gdp_level_loss_bn"),("GDP增速少（百分点）","gdp_growth_loss_pp"),
        )),
    )
    blocks=[]
    for identifier,title,source,columns in schemas:
        if (group=="投资如何影响GDP") != (identifier=="investment-bridge-year"):
            continue
        rows=[row for row in tables[source] if "2027"<=row["year"]<="2029"]
        options="".join(f'<option>{row["year"]}</option>' for row in rows)
        panels="".join(
            f'<div data-bridge-period="{row["year"]}"' + (' hidden' if index else '') + '>'
            + summary_table("实际金额为十亿美元",(("年份","year"),*columns),[row])
            + '</div>' for index,row in enumerate(rows)
        )
        blocks.append(f'<div class="analysis-block" data-bridge><h3>{title}</h3>'
                      f'<label for="{identifier}">年度</label> '
                      f'<select id="{identifier}" data-bridge-select>{options}</select>{panels}</div>')
    w0=next(row for row in tables["财富金额传导季度"] if row["quarter"]=="2026Q4")
    w1=next(row for row in tables["财富金额传导季度"] if row["quarter"]=="2027Q1")
    basket="、".join(row["company"] for row in tables["居民AI股票篮子"])
    source=(
        f'美国居民AI篮子覆盖{escape(basket)}。2026Q4名义持有估算为{float(w0["base_equity_basket_nominal_bn"])/1000:.3f}万亿美元。'
        f'2027Q1基准为{float(w1["base_equity_basket_nominal_bn"])/1000:.3f}万亿美元，额外回撤20%形成'
        f'{float(w1["wealth_gap_nominal_bn"])/1000:.3f}万亿美元名义缺口和'
        f'{float(w1["wealth_gap_real_bn"])/1000:.3f}万亿美元实际缺口。'
        f'1.5%年度消费倾向对应{float(w1["wealth_full_pce_loss_saar_bn"]):.2f}十亿美元的完全传导年率。'
        '消费按六季度分步传导，全年实际消费与GDP差见下表。'
    )
    return (f'<div class="analysis-block"><p>{source}</p></div>' if group=="居民财富回撤" else "")+"".join(blocks)


def pressure_path_note(directory):
    inputs = {
        (row["quarter"], row["investment_case"]): float(row["ai_real_bn"])
        for row in read_csv(directory / "ai_stress_inputs.csv") if float(row["stock_drop_pct"]) == 0
    }
    start = inputs["2026Q4", "base"]
    baseline = inputs["2027Q4", "base"]
    zero = inputs["2027Q4", "0"]
    decline = inputs["2027Q4", "-20"]
    return (
        f"按现有等距斜坡，2027年全年投资零增长时，2027Q4实际投资为{zero:.3f}十亿美元"
        f"（2017年价，季调折年），同比下降{100*(1-zero/start):.2f}%，"
        f"较同季基准低{100*(1-zero/baseline):.2f}%。全年投资下降20%时，Q4同比下降{100*(1-decline/start):.2f}%。"
    )


def stress_table(pressure_note):
    return (
        '<div class="analysis-block"><h3>已运行的联合压力条件</h3>'
        f'<p>{escape(pressure_note)}</p>'
        '<label for="stress-year">年度</label> <select id="stress-year">'
        '<option>2027</option><option selected>2028</option><option>2029</option></select> '
        '<label for="stress-metric">指标</label> <select id="stress-metric">'
        '<option value="gdp_calendar_pct">GDP全年增速（%）</option>'
        '<option value="gdp_growth_diff_pp">相对B的增速差（百分点）</option>'
        '<option value="gdp_level_diff_pct">相对B的GDP水平差（%）</option>'
        '<option value="cumulative_real_output_diff_bn">累计实际产出差（十亿美元）</option>'
        '</select><div id="stress-matrix" aria-live="polite"></div></div>'
    )


def sensitivity_summary(tables):
    rows=tables["AI全模型联动敏感性"]
    b=[row for row in rows if row["year"]=="2028" and row["scenario"]=="B"]
    shares=[float(row["ai_share_of_slowdown_2028_pct"]) for row in b
            if num(row.get("ai_share_of_slowdown_2028_pct")) is not None]
    center=next(row for row in b if row["specification"]=="center")
    share_note=(
        f'2028年，AI对GDP降速的核算解释份额为{min(shares):.2f}%-{max(shares):.2f}%，'
        f'中心为{float(center["ai_share_of_slowdown_2028_pct"]):.2f}%。'
        '区间来自替代模型规格。各规格与各自基准比较。'
    )
    pages=[]
    for year in ("2027","2028","2029"):
        for shock in ("W","IW"):
            group=[row for row in rows if row["year"]==year and row["scenario"]==shock]
            growth=[float(row["gdp_growth_diff_pp"]) for row in group]
            level=[float(row["gdp_level_diff_pct"]) for row in group]
            pages.append({"period":f"{year} {shock}","growth_min":min(growth),"growth_max":max(growth),
                          "level_min":min(level),"level_max":max(level)})
    return (
        f'<div class="analysis-block"><p>{share_note}</p></div>'
        +summary_table("各规格对GDP冲击的范围",(("年度及情景","period"),("增速差下界（百分点）","growth_min"),
          ("增速差上界（百分点）","growth_max"),("水平差下界（%）","level_min"),("水平差上界（%）","level_max")),
          pages,("growth_min","growth_max","level_min","level_max"))
    )


def q4_summary(tables, *, table=False):
    bridge=tables["Q4增长重估原表"]
    def endpoint(field):
        return next(value for row in bridge if (value:=num(row.get(field))) is not None)
    q3=endpoint("new_start_pct")
    q4=endpoint("new_end_pct")
    old=endpoint("old_end_pct")
    changes=[]
    for row in bridge:
        alias=row["component"].strip().lower().replace(" ","_").replace("-","_")
        if alias in Q4_NAMES:
            changes.append({"item":Q4_NAMES[alias],"current":float(row["new_contribution_change_pp"]),
                            "old":num(row.get("old_contribution_change_pp"))})
    if table:
        capital=tables["当前季资本品交付"][0]
        amounts=[float(capital["capital_goods_"+suffix+"_saar_mil"])/1000 for suffix in (
            "import_volume_delta","normal_import_delta","surprise_import_delta","fixed_equipment_assumed","surprise_unresolved"
        )]
        gross,normal,surprise,equipment,unresolved=amounts
        absorption=(f"实际资本品进口增加{gross:.1f}十亿美元（季调折年），其中正常趋势{normal:.1f}、"
                    f"异常增量{surprise:.1f}。模型假设异常增量中{equipment:.1f}在当季进入设备投资，"
                    f"其余{unresolved:.1f}的用途尚未识别。")
        return (summary_table("两版即时估计中的Q3至Q4贡献差（百分点）",(
            ("支出分项","item"),("旧版","old"),("本轮","current"),
        ),changes,("old","current")) + f'<div class="analysis-block"><p>{absorption}</p></div>')
    ranked=sorted(changes,key=lambda item:item["current"])
    key_drag="、".join(f'{item["item"]}{item["current"]:+.2f}个百分点' for item in ranked[:2])
    ai_quarter={row["quarter"]:row for row in tables["AI季度贡献桥"]}
    ai_change=float(ai_quarter["2026Q4"]["ai_total_pp"])-float(ai_quarter["2026Q3"]["ai_total_pp"])
    nonai_change=float(ai_quarter["2026Q4"]["non_ai_pp"])-float(ai_quarter["2026Q3"]["non_ai_pp"])
    share=f'（占GDP增速变化的{100*ai_change/(q4-q3):.1f}%）' if abs(q4-q3)>1e-7 else ''
    recent_ny=max((row for row in tables["纽约联储即时估计原表"] if row["quarter"]=="2026Q4"),
                  key=lambda row:row["vintage_date_et"])
    gdpnow=next(float(row["value"]) for row in tables["专业预测原表"] if row["institution"]=="GDPNow" and row["period"]=="2026Q4")
    return (
        f'2026Q3实际GDP环比折年增长{q3:.2f}%。本轮2026Q4即时估计{q4:.2f}%（旧版{old:.2f}%），'
        f'较Q3变动{q4-q3:+.2f}个百分点。支出桥中主要负项为{key_drag}。'
        f'AI贡献变动{ai_change:+.3f}个百分点{share}，非AI余项变动{nonai_change:+.3f}个百分点。'
        f'亚特兰大联储12月1日约{gdpnow:.1f}%，纽约联储12月4日为{float(recent_ny["nowcast_saar_pct"]):.2f}%。'
    )


def r4_wealth_controls(tables):
    source=sorted({row["quarter"] for row in tables["股票回报历史对照"]})
    periods="".join(f'<option{" selected" if q=="2026Q3" else ""}>{q}</option>' for q in source)
    amounts=sorted({float(row["price_shock_pct"]) for row in tables["股票涨跌全年响应"]})
    options="".join(
        f'<option value="{value:g}"{" selected" if value==10 else ""}>'
        f'{value:+g}%</option>' for value in amounts
    )
    readout=(
        '<div class="analysis-block"><h3>历史季度并列读数</h3>'
        '<label for="history-scope">股票范围</label> <select id="history-scope">'
        '<option value="ai_basket">居民AI篮子</option><option value="all_listed">美国居民持有的全部上市股票（含海外）</option></select> '
        f'<label for="history-period">季度</label> <select id="history-period">{periods}</select>'
        '<p>当季财富、消费及GDP贡献包含过去季度冲击的时滞作用。美国居民持有的全部上市股票（含海外）使用VTI与ACWX作为价格代理。</p>'
        '<div id="history-readout" aria-live="polite"></div></div>'
    )
    response=(
        '<div class="analysis-block"><h3>2027Q1 股价冲击的条件结果</h3>'
        '<label for="response-scope">股票范围</label> <select id="response-scope">'
        '<option value="ai_basket">AI8篮子</option><option value="all_listed">美国居民持有的全部上市股票（含海外）</option></select> '
        f'<label for="response-shock">额外涨跌幅</label> <select id="response-shock">{options}</select>'
        '<p>两种股票范围为替代情景。全市场包含AI8。消费为全年实际流量，2017年价。</p>'
        '<div id="response-readout" aria-live="polite"></div></div>'
    )
    return readout,response


def key_outlook(tables):
    years={row["year"]:row for row in tables["AI年度贡献桥"]}
    a26,a27,a28,a29=(float(years[year]["ai_total_pp"]) for year in ("2026","2027","2028","2029"))
    n27,n28=(float(years[year]["non_ai_pp"]) for year in ("2027","2028"))
    g27,g28,g29=(float(years[year]["gdp_calendar_pct"]) for year in ("2027","2028","2029"))
    zero=next(row for row in tables["AI联合压力网格"] if row["year"]=="2028" and
              row["investment_case"]=="0" and num(row["stock_drop_pct"])==0)
    near=next(row for row in tables["AI联合压力网格"] if row["year"]=="2028" and
              row["investment_case"]=="25" and num(row["stock_drop_pct"])==20)
    timing=(f"AI全年贡献在2027年仍由{a26:.3f}升至{a27:.3f}个百分点，"
            f"2028年降至{a28:.3f}，2029年再降至{a29:.3f}。")
    attribution=(f"2028年GDP增长由{g27:.3f}%降至{g28:.3f}%。"
                 f"AI少拉动{a27-a28:.3f}个百分点，解释当年降速的{100*(a27-a28)/(g27-g28):.2f}%。"
                 f"非AI余项也由{n27:.3f}降至{n28:.3f}个百分点。"
                 f"2029年AI解释当年降速的{100*(a28-a29)/(g28-g29):.2f}%。")
    stress=(f"若2027年AI实际投资转为零增长，且股票无额外回撤，2028年GDP增速降至{float(zero['gdp_calendar_pct']):.3f}%。"
            f"AI投资增速为25%且居民AI篮子额外回撤20%时，2028年GDP增速为{float(near['gdp_calendar_pct']):.3f}%。")
    return (
        f'<aside class="key-outlook"><p><strong>当前季重估</strong> {q4_summary(tables)}</p>'
        f'<p><strong>何时减弱</strong> {timing}</p>'
        f'<p><strong>解释多少</strong> {attribution}</p><p><strong>何种压力改变预测</strong> {stress}</p></aside>'
    )


def capex_section(tables, cards):
    data={row["investment_case"]:row for row in tables["CAPEX年度六档"]}
    base, lower, zero=(data[k] for k in ("base","minus10pp","0"))
    options="".join(
        f'<option value="{escape(row["ai_growth_2027_pct"])}"{" selected" if k=="50" else ""}>'
        f'{float(row["ai_growth_2027_pct"]):.2f}%{"（基准）" if k=="base" else ""}</option>'
        for k,row in data.items()
    )
    quarter={row["quarter"]:row for row in tables["CAPEX季度四档"]}
    end,next_q=(quarter[q] for q in ("2027Q4","2028Q1"))
    return (
        f'<p class="analysis-block"><strong>基准附近：AI投资增速从{float(base["ai_growth_2027_pct"]):.1f}%降至'
        f'{float(lower["ai_growth_2027_pct"]):.1f}%</strong>，2027年GDP增速少{abs(float(lower["diff_2027"])):.6f}个百分点，'
        f'2028年少{abs(float(lower["diff_2028"])):.6f}个百分点。2027年实际GDP年均水平少'
        f'{abs(float(lower["level_diff_bn_2027"])):.3f}十亿美元（2017年价）。</p>'
        f'<div class="cards">{cards[0]}<div class="analysis-block">'
        '<label for="capex-growth">2027年美国境内AI实际投资增速</label> '
        f'<select id="capex-growth">{options}</select><div id="capex-readout" aria-live="polite"></div>'
        f'<button data-capex-csv="{ANNUAL_CSV}">下载年度CSV</button></div>'
        f'{cards[1]}<div class="analysis-block"><h3>季度增速交叉后，GDP水平仍低</h3>'
        f'<p>零增长情景到2027Q4为{float(end["gdp_0"]):.3f}%，基准为{float(end["gdp_base"]):.3f}%。'
        f'2028Q1零增长情景为{float(next_q["gdp_0"]):.3f}%，略高于基准的{float(next_q["gdp_base"]):.3f}%。'
        f'本年全年增长仍只有{float(zero["gdp_2028"]):.3f}%，年均GDP水平比基准低'
        f'{abs(float(zero["level_diff_2028"])):.3f}%。单季反弹从较低的GDP水平起算。</p>'
        f'<button data-capex-csv="{QUARTER_CSV}">下载季度CSV</button></div></div>'
        '<details><summary>AI投资（CAPEX）口径与路径假设</summary>'
        '<p>美国境内设备、建筑及配套电力、资本化软件和研发的实际固定投资，按2017年价。投资额为含进口的毛投资。'
        'GDP已扣相关进口，并保留收入、就业等内生反馈。外生股价及两类财富消费输入沿用基准。</p>'
        '<p>2026Q4为共同起点。2027Q1至Q4按1/4、1/2、3/4、1逐步形成相对投资水平差，以达到各档全年目标。'
        '2028年起保持2027Q4相对水平缺口，季度投资增速恢复基准，年度同比仍受结转影响。曲线连接已运行点。</p></details>'
    )


def us_wealth_controls(rows):
    options="".join(f'<option value="{float(r["price_shock_pct"]):g}"'
                    f'{" selected" if float(r["price_shock_pct"])==10 else ""}>'
                    f'{float(r["price_shock_pct"]):+g}%</option>' for r in rows)
    return ('<div class="analysis-block"><h3>相对基准的财富存量差与全年实际消费变化</h3>'
            '<label for="us-wealth-shock">2027Q1美股额外涨跌</label> '
            f'<select id="us-wealth-shock">{options}</select>'
            '<div id="us-wealth-readout" aria-live="polite"></div>'
            '<details><summary>范围、价格路径与消费时滞</summary>'
            '<p>冲击覆盖美国居民持有的AI8及其他美国上市股票。海外股票保持基准。'
            '2027Q1施加一次性价格水平差，此后两组美股各沿基准涨幅增长。'
            '消费按六季度传导，2027、2028各为该年实际新增消费，含进口。国内消费为扣除对应进口后的部分。</p>'
            '</details></div>')


def write_gallery(pairs,quarterly,ai_downloads,target,version,links,tables,pressure_note):
    alternate=next(spec for panel,_,spec in pairs if panel.id=="G13d")
    pairs=[pair for pair in pairs if pair[0].id!="G13d"]
    lead_groups = {
        "G03": "季度GDP总览", "G02": "季度GDP总览",
        "G09a": "AI投资与净拉动", "G07c": "AI投资与净拉动",
        "G07a": "AI投资规模与增速", "G07b": "AI投资规模与增速",
    }
    def section_group(panel):
        return lead_groups.get(panel.id, panel.group)

    groups = tuple(dict.fromkeys(section_group(panel) for panel, _, _ in pairs))
    section_ids = ["capex-sensitivity" if group == "AI投资增速敏感性" else
                   f"group-{i}" for i, group in enumerate(groups)]
    nav="".join(f'<a href="#{section_id}">{group}</a>' for section_id,group in zip(section_ids,groups))
    sections=[]
    for section_id,group in zip(section_ids,groups):
        group_cards=[]
        for p,src,spec in pairs:
            if section_group(p)!=group:
                continue
            focus='<button data-focus aria-pressed="false">聚焦 2026-2029</button>' if p.zoom else ""
            measure=('<label>价格口径 <select data-measure><option value="both">并列</option>'
                     '<option value="real">实际</option><option value="nominal">名义</option></select></label>') if p.measures else ""
            group_cards.append(f'<article id="{p.id}"><figure></figure><div class="actions">{focus}{measure}'
                '<button data-download>下载 PNG</button><button data-copy>复制图片</button>'
                '<span role="status"></span></div></article>')
        summary=""
        if group=="AI与GDP增长":
            annual=[r for r in tables["AI年度贡献桥"] if "2026"<=r["year"]<="2029"]
            columns=(
                ("年份","year"),("AI投资","ai_direct_pp"),("AI财富","ai_wealth_pp"),("AI合计","ai_total_pp"),
                ("AI合计较上年","yoy_change_ai_total_pp"),("非AI余项","non_ai_pp"),
                ("非AI较上年","yoy_change_non_ai_pp"),("GDP增长（%）","gdp_calendar_pct"),
                ("GDP较上年","yoy_change_gdp_calendar_pct"),
            )
            summary=summary_table("年度核算贡献及变化（百分点；2026含Q4即时估计）",columns,annual,
                                 tuple(k for _,k in columns if k.startswith("yoy_change_")))
            summary=q4_summary(tables,table=True)+summary
            h={(row["case"],row["quarter"],row["component"]):row for row in tables["跨季联接对照"]}
            def metric(case,quarter,item,key):
                return float(h[case,quarter,item][key])
            q1=metric("revised_R4","2027Q1","GDP","growth_saar_pct")
            q4=metric("revised_R4","2026Q4","GDP","growth_saar_pct")
            closed=metric("new_anchor_old_handoff","2027Q1","GDP","growth_saar_pct")
            trade=metric("revised_R4","2027Q1","net_exports","contribution_pp")-metric("revised_R4","2026Q4","net_exports","contribution_pp")
            summary=(f'<p class="analysis-block"><strong>2027Q1跨季联接</strong> 同一Q4起点，关闭联接为{closed:.3f}%，当前贸易50%联接为{q1:.3f}%。净出口解释了Q4至Q1反弹的{trade/(q1-q4):.1%}。</p>'+summary)
        intro=""
        if group=="补充情景":
            intro=('<p>模型对AI归因的股价重估收益作持续性调整，再按价格指数折为2017年价，得到用于测算后续消费的有效财富存量。'
                   '2021Q4的AI增量财富初始状态设为零，消费支持分六个季度逐步传导。</p>')
        if group in ("投资如何影响GDP","居民财富回撤"):
            summary=amount_tables(tables,group)
        if group=="压力测试与增长后果":
            summary=stress_table(pressure_note)+sensitivity_summary(tables)
        if group=="增长与水平":
            annual=[r for r in tables["AI条件年度图数据"] if "2027"<=r["year"]<="2029"]
            columns=(
                ("年份","year"),("B 基准增长（%）","B_growth"),("I 投资降速","I_difference"),
                ("W 股票回撤","W_difference"),("IW 联合冲击","IW_difference"),
            )
            summary=summary_table("额外AI冲击对全年增速的影响（相对B，百分点）",columns,annual,
                                 ("I_difference","W_difference","IW_difference"))
            iw=next(row for row in tables["AI条件年度原表"] if row["year"]=="2029" and row["scenario"]=="IW")
            summary+=(
                '<div class="analysis-block"><p>2029年IW的GDP增速较B'
                f'{float(iw["gdp_growth_diff_pp"]):+.3f}个百分点，同年GDP平均水平仍较B'
                f'{float(iw["gdp_level_diff_pct"]):+.3f}%。'
                f'2027-2029年累计实际产出差为{float(iw["cumulative_real_output_diff_bn"]):+.2f}十亿美元。'
                '前期水平下降改变了后续增速的比较基数。</p></div>'
            )
        cards=f'<div class="cards">{"".join(group_cards)}</div>'
        if group=="AI投资增速敏感性":
            sections.append(f'<section id="{section_id}"><h2>{group}</h2>{capex_section(tables,group_cards)}</section>')
        elif group=="涨跌幅与财富效应":
            history_readout,response_readout=r4_wealth_controls(tables)
            ai_card,us_card,all_card,response_card=group_cards
            amounts=us_wealth_controls(tables["美股财富与消费金额"])
            sections.append(f'<section id="{section_id}"><h2>{group}</h2>'
                            f'<div class="cards">{ai_card}{us_card}{amounts}{all_card}</div>{history_readout}'
                            f'<div class="cards">{response_card}{response_readout}</div></section>')
        elif group=="补充情景":
            sections.append(f'<section id="{section_id}"><details><summary>补充情景与财富分项</summary>{intro}{cards}</details></section>')
        else:
            sections.append(f'<section id="{section_id}"><h2>{group}</h2>{intro}{cards}{summary}</section>')
    notes="".join(f'<li><a href="#{p.id}">{p.id}</a> {escape(p.note)}</li>' for p,_,_ in pairs)
    source_notes="".join(f'<li><a href="{escape(url,quote=True)}">{escape(source)} {escape(date)}</a></li>'
                        for source,date,url in links if url.startswith("https://"))
    payload=json.dumps({"figures":[spec for _,_,spec in pairs],"quarterly":quarterly,"ai_downloads":ai_downloads,
                        "stress_grid":tables["AI联合压力网格"],
                        "wealth_history":tables["股票回报历史对照"],"wealth_response":tables["股票涨跌全年响应"],
                        "all_response_chart":alternate,"capex_annual":tables["CAPEX年度六档"],"us_wealth":tables["美股财富与消费金额"]},
                       ensure_ascii=False,separators=(",",":"),allow_nan=False).replace("<","\\u003c")
    target.write_text(
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{TITLE} · 图集</title><style>{CSS}</style></head><body>'
        f'<header><div><h1>{TITLE}</h1><nav aria-label="图集导航">{nav}<a href="#sources">资料与口径</a></nav>'
        '<div class="actions"><button id="layout" aria-pressed="false">单列显示</button>'
        '<button id="csv">下载季度数据 CSV</button><button id="ai-csv">下载AI数据 ZIP</button><button id="all">下载全部 PNG</button>'
        '<span id="status" role="status"></span></div></div></header>'
        f'<main>{key_outlook(tables)}{"".join(sections)}<section class="sources" id="sources"><h2>资料与口径</h2>'
        f'<p>资料截至2026-12-06（北京时间）。模型数据版 {escape(version)}。</p>'
        '<p>股市与财富四图的价格来源、季度权重及消费口径随 <a href="../data/AI_WEALTH_HISTORY_CHARTS.md">连续序列方法</a> 提供。'
        '标普行情来自 <a href="https://fred.stlouisfed.org/series/SP500">FRED SP500</a>。'
        'AI篮子采用拆股调整价格和季初市值权重。历史财富传导为研究估计。</p>'
        '<p>已公布时期为实线，当前季即时估计及未来预测为虚线。实线和虚线接续于最近可比实际值。'
        '支出柱在即时估计及预测段保留类别原色。边界及GDP虚线区分时点。预测区间的统计限制和条件情景口径见研究说明。主季度下载包含基准及广义情景，AI数据包另含年度和单项条件对照。</p>'
        f'<ul>{notes}</ul><h3>官方发布</h3><ul>{source_notes}</ul></section></main><footer></footer>'
        f'<script id="chart-data" type="application/json">{payload}</script>'
        f'<script>{GALLERY_JS.read_text(encoding="utf-8")}</script></body></html>',encoding="utf-8",
    )


def write_series_styles(panels,target):
    with target.open("w",encoding="utf-8",newline="") as stream:
        writer=csv.writer(stream,lineterminator="\n")
        writer.writerow(["chart_id","variant","series_key","series_label","hex","line_style","native_label_if_abbreviated"])
        for panel,_,spec in panels:
            variant="含海外" if panel.id=="G13d" else "AI8" if panel.id=="G13c" else "默认"
            id_html="G13c" if panel.id=="G13d" else panel.id
            timed=any(state in ("nowcast","forecast") for state in spec["states"])
            for i,curve in enumerate(spec["series"]):
                if curve["kind"]=="column":
                    style="柱"
                elif curve["kind"]=="point":
                    style="菱形" if curve["key"]=="NYNowcast" else "圆点"
                elif panel.id=="G13e":
                    style=("虚线带点","实线带点","点划线带点")[i]
                elif dash:=curve.get("dash"):
                    style={"dash":"虚线","dash_dot":"点划线","long_dash":"长虚线"}[dash]
                    if panel.mode=="response":
                        style+="带点"
                elif panel.mode=="response":
                    style="实线带点"
                elif timed:
                    style="历史实线，预测虚线"
                    if panel.id=="G15b":
                        style="HTML实线，Excel预测虚线（首季共用即时估计）"
                else:
                    style="实线"
                native_labels={
                    "G03":("AI投资净额估计","AI财富估计","非AI","GDP增速（%）"),
                    "G03b":("AI投资净额估计","AI财富估计","非AI","GDP增速（%）"),
                    "G13e":("名义财富差","2027消费增量","2028消费增量"),
                }
                native_label=native_labels[panel.id][i] if panel.id in native_labels else ""
                writer.writerow([id_html,variant,curve["key"],curve["label"],curve["color"],style,native_label])
            if spec["band"]:
                writer.writerow([id_html,variant,"interval",spec["band"]["label"],spec["band"]["color"],"同色18%不透明度",""])
            if panel.id=="G15a":
                writer.writerow([id_html,variant,"benchmark","基准AI投资增速",GRAY,"参考虚线",""])


def main(directory,out):
    prepare_capex_charts(directory)
    tables,links,_=load_inputs(directory)
    pressure_note=pressure_path_note(directory)
    panels=make_panels(tables,pressure_note)
    digest=sha256()
    for file in ("quarterly.csv","annual.csv","external.csv","quarterly_ai_bridge.csv","annual_ai_bridge.csv",
                 "ai_shock_quarterly.csv","ai_shock_annual.csv","ai_stress_annual.csv","ai_gdp_sensitivity.csv",
                 "ai_investment_mechanism_quarterly.csv","ai_investment_mechanism_annual.csv",
                 "ai_wealth_mechanism_quarterly.csv","ai_wealth_mechanism_annual.csv",
                 "ai_wealth_history_charts.csv","ai_wealth_history_basket_weights.csv","q4_growth_bridge.csv",
                 "wealth_history_comparison.csv","wealth_response_annual.csv","wealth_response_quarterly.csv",
                 "r4_nyfed_nowcast.csv"):
        digest.update((directory/file).read_bytes())
    version=digest.hexdigest()[:14]
    out.mkdir(parents=True,exist_ok=True)
    write_series_styles(panels,out/"chart_series_styles.csv")
    with xlsxwriter.Workbook(out/f"{TITLE}_测算底稿.xlsx",{"strings_to_urls":False,"strings_to_formulas":False}) as book:
        book.set_properties({"created": datetime(2026, 12, 5, 11, 57, 59)})
        fmt=styles(book)
        columns=data_sheets(book,tables,fmt,version)
        native_charts(book,panels,columns,fmt,version)
        check_sheet(book,panels,fmt)
        sources_sheet(book,panels,fmt,version,[{"file":path.name} for path in sorted(directory.glob("*.csv"))])
    csv_text=(directory/"quarterly.csv").read_text(encoding="utf-8-sig")
    ai_files=("quarterly_ai_bridge.csv","annual_ai_bridge.csv","ai_shock_quarterly.csv","ai_shock_annual.csv",
              "ai_stress_annual.csv","ai_gdp_sensitivity.csv","ai_investment_mechanism_quarterly.csv",
              "ai_investment_mechanism_annual.csv","ai_investment_shock_mechanism_quarterly.csv",
              "ai_wealth_mechanism_quarterly.csv","ai_wealth_mechanism_annual.csv","ai_wealth_basket_coverage.csv","ai_wealth_history_charts.csv",
              "ai_wealth_history_basket_weights.csv","wealth_history_comparison.csv","wealth_response_annual.csv","wealth_response_quarterly.csv")
    ai_files=(*ai_files, ANNUAL_CSV, QUARTER_CSV, US_WEALTH_ANNUAL, US_WEALTH_QUARTERLY)
    ai_downloads={name:(directory/name).read_text(encoding="utf-8-sig") for name in ai_files}
    write_gallery(panels,csv_text,ai_downloads,out/f"{TITLE}_图集.html",version,links,tables,pressure_note)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data",type=Path,default=ROOT/"data")
    parser.add_argument("--output",type=Path,default=REPORTS)
    args=parser.parse_args()
    main(args.data,args.output)
