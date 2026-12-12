# 电商订单数据分析智能体

按业务主线实现：**订单数据采集 → 智能体数据分析 → 数据分析报告生成 → 数据分析报告导出**。

技术栈：Python + LangChain + SQLite + Streamlit + python-docx + matplotlib。

## 一、四段业务主线

| 环节 | 做什么 | 对应文件 |
| --- | --- | --- |
| ① 数据采集 | 模拟数据源采集 + 导入订单 CSV，字段校验、去重、入库、记录采集日志 | `collect.py` |
| ② 智能体数据分析 | 自然语言提问，LangChain SQL Agent 自动生成查询并解读；内置品类 / 用户等级 / 复购 / 趋势 / 总览工具 | `agent_core.py`、`analysis.py` |
| ③ 报告生成 | 汇总分析结果，生成结构化数据分析报告；支持大模型撰写，也支持无需密钥的规则模板 | `report.py` |
| ④ 报告导出 | 把 Markdown 报告导出为 Word，自动排版标题、表格、列表，并插入月度趋势图 | `export.py` |

数据为模拟电商经营数据，按运行当天动态生成最近 6 个完整月份，不会停留在往年。

## 二、环境要求

- Python 3.10 / 3.11（推荐 3.11；3.12 也能跑，本项目已按 3.12 验证）
- 一个 OpenAI 兼容大模型 API Key（DeepSeek 默认，可换通义千问兼容模式）
- SQLite 随 Python 自带，无需安装数据库

## 三、安装与启动

> ⚠️ 打开**直接包含 `app.py` 的那一层文件夹**再操作，不要在套了一层的父目录里执行命令。

### 一键启动（推荐）

环境装好、`.env` 填好密钥后，双击项目里的 `启动.bat`：自动启动服务并在几秒后打开 `http://localhost:8501`。弹出的命令行窗口不要关，关掉即停止。

### 手动启动

```bash
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
copy .env.example .env
.venv\Scripts\python.exe -m streamlit run app.py
```

> Windows PowerShell 若提示禁止运行脚本，可不激活虚拟环境，直接用 `.venv\Scripts\python.exe` 前缀执行命令。

## 四、大模型配置

配置读取顺序：**环境变量 / `.env` → Streamlit Secrets → 默认值**。

本地 `.env` 示例（DeepSeek）：

```text
LLM_API_KEY=你的真实密钥
LLM_MODEL=deepseek-chat
LLM_BASE_URL=https://api.deepseek.com
```

通义千问兼容模式：

```text
LLM_MODEL=qwen-plus
LLM_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
```

没有密钥也能跑：② 会提示不可用并给出兜底查询，③ 可切换「规则模板生成」，④ 照常导出 Word。

## 五、操作流程

1. **① 数据采集**：点「执行模拟采集」生成一套演示数据，或上传订单 CSV（可先下载模板）。下方可查看采集日志与跳过原因。
2. **② 智能体数据分析**：输入问题，例如「最近一个月各品类的销售表现如何？」
3. **③ 报告生成**：选择月份与生成方式，点「生成报告」，正文直接在页面展示；报告含数据概览、品类结构、用户分层、复购与留存、月度趋势、区域表现、结论与建议。
4. **④ 报告导出**：点「生成 Word 文件」，再点「下载 Word 报告」，得到 `.docx`。

## 六、CSV 采集格式

必需列（顺序不限）：

```text
order_id,user_id,product_id,quantity,order_amount,order_time,pay_status,province,city
```

校验规则：

- `order_id` 重复会被跳过
- 编号、数量必须是整数；金额必须是数字
- `order_time` 必须是 `YYYY-MM-DD HH:MM:SS`
- `pay_status` 只接受「已支付 / 未支付 / 已退款」
- 任何不合规行都会跳过，并在采集日志里记录原因和行数

## 七、指标口径

- 经营指标默认只统计 `pay_status='已支付'` 的订单
- 复购：已支付订单数 ≥ 2 的用户 占 全部已支付下单用户 的比例
- 客单价：已支付销售额 / 已支付订单量
- 人均消费：已支付销售额 / 下单用户数

## 八、不依赖大模型的自检

```bash
.venv\Scripts\python.exe smoke_test.py
```

会校验数据库记录数，打印数据区间，并跑一遍品类、等级、复购、趋势分析。

## 九、重置数据

删除项目目录下的 `ecommerce_orders.db`，或在 ① 页面点「执行模拟采集」，即可重建。

## 十、部署成可分享的链接

本地运行只在本机可访问。要给别人一个链接，用 Streamlit Community Cloud（免费，公开仓库即可）。

前置：一个 GitHub 账号、一个 Streamlit 账号（首次用 GitHub 授权登录即可）。

1. **确认敏感文件不会被提交**：`.gitignore` 已覆盖 `.env`、`.streamlit/secrets.toml`、`ecommerce_orders.db`、`exports/`。
2. **上传到 GitHub**：新建仓库（Public），用网页上传方式把项目根目录下的文件全部传上去（`.streamlit`、`packages.txt` 也要传）。
3. 打开 `share.streamlit.io` → `Create app` → `Deploy a public app from GitHub`。
4. 填三项：Repository（你的仓库）、Branch（`main`）、Main file path（`app.py`）。
5. 点 `Advanced settings`：
   - Python version 选 **3.11**
   - Secrets 粘贴：
     ```toml
     LLM_API_KEY = "你的真实密钥"
     LLM_MODEL = "deepseek-chat"
     LLM_BASE_URL = "https://api.deepseek.com"
     ```
6. 点 `Deploy`，等 3～5 分钟构建，得到 `https://xxx.streamlit.app` 这样的链接，可直接分享。

部署相关的两个细节：

- `packages.txt` 里写了 `fonts-noto-cjk`，云端构建时会自动装中文字体，导出的 Word 才有趋势图；删掉这个文件会导致趋势图被跳过。
- 云端 SQLite 是临时文件，重启或长期休眠后会重建，首次访问自动重新采集一批演示数据（页首的 `init_db` 后有一段空库兜底逻辑）。想长期保存自己的数据，需要换外部数据库。

注意：免费版无人访问会休眠，首次打开需等十几秒唤醒。

## 十一、常见问题

**1. 提问报「单输入工具参数过多」**

已修复。业务工具统一为单文本入参，并开启 `handle_tool_error`。

**2. 智能体失败还能拿到数据吗**

能。页面按关键词（品类 / 等级 / 复购 / 趋势 / 省份）直接查库返回真实结果。

**3. 导出的 Word 没有趋势图**

系统缺少中文字体时程序会自动跳过插图，其余内容不受影响。安装中文字体（如微软雅黑）后重新导出即可。

**4. 报告里的数字和智能体回答不一致**

两边口径一致（均只统计已支付订单）。若不一致，检查是否有新的 CSV 导入改变了数据。

## 文件说明

- `app.py`：四段流程的页面与交互
- `collect.py`：数据采集（模拟源 + CSV 导入 + 采集日志）
- `db_init.py`：建表与模拟数据生成
- `agent_core.py`：SQL Agent 与业务工具注册
- `analysis.py`：确定性分析与兜底查询
- `report.py`：报告数据汇总、模板报告、大模型报告
- `export.py`：Markdown 转 Word、趋势图、文件名
- `llm_core.py`：大模型配置（`.env` / Secrets 双兼容）
- `smoke_test.py`：不依赖大模型的自检
- `packages.txt`：云端部署的系统依赖（中文字体）
- `启动.bat`：Windows 一键启动
