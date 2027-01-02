# 自动化脚本操作手册

全部命令假定终端位于对应根目录。初始化和升级命令从新版母版运行，其余命令通常从目标项目运行。脚本根据自身所在目录确定工作区；除初始化和升级外，支持 --root 指定协作根或仅含一套独立接入资料的业务根。使用独立目录模式时，可从旧仓库根运行 python .ai-kit/scripts/check-project.py，其他脚本同理。

## 一、脚本职责与修改范围

首选 `python aikit.py 命令 --help` 查看参数。在母版运行 `python aikit.py init` 打开向导，项目中运行 `python aikit.py start` 开工。没有参数时显示中文菜单。原命令保留，选一套写法即可。

| 统一命令 | 对应脚本或组合操作 | 详细说明 |
|---|---|---|
| `resume` | `resume.py` | [恢复同一任务的交接、验证与三类提示词](AI上下文恢复与迁移指南.md) |
| `product progress`、`product record`、`product action` | `design.py` | [进度、归档与辅助提示词](AI产品经理.md#design-evidence) |
| `product prompt` | `product.py`、`product_prompts.py` | [列出或显示从原型到开发的六段通用提示词](AI产品经理.md) |
| `product` | `product.py` | [查看已有审批，按需登记、核对版本及生成基线资料](AI产品经理.md) |
| `prompt` | `prompt_center.py` | [检索 40 个场景、原文和个人模板](AI提示词中心.md) |
| `init`、`feature` | `init-project.py`、`add-feature.py` | 创建工作区或在工作区登记需求 |
| `task`、`handoff` | `update-task.py`、`save-handoff.py` | 状态变更、保存现场会更新本任务恢复索引 |
| `status`、`check` | `check-progress.py`、`check-project.py` | 支持 `--json`。只有后者接受 `--strict` |
| `context`、`history` | `generate-context.py`，后者固定 history 层 | [按任务读取、旧记录回查和双任务练习](统一入口与任务恢复.md) |
| `start` | 本地体检，再输出任务摘要 | 支持 `--task`、`--level`、`--limit`、`--remote`、`--expect`、`--compare`、`--strict` |
| `finish` | 结构与进度核查、环境检查，可选交接或导出 | 写入交接与导出快照分两次执行，保证导出时能核对最新状态 |
| `verify` | `quality.py` | [配置必需关卡、实际运行、复核快照](验收关卡.md) |
| `doctor` | `doctor.py` | [离线体检、Git 上游与换机快照](换机检查.md) |
| `upgrade` | `upgrade.py` | [升级预检、备份和回滚](升级与回滚.md) |
| `preferences`、`prefs` | `knowledge.py preferences` | [本机设置、按字段共享、显式启用和撤销](偏好与长期记忆.md) |
| `memory` | `knowledge.py memory` | [按任务或关键词检索，补齐旧项目缺页](偏好与长期记忆.md) |
| `scan` | `scan.py` | [静态扫描尚未接入的目录，核实候选入口与依赖](智能项目扫描.md) |
| `trace`、`impact` | `impact.py trace`、`impact.py impact` | [扩展映射、直接与间接影响、Git 差异](全链路追踪与变更分析.md) |
| `team` | `team.py` | [认领、检查、更换负责人、工作树和隔离交接](多AI协作.md) |
| `dashboard` | `dashboard.py` 与 `dashboard.html` | [本地服务、筛选和离线报告](本地项目面板.md) |

| 入口 | 默认行为 | 明确写入后的影响 |
|---|---|---|
| init-project.py | 预演 | --apply 仅新增项目文件，不替换现有文件 |
| add-feature.py | 预演 | --apply 新增设计草稿，更新登记簿、看板、矩阵 |
| check-project.py | 只读校验 | 不写文件 |
| check-progress.py | 只读统计 | 不修改任务 |
| generate-context.py | 输出到终端 | --output 新建一份摘要，不覆盖 |
| update-task.py | 预演状态变化 | --apply 修改看板、两个焦点文件的动作区和任务索引 |
| save-handoff.py | 预览会话内容 | --apply 保存唯一会话并更新交接现场区、任务索引 |

kit.py、memory.py 为内部共用模块。distribution.json 是发行母版的文件白名单及校验值，不随项目派生。所有入口支持 --help。验证通过通常返回 0；结构检查发现错误、严格模式发现提醒或进度检查拒绝统计返回 1；参数、文件、配置格式或写操作预检失败通常返回 2。错误时同时查看标准输出和标准错误。CI 使用退出码，不能只看是否生成了 JSON。

### 产品阶段的读写范围

| 命令或入口 | 默认结果 | 何时写入 |
|---|---|---|
| `prompt list --query 验收`、`prompt show 32` | 控制台输出，不调用模型 | 始终只读。个人模板和偏好由浏览器另行保管 |
| `product prompt list` | 列出六个键和中文阶段名 | 只读。换成具体阶段名只打印该段正文 |
| `product export --output ../pm.html` | 直接新建独立的通用 AI 产品经理 | 指定已有目录中的全新 .html 文件，无需 `--apply`，不能放入工程或工具目录 |
| `product pair --plan ../plan.json` | 按正式审核的结构检查方案，打印配对标记及功能编号 | 只读。标记需在送审的候选 HTML 中自行核实，不改原件、不代替批准 |
| `product status --json` | 给出审核状态、版本和任务映射 | 始终只读。索引损坏、审批失效返回非零 |
| `product check` | 未启用的旧工程按原流程通过，启用后需要 ready | 只读。未放行或资料不一致返回非零 |
| `product begin --idea "一句话"` | 预演启动规划 | `--apply` 新建 `ai/product.json`，进入待审 |
| `product import --plan product-plan.json --prototype product-prototype.html` | 验证结构、配对和功能范围 | `--apply` 增加新版本和评审材料，旧版不能代替本次批准 |
| `product approve --revision 1 --reviewer 产品负责人 --confirm 确认原型` | 核对当前版本 | 用户已明确确认后才用 `--apply` 保存审批记录 |
| `product prepare --revision 1` | 预览十份基线资料、P0 工作文件和三张项目表 | `--apply` 批量建立，冲突停止，保留原有项目进度 |

`product` 的受管位置在协作根中。进入旁挂的 `.ai-kit` 或在业务根调用 `python .ai-kit/aikit.py`。`dashboard` 只读。产品经理直接复制通用文字，不接收或下载业务草案。正式送审文件由用户与助手依据实际项目准备。命令行确认绑定文件摘要与版本，不提供身份认证。若需要强制团队审批，请同时使用既有的仓库权限与代码评审措施。

### v2.3.0 产品记录与接续入口

| 命令 | 默认行为 | 写入条件与位置 |
| --- | --- | --- |
| `product progress --json` | 提供六阶段证据、建议、未决问题、版本与 `blocked` | 只读。索引异常时重点看 `issues`，不能单凭进程退出码认定放行 |
| `product record create`、`revise` | 核对协作根已有的原型、版本递增和文件边界 | `--apply` 追加 `ai/design.json`。不在应用外读取任意原件 |
| `product record docs` | 当前版已确认范围对应的 Markdown 工作文件，多个 `--file` 传完整集合 | `--apply` 记录本版文件及原型摘要。普通流程需先明确确认，正式流程有独立审批 |
| `product record gaps`、`audit` | `--issues` 为实际未解决数，保存前对照报告和依据 | `--apply` 同时维护设计索引和 `docs/00-project/design/` 内新归档。不替换旧报告 |
| `product action gaps`、`audit`、`check`、`fix` | 输出保存报告、开工前检查或修正提示词 | 只输出文本。第 3、5 阶段默认仍只读 |
| `product diff --json` | 显示待审与生效的结构差异、沿用、受影响与阻塞任务 | 仅在存在独立候选时使用。没有候选直接查 `product status` |
| `product withdraw --revision 2 --reason "暂缓"` | 核对候选编号和撤回原因 | `--apply` 撤回独立候选，保留版本历史 |
| `product restore --revision 1` | 核对历史原件并预演创建新候选 | `--apply` 留下新的待审版本，须重新确认 |
| `resume`、`resume --json` | 核对项目级摘要和同一任务记录 | 只读，不保存到项目。涉及内部路径，请按需脱敏 |
| `resume --mode continue`、`move`、`switch` | 输出与当前现场相关的单段提示词 | 只读。注意与不含项目资料的通用阶段提示词区别 |

所有命令以 `python aikit.py` 开头。完整流程见[审核与变更](需求变更管理规范.md)、[版本管理](产品原型版本管理规范.md)、[助手行为](AI开发行为规范.md)和[交付审计](AI开发质量审计与交付标准.md)。同一套 API 由 CLI 与本机面板共用。对自制 HTML 无可靠版本依据时，只显示线索。

### 新命令的读写范围

| 操作 | 默认行为 | 写入边界 |
|---|---|---|
| `preferences show`、`preferences show --project` | 分开查看本机值与项目共享值 | 不主动合并或上传 |
| `preferences set`、`preferences import` | 预演要设置或共享的字段 | 加 `--apply` 后前者写个人目录，后者写项目偏好页，初始化引用需 `--use-preferences` |
| `memory list`、`memory search`、`memory init`、`memory add` | 前两项只读，后两项预演 | `init` 和 `add` 用 `--apply` 补页或追加带来源的索引 |
| `scan --root ../old-app` | 输出静态候选和疑点，目录可尚未接入 | `--output 首次扫描.md` 会在业务根新建报告，不需要 `--apply` |
| `trace T-004`、`impact --changed` | 只读。前者查登记，后者需要本地 Git | 在业务项目维护真实映射，工具不写回推测的调用关系 |
| `team list`、`team check` | 查分工与冲突，可追加任务号和变更范围 | 认领等变更需 `--apply`，`worktree --apply` 还会创建真实本地分支和目录 |
| `handoff --isolated` | 预演任务专属交接 | 加 `--apply` 后写本任务会话和恢复索引，保留公共交接现场 |
| `dashboard` | 启动本机只读服务，终端按 Ctrl+C 关闭 | `--output ../核对.html` 直接在工程外新建文件，不启动服务 |

**路径特别提醒**　`scan --output` 相对业务根，`dashboard --output` 相对终端当前目录，`ai/trace.json` 和认领范围以业务根为起点。旁挂工程可在业务根运行 `python .ai-kit/aikit.py 命令`。扫描未接入的项目请从可信母版传 `--root`。如不确定是否会写文件，先查看具体子命令的 `--help`，不要对所有命令机械追加 `--apply`。

### 没有浏览器时如何拿到产品经理提示词

先用 `python aikit.py product prompt list` 看目录。以下六条命令只向终端输出 UTF-8 正文。任选一行，复制输出到 Claude Code 或 Codex。不要把命令本身当作提示词发过去。终端不会代写系统剪贴板、执行 AI 任务或把你的项目内容插入正文。

| 你现在有什么 | 要执行的命令 | 向 AI 额外提供什么 |
|---|---|---|
| 还没有可看的页面 | `python aikit.py product prompt create` | 同一对话已有想法就直接发。新对话末尾添一句谁在何时遇到什么难题 |
| 手上有一版原型 | `python aikit.py product prompt revise` | 具体版本、可访问的原件和反馈。提供当前对话里没有的信息就行 |
| 不确定遗漏了什么 | `python aikit.py product prompt gaps` | 原件和本轮目标。若有最担心的场景，可直接补充，要求只列问题与建议 |
| 试过并决定采用某版 | `python aikit.py product prompt docs` | 明确版本号、范围、同意生成文档的表达和任何保留意见。启用正式审核时先查该工程的审核记录 |
| 有原型和文档，需要核对 | `python aikit.py product prompt audit` | 原型版本和文档索引，请指出冲突双方的依据及影响，不自动修正 |
| 允许助手实现一项任务 | `python aikit.py product prompt develop` | 额外提供明确的开工同意、任务范围、验收方法和暂缓事项。核对不通过时先停止 |

在旁挂工程把开头替换成 `python .ai-kit/aikit.py`。没有阶段名、阶段拼写错误或额外添加 `--apply` 时命令会以参数错误退出。用 `python aikit.py product prompt --help` 查看阶段名。仅执行 `python aikit.py product` 仍然查看审核状态。`prompt list` 属于独立的 40 场景目录，产品经理六段没有占用其编号。

浏览器出现剪贴板授权限制时，展开相应阶段查看全文，或读取上述命令的标准输出。先确认发往哪个项目、哪个对话。仅查看模板不需要建立项目审批。不要用公开粘贴站或实际业务凭据测试复制。

### 独立导出和正式送审如何区分

```bash
python aikit.py product export --output ../pm.html
```

这条命令不启动服务器，也不收集项目名称、任务、偏好、审核和原型。命令执行后可以直接打开独立工具。再次导出请换一个未占用的文件名。路径相对终端当前目录，若在 `.ai-kit` 内执行，通常需要使用 `../../pm.html` 或工程外绝对路径。只有想查看实时项目进度或使用 40 个日常场景时才需要完整面板。

当团队要求保存正式审核基线时，按[方案格式与配对方法](AI产品经理.md#review-pair)准备真实的 JSON 和 HTML，先运行 `python aikit.py product pair --plan ../plan.json`。第一行是放到候选原型头部的标记，其余行分别对应方案功能。确认各功能都有可核实的页面或行为，再把相应编号放到正确元素上。不要把通用工作台、面板快照或任意别的 HTML 当作业务原型。配对正确只能说明编号和方案标记相符，仍需亲自试用和审批。普通项目不需要为了复制六段文字创建正式审核。

## 二、首次初始化

```bash
python scripts/init-project.py --target ../room-web --name "预约系统" --code room-web --description "预约会议室，防止时间冲突" --stack java,spring-boot,mybatis-plus,vue3,mysql
```

可用 --profile 选择 meeting-room、inventory-service、operations-ui、android-notes 或 text-reader，与 --config 互斥。加 --require-tests 为业务任务生成 test 强制关卡。初始化会生成 .ai-template/baseline.json。确认后追加 --apply。--config 开启自定义配置，其他同名参数优先于配置；--stack 以英文逗号覆盖整个技术清单。已有项目可指定 --mode adopt 或 --mode sidecar，具体处理见根 README。

**校验边界**：初始化按清单复制文件并生成上述基线与按需启用的策略。项目代码不得放进母版。建议用 --config 指向外部配置，而非修改发行文件。校验用归一化换行后的 UTF-8 文本计算；它可发现意外修改，不能证明来源可信。使用受信任的发行包。目录层级出现符号链接、目录联接、重叠母版、本机保留名或文件冲突时，选择真实、独立、可写路径。预演和执行之间若发生其他写入，以实际执行前再检查的结果为准。

## 三、登记新功能

```bash
python scripts/add-feature.py --id 4 --title "导出清单" --goal "管理员下载当前筛选结果" --accept "导出内容仅含授权记录" --api --db --depends T-002,T-003 --stage P1
```

- --id 使用正整数，至少按三位格式输出，前三号保留给基础任务。业务号、任务号、验收号分别检查可用性；碰撞时换一个未使用号码。后续历史不能复用旧编号。
- --title、--goal、--accept 必填。--api 和 --db 可单独或同时选用。--prototype 指向已经存在的相对路径。--stage 默认 P1，--depends 默认 T-002,T-003；确认独立时可填 -。
- 预览后确认追加 --apply。脚本不会调用模型，也不会生成可运行的业务代码。正式提交前填写草稿，替换成对的 〈 〉 占位符。实现文件实际存在后手动关联进矩阵。
- 既有 API 或一个需求拆为多项任务时，优先引用已登记编号，不要按每项功能重新生成同一个接口。可手动在三个表的注释范围内调整关系，修改后立即运行结构检查。

## 四、看板状态操作

下列命令展示顺序。负责人、实际结果与下一步应按真实任务调整。单步观测请先移除 --apply。

```bash
python scripts/update-task.py T-001 --state 进行中 --owner "开发者甲" --next "检查工作区、入口文件和实际分支" --apply
python scripts/check-progress.py
python scripts/check-project.py
```

读 docs/10-testing/启动验收.md，做完 QA-001 列出的实际核查后：

```bash
python scripts/update-task.py T-001 --state 待验收 --next "复核入口和已有改动，整理证据" --apply
```

| 当前状态 | 可切换状态 | 需要特别注意 |
|---|---|---|
| 未开始 | 进行中、阻塞、已取消 | 认领前依赖全部完成 |
| 进行中 | 待验收、阻塞、已取消 | 不能直接完成 |
| 待验收 | 已完成、进行中、阻塞 | 完成必须显式传 --evidence |
| 阻塞 | 进行中、未开始、已取消 | 说明解决情况，未解阻时不开始 |
| 已完成 | 进行中 | 重开必须记原因；已有下游任务时先评估和调整下游 |
| 已取消 | 未开始 | 恢复必须说明原因，取消不会自动解除下游依赖 |

同状态允许更新负责人或说明。--owner 是单个负责人或协作标识。--next 必填。阻塞、取消和重开用 --note 记录原因。--focus 可显式选择有效未闭合任务或无。关闭任务时默认优先跟随其他进行中工作，若没有则为无；候选任务由进度脚本给出。检查结果与上述条件冲突时不写入。

## 五、保存交接和验收证据

先执行真实验证。以下为参数示范，尖括号内要替换成实际内容；默认预演。若条件不足，改用 --verdict 未执行 或 阻塞。

```bash
python scripts/save-handoff.py --task T-001 --base "〈分支及起始提交或未建仓〉" --summary "〈本次基线核查和风险〉" --files "AGENTS.md,CLAUDE.md" --check "〈实际命令或人工复验步骤〉" --result "〈真实输出摘要和限制〉" --verdict 未执行 --risk "〈缺失条件〉" --sync "〈哪些内容仅在本机〉" --next "〈下一条具体动作〉"
```

核对后追加 --apply。--files 只填已存在的文件路径；记录删除请写在摘要中，确无文件可填 -。命令参数是单行文本，禁止在参数中写密钥、竖线或控制标记。若测试命令含管道，可用简短、安全描述，再在会话正文追加脱敏命令。可选 --risk 与 --sync 未填时不会声称无风险或已同步。

运行后终端会显示新的 ai/sessions/ 文件路径。只有该记录实际覆盖了任务的全部验收、结论为通过且仍在待验收状态，才可用下面命令。记得替换路径：

```bash
python scripts/update-task.py T-001 --state 已完成 --evidence "ai/sessions/替换为刚生成的文件名.md" --focus T-002 --next "明确首条用户流程并核对其验收编号" --apply
python scripts/check-project.py
python scripts/check-progress.py --json
```

工具会写入看板对应的验收编号。多个用例必须核对实际是否均已执行，把逐项结果补到记录中。工具无法鉴定主张的真实性。若只通过部分测试，请不要使用整体“通过”。

## 六、结构检查与进度统计

```bash
python scripts/check-project.py
python scripts/check-project.py --json
python scripts/check-project.py --strict
python scripts/check-progress.py --json
```

普通模式允许项目尚无业务追踪或存在提示。--strict 将提醒视为失败，推荐在设计已完整的阶段或发布前使用。尚有正常草稿的开发分支可以运行普通检查，并另行审所有提示。

| 核查对象 | 能发现的问题 | 需要其他手段的事情 |
|---|---|---|
| 配置 | 未知键、重复键、错误类型、未提供的技术标准、不支持的自动推送 | 实际依赖兼容和部署可用性 |
| 看板 | 未知前置、依赖环、缺验收和负责人、缺阻塞原因、错误焦点 | 手动编辑前后是否发生了合法转移须看 Git 差异 |
| 文档 | 登记号未在标题出现、编号类型错、追踪关系冲突、未填模板标志 | 原型与界面像素、数据单位和语义必须另验 |
| 项目范围 | 要求 API 或原型时缺少关联且无豁免说明 | 豁免是否合理需评审 |
| 完成证据 | 文件不存在、任务号不匹配、QA编号不全、结论不通过 | 跑没跑、覆盖面够不够、是否来自正确版本 |

有效任务数 = 总行数 − 已取消；完成率 = 已完成 / 有效任务数。阻塞和待验收仍计入分母。全部取消显示不适用。每项权重相同，拆分粒度会影响比率。按阶段显示时，是否可开始仍检查跨阶段依赖。状态记录不可靠时脚本拒绝统计。

## 七、按需加载

```bash
python scripts/generate-context.py
python scripts/generate-context.py --task T-004 --limit 2800
python scripts/generate-context.py --task T-004 --output ai/archive/T-004-恢复摘要-01.md
```

默认优先保留本任务、依赖、恢复索引与最近交接，定向提取追踪行、阅读路径和登记节选。用 --level core 只看现场，用 --level history 再查同任务交接与关联决定。--limit 覆盖配置预算。截断时回原文核对，必要时扩大预算。生成器不会上传内容、扫描所有源码、读取 .env 或自动同步聊天。上下文含项目内部信息，给外部模型前检查可分享范围。同名文件拒绝覆盖，请改名。

## 八、机器维护的文档格式

三个表格保留各自文件中的 DATA 和 END 注释。注释之间只允许一个竖线表格，第一行为固定表头，第二行为分隔线。不得插入空白行、分段或单元格内的竖线。空值写 -。多个依赖、关联编号或路径以英文逗号分隔。文件名不要含英文逗号。表格内路径均为协作根相对路径，统一使用 /，不允许绝对路径和上级目录。

| 文件 | 修改约定 |
|---|---|
| ai/TASK_BOARD.md | 状态唯一来源；证据填单个 ai/sessions/ 下的 .md 文件 |
| docs/00-project/ARTIFACTS.md | 每个 R、F、API、DB、QA 编号只登记一次，关联 Markdown 中存在同编号标题 |
| docs/00-project/TRACEABILITY.md | 每行一个功能和一个任务，可关联多项需求、接口、数据和验收；完成时实现路径必填 |
| ai/CURRENT_STATUS.md | 只有一行“当前任务：编号”或“当前任务：无”，保留 ACTION 和 DONE 区 |
| ai/HANDOFF.md | 焦点与上一文件相同，保留 ACTION 和 DONE 区，再保留 SESSION 与 ENDSESSION 区 |

系统不解析复杂的 Markdown 转义或 HTML 表格。脚本控制区外可写自由说明。长文本和测试日志放独立 Markdown，不塞入看板。人工更新后先复查 Git 差异，改到不应变动的内容时只修正自己本次的变更。

## 九、故障恢复

- **权限或路径错误**。确认当前目录不是母版、文件权限正确、路径不含符号链接。Windows 目录名避开保留字。若终端中文乱码，切换 UTF-8 终端，检查 Python 实际版本。
- **.ai-kit.lock 存在**。任务与交接工具共享短期写锁。先确认是否仍有进程工作。若异常退出，查看锁内进程号，对照实际文件、Git 差异和备份，确认无人写入后再清理残留锁。不要强行抢占。
- **状态不一致**。对照看板、焦点、交接和最新会话确认已发生的事实。逐项修复引用再重跑检查，不捏造通过记录。证据缺失时恢复原始文件或退回待验收。
- **写入中断**。工具会尽力恢复本次变更，多文件更新无法抵御断电。检查是否有半写入或空目录。用 Git 差异和原始备份逐份核对。不同会话不要同时改同一看板；本地文件锁不能协调不同电脑。
- **升级冲突**。任何一次初始化都不用于覆盖升级。先从新版母版运行 `python aikit.py upgrade --target ../app --check`。如有冲突，按[升级手册](升级与回滚.md)保留定制并人工核对。
