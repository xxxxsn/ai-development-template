"""验证任务，只有显式 --run -- 命令才执行。参见 scripts/验收关卡.md。"""
import sys
sys.dont_write_bytecode = True
import hashlib
import json
import os
import re
import signal
import subprocess
import threading
import time
import uuid

from kit import (BOARD, HEAD, TRACE, COLUMNS, REGISTER, REG, TODAY, cli,
                 commit_files, ensure_workspace, entry, load, pairs, read,
                 safe, split, table)

POLICY = "ai/quality.json"
MARK = "<!-- QUALITY-v1 -->"
GATE = re.compile(r"[a-z][a-z0-9_-]{0,39}")
TASK = re.compile(r"T-[0-9]{3,}")


def policy(root):
    """项目级要求与任务级要求取并集，不允许隐含执行器或命令。"""
    if not safe(root, POLICY).exists():
        return {}
    p = json.loads(read(root, POLICY), object_pairs_hook=pairs)
    if not isinstance(p, dict) or set(p) - {"business", "tasks", "technical"}:
        raise ValueError(POLICY + " 仅允许 business、tasks 和 technical")
    tasks = p.get("tasks", {})
    if not isinstance(tasks, dict) or not all(TASK.fullmatch(k) for k in tasks):
        raise ValueError(POLICY + " tasks 必须按任务号配置")
    for seq, pattern in [(p.get("technical", []), TASK), (p.get("business", []), GATE),
                         *((gates, GATE) for gates in tasks.values())]:
        if not isinstance(seq, list) or not all(isinstance(x, str) and pattern.fullmatch(x)
                                               for x in seq) or len(seq) != len(set(seq)):
            raise ValueError(POLICY + " 任务和关卡须为格式正确、无重复的字符串数组")
    return p


def required(p, task, trace):
    return sorted(set(p.get("tasks", {}).get(task, [])) |
                  set(p.get("business", []) if trace else []))


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def project_dir(root):
    return root.parent if root.name == ".ai-kit" else root


def snapshot(root, row, trace, known, extra):
    """绑定任务、条款、设计和实现，忽略看板状态、负责人、会话等日常变化。"""
    ids = set(split(row[6]))
    files = set()
    if not all(isinstance(x, str) and x for x in extra):
        raise ValueError("附加路径格式错误")
    project = project_dir(root)
    if project != root and trace and not extra:
        raise ValueError("独立子目录的业务任务请用 --files 指明父项目中的实际实现文件")
    for link in trace:
        for i in (0, 1, 4, 5, 6):
            ids.update(split(link[i]))
        files.update(split(link[3]) + split(link[7]))
    for key in ids:
        if key not in known:
            raise ValueError("任务引用了未登记的编号 " + key)
        files.add(known[key])
    sums = {}
    targets = {(root, f) for f in files} | {(project, f) for f in extra}
    for directory, path in sorted(targets):
        f = safe(directory, path)
        if not f.is_file():
            raise ValueError("快照引用路径不是文件 " + path)
        if f.name.lower().startswith(".env") or f.suffix.lower() in (".pem", ".key", ".pfx"):
            raise ValueError("快照不能引用凭据文件")
        raw = f.read_bytes()
        if b"\0" not in raw:
            raw = raw.replace(b"\r\n", b"\n")
        sums[f.relative_to(project).as_posix()] = digest(raw)
    scope = [row[:4], row[6], sorted(trace), sums]
    return digest(canonical(scope).encode()), len(sums)


def counts(output):
    """仅解析常见工具的结尾摘要。无法识别的结果不视作测试成功。"""
    text = re.sub(r"\x1b\[[0-9;]*m", "", output)
    ran = re.findall(r"^Ran (\d+) tests? in [^\n]+", text, re.M)
    if ran:
        if int(ran[-1]) == 0:
            return [0, 0, 0]
        match = re.findall(r"^(OK|FAILED)(?: \(([^)]*)\))?\s*$", text, re.M)
        if not match:
            return None
        status, details = match[-1]
        fields = {k.strip(): int(n) for k, n in re.findall(r"([a-z ]+)=(\d+)", details)}
        bad = sum(fields.get(k, 0) for k in ("failures", "errors", "unexpected successes"))
        skipped = fields.get("skipped", 0) + fields.get("expected failures", 0)
        return [max(0, int(ran[-1]) - bad - skipped), max(bad, int(status == "FAILED")), skipped]
    mvn = re.findall(r"Tests run: (\d+), Failures: (\d+), Errors: (\d+), Skipped: (\d+)", text)
    if mvn:
        n, f, e, s = map(int, mvn[-1])
        return [max(0, n - f - e - s), f + e, s]
    for line in reversed(text.splitlines()):
        if not re.search(r"\b(?:passed|failed|skipped|errors?|xfailed)\b", line):
            continue
        if not (re.search(r"\bin \d+(?:\.\d+)?s\b", line) or
                re.match(r"^\s*Tests\s*:?\s+\d+", line)):
            continue
        info = {k: int(n) for n, k in re.findall(r"(\d+) (passed|failed|skipped|errors?|xfailed)\b", line)}
        if info:
            return [info.get("passed", 0), sum(info.get(x, 0) for x in ("failed", "error", "errors")),
                    info.get("skipped", 0) + info.get("xfailed", 0)]
    return None


