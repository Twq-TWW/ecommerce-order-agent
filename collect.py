"""采集模块：模拟数据源采集 + CSV 订单导入。

业务主线第一段：电商订单数据采集。
- 模拟采集：生成一套可复现的电商订单数据（等同于从平台接口拉取）
- 文件采集：导入平台导出的订单 CSV，做字段校验、去重、入库
两者都会写入采集日志表 collect_log，便于追溯数据来源。
"""
import csv
import io
from datetime import datetime
from pathlib import Path

from db_init import DB_PATH, init_db

# 订单 CSV 必需字段（顺序无所谓，表头需包含这些列）
ORDER_FIELDS = [
    "order_id", "user_id", "product_id", "quantity",
    "order_amount", "order_time", "pay_status", "province", "city",
]

# 允许的支付状态，其他值按脏数据处理
VALID_PAY_STATUS = {"已支付", "未支付", "已退款"}


def _connect():
    if not DB_PATH.exists():
        init_db()
    import sqlite3
    connection = sqlite3.connect(DB_PATH)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS collect_log (
            log_id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL,
            inserted INTEGER NOT NULL,
            skipped INTEGER NOT NULL,
            note TEXT,
            created_at TEXT NOT NULL
        )
    """)
    return connection


def _log(connection, source: str, inserted: int, skipped: int, note: str = "") -> None:
    connection.execute(
        "INSERT INTO collect_log (source, inserted, skipped, note, created_at) VALUES (?, ?, ?, ?, ?)",
        (source, inserted, skipped, note, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
    )


def collect_mock(force: bool = False) -> dict:
    """模拟采集：重建一套订单数据，并记录采集日志。force=True 会清空重建。"""
    import sqlite3
    if force and DB_PATH.exists():
        DB_PATH.unlink()
    init_db()
    connection = _connect()
    try:
        orders, users, products = connection.execute(
            "SELECT (SELECT COUNT(*) FROM orders), (SELECT COUNT(*) FROM user), (SELECT COUNT(*) FROM product)"
        ).fetchone()
        _log(connection, "模拟数据源", orders, 0, f"用户 {users} 个、商品 {products} 个")
        connection.commit()
    finally:
        connection.close()
    return {"source": "模拟数据源", "inserted": orders, "skipped": 0}


def import_orders_csv(data: bytes, filename: str = "") -> dict:
    """文件采集：导入订单 CSV，逐行校验后入库。

    返回统计：总行数、成功、跳过、跳过原因明细。
    """
    text = data.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    headers = [name.strip() for name in (reader.fieldnames or [])]
    missing = [field for field in ORDER_FIELDS if field not in headers]
    if missing:
        return {
            "ok": False,
            "error": f"缺少必需列：{'、'.join(missing)}",
            "required": ORDER_FIELDS,
            "received": headers,
        }

    connection = _connect()
    inserted = skipped = 0
    reasons: dict[str, int] = {}
    existing = {row[0] for row in connection.execute("SELECT order_id FROM orders")}

    def _skip(reason: str) -> None:
        nonlocal skipped
        skipped += 1
        reasons[reason] = reasons.get(reason, 0) + 1

    try:
        for line_no, row in enumerate(reader, start=2):
            try:
                order_id = int(str(row["order_id"]).strip())
                user_id = int(str(row["user_id"]).strip())
                product_id = int(str(row["product_id"]).strip())
                quantity = int(str(row["quantity"]).strip())
            except (TypeError, ValueError):
                _skip("编号或数量不是整数")
                continue
            if order_id in existing:
                _skip("订单号重复")
                continue

            try:
                amount = round(float(str(row["order_amount"]).strip()), 2)
            except ValueError:
                _skip("金额格式错误")
                continue

            order_time = str(row["order_time"]).strip()
            try:
                datetime.strptime(order_time, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                _skip("下单时间格式错误")
                continue

            status = str(row["pay_status"]).strip()
            if status not in VALID_PAY_STATUS:
                _skip("支付状态不合法")
                continue

            connection.execute(
                """INSERT INTO orders
                   (order_id, user_id, product_id, quantity, order_amount,
                    order_time, pay_status, province, city)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (order_id, user_id, product_id, quantity, amount, order_time, status,
                 str(row["province"]).strip(), str(row["city"]).strip()),
            )
            existing.add(order_id)
            inserted += 1

        _log(connection, f"CSV导入：{filename or '未命名文件'}", inserted, skipped,
             "；".join(f"{k} {v} 行" for k, v in reasons.items()))
        connection.commit()
    finally:
        connection.close()

    return {
        "ok": True,
        "inserted": inserted,
        "skipped": skipped,
        "reasons": reasons,
        "rows_total": inserted + skipped,
    }


def collect_logs(limit: int = 20) -> list[tuple]:
    """读取采集日志，最近的在前面。"""
    connection = _connect()
    try:
        rows = connection.execute(
            "SELECT created_at, source, inserted, skipped, note FROM collect_log "
            "ORDER BY log_id DESC LIMIT ?", (limit,)
        ).fetchall()
    finally:
        connection.close()
    return rows


def csv_template() -> bytes:
    """生成一份订单 CSV 模板，供用户按格式准备数据。"""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(ORDER_FIELDS)
    writer.writerow(["10001", "1", "1", "2", "398.00", "2026-11-05 10:20:00", "已支付", "广东省", "广州市"])
    writer.writerow(["10002", "2", "3", "1", "349.00", "2026-11-08 15:30:00", "已支付", "浙江省", "杭州市"])
    return buffer.getvalue().encode("utf-8-sig")
