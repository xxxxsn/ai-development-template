# AI 通用开发模板 2.0

一套供中文软件项目使用的本地协作文件。Claude Code 和 Codex 共用同一套项目约定、任务、设计与交接。适合个人开发、多人项目和不同电脑之间交替工作。**首次使用，读本页前四节即可。**

交付包含两部分。V1 提供开发流程、设计模板、技术规范、交接和提示词。V2 提供本地初始化、任务登记与变更、检查、统计、上下文和会话工具。没有常驻进程，没有模型 API 调用，不会自动创建远程仓库或花费额度。

## 1. 先判断自己在哪里

| 当前目录 | 如何判断 | 下一步 |
|---|---|---|
| 解压后的发行母版 | 含 scripts/distribution.json 和 tests | 保留为干净母版，在这里执行初始化 |
| 新项目工作区 | 含 project.yaml 和 ai 目录，无发行清单 | 在此开发，直接去第 3 节 |
| 已有代码仓库 | 已经有应用或规则 | 先阅读第 4 节，切勿直接覆盖解压 |
| 独立接入目录 | 旧仓库中存在 .ai-kit | 明确告诉助手先读 .ai-kit/AGENTS.md |

需要 Python 3.10 或以上。内置配置使用 YAML 1.2 兼容的 JSON 写法，默认仅用 Python 标准库，不需要联网。下方命令用 python 表示 Python 3。macOS 通常替换为 python3，Windows 可替换为 py -3。Python 版本用 `python --version` 检查。命令中的相对目录从当前终端所在目录解析。

## 2. 新项目只配置一次

### 最少操作，直接让 AI 执行

在解压后的 ai-development-template 目录启动任一助手，把下面的括号内容改为当前项目要求。填好后这段可替代手工命令。

```text
请按本目录 README 与 AGENTS.md 使用母版，创建一个独立的新项目。
项目名称【会议室预约平台】，项目代号【meeting-room】，目标目录【../meeting-room】。
需求【员工预约会议室，两个同时提交的重叠时段最多成功一个】。
技术【Vue3、Spring Boot、MyBatis-Plus、MySQL】。
先检查目标是否为空和可写，使用 scripts/init-project.py 预演。
如果没有冲突，允许你按相同参数追加 --apply 完成本地初始化。
只在生成的目标工作区中编写项目内容，不修改母版。
按目标项目的 AGENTS.md 检查基线、登记首条业务需求和验收，执行项目检查。
本次只设计不编码，不自动建立远端或提交。说明新目录、设计结果和下一条开发任务。
```

如果助手工作区权限只允许读写当前目录，可以在其父目录打开工作区，也可自己先执行下方命令。不要用关闭权限保护的方式解决路径问题。

### 手工创建

在母版根目录执行。第一条列出新增文件，第二条才写入。示例使用预置的 Java、Vue、MySQL 项目配置。

```bash
python scripts/init-project.py --config examples/meeting-room.yaml --target ../meeting-room
python scripts/init-project.py --config examples/meeting-room.yaml --target ../meeting-room --apply
cd ../meeting-room
python scripts/check-project.py
python scripts/check-progress.py
```

首次会看到三项基础任务、零条业务追踪和一条空矩阵提醒。没有替你虚构已完成业务。想换名称、技术栈和要求，复制一份 project.yaml 到母版外编辑，传入 --config。只使用 --name、--code、--description、--stack 也可以创建。不要把不同项目嵌套在母版里。

### 一条命令登记完整的业务链条

进入刚生成的 meeting-room 工作区。此例可以实际执行一次，预览时省略 --apply。

```bash
python scripts/add-feature.py --id 4 --title "提交会议室预约" --goal "员工提交预约，防止同一房间重叠" --accept "相同时段并发提交，恰好一条成功且最终只有一条有效记录" --api --db --apply
python scripts/generate-context.py --task T-004
```

这会建立 R-004、F-004、API-004、DB-004、QA-004 五份设计草稿，把 T-004 写入看板，并登记追踪关系。它不会代写你尚未提供的业务约束。此示例启用了原型要求，请在进入验收前把真实原型放入 docs/03-prototype 并填写追踪行。如何补全见[贯穿示例](examples/README.md)。

## 3. 让 Claude Code 或 Codex 接手

切换到**生成的项目目录**再开启会话。两款工具使用相同的业务文件。AGENTS.md 是共用约定，CLAUDE.md 引用它。工具未发现入口时，直接在提示词中点名文件并让它报告当前焦点。

