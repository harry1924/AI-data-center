# 股票财富重估和AI归因底表

## 复算入口

在专题目录运行 `python build_equity_inputs.py`。依赖 Python 3、pandas 和 NumPy。原始发布取数、价格提取以及SEC公开披露字段可从 `data/raw/` 复算。要另外联网核对原始端点，可调用 `python scripts/fetch_equity_source_extracts.py --destination /另一个目录 --sec-user-agent '机构名 联系邮箱'`。程序要求另设目的地。FRED实时端点会回溯修订，市场供应商可能补充或更正报价。交付期的精确复算以现有输入快照为准，更新需登记时间、版本及对结果的贡献。

`data/equity_inputs.csv` 自2010Q1连续至2026Q4。季度标签是季度首月第一天。官方、组合校准、市场即时估计及AI归因分别保留。空白字段表示不可取得或未估计。AI发布图表起于2022年，2020-2021年仅为初始化和历史压力对照。保留全部季度正负值。样本2009Q2以后可使用海外ETF前一期收盘值。

## 发行人增值和居民重估各有明确口径

| 口径或字段 | 正式来源和版本 | 单位及转换 |
|---|---|---|
| 房户及非营利直接与间接持股重估 `gain_official_bn` | [美联储Z.1 FR153064475](https://fred.stlouisfed.org/series/BOGZ1FR153064475Q)，截至2026Q2，2026-09-11版；与先前交付文件原始字节相同 | 原值百万名义美元，非季调当季重估额，除以1,000 |
| 总持股余额 `balance_official_bn` | [Z.1 FL153064475](https://fred.stlouisfed.org/series/BOGZ1FL153064475Q)，另核对[S1M.e.b第15-22行](https://www.federalreserve.gov/releases/z1/20260911/html/S1M_e_b.htm) | 原值百万名义美元，非季调期末存量，除以1,000 |
| 美国家庭及非营利股票净交易 `transaction_nsa_bn` | [Z.1 FU153064475](https://fred.stlouisfed.org/series/BOGZ1FU153064475Q)，与[FA153064475](https://fred.stlouisfed.org/series/BOGZ1FA153064475Q)并列用于口径对照 | FU为当季非季调交易，FA为季调年率，两者不可直接替代。百万转十亿美元 |
| 其他数量变化 `implied_other_bn` | [Z.1 Series Structure的FV条目](https://www.federalreserve.gov/apps/fof/SeriesStructure.aspx)，对应代码的独立FRED取数未成功 | 按 `FV=FL−上季度FL−FU−FR` 推导，当季量，可含重分类及来源估计差异 |
| 家庭直接企业股和直接基金再估值 | [Z.1附表S1M.r第19和22行](https://www.federalreserve.gov/releases/z1/20260911/html/S1M_r.htm)，[直接企业股FR153064105](https://fred.stlouisfed.org/series/BOGZ1FR153064105Q)，[共同基金FR153064205](https://fred.stlouisfed.org/series/BOGZ1FR153064205Q) | 广义穿透组合的交叉核验。不能与FR153064475相加 |
| 美国发行人市场资本额 | [Z.1表F51.1.s](https://www.federalreserve.gov/releases/z1/20260911/html/F51_1_s.htm)第58、15、16、17行，公开股LM883164115扣除封闭式基金LM554090005、ETFLM564090005及GSE LM403164105 | 市场资本额只用于个股起始权重分母。乘回美国家庭实际敞口代理后才进入居民归因 |
| 美国及海外政府统计总体 | [BEA 2026Q2 IIP表1.3第11、43行](https://apps.bea.gov/iTable/?isuri=1&product=5&reqid=62&step=6&tablelist=146)及[财政部TIC SHC表A6](https://ticdata.treasury.gov/resource-center/data-chart-center/tic/Documents/shc2025r.pdf)第72页 | BEA的美国投资者海外股票及基金16,809.574十亿美元，外国投资者持有美国股票及基金24,500.074十亿美元。两者是全体居民总量，未混作美国普通家庭受益权 |
| 公开发行股票收盘、风险和利率 | [Yahoo Finance](https://finance.yahoo.com/)日收盘价，[FRED DGS10](https://fred.stlouisfed.org/series/DGS10)、[VIXCLS](https://fred.stlouisfed.org/series/VIXCLS)、[SP500](https://fred.stlouisfed.org/series/SP500)、[NASDAQCOM](https://fred.stlouisfed.org/series/NASDAQCOM) | 月末最后观察日，价格百分比变动，无股息再投资。FRED利率为百分点，换算至除以100的变化量，风险因子为VIX对数变化 |
| 家庭消费及GDP价格换算 | [FRED/BEA PCE价格](https://fred.stlouisfed.org/series/DPCERD3Q086SBEA)，[FRED/BEA实际GDP](https://fred.stlouisfed.org/series/GDPC1)，截至2026Q3，重抓后与快照字节相同 | PCE价格2017=100，实际GDP2017年十亿美元、季调年率。原始证券模块保留名义十亿美元 |

Z.1 2026Q2终值74,027.116与上季63,316.114相差10,711.002十亿美元。其中官方重估10,409.832、非季调净交易44.107，其他数量变化由金融账户恒等式推得257.063。净买入、资金划拨、重分类和派发股息均不归入股价财富冲击。市场收益采用拆股调整收盘，不以包含再投资分红的总回报替代。ETF除息价格移动仍可能使代理短期偏离底层持仓升值。已公布Z.1重估是经济统计估计，后续会修订。

## 资产覆盖和持有人折算

2026Q2广义股权74,027.116十亿美元。沿用主题基准的公开穿透结果验证家庭最终国内上市股权约48,401.826十亿美元，海外普通股代理约8,711.206十亿美元。股价敏感范围合计57,113.032十亿美元，占官方广义存量77.1515%。其中美国65.3839%，海外11.7676%。复算文件见本目录下 `data/raw/exposure_2026Q2.csv`、`data/raw/overseas_exposure_2026Q2.csv` 以及仓库相邻研究 `../ai-capex-us-impact/data/wealth/` 。原公开估算按[美联储FWTW](https://www.federalreserve.gov/releases/efa/fwtw.htm)穿透共同基金、ETF、封闭式基金等权证，合并确定缴费计划以及寿险独立账户的持股。普通家庭消费参数未机械应用于定义给付养老金及非营利。境外证券只列为美国居民持有的海外风险，外国持有者和家庭不存在双重归属。对冲基金、海外基金、企业交叉所有权和再保险存在进一步的穿透误差。私营DC实际提现流动性与直接股票不同，后续MPC范围用于覆盖约束代理。

官方重估按季度等比例映射为上市风险重估 `gain_eligible_bn = gain_official_bn × 77.1515%`。资产细分的季度重估缺乏全国一致的公开账，不把此值表述为官方观察。对美股和海外股分组股价走势另用市场标记，公开期 `market_proxy_broad_bn` 保持为对照。当前截面份额回溯假设不识别技术股持仓随年份变化，国内和海外各自的公开历史价格也可能不跟随总体均值。敏感性可用 `market_us_gain_bn+market_fx_gain_bn` 替代这条比例估计。

## 以互相独立的两条代理归因

自下而上，固定纳入在2022年前已参与云平台、数据中心芯片和加速设备的NVDA、MSFT、AMZN、GOOG、META、ORCL、AVGO、AMD。八家是研究者事后重建的固定范围，不宣称代表投资时点可预见的全部赢家；遗漏退出企业、私营AI和后上市公司，幸存者及议题选择偏差仍在。股价取上市单类代表，GOOG价格代理Alphabet全部普通股，避免叠加GOOG和GOOGL。份额来自季度开始前已提交的美国证券交易委员会[发行人XBRL Companyfacts](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)，季初按最近披露份额乘除权价重建，而非等权或2026权重倒推。META可得合计口径使用最近季度加权平均基本股数。每行出示文件日期、文件编号、份额类型以及拆股对应倍数供复核。各股市场权重和公司AI评分在[公司季度输出](../ai_attribution_firm_quarter.csv)与原始AI评分表中。2020-2022年采用企业已存在的AI/云及芯片角色，2023年起针对生成式AI重设相对权重。两组评分是研究者归因假设，反映芯片、基础设施和应用层敞口的差异。公司财报覆盖整个多业务公司，评分不等于当前AI收入占比。

收益从月度固定因子模型扣除共同风险。以2011-2019年月数据拟合股票及市场价格对数收益与等权S&P500基金RSP收益、十年期美债收益率变化和VIX变化的关系，拟合时无需无条件正的个股超额收益。将月度反事实几何合成为季度。每季自下而上估计为 `美国居民家庭美国股票敞口 × Σ(季初公司市场权重 × AI暴露评分 × [公司实价收益−共同因子收益])`。同一股票价格变化仅通过上述乘积一次。公司独立盈利、行业、财报和市场尾部风险仍可能嵌入残差。共同因子可被AI景气本身影响，等权组合并非无AI组合。个股系数及固定模型不作事后更新。

自上而下，VTI全市场组合相对于同一预期基准的风险调整收益残差乘美国上市股权家庭敞口。计算全市场路径时不使用八家公司、评分或其收益。SPY作为大盘替代对照，独立输出 `gain_ai_top_spy_bn`。此路径吸收AI扩大到非样本股票的可能影响，也吸收所有大公司相对于等权指数的遗漏驱动，通常不是纯归因。AI资本开支增量收益不能由两组代理完全识别。若某期AI代理大于广义合计，表示其余资产按代数产生负担，不能用AI/总额强行卡在0-100%。经模型映射，2023-2025年累计AI重估自下而上2.449万亿美元，自上而下9.137万亿美元，幅度差异属于模型不确定性。2022年两条路径均有负贡献，仅用于创新风险代理，不能因以ChatGPT为节点而掩盖此前芯片和云资产回撤。

## 2026Q3和Q4即时估计

[美联储Z.1](https://www.federalreserve.gov/releases/z1/)公告在2026-12-10发布第三季度数据，预览文件无公布数据。截至北京时间12月4日，美国市场可用收盘为美东12月3日，股市估计状态分别记为 `nowcast` 和 `nowcast_partial`。年末计算暂把12月3日至季末的后续价格变动设零，保留新增估值为零的整体对照。Q3与Q4的实际余额、重估及净交易留缺失。市场文件中的 `date` 是月末桶标签，实际观测日期见 `market_actual_close_dates.csv`。Q4发布时可替换市场实际季末价格及官方重估。若需完全冻结最初参考模型，`gain_all_zero_bn`、`gain_eligible_zero_bn`、`gain_ai_bottom_zero_bn`、`gain_ai_top_zero_bn` 给出Q3/Q4新增重估取零版本。

美国上市股代理采用[Vanguard VTI](https://investor.vanguard.com/investment-products/etfs/profile/vti)价格，海外采用[iShares ACWX](https://www.ishares.com/us/products/239594/ishares-msci-acwi-ex-us-etf)美元价格，已包括汇率变动对美元持仓价值的作用。本模型以[Vanguard VTI](https://investor.vanguard.com/investment-products/etfs/profile/vti)模拟其余未穿透资产的短期标记，其贝塔0.978由2010-2021年广义官方重估扣除市场模拟上市股重估、再除以剩余敞口估得，不代表私股价格确实与VTI同步。上市组合不受这条系数影响。2022Q1-2026Q2含18个样本外季度，广义即时估计误差定义为市场预测减官方数值。平均绝对误差369.5十亿美元，均方根误差472.7十亿美元，偏差27.6十亿美元。此回测用事后同版官方开期余额，当前全国披露前实时数据修订误差另可能存在。历史误差不能解释为AI代理识别误差或Q4未结束的价格风险。

<table>
<thead><tr><th>2026期别</th><th>广义股权重估</th><th>上市股权重估代理</th><th>AI自下而上</th><th>AI自上而下</th></tr></thead>
<tbody>
<tr><td>Q1发布</td><td>-1,476.6</td><td>-1,139.2</td><td>-457.2</td><td>-1,805.1</td></tr>
<tr><td>Q2发布</td><td>10,409.8</td><td>8,031.3</td><td>87.9</td><td>2,122.9</td></tr>
<tr><td>Q3即时估计</td><td>681.0</td><td>493.3</td><td>638.5</td><td>1,719.4</td></tr>
<tr><td>Q4截至12月3日</td><td>-2,012.8</td><td>-1,594.2</td><td>-1,482.5</td><td>-3,870.9</td></tr>
</tbody>
</table>

金额为名义十亿美元。当季新持有损益进入财富存量。后续进入消费模型时，以价格指数换算实际财富，按合适MPC和时滞映射消费流量，最后施加消费国内增加值比例。消费现金流、季度GDP和年度增长口径在专题总模型中核算。
