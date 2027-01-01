# AI 通用开发模板 · v2.0.0

**让 Claude Code 和 Codex 共享项目进度。** 把需求、设计决策、任务与测试证据保存在项目里，换电脑或切换助手时可以从同一份交接记录继续。

[完整使用说明](../README.md) · [18 组提示词](../prompts/README.md) · [协作手册](../协作手册.md) · [脚本参数](../scripts/README.md) · [版本记录](../CHANGELOG.md)

| 你要做的事 | 从这里开始 |
| --- | --- |
| 从零开始一个项目 | [新项目初始化](../prompts/01-新项目初始化.md) · [五套配置样例](../examples/README.md) |
| 给已有工程接入协作规则 | [已有项目接入](../prompts/02-已有项目接入.md) |
| 继续上次未完成的开发 | [继续开发](../prompts/03-继续开发.md) · [上下文恢复](../prompts/08-上下文恢复.md) |
| 把工作交给另一个助手或另一台电脑 | [开发收工](../prompts/09-开发收工.md) · [跨模型交接](../prompts/11-跨模型交接.md) · [新电脑首次克隆](../prompts/18-新电脑首次克隆.md) |
| 检查需求、接口、数据库和测试是否一致 | [项目全面检查](../prompts/12-项目全面检查.md) · [追踪矩阵](../docs/00-project/TRACEABILITY.md) |

## 用一个示例跑通流程

准备 Git 和 Python 3.10 或更高版本。示例使用标准库。macOS 可将 `python` 换成 `python3`，Windows 可用 `py -3`。

```bash
git clone https://github.com/xxxxsn/ai-development-template.git
cd ai-development-template
python scripts/init-project.py --config examples/meeting-room.yaml --target ../meeting-room
```

先检查预演清单。确认目标目录为空或尚未创建，再运行下面的命令。

```bash
python scripts/init-project.py --config examples/meeting-room.yaml --target ../meeting-room --apply
cd ../meeting-room
python scripts/check-project.py
python scripts/check-progress.py
```

首次检查应显示 3 项基础任务。新项目尚未登记业务，追踪行数为 0。在新生成的 `meeting-room` 目录中打开 Claude Code 或 Codex，发送以下指令。

```text
读取 AGENTS.md 和最近交接，核对工作区、看板与验收标准，先完成 T-001。
本次只做基线检查并更新记录。说清实际运行了哪些检查、哪些尚未通过、下一步从哪里继续。
```

## 两个版本配合使用

- **V1.0 协作规范**提供共用入口、任务看板、设计模板、技术规范、验收与交接流程。可按 [AGENTS.md](../AGENTS.md) 和 [CLAUDE.md](../CLAUDE.md) 手工使用。
- **V2.0 自动化工具**提供 7 个命令行脚本，用于初始化、登记功能、更新任务、结构检查、进度统计、生成上下文和保存交接。参见[示例演练](../examples/README.md)。

**请把这个公开仓库保留为通用母版。** 真实业务代码、客户资料、密钥和会话记录留在自己的项目中。换机前确认需要同步的文件已经提交并推送。脚本不会自动提交或上传。

## 维护与验证

在母版根目录运行以下命令。项目检查只核对结构和关联关系，真实业务仍需单独验收。

```bash
python -B -m unittest discover -s tests -v
python -B scripts/check-project.py
```

[验证范围](../验证说明.md) · [提交问题或改进建议](https://github.com/xxxxsn/ai-development-template/issues/new/choose)
