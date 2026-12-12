"""FastAPI 接口层：把四段业务流程封装成 HTTP 服务。

接口清单
- GET  /health          服务健康检查，返回数据区间与记录数
- GET  /months          可选分析月份列表
- POST /analyze         自然语言提问，返回智能体分析结论
- POST /report          生成 Markdown 分析报告（规则模板 / 大模型）
- POST /report/export   生成并下载 Word 报告

启动：
    uvicorn api:app --host 0.0.0.0 --port 8000
接口文档（自动生成，可直接截图进论文）：
    http://127.0.0.1:8000/docs
"""
from __future__ import annotations

from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from analysis import available_months, data_range, database_summary, fallback_answer
from db_init import init_db
from export import export_filename, export_report_docx
from report import generate_report, report_dataset

EXPORT_DIR = Path(__file__).resolve().parent / "exports"

app = FastAPI(
    title="电商订单数据分析智能体 API",
    description="基于 LangChain 的电商用户订单数据分析智能体：采集 → 分析 → 报告 → 导出",
    version="1.0.0",
)

_agent = None


def get_agent():
    """懒加载 SQL 智能体，避免服务启动时就要求配置密钥。"""
    global _agent
    if _agent is None:
        from agent_core import create_agent
        _agent = create_agent()
    return _agent


@app.on_event("startup")
def _startup() -> None:
    init_db()
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)


# ------------------------------------------------------------------ 请求模型
class AnalyzeRequest(BaseModel):
    question: str = Field(..., min_length=1, description="自然语言问题，例如：最近一个月各品类销售表现如何？")
    use_fallback: bool = Field(True, description="智能体失败时是否退化为直接查库")


class ReportRequest(BaseModel):
    month: str = Field("", description="分析月份，格式 YYYY-MM；留空取最新月份")
    mode: Literal["template", "llm"] = Field("template", description="template=规则模板，llm=大模型撰写")


# ------------------------------------------------------------------ 基础接口
@app.get("/health", summary="健康检查")
def health() -> dict:
    summary = database_summary()
    info = data_range()
    return {
        "status": "ok",
        "orders": summary["orders"],
        "paid_orders": summary["paid_orders"],
        "sales": summary["sales"],
        "users": summary["users"],
        "products": summary["products"],
        "data_start": info["start"],
        "data_end": info["end"],
        "latest_month": info["latest_month"],
    }


@app.get("/months", summary="可选分析月份")
def months() -> dict:
    return {"months": available_months()}


# ------------------------------------------------------------------ 智能体分析
@app.post("/analyze", summary="自然语言提问")
def analyze(payload: AnalyzeRequest) -> dict:
    question = payload.question.strip()
    try:
        result = get_agent().invoke({"input": question})
        answer = result.get("output") or "未获得有效回答，请换个问法。"
        return {"question": question, "answer": answer, "source": "agent"}
    except Exception as exc:  # 密钥缺失、模型超时、工具异常等
        if not payload.use_fallback:
            raise HTTPException(status_code=500, detail=f"智能体调用失败：{exc}") from exc
        try:
            return {"question": question, "answer": fallback_answer(question),
                    "source": "fallback", "note": f"智能体失败，已直接查库：{exc}"}
        except Exception as inner:
            raise HTTPException(status_code=500, detail=f"分析失败：{inner}") from inner


# ------------------------------------------------------------------ 报告生成
@app.post("/report", summary="生成 Markdown 报告")
def report(payload: ReportRequest) -> dict:
    data = report_dataset(payload.month)
    markdown, source = generate_report(data, use_llm=payload.mode == "llm")
    return {
        "month": data["target_month"] or "全部月份",
        "source": source,
        "markdown": markdown,
        "chars": len(markdown),
    }


@app.post("/report/export", summary="导出 Word 报告")
def report_export(payload: ReportRequest) -> FileResponse:
    data = report_dataset(payload.month)
    markdown, _ = generate_report(data, use_llm=payload.mode == "llm")
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    output = EXPORT_DIR / export_filename(data["target_month"])
    saved = export_report_docx(markdown, data, output)
    if not saved.exists():
        raise HTTPException(status_code=500, detail="生成 Word 失败")
    return FileResponse(
        path=saved,
        filename=saved.name,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
#（注：内容由AI生成）
