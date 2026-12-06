"""PowerPoint time charts with explicit x coordinates and signed geometry.

Each contribution column is a native vertical scatter error stroke. Its midpoint
and half-length formulas preserve the original signed stacking arithmetic.
Historical and forecast paths reference only the observations that they show.
"""
from types import MethodType

from xlsxwriter.utility import xl_rowcol_to_cell, xl_col_to_name

import chart_delivery as base

IDS = {
    "G03b","G03","G02","G09a","G09d","G07a","G07b","G13a","G13b",
    "G07c","P08R_ANNUAL_CHANGE","G08b","G09c","G08e","P12R_CUMULATIVE_LOSS","G15b",
}
DUAL = {"G13a","G13b"}
INK = "003296"
AXIS = "5B9BD5"
FONT = {"name":"Microsoft YaHei","size":12,"color":INK}


def time_value(label, as_q4=False):
    year = int(label[:4])
    if "Q" not in label:
        return year
    return year + (int(label[-1])-(4 if as_q4 else 1))/4


def create(book, pair, columns, fmt, version):
    panel, sources, spec = pair
    cid = panel.id
    worksheet = base.sheet(book,cid)
    labels = spec["labels"]
    n = len(labels)
    data = spec["series"]
    annual = "Q" not in labels[0]
    dual = cid in DUAL
    q4_ticks = n<=13 and not annual and labels[0].endswith("Q4")
    x = [time_value(label,q4_ticks) for label in labels]
    low, high, step, digits = base.native_scale(spec)
    if dual:
        (low,high,step,digits),(low2,high2,step2,digits2) = base.aligned_dual_scales(spec)
    chart = book.add_chart({"type":"scatter","subtype":"straight"})
    chart.show_blanks_as("gap")
    chart.set_chartarea({"border":{"none":True},"fill":{"color":"white"}})
    worksheet.write_row(0,0,["时期",*[s["label"] for s in data],"横轴坐标"],fmt["head"])
    worksheet.set_column(0,len(data)+2,15)
    worksheet.write_column(1,0,labels,fmt["text"])
    worksheet.write_column(1,len(data)+1,x,fmt["num"])
    worksheet.freeze_panes(1,1)
    for j, series in enumerate(data,1):
        for i, ((original,_), value) in enumerate(zip(sources,series["values"]),1):
            ref = base.cell(panel.table,original,columns[panel.table][series["key"]])
            base.formula(worksheet,i,j,ref if value is not None else "NA()",value,fmt["num"])
    column = len(data)+3
    hidden = []
    colors = {"dash":"dash","dash_dot":"dash_dot","long_dash":"long_dash"}

    def vector(label, numbers, calculations=None):
        nonlocal column
        col = column
        column += 1
        worksheet.write(0,col,label,fmt["head"])
        for row, value in enumerate(numbers,1):
            if calculations is not None:
                base.formula(worksheet,row,col,calculations[row-1],value,fmt["num"])
            else:
                worksheet.write_number(row,col,value,fmt["num"])
        return col

    def references(xs, ys, xcol, ycol, first=1):
        return {
            "categories":[cid,first,xcol,first+len(xs)-1,xcol],"categories_data":xs,
            "values":[cid,first,ycol,first+len(ys)-1,ycol],"values_data":ys,
        }

    def strokes(name,color,xs,lo,hi,lo_formulas,hi_formulas,width,opacity=0):
        xcol = vector(name+"横坐标",xs)
        centers = [(a+b)/2 for a,b in zip(lo,hi)]
        lengths = [abs(b-a)/2 for a,b in zip(lo,hi)]
        mid = vector(name+"中点",centers,
                     [f"(({a})+({b}))/2" for a,b in zip(lo_formulas,hi_formulas)])
        extent = vector(name+"半长",lengths,
                        [f"ABS(({b})-({a}))/2" for a,b in zip(lo_formulas,hi_formulas)])
        ecol = xl_col_to_name(extent)
        ref = f"='{cid}'!${ecol}$2:${ecol}${len(xs)+1}"
        stroke = "D1DAEC" if opacity else color
        chart.add_series({**references(xs,centers,xcol,mid),"name":name,
            "line":{"none":True},"marker":{"type":"square","size":2,
                "fill":{"color":stroke},"border":{"none":True}},
            "y_error_bars":{"type":"custom","plus_values":ref,"minus_values":ref,
                           "plus_data":lengths,"minus_data":lengths,"end_style":0,
                           "line":{"color":stroke,"width":width}}})

    stack_cols = []
    order = sorted(enumerate(data,1),key=lambda pair:pair[1]["kind"]!="column")
    for j, series in order:
        name,color = series["label"],series["color"]
        values = series["values"]
        if series["kind"]=="column":
            starts, ends, start_formula, end_formula = [],[],[],[]
            factor = (high-low)/(high2-low2) if dual else 1
            for i,v in enumerate(values,1):
                assert v is not None
                previous = [data[k-1]["values"][i-1] for k in stack_cols]
                start = sum(w for w in previous if (w < 0)==(v < 0))
                current = xl_rowcol_to_cell(i,j)
                prior = [xl_rowcol_to_cell(i,k) for k in stack_cols]
                same_sign = "+".join(f"IF(SIGN({p})=SIGN({current}),{p},0)" for p in prior) or "0"
                starts.append(start*factor)
                ends.append((start+v)*factor)
                start_formula.append(f"({same_sign})*{factor:.17g}")
                end_formula.append(f"({same_sign}+{current})*{factor:.17g}")
            strokes(name if not dual else "GDP贡献（右轴，百分点）",color,x,
                    starts,ends,start_formula,end_formula,8 if annual else 5.4)
            stack_cols.append(j)
            continue
        if dual:
            name="股价（左轴，%）"
        elif panel.unit=="百分点/%":
            name+="（%）"
        # Sparse ranges are split into contiguous, non-missing series. The
        # last actual point is repeated at the start of the forecast segment.
        runs = []
        for i,v in enumerate(values):
            if v is None:
                continue
            forecast = spec["states"][i] in ("forecast","nowcast")
            if not runs or i!=runs[-1][1][-1]+1 or forecast!=runs[-1][0]:
                overlap = [i-1] if runs and i==runs[-1][1][-1]+1 else []
                runs.append((forecast,overlap+[i]))
            else:
                runs[-1][1].append(i)
        for k,(forecast,indices) in enumerate(runs):
            xs, ys = [x[i] for i in indices],[values[i] for i in indices]
            style = {"color":color,"width":2 if color==INK else 1.65}
            if dash := colors.get(series.get("dash")) or ("dash" if forecast else None):
                style["dash_type"] = dash
            if k:
                hidden.append(len(chart.series))
            chart.add_series({**references(xs,ys,len(data)+1,j,first=indices[0]+1),
                "name":name,"line":style,"marker":{"type":"none"},"smooth":False})

    # Boundary is a genuine two-point coordinate series. This avoids borrowing
    # error bars or manufacturing missing observations for a vertical rule.
    bounds = ["2027"] if annual and labels[-1]>="2027" else ["2027Q1"]
    if not annual and "2026Q4" in labels and x[0]!=time_value("2026Q4",q4_ticks):
        bounds.insert(0,"2026Q4")
    for label in bounds:
        if label not in labels:
            continue
        value = time_value(label,q4_ticks)
        xs,ys = [value,value],[low,high]
        cx,cy = vector(label+"分界日期",xs),vector(label+"分界纵坐标",ys)
        hidden.append(len(chart.series))
        chart.add_series({**references(xs,ys,cx,cy),"name":label,
            "line":{"color":AXIS,"width":.75,"dash_type":"dash"},"marker":{"type":"none"}})

    def range_format(digits,suffix):
        return "0"+("."+"0"*digits if digits else "")+f'"{suffix}"'
    axis={"major_gridlines":{"visible":False},"minor_tick_mark":"none","major_tick_mark":"outside",
          "line":{"color":AXIS,"width":.75},"num_font":FONT,"label_position":"low"}
    padding = (.48 if annual else .12) if stack_cols or spec["band"] else 0
    label_axis={**axis,"min":x[0]-padding,"max":x[-1]+padding,
                "major_unit":2 if n>22 else 1,
                "num_format":'0"Q4"' if q4_ticks else "0",
                "num_format_linked":False,"crossing":"min"}
    if annual:
        label_axis["label_position"] = "none"
    chart.set_x_axis(label_axis)
    primary_suffix = "pp" if panel.unit in (base.UA,"百分点/%") else "%" if "%" in panel.unit else ""
    chart.set_y_axis({**axis,"min":low,"max":high,"major_unit":step,
                      "num_format":range_format(digits,primary_suffix),"num_format_linked":False,
                      "crossing":low})
    titles = {
        "G07a":"美国AI投资（十亿美元，季调折年）",
        "G09d":"投资与进口减少（实际十亿美元，折年）",
        "G09c":"财富回撤后减少额（实际十亿美元，折年）",
    }
    title = titles.get(cid,spec["title"])
    chart.set_title({"name":title,"name_font":{**FONT,"size":16,"bold":False}})
    chart.set_legend({"position":"top","font":FONT,"delete_series":hidden,
                      "layout":{"x":.035,"y":.14,"width":.93,"height":.22}})
    top = .40 if len(data)>4 else .34
    chart.set_plotarea({"border":{"none":True},"layout":{
        "x":.13,"y":top,"width":.73 if dual else .83,"height":.86-top}})
    width,height=4320000/9525,2880000/9525
    chart.set_size({"width":width,"height":height})
    position = worksheet._position_object_emus

    def exact(self,col,row,xoff,yoff,_w,_h,anchor):
        return position(col,row,xoff,yoff,width,height,anchor)

    worksheet._position_object_emus = MethodType(exact,worksheet)
    worksheet.insert_chart(2,column+2,chart,{"description":f"{cid} {version}"})