| 你准备做什么 | 给 AI 的简短指令 |
|---|---|
| 首次开工 | 读取 AGENTS.md，核实项目和工作区，执行 T-001。按任务依赖完成第一条可验收流程，更新交接。 |
| 日常继续 | 核对上次交接、当前分支和差异，继续上一项未完成工作。通过实际验证后更新看板。 |
| 加新功能 | 按需求变更流程评估并登记【功能和验收条件】，实现明确的部分，复测并更新追踪关系。 |
| 会话快满 | 立即保存检查点，写清文件、命令、尚未通过的测试和下一步，不再扩展范围。 |
| 今天收工 | 检查改动和测试，写会话与交接，告诉我哪些还只在本机。不要推送。 |
| 换模型或电脑 | 从仓库恢复，核对分支与上次提交，复跑最后的验证，确认一致再继续。 |

完整场景见[18 组提示词](prompts/README.md)。想先确认是否读到正确项目，可说“仅检查，不改文件。说明你读到的入口路径、项目代号、当前任务、验收号、尚未同步内容和下一步。”

**关键区别**：AI 约定用于指导每次会话；Python 工具只做明确调用的本地操作。没有安装 AI 也可以手动维护这些 Markdown。关机前未保存的修改、未提交的分支、本机环境变量、数据库及浏览器缓存不会随换模型自动迁移。

## 4. 让已有仓库接入

在母版目录准备实际配置，以下用 ../existing-app 代表示例旧仓库。从预览开始。

```bash
python scripts/init-project.py --mode adopt --target ../existing-app --name "已有系统" --code existing-app --description "保持既有行为并补齐测试与交接"
```

- **adopt 直接接入**。检查预演清单后追加 --apply。原有入口、说明、变更记录不会被替换。根级忽略文件、环境样例、编辑器配置只生成合并建议。建议放在目标 .ai-template/merge/，按原项目规则人工合入。其他同名路径冲突将阻止整个写入计划。
- **sidecar 独立接入**。若已经有同名配置、文档或脚本，使用下方命令。它只新增 .ai-kit 子目录。主仓库原入口不会自动指向新目录，需要显式说明。审查路径前确认旧工程的构建、发布、扫描规则是否会包含隐藏目录。

```bash
python scripts/init-project.py --mode sidecar --target ../existing-app --name "已有系统" --code existing-app --description "接入协作规则，不改变原系统" --apply
cd ../existing-app
python .ai-kit/scripts/check-project.py
```

给助手的句子是“先遵循仓库原有规则，再读取 .ai-kit/AGENTS.md；协作资料和脚本在 .ai-kit，业务代码在原仓库。按现有代码核查基线，不重新创建项目。” 更多细节见[协作手册](协作手册.md)。

## 5. 常用入口导航

| 你要查的内容 | 文件 |
|---|---|
| 工具参数、退出码、失败处理 | [自动化说明](scripts/README.md) |
| 配置与多技术栈样例 | [示例演练](examples/README.md) |
| 两种 AI 接入、换机、并行、版本升级 | [协作手册](协作手册.md) |
| 开发中应该读什么 | [共用指令](AGENTS.md)、[技术选择](rules/TECHNOLOGY_STACK.md) |
| 任务、交接、基线 | [看板](ai/TASK_BOARD.md)、[当前焦点](ai/CURRENT_STATUS.md)、[最新交接](ai/HANDOFF.md)、[长期背景](ai/PROJECT_CONTEXT.md) |
| 文档设计 | [项目工作区](docs/00-project/README.md)、[20 份可填写模板](templates/README.md) |
| 证据与追踪 | [登记簿](docs/00-project/ARTIFACTS.md)、[追踪矩阵](docs/00-project/TRACEABILITY.md)、[启动验收](docs/10-testing/启动验收.md) |
| 包内核验 | [验证说明](验证说明.md)、[变更记录](CHANGELOG.md) |

## 6. 适用范围

能检查文件、编号、依赖、基本证据格式、约束开关和关联路径。不能自动证明需求没有遗漏、SQL 与运行库一致、业务算法正确、接口已经联调或模型完全遵守指令。用真实测试、独立评审和 Git 历史补足这些证据。技术规范按项目选用，模板不会给纯 Python 脚本强行创建 Java、数据库、会员或 UI。
