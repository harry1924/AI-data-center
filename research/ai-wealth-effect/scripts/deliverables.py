"""Build the editable workbook and offline gallery from the checked study CSVs."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from html import escape
import json
from pathlib import Path
from types import MethodType

import xlsxwriter
from xlsxwriter.utility import xl_rowcol_to_cell

ROOT = Path(__file__).resolve().parents[1]
BASE_TITLE = "AI股票财富效应"
BLUE = "#003296"
RED = "#E65F5F"
CYAN = "#0085BC"
DARK = "#752133"
PALE = "#9ACADF"
GRAY = "#586779"
AXIS = "#5B9BD5"
FONT = "Microsoft YaHei"
SOURCE = "来源、参数及校验"
ASSET = Path(__file__).parent / "gallery.js"
QUARTER = "季度结果"
ANNUAL = "年度结果"
BRIDGE = "旧新桥接"
PARAMETERS = "交互参数"
DEFAULT_DATA = ROOT / "data"
DEFAULT_OUTPUT = ROOT / "reports"
QUARTER_KEYS = {
    "date": "季度日期", "quarter": "季度", "status": "统计状态",
    "gdp_saar_bn": "实际GDP（十亿美元·折年）", "pce_price": "PCE价格指数",
    "gdp_growth_saar_pct": "GDP环比折年增速（%）", "gain_all_bn": "全口径股票重估（十亿美元）",
    "gain_eligible_bn": "覆盖范围内股票重估（十亿美元）", "gain_ai_bottom_bn": "AI自下而上归因（十亿美元）",
    "gain_ai_top_bn": "AI自上而下归因（十亿美元）", "gain_ai_bn": "AI中心归因（十亿美元）",
    "stock_ai_real_bn": "AI累计实际财富（十亿美元）", "pce_ai_saar_bn": "AI消费支持（十亿美元·折年）",
    "pce_all_saar_bn": "全部股票消费支持（十亿美元·折年）", "domestic_ai_saar_bn": "AI国内增加值支持（十亿美元·折年）",
    "gdp_level_ai_pct": "AI的GDP水平支持（%）", "gdp_qoq_ai_pp": "AI环比折年增长贡献（百分点）",
    "gdp_yoy_ai_pp": "AI同比增长贡献（百分点）", "gdp_qoq_ai_exact_pp": "AI环比折年反事实增长差（百分点）",
    "gdp_qoq_all_pp": "全部股票环比折年增长贡献（百分点）",
    "gdp_qoq_ai_low_pp": "AI低端增长贡献（百分点）", "gdp_qoq_ai_high_pp": "AI高端增长贡献（百分点）",
    "ai_direct_pp": "AI直接投资增长贡献（百分点）", "non_ai_residual_pp": "非AI核算余项（百分点）",
    "prior_ai_qoq_pp": "旧版AI财富贡献（百分点）",
}
ANNUAL_KEYS = {
    "year": "年份", "status": "统计状态", "gdp_growth_pct": "实际GDP年度增速（%）",
    "pce_ai_saar_bn": "AI消费支持（十亿美元）", "domestic_ai_saar_bn": "AI国内增加值支持（十亿美元）",
    "gdp_level_ai_pct": "AI的GDP水平支持（%）", "growth_ai_pp": "AI年度增长贡献（百分点）",
    "growth_ai_exact_pp": "AI年度反事实增长差（百分点）",
    "growth_all_pp": "全部股票年度增长贡献（百分点）", "growth_ai_low_pp": "AI低端增长贡献（百分点）",
    "growth_ai_high_pp": "AI高端增长贡献（百分点）", "ai_direct_pp": "AI直接投资增长贡献（百分点）",
    "non_ai_residual_pp": "非AI核算余项（百分点）",
}
BRIDGE_KEYS = {
    "step": "桥接步骤", "q3_pp": "2026Q3环比折年增长贡献（百分点）",
    "annual_pp": "2026全年增长贡献（百分点）", "q3_level_pct": "2026Q3 GDP水平支持（%）",
}
HEADER_MAP = {QUARTER: QUARTER_KEYS, ANNUAL: ANNUAL_KEYS, BRIDGE: BRIDGE_KEYS}


def number(value):
    if value in (None, "", "NA", "NaN", "#N/A", "."):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def records(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


@dataclass(frozen=True)
class Series:
    key: str
    label: str
    color: str
    kind: str = "line"


@dataclass(frozen=True)
class Figure:
    id: str
    group: str
    title: str
    unit: str
    table: str
    period: str
    series: tuple[Series, ...]
    note: str
    stacked: bool = False


def specifications(annual):
    figures = [
        Figure("W01", "财富与归因", "股票估值增减", "十亿美元", QUARTER, "quarter", (
            Series("gain_all_bn", "全口径", GRAY),
            Series("gain_eligible_bn", "合格股票", BLUE),
            Series("gain_ai_bn", "AI归因", RED),
        ), "名义季度重估收益，排除净买入。合格股票覆盖见来源和论文附录。"),
        Figure("W02", "财富与归因", "AI归因如何交叉验证", "十亿美元", QUARTER, "quarter", (
            Series("gain_ai_bottom_bn", "由下而上", BLUE),
            Series("gain_ai_top_bn", "由上而下", CYAN),
            Series("gain_ai_bn", "中心", RED),
        ), "两种归因口径及其中心综合序列，均为研究者估计。"),
        Figure("W03", "消费与GDP", "股票财富支撑实际消费", "十亿美元", QUARTER, "quarter", (
            Series("pce_all_saar_bn", "全部股票", BLUE),
            Series("pce_ai_saar_bn", "AI归因", RED),
        ), "按实际消费季调折年金额展示。季度流量等于折年额除以4。"),
        Figure("W04", "消费与GDP", "AI财富的GDP水平支持", "%", QUARTER, "quarter", (
            Series("gdp_level_ai_pct", "占实际GDP", BLUE),
        ), "AI财富消费传导所形成的国内增加值占同季度实际GDP。"),
        Figure("W05", "消费与GDP", "AI财富的季度增长贡献", "百分点", QUARTER, "quarter", (
            Series("gdp_qoq_ai_pp", "环比折年", BLUE),
            Series("gdp_yoy_ai_pp", "同期同比", RED),
        ), "两线分别按照环比折年和同比GDP增长定义计算，单位均为百分点。"),
        Figure("W06", "消费与GDP", "股票财富的年度GDP贡献", "百分点", ANNUAL, "year", (
            Series("growth_all_pp", "全部股票", BLUE),
            Series("growth_ai_pp", "AI归因", RED),
        ), "日历年贡献由整年水平求出。最新含即时估计或预测的年份用虚线。"),
        Figure("W07", "不确定性与核算", "AI财富估计的条件范围", "百分点", QUARTER, "quarter", (
            Series("gdp_qoq_ai_low_pp", "低规格", CYAN),
            Series("gdp_qoq_ai_pp", "中心", BLUE),
            Series("gdp_qoq_ai_high_pp", "高规格", RED),
        ), "不同归因、消费倾向及传导期限下的GDP环比折年增长贡献。各规格的单季结果可交叉。"),
        Figure("W08", "不确定性与核算", "旧新结果的逐步桥接", "百分点", BRIDGE, "step", (
            Series("q3_pp", "2026Q3", BLUE),
            Series("annual_pp", "2026全年", RED),
        ), "显示各步骤的重新估算值。横轴顺序和交互归属见旧新桥接工作表及研究正文。"),
        Figure("W09", "不确定性与核算", "美国GDP增速的季度分解", "百分点", QUARTER, "quarter", (
            Series("ai_direct_pp", "AI投资", BLUE, "column"),
            Series("gdp_qoq_ai_pp", "AI财富", RED, "column"),
            Series("non_ai_residual_pp", "非AI余项", PALE, "column"),
            Series("gdp_growth_saar_pct", "实际GDP", DARK),
        ), "季调环比折年增速。GDP折线等于三项柱的代数和。非AI余项为核算余额。", True),
    ]
    if all(key in annual[0] for key in ("ai_direct_pp", "non_ai_residual_pp")):
        figures.append(Figure("W10", "不确定性与核算", "美国GDP增速的年度分解", "百分点", ANNUAL, "year", (
            Series("ai_direct_pp", "AI投资", BLUE, "column"),
            Series("growth_ai_pp", "AI财富", RED, "column"),
            Series("non_ai_residual_pp", "非AI余项", PALE, "column"),
            Series("gdp_growth_pct", "实际GDP", DARK),
        ), "日历年GDP增速。GDP折线等于三项柱的代数和。非AI余项为核算余额。", True))
    return figures


def ref(sheet, row, col, *, absolute=False):
    address = xl_rowcol_to_cell(row, col, absolute, absolute)
    return f"'{sheet}'!{address}"


def period_key(value):
    if "Q" in value:
        return value.replace("-", "").strip()
    return f"{value[:4]}Q{(int(value[5:7])-1)//3+1}"


def optional(value, scale=1.0):
    value = number(value)
    return value / scale if value is not None else None


def formula_value(sheet, i, j, expr, value, style):
    sheet.write_formula(i, j, "=" + expr.lstrip("="), style, "#N/A" if value is None else value)


def build_styles(book):
    return {
        "heading": book.add_format({"font_name": FONT, "bold": True, "font_color": "white", "bg_color": BLUE,
                                    "text_wrap": True, "valign": "vcenter"}),
        "input": book.add_format({"font_name": FONT, "font_color": BLUE, "bg_color": "#ECF3FB", "num_format": "0.0000"}),
        "numeric": book.add_format({"font_name": FONT, "num_format": "0.000"}),
        "text": book.add_format({"font_name": FONT}),
        "notice": book.add_format({"font_name": FONT, "font_color": BLUE, "bg_color": "#ECF3FB",
                                   "text_wrap": True, "valign": "vcenter"}),
    }


def add_sheet(book, name):
    ws = book.add_worksheet(name)
    ws.hide_gridlines(2)
    ws.set_zoom(100)
    return ws


def inputs_and_dynamics(book, data, styles, metadata):
    from math import isclose

    raw = records(data / "model_inputs.csv")
    cfg = json.loads((data / "parameters.json").read_text(encoding="utf-8"))
    center = cfg["center"]
    weights = tuple(center["weights"])
    if not weights or not isclose(sum(weights), 1.0, abs_tol=1e-12):
        raise ValueError("中心传导权重需合计为1。")
    params = add_sheet(book, PARAMETERS)
    params.write_row(0, 0, ["中心输入", "数值", "口径"], styles["heading"])
    params.set_row(0, 30)
    params.set_column(0, 0, 26)
    params.set_column(1, 1, 18)
    params.set_column(2, 2, 84)
    specification = [
        ("mpc", "年度股票财富MPC", "年度消费折年额与财富存量匹配。"),
        ("domestic", "边际消费国内增加值率", "同一国内增加值率转换，避免重复扣除进口。"),
        ("permanence", "重估变化中永久份额", "其余部分纳入可衰减财富状态。"),
        ("decay", "暂时冲击的季度保留率", "财富存量变化延迟进入消费。"),
    ]
    parameter_ref = {}
    for i, (key, label, note) in enumerate(specification, 1):
        params.write_row(i, 0, [label, float(center[key]), note], styles["text"])
        params.write_number(i, 1, float(center[key]), styles["input"])
        parameter_ref[key] = ref(PARAMETERS, i, 1, absolute=True)
    weight_ref = []
    for lag, weight in enumerate(weights):
        i = len(specification) + lag + 1
        params.write_row(i, 0, [f"滞后{lag}季权重", float(weight), "同一中心核适用于两条财富序列。"], styles["text"])
        params.write_number(i, 1, float(weight), styles["input"])
        weight_ref.append(ref(PARAMETERS, i, 1, absolute=True))
    last = len(specification) + len(weights) + 1
    params.write(last, 0, "权重合计", styles["text"])
    formula_value(params, last, 1, f"SUM({weight_ref[0]}:{weight_ref[-1].split('!')[1]})",
                  sum(weights), styles["numeric"])
    params.merge_range(last + 2, 0, last + 3, 2,
                       "中心输入支持表内重算。归因、即时估计、低高规格、桥接和HTML图集"
                       "为生成时快照。改动结构性输入后运行研究目录的重建入口。"
                       f" 参数版本 {metadata['version']} · 资料截点 {metadata['generated_at']}",
                       styles["notice"])

    name = "长期季度计算"
    ws = add_sheet(book, name)
    ws.set_row(0, 36)
    ws.set_column("A:B", 13)
    ws.set_column("C:C", 18)
    ws.set_column("D:Q", 17)
    ws.freeze_panes(1, 3)
    ws.write_row(0, 0, [
        "日期", "季度", "数据状态", "实际GDP折年额", "PCE价格比", "AI名义重估", "全部合格股票名义重估",
        "AI永久财富", "AI暂时财富", "AI实际财富", "AI消费折年额", "AI国内增加值折年额",
        "全部合格股票永久财富", "全部合格股票暂时财富", "全部合格股票实际财富", "全部股票消费折年额",
        "全部股票国内增加值折年额",
    ], styles["heading"])
    model_rows = {}
    by_year = {}
    histories = {"ai": [], "all": []}
    for i, row in enumerate(raw, 1):
        date = row["date"]
        period = period_key(row.get("quarter") or date)
        year = period[:4]
        gdp = number(row.get("gdp_saar_bn", row.get("gdp")))
        price = number(row.get("pce_deflator", row.get("pce_price")))
        if price is not None and price > 10:
            price /= 100.0
        gains = [number(row["gain_ai_bn"]), number(row["gain_resident_listed_bn"])]
        ws.write_row(i, 0, [date, period, row.get("status", "")], styles["text"])
        for j, val in enumerate([gdp, price, *gains], 3):
            if val is None:
                formula_value(ws, i, j, "NA()", None, styles["numeric"])
            else:
                ws.write_number(i, j, val, styles["input"])
        result = {"gdp": (ref(name, i, 3), gdp), "price": (ref(name, i, 4), price)}
        for which, gain, gain_col, offset in zip(("ai", "all"), gains, (5, 6), (7, 12)):
            history = histories[which]
            perm_before = history[-1][0] if history else 0.0
            temp_before = history[-1][1] if history else 0.0
            perm_cell = xl_rowcol_to_cell(i - 1, offset) if history else "0"
            temp_cell = xl_rowcol_to_cell(i - 1, offset + 1) if history else "0"
            gain_cell = xl_rowcol_to_cell(i, gain_col)
            perm = None if gain is None or perm_before is None else perm_before + center["permanence"] * gain
            temp = None if gain is None or temp_before is None else center["decay"] * temp_before + (1 - center["permanence"]) * gain
            real = None if perm is None or temp is None or not price else (perm + temp) / price
            terms = [real if lag == 0 else history[-lag][2] if lag <= len(history) else 0.0
                     for lag in range(len(weights))]
            spend = None if any(term is None for term in terms) else center["mpc"] * sum(
                weight * term for weight, term in zip(weights, terms)
            )
            domestic = None if spend is None else center["domestic"] * spend
            history.append((perm, temp, real))
            wealth_expr = [f"{w}*{xl_rowcol_to_cell(i-lag, offset+2)}" for lag, w in enumerate(weight_ref) if i-lag >= 1]
            formulas = [
                (f"{perm_cell}+{parameter_ref['permanence']}*{gain_cell}", perm),
                (f"{parameter_ref['decay']}*{temp_cell}+(1-{parameter_ref['permanence']})*{gain_cell}", temp),
                (f"({xl_rowcol_to_cell(i,offset)}+{xl_rowcol_to_cell(i,offset+1)})/{xl_rowcol_to_cell(i,4)}", real),
                (f"{parameter_ref['mpc']}*({'+'.join(wealth_expr)})", spend),
                (f"{parameter_ref['domestic']}*{xl_rowcol_to_cell(i,offset+3)}", domestic),
            ]
            for j, (expr, value) in enumerate(formulas, offset):
                formula_value(ws, i, j, expr, value, styles["numeric"])
            result[f"wealth_{which}"] = (ref(name, i, offset + 2), real)
            result[f"spend_{which}"] = (ref(name, i, offset + 3), spend)
            result[f"domestic_{which}"] = (ref(name, i, offset + 4), domestic)
        model_rows[period] = result
        by_year.setdefault(year, []).append(result)
    return model_rows, by_year


def live_quarter(row, details, previous, year_ago):
    quarter = row["quarter"]
    cur = details[quarter]
    result = {
        "gdp_saar_bn": cur["gdp"], "stock_ai_real_bn": cur["wealth_ai"],
        "stock_all_real_bn": cur["wealth_all"],
        "pce_ai_saar_bn": cur["spend_ai"], "pce_all_saar_bn": cur["spend_all"],
        "domestic_ai_saar_bn": cur["domestic_ai"], "domestic_all_saar_bn": cur["domestic_all"],
    }
    for output, source in (("pce_ai_actual_q_bn","spend_ai"),("domestic_ai_actual_q_bn","domestic_ai")):
        expr, value = cur[source]
        if value is not None:
            result[output] = (f"{expr}/4",value/4)
    gdp, g = cur["gdp"]
    domestic, d = cur["domestic_ai"]
    all_domestic, ad = cur["domestic_all"]
    if g and d is not None:
        result["gdp_level_ai_pct"] = (f"100*({domestic}/{gdp})", 100 * d / g)
    if g and ad is not None:
        result["gdp_level_all_pct"] = (f"100*({all_domestic}/{gdp})", 100*ad/g)
    if previous:
        prev_gdp, pg = previous["gdp"]
        prev_domestic, pd = previous["domestic_ai"]
        if g and pg:
            gross = f"({gdp}/{prev_gdp})"
            qgap = f"({gross}-1)"
            q = g / pg - 1
            gradient = 4 + 6*q + 4*q*q + q**3
            result["gdp_growth_saar_exact_pct"] = (f"100*({gross}^4-1)",100*((g/pg)**4-1))
            if d is not None and pd is not None:
                result["gdp_qoq_ai_pp"] = (
                    f"100*({domestic}-{prev_domestic})*(4+6*{qgap}+4*{qgap}^2+{qgap}^3)/{prev_gdp}",
                    100*(d-pd)*gradient/pg,
                )
                result["gdp_qoq_ai_exact_pp"] = (
                    f"100*({gross}^4-(({gdp}-{domestic})/({prev_gdp}-{prev_domestic}))^4)",
                    100*((g/pg)**4-((g-d)/(pg-pd))**4),
                )
            all_previous, ap = previous["domestic_all"]
            if ad is not None and ap is not None:
                result["gdp_qoq_all_pp"] = (
                    f"100*({all_domestic}-{all_previous})*(4+6*{qgap}+4*{qgap}^2+{qgap}^3)/{prev_gdp}",
                    100*(ad-ap)*gradient/pg,
                )
                result["gdp_qoq_all_exact_pp"] = (
                    f"100*({gross}^4-(({gdp}-{all_domestic})/({prev_gdp}-{all_previous}))^4)",
                    100*((g/pg)**4-((g-ad)/(pg-ap))**4),
                )
    if year_ago and g:
        old_g, og = year_ago["gdp"]
        for label in ("ai","all"):
            recent, recent_value = cur[f"domestic_{label}"]
            past, past_value = year_ago[f"domestic_{label}"]
            if og and recent_value is not None and past_value is not None:
                result[f"gdp_yoy_{label}_pp"] = (f"100*({recent}-{past})/{old_g}", 100*(recent_value-past_value)/og)
                result[f"gdp_yoy_{label}_exact_pp"] = (
                    f"100*({gdp}/{old_g}-({gdp}-{recent})/({old_g}-{past}))",
                    100*(g/og-(g-recent_value)/(og-past_value)),
                )
    return result


def annual_mean(rows, name):
    if len(rows) != 4 or any(row[name][1] is None for row in rows):
        return None
    refs = ",".join(row[name][0] for row in rows)
    return f"AVERAGE({refs})", sum(row[name][1] for row in rows)/4


def live_annual(row, by_year):
    year = str(row["year"])
    cur = by_year.get(year, ())
    prev = by_year.get(str(int(year) - 1), ())
    model = {k: annual_mean(cur, k) for k in ("gdp", "spend_ai", "spend_all", "domestic_ai", "domestic_all")}
    prior = {k: annual_mean(prev, k) for k in ("gdp", "domestic_ai", "domestic_all")}
    result = {
        "pce_ai_saar_bn": model["spend_ai"], "pce_all_saar_bn": model["spend_all"],
        "domestic_ai_saar_bn": model["domestic_ai"], "domestic_all_saar_bn": model["domestic_all"],
    }
    if model["gdp"] and model["domestic_ai"]:
        gdp, g = model["gdp"]
        dom, d = model["domestic_ai"]
        result["gdp_level_ai_pct"] = (f"100*({dom}/{gdp})", 100*d/g)
        if model["domestic_all"]:
            all_dom, a = model["domestic_all"]
            result["gdp_level_all_pct"] = (f"100*({all_dom}/{gdp})",100*a/g)
        if prior["gdp"] and prior["domestic_ai"]:
            last_gdp, prev_g = prior["gdp"]
            last_dom, prev_d = prior["domestic_ai"]
            result["gdp_growth_pct"] = (f"100*({gdp}/{last_gdp}-1)",100*(g/prev_g-1))
            result["growth_ai_pp"] = (f"100*({dom}-{last_dom})/{last_gdp}", 100*(d-prev_d)/prev_g)
            result["growth_ai_exact_pp"] = (
                f"100*({gdp}/{last_gdp}-({gdp}-{dom})/({last_gdp}-{last_dom}))",
                100*(g/prev_g-(g-d)/(prev_g-prev_d)),
            )
            if model["domestic_all"] and prior["domestic_all"]:
                all_dom, a = model["domestic_all"]
                all_prev, ap = prior["domestic_all"]
                result["growth_all_pp"] = (f"100*({all_dom}-{all_prev})/{last_gdp}", 100*(a-ap)/prev_g)
                result["growth_all_exact_pp"] = (
                    f"100*({gdp}/{last_gdp}-({gdp}-{all_dom})/({last_gdp}-{all_prev}))",
                    100*(g/prev_g-(g-a)/(prev_g-ap)),
                )
    return result


def check_derived(name, key, csv_value, computed):
    if csv_value is not None and computed is not None and abs(csv_value-computed) > 2e-7*max(1, abs(csv_value)):
        raise ValueError(f"{name} {key}: CSV {csv_value:.9g}, Excel calculation {computed:.9g}")


def publish_table(book, name, rows, styles, model_rows, by_year):
    ws = add_sheet(book, name)
    fields = list(rows[0])
    ws.freeze_panes(1, 2 if name != BRIDGE else 1)
    ws.set_column("A:C", 18)
    ws.set_column(3, max(3,len(fields)-1), 19)
    if name == BRIDGE:
        ws.set_column("A:A", 26)
    ws.set_row(0, 42)
    ws.write_row(0, 0, [HEADER_MAP.get(name, {}).get(key, key) for key in fields], styles["heading"])
    cols = {key:j for j,key in enumerate(fields)}
    model_quarters = list(model_rows)
    for i, row in enumerate(rows, 1):
        derived = {}
        if name == QUARTER:
            period = row["quarter"]
            index = model_quarters.index(period)
            previous = model_rows[model_quarters[index-1]] if index else None
            year_ago = model_rows[model_quarters[index-4]] if index >= 4 else None
            derived = live_quarter(row, model_rows, previous, year_ago)
            if number(row.get("non_ai_residual_pp")) is not None and "gdp_qoq_ai_pp" in derived:
                source = xl_rowcol_to_cell(i, cols["gdp_growth_saar_pct"])
                direct = xl_rowcol_to_cell(i, cols["ai_direct_pp"])
                ai = xl_rowcol_to_cell(i, cols["gdp_qoq_ai_pp"])
                expected = number(row["gdp_growth_saar_pct"])-number(row["ai_direct_pp"])-derived["gdp_qoq_ai_pp"][1]
                derived["non_ai_residual_pp"] = (f"{source}-{direct}-{ai}", expected)
        if name == ANNUAL:
            derived = live_annual(row, by_year)
        for j, key in enumerate(fields):
            val = row[key]
            point = number(val)
            cached = derived.get(key)
            if point is not None and cached is not None and cached[1] is not None:
                check_derived(name, key, point, cached[1])
                formula_value(ws, i, j, cached[0], point, styles["numeric"])
            elif point is not None:
                ws.write_number(i, j, point, styles["numeric"])
            elif val in (None, "", "NA", "NaN", "#N/A", "."):
                formula_value(ws, i, j, "NA()", None, styles["numeric"])
            else:
                ws.write_string(i, j, val, styles["text"])
    ws.autofilter(0,0,len(rows),len(fields)-1)
    return ws, cols


def estimated(status):
    lowered = status.casefold()
    return any(word in lowered for word in ("即时估计", "预测", "nowcast", "forecast", "estimate", "部分季度"))


def prepare_figures(tables):
    result = []
    for fig in specifications(tables[ANNUAL]):
        rows = list(enumerate(tables[fig.table], 1))
        if fig.stacked:
            rows = [(i,r) for i,r in rows if all(number(r.get(series.key)) is not None for series in fig.series)]
        if not rows:
            continue
        labels = [str(row.get("short_label") or row.get("step_short") or row[fig.period]) for _, row in rows]
        if fig.table == BRIDGE:
            labels = [str(i+1) for i in range(len(rows))]
        future = [estimated(row.get("status") or "") for _, row in rows]
        curves = [
            {"key":s.key, "label":s.label, "color":s.color, "kind":s.kind,
             "values":[number(row.get(s.key)) for _, row in rows]} for s in fig.series
        ]
        if fig.stacked:
            for j in range(len(labels)):
                contributions = sum(curve["values"][j] for curve in curves if curve["kind"] == "column")
                total = next(curve["values"][j] for curve in curves if curve["kind"] == "line")
                check_derived(fig.id, labels[j], total, contributions)
        step = 4 if fig.period == "quarter" else 1
        ticks = list(range(0,len(rows),step))
        if len(rows) - 1 not in ticks:
            if len(rows) - 1 - ticks[-1] < 3:
                ticks.pop()
            ticks.append(len(rows)-1)
        result.append((fig, rows, {
            "id":fig.id, "group":fig.group, "title":fig.title, "unit":fig.unit, "labels":labels, "future":future,
            "series":curves, "stacked":fig.stacked, "step":step, "ticks":ticks, "note":fig.note,
        }))
    return result


def native_units(chart, label):
    """Write a native unit label, at scale 1 instead of a text-box substitute."""
    def write(self, _units, _visible):
        self._xml_start_tag("c:dispUnits")
        self._xml_empty_tag("c:custUnit", [("val", 1)])
        self._xml_start_tag("c:dispUnitsLbl")
        self._xml_start_tag("c:layout")
        self._xml_start_tag("c:manualLayout")
        for key, value in (("xMode", "edge"), ("yMode", "edge"), ("x", .01), ("y", .22)):
            self._xml_empty_tag("c:" + key, [("val", value)])
        self._xml_end_tag("c:manualLayout")
        self._xml_end_tag("c:layout")
        self._xml_start_tag("c:tx")
        self._xml_start_tag("c:rich")
        self._xml_empty_tag("a:bodyPr", [("rot", 0), ("vert", "horz")])
        self._xml_empty_tag("a:lstStyle")
        self._xml_start_tag("a:p")
        self._xml_empty_tag("a:pPr", [("algn", "ctr")])
        self._xml_start_tag("a:r")
        self._xml_start_tag("a:rPr", [("lang", "zh-CN"), ("sz", 1400)])
        self._xml_start_tag("a:solidFill")
        self._xml_empty_tag("a:srgbClr", [("val", BLUE[1:])])
        self._xml_end_tag("a:solidFill")
        self._xml_empty_tag("a:latin", [("typeface", "Arial")])
        self._xml_empty_tag("a:ea", [("typeface", FONT)])
        self._xml_end_tag("a:rPr")
        self._xml_data_element("a:t", label)
        for tag in ("a:r", "a:p", "c:rich", "c:tx", "c:dispUnitsLbl", "c:dispUnits"):
            self._xml_end_tag(tag)
    chart._write_disp_units = MethodType(write, chart)


def native_charts(book, prepared, columns, styles, metadata):
    axis_font = {"name": FONT, "size": 14, "color": BLUE, "rotation": 0}
    axis_line = {"color": AXIS, "width": .75}
    exact_width, exact_height = 4320000 / 9525, 2880000 / 9525
    for spec, source_rows, chart_data in prepared:
        ws = add_sheet(book,spec.id)
        curves = chart_data["series"]
        count = len(curves)
        labels = chart_data["labels"]
        n = len(labels)
        sparse = [label if i in chart_data["ticks"] else "" for i,label in enumerate(labels)]
        ws.set_column(0, 0, 12)
        ws.set_column(1, count, 14)
        ws.set_column(count+1, count+2, 15)
        ws.set_row(0, 34)
        ws.freeze_panes(1,1)
        ws.write_row(0,0, ["期间", *[s["label"] for s in curves], "横轴刻度", "状态"], styles["heading"])
        ws.write_column(1,0,labels,styles["text"])
        ws.write_column(1,count+1,sparse,styles["text"])
        ws.write_column(1,count+2,[row.get("status","") for _,row in source_rows],styles["text"])
        if spec.table == BRIDGE:
            ws.write(0,count+2,"对应桥接步骤",styles["heading"])
            ws.set_column(count+2,count+2,24)
            ws.write_column(1,count+2,[row["step"] for _,row in source_rows],styles["text"])
        for col, series in enumerate(curves,1):
            for rid, ((source_index, _), value) in enumerate(zip(source_rows, series["values"]),1):
                if value is None:
                    formula_value(ws, rid, col, "NA()", None, styles["numeric"])
                else:
                    origin = ref(spec.table,source_index,columns[spec.table][series["key"]])
                    formula_value(ws,rid,col,origin,value,styles["numeric"])
        chart_col = count+4
        notes = "公式连接到可见结果表。"
        if spec.table == BRIDGE or spec.id in ("W01","W02","W07"):
            notes += "部分或全部底层输入为静态快照，运行 python rebuild.py 刷新。"
        ws.merge_range(0,chart_col,0,chart_col+7,
                       f"{spec.id} · {notes} 参数版 {metadata['version']}",styles["notice"])
        ws.merge_range(1,chart_col,1,chart_col+7,
                       f"资料截点 {metadata['generated_at']} · 图例虚线为即时估计或预测。",styles["notice"])
        chart = book.add_chart({"type":"column","subtype":"stacked"} if spec.stacked else {"type":"line"})
        combo_line = book.add_chart({"type":"line"}) if spec.stacked else chart
        split = bool(any(chart_data["future"])) and any(series["kind"]=="line" for series in curves)
        forecast_legend_indexes = []
        auxiliary = chart_col+9
        for col, series in enumerate(curves,1):
            legend_index = len(combo_line.series)
            options = {
                "name":[spec.id,0,col],
                "name_data":[series["label"]],
                "categories":[spec.id,1,count+1,n,count+1],
                "categories_data":sparse,
                "values":[spec.id,1,col,n,col],
                "values_data":series["values"],
            }
            if series["kind"] == "column":
                chart.add_series({**options, "fill":{"color":series["color"]},"border":{"none":True},
                                  "gap":45,"overlap":100})
                continue
            mainstyle = {"line":{"color":series["color"],"width":1.8},"marker":{"type":"none"}}
            if split and not spec.stacked:
                at = next(i for i, is_future in enumerate(chart_data["future"]) if is_future)
                masks = ([j<at for j in range(n)], [j>=max(at-1,0) for j in range(n)])
                for k, mask in enumerate(masks):
                    outcol = auxiliary + (col-1)*2 + k
                    maskvalues = [value if include else None for value,include in zip(series["values"],mask)]
                    ws.set_column(outcol,outcol,16)
                    ws.write(0,outcol,f"{series['label']} · {'历史' if k==0 else '即时/预测'}",styles["heading"])
                    for rid, value in enumerate(maskvalues,1):
                        address = xl_rowcol_to_cell(rid,col)
                        formula_value(ws,rid,outcol,address if value is not None else "NA()",value,styles["numeric"])
                    style = mainstyle if k==0 else {**mainstyle,"line":{**mainstyle["line"],"dash_type":"dash"}}
                    combo_line.add_series({**options, **style, "values":[spec.id,1,outcol,n,outcol],"values_data":maskvalues})
                forecast_legend_indexes.append(legend_index+1)
            else:
                combo_line.add_series({**options,**mainstyle})
        if spec.stacked:
            chart.combine(combo_line)
        chart.show_blanks_as("gap")
        chart.show_na_as_empty_cell()
        chart.set_size({"width":exact_width,"height":exact_height})
        position = ws._position_object_emus
        def exact_position(self, col, row, x, y, _w, _h, anchor, upstream=position):
            return upstream(col,row,x,y,exact_width,exact_height,anchor)
        ws._position_object_emus = MethodType(exact_position,ws)
        chart.set_title({"name":spec.title,"name_font":{"name":FONT,"size":17,"color":BLUE,"bold":False}})
        chart.set_legend({"position":"top","font":axis_font,"delete_series":forecast_legend_indexes})
        chart.set_chartarea({"border":{"none":True},"fill":{"color":"#FFFFFF"}})
        chart.set_plotarea({"border":{"none":True},"fill":{"color":"#FFFFFF"},
                            "layout":{"x":.19,"y":.31,"width":.78,"height":.56}})
        chart.set_x_axis({
            "text_axis":True,"crossing":"min","interval_unit":1,"interval_tick":chart_data["step"],
            "position_axis":"between" if spec.stacked else "on_tick","label_position":"low",
            "major_tick_mark":"outside","major_gridlines":{"visible":False},"num_font":axis_font,"line":axis_line,
        })
        chart.set_y_axis({
            "crossing":0 if spec.stacked else "min","major_tick_mark":"outside","major_gridlines":{"visible":False},
            "num_font":axis_font,"line":axis_line,
        })
        native_units(chart,spec.unit)
        ws.insert_chart(2,chart_col,chart,{"description":f"{spec.id} {spec.title}"})


def archive_sources(book, data, prepared, styles, metadata):
    ws = add_sheet(book,SOURCE)
    ws.set_column("A:A",13)
    ws.set_column("B:B",39)
    ws.set_column("C:C",110)
    ws.write_row(0,0,["图号","图表","来源与口径"],styles["heading"])
    for i,(spec,_,_) in enumerate(prepared,1):
        ws.write_row(i,0,[spec.id,spec.title,spec.note],styles["text"])
    row = len(prepared)+2
    ws.write_row(row,0,["版本", metadata["version"],metadata["generated_at"]],styles["text"])
    ws.write_row(row+1,0,["刷新", "python rebuild.py","建议在研究目录运行。"],styles["text"])
    ws.write_row(row+2,0,["静态快照","原始观测、归因、低高和桥接","更改来源或替代规格后重建。中心参数在Excel直接可改。"],styles["text"])
    tables = []
    for p in sorted(data.glob("*.csv")):
        if p.name in {"quarterly.csv","annual.csv","bridge.csv","model_inputs.csv"}:
            continue
        if not any(token in p.stem for token in ("source","parameter","evidence","nowcast","comparison","capex")):
            continue
        tables.append(p)
    for seq,p in enumerate(tables,1):
        rows = records(p)
        if not rows:
            continue
        tab = add_sheet(book,f"资料{seq} {p.stem[:24]}")
        tab.set_column("A:Z",23)
        tab.set_row(0,25)
        tab.merge_range("A1:F1",f"静态快照 · {p.name} · 参数版 {metadata['version']} · python rebuild.py",styles["notice"])
        tab.set_row(1,30)
        tab.write_row(1,0,list(rows[0]),styles["heading"])
        for r,rowdata in enumerate(rows,2):
            for c,value in enumerate(rowdata.values()):
                point = number(value)
                if point is not None:
                    tab.write_number(r,c,point,styles["numeric"])
                elif value in ("","NA","NaN","#N/A",".",None):
                    formula_value(tab,r,c,"NA()",None,styles["numeric"])
                else:
                    tab.write_string(r,c,value,styles["text"])
        ws.write(row+2+seq,0,tab.name,styles["text"])
        ws.write(row+2+seq,1,p.name,styles["text"])


CSS = """
:root{font-family:"Microsoft YaHei","Noto Sans CJK SC",Arial,sans-serif;color:#16293d;background:#f3f5f8}
*{box-sizing:border-box}
body{margin:0}
main,header>div{padding:0 18px;max-width:1320px;margin:auto}
header{padding:22px 0 14px;background:white;border-bottom:1px solid #d8e3ed}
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
article{background:white;border:1px solid #dbe3ed;border-radius:5px;padding:7px 6px;min-width:0}
article .actions{margin:4px 9px}
svg[data-report-chart]{width:100%;display:block;background:white;font-family:Arial,"Microsoft YaHei","Noto Sans CJK SC","PingFang SC",sans-serif;font-variant-numeric:tabular-nums}
svg[data-report-chart] text{fill:#003296;font-size:14pt;font-weight:400}
svg[data-report-chart] [data-chart-role=title]{font-size:17pt;font-weight:400}
svg[data-report-chart] [data-chart-role=axis],svg[data-report-chart] [data-chart-role=tick]{stroke:#5B9BD5;stroke-width:1.32;fill:none}
button{font:inherit;font-size:13px;color:#003296;background:#fff;border:1px solid #abc0d6;border-radius:4px;padding:6px 10px;cursor:pointer}
button:focus-visible,a:focus-visible{outline:2px solid #003296;outline-offset:2px}
[role=status]{color:#003296;font-size:13px}
.sources{padding:0 14px 17px;background:white;border:1px solid #dbe3ed;border-radius:5px;margin-top:20px}
.sources p,.sources li{font-size:14px;line-height:1.6}
.sources li{margin-bottom:5px}
footer{height:25px}
@media(max-width:800px){.cards{grid-template-columns:1fr}main,header>div{padding:0 9px}}
"""


def write_gallery(prepared, target, meta):
    groups = list(dict.fromkeys(item[0].group for item in prepared))
    nav = "".join(f'<a href="#group-{i}">{escape(group)}</a>' for i,group in enumerate(groups))
    sections = []
    for i, group in enumerate(groups):
        gallery = []
        for spec,_,_ in prepared:
            if spec.group != group:
                continue
            gallery.append(
                f'<article id="{spec.id}"><figure></figure>'
                '<div class="actions"><button data-download>下载 PNG</button>'
                '<button data-copy>复制图片</button><span role="status"></span></div></article>'
            )
        sections.append(f'<section id="group-{i}"><h2>{escape(group)}</h2><div class="cards">{"".join(gallery)}</div></section>')
    notes = "".join(f'<li><a href="#{spec.id}">{spec.id}</a> {escape(spec.note)}</li>' for spec,_,_ in prepared)
    bridge = next((rows for spec,rows,_ in prepared if spec.id == "W08"), [])
    bridge_steps = "".join(f'<li>{escape(row["step"])}</li>' for _,row in bridge)
    payload = json.dumps([item[2] for item in prepared],ensure_ascii=False,allow_nan=False).replace("<","\\u003c")
    target.write_text(
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{BASE_TITLE} · 图集</title><style>{CSS}</style></head><body>'
        f'<header><div><h1>{BASE_TITLE}</h1><nav aria-label="图集导航">{nav}<a href="#sources">资料与口径</a></nav>'
        '<div class="actions"><button id="layout" aria-pressed="false">单列显示</button>'
        '<button id="all">下载全部 PNG</button><span id="status" role="status"></span></div></div></header>'
        f'<main>{"".join(sections)}<section class="sources" id="sources"><h2>资料与口径</h2>'
        f'<p>参数版 {escape(meta["version"])} · 资料截点 {escape(meta["generated_at"])} · 静态快照用 <code>python rebuild.py</code> 刷新。</p>'
        '<p>虚线表示含即时估计或预测的时期。完整来源登记及清洗数据随研究交付。'
        '美国GDP分解图仅显示可逐项加总的时期。折年金额与季度真实流量相差四倍。</p>'
        '<p>数据来源包括美国联储金融账户、美国经济分析局及圣路易斯联储。'
        '即时估计、资产归因、低高条件及消费反馈参数为配套测算与论文审阅结果。</p>'
        '<ul><li><a href="https://www.federalreserve.gov/releases/z1/">美国联储 Z.1 金融账户</a></li>'
        '<li><a href="https://fred.stlouisfed.org/series/GDPC1">BEA 实际GDP，经FRED发布</a></li>'
        '<li><a href="https://fred.stlouisfed.org/series/DPCERD3Q086SBEA">BEA PCE价格指数，经FRED发布</a></li>'
        '<li><a href="https://www.atlantafed.org/cqer/research/gdpnow">亚特兰大联储 GDPNow</a></li></ul>'
        f'<ul>{notes}</ul><h3>W08 横轴步骤</h3><ol>{bridge_steps}</ol></section></main><footer></footer>'
        f'<script id="gallery-data" type="application/json">{payload}</script>'
        f'<script>{ASSET.read_text(encoding="utf-8")}</script></body></html>',
        encoding="utf-8",
    )


def main(data, output):
    from datetime import datetime
    from hashlib import sha256

    data = Path(data)
    output = Path(output)
    output.mkdir(parents=True,exist_ok=True)
    paths = {QUARTER:"quarterly.csv", ANNUAL:"annual.csv", BRIDGE:"bridge.csv"}
    tables = {name:records(data/file) for name,file in paths.items()}
    h = sha256()
    for path in (data / "parameters.json", data / "model_inputs.csv"):
        h.update(path.read_bytes())
    parameters = json.loads((data / "parameters.json").read_text(encoding="utf-8"))
    version_path = data / "run_metadata.json"
    configuration = json.loads(version_path.read_text(encoding="utf-8")) if version_path.exists() else {}
    metadata = {
        "version":configuration.get("parameter_version") or (
            parameters.get("vintage","WEALTH") + "-" + h.hexdigest()[:10]
        ),
        "generated_at":configuration.get("generated_at") or parameters["as_of"],
    }
    prepared = prepare_figures(tables)
    filename = output / f"{BASE_TITLE}_测算底稿.xlsx"
    with xlsxwriter.Workbook(filename,{"strings_to_formulas":False,"strings_to_urls":False}) as book:
        book.set_properties({"created":datetime.fromisoformat(parameters["as_of"])})
        styles = build_styles(book)
        dynamics, by_year = inputs_and_dynamics(book,data,styles,metadata)
        source_columns = {}
        for name, rows in tables.items():
            _, source_columns[name] = publish_table(book,name,rows,styles,dynamics,by_year)
        native_charts(book,prepared,source_columns,styles,metadata)
        archive_sources(book,data,prepared,styles,metadata)
    write_gallery(prepared,output/f"{BASE_TITLE}_图集.html",metadata)


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data",type=Path,default=DEFAULT_DATA)
    p.add_argument("--output",type=Path,default=DEFAULT_OUTPUT)
    args = p.parse_args()
    main(args.data,args.output)
