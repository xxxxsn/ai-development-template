# AI Development Template · English quick start

[中文完整教程](README.md) · [Releases](https://github.com/xxxxsn/ai-development-template/releases/latest) · [Changelog](CHANGELOG.md)

Keep project decisions, tasks, handoffs and test evidence in the repository so that Claude Code, Codex or a teammate can resume work from the same files. The main guide, command output and generated documents are primarily in Chinese. This page covers the first session, a return visit and a move to another machine.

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

## Turn a rough idea into a reviewed prototype

Run `python aikit.py dashboard` and select **AI 产品经理**. Copy any of the three prompts directly into Claude Code or Codex. Describe your idea in that conversation. The dashboard never sends the prompt, reads the conversation, or calls an AI service. The prompts work in either assistant without selecting a provider.

1. **生成原型** · `python aikit.py product prompt create` asks for an offline, clickable HTML file with a short walkthrough. If the assistant already has the idea, send the prompt as is.
2. **修改原型** · `python aikit.py product prompt revise` asks for an updated file with the original preserved. When switching tools, supply the exact file and your feedback.
3. **确认后生成开发文档** · `python aikit.py product prompt docs` requires explicit approval of the reviewed version before documenting the product, interactions, architecture, data, interfaces, acceptance tests and tasks. Authorizing these documents does not start implementation.

The **旧版工作区** entry retains the earlier local planner and its paired exports. Formal review is optional for new users. If enabled, check `product status`, use the matching plan and prototype, respect the approval record and verify `product check`. Ordinary HTML files cannot be imported as a paired review package. The separate library of 40 scenarios is still available via `python aikit.py prompt list`. See the [product guide](scripts/AI产品经理.md) and [prompt guide](scripts/AI提示词中心.md).

## Explore v2.2.2 and upgrade safely

Use `python aikit.py COMMAND --help` with `preferences`, `memory`, `scan`, `trace`, `impact`, `dashboard` or `team` for personal settings, durable project notes, repository inventory, traceability, change review, a local dashboard and coordination across tasks.

From a clean newer template, run `python aikit.py upgrade --target ../existing --check`. Read the proposed changes and resolve conflicts before applying. Save the local backup ID if you proceed. Rollback requires the backup and the original workspace location. See the [Chinese upgrade guide](scripts/升级与回滚.md) for details.

## Support and license

Use [Discussions](https://github.com/xxxxsn/ai-development-template/discussions) for usage questions and [Issues](https://github.com/xxxxsn/ai-development-template/issues) for reproducible bugs. Keep private data and vulnerability details out of public posts. For reporting guidance see [Security](SECURITY.md). Contributions are welcome under the [MIT license](LICENSE). See [Contributing](CONTRIBUTING.md) and the [Code of Conduct](CODE_OF_CONDUCT.md).
