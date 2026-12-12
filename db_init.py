"""SQLite 数据库初始化：仅使用 Python 标准库。

模拟数据按运行当天动态生成：自动取最近 6 个完整月份，
保证任何时候运行都不会出现"数据停留在往年"的情况。
"""
from pathlib import Path
import random
import sqlite3
from datetime import date, datetime, timedelta

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "ecommerce_orders.db"


def recent_months(count: int = 6) -> list[tuple[int, int]]:
    """返回最近 count 个完整月份，按时间正序，例如 [(2026, 6), ..., (2026, 11)]。"""
    today = date.today()
    year, month = today.year, today.month - 1
    if month == 0:
        year, month = year - 1, 12
    months = []
    for _ in range(count):
        months.append((year, month))
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return list(reversed(months))


def insert_mock_data(cursor: sqlite3.Cursor) -> None:
    random.seed(42)
    months = recent_months(6)
    years_on_sale = sorted({year for year, _ in months})
    register_base = datetime(years_on_sale[0], 1, 1)

    cursor.execute("SELECT COUNT(*) FROM user")
    if cursor.fetchone()[0] == 0:
        levels = ["普通会员", "白银会员", "黄金会员", "铂金会员"]
        provinces = ["广东省", "浙江省", "江苏省", "山东省", "四川省", "湖北省"]
        users = []
        for i in range(1, 21):
            register_time = register_base + timedelta(days=random.randint(0, 120))
            users.append((
                f"用户{i:02d}", register_time.strftime("%Y-%m-%d %H:%M:%S"),
                random.choice(levels), random.choice(provinces)
            ))
        cursor.executemany(
            "INSERT INTO user (user_name, register_time, user_level, province) VALUES (?, ?, ?, ?)",
            users,
        )

    cursor.execute("SELECT COUNT(*) FROM product")
    if cursor.fetchone()[0] == 0:
        products = [
            ("无线蓝牙耳机", "数码配件", 199.00), ("机械键盘", "电脑外设", 349.00),
            ("便携显示器", "电脑外设", 899.00), ("智能手环", "数码配件", 249.00),
            ("纯棉T恤", "服饰", 89.00), ("运动跑鞋", "服饰", 299.00),
            ("连帽卫衣", "服饰", 159.00), ("保温杯", "家居用品", 129.00),
            ("香薰加湿器", "家居用品", 189.00), ("零食大礼包", "食品", 59.90),
            ("挂耳咖啡", "食品", 79.00), ("坚果礼盒", "食品", 139.00),
        ]
        cursor.executemany("INSERT INTO product (product_name, category, price) VALUES (?, ?, ?)", products)

    cursor.execute("SELECT COUNT(*) FROM orders")
    if cursor.fetchone()[0] == 0:
        city_map = {
            "广东省": ["广州市", "深圳市"], "浙江省": ["杭州市", "宁波市"],
            "江苏省": ["南京市", "苏州市"], "山东省": ["济南市", "青岛市"],
            "四川省": ["成都市"], "湖北省": ["武汉市"],
        }
        cursor.execute("SELECT user_id, user_level, province FROM user ORDER BY user_id")
        user_rows = cursor.fetchall()
        # 前 12 位为活跃用户，后 8 位仅下单一次，避免演示数据出现不真实的 100% 复购率。
        weighted_users = []
        for user_id, level, province in user_rows[:12]:
            weight = {"普通会员": 1, "白银会员": 2, "黄金会员": 3, "铂金会员": 4}[level]
            weighted_users.extend([(user_id, province)] * weight)
        selected_users = [random.choice(weighted_users) for _ in range(492)]
        selected_users.extend((user_id, province) for user_id, _, province in user_rows[12:])
        random.shuffle(selected_users)

        # 最近一个月模拟大促，订单量上浮，便于演示趋势与环比
        weights = [12, 12, 14, 16, 16, 30]
        month_options = months
        orders = []
        for user_id, province in selected_users:
            product_id = random.randint(1, 12)
            quantity = random.choices([1, 2, 3, 4, 5], weights=[50, 25, 15, 7, 3])[0]
            cursor.execute("SELECT price FROM product WHERE product_id = ?", (product_id,))
            price = cursor.fetchone()[0]
            year, month = random.choices(month_options, weights=weights)[0]
            order_time = datetime(year, month, random.randint(1, 28)) + timedelta(
                hours=random.randint(8, 22), minutes=random.randint(0, 59)
            )
            status = "已支付" if random.random() > 0.08 else "未支付"
            orders.append((
                user_id, product_id, quantity, round(price * quantity, 2),
                order_time.strftime("%Y-%m-%d %H:%M:%S"), status,
                province, random.choice(city_map[province]),
            ))
        cursor.executemany(
            """INSERT INTO orders
               (user_id, product_id, quantity, order_amount, order_time, pay_status, province, city)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            orders,
        )


def init_db(force: bool = False) -> Path:
    """创建数据库。force=True 会重建测试数据库，仅用于本地演示。"""
    if force and DB_PATH.exists():
        DB_PATH.unlink()
    connection = sqlite3.connect(DB_PATH)
    try:
        connection.executescript("""
        CREATE TABLE IF NOT EXISTS user (
          user_id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_name TEXT NOT NULL,
          register_time TEXT NOT NULL,
          user_level TEXT NOT NULL,
          province TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS product (
          product_id INTEGER PRIMARY KEY AUTOINCREMENT,
          product_name TEXT NOT NULL,
          category TEXT NOT NULL,
          price REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS orders (
          order_id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER NOT NULL,
          product_id INTEGER NOT NULL,
          quantity INTEGER NOT NULL,
          order_amount REAL NOT NULL,
          order_time TEXT NOT NULL,
          pay_status TEXT NOT NULL,
          province TEXT NOT NULL,
          city TEXT NOT NULL,
          FOREIGN KEY (user_id) REFERENCES user(user_id),
          FOREIGN KEY (product_id) REFERENCES product(product_id)
        );
        CREATE INDEX IF NOT EXISTS idx_orders_time ON orders(order_time);
        CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id);
        CREATE INDEX IF NOT EXISTS idx_orders_product ON orders(product_id);
        """)
        insert_mock_data(connection.cursor())
        connection.commit()
    finally:
        connection.close()
    return DB_PATH


if __name__ == "__main__":
    path = init_db()
    print(f"数据库初始化完成：{path}")
