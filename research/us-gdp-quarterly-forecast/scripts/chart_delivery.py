"""Generate the native chart workbook and the offline SVG forecast gallery."""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from hashlib import sha256
from html import escape
import json
from math import isfinite
from pathlib import Path
from types import MethodType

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
GRAY = "#64788B"
PINK = "#FAD5D5"
AXIS = "#5B9BD5"
FONT = "Microsoft YaHei"
UA = "个百分点"
UP = "%"
GALLERY_JS = Path(__file__).with_name("gallery.js")


@dataclass(frozen=True)
class Curve:
    label: str
    color: str
    key: str
    kind: str = "line"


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
        band = {"label":name,"low":lo,"high":hi,"color":"#DBEDF8"}
    step = 8 if panel.period=="quarter" and len(labels)>25 else 4 if panel.period=="quarter" and len(labels)>10 else (
        3 if len(labels)>14 else 2 if len(labels)>10 else 1
    )
    return {
        "id":panel.id,"group":panel.group,"title":panel.title,"unit":panel.unit,
        "labels":labels,"states":states,"series":series,"band":band,"mode":panel.mode,"zoom":panel.zoom,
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
        ws.write_row(1,0,fields,fmt["head"])
        ws.freeze_panes(2,2)
        for i,row in enumerate(rows,2):
            for j,key in enumerate(fields):
                raw=row.get(key)
                numeric=num(raw)
                if numeric is not None:
                    ws.write_number(i,j,numeric,fmt["num"])
                elif raw in ("","NA","NaN","#N/A",None):
                    formula(ws,i,j,"NA()",None,fmt["num"])
                else:
                    ws.write_string(i,j,raw,fmt["text"])
        ws.autofilter(1,0,len(rows)+1,len(fields)-1)
    return columns


def native_units(chart,label):
    def emit(self,_units,_visible):
        self._xml_start_tag("c:dispUnits")
        self._xml_empty_tag("c:custUnit",[("val",1)])
        self._xml_start_tag("c:dispUnitsLbl")
        self._xml_start_tag("c:layout")
        self._xml_start_tag("c:manualLayout")
        for key,val in (("xMode","edge"),("yMode","edge"),("x",.014),("y",.19)):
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
        self._xml_start_tag("a:rPr",[("lang","zh-CN"),("sz",800)])
        self._xml_start_tag("a:solidFill")
        self._xml_empty_tag("a:srgbClr",[("val",BLUE[1:])])
        self._xml_end_tag("a:solidFill")
        self._xml_empty_tag("a:latin",[("typeface","Arial")])
        self._xml_empty_tag("a:ea",[("typeface",FONT)])
        self._xml_end_tag("a:rPr")
        self._xml_data_element("a:t",label)
        for tag in ("a:r","a:p","c:rich","c:tx","c:dispUnitsLbl","c:dispUnits"):
            self._xml_end_tag(tag)
    chart._write_disp_units=MethodType(emit,chart)


def native_charts(book,pairs,columns,fmt,version):
    font={"name":FONT,"size":8,"color":BLUE,"rotation":0}
    axis={"color":AXIS,"width":.75}
    width,height=4320000/9525,2880000/9525
    for config,sources,spec in pairs:
        ws=sheet(book,spec["id"])
        series=spec["series"]
        n=len(spec["labels"])
        count=len(series)
        labels=spec["labels"]
        sparse=[label if i in spec["ticks"] else "" for i,label in enumerate(labels)]
        chart_col=count+4
        aux_start=chart_col+9
        state_col=count+2
        ws.set_row(0,34)
        ws.set_row(1,24)
        ws.set_column(0,0,13)
        ws.set_column(1,count+1,14)
        ws.set_column(state_col,state_col,14)
        ws.freeze_panes(1,1)
        ws.write_row(0,0,["时期",*[c["label"] for c in series],"横轴刻度","状态"],fmt["head"])
        ws.write_column(1,0,labels,fmt["text"])
        ws.write_column(1,count+1,sparse,fmt["text"])
        states={"actual":"已公布","nowcast":"即时估计","forecast":"预测"}
        ws.write_column(1,state_col,[states[state] for state in spec["states"]],fmt["text"])
        ws.merge_range(0,chart_col,0,chart_col+7,
                       f"{spec['id']} · 模型数据版 {version} · 绘图数据与本页联动",fmt["notice"])
        ws.merge_range(1,chart_col,1,chart_col+7,
                       "预测分界处用虚线及横轴统计状态标识。",fmt["notice"])
        for j,curve in enumerate(series,1):
            for i,((rownum,_row),val) in enumerate(zip(sources,curve["values"]),1):
                expr=cell(config.table,rownum,columns[config.table][curve["key"]]) if val is not None else "NA()"
                formula(ws,i,j,expr,val,fmt["num"])

        stack=config.mode=="stack"
        band=config.band is not None
        mode={"type":"column","subtype":"stacked"} if stack else {"type":"area","subtype":"stacked"} if band else {"type":"line"}
        chart=book.add_chart(mode)
        main_line=book.add_chart({"type":"line"}) if stack or band else chart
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
                    formula(ws,i,col,"NA()",None,fmt["num"])
                elif referenced_col is not None and (mask is None or mask[i-1]):
                    formula(ws,i,col,xl_rowcol_to_cell(i,referenced_col),v,fmt["num"])
                else:
                    ws.write_number(i,col,v,fmt["num"])
            return col

        if band:
            lower,upper,interval_label=config.band
            boundcols=[]
            for key,bounds in ((lower,spec["band"]["low"]),(upper,spec["band"]["high"])):
                col=auxiliary(key,[None]*n)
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
                    formula(ws,i,col,expr if v is not None else "NA()",v,fmt["num"])
            for a,(tag,col,cached) in enumerate(vectors):
                opt=options(col,col,cached)
                opt["name_data"]=[tag]
                opt.update({"line":{"none":True},"fill":{"none":True} if a<2 else {"color":spec["band"]["color"]}})
                chart.add_series(opt)
                if a!=2:
                    legend_hidden.append(a)

        forecast_start=next((i for i,v in enumerate(spec["states"]) if v!="actual"),None)
        for j,c in enumerate(series,1):
            opt=options(j,j,c["values"])
            opt["name_data"]=[c["label"]]
            if c["kind"]=="column":
                points=[{} if state=="actual" else {"fill":{"color":c["color"],"transparency":38},"border":{"none":True}}
                        for state in spec["states"]]
                chart.add_series({**opt,"fill":{"color":c["color"]},"border":{"none":True},"points":points,"gap":45,"overlap":100})
                continue
            if c["kind"]=="point":
                attributes={"line":{"none":True},
                    "marker":{"type":"circle","size":4,"fill":{"color":c["color"]},"border":{"none":True}}}
                if c["key"]=="base_turn":
                    attributes["data_labels"]={
                        "value":True,"position":"above","font":font,
                        "custom":[{"value":f"{label} {v:.1f}"} if v is not None else {"delete":True}
                                  for label,v in zip(labels,c["values"])],
                    }
                main_line.add_series({**opt,**attributes})
                continue
            if forecast_start is None or forecast_start==0:
                main_line.add_series({**opt,"line":{"color":c["color"],"width":1.55,
                    "dash_type":"dash" if forecast_start==0 else "solid"},"marker":{"type":"none"}})
                continue
            current_series=len(chart.series)+len(main_line.series) if main_line is not chart else len(chart.series)
            for k in range(2):
                mask=[idx<forecast_start if k==0 else idx>=forecast_start-1 for idx in range(n)]
                values=[v if m else None for v,m in zip(c["values"],mask)]
                col=auxiliary(f"{c['label']} {'已公布' if k==0 else '即时及预测'}",values,j,mask)
                info=options(j,col,values)
                info["name_data"]=[c["label"]]
                main_line.add_series({**info,"line":{"color":c["color"],"width":1.55,
                    "dash_type":"solid" if k==0 else "dash"},"marker":{"type":"none"}})
            legend_hidden.append(current_series+1)
        if config.id=="G01" and forecast_start is not None and forecast_start>0:
            extent=[0.0]
            extent.extend(v for c in series for v in c["values"] if v is not None)
            if band:
                extent.extend(v for end in ("low","high") for v in spec["band"][end] if v is not None)
            minimum, maximum=min(extent),max(extent)
            middle=(maximum+minimum)/2
            half=(maximum-minimum)/2
            values=[middle if i==forecast_start else None for i in range(n)]
            offsets=[half if i==forecast_start else 0 for i in range(n)]
            mark=auxiliary("预测起点",values)
            off=auxiliary("分界线误差棒长度",offsets)
            side={"type":"custom","end_style":0,"plus_values":[spec["id"],1,off,n,off],
                  "minus_values":[spec["id"],1,off,n,off],"plus_data":offsets,"minus_data":offsets,
                  "line":{"color":AXIS,"width":1,"dash_type":"dash"}}
            bounds=options(mark,mark,values)
            bounds["name_data"]=["预测起点"]
            legend_hidden.append(len(chart.series)+len(main_line.series))
            main_line.add_series({**bounds,"line":{"none":True},"marker":{"type":"none"},"y_error_bars":side})
        if main_line is not chart:
            chart.combine(main_line)
        chart.show_blanks_as("gap")
        chart.show_na_as_empty_cell()
        chart.set_chartarea({"border":{"none":True},"fill":{"color":"white"}})
        chart.set_plotarea({"border":{"none":True},"fill":{"color":"white"},
                           "layout":{"x":.145,"y":.245,"width":.822,"height":.677}})
        chart.set_title({"name":spec["title"],"name_font":{"name":FONT,"size":9.6,"color":BLUE,"bold":False}})
        chart.set_legend({"position":"top","font":font,"delete_series":legend_hidden})
        chart.set_x_axis({
            "text_axis":True,"position_axis":"between" if stack else "on_tick","label_position":"low",
            "interval_unit":1,"interval_tick":spec["step"],"major_tick_mark":"outside",
            "major_gridlines":{"visible":False},"num_font":font,"line":axis,"crossing":"min",
        })
        chart.set_y_axis({
            "crossing":0 if stack else "min","major_tick_mark":"outside",
            "major_gridlines":{"visible":False},"num_font":font,"line":axis,
        })
        chart.set_size({"width":width,"height":height})
        position=ws._position_object_emus
        def exact_position(self,col,row,x,y,_w,_h,anchor,saved=position):
            return saved(col,row,x,y,width,height,anchor)
        ws._position_object_emus=MethodType(exact_position,ws)
        native_units(chart,spec["unit"])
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


def load_inputs(directory):
    quarterly=read_csv(directory/"quarterly.csv")
    annual=read_csv(directory/"annual.csv")
    external=read_csv(directory/"external.csv")
    baseline=sorted((row for row in quarterly if row["scenario"]=="base"),key=lambda row:row["quarter"])
    base_annual=sorted((row for row in annual if row["scenario"]=="base"),key=lambda row:row["year"])
    core={row["quarter"]:row for row in baseline}
    comparators={(r["institution"],r["period"],r["metric"]):r["value"] for r in external}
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
            for institution in ("SPF","CBO","GDPNow")}}
        for r in baseline if "2026Q3" <= r["quarter"] <= "2029Q4"
    ]
    def comparison_annual(metric,author,institutions):
        return [
            {"year":r["year"],"status":r["status"],"author":r[author],
             **{inst:comparators.get((inst,r["year"],metric),"") for inst in institutions}}
            for r in base_annual if "2026"<=r["year"]<="2029"
        ]
    tables={
        "季度基准":baseline,
        "年度基准":base_annual,
        "季度情景":scenario_table,
        "所有季度情景":quarterly,
        "所有年度情景":annual,
        "专业预测原表":external,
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
    }
    for file,tab in snapshot_sheets.items():
        if (directory/file).exists():
            tables[tab]=read_csv(directory/file)
    source_links=list(dict.fromkeys((r["institution"],r["vintage_date"],r["source_url"]) for r in external if r.get("source_url")))
    return tables,source_links,core


