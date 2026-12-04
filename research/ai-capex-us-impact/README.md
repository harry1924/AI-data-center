# 美国AI资本开支研究复算

执行方案为用户提供的 v1.1。资料截至北京时间2026年12月4日。相对基准测算覆盖2027Q1-2031Q4。报告重点为2027-2029年。本目录可离线复算核心底稿及图集。

## 快速运行

使用 Python 3.12，核心依赖 xlsxwriter，生成可编辑内容稿另需 python-docx。在本目录运行：

    python -m pip install 'xlsxwriter>=3.2,<4' 'python-docx>=1.1,<2' numpy
    python rebuild.py
    python qa/independent.py .
    python qa/check_revision.py .

模型生成年度、季度、阈值、敏感性和峰值CSV，并生成原生Excel及单一HTML。HTML可离线打开。复制PNG取决于浏览器剪贴板权限。可用单图或批量下载。Excel中数值参数可修改。情景分类、延期时长和季度分布选项由CSV决定。独立敏感性、峰值和部分图表缓存须重跑Python更新。原生季度、年度与阈值单元格保留活公式。

## 核算口径

- 金额是2027年共同价格十亿美元，家庭敞口参数是同价格万亿美元。历史GDP和消费锚点是2017年链式美元的季调折年率，按名义与实际GDP之比及2027年假定平减系数重标，再除以4得到季度GDP流量。消费基准同基期重标仅为比较尺度。当前锚定2026Q3，模型中2027全年增速2.13%体现基数结转，之后按1.8%的季度复合趋势。2026年第四季度与2027年以后是模型基准假设。
- 年度GDP金额差等于四季实际流量之和，水平比用同期基准，增长差用各自上期分母。季度环比折年差用四次幂计算。就业差是季度用工水平，年均取四季平均。
- 金额标准实验2027年基准季度投入分布20%/23%/27%/30%，前置40%/30%/20%/10%，后置10%/20%/30%/40%。恢复为2028年起缺口归零；持续为2028-2029年保持同额，2030/2031年衰减；补建为2028和2029年分别追加60%和40%。增速标准实验共享2026年基数400十亿美元，首年缺口为40；同后续增速从不同2027年水平逐年按相同基准增速增长。
- 名义价格情景只调整设备量。设备实际缺口等于受冲击设备名义额除以相对质量价格减去基准设备额。实际投资差加上价格项，是按当年基准价格折回共同货币尺度的名义差。
- 存量资本按资产分折旧。纯资本开支变化冻结既有服务需求。回报下修和融资压力才开启居民最终消费和出口的独立压力，避免与客户资本化及中间投入重复。

## 动态方程

对每季q，设F为投入产出国内首轮结果，L1为其行业劳动报酬。模型使用以下方程。

    L[q] = L1[q] + 0.55*(Y[q] - F[q])
    T[q] = 0.24*L[q]
    C_income[q] = 0.55*sum_j(omega[j]*(L[q-j]-T[q-j])), j=1..3
    omega = [0.55, 0.30, 0.15]
    C_wealth[q] = sum_{g,j}(theta[g]*w[j]*W[g,q-j]/4), j=0..3
    w = [0.10, 0.20, 0.30, 0.40]
    Y[q] = F[q] + 0.84*(C_income[q]+C_wealth[q])
           + Credit[q] + Policy[q] + Local[q] + Reallocation[q] + Service_DVA[q]
    Policy_fixed[q] = 0
    Policy_response[q] = 0.35*Policy_response[q-1] - 0.15*Y[q-2]

信用是新增的非AI投资和一般融资需求拖累。估值损失经实体支出传入GDP。情景借款人用于现金流与抵押瀑布测试。归属项other由地方实际支出、再配置、存量最终用途及默认关闭的信心和生产率合成，明细另列。沿GDP水平按方程逐项记账，内生反馈已有归属。反向阈值针对2027年固定的单位冲击并利用线性水平模型，年增长分母保持2026年基准。

## 文件导航

