"""Single-source HTML/SVG gallery and linked native Excel figures."""

import csv
import hashlib
import json
import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from html import escape
from pathlib import Path
from types import MethodType
from zoneinfo import ZoneInfo

from xlsxwriter.utility import xl_rowcol_to_cell

BLUE, RED, CYAN, PINK, SKY, DARK_RED, GRAY = (
    "#003296", "#E65F5F", "#64D7FF", "#FAD5D5", "#00AAEB", "#9E0000", "#B8BEC6"
)
AXIS = "#5B9BD5"
FONT = "Microsoft YaHei"
QUARTER_AMOUNT = "十亿美元"
YEAR_AMOUNT = "十亿美元"
MACRO_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=GDPC1,GDP,PCECC96"
GROUPS = (
    ("投资规模与冲击", "scope"),
    ("国内增加值与金融传导", "channels"),
    ("历史参照与政策", "buffers"),
    ("增长、政策与阈值", "results"),
)

SCENARIOS = {
    "std_recover": ("恢复", BLUE),
    "std_persist": ("持续", RED),
    "std_catchup": ("补建", SKY),
    "rate_recover": ("恢复", BLUE),
    "rate_persist": ("持续", RED),
    "rate_catchup": ("补建", SKY),
    "mild": ("数量放缓", BLUE),
    "efficiency": ("降价提效", SKY),
    "delay3": ("延期3个月", BLUE),
    "delay6": ("延期6个月", SKY),
    "delay12": ("延期12个月", DARK_RED),
    "returns": ("回报下修", RED),
    "finance": ("融资压力", DARK_RED),
    "std_recover_front": ("前置", BLUE),
    "std_recover_back": ("后置", RED),
    "returns_flat": ("投资停滞", BLUE),
    "returns_deep": ("收缩20%", DARK_RED),
    "mild20": ("数量少20点", BLUE),
    "efficiency20": ("降价名义少20点", SKY),
    "returns_ai_only": ("AI股冲击", SKY),
}


@dataclass
class Curve:
    label: str
    color: str
    points: list
    metric: str
    rows: list
    dash: str = "dash"


@dataclass
class Figure:
    chart_id: str
    group: int
    title: str
    unit: str
    labels: list
    curves: list
    frequency: str
    step: int
    source: str
    note: str
    link: str = ""
    x_step: float = 0
    x_suffix: str = ""
    kind: str = "line"


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def chart_build_metadata(data_dir, parameter_version, generated_at):
    directory = Path(data_dir)
    metadata_file = directory / "run_metadata.json"
    metadata = json.loads(metadata_file.read_text(encoding="utf-8")) if metadata_file.is_file() else {}
    version = parameter_version or metadata.get("parameter_version")
    if not version:
        digest = hashlib.sha256()
        for path in sorted((directory / "parameters").glob("*")):
            if path.is_file():
                digest.update(path.name.encode())
                digest.update(path.read_bytes())
        version = "参数SHA256 " + digest.hexdigest()[:12]
    timestamp = generated_at or metadata.get("generated_at") or datetime.now(
        ZoneInfo("Asia/Shanghai")
    ).isoformat(timespec="seconds")
    scenario_file = directory / "parameters/scenarios.csv"
    financing = next(
        (row for row in read_csv(scenario_file) if row["scenario"] == "finance"), {}
    ) if scenario_file.is_file() else {}
    return str(version), str(timestamp), financing


def finance_shock_note(figure, financing):
    uses_finance = figure.chart_id == "F08b" or any(
        row.get("scenario") == "finance" for curve in figure.curves for row in curve.rows
    )
    if not uses_finance or not financing:
        return ""
    investment = float(financing["名义缺口或标准"]) * float(financing["2027系数"])
    stock = float(financing["股票跌幅"])
    spread = float(financing["信用基点"])
    service = float(financing["首年存量服务消费损失"])
    exports = float(financing["首年存量服务出口损失"])
    return (
        f"生成时完整融资情景 · 2027年AI固定投资少{investment:g}十亿美元，"
        f"股票初始跌{stock:.0%}，信用利差初始升{spread:g}基点，"
        f"AI服务消费少{service:g}十亿美元，AI服务出口少{exports:g}十亿美元。"
    )


def num(value):
    if value in (None, "", "NA", "#N/A", "."):
        return None
    result = float(value)
    return result if math.isfinite(result) else None


def scenario_index(data):
    index = defaultdict(list)
    for row in data:
        index[row["scenario"], row["policy"]].append(row)
    return index


def quarterly_label(label):
    return label.replace("-Q", "Q").replace(" Q", "Q")


