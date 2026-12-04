# 专题12项验收定位

| 项目 | 对照 |
|---|---|
| 1 连续季度与初始条件 | [底表](data/model_inputs.csv)，[初始化](data/initial_conditions.csv) |
| 2 区分价格与其它变化 | [Z.1恒等式](data/metadata/equity_wealth_sources.md)，[季度输入](data/equity_inputs.csv) |
| 3 居民持股覆盖 | [居民、基金、养老金和境外分拆](data/metadata/equity_wealth_sources.md) |
| 4 两条AI归因路径 | [逐公司季度](data/ai_attribution_firm_quarter.csv)，[模型](build_equity_inputs.py) |
| 5 MPC一手证据 | [证据表](data/mpc_evidence.csv)，[参数与研究比较](reports/evidence.md) |
| 6 时滞、暂时升值和回撤 | [响应函数](data/timing_profiles.csv)，[传导参数](data/parameters.json) |
| 7 独立数量级 | [跨时期验证](data/backtest_summary.csv)，[外部估计复算](reports/evidence.md) |
| 8 进口与重复计算 | [BEA矩阵验证](reports/PCE进口与国内增加值.md)，[模型](scripts/model.py) |
| 9 水平、环比折年、同比、滚动与全年 | [季度](data/quarterly.csv)，[年度](data/annual.csv)，[核验日志](qa/core_verification.log) |
| 10 最新即时估计 | [原始输入更新规则](data/metadata/equity_wealth_sources.md)，[样本外误差](data/market_nowcast_holdout.csv) |
| 11 旧版精确复现 | [旧新桥接](data/bridge.csv)，[原版回放](scripts/reproduce_prior.py) |
| 12 原投资压力情景回接 | [可比较年度结果](data/capex_reconnect.csv)，[实际核验](qa/capex_reconnect.log) |
