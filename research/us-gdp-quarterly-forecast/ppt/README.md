# PPT-R2 路演交付

本次演示使用网页配图版。共 13 页，正文每页两幅浏览器截图，文字和图题可编辑。原生图表版另附，包含 24 份可编辑图表数据。

| 文件 | 用途 |
|---|---|
| [网页配图 PPT](AI投资与美国GDP_研究路演_截图版.pptx) · [同版 PDF 预览](AI投资与美国GDP_研究路演_截图版.pdf) | 24 幅独立网页截图。封面、页标题、正文、图题、预测口径、来源及页码可编辑 |
| [截图清单](qa/html-chart-screenshots.csv) · [配图版复核](qa/chart-screenshot-review.md) | 图位、网页显示状态、标题、像素数和每张原图的 SHA-256 |
| [原生图表 PPT](AI投资与美国GDP_研究路演.pptx) · [原生图表 PDF](AI投资与美国GDP_研究路演.pdf) | 在 PowerPoint 中编辑图表系列和数据 |
| [原生图表版逐页渲染](qa/slides/) · [原生版总预览](qa/slide-overview.png) | 原生图表版 13 页实际成页 |
| [完整执行指令](PPT_EXECUTION_BRIEF.md) · [文字与配图稿](AI投资与美国GDP_PPT文字与配图.md) | 封面、12 页正文、24 个图位和方法说明 |
| [PPT 数据底稿（Excel）](AI投资与美国GDP_PPT图表底稿.xlsx) | 按 PPT 实际页码查询 82 项正文数字、24 图的全部数据及来源，内含可编辑原生图与 2027 年 AI 投资增速测算页 |
| [逐图映射](slide_chart_map.csv) · [来源](sources.md) | 页号、位置、字段、单位、范围、嵌入关系和公开来源 |
| [结构与缓存](qa/presentation-native.log) · [渲染记录](qa/presentation-render.log) · [独立数据复核](qa/INDEPENDENT_DATA_REVIEW.md) · [独立成页复核](qa/INDEPENDENT_PPT_R2_REVIEW.md) | 分别记录成品结构、渲染与独立验收 |

### 使用 Excel 数据底稿

在“投资增速测算”工作表的蓝色 B4 输入预期的 **2027 年美国境内实际 AI 投资全年增速**，例如 `30%`。第 8 至 10 行会更新 2027—2029 年全年实际 GDP 增速、相对基准的增速差和水平差。投资增速覆盖 −20% 至 87.287731%。六个已运行档位取完整模型结果，档位之间对年度实际 GDP 水平线性插值。股价沿基准，2028 年起投资沿基准季度增速，保留 2027 年末的相对水平差。[原始情景表](../data/ai_stress_annual.csv)

打开“按页查阅”，选择 PPT 页码。点击图题可进入原生图表工作表，点击“配图数据”可查看该图的完整序列。筛选“图中读数”可查看网页版 PPT 的 21 个重点标注。连续序列区分历史、即时估计和预测，误差带的上下界分别列示。

“正文数字”并列给出 PPT 显示精度与复算值。点击“查看输入”可查原始字段、筛选条件及冻结版本文件。“配图数据”的每行注明原始字段、换算和 CSV 行号。单位列区分亿美元、十亿美元、万亿美元及百分比、百分点。截图版的第 10 页选择投资增速较基准低 10 个百分点的情景，底稿中的 G15a 同样标示这一档。[底稿核验](qa/roadshow-workbook.md)

在项目根目录运行，参数为用户提供的原模板。依赖 Python 3、python-pptx、XlsxWriter、openpyxl、lxml、PyMuPDF、Pillow、Playwright、Chromium 和 LibreOffice。模板源文件需要单独保存。制作脚本核对模板 SHA-256。

```sh
python ppt/build_chart_workbook.py
python ppt/build_presentation.py /path/to/sw-ppt-template-v2-footer-source.pptx
python ppt/render_presentation.py
python ppt/verify_chart_workbook.py
python ppt/verify_investment_calculator.py
python ppt/verify_r2.py
python ppt/compare_r2_render.py
python ppt/verify_presentation.py /path/to/sw-ppt-template-v2-footer-source.pptx
```

网页配图取自[正式离线 HTML 图集](../reports/美国季度实际GDP预测_图集.html)。Chromium 实际渲染 21 个复用图位。3 个路演专用图位将已核验的数据传入同页的 SVG 绘图函数。每张网页图独立截图为 1800 × 1200 像素。PPT 等比显示，图题使用同名原生文字框。预览 PDF 从这份 PPT 直接导出。Microsoft PowerPoint 桌面版未实测。

只更新网页版配图及对应 PDF 时，在研究目录运行以下命令。省略 `--captures` 参数可跳过单独保存 PNG。

```sh
python ppt/build_chart_screenshot_deck.py --captures /tmp/gdp-roadshow-html
python ppt/render_presentation.py --screenshot-pdf-only
python ppt/verify_r2.py
```

原生图表版的直接导出使用 LibreOfficeDev 26.8.0.0.alpha0。PPTX 声明微软雅黑，当前环境使用 Noto Sans CJK SC 替代。

贡献柱采用原生 XY 中点及对称半长构建，按正负分别堆叠。嵌入表保留原始贡献、计算公式和可编辑绘图坐标。年度重点值、G01 季度分界和轴标及股票历史图右轴刻度使用原生幻灯片对象。修改原始数据后，如需同步重新计算关键数字或更改轴范围，使用上述脚本重建。

第 [2](qa/r2-compare-slide-02.png)、[4](qa/r2-compare-slide-04.png)、[9](qa/r2-compare-slide-09.png) 页 R1/R2 对照，两侧均为 Impress 直接导出。
