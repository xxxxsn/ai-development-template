"""AI 通用开发模板。项目与母版共用的中文入口，旧脚本仍可单独运行。"""
import sys
sys.dont_write_bytecode = True
import argparse
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE / 'scripts'
sys.path.insert(0, str(SCRIPTS))
try:
    from kit import entry, parse_config, config, workspace
    from upgrade import RELEASE
except ImportError as err:
    print('协作工具不完整，请核对 scripts/ 目录。' + str(err), file=sys.stderr)
    sys.exit(2)

ROUTES = {
    'product': 'product', 'resume': 'resume', 'prompt': 'prompt_center',
    'check': 'check-project', 'status': 'check-progress', 'feature': 'add-feature',
    'task': 'update-task', 'handoff': 'save-handoff', 'context': 'generate-context',
    'scan': 'scan', 'memory': 'knowledge', 'team': 'team', 'dashboard': 'dashboard',
    'verify': 'quality', 'doctor': 'doctor', 'upgrade': 'upgrade',
}
PROFILES = {
    'meeting-room': '会议室预约 · Java + Vue + MySQL',
    'inventory-service': '库存接口 · 后端服务',
    'operations-ui': '运营工作台 · React',
    'android-notes': '离线笔记 · Android',
    'text-reader': '文本工具 · Python',
    'custom': '自定义 · 母版 project.yaml',
}
HELP = """AI 通用开发模板 v%s    python aikit.py 命令 [参数]
母版   init       新建或接入项目，不带参数打开中文向导
       upgrade    预检升级或回滚，--apply 才写入
工作区 start      检查环境、恢复任务与下一步
       resume     继续上次开发，--mode continue / move / switch 输出可复制的恢复提示词
       context    生成分层摘要，--level core / task / history
       history    查阅指定任务的历史和关联决策
       status     按看板统计进度
       check      核对配置、依赖、追踪矩阵和完成证据
       doctor     核对环境与 Git，同步前后可导出、对照快照
       feature    一次登记需求、设计、任务与验收
       task       预演或更新任务状态、负责人、下一步
       verify     显式运行本地验证，记录结果和关联文件快照
       handoff    预演或保存交接记录
       finish     收工核对，可同时保存本次交接
规划   product      用 product prompt list 查看六个阶段，product prompt create 取得首段
                    用 product progress 查看六阶段证据，product record 登记，product action 取辅助提示词
                    用 product diff 查看候选影响，withdraw 撤回，restore 将历史版本另存为候选
                    可选 create、revise、gaps、docs、audit、develop
                    用 product export --output ../pm.html 导出通用工作台
                    用 product status 查看正式审核，product pair --plan 文件.json 核对标记
       prompt       40 个场景，用 prompt list 或 prompt show 03
增强   preferences  管理本机偏好或向项目导入可共享字段
       memory       建立、追加、检索六类长期记忆
       scan         静态扫描当前或外部项目，可在接入前使用
       trace        查需求、实现、验收与交付链路
       impact       从编号、路径、表、接口或 Git 差异反查影响
       dashboard    启动仅本机可访问的只读面板
       team         任务认领、工作树、契约和修改范围检查
使用 python aikit.py 命令 --help 查看参数。直接运行 python aikit.py 进入菜单。
""" % RELEASE


def run(script, args):
    return subprocess.call([sys.executable, '-B', str(SCRIPTS / (script + '.py')), *args])


def choose(title, options):
    print(title)
    for i, label in enumerate(options.values(), 1):
        print(f'  {i}. {label}')
    ans = input('输入序号，0 退出 › ').strip()
    if ans == '0' or not ans:
        return None
    if ans not in [str(n) for n in range(1, len(options) + 1)]:
        raise ValueError('请选择菜单中的序号')
    return list(options)[int(ans) - 1]


def ask(prompt, default=''):
    answer = input(prompt + (f' [{default}]' if default else '') + ' › ').strip()
    if not answer and not default:
        raise ValueError(prompt + ' 不能为空')
    return answer or default


def wizard():
    if not (SCRIPTS / 'distribution.json').is_file():
        raise ValueError('当前是项目副本，运行 start 即可。新项目请从独立母版初始化。')
    mode = choose('如何接入？', {'new': '新建空目录', 'sidecar': '保留老项目，工具放入 .ai-kit',
                             'adopt': '老项目根接入，遇到重名先检查'})
    profile = choose('选择配置，可在下一步改名', PROFILES) if mode else None
    if not profile:
        return 0
    path = HERE / ('project.yaml' if profile == 'custom' else f'examples/{profile}.yaml')
    project = config(parse_config(path))['project']
    args = ['--mode', mode, '--config', str(path)]
    for key, title in [('name', '项目名称'), ('code', '项目代号（小写英文开头）'), ('description', '项目目标与验收条件')]:
        args.extend(['--' + key, ask(title, '' if profile == 'custom' else project[key])])
    if profile == 'custom':
        stacks = input('可选技术规范（如 java,spring-boot,vue3,mysql，回车沿用配置） › ').strip()
        if stacks:
            args.extend(['--stack', stacks])
    args.extend(['--target', ask('目标路径（请勿加引号）')])
    status = run('init-project', args)
    if status:
        return status
    if input('按预演结果写入？输入 yes 确认，回车取消 › ').strip().lower() != 'yes':
        print('已取消，没有写入。')
        return 0
    return run('init-project', args + ['--apply'])


