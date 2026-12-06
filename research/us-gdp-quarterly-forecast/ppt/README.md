# PPT-R1 路演制作

本提交交付已核对的文字、图表映射与原生 Excel 底稿，模板制作和逐页验收待原始 PPTX 到位。

| 文件 | 用途 |
|---|---|
| [完整执行指令](PPT_EXECUTION_BRIEF.md) | PR #9 确认的封面、12页正文、24图及验收标准 |
| [文字与配图稿](AI投资与美国GDP_PPT文字与配图.md) | 逐页标题、两段正文、图位、方法 |
| [原生图表底稿](AI投资与美国GDP_PPT图表底稿.xlsx) | 24 张图和同页可见数据，包含三幅新派生图 |
| [逐图映射](slide_chart_map.csv) · [来源](sources.md) | 页号、左右位置、范围、字段与公开数据入口 |
| [工作簿核验](qa/workbook.log) · [独立数据复核](qa/INDEPENDENT_DATA_REVIEW.md) | 原生图、数值、冻结检查以及逐页文字复核 |

在项目根目录运行以下命令。使用 Python 3、XlsxWriter、openpyxl 和 lxml。

```sh
python ppt/build_chart_workbook.py
python ppt/verify_chart_workbook.py
```

原模板预期文件为 `sw-ppt-template-v2-footer-source.pptx`，备用为 `sw-ppt-template-v2.pptx`。两者在本运行环境指定目录、已挂载文件和仓库历史中均未找到。技能可读取模板版式说明，但二进制资产读取失败。已连接模板库也未返回所需模板。原封面、母版、品牌页脚及标题和正文占位符需从源文件继承。当前版本的底稿核验范围限 Excel。PPTX、PDF、13页成页渲染、PPT嵌入数据关系及整套独立视觉验收待完成。
