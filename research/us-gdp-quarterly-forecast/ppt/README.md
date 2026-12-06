# PPT-R2 路演交付

沿用审核通过的 R9 研究结果。主件为 13 页 PowerPoint，包含封面及 12 页正文。24 个原生图表各自嵌入可编辑数据工作簿。

| 文件 | 用途 |
|---|---|
| [PowerPoint](AI投资与美国GDP_研究路演.pptx) · [阅读 PDF](AI投资与美国GDP_研究路演.pdf) | 路演稿与同一原生 PPTX 的直接导出 |
| [配图截图、文字可编辑的 PowerPoint](AI投资与美国GDP_研究路演_截图版.pptx) | 12 页正文每页两张独立高清配图；封面文字、页标题、正文、图题、预测口径、来源及页码可编辑 |
| [逐页渲染](qa/slides/) · [总预览](qa/slide-overview.png) | 13 页实际成页 |
| [完整执行指令](PPT_EXECUTION_BRIEF.md) · [文字与配图稿](AI投资与美国GDP_PPT文字与配图.md) | 封面、12 页正文、24 个图位和方法说明 |
| [原生图表底稿](AI投资与美国GDP_PPT图表底稿.xlsx) | 24 张图和同页可见数据，包含三幅新派生图 |
| [逐图映射](slide_chart_map.csv) · [来源](sources.md) | 页号、位置、字段、单位、范围、嵌入关系和公开来源 |
| [结构与缓存](qa/presentation-native.log) · [渲染记录](qa/presentation-render.log) · [独立数据复核](qa/INDEPENDENT_DATA_REVIEW.md) · [独立成页复核](qa/INDEPENDENT_PPT_R2_REVIEW.md) | 分别记录成品结构、渲染与独立验收 |

在项目根目录运行，参数为用户提供的原模板。依赖 Python 3、python-pptx、XlsxWriter、openpyxl、lxml、PyMuPDF、Pillow 和 LibreOffice。模板源文件需要单独保存。制作脚本核对模板 SHA-256。

```sh
python ppt/build_chart_workbook.py
python ppt/build_presentation.py /path/to/sw-ppt-template-v2-footer-source.pptx
python ppt/render_presentation.py
python ppt/verify_chart_workbook.py
python ppt/verify_r2.py
python ppt/compare_r2_render.py
python ppt/verify_presentation.py /path/to/sw-ppt-template-v2-footer-source.pptx
```

直接渲染采用 LibreOfficeDev 26.8.0.0.alpha0（构建号见日志）。PDF 从最终可编辑 PPTX 直接导出，PNG 由 PDF 渲染。配图版从同一 PDF 以 288 dpi 截取图例和绘图区，图题保留为 PowerPoint 文字。只制作配图版时，可在项目根目录运行 `python ppt/build_chart_screenshot_deck.py`。[配图版复核](qa/chart-screenshot-review.md)PPTX 声明微软雅黑，本地渲染环境以 Noto Sans CJK SC 替代。Microsoft PowerPoint 桌面版未实测。

贡献柱采用原生 XY 中点及对称半长构建，按正负分别堆叠。嵌入表保留原始贡献、计算公式和可编辑绘图坐标。年度重点值、G01 季度分界和轴标及股票历史图右轴刻度使用原生幻灯片对象。修改原始数据后，如需同步重新计算关键数字或更改轴范围，使用上述脚本重建。

第 [2](qa/r2-compare-slide-02.png)、[4](qa/r2-compare-slide-04.png)、[9](qa/r2-compare-slide-09.png) 页 R1/R2 对照，两侧均为 Impress 直接导出。