def make_panels(tables):
    growth=Curve("GDP增速",BLUE,"gdp_qoq_saar_pct")
    def c(key,name,color):
        return Curve(name,color,key,"column")
    def l(key,name,color):
        return Curve(name,color,key)
    panels=[
        Panel("G01","季度预测","美国实际GDP季度增长",UP,"季度基准","quarter",(growth,),
              "实际GDP环比折年率。最后公布季度至当前季以分界区分。阴影为按回测误差估计的80%预测区间，条件情景另图。",
              band=("stat80_lower_pct","stat80_upper_pct","80%预测区间"),zoom=True),
        Panel("G02","贡献分解","支出法季度增长贡献","百分点/%","季度基准","quarter",(
            c("pce_pp","消费",RED),c("fixed_pp","固定投资",CYAN),c("inventory_pp","库存",PALE),
            c("government_pp","政府",DARK),c("net_exports_pp","净出口",GRAY),
            c("chain_residual_pp","链式余差",PINK),growth,
        ),"柱为百分点，GDP线为环比折年%。正负项分别从零累计，各项代数和等于GDP。链式余差单列。",mode="stack"),
        Panel("G03","贡献分解","AI与非AI的季度增长贡献","百分点/%","季度基准","quarter",(
            c("ai_direct_pp","AI投资净额",RED),c("ai_wealth_pp","AI财富估计",CYAN),
            c("non_ai_pp","非AI余项",PALE),growth,
        ),"直接投资扣除对应进口，财富贡献为模型估计。非AI为核算余项。三项柱的代数和等于GDP。",mode="stack"),
        Panel("G04","季度预测","基准及条件情景增长路径",UP,"季度情景","quarter",(
            l("base_pct","基准",BLUE),l("up_pct","需求与AI偏强",CYAN),l("down_pct","AI与财富偏弱",RED),
            Curve("基准拐点",BLUE,"base_turn","point"),
        ),"条件情景为需求、AI投资、股价、信贷等联合假设。圆点标2027-2028年基准预测高点及其后低点。"),
        Panel("G05a","预测对照","季度增长的专业预测对照",UP,"季度预测对照","quarter",(
            l("author","本研究",BLUE),l("SPF","SPF",RED),l("CBO","CBO",CYAN),Curve("GDPNow",DARK,"GDPNow","point"),
        ),"同口径为季调环比折年增长。SPF 2026-11-16，GDPNow 2026-12-01，CBO 2026-02-11。缺失保持空缺。"),
        Panel("G05b","预测对照","日历年增长的专业预测对照",UP,"日历年预测对照","year",(
            l("author","本研究",BLUE),l("SPF","SPF",RED),l("CBO","CBO",CYAN),l("IMF","IMF",DARK),l("OECD","OECD",GRAY),
        ),"同口径为全年平均实际GDP增长。SPF、CBO、IMF和OECD的发布时间见原表。"),
        Panel("G05c","预测对照","年末同比的专业预测对照",UP,"年末同比预测对照","year",(
            l("author","本研究",BLUE),l("SEP","SEP",RED),l("CBO","CBO",CYAN),
        ),"同口径为Q4/Q4。SEP为2026-09-16发布。CBO由2026-02-11版季度实际GDP水平计算。"),
        Panel("G06a","同比和全年","美国实际GDP季度同比",UP,"季度基准","quarter",(
            l("gdp_yoy_pct","季度同比",BLUE),
        ),"同一实际GDP水平的季度同比。当前季估计和未来预测用虚线。"),
        Panel("G06b","同比和全年","美国实际GDP年度增长",UP,"年度基准","year",(
            l("gdp_calendar_pct","日历年",BLUE),l("gdp_q4q4_pct","Q4/Q4",RED),
        ),"日历年使用四季平均。Q4/Q4只比较第四季度。历史从2010年开始。"),
    ]
    pairs=[]
    for panel in panels:
        rows=list(enumerate(tables[panel.table],2))
        if panel.table=="季度基准":
            rows=[(i,row) for i,row in rows if "2022Q1" <= row["quarter"] <= "2029Q4"]
        elif panel.table=="年度基准":
            rows=[(i,row) for i,row in rows if "2010"<=row["year"]<="2029"]
        pairs.append((panel,rows,build_panel(panel,[row for _,row in rows])))
    return pairs


