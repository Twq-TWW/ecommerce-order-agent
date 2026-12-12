"""确定性业务分析：统一指标口径，不依赖大模型或第三方库。"""
import re
import sqlite3
from typing import Iterable
from db_init import DB_PATH, init_db


def _query(sql: str, params: tuple = ()) -> tuple[list[str], list[tuple]]:
    if not DB_PATH.exists():
        init_db()
    connection = sqlite3.connect(DB_PATH)
    try:
        cursor = connection.execute(sql, params)
        return [item[0] for item in cursor.description], cursor.fetchall()
    finally:
        connection.close()


def _markdown_table(headers: Iterable[str], rows: Iterable[Iterable]) -> str:
    headers = list(headers)
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * len(headers)) + " |"]
    for row in rows:
        lines.append("| " + " | ".join(str(value) for value in row) + " |")
    return "\n".join(lines)


def category_analysis(month: str = "") -> str:
    """按品类分析已支付订单；month 格式为 YYYY-MM，留空统计全部月份。"""
    sql = """
        SELECT p.category, COUNT(o.order_id), SUM(o.quantity), ROUND(SUM(o.order_amount), 2)
        FROM orders o JOIN product p ON o.product_id = p.product_id
        WHERE o.pay_status = '已支付'
    """
    params = ()
    if month:
        sql += " AND strftime('%Y-%m', o.order_time) = ?"
        params = (month,)
    sql += " GROUP BY p.category ORDER BY SUM(o.order_amount) DESC"
    headers, rows = _query(sql, params)
    if not rows:
        return "该时间段内没有已支付订单。"
    total = sum(row[3] for row in rows)
    output = [(*row, f"{row[3] / total * 100:.1f}%") for row in rows]
    scope = month or "全部月份"
    return f"统计范围：{scope}\n" + _markdown_table(
        ["品类", "订单量", "销量", "销售额（元）", "销售额占比"], output
    )


def user_level_analysis() -> str:
    """分析各会员等级的已支付消费贡献。"""
    headers, rows = _query("""
        SELECT u.user_level, COUNT(DISTINCT u.user_id), COUNT(o.order_id),
               ROUND(SUM(o.order_amount), 2),
               ROUND(SUM(o.order_amount) / COUNT(DISTINCT u.user_id), 2),
               ROUND(SUM(o.order_amount) / COUNT(o.order_id), 2)
        FROM orders o JOIN user u ON o.user_id = u.user_id
        WHERE o.pay_status = '已支付'
        GROUP BY u.user_level ORDER BY SUM(o.order_amount) DESC
    """)
    if not rows:
        return "暂无已支付订单。"
    return _markdown_table(
        ["用户等级", "下单用户数", "订单量", "销售额（元）", "人均消费（元）", "客单价（元）"], rows
    )


def repurchase_analysis() -> str:
    """复购口径：已支付订单数不少于 2 的用户占全部下单用户的比例。"""
    _, rows = _query("""
        SELECT user_id, COUNT(*) AS cnt FROM orders
        WHERE pay_status = '已支付' GROUP BY user_id
    """)
    if not rows:
        return "暂无已支付订单。"
    total_users = len(rows)
    repeat_users = sum(1 for _, count in rows if count >= 2)
    distribution = {}
    for _, count in rows:
        distribution[count] = distribution.get(count, 0) + 1
    dist_text = "；".join(f"下单{count}次：{distribution[count]}人" for count in sorted(distribution))
    return (
        f"下单用户数：{total_users}人\n\n复购用户数（已支付订单≥2）：{repeat_users}人\n\n"
        f"复购率：{repeat_users / total_users * 100:.1f}%\n\n下单次数分布：{dist_text}"
    )


def monthly_sales_trend() -> str:
    """输出每月已支付销售额及环比。"""
    _, rows = _query("""
        SELECT strftime('%Y-%m', order_time), COUNT(*), ROUND(SUM(order_amount), 2)
        FROM orders WHERE pay_status = '已支付'
        GROUP BY strftime('%Y-%m', order_time) ORDER BY 1
    """)
    output = []
    previous = None
    for month, count, sales in rows:
        change = "—" if not previous else f"{(sales - previous) / previous * 100:.1f}%"
        output.append((month, count, sales, change))
        previous = sales
    return _markdown_table(["月份", "订单量", "销售额（元）", "销售额环比"], output)


def available_months() -> list[str]:
    """返回数据库中有订单的月份，格式 YYYY-MM，按时间倒序。"""
    _, rows = _query("""
        SELECT DISTINCT strftime('%Y-%m', order_time) AS m
        FROM orders ORDER BY m DESC
    """)
    return [row[0] for row in rows if row[0]]


def latest_month() -> str:
    """返回最近一个有数据的月份，格式 YYYY-MM；无数据时返回空串。"""
    months = available_months()
    return months[0] if months else ""