def workflow(action, args):
    """组合只读核对与交接。写入前完整检查，错误码向调用者传递。"""
    p = argparse.ArgumentParser(prog='aikit.py ' + action, allow_abbrev=False,
                                description='开工恢复' if action == 'start' else '收工核对，默认只读')
    p.add_argument('--root', type=Path, default=HERE, help='协作根或含 .ai-kit 的业务根')
    p.add_argument('--remote', action='store_true', help='显式联网比较远端')
    p.add_argument('--expect', help='核对期望提交')
    p.add_argument('--compare', help='对照旧机器的 JSON 快照')
    p.add_argument('--strict', action='store_true', help='环境或项目提醒也算失败')
    p.add_argument('--task', help='指定任务号')
    if action == 'start':
        p.add_argument('--level', default='task', help='core/task/history 或 L1/L2/L3')
        p.add_argument('--limit', type=int, help='摘要字符数，1000 至 30000')
    else:
        p.add_argument('--export', help='在仓库外新建交接快照，交接写入后再单独导出')
        for k, tip in [('base', '基线'), ('files', '涉及文件，英文逗号分隔'), ('summary', '改动'),
                       ('check', '验证方式'), ('result', '实际结果'), ('next', '下一动作'),
                       ('sync', '同步情况'), ('risk', '风险'), ('verdict', '通过/失败/阻塞/未执行')]:
            p.add_argument('--' + k, help=tip)
        p.add_argument('--apply', action='store_true', help='保存完整交接，不自动完成任务')
    a = p.parse_args(args)
    root = workspace(a.root)
    shared = ['--root', str(root)]
    strict = ['--strict'] if a.strict else []
    doctor = shared + strict + (['--remote'] if a.remote else [])
    for option in ('compare', 'expect'):
        if getattr(a, option):
            doctor.extend(['--' + option, getattr(a, option)])
    if action == 'start':
        status = run('doctor', doctor)
        if status:
            print('暂不自动选任务。先核对上方差异，需要单独读摘要请用 context。')
            return status
        ctx = ['--level', a.level]
        if a.task:
            ctx.extend(['--task', a.task])
        if a.limit is not None:
            ctx.extend(['--limit', str(a.limit)])
        return (run('check-project', shared + strict) if a.strict else 0) or run('generate-context', shared + ctx)
    handoff = []
    for key in ('task', 'base', 'files', 'summary', 'check', 'result', 'next', 'sync', 'risk', 'verdict'):
        if getattr(a, key) is not None:
            handoff.extend(['--' + key, getattr(a, key)])
    if a.export and (handoff or a.apply):
        p.error('导出的快照应反映最终现场。请先交接，再单独运行 finish --export。')
    if a.apply and not handoff:
        p.error('没有交接内容，直接运行 finish 即可核对。')
    status = run('check-project', shared + strict) or run('check-progress', shared)
    if status:
        return status
    if handoff:
        status = run('doctor', doctor)
        if status:
            print('收工预检未通过，未写入。需要单独记录阻塞时，可使用 handoff。')
            return status
        status = run('save-handoff', shared + handoff + (['--apply'] if a.apply else []))
        if status:
            return status
    else:
        status = run('doctor', doctor + (['--export', a.export] if a.export else []))
    print('已在预检后保存交接，请重跑 doctor 检查新增文件。' if handoff and a.apply else '未保存新交接。', end='')
    print('请核对上方同步情况与真实测试。没有自动关闭任务、提交或推送。')
    return status


def main():
    try:
        args = sys.argv[1:]
        if not args:
            which = choose('AI 通用开发模板 v' + RELEASE, {
                'init': '新建或接入项目', 'start': '恢复工作', 'status': '查看进度',
                'check': '检查项目', 'finish': '收工核对（只读）', 'doctor': '环境与换机检查',
                'history': '查看任务历史', 'help': '全部命令与用法',
                'scan': '扫描本地项目', 'trace': '查看需求链路', 'impact': '分析当前 Git 变更',
                'preferences': '查看本机偏好', 'memory': '长期记忆', 'dashboard': '打开项目面板',
                'team': '查看协作分工', 'product': 'AI 产品经理 · 浏览六阶段提示词',
                'prompt': 'AI 提示词中心 · 查看场景', 'resume': '继续上次开发 · 恢复摘要与交接'})
            if not which:
                return 0
            args = ['product', 'prompt', 'list'] if which == 'product' else [which]
        name, rest = args[0], args[1:]
        if name in ('--version', '-V'):
            print('v' + RELEASE)
            return 0
        if name in ('--help', '-h', 'help'):
            print(HELP)
            return 0
        if name == 'init':
            return run('init-project', rest) if rest else wizard()
        if name in ('start', 'finish'):
            return workflow(name, rest)
        if name == 'history':
            return run('generate-context', rest + ['--level', 'history'])
        if name in ('trace', 'impact'):
            return run('impact', [name, *rest])
        if name in ('preferences', 'prefs'):
            return run('knowledge', ['preferences', *rest])
        if name == 'prompt' and not rest:
            rest = ['list']
        if name in ROUTES:
            return run(ROUTES[name], rest)
        raise ValueError('未知命令 ' + name + '，运行 python aikit.py --help 查看用法。')
    except (EOFError, KeyboardInterrupt):
        print('\n输入已结束，操作中断。', file=sys.stderr)
        return 130


if __name__ == '__main__':
    entry(main)
