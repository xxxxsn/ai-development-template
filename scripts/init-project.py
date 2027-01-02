"""在独立目标创建模板。默认预览。只新增文件，不修改既有文件。"""
import sys
sys.dont_write_bytecode = True
import argparse, os
from pathlib import Path
from kit import ROOT, split, entry, config, parse_config, safe, linklike, read, dump, validate
import hashlib
from knowledge import pages, initialize, local, describe
from upgrade import BASELINE, MANIFEST, PANEL_FILES, baseline_text, check_map, parse, raw

def main():
    p = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    source = p.add_mutually_exclusive_group()
    source.add_argument('--config', type=Path, help='项目配置路径，默认使用母版 project.yaml')
    source.add_argument('--profile', choices=['meeting-room', 'inventory-service', 'operations-ui', 'android-notes', 'text-reader'], help='使用一套内置示例')
    p.add_argument('--target', type=Path, required=True, help='目标目录，必须位于本模板目录外')
    p.add_argument('--mode', choices=['new', 'adopt', 'sidecar'], default='new', help='新建、接入、独立子目录')
    p.add_argument('--name', help='覆盖配置内的名称')
    p.add_argument('--code', help='覆盖配置内的项目代号')
    p.add_argument('--description', help='覆盖项目描述')
    p.add_argument('--stack', help='用英文逗号分隔的技术规范，覆盖配置')
    p.add_argument('--use-preferences', action='store_true', help='显式导入本机已保存的可共享偏好')
    p.add_argument('--require-tests', action='store_true', help='业务任务必须提供 test 机器证据，不影响启动任务')
    p.add_argument('--apply', action='store_true', help='预检完成后执行')
    a = p.parse_args()
    bundle = ROOT / MANIFEST
    if not bundle.is_file():
        raise ValueError('请从干净的模板母版运行初始化，项目副本不可用于派生')
    source = ROOT / ('examples/' + a.profile + '.yaml') if a.profile else a.config or ROOT / 'project.yaml'
    info = config(parse_config(source))
    prefs = local(ROOT)[2] if a.use_preferences else {}
    if a.use_preferences:
        if not prefs:
            raise ValueError('请先通过 preferences set 保存本机偏好')
        print('本次导入项目、将随项目共享：' + describe(prefs))
        initialize(info, prefs, a.config or a.profile or a.mode != 'new')
    project = info['project']
    for k in ('name', 'code', 'description'):
        if getattr(a, k) is not None:
            project[k] = getattr(a, k)
    if a.stack is not None:
        info['technology']['standards'] = split(a.stack)
    config(info)
    target = Path(os.path.abspath(a.target.expanduser()))
    if any((linklike(x) for x in [target, *target.parents])):
        raise ValueError('目标及祖先不可为符号链接或目录联接，请改用物理路径')
    if target == ROOT or ROOT in target.parents or target in ROOT.parents:
        raise ValueError('请将母版与项目放在互不嵌套的目录')
    if target.exists() and (not target.is_dir()):
        raise ValueError('目标不是目录')
    if a.mode == 'new' and target.exists() and any(target.iterdir()):
        raise ValueError('新建需要空目录。老项目请使用 adopt 或 sidecar')
    if a.mode != 'new' and (not target.is_dir()):
        raise ValueError('接入要求已有目标目录')
    if a.mode == 'sidecar':
        target = safe(target, '.ai-kit')
        if target.exists():
            raise ValueError('独立目录已存在，请检查已有接入')
    if a.apply and project['code'] == 'my-project' and (project['name'] == '我的新项目'):
        raise ValueError('请设置实际项目名称或代号')
    # 只复制发行清单，避免带入工作日志、凭据或用户自行新增的文件。
    manifest = parse(raw(ROOT, MANIFEST), MANIFEST)
    check_map(manifest)
    html = {name for name in manifest if name.lower().endswith(('.html', '.htm'))}
    if 'scripts/product_prompts.py' not in manifest:
        raise ValueError('缺少产品经理阶段提示词，请使用完整发行母版')
    if html != set(PANEL_FILES):
        raise ValueError('面板模板不完整或包含未批准的 HTML 文件，请使用完整发行母版')
    plan = {}
    conflicts = []
    kept = []
    for path, checksum in manifest.items():
        text = read(ROOT, path)
        if path != 'project.yaml' and hashlib.sha256(text.encode()).hexdigest() != checksum:
            raise ValueError('母版已改动，防止拷贝旧项目内容，请重新解压母版：' + path)
        if path == 'project.yaml':
            text = dump(info) + '\n'
        if path == 'ai/PROJECT_CONTEXT.md':
            text += f"\n## 初始化输入\n\n名称：{project['name']}\n\n代号：{project['code']}\n\n目标：{project['description']}\n\n技术说明：{info['technology']['notes']}\n\n接入方式：{a.mode}。技术和开关的当前值以 project.yaml 为准。\n"
        if path == 'README.md':
            text = f"# {project['name']} · 开发入口\n\n{project['description']}\n\n本目录是已生成的项目工作区。跳过母版初始化，先读 AGENTS.md，运行 `python aikit.py start` 恢复任务。首次运行从 T-001 开始。底下保留通用指南。\n\n" + text
        dest = safe(target, path)
        if a.mode == 'adopt' and (path in ('.env.example', '.editorconfig', '.gitignore') or (dest.exists() and path in ('README.md', 'AGENTS.md', 'CLAUDE.md', 'CHANGELOG.md'))):
            kept.append(path)
            path = '.ai-template/merge/' + path + '.suggestion.md'
            dest = safe(target, path)
            text = '以下为根文件 ' + kept[-1] + ' 的合并建议，按原项目要求人工整合。\n\n````text\n' + text + '\n````\n'
        if dest.exists():
            conflicts.append(path)
        if any((x.exists() and (not x.is_dir()) for x in dest.parents)):
            conflicts.append(path + ' 上级不是目录')
        plan[path] = text
    for path, text in pages(prefs).items():
        dest = safe(target, path)
        if path in plan or dest.exists() or any(x.exists() and not x.is_dir() for x in dest.parents):
            conflicts.append(path)
        plan[path] = text
    if a.require_tests:
        policy = 'ai/quality.json'
        if safe(target, policy).exists() or policy in plan:
            conflicts.append(policy)
        plan[policy] = dump({'business': ['test']}) + '\n'
    dest = safe(target, BASELINE)
    if dest.exists() or any(x.exists() and not x.is_dir() for x in dest.parents):
        conflicts.append(BASELINE)
    plan[BASELINE] = baseline_text(manifest)
    if conflicts:
        raise ValueError('同名冲突，未写入。可改为 sidecar：' + ', '.join(conflicts[:15]))
    print(f"项目 {project['name']}   目标 {target}   模式 {a.mode}   计划新增 {len(plan)} 文件")
    if kept:
        print('仅生成合并建议：' + ', '.join(kept))
    for path in sorted(plan):
        print('+ ' + path)
    if not a.apply:
        print('预演结束；未写入。确认后用相同参数追加 --apply。')
        return
    target.mkdir(parents=True, exist_ok=True)
    # 以独占新建方式写入；失败时只回收本次创建的文件。
    created = []
    try:
        for path, text in plan.items():
            dest = safe(target, path)
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open('x', encoding='utf-8', newline='\n') as f:
                created.append(dest)
                f.write(text)
        errors, warnings, _ = validate(target)
        if errors:
            raise ValueError('；'.join(errors))
    except Exception:
        for f in reversed(created):
            f.unlink(missing_ok=True)
        raise
    for w in warnings:
        print('提醒：' + w)
    if a.mode == 'sidecar':
        print('请在仓库根入口显式指向 .ai-kit/AGENTS.md，或每次先指定读取该文件。')
    print('完成。未创建 Git 仓库，未提交，未推送。')

if __name__ == '__main__':
    entry(main)