def figures(data_dir):
    directory = Path(data_dir)
    quarterly = scenario_index(read_csv(directory / "quarterly.csv"))
    annual = scenario_index(read_csv(directory / "annual.csv"))
    macro = read_csv(directory / "raw/macro_quarterly.csv")
    raw = [row for row in macro if row["observation_date"] >= "1994-01-01"]
    result = []
    years = [row["observation_date"] for row in raw]
    history_curves = []
    for key, name, color in (
        ("GDPC1", "实际GDP", BLUE), ("PCECC96", "实际消费", RED)
    ):
        points = []
        for i, row in enumerate(raw):
            current = num(row[key])
            prior = num(raw[i - 4][key]) if i >= 4 else None
            points.append(None if current is None or not prior else 100 * (current / prior - 1))
        history_curves.append(Curve(name, color, points, key, raw, "solid"))
    result.append(Figure(
        "F03d", 2, "美国实际GDP与实际消费同比增速", "%",
        [date[:4] + "Q" + str((int(date[5:7]) - 1) // 3 + 1) for date in years],
        history_curves, "historical", 20,
        "美国经济分析局，经圣路易斯联储FRED分发",
        "实际GDP和实际个人消费支出均以季调折年值计算同比，比率中的折年因子相消。",
        MACRO_URL,
    ))

    def add(chart_id, group, title, unit, items, note, frequency="quarterly"):
        observations = quarterly if frequency == "quarterly" else annual
        period = "quarter" if frequency == "quarterly" else "year"
        curves = []
        labels = []
        for case, policy, metric, name, color, dash in items:
            rows = sorted(observations[case, policy], key=lambda row: row[period])
            if not rows:
                raise ValueError(f"缺少图表数据 {chart_id} {case} {policy}")
            periods = [quarterly_label(row[period]) for row in rows]
            if labels and labels != periods:
                raise ValueError(f"图表时间轴不一致 {chart_id} {case}")
            labels = periods
            curves.append(Curve(name, color, [num(row[metric]) for row in rows], metric, rows, dash))
        result.append(Figure(chart_id, group, title, unit, labels, curves, frequency,
                             4 if frequency == "quarterly" else 1,
                             "本研究情景测算，反事实基准见测算底稿", note))

    def cases(ids, metric, policy="fixed"):
        dashes = ["dash", "dash_dot", "long_dash"]
        return [(case, policy, metric, *SCENARIOS[case], dashes[i % len(dashes)])
                for i, case in enumerate(ids)]

    def series(case, policy, items):
        return [(case, policy, metric, name, color, dash)
                for metric, name, color, dash in items]

    add("F02a", 0, "标准冲击下各类资产的季度投资差", QUARTER_AMOUNT,
        series("std_persist", "fixed", [
            ("asset_construction", "建筑", BLUE, "dash"), ("asset_equipment", "设备", RED, "dash_dot"),
            ("asset_software", "软件研发", SKY, "dash"), ("asset_power", "电力", DARK_RED, "long_dash"),
        ]), "资产构成是研究情景假设。图中按固定价列示标准冲击的各资产季度金额。")
    add("F05a", 1, "固定投资缺口与首轮国内增加值", QUARTER_AMOUNT,
        series("std_persist", "fixed", [
            ("investment", "投资差", BLUE, "dash"), ("first_round", "首轮增加值", RED, "dash_dot"),
            ("imports", "进口差", SKY, "dash"), ("inventory", "存货差", DARK_RED, "long_dash"),
        ]), "2027年固定投资相对基准少100十亿美元。支出法为投资差加存货差再减进口差。进口包含直接和间接份额。")
    add("F04b", 0, "千亿美元投资冲击的三种季度路径", QUARTER_AMOUNT,
        cases(["std_recover", "std_persist", "std_catchup"], "investment"),
        "三条路径共享2027年全年初始固定投资缺口。后续路径按恢复、持续与补建情景分开测算。")
    add("F04a", 0, "3至12个月交付延期的季度固定投资差", QUARTER_AMOUNT,
        cases(["delay3", "delay6", "delay12"], "investment"),
        "固定投资差按季度显示，负值表示相对基准延后，正值表示前期在途投资交付。")
    if quarterly["std_recover_front", "fixed"]:
        add("F04c", 0, "少100十亿美元的季度前置与后置路径", QUARTER_AMOUNT,
            cases(["std_recover_front", "std_recover", "std_recover_back"], "investment"),
            "三条曲线的2027年全年缺口相同，仅移动季度落点。")
    add("F11a", 3, "数量、价格与回报情景的年度GDP水平差", "%",
        cases(["mild", "efficiency", "returns", "finance"], "gdp_level_pct"),
        "分母为同年度基准GDP，政策固定。降价提效的实际量和名义支出由底稿假设决定。", "annual")
    equipment_file = directory / "equipment_sensitivity.csv"
    if equipment_file.exists():
        equipment = read_csv(equipment_file)
        curves = []
        for case, label, color in (("efficiency", "少10点", BLUE), ("efficiency20", "少20点", RED)):
            for held, condition, dash in (("False", "量动", "solid"), ("True", "量固定", "dash")):
                sample = sorted((row for row in equipment if row["case"] == case and row["policy"] == "fixed"
                                 and row["physical_equipment_unchanged"] == held), key=lambda row: row["year"])
                curves.append(Curve(f"{label} · {condition}", color, [num(row["jobs_k"]) for row in sample],
                                    "jobs_k", sample, dash))
        result.append(Figure("F11e", 3, "设备降价情景的总岗位需求差", "千人",
                             [row["year"] for row in sample], curves, "equipment", 1, "设备联动敏感性",
                             "政策固定。量动指实际设备投入与劳动同比变化。量固定指物理数量及安装工时固定，首轮岗位为零，总岗位保留反馈影响。"))
    add("F11c", 3, "回报下修与融资压力的季度GDP增速差", "个百分点",
        cases(["returns", "finance"], "gdp_saar_pp"),
        "增速差为情景与基准分别计算季度环比折年率后的差，政策固定。")
    add("F12a", 3, "融资压力下GDP的主要渠道贡献", QUARTER_AMOUNT,
        series("finance", "fixed", [
            ("first_round", "首轮增加值", BLUE, "dash"),
            ("wealth", "股票财富", RED, "dash_dot"),
            ("credit", "信用", DARK_RED, "long_dash"),
            ("income", "收入反馈", SKY, "dash"),
            ("service_va", "存量服务", "#8A5375", "dash_dot"),
        ]), "图中列出五项渠道，服务包括居民消费及出口的直接国内增加值。完整加总以季度底稿为准。")
    add("F06c", 1, "回报下修与融资压力下的实际消费差", QUARTER_AMOUNT,
        cases(["returns", "finance"], "pce_gap"),
        "实际个人消费支出相对基准的季度差，政策固定。")
    add("F06b", 1, "数量放缓与融资压力下的就业差", "千人",
        cases(["mild", "finance"], "jobs_k"),
        "就业是模型测算的相对基准水平差，政策固定。")
    add("F10a", 2, "融资压力下固定政策与政策响应的GDP差", "%",
        [("finance", "fixed", "gdp_level_pct", "政策固定", BLUE, "dash"),
         ("finance", "response", "gdp_level_pct", "政策响应", RED, "dash_dot")],
        "两线使用同一资本开支和金融冲击，差异来自模型中的政策缓冲。")
    add("F04d", 0, "AI投资增速少10个百分点时的季度GDP路径", "%",
        cases(["rate_recover", "rate_persist", "rate_catchup"], "gdp_level_pct"),
        "增速冲击施加于2027年美国境内AI固定投资，GDP水平差相对各期同一宏观基准。")
    add("F11b", 3, "数量、价格与回报情景的年度GDP增速差", "个百分点",
        cases(["mild", "efficiency", "returns", "finance"], "gdp_growth_pp"),
        "年度实际GDP增长率差由两条年度GDP水平路径各自计算，政策固定。", "annual")
    if annual["returns_flat", "fixed"]:
        add("F11d", 3, "不同投资收缩幅度下的年度GDP增速差", "个百分点",
            cases(["returns_flat", "returns", "returns_deep"], "gdp_growth_pp"),
            "投资增长0%、-10%、-20%三条路径，且各有配套股票与信用假设。横轴为年度。", "annual")
    if annual["returns_ai_only", "fixed"]:
        add("F08c", 1, "AI股票冲击与广义股票冲击的消费差", QUARTER_AMOUNT,
            cases(["returns_ai_only", "returns"], "wealth_pce"),
            "两条路径采用相同名义股价跌幅，按相应的家庭股票敞口分别计算。")
    add("F06a", 1, "融资压力下劳动收入与实际消费差", QUARTER_AMOUNT,
        series("finance", "fixed", [
            ("labor_income", "劳动收入", BLUE, "dash"),
            ("tax", "税收", GRAY, "dash"),
            ("pce_gap", "实际消费", RED, "dash_dot"),
        ]), "劳动收入、税收和实际消费相对同季度基准，政策固定。税收下降体现一次自动缓冲。")
    add("F10b", 2, "融资压力下固定政策与政策响应的消费差", QUARTER_AMOUNT,
        [("finance", "fixed", "pce_gap", "政策固定", BLUE, "dash"),
         ("finance", "response", "pce_gap", "政策响应", RED, "dash_dot")],
        "所用资本开支和金融冲击相同，政策处理与同组GDP图一致。")
    add("F12b", 3, "融资压力下政策缓冲与GDP合计", QUARTER_AMOUNT,
        series("finance", "response", [
            ("policy_effect", "政策缓冲", SKY, "dash"),
            ("other", "其他分项合计", RED, "dash_dot"),
            ("gdp_gap", "GDP合计", BLUE, "long_dash"),
        ]), "GDP合计含第一轮增加值、信用、收入消费、股票财富及其他影响。图中为政策响应。")
    threshold_file = directory / "thresholds.csv"
    if threshold_file.exists():
        thresholds = read_csv(threshold_file)
        curves = []
        axis = []
        for target, stock, color, dash in (
            (0.5, 0.0, BLUE, "dash"), (0.5, 0.2, RED, "dash_dot"),
            (1.0, 0.0, SKY, "dash"), (1.0, 0.2, DARK_RED, "long_dash"),
        ):
            chosen = sorted((row for row in thresholds if row["policy"] == "fixed" and row.get("target_type") in (None, "", "low", "high")
                             and num(row["target_pp"]) == target and num(row["stock_drop"]) == stock),
                            key=lambda row: num(row["spread_bp"]))
            axis = [num(row["spread_bp"]) for row in chosen]
            curves.append(Curve(f"{target:g}点·跌{stock:.0%}", color,
                                [num(row["investment_gap"]) for row in chosen], "investment_gap", chosen, dash))
        result.append(Figure("F13a", 3, "信用和股价冲击下达到增长阈值所需的投资缺口", YEAR_AMOUNT,
                             axis, curves, "threshold", 1, "本研究逆向情景测算",
                             "横轴为信用利差收紧幅度。图例为年度增长下调目标和股价跌幅。政策固定。正值为所需投资削减。负值表示单凭金融冲击已达到目标。",
                             x_step=50, x_suffix="基点"))
    crossover_file = directory / "wealth_crossover.csv"
    if crossover_file.exists():
        crossover = [row for row in read_csv(crossover_file)
                     if row["policy"] == "fixed" and row["quarter"] < "2029Q1"]
        if crossover:
            curves = []
            for metric, label, color, dash in [
                ("stock_drop_for_wealth_to_exceed_first_round", "季度交叉点", BLUE, "dash"),
                ("annual_2027_threshold", "2027年交叉点", RED, "dash_dot"),
            ]:
                points = [num(row[metric]) for row in crossover]
                curves.append(Curve(label, color, [None if v is None else 100 * v for v in points],
                                    metric, crossover, dash))
            result.append(Figure("F08a", 1, "股票财富影响超过首轮增加值的股价跌幅", "%",
                                 [row["quarter"] for row in crossover], curves, "crossover", 2,
                                 "本研究标准化冲击和股票财富测算",
                                 "政策固定。每季门槛以少100十亿美元恢复情景的第一轮国内增加值与同季财富贡献比较。后续季度投资缺口消退时，交叉门槛随之下降。"))
    result.extend(evidence_figures(directory, macro, quarterly))
    result.sort(key=lambda figure: (figure.group, figure.chart_id))
    return result


def evidence_figures(directory, macro, quarterly):
    """Prepare observed series and explicit scenario proxies with identifiable sources."""
    import json

    sources = directory / "chart_sources"
    observations = []
    fed_note = (
        "https://www.federalreserve.gov/econres/notes/feds-notes/"
        "the-ai-buildout-and-the-economy-publicly-available-data-to-assess-ais-impact-20260717.html"
    )
    bea_io = "https://www.bea.gov/industry/input-output-accounts-data"
    fci_url = (
        "https://www.federalreserve.gov/econres/notes/feds-notes/"
        "a-new-index-to-measure-us-financial-conditions-20230630.html"
    )

    def observed(chart_id, group, title, unit, labels, series, basis, note,
                 link="", step=4, kind="line", frequency="observed"):
        curves = [Curve(name, color, values, "", [{} for _ in labels], dash)
                  for name, color, values, dash in series]
        observations.append(Figure(chart_id, group, title, unit, labels, curves, frequency,
                                   step, basis, note, link, kind=kind))

    company_file = sources / "fed_figure4_global_capex.csv"
    capex_file = sources / "fed_figure5_us_investment.csv"
    if company_file.exists() and capex_file.exists():
        firm = read_csv(company_file)
        months = defaultdict(list)
        for row in read_csv(capex_file):
            dt = datetime.strptime(row["month"], "%B %Y")
            months[f"{dt.year}Q{(dt.month-1)//3+1}"].append(row)
        q_capex = {row["quarter"]: num(row["global_cash_capex_total_nominal_usd_bn"]) for row in firm}
        quarters = sorted(q_capex.keys() | months.keys())
        construction, equipment = {}, {}
        for quarter, holding in months.items():
            construct = [num(row["data_center_construction_nominal_usd_bn_saar"]) for row in holding]
            kit = [num(row["computer_equipment_nominal_usd_bn_saar_quarter_end_only"]) for row in holding]
            if len(construct) == 3 and all(point is not None for point in construct):
                construction[quarter] = sum(construct) / 12
            equipment[quarter] = next((point / 4 for point in kit if point is not None), None)
        observed("F01", 0, "全球公司支出与美国固定投资代理序列", "十亿美元", quarters, [
            ("公司现金资本开支", BLUE, [q_capex.get(q) for q in quarters], "solid"),
            ("美国数据中心建设", RED, [construction.get(q) for q in quarters], "solid"),
            ("美国电脑设备投资", SKY, [equipment.get(q) for q in quarters], "solid"),
        ], "美联储2026年7月图4、图5，SEC、Census及BEA",
                 "季度名义金额。公司为全球现金购置口径。美国电脑及外围设备包括非AI设备。月度建设折年额以完整季度月均值除以4。两条宏观序列用于比对，地理和用途分摊仍有缺口。", fed_note)
        both = [q for q in quarters if construction.get(q) is not None and equipment.get(q) is not None]
        def growth(series, q):
            prior = f"{int(q[:4])-1}{q[4:]}"
            return 100*(series[q]/series[prior]-1) if series.get(prior) else None
        observed("F15a", 3, "数据中心建设与电脑设备投资同比", "%", both, [
            ("数据中心建设", BLUE, [growth(construction, q) for q in both], "solid"),
            ("电脑设备投资", RED, [growth(equipment, q) for q in both], "solid"),
        ], "美联储2026年7月图5，Census及BEA",
                 "两条名义投资序列均使用同季度同比。建设和设备可分别观察施工与安装阶段。订单、算力租金和项目融资存在不同范围的披露缺口。", fed_note)

    purchased = sources / "purchaser_asset_shares.csv"
    if purchased.exists():
        names = {
            "structure": "建筑", "server": "服务器", "storage_and_peripherals": "存储外设",
            "network": "网络", "power_structure": "电力建筑", "power_equipment": "电力设备",
            "software": "软件", "research": "研发",
        }
        mix = read_csv(purchased)
        def proportion(key):
            return [100 * num(row[key]) for row in mix]
        observed("F05b", 1, "资产购置额的国内生产链与进口构成", "%", [names[row["asset"]] for row in mix], [
            ("首层增加值", BLUE, proportion("first_producer_including_margin_va_share"), "solid"),
            ("上游增加值", SKY, proportion("upstream_domestic_va_share"), "solid"),
            ("直接进口", RED, proportion("direct_import_share"), "solid"),
            ("间接进口", PINK, proportion("intermediate_import_residual_share"), "solid"),
        ], "BEA投入产出及购置口径构造，研究者估计",
                 "分母为最终购买者支出。首层包含相关国内贸易运输边际。间接进口以投入产出身份式残差估算。", bea_io, step=1, kind="column")

    proxy_file = sources / "bea_proxy_history.csv"
    if proxy_file.exists():
        proxies = defaultdict(dict)
        for row in read_csv(proxy_file):
            proxies[row["asset"]][row["year"]] = row
        definition = [
            ("computers_and_electronics", "计算机电子", BLUE),
            ("computer_systems_design", "计算机系统设计", RED),
            ("electrical_equipment", "电力设备", SKY),
            ("publishing_includes_software", "出版含软件", DARK_RED),
        ]
        years = sorted(proxies["computers_and_electronics"])
        observed("F02b", 0, "宽口径设备与软件服务的直接进口份额", "%", years, [
            (label, color, [
                100 * num(proxies[key][y]["final_direct_import_mil_nominal"])
                / num(proxies[key][y]["gross_producer_mil_nominal"])
                for y in years
            ], "solid") for key, label, color in definition
        ], "BEA年度投入产出使用及进口矩阵",
                 "生产者价商品最终投资直接进口份额。商品范围包含非AI投入，进口份额不含间接进口及交易边际。", bea_io, step=5)
        gdp = defaultdict(list)
        for row in macro:
            nominal = num(row["GDP"])
            if nominal is not None:
                gdp[row["observation_date"][:4]].append(nominal)
        GDP = {y: sum(qs)/4 for y, qs in gdp.items() if len(qs) == 4}
        observed("F03a", 2, "科技投入代理序列占名义GDP比重", "%", years, [
            (label, color, [
                num(proxies[key][y]["gross_producer_mil_nominal"]) / (GDP[y] * 10)
                if y in GDP else None for y in years
            ], "solid") for key, label, color in definition[:3]
        ], "BEA年度投入产出使用矩阵、NIPA名义GDP",
                 "1997年起为同口径生产者价商品投资。投资范围覆盖各轮科技建设，既包含AI也包含其他用途。", bea_io, step=5)

    fci_file = sources / "fci_g_public_quarterly_3yr.csv"
    if fci_file.exists():
        rows = [row for row in read_csv(fci_file) if "1995" <= row["date"][:4] <= "2026"]
        labels = [row["date"][:4] + f'Q{(int(row["date"][5:7])-1)//3+1}' for row in rows]
        observed("F03b", 2, "美国金融条件与股票和BBB利率贡献", "个百分点", labels, [
            (label, color, [num(row[key]) for row in rows], "solid") for key, label, color in [
                ("FCI-G Index (baseline)", "金融条件合计", BLUE),
                ("Stock Market", "股票", RED), ("BBB", "BBB利率", SKY),
            ]
        ], "美联储FCI-G季度三年回看版本",
                 "正值为对未来一年GDP增长的逆风。指数包含资产价格和利率多条传导，仅用于历史参照。", fci_url, step=20)

    dfa_file = directory / "wealth/dfa_income_equity_weights.csv"
    if dfa_file.exists():
        top = [row for row in read_csv(dfa_file) if row["收入组"] == "收入最高20%"]
        observed("F07", 1, "收入最高五分之一家庭的持股配置份额", "%",
                 [row["Date"].replace(":", "") for row in top], [
                     ("直接持股配置权重", BLUE, [100*num(row["直接配置权重基础"]) for row in top], "solid"),
                     ("间接持股配置权重", RED, [100*num(row["间接配置权重基础"]) for row in top], "solid"),
                 ], "美联储分配金融账户，研究者按持有渠道计算",
                 "间接权重采用DFA基金和养老金权益分布作为配置代理。最终美股穿透敞口绝对金额取基准期估计，完整同口径绝对额历史留有缺口。",
                 "https://www.federalreserve.gov/releases/z1/dataviz/dfa/", step=20)

    parameter_file = directory / "parameters/core.json"
    if parameter_file.exists():
        p = json.loads(parameter_file.read_text(encoding="utf-8"))
        fin = quarterly["finance", "fixed"]
        group_names = ["收入最高20%", "其余80%"]
        group_weight = [eq * m for eq, m in zip(p["household_equity"], p["mpc_wealth"])]
        if len(group_weight) == 2:
            group_portions = [
                (label, color, [num(row["wealth_pce"])*weight/sum(group_weight) for row in fin], dash)
                for label, color, dash, weight in zip(group_names, [BLUE, RED], ["dash", "dash_dot"], group_weight)
            ]
            group_portions.append(("无消费滞后合计", SKY,
                                   [num(row["wealth_target"]) for row in fin], "long_dash"))
            observed("F08b", 1, "按收入组分拆的财富消费与即时传导对照", QUARTER_AMOUNT,
                     [row["quarter"] for row in fin], group_portions, "模型股票敞口、MPC及滞后参数",
                     "前两线是含季度滞后的分组消费响应。第三线为同一估值冲击在无消费滞后条件下的即时合计。")

    sec_file = sources / "sec_observations.csv"
    if sec_file.exists():
        metrics = {
            "长债流动部分": ("一年内长债", BLUE),
            "经营租赁未来支付总额未折现": ("经营租赁付款", RED),
        }
        companies = {"Alphabet": "谷歌", "Amazon": "亚马逊", "Microsoft": "微软", "Meta": "Meta",
                     "Oracle": "甲骨文", "CoreWeave": "CoreWeave"}
        disclosures = defaultdict(list)
        for row in read_csv(sec_file):
            if row["company"] in companies and row["metric"] in metrics and "2026-07-01" <= row["period_end"] < "2026-10-01":
                disclosures[row["company"], row["metric"]].append(row)
        series, links = [], {}
        for key, (label, color) in metrics.items():
            values = []
            for c in companies:
                records = sorted(disclosures[c, key], key=lambda row: (row["period_end"], row["filed_date"]))
                values.append(num(records[-1]["amount_usd"])/1e9 if records else None)
                if records:
                    links[c, key] = records[-1]["filing_index_url"]
            series.append((label, color, values, "solid"))
        if any(value is not None for _, _, values, _ in series for value in values):
            observed("F09", 1, "主要公司一年内长债和未来租赁付款披露", "十亿美元",
                     list(companies.values()), series, "SEC 10-Q和10-K，公司财务报表实例",
                     "使用财政周期结束日在2026年三季度内的已披露实例。长债为流动部分，租赁为未来付款总额。两类期限不同。缺测保留。底稿融资缺口还需要项目付款、现金流和双边授信桥接。",
                     "https://www.sec.gov/edgar/search/", step=1, kind="column")

    robust_file = directory / "robustness.csv"
    if robust_file.exists():
        sensitivity = {row["case"]: row for row in read_csv(robust_file)
                       if row["policy"] == "fixed" and row["experiment"] == "joint"}
        groups = [
            ("F14a", "2027年进口份额与财富消费倾向敏感性", [
                ("central", "中心"), ("equipment_va_25pct", "进口高"),
                ("equipment_va_50pct", "进口低"), ("equity_mpc_1pct", "MPC 1%"),
                ("equity_mpc_2pct", "MPC 2%"), ("equity_mpc_4pct", "MPC 4%"),
            ]),
            ("F14b", "2027年财富时滞与资源再配置敏感性", [
                ("central", "中心"), ("wealth_faster", "时滞短"), ("wealth_slower", "时滞长"),
                ("faster_reallocation", "配置快"), ("no_reallocation", "无配置"),
            ]),
        ]
        for chart_id, title, choices in groups:
            known = [(key, label) for key, label in choices if key in sensitivity]
            if len(known) >= 4:
                observed(chart_id, 3, title, "个百分点", [label for _, label in known], [
                    ("实际GDP增速差", BLUE, [num(sensitivity[key]["gdp_growth_pp"]) for key, _ in known], "solid"),
                ], "本研究单参数情景试算",
                         "同一投资、股价和信用组合，逐一调整参数。再配置设定有四季度滞后，首年个别柱重合属于模型设定。",
                         step=1, kind="column")

    public = sources / "frbus_check.csv"
    if public.exists():
        raw_comparison = [row for row in read_csv(public) if row["shock"] == "investment" and row["policy"] == "fixed"]
        frbus = {row["period"]: num(row["delta_xgdp_pct"]) for row in raw_comparison}
        local = sorted(quarterly["std_recover", "fixed"], key=lambda row: row["quarter"])
        labels = [row["quarter"] for row in local if row["quarter"] in frbus]
        mapping = {row["quarter"]: num(row["gdp_level_pct"]) for row in local}
        observed("F16", 3, "国内模型与FRB/US的同规模投资冲击", "%", labels, [
            ("国内AI情景模型", BLUE, [mapping[q] for q in labels], "dash"),
            ("公开FRB/US重跑", RED, [frbus[q] for q in labels], "dash_dot"),
        ], "本研究；美联储公开FRB/US模型及本地重跑",
                 "两线均用2027年少100十亿美元且固定政策。FRB/US以通用企业固定投资等量分到四季，本模型使用AI资产结构、不同季内分配和显式进口归属。两线均为独立模拟。",
                 "https://www.federalreserve.gov/econres/us-models-about.htm")
    cycles = sources / "technology_cycle_quarterly.csv"
    if cycles.exists():
        rows = read_csv(cycles)
        observations[:] = [figure for figure in observations if figure.chart_id != "F03a"]
        observed("F03a", 2, "科技投资占GDP比重的长期对照", "%", [row["period"] for row in rows], [
            (label, color, [num(row[key]) for row in rows], "solid")
            for key, label, color in [
                ("it_and_software_pct_gdp", "信息设备加软件", BLUE),
                ("computers_pct_gdp", "电脑及外围", RED),
                ("software_pct_gdp", "软件", SKY),
            ]
        ], "BEA NIPA固定投资表、名义GDP",
                 "名义投资分项和名义GDP均采用季度折年值，比率折年因子相消。信息设备加软件覆盖计算机及软件。三条线具有包含关系。",
                 "https://apps.bea.gov/iTable/?reqid=19", step=20)

    fsr = sources / "fsr_figure_b_digitized.csv"
    if fsr.exists():
        rows = read_csv(fsr)
        observed("F03c", 2, "人工智能与电信两轮扩张的投资和债务", "%", [row["elapsed_cycle_year"] for row in rows], [
            (label, color, [None if num(row[key]) is None else sign*num(row[key]) for row in rows], dash)
            for key, label, color, dash, sign in [
                ("hyperscaler_cum_capex_pct_gdp_negative", "大型云厂投资", BLUE, "solid", -1),
                ("hyperscaler_cum_debt_issuance_pct_gdp", "大型云厂净举债", RED, "solid", 1),
                ("telecom_cum_capex_pct_gdp_negative", "电信投资", SKY, "dash", -1),
                ("telecom_cum_debt_issuance_pct_gdp", "电信净举债", DARK_RED, "dash", 1),
            ]
        ], "美联储2026年11月金融稳定报告相关图B，研究者读图",
                 "横轴为周期起点后的年数。电信1995年起，大型云厂2020年起。投资取原图支出绝对值。只比较两组样本观察值。",
                 "https://www.federalreserve.gov/publications/financial-stability-report.htm", step=4)

    history = sources / "wealth_observed_history.csv"
    if history.exists():
        rows = read_csv(history)
        observed("F07a", 1, "家庭及非营利机构的直接和间接股票权益", "万亿美元", [
            row["季度起始日"][:4] + f'Q{(int(row["季度起始日"][5:7])-1)//3+1}' for row in rows
        ], [
            (label, color, [None if num(row[key]) is None else num(row[key])/1000 for row in rows], "solid")
            for key, label, color in [
                ("家庭及非营利直接股权", "直接权益", BLUE),
                ("家庭及非营利间接股权", "间接权益", RED),
            ]
        ], "美联储金融账户，家庭及非营利口径",
                 "原始观测含非营利机构和未扣海外发行人，作为历史账户背景。最终消费敞口另用持仓穿透估计。",
                 "https://www.federalreserve.gov/releases/z1/", step=40)

    credit = sources / "credit_latest_seed.csv"
    if credit.exists():
        rows = [row for row in read_csv(credit) if row["company"] in {
            "Alphabet", "Amazon", "CoreWeave", "Meta", "Microsoft", "Oracle"}]
        cn = {"Alphabet":"谷歌", "Amazon":"亚马逊", "CoreWeave":"CoreWeave",
              "Meta":"Meta", "Microsoft":"微软", "Oracle":"甲骨文"}
        observed("F09b", 1, "公司经营现金流和当期现金资本开支", "十亿美元",
                 [cn[row["company"]] for row in rows], [
            (label, color, [num(row[key]) for row in rows], "solid")
            for key, label, color in [("经营现金流", "经营现金流", BLUE), ("现金购置PP&E", "现金资本开支", RED)]
        ], "SEC公司现金流量表，经财季分解",
                 "最近完整可得已披露财季。使用全球集团口径。由这两项之差得到的企业当期覆盖额仍需计入融资租赁本金和其他合同现金流，远期资金缺口留待识别。",
                 "https://www.sec.gov/edgar/search/", step=1, kind="column")

    construction = sources / "fed074_figure2_digitized.csv"
    if construction.exists():
        rows = read_csv(construction)
        observed("F15b", 3, "数据中心项目入列速度与结构投资管线", "十亿美元", [row["quarter"] for row in rows], [
            (label, color, [num(row[key]) for row in rows], dash)
            for key, label, color, dash in [
                ("inflow_2x_usd_bn_saar", "入列为2倍", BLUE, "dash"),
                ("inflow_1x_usd_bn_saar", "入列为1倍", RED, "dash_dot"),
                ("inflow_025x_usd_bn_saar", "入列为0.25倍", SKY, "long_dash"),
            ]
        ], "FEDS 2026-074 图2，研究者读图",
                 "数据中心建设季调折年额。作者设置项目入列三种速度，历史重合部分使用同一案例曲线。数值为公开图的估读。",
                 "https://www.federalreserve.gov/econres/feds/files/2026074pap.pdf", step=4)

    imf_file = sources / "imf_box12_us_gdp_digitized.csv"
    if imf_file.exists():
        rows = read_csv(imf_file)
        observed("F16b", 3, "IMF综合情景中的美国实际GDP水平差", "%", [row["year"] for row in rows], [
            (label, color, [num(row[key]) for row in rows], dash)
            for key, label, color, dash in [
                ("A_strong_payoffs_level_pct", "较高AI回报", BLUE, "dash"),
                ("B_capacity_constraints_level_pct", "供给约束", SKY, "dash_dot"),
                ("C_market_correction_level_pct", "市场调整", DARK_RED, "long_dash"),
            ]
        ], "IMF 2026年10月WEO Box 1.2 图1.2.1美国面板，研究者读图",
                 "GDP相对IMF自身基准的水平差。市场调整结合生产率预期、投资与金融冲击，供给约束和回报情景各采用独立假设。",
                 "https://www.imf.org/-/media/files/publications/weo/2026/october/english/text.pdf", step=1)
    return observations


def scale_axis(figure):
    values = [value for curve in figure.curves for value in curve.points if value is not None]
    if not values:
        raise ValueError(f"{figure.chart_id} 无数值")
    low, high = min(min(values), 0), max(max(values), 0)
    step_size = (high - low) / 6
    magnitude = 10 ** math.floor(math.log10(step_size)) if step_size else 1
    choices = (1, 2, 2.5, 5, 10)
    step = next(number * magnitude for number in choices if number * magnitude >= step_size)
    lower = math.floor(low / step + 1e-12)
    upper = math.ceil(high / step - 1e-12)
    if upper == lower:
        upper += 1
    digits = max(0, int(-math.floor(math.log10(step))))
    if not math.isclose(step * 10**digits, round(step * 10**digits)):
        digits += 1
    return lower * step, upper * step, step, digits, [i * step for i in range(lower, upper + 1)]


DASH_ARRAY = {"solid": "", "dash": "8 4", "dash_dot": "8 3 2 3", "long_dash": "14 5"}
SVG_CSS = """
svg[data-report-chart] {background:#fff; font:14.11px Arial,"Microsoft YaHei","Noto Sans CJK SC","PingFang SC",sans-serif; font-variant-numeric:tabular-nums}
svg[data-report-chart] text {fill:#003296; font-size:14.11px; font-weight:400}
svg[data-report-chart] [data-chart-role=title] {font-size:16.93px; text-anchor:middle; font-weight:400}
svg[data-report-chart] [data-chart-role=axis],svg[data-report-chart] [data-chart-role=tick] {stroke:#5B9BD5;stroke-width:1.32;fill:none}
"""


def get_svg(figure):
    low, high, _, digits, ticks = scale_axis(figure)
    widest_tick = max(len(f"{tick:.{digits}f}") for tick in ticks)
    left = max(12 + widest_tick * 8, 10 + len(figure.unit) * 8)
    top, right, bottom = 85, (549 if figure.x_suffix else 595), 375

    def xcoord(index):
        if figure.kind == "column":
            return left + (right - left) * (index + 0.5) / len(figure.labels)
        return left + (right - left) * index / max(len(figure.labels) - 1, 1)

    def ycoord(value):
        return top + (high - value) * (bottom - top) / (high - low)

    def line(x1, y1, x2, y2, role, optional=""):
        return (f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" '
                f'data-chart-role="{role}" {optional}/>')

    def number_x(value):
        return left + (right - left) * (value - figure.labels[0]) / (figure.labels[-1] - figure.labels[0])

    chunks = [
        f'<svg xmlns="http://www.w3.org/2000/svg" data-report-chart="" viewBox="0 0 600 400" role="img" aria-label="{escape(figure.title)}">',
        '<rect width="600" height="400" fill="#fff"/>',
        f'<text x="300" y="19" data-chart-role="title">{escape(figure.title)}</text>',
    ]
    widths = [sum(14.11 if ord(ch) > 127 else 8 for ch in curve.label) + 35 for curve in figure.curves]
    gaps = max(0, len(widths) - 1)
    legend_gap = min(15, max(0, (584 - sum(widths)) / max(1, gaps)))
    start = (600 - sum(widths) - legend_gap * gaps) / 2
    for i, curve in enumerate(figure.curves):
        dash = DASH_ARRAY[curve.dash]
        if figure.kind == "column":
            chunks.append(f'<rect x="{start:.2f}" y="38" width="25" height="9" fill="{curve.color}"/>')
        else:
            chunks.append(line(start, 43, start + 25, 43, "legend",
                               f'stroke="{curve.color}" stroke-width="2.65" stroke-dasharray="{dash or "none"}"'))
        chunks.append(f'<text x="{start + 31:.2f}" y="48">{escape(curve.label)}</text>')
        start += widths[i] + legend_gap
    axis_mid = left - 12 - max(len(f"{tick:.{digits}f}") for tick in ticks) * 4
    axis_mid = max(axis_mid, 8 + len(figure.unit) * 7.1)
    chunks.append(f'<text x="{axis_mid:.1f}" y="68" text-anchor="middle">{escape(figure.unit)}</text>')
    chunks.extend([line(left, bottom, right, bottom, "axis"), line(left, top, left, bottom, "axis")])
    for tick in ticks:
        ypos = ycoord(tick)
        chunks.append(line(left - 5, ypos, left, ypos, "tick"))
        chunks.append(f'<text x="{left - 10}" y="{ypos + 5:.1f}" text-anchor="end">{tick:.{digits}f}</text>')
    if figure.x_step:
        x_ticks = []
        value = figure.labels[0]
        while value <= figure.labels[-1]:
            x_ticks.append((number_x(value), f"{value:g}"))
            value += figure.x_step
        chunks.append(f'<text x="{right + 27}" y="{bottom + 19}" text-anchor="middle">{figure.x_suffix}</text>')
    else:
        x_ticks = [(xcoord(index), figure.labels[index]) for index in range(0, len(figure.labels), figure.step)]
    for xpos, label in x_ticks:
        chunks.append(line(xpos, bottom, xpos, bottom + 5, "tick"))
        label_x = max(4 + 0.5 * len(label) * 8.6, min(xpos, 596 - max(0.5 * len(label) * 8.6, 6)))
        chunks.append(f'<text x="{label_x:.1f}" y="{bottom + 19}" text-anchor="middle">{escape(label)}</text>')
    for curve_idx, curve in enumerate(figure.curves):
        if figure.kind == "column":
            count = len(figure.curves)
            cluster = (right - left) / len(figure.labels) * 0.76
            width = cluster / count
            for i, value in enumerate(curve.points):
                if value is None:
                    continue
                x = xcoord(i) - cluster/2 + curve_idx*width
                y = min(ycoord(0), ycoord(value))
                h = abs(ycoord(0) - ycoord(value))
                chunks.append(f'<rect x="{x:.2f}" y="{y:.2f}" width="{width:.2f}" height="{h:.2f}" fill="{curve.color}"/>')
            continue
        path = []
        continuity = False
        for i, value in enumerate(curve.points):
            if value is None:
                continuity = False
                continue
            command = "L" if continuity else "M"
            xpos = number_x(figure.labels[i]) if figure.x_step else xcoord(i)
            path.append(f"{command}{xpos:.3f},{ycoord(value):.3f}")
            continuity = True
        dash = DASH_ARRAY[curve.dash]
        d = " ".join(path)
        chunks.append(f'<path d="{d}" fill="none" stroke="{curve.color}" stroke-width="2.65" stroke-dasharray="{dash or "none"}" stroke-linejoin="round"/>')
    chunks.append("</svg>")
    return "".join(chunks)


PAGE_CSS = """
:root{font-family:"Microsoft YaHei","Noto Sans CJK SC","PingFang SC",Arial,sans-serif;color:#16293d;background:#f3f5f8}
*{box-sizing:border-box}body{margin:0}main,header>div{max-width:1330px;margin:auto;padding:0 16px}
header{background:#fff;border-bottom:1px solid #dbe3ed;padding:23px 0 16px}
h1{margin:0 0 16px;font-size:25px;color:#003296}h2{font-size:18px;margin:22px 0 10px;color:#003296}
nav,.actions{display:flex;flex-wrap:wrap;gap:8px;align-items:center}nav{gap:16px}
nav>a,a{color:#003296}nav>a{font-size:14px}.actions{margin-top:13px}
.cards{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
body.single .cards{grid-template-columns:minmax(0,1fr)}body.single article{width:100%;max-width:775px}
article{padding:9px 6px 10px;background:#fff;border:1px solid #dbe3ed;border-radius:5px;min-width:0}
figure{margin:0}svg{display:block;width:100%;height:auto}article .actions,details{padding:0 9px}
button{background:#fff;border:1px solid #aabfd8;color:#003296;font:inherit;font-size:13px;padding:5px 10px;border-radius:4px;cursor:pointer}
button:focus-visible,summary:focus-visible,a:focus-visible{outline:2px solid #003296;outline-offset:2px}
article .build-note{margin:0 9px 5px;font-size:12px;color:#003296;line-height:1.5}
article .shock-note{margin:4px 9px 8px;font-size:13px;color:#16293d;line-height:1.45}
details{margin:7px 0 2px;font-size:13px;color:#30465a}summary{cursor:pointer}details p{margin:7px 0}
[role=status]{margin-left:4px;color:#003296;font-size:13px}
footer{height:24px}
@media(max-width:760px){.cards{grid-template-columns:1fr}main,header>div{padding:0 9px}}
"""


EXPORT_JS = r"""
const charts = [...document.querySelectorAll('article')];
const status = document.getElementById('status');
const encoder = new TextEncoder();
const pngSignature = new Uint8Array([137,80,78,71,13,10,26,10]);
const crcTable = Uint32Array.from({length:256},(_,i)=>{
  for(let k=0;k<8;k++) i=i&1?(0xedb88320^(i>>>1)):i>>>1;
  return i>>>0;
});
function crc32(bytes){
  let c=0xffffffff;
  for(const b of bytes) c=crcTable[(c^b)&255]^(c>>>8);
  return (c^0xffffffff)>>>0;
}
async function at300dpi(blob){
  const input=new Uint8Array(await blob.arrayBuffer());
  const density=new Uint8Array(21), view=new DataView(density.buffer);
  view.setUint32(0,9);
  density.set(encoder.encode('pHYs'),4);
  view.setUint32(8,11811);view.setUint32(12,11811);density[16]=1;
  view.setUint32(17,crc32(density.subarray(4,17)));
  const inputView=new DataView(input.buffer);
  const pieces=[pngSignature];
  for(let i=8;i<input.length;){
    const len=inputView.getUint32(i)+12;
    const kind=String.fromCharCode(...input.subarray(i+4,i+8));
    if(kind!=='pHYs') pieces.push(input.subarray(i,i+len));
    if(kind==='IHDR') pieces.push(density);
    i+=len;
  }
  return new Blob(pieces,{type:'image/png'});
}
async function render(card){
  await document.fonts.ready;
  const svg=card.querySelector('svg'), copy=svg.cloneNode(true);
  copy.setAttribute('width','1417');copy.setAttribute('height','945');
  const originals=[svg,...svg.querySelectorAll('*')], copies=[copy,...copy.querySelectorAll('*')];
  let keys=['font-family','font-size','font-weight','fill','stroke','stroke-width','text-anchor','font-variant-numeric'];
  originals.forEach((node,i)=>{
    const style=getComputedStyle(node);
    keys.forEach(k=>copies[i].style.setProperty(k,style.getPropertyValue(k)));
  });
  const source=new XMLSerializer().serializeToString(copy);
  const url=URL.createObjectURL(new Blob([source],{type:'image/svg+xml;charset=utf-8'}));
  try{
    const image=new Image();
    image.src=url;
    await image.decode();
    const canvas=document.createElement('canvas');
    canvas.width=1417;canvas.height=945;
    const ctx=canvas.getContext('2d');
    ctx.fillStyle='#fff';ctx.fillRect(0,0,1417,945);
    ctx.drawImage(image,0,0,1417,945);
    const png=await new Promise((resolve,reject)=>canvas.toBlob(b=>b?resolve(b):reject(new Error('无法生成图片')),'image/png'));
    return await at300dpi(png);
  }finally{URL.revokeObjectURL(url);}
}
function save(blob,name){
  const url=URL.createObjectURL(blob), link=document.createElement('a');
  link.href=url;link.download=name;
  document.body.append(link);link.click();link.remove();
  setTimeout(()=>URL.revokeObjectURL(url),1500);
}
function nameFor(card){
  const title=card.querySelector('svg').getAttribute('aria-label').replace(/[\\/:*?"<>|]/g,'-');
  return card.id+' '+title+'.png';
}
function storedZip(entries){
  const chunks=[], directory=[];
  let offset=0, directorySize=0;
  const allocate=n=>{const bytes=new Uint8Array(n);return {bytes,view:new DataView(bytes.buffer)};};
  for(const entry of entries){
    const name=encoder.encode(entry.name);
    const checksum=crc32(entry.data), size=entry.data.length;
    const local=allocate(30), cent=allocate(46);
    local.view.setUint32(0,0x04034b50,true);local.view.setUint16(4,20,true);
    local.view.setUint16(6,2048,true);local.view.setUint16(12,33,true);
    local.view.setUint32(14,checksum,true);local.view.setUint32(18,size,true);
    local.view.setUint32(22,size,true);local.view.setUint16(26,name.length,true);
    cent.view.setUint32(0,0x02014b50,true);cent.view.setUint16(4,20,true);
    cent.view.setUint16(6,20,true);cent.view.setUint16(8,2048,true);cent.view.setUint16(14,33,true);
    cent.view.setUint32(16,checksum,true);cent.view.setUint32(20,size,true);
    cent.view.setUint32(24,size,true);cent.view.setUint16(28,name.length,true);
    cent.view.setUint32(42,offset,true);
    chunks.push(local.bytes,name,entry.data);directory.push(cent.bytes,name);
    offset+=30+name.length+size;directorySize+=46+name.length;
  }
  const end=allocate(22);
  end.view.setUint32(0,0x06054b50,true);end.view.setUint16(8,entries.length,true);
  end.view.setUint16(10,entries.length,true);end.view.setUint32(12,directorySize,true);
  end.view.setUint32(16,offset,true);
  return new Blob([...chunks,...directory,end.bytes],{type:'application/zip'});
}
document.querySelector('#layout').onclick=e=>{
  const single=document.body.classList.toggle('single');
  e.currentTarget.setAttribute('aria-pressed',String(single));
  e.currentTarget.textContent=single?'双列显示':'单列显示';
};
document.querySelector('#all').onclick=async e=>{
  const button=e.currentTarget;
  button.disabled=true;status.textContent='正在生成图表';
  try{
    const files=[];
    for(const card of charts) files.push({name:nameFor(card),data:new Uint8Array(await (await render(card)).arrayBuffer())});
    save(storedZip(files),'AI资本开支图集.zip');
    status.textContent='批量下载已生成';
  }catch(error){status.textContent='批量下载失败。'+error.message;}
  finally{button.disabled=false;}
};
for(const card of charts){
  const result=card.querySelector('[role=status]');
  card.querySelector('[data-download]').onclick=async()=>{
    try{save(await render(card),nameFor(card));result.textContent='下载已生成';}
    catch(error){result.textContent='下载失败。'+error.message;}
  };
  card.querySelector('[data-copy]').onclick=async()=>{
    try{
      if(!navigator.clipboard?.write||!window.ClipboardItem) throw new Error('当前浏览器未开放图片剪贴板。可使用下载 PNG。');
      await navigator.clipboard.write([new ClipboardItem({'image/png':render(card)})]);
      result.textContent='已复制图片';
    }catch(error){result.textContent='复制失败。'+error.message;}
  };
}
"""


def write_gallery(data_dir, filename, *, parameter_version=None, generated_at=None):
    specs = figures(data_dir)
    version, timestamp, financing = chart_build_metadata(data_dir, parameter_version, generated_at)
    build_note = (f"静态快照 · 参数版本 {escape(version)} · 生成 {escape(timestamp)}"
                  ' · 刷新 <code>python rebuild.py</code>')
    menu = "".join(f'<a href="#{anchor}">{group}</a>' for group, anchor in GROUPS)
    sections = []
    for i, (name, anchor) in enumerate(GROUPS):
        cards = []
        for figure in (spec for spec in specs if spec.group == i):
            source = escape(figure.source)
            if figure.link:
                source = f'<a href="{escape(figure.link, quote=True)}">{source}</a>'
            shock = finance_shock_note(figure, financing)
            shock_markup = f'<p class="shock-note">{escape(shock)}</p>' if shock else ""
            cards.append(
                f'<article id="{figure.chart_id}" data-parameter-version="{escape(version, quote=True)}">'
                f'<p class="build-note">{build_note}</p>{shock_markup}<figure>{get_svg(figure)}</figure>'
                '<div class="actions"><button data-download>下载 PNG</button>'
                '<button data-copy>复制图片</button><span role="status"></span></div>'
                f'<details><summary>来源与口径</summary><p>{source}</p><p>{escape(figure.note)}</p></details></article>'
            )
        sections.append(f'<section id="{anchor}"><h2>{name}</h2><div class="cards">{"".join(cards)}</div></section>')
    markup = (
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>AI资本开支减速对美国经济的影响 · 图集</title>'
        f'<style>{SVG_CSS}{PAGE_CSS}</style><body>'
        '<header><div><h1>AI资本开支减速对美国经济的影响</h1>'
        f'<nav aria-label="图集章节">{menu}</nav>'
        '<div class="actions"><button id="layout" aria-pressed="false">单列显示</button>'
        '<button id="all">下载全部 PNG</button><span id="status" role="status"></span></div></div></header>'
        f'<main>{"".join(sections)}</main><footer></footer><script>{EXPORT_JS}</script></body></html>'
    )
    Path(filename).write_text(markup, encoding="utf-8")


def write_native_units(chart, unit, left, x_suffix):
    units = iter([(x_suffix, 0.92, 0.94), (unit, left, 0.188)]
                 if x_suffix else [(unit, left, 0.188)])

    def write_label(self, _units, _visible):
        unit, x, y = next(units)
        self._xml_start_tag("c:dispUnits")
        self._xml_empty_tag("c:custUnit", [("val", 1)])
        self._xml_start_tag("c:dispUnitsLbl")
        self._xml_start_tag("c:layout")
        self._xml_start_tag("c:manualLayout")
        for key, value in (("xMode", "edge"), ("yMode", "edge"), ("x", x), ("y", y)):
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
        self._xml_start_tag("a:rPr", [("lang", "zh-CN"), ("sz", 800)])
        self._xml_start_tag("a:solidFill")
        self._xml_empty_tag("a:srgbClr", [("val", BLUE[1:])])
        self._xml_end_tag("a:solidFill")
        self._xml_empty_tag("a:latin", [("typeface", "Arial")])
        self._xml_empty_tag("a:ea", [("typeface", FONT)])
        self._xml_end_tag("a:rPr")
        self._xml_data_element("a:t", unit)
        for tag in ("a:r", "a:p", "c:rich", "c:tx", "c:dispUnitsLbl", "c:dispUnits"):
            self._xml_end_tag(tag)

    chart._write_disp_units = MethodType(write_label, chart)


def append_charts(workbook, data_dir, formula_ref=None, *, parameter_version=None, generated_at=None):
    """Append visible charts and resolve quarterly, annual and threshold metrics through formula_ref."""
    version, timestamp, financing = chart_build_metadata(data_dir, parameter_version, generated_at)
    live_frequencies = {"quarterly", "annual", "threshold"}
    number_font = {"name": "Arial", "size": 8, "color": BLUE, "rotation": 0}
    legend_font = {"name": FONT, "size": 8, "color": BLUE}
    axis_line = {"color": AXIS, "width": 0.75}
    head = workbook.add_format({"font_name": FONT, "bold": True, "font_color": "#FFFFFF", "bg_color": BLUE})
    display = workbook.add_format({"font_name": "Arial", "num_format": "0.0000"})
    build_style = workbook.add_format({
        "font_name": FONT, "font_color": BLUE, "bg_color": "#EEF3FA",
        "text_wrap": True, "valign": "vcenter",
    })
    manifest = workbook.add_worksheet("图表来源")
    manifest.hide_gridlines(2)
    manifest.set_zoom(100)
    manifest.set_column("A:A", 10)
    manifest.set_column("B:B", 60)
    manifest.set_column("C:C", 48)
    manifest.set_column("D:D", 120)
    manifest.set_column("E:E", 17)
    manifest.set_column("F:G", 39)
    manifest.set_column("H:H", 106)
    manifest.write_row(0, 0, (
        "图表编号", "标题", "来源", "口径", "计算状态", "参数版本", "生成时间", "冲击条件"
    ), head)

    for manifest_row, figure in enumerate(figures(data_dir), 1):
        curve_count = len(figure.curves)
        n = len(figure.labels)
        sheet = workbook.add_worksheet(figure.chart_id)
        sheet.hide_gridlines(2)
        sheet.set_zoom(100)
        sheet.freeze_panes(1, 1)
        sheet.set_column(0, 0, 12)
        sheet.set_column(1, curve_count, 15)
        sheet.write_row(0, 0, ["观测期", *[curve.label for curve in figure.curves]], head)
        sheet.write_column(1, 0, figure.labels)
        cat_col = 0
        labels = figure.labels
        if figure.step > 1 and not figure.x_step:
            cat_col = curve_count + 1
            labels = [label if i % figure.step == 0 else "" for i, label in enumerate(labels)]
            sheet.write(0, cat_col, "图上刻度", head)
            sheet.set_column(cat_col, cat_col, 12)
            sheet.write_column(1, cat_col, labels)
        if figure.frequency == "historical":
            raw_col = curve_count + 10
            for offset, curve in enumerate(figure.curves):
                sheet.set_column(raw_col + offset, raw_col + offset, 16)
                sheet.write(0, raw_col + offset, curve.label + "原值", head)
                for i, raw_row in enumerate(curve.rows, 1):
                    val = num(raw_row[curve.metric])
                    if val is None:
                        sheet.write_formula(i, raw_col + offset, "=NA()", display, "#N/A")
                    else:
                        sheet.write_number(i, raw_col + offset, val, display)

        chart_type = {"type": "scatter", "subtype": "straight"} if figure.x_step else {"type": figure.kind}
        chart = workbook.add_chart(chart_type)
        live = formula_ref is not None and figure.frequency in live_frequencies
        width, height = 4320000 / 9525, 2880000 / 9525
        chart.set_size({"width": width, "height": height})
        pixel_position = sheet._position_object_emus

        def exact_position(self, col, row, x, y, _w, _h, anchor, original=pixel_position):
            return original(col, row, x, y, width, height, anchor)

        sheet._position_object_emus = MethodType(exact_position, sheet)
        chart.show_blanks_as("gap")
        chart.show_na_as_empty_cell()
        for col, curve in enumerate(figure.curves, 1):
            for i, (val, row) in enumerate(zip(curve.points, curve.rows), 1):
                if val is None:
                    sheet.write_formula(i, col, "=NA()", display, "#N/A")
                    continue
                ref = None
                if figure.frequency == "historical":
                    curr_cell = xl_rowcol_to_cell(i, raw_col + col - 1)
                    prior_cell = xl_rowcol_to_cell(i - 4, raw_col + col - 1)
                    ref = f"100*({curr_cell}/{prior_cell}-1)"
                elif live:
                    ref = formula_ref(figure.frequency, row, curve.metric)
                    if not ref:
                        raise ValueError(f"{figure.chart_id} 缺少联动公式 {curve.metric} {row}")
                if ref:
                    sheet.write_formula(i, col, "=" + ref.lstrip("="), display, val)
                else:
                    sheet.write_number(i, col, val, display)
            style = {"fill": {"color": curve.color}, "border": {"none": True}, "gap": 32} if figure.kind == "column" else {
                "line": {"color": curve.color, "width": 1.5, "dash_type": curve.dash}, "marker": {"type": "none"}
            }
            chart.add_series({
                "name": [figure.chart_id, 0, col],
                "name_data": [curve.label],
                "categories": [figure.chart_id, 1, cat_col, n, cat_col],
                "categories_data": labels,
                "values": [figure.chart_id, 1, col, n, col],
                "values_data": curve.points,
                **style,
            })
        low, high, step, digits, _ = scale_axis(figure)
        x_axis = {
            "text_axis": True, "position_axis": "between" if figure.kind == "column" else "on_tick", "crossing": "min",
            "interval_unit": 1, "interval_tick": figure.step,
            "label_position": "low", "major_tick_mark": "outside",
            "major_gridlines": {"visible": False}, "num_font": number_font, "line": axis_line,
        }
        y_axis = {
            "crossing": 0 if figure.kind == "column" else "min", "min": low, "max": high, "major_unit": step,
            "num_format": "0" + "." * bool(digits) + "0" * digits, "num_format_linked": False,
            "major_tick_mark": "outside", "major_gridlines": {"visible": False},
            "num_font": number_font, "line": axis_line,
        }
        if live:
            # Spreadsheet perturbations can exceed the original data domain.
            for key in ("min", "max", "major_unit"):
                y_axis.pop(key)
        if figure.x_step:
            x_axis.update({
                "text_axis": False, "min": figure.labels[0], "max": figure.labels[-1],
                "major_unit": figure.x_step, "num_format": "0", "position": "bottom",
            })
            y_axis["position"] = "left"
        chart.set_x_axis(x_axis)
        chart.set_y_axis(y_axis)
        write_native_units(chart, figure.unit, 0.018, figure.x_suffix)
        chart.set_title({
            "name": figure.title,
            "name_font": {"name": FONT, "size": 9.6, "color": BLUE, "bold": False},
        })
        chart.set_legend({"position": "top", "font": legend_font})
        chart.set_chartarea({"border": {"none": True}, "fill": {"color": "#FFFFFF"}})
        chart.set_plotarea({"border": {"none": True}, "fill": {"color": "#FFFFFF"},
                            "layout": {"x": 0.15, "y": 0.26, "width": 0.77 if figure.x_step else 0.805, "height": 0.655}})
        display_col = curve_count + 2
        refresh = "工作簿已联动，HTML和CSV执行 python rebuild.py 刷新" if live else "刷新执行 python rebuild.py"
        status = "表内公式联动" if live else "静态快照"
        sheet.merge_range(0, display_col, 0, display_col + 7, f"{status} · {refresh}", build_style)
        sheet.merge_range(1, display_col, 1, display_col + 7,
                          f"参数版本 {version} · 生成 {timestamp}", build_style)
        sheet.set_row(0, 20)
        sheet.set_row(1, 21)
        shock = finance_shock_note(figure, financing)
        chart_row = 2
        if shock:
            sheet.merge_range(2, display_col, 3, display_col + 7, shock, build_style)
            chart_row = 4
        sheet.insert_chart(chart_row, display_col, chart)
        manifest.write_row(manifest_row, 0, [
            figure.chart_id, figure.title, figure.source, figure.note, status, version, timestamp, shock,
        ])
        if figure.link:
            manifest.write_url(manifest_row, 2, figure.link, string=figure.source)


if __name__ == "__main__":
    import argparse
    import xlsxwriter

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data_dir", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    write_gallery(args.data_dir, args.output_dir / "图集.html")
    with xlsxwriter.Workbook(args.output_dir / "图表.xlsx") as wb:
        append_charts(wb, args.data_dir)
