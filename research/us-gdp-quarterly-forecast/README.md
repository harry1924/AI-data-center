# 美国实际GDP季度预测

模型版本 **GDP-20261206-r4**，图集为R4修订版。资料截至北京时间2026年12月6日，市场数据可包括美东12月4日完整交易。预测2026Q4-2029Q4。2026Q3为最新已公布实际GDP。

| 交付 | 文件 |
|---|---|
| 研究结论 | [研究报告](reports/美国季度实际GDP预测_研究报告.md) · [一页核心结论](reports/一页结论.md) |
| 图及底稿 | [统一离线HTML](reports/美国季度实际GDP预测_图集.html) · [Excel底稿](reports/美国季度实际GDP预测_测算底稿.xlsx) · [高清PNG](reports/美国季度实际GDP预测_高清图.zip) |
| 预测数据 | [季度](data/quarterly.csv) · [年度](data/annual.csv) · [支出明细](data/expenditure.csv) · [AI季度桥](data/quarterly_ai_bridge.csv) · [AI年度桥](data/annual_ai_bridge.csv) · [额外冲击](data/ai_shock_annual.csv) · [24组压力](data/ai_stress_annual.csv) · [规格敏感性](data/ai_gdp_sensitivity.csv) |
| R4即时估计 | [四季度复审](R4_Q4_REASSESSMENT.md) · [高频数据与外部即时估计](reports/R4_HIGH_FREQUENCY_EVIDENCE.md) · [逐季和全年修订](data/r4_gdp_revision.csv) |
| AI投资增速敏感性 | [口径和两份绘图数据](data/CAPEX_SENSITIVITY_CHARTS.md) · [R5验收](qa/r5/) |
| 美股财富金额及全套配色 | [口径及新CSV](data/AI_WEALTH_RESPONSE.md) · [图ID-系列-颜色-线型](reports/chart_series_styles.csv) · [R6验收](qa/r6/) |
| 财富股价响应 | [历史双轴图数据](data/wealth_history_comparison.csv) · [年度响应](data/wealth_response_annual.csv) · [季度响应](data/wealth_response_quarterly.csv) · [口径和计算](data/AI_WEALTH_RESPONSE.md) |
| 财富历史图 | [连续季度数据](data/ai_wealth_history_charts.csv) · [行情和传导口径](data/AI_WEALTH_HISTORY_CHARTS.md) |
| 不确定性 | [年度历史误差幅度带](data/annual_intervals.csv) · [覆盖诊断](data/model_band_coverage.csv) · [支出模型回测](data/model_backtest_summary.csv) · [初发GDP与SPF回测](data/external/realtime_gdp_accuracy.csv) |
| 输入与核算 | [政策和经济条件](data/assumptions.csv) · [模型参数](data/parameters.json) · [外部预测](data/external.csv) · [模型说明](MODEL.md) |
| 验收 | [修订回应](REVISION_RESPONSE.md) · [审阅索引](ACCEPTANCE.md) · [本次R4收尾验收](qa/r4-final/QA.md) · [R4原核验](qa/r4/) · [R3图集核验](qa/r3/) · [R2独立复核](qa/r2/INDEPENDENT_REVIEW.md) · [融合版复核](qa/revision/INDEPENDENT_REVIEW.md) · [SHA256](SHA256SUMS.txt) |

从本目录执行。相邻已提交的财富专题及CAPEX目录须保留，脚本复用其中的冻结输入和口径。

```bash
python -m pip install -r requirements.txt
sha256sum -c SHA256SUMS.txt
python rebuild.py
```

供审阅者从GitHub下载HTML后离线打开。浏览器本地剪贴板权限因平台而异，PNG下载和批量下载可独立使用。重跑生成CSV、HTML和Excel，高清PNG包从同一HTML的批量按钮导出。完整离线重跑已验证CSV、HTML与Excel可复现。

Excel绘图保留原生可编辑数据。无观测格保留真实#N/A，兼容绘图辅助格在不可画位置留空。正式图形以已测的离线HTML为准。桌面Microsoft Excel渲染未在本环境实测。

[R7 图表配色表](reports/PALETTE_R7.md) · [R7 渲染与冻结验证](qa/r7/)

[PPT-R2 路演交付](ppt/README.md)提供 13 页原生 PPTX、[网页截图、文字可编辑的 PPTX](ppt/AI投资与美国GDP_研究路演_截图版.pptx) 及[同版 PDF](ppt/AI投资与美国GDP_研究路演_截图版.pdf)、直接导出 PDF、24 图 Excel 底稿及复核记录。
