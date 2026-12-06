# 美国数据中心选后审批变化

研究窗口为2026年11月4日-12月6日。结论、动态图集、可编辑PPT、可复算Excel及逐州和逐件来源见本目录。

- [研究结论](选后审批变化_20261206_研究结论.md)
- [演示文稿](成品/选后审批变化_20261206.pptx)
- [Excel底稿](成品/选后审批变化_20261206.xlsx)
- [HTML图集](成品/选后审批变化_20261206.html)（下载后用浏览器打开）
- [来源清单](data/来源.csv)
- [逐州核查](data/50州.csv)、[事件表](data/事件.csv)、[得州许可样本](data/得州样本.csv)、[受影响项目](data/项目.csv)、[水务登记](data/水务.csv)
- [验收记录](选后审批变化_20261206_事实与渲染验收.md)

## 重现

使用Python 3，安装 `python-pptx` 和 `openpyxl`。在本目录运行：

```sh
python build.py /path/to/sw-ppt-template-v2-footer-source.pptx
```

PPT继承用户提供模板第3页的母版、原生占位符和页脚。原始模板需由持有人单独提供。研究输入为 `data/` 与 `slides.json`，HTML资源内联。

## R2 HTML先审

- [同一HTML入口](成品/选后审批变化_20261206.html) · [R2原生Excel](成品/选后审批变化_20261206_R2.xlsx)
- [R2研究结论与逐项回应](选后审批变化_20261206_R2研究与回应.md) · [R2数据与来源](data/r2/)
- 重现命令为 `python build_r2.py`。该命令只生成R2 HTML、Excel和绘图CSV。上面的PPT与无R2后缀的Excel属于上一版。
