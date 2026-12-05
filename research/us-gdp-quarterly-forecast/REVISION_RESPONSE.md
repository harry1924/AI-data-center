# PR #9 融合修订回应

研究版本 **GDP-20261205-r1**。基准提交为 3e9796ce54adfb2a6c2b7071bd45f5540dffccb6。修订任务对应 540908ef6cc6dbef6bb4237400edbcd2360486c9。PR保留待复审。

| 项目 | 完成内容 | 证据与边界 |
|---|---|---|
| 融合季度路径 | 同一GDP模型从2022Q1到2029Q4核算净AI投资、AI财富及非AI余项，分别标记统计及估计状态 | [季度桥](data/quarterly_ai_bridge.csv) |
| 年度桥 | 跨年加权，2022全年归因缺失。2027、2028和2029年AI贡献为0.469567、0.276259、0.159187个百分点 | [年度桥](data/annual_ai_bridge.csv) · [前后差异](data/revision_ai_comparison.csv) |
| B/I/W/IW条件测算 | I精确实现2027年实际AI投资增速少10个百分点。W的AI股价水平从2027Q1为基准80%，以后同增长率。四组外生输入一致，完整重算内生反馈 | [冲击输入](data/ai_shock_inputs.csv) · [股价](data/ai_wealth_market_scenarios.csv) · [季度](data/ai_shock_quarterly.csv) · [年度](data/ai_shock_annual.csv) · [交互与Shapley](data/ai_shapley_annual.csv) |
| P1-01 住房财富 | 加入名义市值、实质价格增量、3%消费倾向和八季传导。关闭住房通道使2027-2029年GDP增速分别高0.064、0.073、0.020个百分点，Q4即时估计不变 | [参数与证据](reports/住房财富传导补充.md) · [涨、平、跌](data/housing_sensitivity_annual.csv) |
| P1-02 历史误差 | 完整支出入口递归，既见误差用于独立覆盖检验。全样本覆盖约67%-76%，统一改称历史误差幅度带。年度采用连续误差块。完整实时外生及月度桥回放仍缺 | [覆盖](data/model_band_coverage.csv) · [范围](data/annual_intervals.csv) · [相关性](data/model_error_dependence.csv) |
| P1-03 历史口径 | 2025Q1切换用NIPA 5.3.6和Census C30同法消除。2024Q4至2025Q1旧代理69.38→54.72，修订为25.89→51.38十亿美元。2026Q1-Q3重叠换算中位0.98355。历史水平仍属估计 | [历史桥](data/ai_investment_historical_bridge.csv) · [口径敏感性](data/ai_investment_bridge_sensitivity.csv) |
| P2-01 统一配置 | 股权历史剥离与前瞻状态统一读取配置。MPC和时滞分别扰动后，历史支持、消费方程与未来GDP均变化。股价财富基本存量未受消费参数扰动 | [配置](data/wealth_calibration.json) · [扰动](data/wealth_config_full_model_perturbation.csv) · [验证](qa/wealth_calibration_full_model.txt) |
| P2-02与P2-03 格式 | 同一HTML重新排序，加入年度桥、投资规模及额外情景。Excel补分界、独立数字格式、绘图兼容层和真实缺失源格 | [主图集](reports/美国季度实际GDP预测_图集.html) · [独立验收](qa/revision/INDEPENDENT_REVIEW.md) |

重跑命令见 [README](README.md)。所有增长差为百分点，GDP水平和累计量用2017年购买力。季度及年度分解为会计解释，条件冲击采用完整模型差额。基准已含AI投资减速。
