"""报告导出模块：把 Markdown 报告导出为 Word（.docx），并插入趋势图。

排版规则：
- 一级标题 -> 文档标题
- 二级标题 -> 标题 1，三级标题 -> 标题 2
- 表格 -> Word 表格（首行加粗、网格线）
- 列表 -> 项目符号 / 编号列表
- 其余非空行 -> 正文段落
"""
import io
import re
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Pt

CJK_FONT_CANDIDATES = [
    "Microsoft YaHei", "SimHei", "PingFang SC", "Hiragino Sans GB",
    "Noto Sans CJK SC", "Source Han Sans SC", "WenQuanYi Zen Hei", "Arial Unicode MS",
]


def _setup_chinese_font(document: Document) -> None:
    style = document.styles["Normal"]
    style.font.name = "微软雅黑"
    style.font.size = Pt(10.5)
    style.element.rPr.rFonts.set(
        "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}eastAsia", "微软雅黑"
    )


def _cjk_font_path() -> str | None:
    """在系统中查找可用中文字体，找不到则返回 None。"""
    try:
        from matplotlib import font_manager
    except Exception:
        return None
    available = {font.name for font in font_manager.fontManager.ttflist}
    for name in CJK_FONT_CANDIDATES:
        if name in available:
            return font_manager.findfont(name, fallback_to_default=False)
    return None


def make_trend_chart(data: dict) -> bytes | None:
    """生成月度销售额趋势图，返回 PNG 字节；缺少中文字体时返回 None。"""
    if not data.get("trend_rows") or len(data["trend_rows"]) < 2:
        return None
    font_path = _cjk_font_path()
    if not font_path:
        return None

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager

    font_manager.fontManager.addfont(font_path)
    plt.rcParams["font.family"] = font_manager.FontProperties(fname=font_path).get_name()
    plt.rcParams["axes.unicode_minus"] = False

    months = [row[0] for row in data["trend_rows"]]
    sales = [row[2] for row in data["trend_rows"]]

    figure, axis = plt.subplots(figsize=(7, 3.2), dpi=150)
    axis.plot(months, sales, marker="o", linewidth=2, color="#2f6fdd")
    for x, y in zip(months, sales):
        axis.annotate(f"{y:,.0f}", (x, y), textcoords="offset points", xytext=(0, 8),
                      ha="center", fontsize=8)
    axis.set_title("月度销售额趋势（元）", fontsize=11)
    axis.grid(True, linestyle="--", alpha=0.4)
    axis.spines["top"].set_visible(False)
    axis.spines["right"].set_visible(False)
    figure.tight_layout()

    buffer = io.BytesIO()
    figure.savefig(buffer, format="png")
    plt.close(figure)
    return buffer.getvalue()


def _add_table(document: Document, lines: list[str]) -> None:
    rows = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in lines]
    if len(rows) < 2:
        return
    header, body = rows[0], rows[2:] if set("".join(rows[1])) <= set("-:| ") else rows[1:]
    table = document.add_table(rows=1, cols=len(header))
    table.style = "Table Grid"
    for index, text in enumerate(header):
        cell = table.rows[0].cells[index]
        cell.text = ""
        run = cell.paragraphs[0].add_run(text)
        run.bold = True
    for row in body:
        cells = table.add_row().cells
        for index, text in enumerate(row[:len(header)]):
            cells[index].text = text
    document.add_paragraph()


def _add_paragraph(document: Document, text: str, style: str | None = None) -> None:
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text).strip()
    paragraph = document.add_paragraph(style=style) if style else document.add_paragraph()
    paragraph.add_run(text)


def export_report_docx(markdown: str, data: dict, output: str | Path, title: str = "") -> Path:
    """把 Markdown 报告导出为 docx，并在“月度趋势”章节后插入趋势图。"""
    document = Document()
    _setup_chinese_font(document)
    section = document.sections[0]
    section.left_margin = Cm(2.4)
    section.right_margin = Cm(2.4)

    chart = make_trend_chart(data)
    chart_inserted = False

    lines = markdown.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index].rstrip()
        stripped = line.strip()

        if not stripped:
            index += 1
            continue

        if stripped.startswith("|"):
            block = []
            while index < len(lines) and lines[index].strip().startswith("|"):
                block.append(lines[index])
                index += 1
            _add_table(document, block)
            continue

        if stripped.startswith("# "):
            heading = document.add_heading(stripped[2:].strip(), level=0)
            heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif stripped.startswith("## "):
            document.add_heading(stripped[3:].strip(), level=1)
        elif stripped.startswith("### "):
            document.add_heading(stripped[4:].strip(), level=2)
        elif re.match(r"^- ", stripped):
            _add_paragraph(document, stripped[2:], style="List Bullet")
        elif re.match(r"^\d+\.\s", stripped):
            _add_paragraph(document, re.sub(r"^\d+\.\s", "", stripped), style="List Number")
        else:
            _add_paragraph(document, stripped)

        # 月度趋势章节结束后插入趋势图
        if (chart and not chart_inserted and stripped.startswith("## 五")
                and "趋势" in stripped):
            document.add_picture(io.BytesIO(chart), width=Cm(15.5))
            document.add_paragraph("图 1  月度销售额趋势")
            chart_inserted = True
        index += 1

    if chart and not chart_inserted:
        document.add_page_break()
        document.add_picture(io.BytesIO(chart), width=Cm(15.5))
        document.add_paragraph("图 1  月度销售额趋势")

    path = Path(output)
    if title:
        path = path.with_name(title + path.suffix)
    path.parent.mkdir(parents=True, exist_ok=True)
    document.save(path)
    return path


def export_filename(month: str = "") -> str:
    """生成导出文件名，例如 电商订单数据分析报告_2026-11.docx"""
    stamp = month or "全部月份"
    return f"电商订单数据分析报告_{stamp}.docx"