def check_sheet(book,pairs,fmt):
    ws=sheet(book,"组合核算")
    ws.set_row(0,30)
    ws.set_column("A:B",14)
    ws.set_column("C:E",24)
    ws.write_row(0,0,["图号","季度","柱合计","GDP折线","差额"],fmt["head"])
    row=1
    for panel,src,spec in pairs:
        if spec["mode"]!="stack":
            continue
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
svg[data-report-chart] text{fill:#003296;font-size:14.11px;font-weight:400}
svg[data-report-chart] [data-chart-role=title]{font-size:16.93px;font-weight:400}
svg[data-report-chart] [data-chart-role=axis],svg[data-report-chart] [data-chart-role=tick]{stroke:#5B9BD5;stroke-width:1.32;fill:none}
button{font:inherit;font-size:13px;color:#003296;background:#fff;border:1px solid #abc0d6;border-radius:4px;padding:6px 10px;cursor:pointer}
button:focus-visible,a:focus-visible{outline:2px solid #003296;outline-offset:2px}
[role=status]{color:#003296;font-size:13px}
.sources{padding:0 14px 17px;background:#fff;border:1px solid #dbe3ed;border-radius:5px;margin-top:20px}
.sources p,.sources li{font-size:14px;line-height:1.6}
.sources li{margin-bottom:5px}
footer{height:25px}
@media(max-width:800px){.cards{grid-template-columns:1fr}main,header>div{padding:0 9px}}
"""


def write_gallery(pairs,quarterly,target,version,links):
    groups=("季度预测","贡献分解","预测对照","同比和全年")
    nav="".join(f'<a href="#group-{i}">{group}</a>' for i,group in enumerate(groups))
    sections=[]
    for i,group in enumerate(groups):
        group_cards=[]
        for p,src,spec in pairs:
            if p.group!=group:
                continue
            focus='<button data-focus aria-pressed="false">聚焦 2026-2029</button>' if p.zoom else ""
            group_cards.append(f'<article id="{p.id}"><figure></figure><div class="actions">{focus}'
                '<button data-download>下载 PNG</button><button data-copy>复制图片</button>'
                '<span role="status"></span></div></article>')
        sections.append(f'<section id="group-{i}"><h2>{group}</h2><div class="cards">{"".join(group_cards)}</div></section>')
    notes="".join(f'<li><a href="#{p.id}">{p.id}</a> {escape(p.note)}</li>' for p,_,_ in pairs)
    source_notes="".join(f'<li><a href="{escape(url,quote=True)}">{escape(source)} {escape(date)}</a></li>'
                        for source,date,url in links if url.startswith("https://"))
    payload=json.dumps({"figures":[spec for _,_,spec in pairs],"quarterly":quarterly},
                       ensure_ascii=False,separators=(",",":"),allow_nan=False).replace("<","\\u003c")
    target.write_text(
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{TITLE} · 图集</title><style>{CSS}</style></head><body>'
        f'<header><div><h1>{TITLE}</h1><nav aria-label="图集导航">{nav}<a href="#sources">资料与口径</a></nav>'
        '<div class="actions"><button id="layout" aria-pressed="false">单列显示</button>'
        '<button id="csv">下载季度数据 CSV</button><button id="all">下载全部 PNG</button>'
        '<span id="status" role="status"></span></div></div></header>'
        f'<main>{"".join(sections)}<section class="sources" id="sources"><h2>资料与口径</h2>'
        f'<p>资料截至2026-12-05（北京时间）。模型数据版 {escape(version)}。</p>'
        '<p>已公布时期为实线，当前季即时估计及未来预测为虚线。实线和虚线接续于最近可比实际值。'
        '浅色柱表示即时估计与预测。预测范围和条件情景的口径见研究说明。季度数据下载包含所有季度及情景。</p>'
        f'<ul>{notes}</ul><h3>官方发布</h3><ul>{source_notes}</ul></section></main><footer></footer>'
        f'<script id="chart-data" type="application/json">{payload}</script>'
        f'<script>{GALLERY_JS.read_text(encoding="utf-8")}</script></body></html>',encoding="utf-8",
    )


def main(directory,out):
    tables,links,_=load_inputs(directory)
    panels=make_panels(tables)
    digest=sha256()
    for file in ("quarterly.csv","annual.csv","external.csv"):
        digest.update((directory/file).read_bytes())
    version=digest.hexdigest()[:14]
    out.mkdir(parents=True,exist_ok=True)
    with xlsxwriter.Workbook(out/f"{TITLE}_测算底稿.xlsx",{"strings_to_urls":False,"strings_to_formulas":False}) as book:
        from datetime import datetime
        book.set_properties({"created": datetime(2026, 12, 5, 11, 57, 59)})
        fmt=styles(book)
        columns=data_sheets(book,tables,fmt,version)
        native_charts(book,panels,columns,fmt,version)
        check_sheet(book,panels,fmt)
        sources_sheet(book,panels,fmt,version,[{"file":path.name} for path in sorted(directory.glob("*.csv"))])
    csv_text=(directory/"quarterly.csv").read_text(encoding="utf-8-sig")
    write_gallery(panels,csv_text,out/f"{TITLE}_图集.html",version,links)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data",type=Path,default=ROOT/"data")
    parser.add_argument("--output",type=Path,default=REPORTS)
    args=parser.parse_args()
    main(args.data,args.output)
