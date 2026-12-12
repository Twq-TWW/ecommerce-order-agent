"""统一的大模型配置与初始化。

配置读取顺序：系统环境变量 / .env 文件 -> Streamlit secrets。
这样本地开发用 .env，部署到 Streamlit Cloud 用网页后台的 Secrets，代码不用改。
"""
import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

DEFAULT_MODEL = "deepseek-chat"
DEFAULT_BASE_URL = "https://api.deepseek.com"


def _read_streamlit_secret(key: str) -> str:
    """读取 Streamlit secrets；本地没有 secrets.toml 时静默返回空串。"""
    try:
        import streamlit as st
        value = st.secrets[key]
    except Exception:
        return ""
    return str(value).strip() if value else ""


def get_setting(key: str, default: str = "", aliases: tuple[str, ...] = ()) -> str:
    """按"环境变量/行 env -> Streamlit secrets -> 默认值"的顺序取配置。"""
    for name in (key, *aliases):
        value = os.getenv(name)
        if value and value.strip() and not value.strip().startswith("请替换"):
            return value.strip()
    for name in (key, *aliases):
        value = _read_streamlit_secret(name)
        if value and not value.startswith("请替换"):
            return value
    return default


def get_api_key() -> str:
    api_key = get_setting("LLM_API_KEY", aliases=("OPENAI_API_KEY",))
    if not api_key:
        raise ValueError(
            "未配置有效 API Key。本地请填写 .env 的 LLM_API_KEY；"
            "线上部署请在 Streamlit Secrets 中配置 LLM_API_KEY。"
        )
    return api_key


def get_llm(temperature: float = 0.0):
    """返回已配置的 OpenAI 兼容大模型。默认 DeepSeek，可切换其他平台。"""
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(
        model=get_setting("LLM_MODEL", DEFAULT_MODEL),
        api_key=get_api_key(),
        base_url=get_setting("LLM_BASE_URL", DEFAULT_BASE_URL),
        temperature=temperature,
        timeout=60,
        max_retries=2,
    )
