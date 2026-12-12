"""LangChain SQL 智能体构建。只有发起对话时才需要安装 LangChain 和配置 API Key。"""

SYSTEM_PREFIX = """你是专业的电商订单数据分析专家，当前使用 SQLite 数据库。
{data_context}
工作规则：
1. 只能执行 SELECT 查询，禁止 INSERT、UPDATE、DELETE、DROP、ALTER 等任何写操作。
2. 自由查数时使用 orders、user、product 三张表，必要时进行关联查询。
3. 金额、订单量等经营指标默认只统计已支付订单，即 pay_status='已支付'；用户明确要求全部订单时除外。
4. 日期使用 SQLite 函数，例如 strftime('%Y-%m', order_time) 按月统计。
5. 涉及品类销售分析时，必须优先调用 category_analysis 工具。
6. 涉及用户等级、会员贡献、客单价对比时，必须优先调用 user_level_analysis 工具。
7. 涉及复购、回头率时，必须优先调用 repurchase_analysis 工具。
8. 涉及月度销售趋势、环比时，必须优先调用 monthly_sales_trend 工具。
9. 不清楚数据范围或提问含糊时，先调用 data_overview 确认数据区间，再继续分析。
10. 用户说“本月”“上个月”“今年”“最近半年”时，必须按上面给出的数据区间换算成具体年月，不要臆测年份。
11. 调用业务工具时，只向工具传入一个普通文本字符串，禁止传数组、字典或列表；不需要条件时传空字符串。
12. 如果某个业务工具调用报错，改用 sql_db_query 直接写 SELECT 查询获取同样结果，不要停在报错上。
13. 最终用中文给出结论，保留关键数字，并附 1～2 条有依据的运营建议。
"""


def build_prefix() -> str:
    """把当前数据年份与月份区间注入提示词，避免模型误判时间。"""
    from analysis import data_range
    info = data_range()
    years = "、".join(info["years"]) or "未知"
    months = "、".join(info["months"]) or "未知"
    latest = info["latest_month"] or "未知"
    context = (
        f"数据说明：本数据库为最新模拟经营数据，订单时间覆盖 {info['start']} 至 {info['end']}，"
        f"涉及年份 {years}，涉及月份 {months}。最近一个有完整数据的月份是 {latest}，"
        f"谈论“本月”“最近一个月”时优先使用该月份。"
    )
    return SYSTEM_PREFIX.format(data_context=context)


def create_agent():
    from langchain_community.utilities import SQLDatabase
    from langchain_community.agent_toolkits import SQLDatabaseToolkit, create_sql_agent
    from langchain_core.tools import Tool

    from analysis import (
        category_tool, user_level_tool, repurchase_tool, trend_tool, overview_tool,
    )
    from db_init import DB_PATH, init_db
    from llm_core import get_llm

    init_db()
    llm = get_llm(temperature=0)
    db = SQLDatabase.from_uri(f"sqlite:///{DB_PATH}")
    toolkit = SQLDatabaseToolkit(db=db, llm=llm)
    business_tools = [
        Tool.from_function(
            name="data_overview", func=overview_tool,
            description="返回数据总览：用户数、商品数、订单数、已支付销售额、数据起止时间和最新月份。"
                        "不清楚数据范围或需要整体情况时先调用本工具。入参是普通文本，可留空。",
            handle_tool_error=True,
        ),
        Tool.from_function(
            name="category_analysis", func=category_tool,
            description="按商品品类统计订单量、销量、销售额和占比。"
                        "入参是一个文本字符串，可写月份如 2026-11；留空自动使用最新月份。",
            handle_tool_error=True,
        ),
        Tool.from_function(
            name="user_level_analysis", func=user_level_tool,
            description="按用户等级统计下单用户数、订单量、销售额、人均消费和客单价。"
                        "入参是普通文本，可留空。",
            handle_tool_error=True,
        ),
        Tool.from_function(
            name="repurchase_analysis", func=repurchase_tool,
            description="统计复购用户数、复购率及下单次数分布。入参是普通文本，可留空。",
            handle_tool_error=True,
        ),
        Tool.from_function(
            name="monthly_sales_trend", func=trend_tool,
            description="统计各月已支付订单量、销售额和销售额环比。入参是普通文本，可留空。",
            handle_tool_error=True,
        ),
    ]
    return create_sql_agent(
        llm=llm,
        toolkit=toolkit,
        extra_tools=business_tools,
        verbose=True,
        agent_type="openai-tools",
        prefix=build_prefix(),
        max_iterations=12,
        handle_parsing_errors=True,
    )


def with_chat_context(question: str, history: list[dict], max_turns: int = 4) -> str:
    """把最近对话拼入问题，支持简单追问；不修改数据库中的任何内容。"""
    recent = history[-max_turns * 2:]
    if not recent:
        return question
    lines = [f"{'用户' if item['role'] == 'user' else '助手'}：{item['content']}" for item in recent]
    return "以下是最近对话，请结合上下文理解本次追问：\n" + "\n".join(lines) + f"\n\n用户本次问题：{question}"
