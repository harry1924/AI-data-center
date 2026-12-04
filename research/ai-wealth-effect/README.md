# AI股票财富效应独立研究

研究版本 **WEALTH-20261204-v1**（Excel与图集同时打印参数和输入摘要哈希），资料截至2026年12月4日。本专题基于经独立审阅的CAPEX提交 `10e932a310d3519e29af8326a94533ca91b22d38`，分别计算全体美国居民上市股权和可归因AI部分的财富消费。2026Q3股权即时估计，2026Q4市场数据截至美东12月3日。研究模型给出条件核算结果。

## 阅读和复算

| 内容 | 入口 |
|---|---|
| 中文报告和一页摘要 | [研究报告](reports/AI股票财富效应_研究报告.md) · [摘要](reports/一页结论.md) |
| 可编辑Excel及统一离线HTML | [测算底稿](reports/AI股票财富效应_测算底稿.xlsx) · [统一图集](reports/AI股票财富效应_图集.html) |
| 连续季度和日历年 | [2022Q1–2026Q4](data/quarterly.csv) · [年度](data/annual.csv) · [2010起模型输入](data/model_inputs.csv) |
| 证据和来源 | [股权与即时估计](data/metadata/equity_wealth_sources.md) · [宏观版本](data/macro/SOURCES.md) · [MPC证据表](data/mpc_evidence.csv) · [外部估计与回测](reports/evidence.md) · [进口表](reports/PCE进口与国内增加值.md) |
| 参数及单位 | [冻结参数](data/parameters.json) · [参数与口径字典](data/metadata/param_dictionary.md) |
| 旧结果桥接、四季度对照和压力模型 | [桥接](data/bridge.csv) · [初始化](data/initial_conditions.csv) · [时滞与回撤](data/timing_profiles.csv) · [CAPEX回接](data/capex_reconnect.csv) |
| 审核与哈希 | [12项验收表](ACCEPTANCE.md) · [实测日志](qa/) · [SHA256清单](SHA256SUMS.txt) |

从仓库根目录执行以下命令。相邻CAPEX目录提供旧情景和原始BEA矩阵。支持Python 3.11+。确切依赖见 `requirements.txt`。全量模型、源序列核对、CSV和图集生成可使用冻结文件离线运行。

```bash
python -m pip install -r research/ai-wealth-effect/requirements.txt
cd research/ai-wealth-effect
sha256sum -c SHA256SUMS.txt
python rebuild.py
```

单独复现旧版用 `python scripts/reproduce_prior.py`。它在临时目录安全解包原快照，执行原脚本并核对两个精确增长数字和一个近似GDP水平。旧版重跑和专题模型均保留原始资料。重新获取现版源数据使用 [市场和SEC下载脚本](scripts/fetch_equity_source_extracts.py)。更新应先在另一个目录核验版本差异。

Excel蓝灰表格保留可编辑参数和原生公式。中心季度和年度结果随公式重算，图数据与图表同页。低高、CAPEX回接和桥接的非中心情景从Python重新生成。HTML是自包含图集，下载后能离线打开。剪贴板复制取决于浏览器对本地页的权限，PNG单图和批量下载可独立使用。
