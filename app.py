"""电商订单数据分析智能体：采集 → 智能体分析 → 报告生成 → 报告导出。"""
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from analysis import database_summary, data_range, fallback_answer
from collect import collect_logs, collect_mock, csv_template, import_orders_csv
from db_init import init_db
from export import export_filename, export_report_docx
from report import generate_report, report_dataset

load_dotenv()
st.set_page_config(page_title="电商订单数据分析智能体", page_icon="📈", layout="wide")
init_db()

# 线上环境（Streamlit Cloud）重启后数据库文件会丢失，首次访问自动采集一批演示数据，
# 保证页面打开就有数可看，不用每次手点「执行模拟采集」。
if database_summary()["orders"] == 0:
    collect_mock(force=True)

info = data_range()
latest = info["latest_month"] or "暂无数据"

st.title("📈 电商订单数据分析智能体")
st.caption(
    f"业务主线：订单数据采集 → 智能体数据分析 → 分析报告生成 → 报告导出　"
    f"｜当前数据：{info['start']} ～ {info['end']}，最新月份 {latest}"
)

step = st.sidebar.radio(
    "业务流程",
    ["① 数据采集", "② 智能体数据分析", "③ 报告生成", "④ 报告导出"],
)
st.sidebar.divider()
st.sidebar.caption(f"数据覆盖 {len(info['months'])} 个完整月份，最新 {latest}")
st.sidebar.caption("②③ 需要 `.env` 中配置大模型密钥；未配置时报告可走规则模板。")


def api_key_present() -> bool:
    from llm_core import get_setting
    return bool(get_setting("LLM_API_KEY", aliases=("OPENAI_API_KEY",)))


# ---------------------------------------------------------------- ① 数据采集
if step == "① 数据采集":
    summary = database_summary()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("订单总数", summary["orders"])
    c2.metric("已支付订单", summary["paid_orders"])
    c3.metric("已支付销售额", f"¥{summary['sales']:,.2f}")
    c4.metric("用户 / 商品", f"{summary['users']} / {summary['products']}")

    st.subheader("采集方式一：模拟数据源")
    st.write("等同于从电商平台接口拉取一批订单数据，按运行日期动态生成最近 6 个完整月份。")
    col_a, col_b = st.columns([1, 3])
    if col_a.button("执行模拟采集", type="primary"):
        result = collect_mock(force=True)
        st.success(f"模拟采集完成，写入订单 {result['inserted']} 条。")
        st.rerun()
    col_b.caption("该操作会清空并重建数据库，回到初始演示状态。")

    st.divider()
    st.subheader("采集方式二：导入订单 CSV")
    st.write("支持导入平台导出的订单明细。系统会做字段校验、订单号去重、类型检查，脏数据自动跳过并记录原因。")
    uploaded = st.file_uploader("选择 CSV 文件", type=["csv"])
    st.download_button(
        "下载 CSV 模板", data=csv_template(), file_name="订单导入模板.csv", mime="text/csv"
    )
    if uploaded is not None and st.button("执行导入"):
        result = import_orders_csv(uploaded.getvalue(), uploaded.name)
        if not result.get("ok"):
            st.error(result.get("error", "导入失败"))
            if result.get("required"):
                st.caption(f"需要列：{'、'.join(result['required'])}")
                st.caption(f"实际列：{'、'.join(result.get('received', []))}")
        else:
            st.success(f"导入完成：成功 {result['inserted']} 条，跳过 {result['skipped']} 条。")
            if result["reasons"]:
                st.info("跳过原因：" + "；".join(f"{k} {v} 行" for k, v in result["reasons"].items()))
            st.rerun()

    st.divider()
    st.subheader("采集日志")
    logs = collect_logs(15)
    if logs:
        st.dataframe(
            [{"采集时间": r[0], "数据来源": r[1], "写入": r[2], "跳过": r[3], "备注": r[4]} for r in logs],
            use_container_width=True, hide_index=True,
        )
    else:
        st.info("暂无采集记录。")

