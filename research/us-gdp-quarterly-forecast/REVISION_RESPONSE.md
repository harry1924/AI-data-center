# PR #9 融合修订回应

投资者版为 **GDP-20261205-r2**。下表保留融合版 **GDP-20261205-r1** 的回应。融合版基准提交为 3e9796ce54adfb2a6c2b7071bd45f5540dffccb6。修订任务对应 540908ef6cc6dbef6bb4237400edbcd2360486c9。PR保留待复审。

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

## 投资者版 R2-01至R2-05

对照提交 f03069260ce70272c16a9cf385c027106620154c。 [复审任务](https://github.com/harry1924/AI-data-center/pull/9#issuecomment-7440366577)

| 项目 | 修订和复算 |
|---|---|
| R2-01 主读序 | 同一HTML按基准贡献、投资规模、金额传导、压力和不确定性排列。2028年AI减少0.193308个百分点，非AI减少0.160374个百分点。2029年AI份额为70.38%。 |
| R2-02 金额传导 | [投资连续分解](data/ai_investment_mechanism_quarterly.csv) · [I年均金额](data/ai_investment_mechanism_annual.csv) · [W季度传导](data/ai_wealth_mechanism_quarterly.csv) · [居民覆盖](data/ai_wealth_basket_coverage.csv) |
| R2-03 强度矩阵 | 精确实现2027六种投资增长率和四种股价回撤组合，24个情景均保持交付非负。零投资增长且无额外股价回撤时，2028 GDP为1.889%。[按季](data/ai_stress_quarterly.csv) · [按年](data/ai_stress_annual.csv) |
| R2-04 完整模型敏感性 | 趋势、股权参数组合、就业收入及容量反馈重新经过GDP入口。2028 AI核算份额32.13%-63.89%。[基准和冲击结果](data/ai_gdp_sensitivity.csv) |
| R2-05 增长及水平 | IW在2029增速差+0.02564个百分点、水平差−0.12021%、累计差−88.05十亿美元。图集同页展示三者，历史AI数据标为估计。 |

R2保留R1的中心点预测。复算和实际图表验收见 [R2独立复核](qa/r2/INDEPENDENT_REVIEW.md)。历史桥和冲击是条件估计。

## 发布前标注 R2-F01 至 F03

- R2-F01。G09c的标题、图例和单位注明消费及GDP减少额、季调折年、2017年价。G09d注明季调折年，G09b的实际缺口注明2017年价，G03、G03b、G07c的AI投资净额标为估计。HTML、原生Excel和PNG由同一脚本生成。
- R2-F02。压力测试区及Excel图表说明根据压力输入表生成年内路径说明。报告和一页结论同步该说明。
- R2-F03。图集、报告和一页结论将2026Q4居民八家公司股票篮子的10.670万亿美元标为估算。

[收尾复审要求](https://github.com/harry1924/AI-data-center/pull/9#issuecomment-7451619006) · [收尾核验日志](qa/r2/final_labels.log)

## R3 图集配色、顺序及历史财富链

| 项目 | 处理 |
|---|---|
| R3-01 | AI投资净额估计用橙红色，AI财富估计用紫色，非AI余项用浅灰色，GDP增长用深蓝色。预测期保持柱色，按分界及折线线型识别。 |
| R3-02 | G07c将AI投资和财富放入正负堆叠柱，深蓝折线是两项有符号贡献之和。 |
| R3-03 | 在回撤情景之前加入同一季度轴的历史市场、财富重估、消费和GDP财富贡献。保留预热历史。使用逐季可得的权重及原中心财富状态。标普500预测留缺，既有AI篮子价格假设用于AI篮子预测。消费图同时显示扣进口前后支持额，GDP财富贡献逐季与原桥一致。 |
| R3-04 | 删除G11a图卡、原生图和PNG，保留模型和敏感性数值底稿。 |
| R3-05 | G03、G02、G03b分别为首页第一、第二、第三张图。 |

[复审任务](https://github.com/harry1924/AI-data-center/pull/9#issuecomment-7451953482) · [连续季度数据](data/ai_wealth_history_charts.csv) · [来源和计算](data/AI_WEALTH_HISTORY_CHARTS.md) · [R3核验](qa/r3/)

## R3发布前标注收尾

- R3-F01。G12a改为“股市与AI股票篮子的价格走势”，保留2022Q1=100的价格指数。
- R3-F02。G12b改为“居民AI有效财富存量估计”，图例为“实际有效财富估计”。图外说明交代持续性和价格调整、2021Q4零初始状态及六季度消费传导。
- R3-F03。G12c改为“AI财富支持的消费估计（季调折年）”，保留2017价单位和扣除进口前后两线。

[复审要求](https://github.com/harry1924/AI-data-center/pull/9#issuecomment-7452450291) · [发布核验](qa/r3/final_labels.log)

## R4 四季度重审与财富图集

| 复审事项 | 处理和复算依据 |
|---|---|
| Q4急减速和外部即时估计 | 以BEA历史值为起点重做消费、固定投资、库存、财政及贸易变化桥。核对Atlanta原始工作簿和纽约联储版本，不以外部GDP倒算分项。公布缺月、条件范围和旧新预测。见[R4复审](R4_Q4_REASSESSMENT.md)和[原始发布证据](reports/R4_HIGH_FREQUENCY_EVIDENCE.md)。 |
| 设备交付和贸易敏感性 | 同一持续性情景同时更新出口、进口及资本品交付路径。先预测正常进口，设备桥只接资本品超额部分乘交付比例。未分配金额与库存覆盖不作强行对账。见[进口归宿](data/nowcast_capital_absorption.csv)、[正常趋势敏感性](data/nowcast_capital_normal_sensitivity.csv)及[联合GDP敏感性](data/nowcast_gdp_sensitivity.csv)。 |
| Q4与Q1接续 | 同一套月度贸易路径延伸至Q1，按训练窗口定权并留出评估。旧交接、旧锚、改进交接和极端延伸一并保留。2026Q4和2027Q4分别拆解。见[跨季轨迹](data/q4_q1_handoff_comparison.csv)。 |
| 股价到消费和GDP | 历史组合图使用单季度价格百分比和GDP贡献百分点，支持切换AI篮子与美国居民所持全部上市股票（含海外）。正负30%内每五个百分点逐一跑完整模型。把财富重估、扣进口前后消费以及2027和2028兑现时点放在同图外联动读数。见[口径及底稿](data/AI_WEALTH_RESPONSE.md)。 |
| 成品一致性 | R3配色、正负堆叠、首页顺序及删除G11a的决定沿用。同步统一离线HTML、原生Excel、PNG导出和CSV。见[实测及独立核验](qa/r4/)和[校验清单](SHA256SUMS.txt)。 |

## R4最终复审收尾

| 复审意见 | 处理 |
|---|---|
| R4-F01 | 2010至2018年训练正常进口、持续性和代理权重。隔离跨到2019年的训练目标。2019至2025年起点只评分。完整生产GDP未在该代理检验中重放。图外直接列出Q1联接关闭2.739%、当前3.803%和净出口占反弹92.9%。 |
| R4-F02 | 两种股票范围各实跑13条完整GDP路径。+10%时全市场2027、2028年GDP增速分别提高0.068285和0.103146个百分点。两范围以替代情景呈现，总股票财富消费入账一次。 |
| R4-F03 | G13c同一卡切换范围并标记选中数值。历史标注加同色口径及单位。关键信息移至卡片，完整表可展开。 |
| R4-F04 | 保留原生图，调整季度刻度、G13c横轴及增长桥标签。实际Calc导出复查见[验收记录](qa/r4-final/QA.md)。 |

### R4终版显示收尾

- G13a/b/c选中读数加不透明白描边，文字保持系列色。默认2026Q3及两种股票范围的+10%、+20%均经浏览器与PNG实际核验。
- Excel G13a/b图例明确股价百分比和GDP贡献百分点及左右轴。四个年份刻度恢复14pt，LibreOffice PDF导出确认刻度完整、互不重叠。
- 所有CSV逐字节等同独立复验版本。PNG仅替换四个受影响条目。 [核验日志](qa/r4-final/display_labels.log)

## R5 AI投资增速敏感性

- 在投资传导与财富之间加入G15a年度六档与G15b季度四条路径，仅提取既有的零股价冲击结果。
- 年度图按实际数值间隔画投资增速，默认50%并可切换。图外金额和GDP读数显示相对基准差，季度图区分增长率交叉与GDP水平缺口。
- 同步两份新增绘图CSV、原生Excel、主HTML及两张高清PNG。原有137份CSV与34张PNG逐字节保留，未重跑模型。 [口径](data/CAPEX_SENSITIVITY_CHARTS.md) · [R5验收](qa/r5/)

### R5终版图形与版本记录

G15b的HTML、单独导出PNG及原生Excel图均明确标出2027全年AI实际投资增速图例、GDP条件预测和2026Q4共同即时估计起点。仅复验该图及其导出，原有曲线与CSV维持复审版本。最终成品哈希已同步。[收尾核验日志](qa/r5/display_finish.log)

## R6 图集修订

- 移除G14的正式展示和打包入口。Q4原始底稿和已验GDP基准继续作为研究来源。
- G13a和G13b之间增加G13e。用单独运行的13条美股情景画居民名义财富存量差及两年实际消费流量。海外股票沿基准，图外另列扣进口后的国内消费金额。 [美股情景方法与底稿](data/AI_WEALTH_RESPONSE.md)
- 全套图用蓝红色板，分别映射GDP与基准、AI投资、财富、非AI和联合冲击。年度线用深蓝和珊瑚红，保留预测分界和选中读数描边。 [逐图系列配色与线型](reports/chart_series_styles.csv)
- 原139份CSV与已验26条股票情景逐字节等同R5。已实测双轴和下载，复核最终HTML、PNG与LibreOffice原生Excel图。 [验收记录](qa/r6/)

### R6 呈现复审收尾

- G13e补齐模型条件估计、同季基准季末价、名义财富存量差与全年实际总消费变化。图外分列含进口的总额和扣进口后的国内部分。
- 原生G03/G02/G07c/G09a保留原生堆叠系列，以同表原生数据标签横排显示年份。G03b及G04点标签避开图例，G09c图例置于绘图区外。
- 原生单位标签对象保留，Calc兼容单位通过现有图例或刻度显示。G15b图例身份行及G13e价格与消费口径文字使用深蓝。
- G13c按实际点位排序并避让两年标签，复验两范围26个状态、复制和下载。G13e全13档复验。原141份CSV逐字节一致，未运行模型。 [独立验收](qa/r6-close/INDEPENDENT_REVIEW.md) · [制作核验](qa/r6-finish/PRODUCER_QA.md)

### R6 最后局部排版

G13e缩短两侧单位文字以留出明确间距。原生图使用紧凑图例，扩大双轴绘图区，保留模型条件估计、同季基准季末价和年度实际消费增量。G03及G03b恢复两项AI数据的“估计”身份。只重新导出G13e单图，其余35张PNG及141份计算CSV逐字节一致。 [局部制作核验](qa/r6-local/PRODUCER_QA.md)

## R7 全图集配色复审

按 [PR #9 复审清单](https://github.com/harry1924/AI-data-center/pull/9#issuecomment-7455022176) 重配图集。G01 的误差幅度带采用 GDP 主线深蓝，设为 18% 不透明度。G07a、G07b、G09b 统一实际为深蓝、名义为珊瑚红。G03、G03b、G07c 统一 AI 投资与财富配色，并用浅蓝弱化非 AI 区域。G02 重新区分六个支出结构，历史柱与预测柱保持相同饱和度。股价与财富章节统一蓝红配对和年份颜色。有序压力情景同时使用颜色深浅和线型。

[语义配色表](reports/PALETTE_R7.md)与[逐图样式表](reports/chart_series_styles.csv)对应同一 HTML、PNG 和原生 Excel。[R7 QA](qa/r7/)保存手机、桌面双列和桌面单列的前后截图，以及交互、导出、原生渲染和冻结检查。141 份计算 CSV、模型和工作簿数据及公式均沿用复审基线。

## R8 四张核心图前移

按 [PR #9 排序清单](https://github.com/harry1924/AI-data-center/pull/9#issuecomment-7455721537)，G09a、G07c、G13a、G13b 分别移至第 3、4、5、7 位。G13a、G13e、G13b、G13c 连续呈现，年度图 G03b 接在第 9 位。其余图保持原相对顺序。

HTML 导航、全部 PNG 下载、静态 ZIP 与原生 Excel 图页同步。G13c 的两个范围在下载包和工作簿中相邻。单图 PNG 沿用 R7 原始字节。141 份计算 CSV、模型、图表数据和底稿公式沿用复审基线。[排序核验](qa/r8/order.log)

## R9 年度 AI 与非 AI 贡献图前移

按 [PR #9 排序要求](https://github.com/harry1924/AI-data-center/pull/9#issuecomment-7455989378)，G03b 从第 9 位移到第 3 位，接在季度总览和支出法两图之后。年度贡献表随原分组前移，其余图保持相对顺序。

HTML 图卡与导航、全部 PNG 下载、正式 PNG ZIP 和 Excel 原生图页同步调整。G13c 两个范围相邻，36 张单图字节与 R8 一致。模型、141 份计算 CSV、底稿数值与公式沿用复审基线。[排序及完整性核验](qa/r9/order.log)

## PPT-R1 路演数据准备

逐页文字、图表映射、来源、24 图可编辑底稿及独立数据复核已交付。三幅新增图按最终 CSV 派生。与 R9 对比，原 HTML、XLSX、ZIP、141 份计算 CSV、模型和参数均保持。当前环境无法取得指定模板源文件，正式幻灯片、PDF 和逐页视觉验收待原资产到位。[交付与状态](ppt/README.md)

### PPT-R1 原模板到位后的成品

附件 SHA-256 与审核记录一致。套用原封面和第 3 页正文布局，生成 13 页 PPTX、24 个原生图对象及各自嵌入的 Excel 数据。阅读 PDF 和逐页 PNG 保留实际 Impress 模板与文字，图表使用 Calc 同源矢量渲染，以规避 Impress 导入负堆叠和稀疏折线时的显示偏差。模型、141 份计算 CSV 和原图集继续冻结。[成品、重跑命令及核验](ppt/README.md)