def success(result):
    numbers = result["counts"]
    if numbers is not None:
        if not isinstance(numbers, list) or len(numbers) != 3 or any(
                type(x) is not int or x < 0 for x in numbers):
            raise ValueError("测试计数异常")
        if numbers[1] or numbers[0] == 0:
            return False
    return (result["exit"] == 0 and result["status"] == "正常" and
            (result["gate"] != "test" or numbers is not None))


def render(data):
    gates = data["runs"]
    passed = {r["gate"] for r in gates if success(r)}
    pending = set(data["required"]) - passed
    verdict = "失败" if any(not success(r) for r in gates) else "未执行" if pending else "通过"
    rows = []
    for r in gates:
        n = r["counts"]
        count = "未识别" if n is None else "/".join(map(str, n))
        rows.append(f'| {r["gate"]} | {r["time"]} | {r["ms"]} | {r["exit"]} | '
                    f'{count} | {r["status"]} | {"通过" if success(r) else "失败"} |')
    body = [
        "# " + data["task"] + " · 本地执行证据",
        "验收编号：" + data["qa"],
        "验证方式：命令行显式执行，按关卡汇总，命令及原始日志不入库",
        "实际结果：" + str(len(passed)) + " 个关卡通过，仍缺 " + (", ".join(sorted(pending)) or "无"),
        "验收结论：" + verdict,
        f'关联快照：{data["files"]} 个文件，SHA-256 为 {data["snapshot"]}',
        "Git 起点：" + gates[-1]["git"],
        "| 关卡 | 开始时间 | 耗时毫秒 | 退出码 | 通过/失败/跳过 | 执行 | 判定 |\n"
        "|---|---|---|---|---|---|---|\n" + "\n".join(rows),
        "这份结果只说明本地命令的执行情况。请复核用例覆盖，原始输出与参数未保存。",
        MARK, "```json\n" + canonical(data) + "\n```",
    ]
    return "\n\n".join(body) + "\n", verdict


def receipt(root, path, row, trace, known, expected, partial=False):
    if not path.startswith("ai/sessions/") or not path.endswith(".md"):
        raise ValueError("需引用 ai/sessions/ 内的执行记录")
    body = read(root, path)
    try:
        data = json.loads(body.split(MARK + "\n\n```json\n", 1)[1].split("\n```", 1)[0],
                          object_pairs_hook=pairs)
        runs = data["runs"]
        if not isinstance(data.get("task"), str) or not TASK.fullmatch(data["task"]):
            raise ValueError
        if not isinstance(data["required"], list) or not isinstance(data["extra"], list):
            raise ValueError
        keys = [r["gate"] for r in runs]
        if not keys or len(keys) != len(set(keys)) or not all(GATE.fullmatch(x) for x in keys):
            raise ValueError
        for r in runs:
            if not (type(r["exit"]) is int and type(r["ms"]) is int and r["ms"] >= 0
                    and re.fullmatch(r"[0-9T:+.-]{19,35}", r["time"])
                    and re.fullmatch(r"不可用|[a-f0-9]{40}(?:[a-f0-9]{24})?", r["git"])
                    and success(r)):
                raise ValueError
        text, verdict = render(data)
        if text != body:
            raise ValueError
    except (IndexError, KeyError, TypeError, AttributeError, ValueError):
        raise ValueError("执行记录不完整、被改动或含失败结果") from None
    if data.get("task") != row[0] or data["qa"] != row[6]:
        raise ValueError("任务或验收编号与记录不符")
    if data["required"] != expected:
        raise ValueError("验收关卡配置已变化，请重新验证")
    if verdict != "通过" and not partial:
        raise ValueError("必需关卡未全部通过")
    snap, n = snapshot(root, row, trace, known, data["extra"])
    if data["snapshot"] != snap or data["files"] != n:
        raise ValueError("验收快照已过期，请复跑 verify 并刷新证据")
    return data


