"""R4 presentation metadata, kept separate from research formulas and values."""
from copy import deepcopy
import re

BLUE = "#003296"
RED = "#E65F5F"
LIGHT_BLUE = "#64D7FF"
PINK = "#FAD5D5"
SKY = "#00AAEB"
DARK_RED = "#9E0000"
GREY = "#B8BEC6"
AXIS = "#5B9BD5"
CHINESE_FONT = "Microsoft YaHei"
LATIN_FONT = "Arial"

SCENARIO = {
    "基准": (BLUE, "circle"),
    "仅分摊": (RED, "square"),
    "仅提速": (LIGHT_BLUE, "triangle"),
    "联合": (PINK, "diamond"),
}

STYLES = {
    "P02": ("数据中心归因输电成本与承担额", "十亿美元", [BLUE, RED], None),
    "P03": ("年度电费成本桥", "百万美元", [GREY, BLUE, LIGHT_BLUE, RED], None),
    "P04": ("用电负荷率与单位电费", "美元/MWh", [BLUE, RED], None),
    "P05": ("数据中心公司的披露收益率", "%", [BLUE, SKY, RED, DARK_RED],
            ["DLR全球预计NOI/投入", "DLR美洲预计NOI/投入", "EQIX成熟现金毛利/原值", "EQIX扩张现金毛利/原值"]),
    "P06": ("电费转付率与机房现金回报", "%", [BLUE, RED], None),
    "P07": ("GPU出租率与现金回报", "%", [BLUE, RED, DARK_RED, SKY, PINK],
            ["原经营", "新经营", None, "原扣设备回收准备", "新扣设备回收准备"]),
    "P08": ("较基准的累计投资差额", "百万美元", None, None),
    "P09": ("园区累计经营现金", "百万美元", None, None),
    "P10": ("俄亥俄旧费率与月峰值", "百万美元/年", [BLUE, RED], ["含需量保底（125MW合同）", "仅按月峰值反事实"]),
}

MODEL_CASES = {"P03", "P04", "P06", "P07", "P08", "P09"}
CHAPTERS = {
    "P02": "归因与成本", "P03": "归因与成本", "P04": "归因与成本",
    "P05": "收益与转付", "P06": "收益与转付", "P07": "收益与转付",
    "P08": "投资与现金流", "P09": "投资与现金流", "P10": "投资与现金流",
}
ENROLLED = "https://www.govinfo.gov/content/pkg/BILLS-119hr2347enr/pdf/BILLS-119hr2347enr.pdf"
RATE_BOOK = "https://www.aepohio.com/lib/docs/ratesandtariffs/Ohio/December_2026_Ohio_Power_Tariff_Book.pdf#page=155"
DLR = "https://www.sec.gov/Archives/edgar/data/1494877/000110465926120710/dlr-20260930x10q.htm"

SOURCE_URLS = {
    "P02": ["https://www.nature.com/articles/s41560-026-02163-x", "https://doi.org/10.5281/zenodo.23019736"],
    "P05": ["https://investor.digitalrealty.com/financials/quarterly-results",
            "https://investor.equinix.com/financial-information/financial-results"],
    "P03": [ENROLLED, RATE_BOOK], "P04": [RATE_BOOK], "P06": [DLR, ENROLLED],
    "P07": ["https://www.sec.gov/Archives/edgar/data/1769628/000176962826000104/crwv-20251231.htm"],
    "P08": [ENROLLED, "https://www.sec.gov/Archives/edgar/data/1878848/000187884826000066/iren-20260930.htm"],
    "P09": [DLR, "https://www.sec.gov/Archives/edgar/data/2097508/000118518526004814/bldcs4a5101326.htm"],
    "P10": [RATE_BOOK],
}
CONCLUSIONS = {
    "P02": "2025 年四个样本电网的归因输电成本高于数据中心承担额。2021 年缺 CAISO 记录，合计留空。",
    "P03": "同项目同服务口径下，原年度电费加抵扣后净增等于新年度电费。",
    "P04": "既有需量保底使低电量负荷率下的单位电费更高。",
    "P05": "开发预测、成熟资产与扩张资产使用各自披露的分子和分母。",
    "P06": "电费转付率越高，开发商的现金收益降幅越小。",
    "P07": "年度设备回收缺口在法前已存在，电费转付扩大了缺口。",
    "P08": "融资和通电时点改变项目分季度支出，图示为相对基准的累计差额。",
    "P09": "通电验收后出租率爬坡改变现金积累。",
    "P10": "在合同 125 MW 的既有费率算例中，需量保底使低月峰区间的应付分项保持平缓。",
}


def styled_charts(model):
    """Copy chart records and apply appearance metadata without changing their data."""
    charts = deepcopy(model["charts"])
    for chart in charts:
        key = chart["id"]
        title, unit, palette, names = STYLES[key]
        original_title = chart["title"]
        chart["axis_context"] = chart["x_title"]
        chart["title"] = title
        chart["display_unit"] = unit
        chart["chapter"] = CHAPTERS[key]
        chart["conclusion"] = CONCLUSIONS[key]
        chart["links"] = SOURCE_URLS.get(key, [])
        chart["x_title"] = ""
        if key in MODEL_CASES:
            capacity = re.match(r"[0-9.]+MW IT", original_title)
            case = capacity.group() if capacity else "100MW IT"
            chart["title"] += f"（{case}条件测算）"
        if key == "P07":
            details = re.search(r"（(.+)）", original_title)
            chart["device_basis"] = details.group(1) if details else ""
        if key == "P02":
            chart["tick_labels"] = chart["labels"].copy()
            chart["tick_labels"][1] = "2021缺样本"
        if key in {"P04", "P06", "P07", "P10"}:
            suffix = "MW" if key == "P10" else "%"
            chart["tick_suffix"] = suffix
            chart["tick_labels"] = [f"{label}{suffix}" for label in chart["labels"]]
            if key == "P10":
                chart["tick_step"] = 2
        if key in {"P05", "P08", "P09"}:
            chart["tick_step"] = 2 if key == "P05" else 3
        for idx, series in enumerate(chart["series"]):
            series["raw_name"] = series["name"]
            if names and names[idx]:
                series["name"] = names[idx]
            if key in {"P08", "P09"}:
                series["color"], series["marker"] = SCENARIO[series["raw_name"]]
                series["dash"] = True
            else:
                series["color"] = palette[idx]
                series["dash"] = key == "P05" and idx <= 1
                if key == "P07" and idx == 4 and chart["device_basis"]:
                    series["name"] = f'新扣准备（{chart["device_basis"]}）'
                if key == "P07" and idx in {3, 4}:
                    series["dash"] = True
                    series["marker"] = "square" if idx == 3 else "diamond"
                if key == "P10" and idx == 1:
                    series["dash"] = True
    return charts
