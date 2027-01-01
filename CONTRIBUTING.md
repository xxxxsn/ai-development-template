# 参与 AI 通用开发模板

欢迎分享一个真实的使用痛点、修订一条容易误解的命令，或补充一个可以离线复现的测试。第一次参与，建议先在临时目录创建练习项目，跑通一次预演、应用和继续开发，然后据实记录卡住的位置。

## 选择合适的入口

| 你想做什么 | 从哪里开始 |
| --- | --- |
| 询问用法、分享脱敏案例、讨论取舍 | [Discussions](https://github.com/xxxxsn/ai-development-template/discussions)，若页面不可用，先看[使用支持](SUPPORT.md) |
| 报告稳定可复现的问题 | 搜索[已有问题](https://github.com/xxxxsn/ai-development-template/issues)，没有重复项时使用[反馈问题模板](.github/ISSUE_TEMPLATE/bug_report.md) |
| 提议功能 | 参考[改进建议模板](.github/ISSUE_TEMPLATE/feature_request.md)，给出操作前后差异和能够验收的例子 |
| 提交文件改动 | 小修订可直接准备拉取请求。涉及配置结构、任务状态或覆盖行为时，先说明所需兼容方案有助于评审 |
| 涉及敏感信息、凭据、可能导致未授权写入的问题 | 先看[安全说明](SECURITY.md)，不要公开具体敏感内容 |

讨论与评审按[社区行为准则](CODE_OF_CONDUCT.md)进行。使用编程助手时请本人复核改动、依赖、来源和测试结果，避免把真实客户资料、私人规则、工具凭据或聊天记录带进示例。

## 建立可复现的工作目录

1. 在自己的分支或开发副本进行更改。根目录是母版，协作看板和启动验收作为新项目样本保留。在母版外建临时项目演练，不要把真实开发现场写回样本。
2. 准备 Python 3.10 或更高版本。Windows 可用 `py -3`，macOS 或 Linux 可用 `python3`。随包配置和测试可使用标准库。自定义缩进式 YAML 需要另行准备 PyYAML。
3. 在仓库根目录运行以下检查。记录改动前的失败和提醒，尤其是尚无业务追踪行的提醒。没有完整 Git 标签的 ZIP 或浅克隆会明确跳过部分真实旧版本测试。

```bash
python -B maintainers/release.py --check
python -B scripts/check-project.py
python -B scripts/check-progress.py --json
python -B -m unittest discover -s tests -v
```

单独复现发布预检可运行 `python -B -m unittest discover -s tests -p test_release.py -v`。修改初始化或升级流程时，应再在全新目录和已有文件的临时项目各跑一次。下例首行只预演，确认目录空闲后再执行第二行。

```bash
python -B aikit.py init --profile text-reader --target ../template-practice
python -B aikit.py init --profile text-reader --target ../template-practice --apply
cd ../template-practice
python -B aikit.py start
python -B aikit.py check
```

## 修改范围与常见遗漏

| 变更点 | 同步检查 |
| --- | --- |
| 根目录中文 README | 通过维护脚本生成 `.github/README.md`，确认相对链接和锚点。仓库专用资料使用 GitHub 完整链接，便于已生成项目访问 |
| 脚本参数或输出 | 更新中文帮助、相关使用手册、快速入口、示例、退出码和回归测试 |
| 新增脚本、模板、规则 | 检查分发白名单、升级白名单、占用文件时的冲突提示、旧项目适配与回退 |
| 配置、看板或索引 | 给出旧数据读取策略，覆盖缺失、重复、跨任务引用、无效值、中文路径和换行差异 |
| 更改验收逻辑 | 准备一次真成功、一次真失败、过期证据和未执行样例，验证错误不会被解释为通过 |
| 手动发布流程 | 保持普通推送和拉取请求只做检查。使用本地模拟测试验证部分失败时不会公开 Release |

根目录的维护资料、`.github/`、`maintainers/` 和 `tests/` 只用于仓库与完整发行包。业务项目不自动复制这些文件。发布准备步骤与清单更新方法见[维护手册](maintainers/README.md)。

## 发起拉取请求之前

- 说明原问题、最短复现步骤、变更范围、可能破坏的用法、回退方式。一个请求尽量解决同一类问题，避免掺入无关格式化。
- 按[拉取请求模板](.github/PULL_REQUEST_TEMPLATE.md)记录实跑平台、Python 版本、命令、结果、跳过项和未覆盖情况。涉及界面时可附脱敏截图或简短录屏。
- 浏览实际差异，核对新增文件名、发行清单和首页镜像，不要用刷新全部摘要掩盖来源不明的变化。
- 代码和示例需有适当的使用及分发权限。项目使用 [MIT 许可证](LICENSE)。随业务模板分发的[许可证副本](scripts/LICENSE.md)也要与根目录一致。
- 在检查失败时保留最小复现和失败信息。涉及操作系统差异时，写明终端、是否从 ZIP 解压、Git 换行设置，以及路径中是否有中文或空格。