def data_range() -> dict:
    """返回数据覆盖的年份和月份区间，用于界面提示与提示词注入。"""
    _, rows = _query("""
        SELECT MIN(order_time), MAX(order_time) FROM orders
    """)
    start, end = rows[0]
    months = available_months()
    return {
        "start": (start or "")[:10],
        "end": (end or "")[:10],
        "years": sorted({month.split("-")[0] for month in months}),
        "months": list(reversed(months)),
        "latest_month": months[0] if months else "",
    }


def database_summary() -> dict:
    """供界面展示的数据概览。"""
    _, rows = _query("""
        SELECT (SELECT COUNT(*) FROM user), (SELECT COUNT(*) FROM product),
               (SELECT COUNT(*) FROM orders), COUNT(*), ROUND(SUM(order_amount), 2)
        FROM orders WHERE pay_status = '已支付'
    """)
    users, products, orders, paid_orders, sales = rows[0]
    return {"users": users, "products": products, "orders": orders,
            "paid_orders": paid_orders, "sales": sales}


# ---------------------------------------------------------------------------
# 智能体工具包装层
#
# 说明：LangChain 的单输入工具只接受一个字符串参数。如果直接把带多个参数的
# 函数注册为工具，模型一旦多传一个参数就会抛出"参数过多"的错误，导致整次
# 对话失败。因此这里统一包装成"只接收一个文本参数"的工具函数，内部再自行
# 解析月份等条件，保证任何提问方式下工具都能被正常调用。
# ---------------------------------------------------------------------------

def _extract_month(text: str) -> str:
    """从自然语言或工具入参中提取 YYYY-MM；没有则返回空串。

    支持两种写法：
    - 带年份：2026-11、2026/11、2026年11月
    - 只写月份：11月，自动补上数据中最近的年份
    """
    if not text:
        return ""
    match = re.search(r"(20\d{2})\s*[-/年]\s*(\d{1,2})", str(text))
    if match:
        year, month = match.group(1), int(match.group(2))
        if 1 <= month <= 12:
            return f"{year}-{month:02d}"
    match = re.search(r"(\d{1,2})\s*月", str(text))
    if match:
        month = int(match.group(1))
        if 1 <= month <= 12:
            reference = latest_month()
            year = reference.split("-")[0] if reference else "2026"
            return f"{year}-{month:02d}"
    return ""


def category_tool(query: str = "") -> str:
    """品类销售表现。query 可写月份如 2026-11，留空则使用最新月份。"""
    month = _extract_month(query) or latest_month()
    return category_analysis(month)


def user_level_tool(query: str = "") -> str:
    """用户等级消费贡献分析，忽略入参内容。"""
    return user_level_analysis()


def repurchase_tool(query: str = "") -> str:
    """复购率与下单次数分布，忽略入参内容。"""
    return repurchase_analysis()


def trend_tool(query: str = "") -> str:
    """各月销售额与环比，忽略入参内容。"""
    return monthly_sales_trend()


def overview_tool(query: str = "") -> str:
    """数据总览：记录数、时间区间、最新月份与整体销售额。"""
    summary = database_summary()
    info = data_range()
    return (
        f"数据总览\n"
        f"- 用户数：{summary['users']}\n"
        f"- 商品数：{summary['products']}\n"
        f"- 订单总数：{summary['orders']}\n"
        f"- 已支付订单：{summary['paid_orders']}\n"
        f"- 已支付销售额：{summary['sales']:.2f} 元\n"
        f"- 数据区间：{info['start']} 至 {info['end']}\n"
        f"- 覆盖月份：{'、'.join(info['months'])}\n"
        f"- 最新月份：{info['latest_month']}"
    )


def province_ranking(limit: int = 5) -> str:
    """按省份统计已支付订单量和销售额，用于地区排名类问题。"""
    _, rows = _query("""
        SELECT province, COUNT(*), ROUND(SUM(order_amount), 2)
        FROM orders WHERE pay_status = '已支付'
        GROUP BY province ORDER BY COUNT(*) DESC, SUM(order_amount) DESC
    """)
    if not rows:
        return "暂无已支付订单。"
    table = _markdown_table(
        ["省份", "订单量", "销售额（元）"], rows[:max(1, limit)]
    )
    return f"按订单量排序的省份前 {min(limit, len(rows))} 名\n" + table


def fallback_answer(question: str) -> str:
    """大模型调用失败时的兜底：按关键词直接查数据库，保证总能返回真实数据。"""
    text = question or ""
    month = _extract_month(text)
    if any(key in text for key in ["品类", "类别", "分类", "商品结构"]):
        return category_analysis(month or latest_month())
    if any(key in text for key in ["等级", "会员", "分层", "客单价", "人均"]):
        return user_level_analysis()
    if any(key in text for key in ["复购", "回头", "留存"]):
        return repurchase_analysis()
    if any(key in text for key in ["趋势", "环比", "每月", "各月", "月度"]):
        return monthly_sales_trend()
    if any(key in text for key in ["省份", "地区", "城市", "地域", "排名"]):
        return province_ranking(5)
    return overview_tool()

