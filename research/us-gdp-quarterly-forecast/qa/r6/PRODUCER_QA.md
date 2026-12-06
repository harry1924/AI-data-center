# R6 制作核验

最终HTML逐图检查默认视图的坐标、字号、映射和文本边界。切换测试覆盖历史股票范围、AI投资聚焦、六档CAPEX、两种旧股票响应和新美股13档。用Chromium实际执行剪贴板、单图PNG和全部PNG下载。源文件中不再使用旧橙、紫、绿及旧GDP蓝、灰作为系列色。 [运行记录](producer.log) · [图表系列与线型](../../reports/chart_series_styles.csv)

最终原生Excel以LibreOffice实际打开并导出96页PDF。36张原生图逐图与导出的浏览器PNG并排核对。G13e使用两组原生XY轴，轴范围分别为±24万亿美元、±180十亿美元，零点对齐。原生图标默认+10%读数，全部13档在可编辑源列中保留，HTML可切换。LibreOffice对若干既有季度堆叠图仍会拆行显示年份刻度，保留类别轴以确保堆叠柱完整。Microsoft Excel原生渲染未实测。 [实际PDF页码](producer_calc_pages.log)

所有139份旧数据CSV逐字节保持一致。两个新增美股CSV另存，未重跑旧情景。 [美股新情景数值核验](../us_listed_wealth_validation.log)

```bash
python scripts/wealth_response.py --us-listed-only
python scripts/chart_delivery.py
python qa/chart_preflight.py --png-zip reports/美国季度实际GDP预测_高清图.zip
```
