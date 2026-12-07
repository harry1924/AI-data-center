# R4最终收尾验收

- 复现训练期持续性和混合权重。对2018年10月起点跨入2019年的次季训练标签作隔离。另用七个2019至2025年起点评价。当前生产系数单列。检验用八季增速中位数代理。
- 核对确认季度、年度、Q4联合敏感性、压力路径和AI8既有财富响应与独立复审提交逐字一致。
- 独立按持仓价格重估、实际折算和消费卷积复算两个范围的消费。使用这些经核对的消费差接入GDP引擎，两范围26条完整路径、338个季度结果复现。 [模型日志](model.log)
- 浏览器实际操作两种范围和两个选中冲击。验证历史说明、明细折叠、G13c两年同色读数、34张高清PNG导出及原生Excel与HTML数据。 [图集日志](../chart_producer_preflight.txt)
- LibreOffice实际导出终版Excel的90张工作表为90页PDF。目视复查G13a/b横轴四个完整年份、G13c/d百分比横轴及年度线、G14横轴与单位。增长桥明细单位保留在同Sheet可编辑数据，图上移除了拥挤的柱内读数。Microsoft Excel原生渲染未实测。 [Calc导出日志](calc.log)
- 在隔离副本从冻结输入通过18步全量重建。CSV、HTML和Excel逐字一致。

```bash
python rebuild.py
python qa/r4-final/check_release.py
python qa/r4/check_wealth_response.py "$PWD" ai_basket
python qa/r4/check_wealth_response.py "$PWD" all_listed
python qa/r4-final/replay_wealth_gdp.py
python qa/chart_preflight.py --png-zip reports/美国季度实际GDP预测_高清图.zip
```