def audit_quality(root, rows, tr, known, errors, warnings):
    """完成态要有真实关联。旧人工记录默认可用；已生成的执行记录总要检查。"""
    p = policy(root)
    task_ids = {r[0] for r in rows}
    for task in (set(p.get("tasks", {})) | set(p.get("technical", []))) - task_ids:
        warnings.append(POLICY + " 指向未登记任务 " + task)
    before = {r[0]: r for r in table(read(root, BOARD), HEAD)}
    changing = any(before.get(r[0]) != r for r in rows)
    for row in rows:
        task, state, evidence = row[0], row[4], row[7]
        if state == "已取消":
            continue
        links = [r for r in tr if r[2] == task]
        if not links and task not in ("T-001", "T-002", "T-003"):
            if task not in p.get("technical", []):
                suffix = task[2:]
                business = any(k + suffix in known for k in ("F-", "R-")) or "见追踪矩阵" in row[8]
                dest = errors if business and state in ("待验收", "已完成") else warnings
                dest.append(task + " 缺追踪矩阵行；若确属技术任务可在 ai/quality.json 的 technical 中声明")
        if state != "已完成":
            continue
        for link in links:
            impl = split(link[7])
            if impl and all(x in known.values() or x in split(link[3]) or
                            x.startswith(("ai/", "templates/")) or x in
                            ("README.md", "AGENTS.md", "CLAUDE.md", "project.yaml")
                            for x in impl):
                errors.append(task + " 的实现仅引用设计、协作文件或原型，请补真实交付路径")
            for x in impl:
                f = safe(root, x)
                if f.is_file() and not f.stat().st_size:
                    errors.append(task + " 的实现引用空文件 " + x)
        expected = required(p, task, links)
        if not evidence.startswith("ai/sessions/") or not safe(root, evidence).is_file():
            continue  # 缺失证据已由 check_board 检出。
        body = read(root, evidence)
        if not expected and MARK not in body and "-verify-" not in evidence:
            continue
        try:
            receipt(root, evidence, row, links, known, expected)
        except (ValueError, OSError) as e:
            # 多项旧证据同时过期时允许逐一更新；完整审计仍会返回失败。
            dest = warnings if changing and before.get(task) == row else errors
            dest.append(f"{task} 验收不通过，要求 {','.join(expected) or '执行记录'}：{e}")


def git_head(root):
    try:
        result = subprocess.run(["git", "rev-parse", "--verify", "HEAD"], cwd=root,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=5)
        value = result.stdout.decode("ascii", "ignore").strip()
        if result.returncode == 0 and re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", value):
            return value
    except (OSError, subprocess.TimeoutExpired):
        pass
    return "不可用"


def execute(root, gate, command, timeout):
    """只接收当前调用者显式传入的参数。原始输出仅暂存有限尾部，不写日志。"""
    tail = bytearray()
    result = {"gate": gate, "git": git_head(root), "time": TODAY(), "exit": -1,
              "counts": None, "status": "启动失败"}
    start = time.monotonic()
    try:
        child = subprocess.Popen(command, cwd=root, shell=False, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 start_new_session=os.name == "posix")
    except (OSError, ValueError):
        result["ms"] = int((time.monotonic() - start) * 1000)
        return result

    def collect():
        with child.stdout as stream:
            for chunk in iter(lambda: stream.read1(16384), b""):
                tail.extend(chunk)
                del tail[:-131072]

    reader = threading.Thread(target=collect, daemon=True)
    reader.start()
    try:
        result["exit"] = child.wait(timeout=timeout)
        result["status"] = "正常"
    except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
        if os.name == "posix":
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        else:
            child.kill()
        result["exit"] = child.wait()
        result["status"] = "超时" if isinstance(exc, subprocess.TimeoutExpired) else "中断"
    reader.join(timeout=1)
    if reader.is_alive():
        result["status"] = "输出未关闭"
    else:
        result["counts"] = counts(tail.decode("utf-8", "replace"))
    result["ms"] = int((time.monotonic() - start) * 1000)
    return result


