# AI Development Template v2.3.0 · English quick start

[中文完整教程](README.md) · [Releases](https://github.com/xxxxsn/ai-development-template/releases/latest) · [Changelog](CHANGELOG.md)

Keep project decisions, tasks, handoffs and test evidence in the repository so that Claude Code, Codex or a teammate can resume work from the same files. The main guide, command output and generated documents are primarily in Chinese. If you are still exploring an idea, [start with a prototype](#turn-a-rough-idea-into-one-testable-development-task). The rest of this guide covers the first coding session, a return visit and a move to another machine.

## Resume a project in v2.3.0

Run `python aikit.py resume` inside the actual project, then open the home panel with `python aikit.py dashboard`. The three handoff prompts are also available as `resume --mode continue`, `resume --mode move` and `resume --mode switch`. Inspect the project information before sending it to an assistant. The panel stays local.

Use `product progress` for evidence and next steps. `product record` registers an existing prototype, reviewed documents or an authorized copy of an assessment. The assessment stays in the conversation until you decide to save it. After changing a file, review affected evidence again. For a project with a live approved baseline, `product diff` shows the independent candidate and affected tasks. Withdrawal preserves history. Restoring an old design creates a fresh candidate that requires approval.

Before moving, export a `doctor` snapshot and transfer the permitted project files separately. A v2 snapshot includes a product digest. Run `doctor --compare` on the other machine and resolve missing or changed materials before continuing. See the [Chinese walkthrough](README.md#design-journal) and [handoff guide](scripts/AI上下文恢复与迁移指南.md).

## Start a disposable project

Download the full release ZIP and extract it into its own directory. Keep the original template separate from the project it creates. Run the following commands from the extracted template root using Python 3.10 or later. On Windows you can use `py -3`. On macOS or Linux you can use `python3`.

```bash
python aikit.py --version
python aikit.py init --profile text-reader --target ../reader-demo
python aikit.py init --profile text-reader --target ../reader-demo --apply
cd ../reader-demo
python aikit.py start
```

The first initialization command previews the files. Review the destination before adding `--apply`. Choose a different directory if the target already contains work. The bundled profiles use the Python standard library. Indented YAML configurations require PyYAML.

The profile sets up a collaboration workspace. The app itself remains to be built. The initial task is `T-001`, which checks the project baseline. A new workspace may report a missing Git repository or an empty business traceability matrix.

Open the generated project in your assistant and try this message.

> Read AGENTS.md and the protected scope in ai/DO_NOT_CHANGE.md. Run python aikit.py start. Verify the current branch, local changes and task dependencies. Explain the next acceptance check in English, then continue the selected task. Preserve unrelated work and record what actually ran. Leave unfinished tasks open. Do not commit or push.

## Adopt an existing project

From the separate template root, preview a sidecar installation. Make an independent backup first. This mode puts collaboration files in `.ai-kit/` and leaves your existing root instructions in place.

```bash
python aikit.py init --mode sidecar --profile text-reader --target ../existing
python aikit.py init --mode sidecar --profile text-reader --target ../existing --apply
cd ../existing/.ai-kit
python aikit.py start
```

Choose a profile matching your project. Ask the assistant to open `.ai-kit/AGENTS.md` explicitly from the business root. Use `--mode adopt` if you prefer root-level integration and are prepared to review name conflicts and merge suggestions.

## Resume and finish a session

Run these commands from the generated workspace. In sidecar mode, use the `.ai-kit/` directory.

| Goal | Command or location |
| --- | --- |
| Resume the active task | `python aikit.py start` |
| Load a compact summary | `python aikit.py context --level core --limit 1200` |
| Investigate one task | `python aikit.py history --task T-001` |
| Check task and evidence references | `python aikit.py check` |
| Review how to run a local verification command | `python aikit.py verify --help` |
| Inspect project progress | `python aikit.py status` |
| Review the handoff options | `python aikit.py finish --help` |
| Check the environment and local Git state | `python aikit.py doctor` |

Before leaving, save a handoff with the actual checks, results, unresolved risks and next action. Running `finish` without arguments performs a read-only review. Saving a handoff takes explicit arguments and `--apply`. Review the command after `verify --run --` before authorizing it. A successful structure check alone cannot establish that the business behavior works.

When moving computers, transfer your intended work through your usual reviewed workflow. Include new coordination files and the baseline at `.ai-template/baseline.json`. Keep secrets and local backups private. On the new machine check your branch, expected commit and dependencies, then run `doctor`, `start` and the relevant project tests.

## Turn a rough idea into one testable development task

The **AI 产品经理** workspace in v2.3.0 contains six independent prompts for Claude Code and Codex. The prompts and on-screen examples are in Chinese. You can add your own instructions in the assistant, including your preferred response language. The workspace does not require an API key, send messages, read conversations or authorize changes.

### Open the workspace

Run `python aikit.py dashboard` and choose **AI 产品经理**. Keep the terminal open while using the local dashboard. To take just the six prompts with you, run this command from the extracted template directory.

```bash
python aikit.py product export --output ../pm.html
```

Choose a **new** `.html` filename in an existing directory outside both the tool and the project. Open the result in a browser. This standalone workspace contains built-in prompts, 30 examples and a guide, with no project data. You can use it offline. A full `dashboard --output` snapshot can contain project information and needs a separate privacy review. Your assistant will create a third kind of file, the interactive prototype of your product. Keep that file in a dedicated draft directory or in your project.

Select a stage, use **查看提示词** to review the text and click the blue copy button. **全部提示词** offers quick access to all six. If the browser blocks clipboard access, copy the selected text manually. Paste one prompt into the assistant with access to your project. Add the details there, then send it. If you have already explained the idea in the same conversation, you can paste the first prompt without repeating yourself.

### Choose the right stage

Run `python aikit.py product prompt list` for the six names. The commands below print the same general-purpose text as the workspace. They do not send the text to a model or write it to your clipboard.

| Stage | Terminal command | What to add in the assistant | What to expect |
| --- | --- | --- | --- |
| 生成原型 · Prototype | `python aikit.py product prompt create` | A user and a problem, even if you cannot name the features yet | A self-contained, clickable HTML file, an example path through it and assumptions to check |
| 修改原型 · Revise | `python aikit.py product prompt revise` | The file you tried, what felt wrong and what should stay intact | A new file, a comparison with the previous version and steps to retest |
| 检查遗漏 · Find gaps | `python aikit.py product prompt gaps` | A specific prototype and any concerns you have | A read-only report of missing scenarios, risks and ways to reproduce them |
| 生成开发文档 · Document | `python aikit.py product prompt docs` | Your explicit confirmation of the file, version and agreed scope | Working documents, traceability, acceptance criteria and a handoff |
| 核对一致性 · Cross-check | `python aikit.py product prompt audit` | The agreed prototype, document index and relevant decisions | A read-only review in both directions, with conflicts, missing evidence and blockers |
| 开始开发 · Implement | `python aikit.py product prompt develop` | Separate permission to begin one specific task with clear limits | A readiness check, followed by implementation, tests and a handoff if authorized and unblocked |

You can revise and review as often as needed. Existing projects can start at the relevant stage. The example selector changes the illustration only. Chat, appointments, business approvals, desktop apps and command-line utilities each have six example messages. None of those messages, sample approvals or project names is included in the copied prompt.

### Try a practical example

Start with “I want a chat app for friends. We keep losing the latest dinner arrangements in a busy group conversation.” Open the assistant’s HTML file and see if you can find the final time and location after a dozen new messages. Ask for a revised prototype that keeps the arrangement at the top of the chat. Check what happens when the organizer changes the time and then cancels the edit. Run the gaps review to look for edge cases such as someone joining after the update.

Once you have tested the actual file, identify the approved version and scope in the conversation. Ask for the design documents. Cross-check who can edit the arrangement, which values are stored and which tests cover cancellation. A mismatch between organizer-only editing in the prototype and unrestricted writes in the API design calls for a decision and another check. When ready, authorize a small task such as local text exchange between two test users. Keep any unresolved group features out of that task. Selecting the last stage does not give the assistant permission to write code.

For a command-line project, an HTML prototype can simulate arguments, a terminal session and files before and after a dry run. Ask the assistant to document input formats, exit codes and recovery instead of assuming every product needs a web service or a database. See the [complete worked examples](README.md#product-start).

### Move to another assistant or use project-level review

Carry the prototype, change notes, confirmation record, design files, audit findings and unfinished tasks as appropriate. If a read-only report is only in a conversation, transfer its relevant findings explicitly. The standalone prompt workspace does not preserve your project or chat history.

Teams using formal review should run `python aikit.py product status` in the project workspace and follow the [review guide](README.md#product-review). Prepare a matching plan and HTML file according to the [product manual](scripts/AI产品经理.md). Use `python aikit.py product pair --plan ../review/plan.json` to inspect the required markers before importing. A copied prompt cannot change a review status. The independent library of **40 everyday scenarios** is available with `python aikit.py prompt list`. See the [prompt guide](scripts/AI提示词中心.md) for project-aware templates.

## Explore v2.3.0 and assess an upgrade

Use `python aikit.py COMMAND --help` with `preferences`, `memory`, `scan`, `trace`, `impact`, `dashboard` or `team` for personal settings, durable project notes, repository inventory, traceability, change review, a local dashboard and coordination across tasks.

You can export the standalone workspace from the new template without changing an existing project. The six-stage workspace has no form for restoring historical browser drafts. Preserve original files, review decisions and any materials you need in the source environment before upgrading. An old HTML snapshot will not update itself.

From a clean newer template, run `python aikit.py upgrade --target ../existing --check`. Read the proposed changes and resolve conflicts before applying. Save the local backup ID if you proceed. Rollback requires the backup and the original workspace location. See the [Chinese upgrade guide](scripts/升级与回滚.md) for details.

## Support and license

Use [Discussions](https://github.com/xxxxsn/ai-development-template/discussions) for usage questions and [Issues](https://github.com/xxxxsn/ai-development-template/issues) for reproducible bugs. Keep private data and vulnerability details out of public posts. For reporting guidance see [Security](SECURITY.md). Contributions are welcome under the [MIT license](LICENSE). See [Contributing](CONTRIBUTING.md) and the [Code of Conduct](CODE_OF_CONDUCT.md).
