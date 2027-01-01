"""并行分工的端到端测试。只在独立临时目录内创建仓库、提交与 Git 工作树。"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
GIT = shutil.which("git")
TEAM = "ai/team.json"
BOARD = "ai/TASK_BOARD.md"
FOCUS = "ai/CURRENT_STATUS.md"
HANDOFF = "ai/HANDOFF.md"
CONTRACT = "docs/10-testing/启动验收.md"


@unittest.skipUnless((ROOT / "scripts/distribution.json").exists(), "从母版运行")
class TeamTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="team-kit-")
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name).resolve()
        self.root = self.temp / "项目 副本"
        self.env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
        self.env.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", GIT_CONFIG_NOSYSTEM="1",
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0")
        for path in ("scripts", "ai", "docs", "standards", "templates"):
            shutil.copytree(ROOT / path, self.root / path,
                            ignore=shutil.ignore_patterns("__pycache__", "distribution.json"))
        for path in ("aikit.py", "AGENTS.md", "CLAUDE.md", "project.yaml"):
            shutil.copyfile(ROOT / path, self.root / path)
        self.write("src/widget/demo.py", "value = 1\n")
        self.write("server/main.py", "server = 2\n")
        # 技术任务与启动任务没有依赖，可同时开展。
        self.write(BOARD, self.read(BOARD).replace("<!-- END -->",
                   "| T-004 | P0 | 核查服务端 | - | 未开始 | - | QA-003 | - | 技术核查 |\n<!-- END -->"))
        self.write("ai/quality.json", '{"technical":["T-004"]}\n')

    def write(self, path, body):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(body.encode("utf-8"))

    def read(self, path):
        return (self.root / path).read_text(encoding="utf-8")

    def command(self, *args, ok=True):
        proc = subprocess.run([sys.executable, "-B", "aikit.py", *args], cwd=self.root,
                              capture_output=True, encoding="utf-8", env=self.env, timeout=60)
        output = proc.stdout + proc.stderr
        self.assertNotIn("Traceback (most recent call last)", output)
        self.assertEqual(proc.returncode == 0, ok, f"{args} {output}")
        return output

    def git(self, *args):
        proc = subprocess.run([GIT, "-c", "user.name=Local Test", "-c", "user.email=test@example.invalid",
                               "-c", "core.autocrlf=false", *args], cwd=self.root, env=self.env,
                              capture_output=True, encoding="utf-8", check=True, timeout=30)
        return proc.stdout.strip()

    def claim(self, task="T-001", scope="src/widget", owner="甲", *args, apply=True, ok=True):
        return self.command("team", "claim", task, "--owner", owner, "--scope", scope,
                            "--next", "确认所分配的文件", *args, *(["--apply"] if apply else []), ok=ok)

    def handoff(self, owner="甲", files="src/widget/demo.py", apply=True, ok=True):
        out = self.command("handoff", "--task", "T-001", "--owner", owner, "--isolated",
                           "--summary", "检查临时目录样例", "--files", files, "--base", "本地夹具",
                           "--check", "人工核对文件中的演练值", "--result", "与夹具初始值一致",
                           "--verdict", "通过", "--next", "交给集成人员复核",
                           *(["--apply"] if apply else []), ok=ok)
        if ok and apply:
            return re.search(r"^记录路径：(.+)$", out, re.M)[1]

    def snapshot(self):
        return {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def test_preview_claim_and_prerequisite(self):
        before = self.snapshot()
        self.claim(apply=False)
        self.assertIn("前置", self.claim("T-002", ok=False))
        self.assertEqual(before, self.snapshot())
        self.claim()
        data = json.loads(self.command("team", "list", "--json"))
        self.assertEqual(data["认领"]["T-001"]["scope"], ["src/widget"])
        self.assertIn("进行中 | 甲", self.read(BOARD))
        self.assertTrue(data["认领"]["T-001"]["active"])
        self.command("team", "check")
        before = self.snapshot()
        self.claim(ok=False)
        self.command("task", "T-001", "--state", "进行中", "--owner", "乙", "--next", "绕过转交", "--apply", ok=False)
        self.assertEqual(before, self.snapshot())

    def test_conflicts_and_unsafe_scope(self):
        self.claim("T-001", "src/widget,server/api", "甲", "--branch", "ai/reader", "--worktree", "worker")
        for path in ("src", "src/widget", "src/widget/sub", "SRC/WIDGET", "server/api/foo.py"):
            self.assertIn("修改路径", self.claim("T-004", path, "乙", ok=False))
        for option, value, message in (("--branch", "ai/reader", "分支"), ("--worktree", "worker", "工作树")):
            self.assertIn(message, self.claim("T-004", "server/tasks", "乙", option, value, ok=False))
        for path in ("ai", "ai/TASK_BOARD.md", "docs", "project.yaml", "AGENTS.md", ".env",
                     "src/*", "../else", ".git/config"):
            self.claim("T-004", path, "乙", ok=False)
        self.claim("T-004", "src/widget2,server/tasks", "乙")
        self.command("team", "check")

    def test_transfer_release_and_reclaim(self):
        self.claim()
        self.command("team", "release", "T-001", "--owner", "乙", "--note", "暂停", "--apply", ok=False)
        self.command("team", "transfer", "T-001", "--owner", "甲", "--to", "乙", "--note", "交接完毕", "--apply")
        self.assertIn("进行中 | 乙", self.read(BOARD))
        self.handoff(owner="甲", ok=False)
        self.command("team", "release", "T-001", "--owner", "乙", "--note", "已保留工作", "--apply")
        self.assertFalse(json.loads(self.read(TEAM))["T-001"]["active"])
        self.assertIn("进行中 | 乙", self.read(BOARD))
        self.claim(owner="丙")
        self.assertIn("进行中 | 丙", self.read(BOARD))

    def test_contract_renew_and_closure(self):
        self.claim("T-001", "src/widget", "甲", "--contract", "API-999", ok=False)
        self.claim("T-001", "src/widget", "甲", "--contract", "QA-001")
        record = self.handoff()
        self.command("task", "T-001", "--state", "待验收", "--next", "检查输出", "--apply")
        self.write(CONTRACT, self.read(CONTRACT) + "\n新增验收条款\n")
        self.assertIn("契约", self.command("team", "check", ok=False))
        close = ("task", "T-001", "--state", "已完成", "--evidence", record, "--next", "衔接下游", "--apply")
        self.assertIn("契约", self.command(*close, ok=False))
        self.command("team", "renew", "T-001", "--owner", "甲", "--note", "复核新条款后重测", "--apply")
        self.command("team", "check")
        self.command(*close)
        self.assertFalse(json.loads(self.read(TEAM))["T-001"]["active"])
        self.assertIn("已完成 | 甲", self.read(BOARD))
        self.claim("T-002", "src/widget", "乙")

    def test_cancel_and_block(self):
        self.claim()
        for state in ("阻塞", "已取消"):
            self.command("task", "T-001", "--state", state, "--next", "复核范围",
                         "--note", "本地演练调整", "--apply")
            self.assertEqual(json.loads(self.read(TEAM))["T-001"]["active"], state == "阻塞")

    def test_isolated_handoff(self):
        self.claim()
        self.claim("T-004", "server", "乙")
        before = self.snapshot()
        self.handoff(apply=False)
        self.handoff(owner="乙", ok=False)
        self.handoff(files="server/main.py", ok=False)
        self.assertEqual(before, self.snapshot())
        record = self.handoff()
        after = self.snapshot()
        for key in (HANDOFF, BOARD, FOCUS, TEAM, "ai/tasks/T-004/RESUME.md"):
            self.assertEqual(before[str(Path(key))], after[str(Path(key))])
        self.assertIn(record, self.read("ai/tasks/T-001/RESUME.md"))
        self.assertIn("QA-001", self.read(record))

    def test_isolated_sidecar_business_files(self):
        outer = self.root
        self.root = outer / ".ai-kit"
        self.root.mkdir()
        for child in list(outer.iterdir()):
            if child.name not in (".ai-kit", "src", "server"):
                child.rename(self.root / child.name)
        self.claim()
        self.claim("T-004", ".ai-kit/ai", "乙", ok=False)
        record = self.handoff()
        self.command("task", "T-001", "--state", "待验收", "--next", "检查证据", "--apply")
        self.command("task", "T-001", "--state", "已完成", "--next", "回查", "--evidence", record, "--apply")
        result = json.loads(self.command("trace", "src/widget/demo.py", "--json"))
        self.assertEqual(result["直接任务"], ["T-001"])
        self.assertEqual(result["链路"][0]["证据关联文件"], ["src/widget/demo.py"])

    @unittest.skipUnless(GIT, "Git 不可用")
    def test_real_worktree_and_changed_base(self):
        origin = self.root
        worker = self.temp / "worker-a"
        self.git("init", "-q")
        self.git("add", ".")
        self.git("commit", "-qm", "baseline")
        self.claim("T-001", "src/widget", "甲", "--branch", "ai/task-a", "--worktree", worker.name)
        action = ("team", "worktree", "T-001", "--owner", "甲")
        self.command(*action, "--apply", ok=False)
        self.assertFalse(worker.exists())
        self.git("add", ".")
        self.git("commit", "-qm", "assignment")
        base = self.git("rev-parse", "HEAD")
        self.command(*action)
        self.assertFalse(worker.exists())
        self.command(*action, "--apply")
        self.command(*action, "--apply", ok=False)
        self.command("team", "check", "T-001", "--changed", ok=False)
        self.root = worker
        self.assertEqual(self.git("branch", "--show-current"), "ai/task-a")
        self.assertEqual(self.git("rev-parse", "HEAD"), base)
        check = ("team", "check", "T-001")
        self.command(*check, "--changed")
        self.write("src/widget/demo.py", "value = 2\n")
        self.write("src/widget/new.py", "added\n")
        self.handoff()
        self.command(*check, "--changed")
        self.write("SRC/WIDGET/outside.py", "wrong case\\n")
        # 区分大小写的文件系统上，另一个目录不能借助大小写折叠越过边界。
        if not (self.root / "src/widget/outside.py").exists():
            self.assertIn("越界", self.command(*check, "--changed", ok=False))
        self.write("server/leak.py", "wrong\n")
        self.assertIn("越界", self.command(*check, "--changed", ok=False))
        self.git("add", ".")
        self.git("commit", "-qm", "out of scope")
        self.command(*check, "--changed")
        result = json.loads(self.command(*check, "--base", base, "--json", ok=False))
        self.assertIn("越界", str(result["错误"]))
        self.assertNotIn("leak.py", str(result))
        self.assertFalse((origin / "server/leak.py").exists())

    @unittest.skipUnless(GIT, "Git 不可用")
    def test_worktree_requires_same_contract_in_head(self):
        self.git("init", "-q")
        self.git("add", ".")
        self.git("commit", "-qm", "baseline")
        self.write(CONTRACT, self.read(CONTRACT) + "\n待提交的契约修订\n")
        self.claim("T-001", "src/widget", "甲", "--contract", "QA-001", "--worktree", "contract-a")
        self.git("add", "ai")
        self.git("commit", "-qm", "claim")
        self.command("team", "worktree", "T-001", "--owner", "甲", "--apply", ok=False)
        self.assertFalse((self.temp / "contract-a").exists())


if __name__ == "__main__":
    unittest.main()
