# 五分钟体验一个有真实进度的项目

这个例子会生成一个可以直接运行的小工具。它逐行读取 UTF-8 笔记，忽略只有空格或制表符的行，显示非空行数。你可以看到一条需求如何经过设计、认领、实现、测试和交接，再从一次代码改动反查受影响的下一项任务。

生成器仅用于教学。完整仓库和正式母版 ZIP 提供 `demo/`，普通业务项目初始化不带此目录。需要 Python 3.10 或更高版本。无需安装第三方包、连接模型、配置密钥或创建 Git 仓库。

## 第一步，在母版旁边创建练习目录

在解压后的**母版根目录**打开终端。这里应同时有 `aikit.py`、`scripts/distribution.json` 和 `demo/create.py`。先运行第一行只读预演，确认目标位置后再运行第二行。

```bash
python demo/create.py --target "../demo-app"
python demo/create.py --target "../demo-app" --apply
```

Windows 没有 `python` 命令时可以用 `py -3`，macOS 或 Linux 可以用 `python3`。路径包含中文或空格时使用双引号。目标的上级目录须已存在，目标目录本身必须不存在。已有空目录、已有工程、母版内部目录、链接和目录联接均会被拒绝。要再练一次，请选择新的目标名称。

生成器从 `init --profile text-reader --require-tests` 开始，在目标同级的私有临时目录中创建一个全新项目，填入教学内容后实际运行样例和两个单元测试。只有验证通过才会新建目标目录并逐个复制文件。不会打开或执行目标中已有的项目脚本。生成期间不要并发改动目标路径。若最终复制阶段因磁盘或权限问题中断，请先检查新建目录，使用新的未占用目录重试。

## 第二步，观察一个可运行的功能

```bash
cd "../demo-app"
python line_count.py sample.txt
python -m unittest discover -s tests -v
python aikit.py dashboard
```

第一条 Python 命令应输出 `3`。样例共有六行，三行有文字，其余分别是空行、普通空白字符和全角空格。最后一行没有末尾换行符也计入。两项自动测试分别覆盖带文件头的中文文本、源文件保护，以及空文件和仅含空白的输入。

看板命令启动仅本机可访问的服务。若不希望自动打开浏览器，请改用 `python aikit.py dashboard --no-open`，再打开终端提示的本机地址。用 Ctrl+C 停止服务。希望保留静态快照时，可以运行以下命令，输出文件必须尚不存在且位于项目外。

```bash
python aikit.py dashboard --output "../demo-overview.html"
```

另一个页面 `docs/03-prototype/reader.html` 是这个小工具的离线交互原型，可以直接用浏览器打开。试着清空、粘贴几行文字、恢复样例，观察数字从 3 到 0 再回到 3。原型不连接 Python，也不读取本机文件。浏览器和 Python 对少数 Unicode 空白符的处理可能不同，正式规则见 `docs/02-features/F-004.md`。

## 第三步，核对哪些工作真的做过

| 在哪里看 | 预期发现 |
| --- | --- |
| `ai/TASK_BOARD.md` | T-004 为待验收，T-005 为未开始。三个基础任务保持初始状态 |
| `docs/00-project/ARTIFACTS.md`、`docs/00-project/TRACEABILITY.md` | 已登记需求 R-004、功能 F-004、任务 T-004、原型、实现和验收 QA-004 |
| `ai/trace.json` | 补充 T-004 与测试代码的关系。纯本地命令行示例没有虚构网络接口、数据库表和交付记录 |
| `ai/team.json` | “示例开发者”已通过 team claim 认领 T-004，记录了允许修改的代码、测试、样例和需保持稳定的契约。没有实际创建 Git 分支或工作树 |
| `ai/memory/BUSINESS_MEMORY.md` | 使用 memory add 写入非空行规则及其功能文档依据 |
| `ai/sessions/T-004-verify-…md` | 本次运行 verify 产生的机器证据。文件名带随机编号，实际路径见生成日志和任务看板 |
| `ai/tasks/T-004/RESUME.md` | 指向独立的任务交接。交接明确标出人工复核尚未执行，没有把隔离记录写进全局交接区 |
| `docs/02-features/F-005.md` | 下游需求计划支持显示空白行数，尚未实现，暂时不能使用其中描述的参数 |

T-004 为缩短教学路径，登记时专门指定 `--depends -`，不需要基础任务先完成。T-001 至 T-003 仍可练习，真实项目应按实际依赖登记。工具没有把演示进度写成已经交付。自动测试确实通过和人工核对仍未执行可以同时成立。

## 第四步，换一个入口接手

在练习项目根目录逐条运行以下只读命令。

```bash
python aikit.py context --task T-004
python aikit.py history --task T-004
python aikit.py team check
python aikit.py memory list --task T-004
python aikit.py trace R-004
python aikit.py impact line_count.py
python aikit.py check
```

检查影响分析中的直接任务 T-004 和连带任务 T-005。T-005 依赖上一项的计数口径，尚无实现和测试。报告可能同时提醒当前功能缺少联调或交付资料，请结合离线练习的适用范围判断。项目完成率仍可能显示 0%，因为没有任务标为已完成。

想让 Claude Code 或 Codex 接手时，可以从练习目录发送下面一段。

> 先读 AGENTS.md 和 T-004 的恢复索引。核对测试证据、功能规则与 HTML 原型，说明哪些检查已经执行，哪些仍需人工确认。追踪 T-005 为什么受到影响。先保持待验收，不修改文件、不提交或推送。

如需重新保存一份实际的机器验证记录，可在审阅演示测试后运行以下命令。

```bash
python aikit.py verify --task T-004 --files tests/test_line_count.py,sample.txt --run -- python -B -m unittest discover -s tests -v
```

如果本机使用 `python3` 或 `py -3`，请同时替换分隔符 `--` 前后的两处 Python 命令。新记录不会自动替换看板上的证据路径。先完成所需人工核对，再按[验收说明](../scripts/验收关卡.md)决定下一步。

## 生成器自身的回归测试

回到**母版根目录**运行 `python -B demo/test_demo.py -v`。四项独立测试覆盖预演与拒绝覆盖、目录链接保护、故意制造测试失败时不安装半成品、完整生成及离线面板导出。系统不允许创建目录链接时，对应项会说明原因并跳过。测试只操作自动清理的临时目录，不会创建长期保留的演示项目。
