"""报告生成模块：把分析结果组织成数据分析报告。

两条路径：
- 模板生成（render_report_markdown）：纯规则拼接，不依赖大模型，任何环境都能出报告
- 大模型生成（generate_report_with_llm）：把结构化数据交给模型撰写，失败自动回退模板

所有结论都基于数据库真实计算结果，不允许模型编造数字。
"""
from datetime import datetime

from analysis import _markdown_table, _query, available_months, data_range, database_summary


def report_dataset(month: str = "") -> dict:
    """汇总生成报告所需的全部结构化数据。month 格式 YYYY-MM，留空取最新月份。

    口径说明：品类、用户分层、复购、区域四部分按当期月份过滤；
    月度趋势始终展示全部月份，用于观察走势。
    """
    months = available_months()
    target = month if month in months else (months[0] if months else "")
    month_condition = " AND strftime('%Y-%m', o.order_time) = ?" if target else ""
    month_params = (target,) if target else ()

    headers, rows = _query("""
        SELECT p.category, COUNT(o.order_id), SUM(o.quantity), ROUND(SUM(o.order_amount), 2)
        FROM orders o JOIN product p ON o.product_id = p.product_id
        WHERE o.pay_status = '已支付'
    """ + month_condition + """
        GROUP BY p.category ORDER BY SUM(o.order_amount) DESC
    """, month_params)
    total_sales = sum(row[3] for row in rows) if rows else 0
    category_rows = [
        (row[0], row[1], row[2], row[3], f"{row[3] / total_sales * 100:.1f}%" if total_sales else "0%")
        for row in rows
    ]

    _, level_rows = _query("""
        SELECT u.user_level, COUNT(DISTINCT u.user_id), COUNT(o.order_id),
               ROUND(SUM(o.order_amount), 2),
               ROUND(SUM(o.order_amount) / COUNT(DISTINCT u.user_id), 2),
               ROUND(SUM(o.order_amount) / COUNT(o.order_id), 2)
        FROM orders o JOIN user u ON o.user_id = u.user_id
        WHERE o.pay_status = '已支付'
    """ + month_condition + """
        GROUP BY u.user_level ORDER BY SUM(o.order_amount) DESC
    """, month_params)

    _, repurchase_rows = _query("""
        SELECT user_id, COUNT(*) FROM orders o WHERE pay_status = '已支付'
    """ + month_condition + """
        GROUP BY user_id
    """, month_params)
    repurchase_users = len(repurchase_rows)
    repeat_users = sum(1 for _, count in repurchase_rows if count >= 2)
    repeat_rate = f"{repeat_users / repurchase_users * 100:.1f}%" if repurchase_users else "0%"

    _, trend_rows = _query("""
        SELECT strftime('%Y-%m', order_time), COUNT(*), ROUND(SUM(order_amount), 2)
        FROM orders WHERE pay_status = '已支付'
        GROUP BY 1 ORDER BY 1
    """)
    trend = []
    previous = None
    for month_label, count, sales in trend_rows:
        change = "—" if previous is None else f"{(sales - previous) / previous * 100:.1f}%"
        trend.append((month_label, count, sales, change))
        previous = sales

    _, province_rows = _query("""
        SELECT province, COUNT(*), ROUND(SUM(order_amount), 2)
        FROM orders o WHERE pay_status = '已支付'
    """ + month_condition + """
        GROUP BY province ORDER BY COUNT(*) DESC
    """, month_params)

    # 当期口径概览（与报告标题声称的月份一致）
    _, period_rows = _query("""
        SELECT COUNT(*), SUM(CASE WHEN pay_status = '已支付' THEN 1 ELSE 0 END),
               ROUND(SUM(CASE WHEN pay_status = '已支付' THEN order_amount ELSE 0 END), 2)
        FROM orders o WHERE 1 = 1
    """ + month_condition, month_params)
    period_orders, period_paid, period_sales = period_rows[0]
    period = {
        "orders": period_orders or 0,
        "paid_orders": period_paid or 0,
        "sales": period_sales or 0.0,
    }


    return {
        "target_month": target,
        "summary": database_summary(),
        "period": period,
        "range": data_range(),
        "category_headers": ["品类", "订单量", "销量", "销售额（元）", "销售额占比"],
        "category_rows": category_rows,
        "level_headers": ["用户等级", "下单用户数", "订单量", "销售额（元）", "人均消费（元）", "客单价（元）"],
        "level_rows": level_rows,
        "repurchase": {
            "buyers": repurchase_users,
            "repeat": repeat_users,
            "rate": repeat_rate,
        },
        "trend_headers": ["月份", "订单量", "销售额（元）", "销售额环比"],
        "trend_rows": trend,
        "province_headers": ["省份", "订单量", "销售额（元）"],
        "province_rows": province_rows[:5],
    }