def context(root, task):
    load(root)
    tasks = [r for r in table(read(root, BOARD), HEAD) if r[0] == task]
    if len(tasks) != 1 or tasks[0][4] == "已取消":
        raise ValueError("任务不存在、已取消或编号重复")
    if not split(tasks[0][6]) or not all(re.fullmatch(r"QA-[0-9]{3,}", key)
                                        for key in split(tasks[0][6])):
        raise ValueError("看板任务需要有效验收编号")
    trace = [r for r in table(read(root, TRACE), COLUMNS) if r[2] == task]
    if any(not split(r[7]) for r in trace):
        raise ValueError("先在追踪矩阵填写实现文件")
    known = {k: f for k, _, f in table(read(root, REGISTER), REG)}
    return tasks[0], trace, known, required(policy(root), task, trace)


def main():
    p = cli(__doc__)
    p.allow_abbrev = False
    p.add_argument("--task", required=True, help="已登记任务号")
    p.add_argument("--gate", default="test", help="关卡名，默认 test 要求可识别测试数")
    p.add_argument("--timeout", type=int, default=120, help="1 到 86400 秒，默认 120")
    p.add_argument("--files", help="快照额外包含的文件，根目录相对路径，英文逗号分隔")
    p.add_argument("--with", dest="previous", help="承接同任务、同快照的上一次记录路径")
    p.add_argument("--run", "--apply", action="store_true", help="执行 -- 后明确授权的命令并保存记录")
    argv = sys.argv[1:]
    end = argv.index("--") if "--" in argv else len(argv)
    args = p.parse_args(argv[:end])
    command = argv[end + 1:]
    if not TASK.fullmatch(args.task) or not GATE.fullmatch(args.gate):
        raise ValueError("任务号如 T-004，关卡需小写英文字母开头，仅允许小写字母、数字、下划线和连字符，最长40位")
    if not 1 <= args.timeout <= 86400:
        raise ValueError("超时秒数应为 1 到 86400")
    if not command or not command[0]:
        raise ValueError("请用独立的 -- 分隔关卡参数与用户授权的验证命令")
    root = args.root.resolve()
    ensure_workspace(root)
    if args.run:
        from product import guard
        guard(root, args.task)
    row, trace, known, expected = context(root, args.task)
    extra = sorted(set(split(args.files))) if args.files else []
    runs = []
    if args.previous:
        record = receipt(root, args.previous, row, trace, known, expected, partial=True)
        if args.files is not None and extra != record["extra"]:
            raise ValueError("请保持附加文件列表一致")
        extra, runs = record["extra"], record["runs"]
        if args.gate in {r["gate"] for r in runs}:
            raise ValueError("关卡已执行，请去掉 --with 或承接此前的记录")
    snap, n = snapshot(root, row, trace, known, extra)
    print(f'{args.task} · {args.gate} · 超时 {args.timeout} 秒 · 快照 {n} 个文件 · '
          f'必需关卡 {", ".join(expected) or "未强制"}')
    if not args.run:
        print("仅预览，不运行命令、不写证据。请检查命令，在 -- 前显式添加 --run 执行。")
        return
    result = execute(project_dir(root), args.gate, command, args.timeout)
    try:
        new_row, new_trace, new_known, new_expected = context(root, args.task)
        if (new_expected != expected or
                snapshot(root, new_row, new_trace, new_known, extra) != (snap, n)):
            result["status"] = "快照变化"
    except (OSError, KeyError, ValueError):
        result["status"] = "重新读取失败"
    runs.append(result)
    data = {"task": args.task, "qa": row[6], "snapshot": snap, "files": n,
            "required": expected, "extra": extra, "runs": runs}
    body, verdict = render(data)
    # 保持旧版 16 位十六进制文件名。中间的字母隔开长数字，避免误触隐私过滤。
    code = uuid.uuid4().hex
    name = f"ai/sessions/{args.task}-verify-{code[:8]}a{code[-7:]}.md"
    commit_files(root, {name: body}, {name: None})
    print(f'记录路径：{name}')
    print(f'执行：{result["status"]}，退出码 {result["exit"]}，通过/失败/跳过 '
          f'{result["counts"] or "未识别"}，验收结论：{verdict}')
    if verdict == "未执行":
        print("本关通过，仍缺其他关卡。用 --with 承接此记录，暂不能完成任务。")
    elif verdict == "失败":
        print("关卡失败。请在本地排查命令、摘要和输入文件，失败记录不能用于完成或合并。")
        return 1
    else:
        print("可用 --evidence 引用此记录。尚未更新看板，请先复核实际覆盖范围。")


if __name__ == "__main__":
    entry(main)