# ---------------------------------------------------------- ② 智能体数据分析
elif step == "② 智能体数据分析":
    summary = database_summary()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("订单总数", summary["orders"])
    c2.metric("已支付订单", summary["paid_orders"])
    c3.metric("已支付销售额", f"¥{summary['sales']:,.2f}")
    c4.metric("复购口径", f"{summary['users']} 位用户")

    if not api_key_present():
        st.warning("尚未配置大模型密钥，智能体问答不可用；可直接改用「③ 报告生成」的规则模板生成报告。")

    if "messages" not in st.session_state:
        st.session_state.messages = []

    latest_label = latest.replace("-", "年") + "月" if latest != "暂无数据" else "最近一个月"
    with st.expander("快捷提问", expanded=False):
        quick_questions = [
            f"{latest_label}各品类的销售表现如何？",
            "各用户等级的消费贡献对比，并给出运营建议",
            "目前的复购率是多少？",
            "最近半年每月销售额趋势及环比如何？",
            "订单量排名前三的省份是哪些？",
            f"{latest_label}总销售额和订单量是多少？",
        ]
        clicked = None
        cols = st.columns(2)
        for i, question in enumerate(quick_questions):
            if cols[i % 2].button(question, use_container_width=True, key=f"q{i}"):
                clicked = question

    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    prompt = clicked or st.chat_input("例如：最近一个月销售额最高的品类是什么？")
    if prompt:
        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)
        with st.chat_message("assistant"):
            try:
                from agent_core import create_agent, with_chat_context
                with st.spinner("智能体正在分析……"):
                    if "agent" not in st.session_state:
                        st.session_state.agent = create_agent()
                    history = st.session_state.messages[:-1]
                    response = st.session_state.agent.invoke(
                        {"input": with_chat_context(prompt, history)}
                    )
                    answer = response.get("output", "未获得有效回答，请换个问法。")
                st.markdown(answer)
                st.session_state.messages.append({"role": "assistant", "content": answer})
            except Exception as exc:
                text = str(exc)
                if "API Key" in text or "api_key" in text.lower():
                    answer = "尚未配置有效的大模型密钥，请填写 `.env` 的 `LLM_API_KEY` 后重启。"
                    st.error(answer)
                else:
                    try:
                        answer = fallback_answer(prompt)
                        st.info("智能体这一轮没有正常返回，已直接查询数据库，下面是真实结果。")
                        st.markdown(answer)
                    except Exception:
                        answer = f"本次调用失败：{text}"
                        st.error(answer)
                st.session_state.messages.append({"role": "assistant", "content": answer})

    if st.session_state.messages and st.button("清空对话"):
        st.session_state.messages = []
        st.rerun()

# -------------------------------------------------------------- ③ 报告生成
elif step == "③ 报告生成":
    st.subheader("生成数据分析报告")
    months = list(reversed(data_range()["months"]))
    month = st.selectbox("分析月份", months) if months else ""
    mode = st.radio(
        "生成方式", ["大模型撰写（需要密钥）", "规则模板生成（无需密钥）"], horizontal=True
    )
    st.caption("两种方式都基于数据库真实计算结果；大模型只负责组织文字，不允许编造数字，失败会自动回退模板。")

    if st.button("生成报告", type="primary"):
        data = report_dataset(month)
        if not data["category_rows"] and not data["trend_rows"]:
            st.error("当前没有可用数据，请先到「① 数据采集」导入或生成数据。")
        else:
            with st.spinner("正在生成报告……"):
                markdown, source = generate_report(data, use_llm=(mode.startswith("大模型")))
            st.session_state["report_md"] = markdown
            st.session_state["report_data"] = data
            st.session_state["report_month"] = month
            st.session_state["report_path"] = ""
            st.success(f"生成完成，方式：{source}")

    if st.session_state.get("report_md"):
        st.divider()
        st.markdown(st.session_state["report_md"])

# -------------------------------------------------------------- ④ 报告导出
else:
    st.subheader("导出报告为 Word")
    markdown = st.session_state.get("report_md")
    data = st.session_state.get("report_data")
    month = st.session_state.get("report_month", "")

    if not markdown or not data:
        st.info("还没有生成报告，请先到「③ 报告生成」点击生成。")
    else:
        st.write(f"待导出报告：{export_filename(month)}（正文 {len(markdown)} 字）")
        with st.expander("预览报告正文"):
            st.markdown(markdown)

        if st.button("生成 Word 文件", type="primary"):
            path = Path("exports") / export_filename(month)
            path.parent.mkdir(exist_ok=True)
            try:
                saved = export_report_docx(markdown, data, path)
                st.session_state["report_path"] = str(saved)
                st.success(f"已生成：{saved.name}")
            except Exception as exc:
                st.error(f"导出失败：{exc}")

        saved_path = st.session_state.get("report_path")
        if saved_path and Path(saved_path).exists():
            content = Path(saved_path).read_bytes()
            st.download_button(
                "下载 Word 报告",
                data=content,
                file_name=Path(saved_path).name,
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                type="primary",
            )
            st.caption("文件含报告正文、数据表格与月度销售额趋势图；系统缺少中文字体时不插图。")