| 文件 | 内容 |
|---|---|
| AI_CAPEX_美国经济影响_研究报告.md | 中文主报告、年度双政策摘要表 |
| AI_CAPEX_美国经济影响_可编辑内容稿.docx | 可编辑文字和表格，待正式申万宏源母版 |
| AI_CAPEX_美国经济影响_测算底稿.xlsx | 公式、桥接、来源、资本存量、反向阈值和原生图 |
| AI_CAPEX_美国经济影响_图集.html | 统一HTML图集，按F01-F16组织 |
| data/raw、data/io、data/evidence、data/wealth | 真实宏观数据、BEA/BLS矩阵、公开研究与公司资料、家庭资产穿透 |
| data/parameters、data/metadata | 可修改假设及来源参数字典 |
| data/quarterly.csv、annual.csv、peaks.csv | 情景当季、年度和峰值 |
| data/thresholds.csv、independent_grid.csv、robustness.csv | 反解、独立网格和敏感性 |
| data/baseline.csv | 宏观桥接后的工作基准 |
| qa、独立审稿.md、数据缺口.md、STATUS.md | 验收、缺口和执行记录 |

投入产出模块复算见data/io/README_IO.md。财富穿透与海外敞口的独立脚本见data/wealth/README.md。FRB/US、FCI-G及公开图形提取见data/evidence/EVIDENCE_README.md。CSV空字段代表观测缺失或不适用，Excel数值缺测为原生错误型#N/A。原始观测、参数校准、文献锚和情景路径分别标识。

归档分成交付包和原始矩阵及申报包。两个ZIP展开到同一目录即可恢复全部相对路径。核心模型与图集使用已清洗的系数和时间序列，交付包可独立生成。重跑原始BEA/BLS矩阵和SEC原文抽取须补齐原始包。

## 第二轮修订

修订、复验、原始文件清单和交付边界见 REVISION_RESPONSE.md。修改 data/parameters 后执行 python rebuild.py。带静态快照标记的诊断表与HTML需重建。未来投资价格与现金缺口为条件情景。读取顺序、重复计项不得进入的融资渠道和可观测披露见 data/credit。旧版文件保留在上一版交付目录。

财报快照以财季实际结束日为准。历史表、现金流条件区间、到期墙和分季可分配区间分别保留。2026年四季度至2027年末的区间属于条件边界。相邻季度上限不能相加。原始包的SEC证据逐文件哈希见 data/credit/filings_raw_manifest.csv。

## GitHub 交付与复审

参数版本为 **R2-8319e87a6644**，状态为 **待独立复审**。用本 PR 提交及 PUBLICATION_SHA256SUMS.txt 核验文件版本。

| 内容 | 路径 |
|---|---|
| 中文报告 | [Markdown](AI_CAPEX_美国经济影响_研究报告.md) · [可编辑 Word](AI_CAPEX_美国经济影响_可编辑内容稿.docx) |
| 工作簿与图集 | [Excel](AI_CAPEX_美国经济影响_测算底稿.xlsx) · [HTML](AI_CAPEX_美国经济影响_图集.html)（下载后离线打开） |
| 模型与重建 | [model.py](model.py) · [rebuild.py](rebuild.py) |
| 参数与核心结果 | [参数](data/parameters/) · [来源及口径](data/metadata/) · [季度](data/quarterly.csv) · [年度](data/annual.csv) · [阈值](data/thresholds.csv) |
| 原始矩阵与申报 | [BEA/BLS 原始压缩包及清洗脚本](data/io/) · [SEC 原文及来源清单](data/credit/) · [公司申报数据](data/evidence/sec_companyfacts/) |
| 研究范围与复审依据 | [研究方案](review/研究方案-v1.1.md) · [A01-A07 清单](review/A01-A07复核清单.md) · [上一版独立复核](review/上一版独立复核.md) |
| 修订、审核及校验 | [逐项回应](REVISION_RESPONSE.md) · [独立审稿](独立审稿.md) · [QA 实际日志](qa/) · [参数版本](data/run_metadata.json) · [发布文件 SHA-256](PUBLICATION_SHA256SUMS.txt) |

原始矩阵及申报均沿用冻结目录和原文件名。SEC 原文的定位和哈希见 data/credit/filings_raw_manifest.csv。报告及原生工作簿沿用二轮复验版本。复核清单中的原任务会话地址已移除。原交付包的下载限制说明属于历史记录。

公开归档排除了两份错误保存为 ZIP 的 NIPA 网页回执。可复算使用 data/io/cycle_raw/ 下的冻结表和 data/io/nipa_selected_tables_1995_present.csv。五个 BEA/BLS 原始矩阵 ZIP 均保留。

PR #7 追加复审修订 R2-01/R2-02 保持参数版本不变。设备降价的配对结果见 data/equipment_sensitivity.csv、报告主表附表和 F11e。追加验收命令为 python qa/check_equipment_revision.py。
