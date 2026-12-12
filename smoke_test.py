"""不调用大模型的全链路自检：采集 → 分析 → 报告 → 导出。

运行：.venv\\Scripts\\python.exe smoke_test.py
"""
from pathlib import Path

from analysis import (
    category_analysis, data_range, database_summary, monthly_sales_trend,
    repurchase_analysis, user_level_analysis,
)
from collect import collect_logs, collect_mock, csv_template, import_orders_csv
from export import export_report_docx, export_filename
from report import generate_report, render_report_markdown, report_dataset


def main() -> None:
    print("=== ① 数据采集 ===")
    collected = collect_mock(force=True)
    print(f"模拟采集：写入 {collected['inserted']} 条")
    imported = import_orders_csv(csv_template(), "模板.csv")
    assert imported["ok"], imported
    print(f"CSV 导入：成功 {imported['inserted']} 条，跳过 {imported['skipped']} 条")

    summary = database_summary()
    assert summary["users"] == 20, summary
    assert summary["products"] == 12, summary
    assert summary["orders"] >= 500, summary
    print("数据校验通过：", summary)

    info = data_range()
    latest = info["latest_month"]
    print(f"数据区间：{info['start']} ～ {info['end']}，最新月份 {latest}")

    print("\n=== ② 智能体分析（确定性部分）===")
    for name, result in [
        ("品类分析", category_analysis(latest)),
        ("用户等级分析", user_level_analysis()),
        ("复购分析", repurchase_analysis()),
        ("月度趋势", monthly_sales_trend()),
    ]:
        assert result and "暂无" not in result, name
        print(f"{name}：{result.splitlines()[0]}")

    print("\n=== ③ 报告生成 ===")
    data = report_dataset(latest)
    assert data["category_rows"], "当期没有品类数据"
    markdown, source = generate_report(data, use_llm=False)
    assert "电商订单数据分析报告" in markdown
    print(f"报告生成成功：{len(markdown)} 字，来源 {source}")

    print("\n=== ④ 报告导出 ===")
    output = Path("exports") / export_filename(latest)
    saved = export_report_docx(markdown, data, output)
    assert saved.exists() and saved.stat().st_size > 5000, "导出文件异常"
    print(f"Word 导出成功：{saved}（{saved.stat().st_size} 字节）")

    print("\n采集日志：")
    for row in collect_logs(3):
        print(" ", row)

    print("\n全链路自检通过。大模型问答与报告撰写需在 .env 配置真实 API Key 后测试。")


if __name__ == "__main__":
    main()
