# 第三方组件与参考

同据应用本身使用 Python 标准库，无运行时 pip 依赖。本文件区分实际分发组件、开发用工具及仅作设计参考的项目。

## 便携目录可能实际包含的组件

- **Python 3.13.5 Windows embeddable**：来源 <https://www.python.org/ftp/python/3.13.5/>，遵循附带的 PSF License 及相关许可。许可证保留在 `python/LICENSE.txt`，来源和哈希在 `python/source-receipt.json`。
- **llama.cpp b11960**：来源 <https://github.com/ggml-org/llama.cpp/releases/tag/b11960>，MIT；Vulkan包使用的其他库许可随原包保留。组件收据在 `runtime/verified-artifacts.json`。
- **Spark-X2.5-4B Q4_K_M**：来源 <https://huggingface.co/XHToken/Spark-X2.5-4B-GGUF>，官方标注 Apache-2.0。固定revision、文件大小和SHA-256见README。模型下载来源和软件许可分别记录。

若目录中没有对应组件，上述条目只说明可选准备方式，不表示已安装或已验证。

## 开发与测试

- 演示DOCX/XLSX由python-docx与openpyxl生成；工具只在重新生成样例时使用，应用运行不依赖它们。
- Playwright CLI用于本地浏览器验收，不是应用的运行依赖。

## 设计参考，未直接集成其源码或库

- <https://github.com/google/langextract> — Apache-2.0，来源定位与抽取覆盖设计。
- <https://github.com/ShayHill/docx2python> — MIT，文档结构及位置设计。
- <https://github.com/houfu/redlines> — MIT，差异数据与展示设计。
- <https://github.com/Open-Source-Legal/OpenContracts> — MIT，证据引用与人工复核流程。
- <https://github.com/Alyetama/DocxDiff> — MIT，段落与文字对比、取消机制参考。
- <https://github.com/mariyamhere/cross-document-consistency-checker> — Apache-2.0，规则判断与AI分层参考。
- <https://github.com/ariamousavifar/consistency-checker> — Apache-2.0，证据保真与拒绝不支持内容的设计参考。

以上不表示原项目作者参与、认可或背书同据。