def _insights(data: dict) -> list[str]:
    """按规则从数据里提炼结论，避免空话。"""
    points = []
    if data["category_rows"]:
        top = data["category_rows"][0]
        points.append(f"{top[0]}是当期销售额第一的品类，贡献 {top[3]:.2f} 元，占比 {top[4]}。")
        if len(data["category_rows"]) > 1:
            last = data["category_rows"][-1]
            points.append(f"{last[0]}销售额占比仅 {last[4]}，属于需要评估投入产出比的尾部品类。")

    if data["level_rows"]:
        top_level = data["level_rows"][0]
        points.append(
            f"{top_level[0]}贡献销售额 {top_level[3]:.2f} 元，人均消费 {top_level[4]:.2f} 元，是当前最核心的消费群体。"
        )

    points.append(
        f"已支付下单用户 {data['repurchase']['buyers']} 人，其中复购用户 "
        f"{data['repurchase']['repeat']} 人，复购率 {data['repurchase']['rate']}。"
    )

    if data["trend_rows"]:
        last = data["trend_rows"][-1]
        label = "较上月上升" if last[3] not in ("—",) and not last[3].startswith("-") else "较上月下降"
        if last[3] != "—":
            points.append(f"{last[0]}销售额 {last[2]:.2f} 元，{label} {last[3].lstrip('-')}。")

    if data["province_rows"]:
        first = data["province_rows"][0]
        share = first[1] / sum(row[1] for row in data["province_rows"]) * 100
        points.append(f"{first[0]}订单量最高（{first[1]} 单），占前五省份的 {share:.1f}%，区域集中度偏高。")

    return points


def _suggestions(data: dict) -> list[str]:
    tips = []
    if data["category_rows"]:
        tips.append(f"对 {data['category_rows'][0][0]} 保持主推资源和库存优先，把它作为销售额基本盘。")
        if len(data["category_rows"]) > 1:
            tips.append(f"对 {data['category_rows'][-1][0]} 做一次商品结构与定价复核，判断是否收缩 SKU。")
    if data["level_rows"]:
        tips.append(f"针对 {data['level_rows'][0][0]} 设计专属权益，提升高价值用户的复购与客单价。")
    if data["repurchase"]["buyers"]:
        tips.append("对仅下单 1 次的用户做二次触达（优惠券或关联推荐），把复购率往上拉。")
    if data["trend_rows"] and data["trend_rows"][-1][3] != "—":
        tips.append("结合月度环比波动排查大促与日常节奏，避免销售额过度依赖单月活动。")
    return tips


def render_report_markdown(data: dict) -> str:
    """纯模板生成报告，不需要大模型。"""
    rng = data["range"]
    target = data["target_month"] or "全部月份"
    summary = data["summary"]
    period = data["period"]
    lines = [
        "# 电商订单数据分析报告",
        "",
        f"报告生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"统计口径：仅统计已支付订单；当期分析月份：{target}",
        f"数据覆盖：{rng['start']} 至 {rng['end']}（共 {len(rng['months'])} 个月）",
        "",
        "## 一、数据概览",
        "",
        f"- 当期订单量：{period['orders']} 单，其中已支付 {period['paid_orders']} 单",
        f"- 当期已支付销售额：{period['sales']:.2f} 元",
        f"- 全周期累计：订单 {summary['orders']} 单，已支付 {summary['paid_orders']} 单，销售额 {summary['sales']:.2f} 元",
        f"- 库内用户 {summary['users']} 位、商品 {summary['products']} 个",
        "",
        "## 二、品类结构",
        "",
        "（当期口径，按销售额降序）",
        "",
        _markdown_table(data["category_headers"], data["category_rows"]) if data["category_rows"] else "当期没有已支付订单。",
        "",
        "## 三、用户分层",
        "",
        "（当期口径）",
        "",
        _markdown_table(data["level_headers"], data["level_rows"]) if data["level_rows"] else "暂无数据。",
        "",
        "## 四、复购与留存",
        "",
        f"- 当期已支付下单用户：{data['repurchase']['buyers']} 人",
        f"- 当期复购用户（当期已支付订单≥2 单）：{data['repurchase']['repeat']} 人",
        f"- 当期复购率：{data['repurchase']['rate']}",
        "",
        "## 五、月度趋势",
        "",
        "（全周期口径，用于观察走势）",
        "",
        _markdown_table(data["trend_headers"], data["trend_rows"]) if data["trend_rows"] else "暂无数据。",
        "",
        "## 六、区域表现（前五省份）",
        "",
        "（当期口径，按订单量降序）",
        "",
        _markdown_table(data["province_headers"], data["province_rows"]) if data["province_rows"] else "暂无数据。",
        "",
        "## 七、主要结论",
        "",
    ]
    lines += [f"{index}. {point}" for index, point in enumerate(_insights(data), start=1)]
    lines += ["", "## 八、运营建议", ""]
    lines += [f"{index}. {tip}" for index, tip in enumerate(_suggestions(data), start=1)]
    return "\n".join(lines)


