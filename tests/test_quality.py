"""本地验收关卡的黑盒测试，仅在临时目录内运行无网络 Python 夹具。"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TRACE = "docs/00-project/TRACEABILITY.md"
BOARD = "ai/TASK_BOARD.md"
POLICY = "ai/quality.json"
OK = ("-B", "-m", "unittest", "test_demo")
BUILD = ("-B", "-c", "import work; assert work.answer == 42")


@unittest.skipUnless((ROOT / "scripts/distribution.json").is_file(), "仅从母版运行")
class QualityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name).resolve() / "测试 项目"
        self.project.mkdir()
        for name in ("ai", "scripts", "docs", "templates", "standards"):
            shutil.copytree(ROOT / name, self.project / name,
                            ignore=shutil.ignore_patterns("__pycache__", "distribution.json"))
        for name in ("AGENTS.md", "CLAUDE.md", "project.yaml", "aikit.py", "README.md"):
            if (ROOT / name).is_file():
                shutil.copyfile(ROOT / name, self.project / name)
        self.write("work.py", "answer = 42\n")
        self.write("test_demo.py", "import work, unittest\nclass Demo(unittest.TestCase):\n"
                   "    def test_answer(self): self.assertEqual(work.answer, 42)\n")

    def read(self, rel):
        return (self.project / rel).read_text(encoding="utf-8")

    def write(self, rel, content):
        (self.project / rel).write_text(content, encoding="utf-8")

    def command(self, script, *args, ok=True):
        proc = subprocess.run(
            [sys.executable, "-B", "scripts/" + script + ".py", *args], cwd=self.project,
            capture_output=True, encoding="utf-8", timeout=45,
            env=dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8"))
        output = proc.stdout + proc.stderr
        self.assertNotIn("Traceback (most recent call last)", output)
        self.assertEqual(proc.returncode == 0, ok, output)
        return output

    def prepare(self):
        self.command("add-feature", "--id", "4", "--title", "计算", "--goal", "求值",
                     "--accept", "返回 42", "--depends", "-", "--apply")
        for path in (self.project / "docs").rglob("*-004.md"):
            self.write(path, self.read(path).split("草稿提示")[0])
        self.write(TRACE, self.read(TRACE).replace("| - | 首次登记", "| work.py | 首次登记"))
        self.state("进行中")
        self.state("待验收")

    def state(self, name, *args, ok=True):
        return self.command("update-task", "T-004", "--state", name, "--next", "复核结果",
                            "--owner", "测试", "--apply", *args, ok=ok)

    def verify(self, *opts, cmd=OK, task="T-004", ok=True):
        text = self.command("quality", "--task", task, *opts, "--run", "--", sys.executable,
                            *cmd, ok=ok)
        match = re.search(r"^记录路径：(.+)$", text, re.M)
        return (match.group(1) if match else None), text

    def test_preview_explicit_command_and_bad_config(self):
        marker = ("--", sys.executable, "-c", "open('marker','w').close()")
        self.command("quality", "--task", "T-001", *marker)
        self.command("quality", "--task", "T-001", "--ru", *marker, ok=False)
        self.command("quality", "--task", "T-001", "--run", ok=False)
        self.assertFalse((self.project / "marker").exists())
        self.assertFalse(list((self.project / "ai/sessions").glob("*-verify-*.md")))
        for config in ('{"run":["unknown"]}', '{"tasks":{"T-001":"test"}}',
                       '{"business":[],"business":[]}', '{"technical":["missing"]}'):
            self.write(POLICY, config)
            self.command("check-project", ok=False)
            self.command("quality", "--task", "T-001", "--run", *marker, ok=False)
        self.assertFalse((self.project / "marker").exists())

    def test_failure_skip_timeout_secrets_and_no_tests(self):
        for code in ("print('SECRET_VALUE');raise SystemExit(2)", "print('SECRET_VALUE')",
                     "print('0 passed, 2 skipped in 0.01s')", "print('1 failed, 3 passed in 0.1s')",
                     "import time;time.sleep(5)"):
            rec, msg = self.verify("--timeout", "1", cmd=("-c", code), task="T-001", ok=False)
            self.assertNotIn("SECRET_VALUE", msg + self.read(rec))
            self.assertIn("验收结论：失败", self.read(rec))
            if "sleep" in code:
                self.assertIn("超时", msg)
        self.command("quality", "--task", "T-001", "--run", "--", "missing-command-q123", ok=False)

    def test_chaining_enforcement_and_tamper(self):
        self.prepare()
        self.write(POLICY, json.dumps({"business": ["test"], "tasks": {"T-004": ["build"]}}))
        manual = "ai/sessions/manual.md"
        self.write(manual, "# T-004 QA-004\n验证方式：人工核对\n实际结果：符合预期\n验收结论：通过\n")
        self.state("已完成", "--evidence", manual, ok=False)
        first, text = self.verify("--files", "test_demo.py")
        self.assertIn("仍缺", text)
        self.assertIn("1/0/0", self.read(first))
        self.state("已完成", "--evidence", first, ok=False)
        self.verify("--with", first, ok=False)
        second, _ = self.verify("--with", first, "--gate", "build", cmd=BUILD)
        self.state("已完成", "--evidence", second)
        self.command("check-project")
        raw = self.read(second)
        self.write(second, raw.replace("1/0/0", "9/0/0"))
        self.command("check-project", ok=False)
        self.write(second, raw)
        self.write("test_demo.py", self.read("test_demo.py") + "# 新测试条件")
        self.assertIn("过期", self.command("check-project", ok=False))
        self.verify("--with", first, "--gate", "build", cmd=BUILD, ok=False)

    def test_stale_revalidation_reopen_and_change_during_run(self):
        self.prepare()
        rec, _ = self.verify()
        self.state("已完成", "--evidence", rec)
        self.write("work.py", "answer = 6 * 7\n")
        self.assertIn("过期", self.command("check-project", ok=False))
        rec, _ = self.verify()
        self.state("已完成", "--evidence", rec)
        self.command("check-project")
        _, msg = self.verify("--gate", "build", cmd=("-c", "open('work.py','a').write('#x')"), ok=False)
        self.assertIn("快照变化", msg)
        self.state("进行中", "--note", "修改后重新验收")
        self.command("check-project")

    def test_missing_trace_and_fake_implementation(self):
        self.prepare()
        trace = self.read(TRACE)
        self.write(TRACE, trace.replace("work.py", "AGENTS.md"))
        rec, _ = self.verify()
        self.assertIn("真实交付", self.state("已完成", "--evidence", rec, ok=False))
        self.write(TRACE, trace)
        self.write("work.py", "")
        self.assertIn("空文件", self.state("已完成", "--evidence", rec, ok=False))
        self.write(TRACE, "\n".join(x for x in trace.splitlines() if "T-004" not in x) + "\n")
        self.assertIn("缺追踪", self.command("check-project", ok=False))

    def test_sidecar_parent_working_directory_and_real_code(self):
        self.prepare()
        project = self.project
        folder = project / ".ai-kit"
        folder.mkdir()
        for child in list(project.iterdir()):
            if child.name not in (".ai-kit", "work.py", "test_demo.py"):
                child.rename(folder / child.name)
        self.project = folder
        self.write("implementation.md", "业务目录 work.py 中的 answer")
        self.write(TRACE, self.read(TRACE).replace("work.py", "implementation.md"))
        self.verify(ok=False)
        rec, _ = self.verify("--files", "work.py,test_demo.py")
        self.state("已完成", "--evidence", rec)
        self.command("check-project")
        (project / "work.py").write_text("answer = 43", encoding="utf-8")
        self.assertIn("过期", self.command("check-project", ok=False))

    def test_count_formats_and_empty_suite(self):
        # 验证常见工具输出解析。只对摘要解析做模拟，完整工作流用实际 unittest 运行。
        for msg in ("2 passed, 1 skipped in 0.02s", "Tests: 1 skipped, 2 passed, 3 total",
                    "Tests run: 3, Failures: 0, Errors: 0, Skipped: 1"):
            rec, _ = self.verify(task="T-001", cmd=("-c", f"print({msg!r})"))
            self.assertIn("2/0/1", self.read(rec))
        self.write("test_empty.py", "import unittest")
        rec, _ = self.verify(task="T-001", cmd=("-m", "unittest", "test_empty"), ok=False)
        self.assertIn("0/0/0", self.read(rec))

    def test_technical_and_file_boundaries(self):
        self.write(BOARD, self.read(BOARD).replace("<!-- END -->",
                   "| T-005 | P0 | 梳理脚本 | - | 未开始 | - | QA-001 | - | 技术任务 |\n<!-- END -->"))
        self.assertIn("缺追踪", self.command("check-project"))
        self.write(POLICY, '{"technical":["T-005"],"tasks":{"T-005":["test"]}}')
        self.assertNotIn("缺追踪", self.command("check-project"))
        self.write(".env", "SECRET_VALUE")
        for bad in (".env", "../work.py", "not-found", ".git/config"):
            rec, _ = self.verify("--files", bad, task="T-005", ok=False)
            self.assertIsNone(rec)
        rec, _ = self.verify("--files", "work.py", task="T-005")
        self.assertIn("验收结论：通过", self.read(rec))


if __name__ == "__main__":
    unittest.main()
