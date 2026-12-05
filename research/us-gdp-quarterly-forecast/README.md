# 美国实际GDP季度预测

版本 **GDP-20261205-v1**。资料截至北京时间2026年12月5日，市场数据可包括美东12月4日完整交易。预测2026Q4-2029Q4。2026Q3为最新已公布实际GDP。

| 交付 | 文件 |
|---|---|
| 研究结论 | [研究报告](reports/美国季度实际GDP预测_研究报告.md) · [一页核心结论](reports/一页结论.md) |
| 图及底稿 | [统一离线HTML](reports/美国季度实际GDP预测_图集.html) · [Excel底稿](reports/美国季度实际GDP预测_测算底稿.xlsx) · [高清PNG](reports/美国季度实际GDP预测_高清图.zip) |
| 预测数据 | [季度](data/quarterly.csv) · [年度](data/annual.csv) · [支出明细](data/expenditure.csv) · [AI分解](data/ai_decomposition.csv) |
| 不确定性 | [年度区间](data/annual_intervals.csv) · [支出模型回测](data/model_backtest_summary.csv) · [初发GDP与SPF回测](data/external/realtime_gdp_accuracy.csv) |
| 输入与核算 | [政策和经济条件](data/assumptions.csv) · [模型参数](data/parameters.json) · [外部预测](data/external.csv) · [模型说明](MODEL.md) |
| 验收 | [审阅索引](ACCEPTANCE.md) · [日志和独立核算](qa/) · [SHA256](SHA256SUMS.txt) |

从本目录执行。相邻已提交的财富专题及CAPEX目录须保留，脚本复用其中的冻结输入和口径。

```bash
python -m pip install -r requirements.txt
sha256sum -c SHA256SUMS.txt
python rebuild.py
```

供审阅者从GitHub下载HTML后离线打开。浏览器本地剪贴板权限因平台而异，PNG下载和批量下载可独立使用。

Excel原生图以Microsoft Excel的图形支持为目标。已用LibreOffice清缓存复核公式值。其PDF渲染会把部分缺值画成零，并省略部分格式。精确图形以离线HTML为准，桌面Microsoft Excel渲染未在本环境实测。
