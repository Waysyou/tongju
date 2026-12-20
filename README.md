<h1 align="center">同据 (Tongju)</h1>

<p align="center">
  <strong>纯本地、零运行时依赖的多文档材料差异核对工作台</strong><br />
  把同一项目的方案、通知、表格放在一起，核对名称、日期、人数、金额等不同表述，逐项定位原文并完成人工复核
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Version-0.1.2-0f172a.svg" alt="Version 0.1.2" />
  <img src="https://img.shields.io/badge/Python-3.10+-3776ab.svg" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/Runtime_Deps-Zero_(Stdlib_Only)-16a34a.svg" alt="Zero Runtime Deps" />
  <img src="https://img.shields.io/badge/Local_AI-Spark_4B_%2F_llama.cpp-f59e0b.svg" alt="Local AI Optional" />
  <img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT" />
</p>

<p align="center">
  <img src="docs/assets/workbench-light.png" alt="同据 v0.1.2 亮色工作台" width="100%" />
</p>

---

## ✨ 界面预览

| 深色外观 | 窄屏自适应 |
| :---: | :---: |
| <img src="docs/assets/workbench-dark.png" alt="深色工作台" width="100%" /> | <img src="docs/assets/workbench-mobile.png" alt="窄屏工作台" height="420" /> |

> **说明**：这是第一版工作原型，不是全文正确性认证工具。“未发现差异”只表示已提取且口径可比的字段未出现差异，不代表材料全部正确或齐全。所有演示样例均为虚构测试材料；原文件永不改写。

---

## 一、核心亮点

- **零外部依赖 · 纯本地隐私**：应用本体仅使用 **Python 标准库**（无需 `pip install` 任何第三方包）；界面不使用外部字体、CDN 或远程分析接口。模型请求仅允许本机 HTTP 地址，不走系统代理、不跟随重定向。
- **双模式协同核对**：
  - **规则核对**：从明确的「字段：值」结构提取事实，完成日期、单位和数值规范化比较（无需模型，毫秒级响应）。
  - **本地 AI 核对**：在规则基础上调用本机模型补充自然语言事实；**强制校验模型引用必须逐字出现在对应原文中**，AI 参与的差异保留为“待人工复核”线索。
- **完整的证据溯源与人工复核**：每条差异都标出文件名、段落/行号/工作表位置与高亮原文；支持备注、“确认需修改 / 忽略”状态持久化（`SQLite`）以及 HTML / CSV / JSON 导出。
- **透明的覆盖范围与停止机制**：记录模型名称、调用次数、耗时、失败批次与跳过段落；未解析成功的批次不会伪装成已检查。

```mermaid
flowchart LR
    A["导入多份材料 (TXT / MD / DOCX / XLSX)"] --> B["解析结构与位置 (原文件不改写)"]
    B --> C["规则提取 + 规范化比较"]
    B -.->|"可选"| D["本机 LLM 提取自然语言事实"]
    D --> E["逐字引用校验"]
    C --> F["差异汇总与原文对照工作台"]
    E --> F
    F --> G["人工复核备注 → 导出 HTML / CSV / JSON"]
```

---

## 二、快速开始

### 1. 源码运行（推荐，需 Python 3.10+）

```powershell
# 克隆仓库
git clone https://github.com/Waysyou/tongju.git
cd tongju

# 启动工作台并自动打开浏览器 (http://127.0.0.1:8792/)
python -X utf8 -B -m tongju.server --open
```

> 若 `8792` 端口已被占用，可追加 `--port 8793`。Windows 便携包用户直接双击 **`启动同据.cmd`** 即可。

### 2. 使用步骤
1. 打开工作台后点击「用示例体验」，或新建材料组导入至少两份同一项目、同一阶段的材料。
2. 选择「规则核对」，或连接本地模型后选择「AI 辅助核对」。
3. 在左侧选择差异，核对各份材料的原文、段落或表格位置。
4. 填写复核备注，标记「确认需修改」或「忽略这项差异」（自动保存在本机 `data/workspace.sqlite3`）。
5. 按需导出 HTML、CSV 或 JSON 报告（报告可能包含原文，分享前请核查内容）。

---

## 三、可选：接入本地 Spark-X2.5-4B 模型