REPORT_SYSTEM = """你是电商数据分析师，负责把已计算好的指标写成正式的数据分析报告。

硬性要求：
1. 所有数字只能来自用户提供的数据表，禁止自行计算新数字，禁止编造。
2. 不得虚构销量排名、行业对比、认证、预测和平台数据。
3. 结论必须能对应到具体数字，不要写"整体表现良好"这类空话。
4. 建议要可执行，落到品类、用户、复购、趋势上。
5. 涉及占比、环比、同比等比较关系时，必须写出具体百分比或倍数（例如"占全周期的 30.5%"），
   禁止用"比重较高""明显提升""增长显著"这类没有数字的模糊表述。
"""

REPORT_USER = """请基于下面的数据写一份中文数据分析报告，使用 Markdown 格式。

【报告元信息】
统计口径：{scope}
当期分析月份：{target}
数据覆盖：{start} 至 {end}

【数据概览】
{summary}

【品类结构】
{category}

【用户分层】
{level}

【复购与留存】
{repurchase}

【月度趋势】
{trend}

【区域表现】
{province}

报告结构要求：
# 电商订单数据分析报告
## 一、数据概览
## 二、品类结构
## 三、用户分层
## 四、复购与留存
## 五、月度趋势
## 六、区域表现
## 七、主要结论
## 八、运营建议

要求：表格保留原有数据；结论与建议各 4～6 条，每条都能追溯到具体数字；不要输出分析过程，只输出报告正文。
"""


def generate_report_with_llm(data: dict, llm=None) -> tuple[str, str]:
    """让大模型撰写报告。返回 (markdown, 模式)。失败时回退模板。"""
    if llm is None:
        from llm_core import get_llm
        llm = get_llm(temperature=0.3)

    from langchain_core.messages import HumanMessage, SystemMessage

    payload = {
        "scope": "仅统计已支付订单",
        "target": data["target_month"] or "全部月份",
        "start": data["range"]["start"],
        "end": data["range"]["end"],
        "summary": (
            f"当期订单 {data['period']['orders']} 单（已支付 {data['period']['paid_orders']}），"
            f"当期已支付销售额 {data['period']['sales']:.2f} 元，"
            f"占全周期已支付销售额（{data['summary']['sales']:.2f} 元）的 "
            f"{(data['period']['sales'] / data['summary']['sales'] * 100 if data['summary']['sales'] else 0):.1f}%；"
            f"全周期订单 {data['summary']['orders']} 单，已支付销售额 {data['summary']['sales']:.2f} 元；"
            f"库内用户 {data['summary']['users']} 位、商品 {data['summary']['products']} 个"
        ),
        "category": _markdown_table(data["category_headers"], data["category_rows"]) if data["category_rows"] else "无数据",
        "level": _markdown_table(data["level_headers"], data["level_rows"]) if data["level_rows"] else "无数据",
        "repurchase": (
            f"下单用户 {data['repurchase']['buyers']} 人，复购用户 {data['repurchase']['repeat']} 人，"
            f"复购率 {data['repurchase']['rate']}"
        ),
        "trend": _markdown_table(data["trend_headers"], data["trend_rows"]) if data["trend_rows"] else "无数据",
        "province": _markdown_table(data["province_headers"], data["province_rows"]) if data["province_rows"] else "无数据",
    }
    messages = [
        SystemMessage(content=REPORT_SYSTEM),
        HumanMessage(content=REPORT_USER.format(**payload)),
    ]
    result = llm.invoke(messages)
    text = (result.content or "").strip()
    if not text.startswith("#"):
        text = "# 电商订单数据分析报告\n\n" + text
    return text, "大模型生成"


def generate_report(data: dict, use_llm: bool = True) -> tuple[str, str]:
    """报告生成入口：优先大模型，失败回退规则模板。"""
    if not use_llm:
        return render_report_markdown(data), "规则模板"
    try:
        return generate_report_with_llm(data)
    except Exception as exc:
        note = f"（大模型调用失败，已改用规则模板生成：{type(exc).__name__}）"
        return render_report_markdown(data) + f"\n\n{note}", "规则模板（回退）"
#（注：内容由AI生成）
