"""只读查看需求到交付的关联，或从编号、业务符号、文件和本地变更反查影响。"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True
import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
from collections import defaultdict, deque
from pathlib import Path

from kit import (ROOT, BOARD, HEAD, REGISTER, REG, TRACE, COLUMNS, STATES,
                 dump, invalid_pass, linklike, pairs, safe, split, table, workspace)
from doctor import executable
from quality import MARK, policy, project_dir, receipt, required

EXT = "ai/trace.json"
FIELDS = {"frontend": "前端", "backend": "后端", "tests": "测试", "endpoints": "接口路径",
          "tables": "表名", "integration": "联调", "delivery": "交付"}
FILES = ("原型", "实现", "前端", "后端", "测试", "联调", "交付", "证据关联文件", "文档")
SHARED = ("需求", "功能", "原型", "接口", "数据", "实现", "前端", "后端",
          "接口路径", "表名", "验收", "测试")
ID = re.compile(r"(?:T|R|F|API|DB|QA)-[0-9]{3,}")
ENDPOINT = re.compile(r"(?:(?:GET|PUT|POST|PATCH|DELETE|HEAD|OPTIONS) )?/[a-zA-Z0-9_./{}:-]+")
DB = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)?")
HIDE = re.compile(r"(?i)(?:^|/)(?:\.env(?!\.example$)[^/]*|\.ssh|\.aws|\.npmrc|\.netrc|\.pypirc|"
                  r"id_[^/]+|(?:credentials?|secrets?|passwords?|tokens?|private[._-]?key)[./_-]?.*)"
                  r"(?:/|$)|\.(?:pem|key|pfx|p12|jks|kdbx|keystore)$|[<>\x00-\x1f\u202a-\u202e]")
PRIVATE = re.compile(r"(?i)(?:@|://|[=?#]|(?:^|[.\W_])(?:gh[pousr]|github_pat|glpat|sk|xox[baprs])[-_]|"
                     r"(?:password|passwd|token|secret|credentials?|api[._-]?key|access[._-]?key)|"
                     r"[a-zA-Z0-9]{32,}|[0-9]{12,})")
TEST = re.compile(r"(?i)(?:^|/)(?:tests?|__tests__|specs?|test_[^/]+)(?:/|$)|"
                  r"(?:[_.-](?:spec|test)|test(?:s|case)?)\.[a-z0-9]+$")
BAD = (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError)


def unique(values):
    return list(dict.fromkeys(values))


def plain(value):
    return (isinstance(value, str) and bool(value) and value == value.strip()
            and len(value) <= 240 and not PRIVATE.search(value) and not HIDE.search(value)
            and value.isprintable() and "\ufffd" not in value)


def endpoint(value):
    if not isinstance(value, str) or not ENDPOINT.fullmatch(value):
        return False
    resource = value.split(" ")[-1].lstrip("/")
    return plain(resource) and ".." not in value and "//" not in value


def local_file(root, name):
    if not plain(name):
        raise ValueError
    return safe(root, name)


def text(root, name):
    return read_single(local_file(root, name))


def read_single(path):
    if not path.is_file() or path.stat().st_nlink != 1 or path.stat().st_size > 4 * 1024 * 1024:
        raise ValueError
    return path.read_text(encoding="utf-8-sig")


def path_root(folder):
    current = Path(os.path.abspath(folder))
    if any(linklike(x) for x in [*reversed(current.parents), current]):
        raise ValueError
    return workspace(current)


def git_changes(project, base, report, *, internal=False):
    """不用工作树 diff/status，避免触发项目的 clean 过滤器。按 Git 对象原始字节保守比较。"""
    result = defaultdict(set)
    warnings, errors = report["提醒"], report["错误"]
    git = executable("git", project)
    if not git or linklike(project / ".git") or not (project / ".git").exists():
        errors.append("无法使用本地 Git 仓库。请在业务根检查 Git，或改用 impact 编号或相对路径。")
        return result
    env = {k: v for k, v in os.environ.items() if k.upper() in
           ("PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "TMP", "TEMP")}
    env.update(LC_ALL="C", GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0",
               GIT_ALLOW_PROTOCOL="", GIT_NO_LAZY_FETCH="1", GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_NO_REPLACE_OBJECTS="1")
    opts = ["-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false",
            "-c", "core.hooksPath=" + os.devnull, "-c", "credential.helper="]

    def call(*args, optional=False):
        r = subprocess.run([git, *opts, *args], cwd=project, env=env, timeout=20,
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        if r.returncode:
            if optional:
                return b""
            raise ValueError
        return r.stdout

    def records(*args):
        return [s.decode("utf-8", "replace") for s in call(*args).split(b"\0") if s]

    def tree(rev):
        values = {}
        for line in records("ls-tree", "-rz", "--full-tree", rev):
            meta, name = line.split("\t", 1)
            mode, _, sha = meta.split()
            values[name] = (mode, sha)
        return values

    def delta(left, right, label):
        for name in set(left) | set(right):
            if left.get(name) != right.get(name):
                result[name].add(label)

    try:
        if Path(os.fsdecode(call("rev-parse", "--show-toplevel").rstrip(b"\r\n"))).resolve() != project:
            raise ValueError
        head = call("rev-parse", "--verify", "HEAD^{commit}", optional=True).strip()
        current = tree("HEAD") if head else {}
        if not head:
            warnings.append("尚无可核对的 HEAD，暂按空基线比较索引。请确认是否为新仓库。")
        if base is not None:
            if not head or not re.fullmatch(r"(?:[A-Fa-f0-9]{7,64}|HEAD(?:~[0-9]{1,6})?)", base):
                raise ValueError
            resolved = call("rev-parse", "--verify", base + "^{commit}").decode("ascii").strip()
            if (not re.fullmatch("[0-9a-f]{40}(?:[0-9a-f]{24})?", resolved)
                    or not (base.startswith("HEAD") or resolved.startswith(base.lower()))):
                raise ValueError
            delta(tree(resolved), current, "基线至 HEAD")
        index = {}
        for line in records("ls-files", "--stage", "-t", "-z"):
            meta, name = line.split("\t", 1)
            flag, mode, sha, stage = meta.split()
            index[name] = (mode, sha)
            if stage != "0":
                result[name].add("冲突")
                continue
            if flag == "S" or mode not in ("100644", "100755"):
                warnings.append("稀疏检出、子模块或链接的工作区内容未检查。")
                continue
            try:
                file = safe(project, name) if internal else local_file(project, name)
                if not file.exists():
                    result[name].add("工作区删除")
                    continue
                if internal and HIDE.search(name):
                    raise ValueError
                info = file.stat()
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 64 * 1024 * 1024:
                    raise ValueError
                h = hashlib.new("sha1" if len(sha) == 40 else "sha256", usedforsecurity=False)
                h.update(f"blob {info.st_size}\0".encode("ascii"))
                with file.open("rb") as f:
                    for chunk in iter(lambda: f.read(262144), b""):
                        h.update(chunk)
                executable_changed = os.name == "posix" and bool(info.st_mode & 0o100) != (mode == "100755")
                if h.hexdigest() != sha or executable_changed:
                    result[name].add("工作区修改")
            except BAD:
                warnings.append("部分跟踪文件涉及敏感路径、链接、超限或读取失败，工作区结果可能不完整。")
        delta(current, index, "暂存区")
        for name in records("ls-files", "--others", "--exclude-standard", "-z"):
            result[name].add("未跟踪")
    except (*BAD, subprocess.TimeoutExpired):
        errors.append("本地 Git 变更无法完整读取，请检查仓库、权限和基线提交。未尝试联网获取历史。")
    if internal:
        if errors or any("HEAD" not in x for x in warnings) or any("\ufffd" in name for name in result):
            raise ValueError("Git 变更清单无法完整核对")
        return result
    clean = {}
    for name in sorted(result):
        try:
            local_file(project, name)
            clean[name] = sorted(result[name])
        except BAD:
            warnings.append("已隐藏敏感、不可移植或链接路径，不能据此断定没有其他变更。")
    return clean


def get_changes(root, base=None):
    """内部范围检查专用，路径未经脱敏，禁止直接输出或拼装命令。"""
    try:
        report = {"提醒": [], "错误": []}
        changes = git_changes(project_dir(path_root(root)), base, report, internal=True)
        if report["错误"]:
            raise ValueError
        return sorted(changes)
    except BAD:
        raise ValueError("找不到可核对的本地仓库或变更清单不完整") from None


def extension(root, raw=None):
    """与项目检查共用相同规则，支持未写回的预演内容。"""
    if raw is None:
        if not safe(root, EXT).exists():
            return {}
        raw = text(root, EXT)
    if not isinstance(raw, str) or len(raw.encode("utf-8")) > 4 * 1024 * 1024:
        raise ValueError
    data = json.loads(raw, object_pairs_hook=pairs)
    if not isinstance(data, dict):
        raise ValueError
    for task, row in data.items():
        if not re.fullmatch(r"T-[0-9]{3,}", task) or not isinstance(row, dict) or set(row) - FIELDS.keys():
            raise ValueError
        for key, values in row.items():
            if not isinstance(values, list) or any(not isinstance(x, str) for x in values):
                raise ValueError
            if len(set(values)) != len(values):
                raise ValueError
            for value in values:
                if key == "endpoints":
                    if not endpoint(value):
                        raise ValueError
                elif key == "tables":
                    if not plain(value) or not DB.fullmatch(value):
                        raise ValueError
                else:
                    local_file(project_dir(root), value)
    return data


def new_node(task, state):
    return {"任务": task, "状态": state, "证据": "", "验收记录": "未关联",
            "文档映射": {}, "功能明细": [],
            **{k: [] for k in (*SHARED, *FILES, "依赖", "下游", "缺口", "依据", "必需关卡")}}


def collect(root, report):
    """按任务聚合，用功能明细保留一项任务多功能时的行级边界。"""
    project = project_dir(root)
    prefix = ".ai-kit/" if root != project else ""
    warnings, errors = report["提醒"], report["错误"]

    def rows(name, head):
        try:
            return table(text(root, name), head)
        except BAD:
            errors.append(name + " 无法读取。检查文件、UTF-8 编码、表头、列数及 DATA 和 END 标记。")
            return []

    board, reg, trace = rows(BOARD, HEAD), rows(REGISTER, REG), rows(TRACE, COLUMNS)
    report["概览"]["追踪行"] = len(trace)
    if not board:
        errors.append("没有可用的看板任务，无法完整分析。")
    try:
        ext = extension(root)
    except BAD:
        errors.append(EXT + " 结构、字段或路径无效，已忽略附加映射。")
        ext = {}
    try:
        if safe(root, "ai/quality.json").exists():
            text(root, "ai/quality.json")
        rules = policy(root)
    except BAD:
        errors.append("ai/quality.json 无法解析，未能确认必需关卡。")
        rules = {}
    optional = {}
    try:
        raw = text(root, "project.yaml").strip()
        if raw.startswith("{"):
            optional = json.loads(raw, object_pairs_hook=pairs)["development"]
            if not isinstance(optional, dict):
                raise ValueError
        else:
            warnings.append("缩进式配置的强制原型和接口规则请用 check-project 核对。")
    except BAD:
        optional = {}
        warnings.append("未能读取项目开发开关，必填规则请用 check-project 核对。")
    nodes, known, doc_keys, drafts = {}, {}, defaultdict(list), set()
    for key, _, filename in reg:
        if not ID.fullmatch(key) or key.startswith("T-") or key in known:
            errors.append("登记簿含无效或重复编号。")
            continue
        try:
            local_file(root, filename)
            if not filename.endswith(".md"):
                raise ValueError
            known[key] = filename
            doc_keys[filename].append(key)
        except BAD:
            errors.append(key + " 文档路径无法安全读取。")
    for file, keys in doc_keys.items():
        try:
            body = text(root, file)
            titles = set(re.findall(r"^#{1,6}\s+((?:QA|R|F|API|DB)-[0-9]{3,})(?:\s|$)", body, re.M))
            for key in keys:
                if key not in titles:
                    report["缺口"].append(key + " 文档缺少同编号标题")
                if "〈" in body and "〉" in body:
                    drafts.add(key)
        except BAD:
            report["缺口"].append(prefix + file + " 文档缺失或不可读")

    def files(node, field, values, *, business=False):
        for value in values:
            try:
                name = value if business else prefix + value
                f = local_file(project, name)
                node[field].append(name)
                if not f.is_file():
                    node["缺口"].append(field + "路径缺失 " + name)
                elif not f.stat().st_size:
                    node["缺口"].append(field + "文件为空 " + name)
            except BAD:
                node["缺口"].append(field + "含链接、不可移植或敏感路径，已跳过")

    def ids(node, field, col, kind):
        values = []
        for key in split(col):
            if not ID.fullmatch(key) or not key.startswith(kind + "-"):
                node["缺口"].append(field + "编号格式不符")
                continue
            values.append(key)
            if kind != "T":
                if key not in known:
                    node["缺口"].append(key + " 未登记")
                else:
                    files(node, "文档", [known[key]])
                    node["文档映射"][key] = prefix + known[key]
                    if key in drafts:
                        node["缺口"].append(key + " 所在文档含占位符")
        node[field].extend(values)
        return values

    for task, _, _, deps, state, _, qa, _, _ in board:
        if not re.fullmatch(r"T-[0-9]{3,}", task) or task in nodes:
            errors.append("看板任务编号无效或重复。")
            continue
        node = nodes[task] = new_node(task, state if state in STATES else "未知")
        if state not in STATES:
            errors.append(task + " 任务状态无效。")
        ids(node, "依赖", deps, "T")
        if not ids(node, "验收", qa, "QA") and state != "已取消":
            node["缺口"].append("缺看板验收号")
    for task in sorted(ext.keys() - nodes.keys()):
        warnings.append(EXT + " 指向未登记任务 " + task)
    by_task = defaultdict(list)
    for row in trace:
        task = row[2]
        if task not in nodes:
            errors.append("追踪矩阵引用了看板未登记的任务。")
            continue
        node = nodes[task]
        detail = {}
        for i, field, kind in ((0, "需求", "R"), (1, "功能", "F"), (4, "接口", "API"),
                               (5, "数据", "DB"), (6, "验收", "QA")):
            detail[field] = ids(node, field, row[i], kind)
            if not detail[field] and i in (0, 1, 6):
                node["缺口"].append("追踪行缺" + field)
        if len(detail["功能"]) != 1 or any(x[1] == row[1] for x in by_task[task]):
            node["缺口"].append("请核对功能号数量及重复追踪行")
        by_task[task].append(row)
        for field, i in (("原型", 3), ("实现", 7)):
            before = len(node[field])
            files(node, field, split(row[i]))
            detail[field] = node[field][before:]
        if not detail["实现"]:
            node["缺口"].append("矩阵缺实现路径 " + ",".join(detail["功能"]))
        for option, field in (("prototype_required", "原型"), ("api_document_required", "接口")):
            if optional.get(option) and not detail[field] and not re.search("豁免：\\S+", row[8]):
                node["缺口"].append("项目要求" + field + "，缺少关联或豁免")
        node["功能明细"].append(detail)

    for row in board:
        task = row[0]
        if task not in nodes:
            continue
        node, links = nodes[task], by_task[task]
        for dep in node["依赖"]:
            if dep in nodes:
                nodes[dep]["下游"].append(task)
            else:
                node["缺口"].append("依赖未登记 " + dep)
        if not links and task not in ("T-001", "T-002", "T-003") and task not in rules.get("technical", []):
            node["缺口"].append("未见追踪行，确认是否为独立技术任务")
        if set(node["验收"]) - set(split(row[6])):
            node["缺口"].append("矩阵验收超出看板范围")
        for key, values in ext.get(task, {}).items():
            field = FIELDS[key]
            if field in FILES:
                files(node, field, values, business=True)
            else:
                node[field].extend(values)
        for field, numbered in (("接口路径", "接口"), ("表名", "数据")):
            if node[field] and not node[numbered]:
                node["缺口"].append(field + "已登记，请核对矩阵中的" + numbered + "编号")
        expected = required(rules, task, links)
        node["必需关卡"] = [k for k in expected if plain(k)]
        if split(row[7]):
            try:
                ev = row[7]
                if not ev.startswith("ai/sessions/") or not ev.endswith(".md"):
                    raise ValueError
                masked = not plain(ev)
                if masked:
                    if not re.fullmatch(rf"ai/sessions/{re.escape(task)}-verify-[a-f0-9]{{16}}\.md", ev):
                        raise ValueError
                    # 旧记录的随机编号偶尔连续出现 12 位数字。只接受本任务的完整机器记录，
                    # 验证成功才读关联项，不在输出、路径索引或面板中披露原编号。
                    evidence = read_single(safe(root, ev))
                    verified = receipt(root, ev, row, links, known, expected)
                    node["证据"] = "〔验收文件名已隐藏〕"
                else:
                    evidence = text(root, ev)
                    node["证据"] = prefix + ev
                if MARK in evidence or "-verify-" in ev:
                    if masked:
                        info = verified
                    else:
                        encoded = evidence.split(MARK + "\n\n```json\n", 1)[1].split("\n```", 1)[0]
                        info = json.loads(encoded, object_pairs_hook=pairs)
                    if info["task"] != task or not isinstance(info["extra"], list):
                        raise ValueError
                    extra = info["extra"]
                    for path in extra:
                        local_file(project, path)
                    files(node, "证据关联文件", extra, business=True)
                    # 不把不在快照内的联调或交付缺口误报为证据过期。
                    scope = [prefix + path for link in links for i in (3, 7) for path in split(link[i])]
                    for name in [*scope, *extra, *node["文档"]]:
                        checked = local_file(project, name)
                        if (not checked.is_file() or checked.stat().st_nlink != 1 or
                                checked.stat().st_size > 64 * 1024 * 1024):
                            raise ValueError
                    if not masked:
                        receipt(root, ev, row, links, known, expected)
                    node["验收记录"] = "执行记录与关联快照一致"
                else:
                    if not re.search(r"(?<![\w-])" + task + r"(?![\w-])", evidence):
                        raise ValueError
                    for value in re.findall(r"^涉及文件：(.+)$", evidence, re.M):
                        files(node, "证据关联文件", split(value),
                              business=bool(re.search(r"^文件基准：业务根$", evidence, re.M)))
                    node["验收记录"] = "人工记录，需复核"
                    method = re.search(r"^验证方式：(.+)$", evidence, re.M)
                    outcome = re.search(r"^实际结果：(.+)$", evidence, re.M)
                    labels = set(re.findall(r"(?<![\w-])QA-[0-9]{3,}(?![\w-])", evidence))
                    if (expected or not method or not outcome or invalid_pass(method[1], outcome[1])
                            or set(node["验收"]) - labels
                            or re.findall(r"^验收结论：(.+)$", evidence, re.M) != ["通过"]):
                        node["缺口"].append("人工记录缺验收信息、未通过或缺必需执行关卡")
            except BAD:
                node["验收记录"] = "不可复用"
                node["缺口"].append("证据缺失、不完整或快照过期，需重新核验")
        if node["状态"] == "已完成" and not node["证据"]:
            node["缺口"].append("缺完成证据")
        for path in node["证据关联文件"] + node["实现"]:
            if TEST.search(path):
                node["测试"].append(path)
        if links and not node["测试"]:
            node["缺口"].append("未关联自动化测试路径，核对人工验收范围")
        if task in ext and links:
            for field in ("联调", "交付"):
                if not node[field]:
                    node["缺口"].append("未关联" + field + "记录，确认是否适用")
    for node in nodes.values():
        for field, value in node.items():
            if isinstance(value, list) and field != "功能明细":
                node[field] = unique(value)
    return nodes, known


def analyze(root, mode, targets, changed, base, report):
    nodes, known = collect(root, report)
    project = project_dir(root)
    lookup, shared, names = defaultdict(set), defaultdict(set), defaultdict(set)
    files, used = set(), set()
    for task, node in nodes.items():
        lookup[task].add(task)
        for field in unique([*SHARED, *FILES]):
            for value in node[field]:
                lookup[value].add(task)
                if field in SHARED:
                    shared[value].add(task)
                if field in FILES:
                    files.add(value)
                if field == "接口路径":
                    lookup[value.split(" ")[-1]].add(task)
        if node["证据"] and node["证据"].endswith(".md"):
            files.add(node["证据"])
            lookup[node["证据"]].add(task)
        used.update(node["文档映射"])
    for value in files:
        names[value.split("/")[-1]].add(value)
    for key in sorted(known.keys() - used):
        report["缺口"].append(key + " 已登记但未关联任务")
    if not report["概览"]["追踪行"]:
        report["提醒"].append("业务追踪矩阵为空，仅能核对看板和已登记的附加关系。")

    # 存在坏依赖时仍能展示其他证据，但不能将传播结果解释为完整范围。
    incoming = {key: set(node["依赖"]) & nodes.keys() for key, node in nodes.items()}
    ready = deque(k for k, deps in incoming.items() if not deps)
    while ready:
        key = ready.popleft()
        for child in nodes[key]["下游"]:
            incoming[child].discard(key)
            if not incoming[child]:
                ready.append(child)
    if any(incoming.values()):
        report["错误"].append("发现循环依赖，连带关系需人工复核。")

    if mode == "impact" and (changed or base is not None or not targets):
        report["变更"] = git_changes(project, base, report)
    direct, indirect = set(), set()

    def match(raw, *, git=False):
        if not isinstance(raw, str):
            report["错误"].append("查询项应为字符串。")
            return
        value = raw.removeprefix("./")
        if not git and not ID.fullmatch(value) and not endpoint(value):
            try:
                local_file(project, value)
            except BAD:
                report["错误"].append("查询项不是可展示的相对路径、编号或接口，已隐藏。")
                return
        if not git and value not in lookup:
            if root != project and ".ai-kit/" + value in files:
                value = ".ai-kit/" + value
            elif len(names.get(value, ())) == 1:
                value = next(iter(names[value]))
            elif names.get(value):
                report["提醒"].append("存在同名文件，请使用完整的业务根相对路径。")
        matches = lookup.get(value)
        if not matches:
            # 不显示未知的绝对路径，即便字符串形式符合 HTTP 路径。
            shown = "未登记接口路径" if value.startswith("/") else value
            report["未映射"].append(shown)
            return
        for key in matches:
            direct.add(key)
            nodes[key]["依据"].append(("变更 " if git else "命中 ") + value)

    if mode == "trace" and not targets:
        direct.update(nodes)
    else:
        for target in targets:
            match(target)
        for path in report["变更"]:
            match(path, git=True)

    if mode == "impact":
        # 共享关系只传播一跳；同一文件中并列撰写的不同文档号不自动建立连带关系。
        def add(task, reason):
            if task not in direct and nodes[task]["状态"] != "已取消":
                indirect.add(task)
                nodes[task]["依据"].append(reason)

        for task in sorted(direct):
            node = nodes[task]
            if node["状态"] == "已取消":
                continue
            for field in SHARED:
                for value in node[field]:
                    for other in shared[value] - direct:
                        add(other, f"与 {task} 共用{field} {value}")
        seen = set()
        todo = deque(sorted(direct | indirect))
        while todo:
            task = todo.popleft()
            if task in seen or nodes[task]["状态"] == "已取消":
                continue
            seen.add(task)
            for other in nodes[task]["下游"]:
                add(other, "依赖 " + task)
                if other not in seen:
                    todo.append(other)

    report["直接任务"], report["连带任务"] = sorted(direct), sorted(indirect)
    for key in report["直接任务"] + report["连带任务"]:
        node = nodes[key]
        node["范围"] = "直接" if key in direct else "连带"
        node["依据"] = sorted(set(node["依据"]))
        report["链路"].append(node)
        if node["状态"] == "已取消":
            report["提醒"].append(key + " 已取消，仅供历史核对，未继续传播。")
            continue
        report["缺口"].extend(key + " " + g for g in node["缺口"])
        if mode == "impact" or node["缺口"]:
            checks = ["复核 " + (", ".join(node["验收"]) or "缺失的验收号")]
            if node["接口"] or node["接口路径"]:
                checks.append("验证接口契约、鉴权和异常响应")
            if node["数据"] or node["表名"]:
                checks.append("核对数据兼容、迁移及回滚")
            if node["原型"] or node["前端"]:
                checks.append("对照原型回归页面交互")
            if node["测试"]:
                checks.append("复跑 " + ", ".join(node["测试"]))
            if node["必需关卡"]:
                checks.append("核对关卡 " + ", ".join(node["必需关卡"]))
            if node["联调"] or node["交付"]:
                checks.append("核实联调结果和交付记录对应的版本")
            report["建议补验"].append(key + " " + "，".join(checks))
    if report["未映射"]:
        report["提醒"].append("有查询项或变更文件未映射。手工核查共享配置、被删除的关系及新增文件，不能据此排除影响。")
    report["概览"]["任务数"] = len(nodes)


def build_report(root, mode="trace", targets=(), *, changed=False, base=None):
    """面板和命令行共用的只读入口。返回值不含原始日志、命令、标题、凭据或绝对路径。"""
    report = {"模式": "impact" if mode == "impact" else "trace",
              "概览": {"任务数": 0, "追踪行": 0}, "变更": {},
              **{k: [] for k in ("链路", "直接任务", "连带任务", "缺口", "建议补验", "未映射", "提醒", "错误")}}
    try:
        targets = [targets] if isinstance(targets, str) else list(targets)
        if mode not in ("trace", "impact") or (mode == "trace" and (changed or base is not None)):
            report["错误"].append("仅 impact 接受 --changed 或 --base。")
        else:
            analyze(path_root(root), mode, targets, changed, base, report)
    except BAD:
        report["错误"].append("检查协作根、文件权限和表格结构，排除链接路径、重复工作区或无效输入。")
    for field in ("提醒", "错误", "缺口", "未映射"):
        report[field] = unique(report[field])
    for field in ("直接任务", "连带任务", "缺口", "未映射"):
        report["概览"][field + "数"] = len(report[field])
    report["概览"]["变更文件数"] = len(report["变更"])
    return report


def render(report):
    lines = ["全链路追踪" if report["模式"] == "trace" else "变更影响分析",
             "  ".join(f"{k} {v}" for k, v in report["概览"].items())]
    for file, labels in report["变更"].items():
        lines.append("变更 " + file + "（" + "、".join(labels) + "）")
    for node in report["链路"]:
        lines.append(f'\n{node["范围"]}任务 {node["任务"]} · {node["状态"]}')
        for field in ("依据", "需求", "功能", "原型", "接口", "接口路径", "数据", "表名", "实现",
                      "前端", "后端", "联调", "验收", "测试", "证据关联文件", "交付", "依赖", "下游"):
            if node[field]:
                lines.append("  " + field + "  " + "、".join(node[field]))
        for key, path in node["文档映射"].items():
            lines.append("  " + key + "  " + path)
        lines.append("  验收记录  " + node["验收记录"] + " " + node["证据"])
    for field in ("缺口", "未映射", "建议补验", "提醒", "错误"):
        lines.extend(field + "  " + item for item in report[field])
    lines.append("仅分析已登记的关系。连带任务需复核，未运行项目测试或更新任务。")
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("mode", choices=("trace", "impact"), help="trace 查询链路，impact 分析变更")
    p.add_argument("targets", nargs="*", help="编号、文件、接口或表名，可指定多项")
    p.add_argument("--root", type=Path, default=ROOT, help="业务根或协作根")
    p.add_argument("--id", "--task", "--file", "--endpoint", "--table", dest="other",
                   action="append", default=[], help="附加查询项，可重复")
    p.add_argument("--changed", action="store_true", help="impact 同时检查工作区、索引和未跟踪文件")
    p.add_argument("--base", help="impact 另含本地提交至 HEAD 差异，可填 7 至 64 位提交号或 HEAD~1")
    p.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    p.add_argument("--strict", action="store_true", help="存在缺口、未映射项或提醒也返回非零")
    a = p.parse_intermixed_args()
    report = build_report(a.root, a.mode, a.targets + a.other, changed=a.changed, base=a.base)
    print(dump(report) if a.json else render(report))
    return int(bool(report["错误"] or a.strict and any(report[k] for k in ("缺口", "未映射", "提醒"))))


if __name__ == "__main__":
    sys.exit(main())