> **平台说明**：`tools/setup_spark.py` 与便携 Python 脚本默认面向 **Windows x64**（拉取 `llama.cpp` Vulkan Windows 包）。macOS / Linux 或其他平台同样可以直接运行核心工作台（规则核对全平台通用），并在「本地模型设置」中手动连接任意本机 OpenAI 兼容服务（如 `llama-server`、Ollama、LM Studio 等）。

如希望启用自然语言事实补充，可运行内置脚本自动准备并校验模型（仅准备阶段需要联网，下载完毕后全程离线）：

```powershell
python -X utf8 -B tools/setup_spark.py
python -X utf8 -B tools/run_model.py
```

默认配置与固定来源指纹：
- **模型**：`Spark-X2.5-4B-Q4_K_M.gguf`（`2,600,224,352` bytes，Apache-2.0）
- **来源**：`XHToken/Spark-X2.5-4B-GGUF` @ `9826e0be84e6e6e8b9668abc91421109a1df1e2d`
- **SHA-256**：`adfcfa19a4ed6a5985da8bf565fe15f8e1a7e131d79bae2d19d48d1c40109428`
- **推理后端**：`llama.cpp b11960`（Vulkan 优先选择 NVIDIA 设备，默认 `http://127.0.0.1:8088/v1`，8192 上下文）
- 也可在「本地模型设置」中直接连接其他本机 OpenAI 兼容模型服务。

---

## 四、支持格式与边界

| 格式 | 支持范围 | 已知边界 |
| :--- | :--- | :--- |
| **TXT / MD** | UTF-8、UTF-8 BOM、GB18030，保留行号 | — |
| **DOCX** | 正文、表格、页眉页脚、脚注尾注，保留结构位置 | 修订内容跳过并报告；不做图片/绘图文本框 OCR |
| **XLSX** | 文字、数值、日期单元格及简单两列表，保留工作表/单元格位置 | 不计算公式，跳过公式与错误单元格并报告 |

- **容量保护**：每组最多 12 份文件，单文件上限 `12 MB`，单份最多 `3,500` 段、`40` 万字；AI 每次最多 `12` 批，超长段落明确标注未覆盖。
- **尚未支持**：扫描件 OCR、PDF/PPT 解析、自动修改 Office 原文件。

---

## 五、项目结构

```text
tongju/
├── tongju/                     # 核心后端（纯 Python 标准库）
│   ├── documents.py            # TXT / MD / DOCX / XLSX 结构化解析
│   ├── engine.py               # 规则提取、规范化比较、本机 AI 调用与引用校验
│   └── server.py               # 本地 HTTP 服务、SQLite 持久化与导出
├── web/                        # 原生前端工作台（无框架、无 CDN）
│   ├── index.html
│   ├── app.js
│   ├── styles.css
│   └── icon.svg
├── examples/                   # 虚构演示样例（DOCX / XLSX / TXT）
├── tools/                      # 模型准备、启动、验证与便携打包脚本
├── tests/                      # 单元与 API 自动化测试
├── docs/                       # 设计文档、实测记录与展示截图
├── start.py                    # 统一启动入口
├── 启动同据.cmd / 准备本地模型.cmd / 启动本地模型.cmd
├── DESIGN.md
├── THIRD_PARTY_NOTICES.md
├── LICENSE
└── README.md
```

---

## 六、测试与开发

```powershell
python -X utf8 -B -m unittest discover -s tests -t . -v
```

> 注：运行应用本身无需任何 `pip` 依赖；仅重新生成演示 Office 文件（`tools/generate_examples.py`）时需要 `python-docx`、`openpyxl`。更多设计与实测记录见 [docs/引擎设计.md](docs/引擎设计.md)、[docs/实测记录.md](docs/实测记录.md) 和 [docs/界面改版-v0.1.2.md](docs/界面改版-v0.1.2.md)。

---

## 七、致谢与开源协议

- 原文定位、解析结构、证据复核与差异展示分别参考了 LangExtract、docx2python、OpenContracts、Redlines 与 DocxDiff 等开源项目的设计理念（详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)），本仓库未直接集成其源码。
- 本项目基于 **MIT License** 开源（详见 [LICENSE](LICENSE)）。
