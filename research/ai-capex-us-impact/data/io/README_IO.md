# 美国投资国内增加值与科技周期数据

数据截点为2026年12月4日北京时间。全部投资校准值为宏观行业代理。主要结构采用BEA 2017年投入产出详细表和2026年9月29日下载包的2025汇总表。就业采用BLS 2025年度矩阵，发布于2026年8月27日。

## 复算

在本目录使用Python 3.12和NumPy、openpyxl。先保留本目录中带哈希核验的原始ZIP，再执行下列命令。代码也可下载公开原始ZIP。在线更新可能改变历史修订版。保留原包和 `cycle_raw` 即可复算本次版本。

```sh
OPENBLAS_NUM_THREADS=1 python calculate.py
OPENBLAS_NUM_THREADS=1 python purchaser.py
OPENBLAS_NUM_THREADS=1 python check_io.py
OPENBLAS_NUM_THREADS=1 python history.py
python cycle.py
```

- `asset_shares.csv` 为生产者价格代理。支出从相应最终用途行按使用额加权。国内最终需求已减直接进口。
- `purchaser_asset_shares.csv` 为购买者价格代理。服务器详细表购买者价格47,063百万美元，生产者价格31,369百万美元，直接进口29,771百万美元。价差15,694百万美元作为美国渠道服务的代理，分配给批发、零售、运输。BLS 2025年名义最终需求表采用设备价差108-110列、知识产权价差112列的正额分布。数据中心直采合同的渠道费率未知。服务器的33.35%渠道占比宜作为敏感参数。
- `industry_contributions.csv` 保留每美元最终投资的行业总产出、首家生产商产出、每美元行业产出增加值和劳动报酬。所有数值由国内最终需求向量出发，避免重复进口调整。
- `io_reconciliation.csv` 给出实际进口矩阵的中间品进口与支出法复算。该列优先于校准表的进口剩余项。剩余项同时涵盖旧资产边界和表间误差。纯进口设备假定无美国运输、安装及税收时，进口入库至交付路径净贡献为0。供给延期1、2、4季检验金额守恒。
- `bea_proxy_history.csv` 1997-2025年汇总表逐年复算。生产者价格。2015年出版业行直接进口为原表负值，保留原始输入，暂停报告该年份比例。
- `technology_cycle_quarterly.csv` 1995Q1-2026Q3。金额为名义或实际十亿美元季调折年。股指为季末交易日收盘。Baa企业债与10年期美国国债利差及联邦基金利率按月均值求季度平均。现代高收益债利差仅覆盖FRED目前提供的三年，历史缺失空白。
- `technology_cycle_annual.csv` 1995-2025完整年度。金额等于四个季调折年观察值平均。科技实际投资增长来自原版NIPA 5.3.1年度表。部分历史链式美元水平的2026年修订版从2007年起提供，之前保留缺值。
- `nipa_selected_tables_1995_present.csv` 保存各表、行、单位、数据期和修订日。NIPA 4.2.5A（截至1998年）和4.2.5B（1999年起）分开保存，产品行口径变化未经核对前不拼接。2026年第三季未当作全年。
- `local_fiscal.csv` 保存弗吉尼亚、得州、佐治亚、俄亥俄数据中心税收、税式支出和政策情景证据。地方法人财产税与不动产税资料覆盖不均。存量税基和新增项目流量分开。没有县级AI房地产价格因果系数。

## 矩阵边界和独立核对

BEA发布行业乘产品国内总需求矩阵。用发布的国内直接需求系数 (B_d) 和市场份额矩阵 (D) 独立计算 ((I-DB_d)^{-1}D)。将两套产出分别乘增加值率。最大差为每美元最终支出0.000058个百分点。中间品进口由进口矩阵逐行业求和后除以产出并乘行业产出。支出法剔除直接进口、中间品进口及旧资产净边界后，最大差为0.020821个百分点。电力通信建筑的旧资产净边界达1.226个百分点，主要来自BEA S00402（二手货）。单列该项。美国生产者价格包含销售及消费税。使用表V002/V00200生产及进口税减补贴已进入行业增加值。项目特定单独缴纳的关税和设备消费税缺少统一价格与税号映射。模型只通过明确记录的额外税款补入，避免在基准行业税率外重复计税。

BLS就业总需求矩阵直接乘国内最终产品需求，使用行业就业率乘放大后的国内行业产出作为BLS表内复算。以BLS国内需求表的同一行业列比值恢复直接每单位产出就业系数，最大矩阵差约0.000000006千个岗位/百万美元。BEA细行业和BLS行业使用明示的NAICS代理。就业为总岗位需求含雇员与自雇。受影响岗位、未增加岗位和裁员不同。就业按2025年名义美元校准。模型若使用另一共同价格基准，需将需求换算为2025年美元。购买者价格的BLS就业计算应对转换后国内生产者价格需求（含分配给批零和运输的国内价差）使用矩阵。

公司与项目使用不同观察键。仅识别且可核验的经济所有人、所在地、资产和当期实际形成额进入投资。除少数可定位资产外，公开项目并未披露验收期和投入。公开供应商收入、公司现金支出和项目总承诺三表仅用于交叉检查。租赁项目的原始业主或符合经济所有权定义的租赁持有人记录一次。土地和二手资产转让留在桥接调整，不能用于填补固定投资缺口。存货仅记录进口到货与固定资产交付之间的净变动，设备延期跨境到货与资本化不同步。

## 一手出处

- BEA After Redefinitions: Use（PRO 和 PUR）、Import Matrices 及最终用途代码 F02S00、F02E00、F02N00。详细行业与产品行号按CSV的commodity_codes对照。 https://apps.bea.gov/industry/release/zip/MAKE-USE-IMPORTS%20%28AFTER%20REDEFINITIONS%29.zip
- BEA IxC_Domestic、CxI_Domestic_DR 和 IxC_MS。 https://apps.bea.gov/industry/release/zip/TOTAL%20AND%20DOMESTIC%20REQUIREMENTS.zip https://apps.bea.gov/industry/release/zip/DIRECT%20REQUIREMENTS%20AND%20MARKET%20SHARE%20MATRICES.zip
- BEA 矩阵推导第1-3页及生产者价格术语。 https://apps.bea.gov/industry/pdf/DomesticRequirementsDerivation.pdf https://www.bea.gov/sites/default/files/national/pdf/glossary.pdf
- BLS就业总需求和名义最终使用矩阵。分别见er_description.pdf第2-4页、io_description.pdf第2-6页。 https://www.bls.gov/emp/emp-requirements/emp-requirements.zip https://www.bls.gov/emp/input-output/input-output.zip
- BEA NIPA季度表1.1.5和1.1.6第1行，5.3.5第6、9、10、11、16、17、18、31行。年度增长见5.3.1。 https://apps.bea.gov/iTable/?reqid=19&step=2&Categories=Survey&isURI=1
- FRED：BAA10YM、FEDFUNDS、NASDAQCOM、BAMLH0A0HYM2。 https://fred.stlouisfed.org/series/BAA10YM https://fred.stlouisfed.org/series/FEDFUNDS https://fred.stlouisfed.org/series/NASDAQCOM https://fred.stlouisfed.org/series/BAMLH0A0HYM2
- 美联储《Do Major Technology Advancements Lead to Overinvestment?》图2。设备与知识产权产品投资占名义GDP比例为广义历史比较。 https://www.federalreserve.gov/econres/notes/feds-notes/do-major-technology-advancements-lead-to-overinvestment-20260706.html
