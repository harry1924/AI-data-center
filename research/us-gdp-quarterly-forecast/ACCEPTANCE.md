# 审阅索引

| 要求 | 证据和复算 |
|---|---|
| 2026Q4即时估计与月度缺值 | [桥接输入](data/nowcast.csv) · [R4复审说明](R4_Q4_REASSESSMENT.md) · [月度观测与补值](data/nowcast_monthly_path.csv) · [敏感性](data/nowcast_gdp_sensitivity.csv) |
| 2026Q4-2029Q4季度及日历年路径 | [季度](data/quarterly.csv) · [年度](data/annual.csv) · [历史误差幅度带](data/annual_intervals.csv) |
| 支出拆分、名义一致及库存 | [分项](data/expenditure.csv) · [模型与价格](MODEL.md) · [核算](qa/independent_arithmetic.log) |
| AI直接、财富及进口 | [分解](data/ai_decomposition.csv) · [证据](data/AI_WEALTH_SOURCES.md) · [财富敏感性](data/ai_wealth_sensitivity.csv) |
| 独立数据及政策 | [数据版本](reports/external_evidence.md) · [冻结政策参数](data/external/policy_observations.csv) |
| 1/2/4/8季回测 | [分项回测](data/model_backtest_summary.csv) · [实时单变量基准](data/external/realtime_gdp_accuracy.csv) |
| 正式图表 | [离线HTML](reports/美国季度实际GDP预测_图集.html) · [原生Excel](reports/美国季度实际GDP预测_测算底稿.xlsx) · [高清PNG包](reports/美国季度实际GDP预测_高清图.zip) |
| 年度核算及投资历史桥 | [年度桥](data/annual_ai_bridge.csv) · [历史桥](data/ai_investment_historical_bridge.csv) |
| AI条件情景和住房财富 | [四组对照](data/ai_shock_annual.csv) · [Shapley](data/ai_shapley_annual.csv) · [住房敏感性](data/housing_sensitivity_annual.csv) |
| 投资者版R2 | [金额传导](data/AI_TRANSMISSION_AMOUNTS.md) · [24组压力](data/ai_stress_annual.csv) · [完整GDP敏感性](data/ai_gdp_sensitivity.csv) · [独立核验](qa/r2/) |
| R4跨季与财富 | [旧版与新版](data/r4_gdp_revision.csv) · [Q4到Q1跨季](data/q4_q1_handoff_comparison.csv) · [正负财富响应](data/wealth_response_annual.csv) · [独立核验](qa/r4/) |
| R4最终收尾 | [训练与留出切分](R4_Q4_REASSESSMENT.md) · [两范围财富实跑和Calc验收](qa/r4-final/QA.md) |
| 复现与校验 | [重跑](rebuild.py) · [实际日志](qa/) · [SHA256](SHA256SUMS.txt) |
