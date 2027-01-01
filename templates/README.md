# 中文模板索引

这里保存可复制的空白表单。先阅读对应阶段指南，再将需要的模板复制到实际工作位置。保留模板本体以便下一次使用。尖括号形式的「〈待填项〉」需改为项目事实。暂时找不到依据时写明缺少什么和如何验证，不能把示例当成用户决定。

| 模板 | 建议用途 | 放置建议 |
|---|---|---|
| [项目概览](PROJECT_TEMPLATE.md) | 初次识别项目、交付边界和启动入口 | `docs/00-project/` |
| [产品需求](PRD_TEMPLATE.md) | 用户目标、范围和成功条件 | `docs/01-product/` |
| [功能设计](FEATURE_TEMPLATE.md) | 用户动作、状态、错误与验收 | `docs/02-features/` |
| [原型核查](PROTOTYPE_TEMPLATE.md) | 演示脚本、版本与差异 | `docs/03-prototype/` |
| [界面设计](UI_TEMPLATE.md) | 组件、响应式和视觉差异 | `docs/04-ui-design/` |
| [架构方案](ARCHITECTURE_TEMPLATE.md) | 依赖、模块与故障隔离 | `docs/05-architecture/` |
| [数据存储](DATABASE_TEMPLATE.md) | 字段、索引、迁移与核对 | `docs/06-database/` |
| [接口定义](API_TEMPLATE.md) | 调用、契约、版本和异常 | `docs/07-api/` |
| [业务规则](BUSINESS_TEMPLATE.md) | 公式、状态、例外和独立样本 | `docs/08-business/` |
| [第三方集成](INTEGRATION_TEMPLATE.md) | 授权边界、转换和降级 | `docs/09-integration/` |
| [测试用例](TEST_CASE_TEMPLATE.md) | 预期与实际执行证据 | `docs/10-testing/` |
| [部署恢复](DEPLOYMENT_TEMPLATE.md) | 环境依赖、启动、备份和恢复 | `docs/11-deployment/` |
| [版本发布](RELEASE_TEMPLATE.md) | 特定版本的发布、停止和回退条件 | `docs/11-deployment/` |
| [安全评审](SECURITY_TEMPLATE.md) | 数据分类、权限与风险验收 | `docs/12-security/` |
| [架构决策](DECISION_TEMPLATE.md) | 取舍理由、版本和替代关系 | `docs/13-decisions/` |
| [需求变更](CHANGE_REQUEST_TEMPLATE.md) | 原目标与新行为的影响分析 | `docs/13-decisions/` |
| [任务拆分](TASK_TEMPLATE.md) | 复杂任务实施说明 | 关联到已有看板的任务编号 |
| [会话记录](SESSION_TEMPLATE.md) | 单次工作证据 | `ai/sessions/` 新建独立文件 |
| [交接现场](HANDOFF_TEMPLATE.md) | 下一会话接手所需最少信息 | 对照 `ai/HANDOFF.md` 更新，保留原有机器字段 |
| [缺陷报告](BUG_TEMPLATE.md) | 复现、根因和回归 | `docs/10-testing/`，关联问题索引 |

## 写入规则

1. 只为实际工作复制表单。没有数据库的命令行工具可以省去数据库模板，改用接口模板写清命令参数、退出码和文件影响。
2. 先查已有文档与编号，复用真实权威位置。表单内引用的关联对象用稳定编号或从落地位置出发的相对路径，复制后检查链接。
3. 空白表单不是项目证据。缺失项写明待核实事项、依赖及下一步；不适用项说明原因。验收预期与执行结果分开填写。
4. 项目进度只从 `ai/TASK_BOARD.md` 读取。任务设计描述验收边界；会话记录保存当次差异；交接文件仅保留当前现场。不得把历史进度复制成第二张活动看板。
5. 涉及隐私和密钥只填写经脱敏的证据路径、变量名或工单编号。样例选择可复现的虚构数据。

## 与登记检查兼容

登记到 `docs/00-project/ARTIFACTS.md` 的文档，其 Markdown 标题要以真实编号开头，编号后跟空格和名称。需求、功能、接口、数据和验收分别使用 `R-004`、`F-004`、`API-004`、`DB-004`、`QA-004` 这样的格式，数字至少三位。这里仅示例格式，请分配项目内未使用的编号。

例如把 `# 〈F-编号〉 〈功能名称〉` 替换成 `# F-023 取消预约`。一份文件包含多个登记项时，分别为每个编号设置独立标题，每个登记项都指向同一个实际文件。登记表里写文件的相对路径，不能把模板路径或标题锚点当成正式文档路径。
