"""只在隔离工作区创建业务夹具和本地 Git 记录，覆盖命令行与面板接口。"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/impact.py"
TRACE = "docs/00-project/TRACEABILITY.md"
REGISTER = "docs/00-project/ARTIFACTS.md"
BOARD = "ai/TASK_BOARD.md"
EXT = "ai/trace.json"
GIT = shutil.which("git")


@unittest.skipUnless((ROOT / "scripts/distribution.json").exists(), "从母版运行")
class ImpactTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.project = self.base / "持仓 样本"
        self.env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
        self.env.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", GIT_CONFIG_NOSYSTEM="1",
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0")
        for path in (BOARD, REGISTER, TRACE, "docs/10-testing/启动验收.md", "project.yaml"):
            self.write(path, (ROOT / path).read_text(encoding="utf-8"))
        for number in (21, 22, 23, 24):
            code = f"{number:03}"
            dep = {23: "T-022", 24: "T-023"}.get(number, "-")
            state = "已完成" if number == 21 else "未开始"
            proof = "ai/sessions/demo.md" if number == 21 else "-"
            self.row(BOARD, [f"T-{code}", "P1", "敏感标题不得外显", dep, state, "测试人员",
                             f"QA-{code}", proof, "内部说明不得外显"])
            for symbol in ("R", "F", "QA", "API", "DB"):
                key = f"{symbol}-{code}"
                path = f"docs/关联/{key}.md"
                self.row(REGISTER, [key, "文档名称", path])
                self.write(path, "# " + key + "\n不输出文档原文\n")
            api = "API-021,API-022" if number == 22 else "API-" + code
            proto = "ui/position.html" if number == 21 else "-"
            impl = "src/持仓/PositionList.vue,server/PositionController.java" if number == 21 else f"src/{code}.py"
            self.row(TRACE, [f"R-{code}", f"F-{code}", f"T-{code}", proto, api, f"DB-{code}",
                             f"QA-{code}", impl, "本地测试"])
            for name in impl.split(","):
                self.write(name, "不应执行项目代码\n")
        for path in ("ui/position.html", "tests/PositionTest.java", "docs/联调.md", "docs/交付.md"):
            self.write(path, "仅测试路径，不代表真实业务验收\n")
        self.extra = {"T-021": {"frontend": ["src/持仓/PositionList.vue"],
                                "backend": ["server/PositionController.java"],
                                "endpoints": ["GET /api/positions"], "tables": ["etf_positions"],
                                "tests": ["tests/PositionTest.java"], "integration": ["docs/联调.md"],
                                "delivery": ["docs/交付.md"]}}
        self.write(EXT, json.dumps(self.extra, ensure_ascii=False))
        self.write("ai/sessions/demo.md", "# T-021\n验收编号：QA-021\n涉及文件：tests/PositionTest.java\n"
                   "验收结论：通过\n实际结果：敏感内容不得输出\n验证方式：人工复核\n")

    def write(self, name, content):
        path = self.project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode("utf-8"))

    def row(self, path, values):
        data = (self.project / path).read_text(encoding="utf-8")
        self.write(path, data.replace("<!-- END -->", "| " + " | ".join(values) + " |\n<!-- END -->"))

    def report(self, *args, ok=True, cwd=None):
        proc = subprocess.run([sys.executable, "-B", SCRIPT, *args, "--root", cwd or self.project, "--json"],
                              env=self.env, cwd=self.base, capture_output=True, encoding="utf-8", timeout=30)
        self.assertEqual(proc.returncode, 0 if ok else 1, proc.stderr + proc.stdout[:600])
        self.assertFalse(proc.stderr)
        for sample in ("敏感内容", "内部说明", "不应执行", "敏感标题", "测试人员", "不输出文档", str(self.base)):
            self.assertNotIn(sample, proc.stdout)
        return json.loads(proc.stdout)

    def git(self, *args):
        proc = subprocess.run([GIT, "-c", "user.name=Local Test", "-c", "user.email=test@example.invalid",
                               "-c", "core.autocrlf=false", *args], cwd=self.project, env=self.env,
                              capture_output=True, encoding="utf-8", check=True, timeout=30)
        return proc.stdout.strip()

    def internal(self, ok=True):
        code = ("import json,sys;sys.path.insert(0,sys.argv[1]);from impact import get_changes;"
                "print(json.dumps(get_changes(sys.argv[2])))")
        proc = subprocess.run([sys.executable, "-B", "-c", code, ROOT / "scripts", self.project],
                              env=self.env, cwd=self.base, capture_output=True, encoding="utf-8", timeout=30)
        self.assertEqual(not proc.returncode, ok, proc.stderr)
        if ok:
            return json.loads(proc.stdout)
        self.assertIn("ValueError", proc.stderr)

    def test_forward_reverse_and_symbols(self):
        item = self.report("trace", "R-021", "--strict")["链路"][0]
        self.assertEqual(item["任务"], "T-021")
        self.assertEqual(item["验收"], ["QA-021"])
        self.assertEqual(item["表名"], ["etf_positions"])
        self.assertEqual(item["联调"], ["docs/联调.md"])
        self.assertEqual(item["交付"], ["docs/交付.md"])
        self.assertEqual(item["前端"], ["src/持仓/PositionList.vue"])
        self.assertEqual(item["文档映射"]["API-021"], "docs/关联/API-021.md")
        for term in ("DB-021", "F-021", "QA-021", "ui/position.html", "PositionList.vue",
                     "PositionController.java", "tests/PositionTest.java", "ai/sessions/demo.md",
                     "docs/关联/F-021.md", "GET /api/positions", "/api/positions", "etf_positions"):
            self.assertEqual(self.report("trace", term)["直接任务"], ["T-021"], term)
        self.assertEqual(self.report("trace", "--id", "API-021")["直接任务"], ["T-021", "T-022"])

    def test_indirect_and_dependencies(self):
        result = self.report("impact", "--table", "etf_positions")
        self.assertEqual(result["直接任务"], ["T-021"])
        self.assertEqual(result["连带任务"], ["T-022", "T-023", "T-024"])
        self.assertIn("共用接口 API-021", str(result["链路"][1]["依据"]))
        self.assertIn("依赖 T-023", result["链路"][-1]["依据"])
        self.assertIn("迁移", str(result["建议补验"]))
        self.assertEqual(self.report("impact", "T-024")["连带任务"], [])
        self.assertEqual(self.report("impact", "T-023", "--task", "T-024")["直接任务"], ["T-023", "T-024"])

    def test_legacy_evidence_and_new_snapshot(self):
        (self.project / EXT).unlink()
        result = self.report("trace", "tests/PositionTest.java")
        self.assertEqual(result["直接任务"], ["T-021"])
        self.assertEqual(result["链路"][0]["验收记录"], "人工记录，需复核")
        self.write("test_actual.py", "import unittest\nclass Demo(unittest.TestCase):\n"
                   "    def test_value(self): self.assertEqual(2 + 2, 4)\n")
        subprocess.run([sys.executable, "-B", ROOT / "scripts/quality.py", "--root", self.project,
                        "--task", "T-021", "--files", "test_actual.py", "--run", "--",
                        sys.executable, "-B", "-m", "unittest", "test_actual"], cwd=self.base,
                       capture_output=True, check=True, env=self.env, timeout=30)
        ev = next((self.project / "ai/sessions").glob("T-021-verify*.md"))
        self.write(BOARD, (self.project / BOARD).read_text(encoding="utf-8").replace(
            "ai/sessions/demo.md", "ai/sessions/" + ev.name))
        self.assertIn("快照一致", self.report("trace", "test_actual.py")["链路"][0]["验收记录"])
        # 老版本 16 位随机值可能恰好都是数字。文件名仍要隐藏，真实快照应能回查。
        self.assertNotRegex(ev.name, r"[0-9]{10,}")
        numeric = ev.with_name("T-021-verify-0123456789012345.md")
        ev.rename(numeric)
        self.write(BOARD, (self.project / BOARD).read_text(encoding="utf-8").replace(ev.name, numeric.name))
        linked = self.report("trace", "test_actual.py")
        self.assertEqual(linked["直接任务"], ["T-021"])
        self.assertIn("快照一致", linked["链路"][0]["验收记录"])
        self.assertNotIn("0123456789012345", str(linked))
        self.write("test_actual.py", "测试变动")
        self.assertIn("过期", str(self.report("trace", "T-021", "--strict", ok=False)["缺口"]))

    def test_sidecar_file_origins(self):
        side = self.project / ".ai-kit"
        side.mkdir()
        for name in ("ai", "docs", "project.yaml", "ui"):
            (self.project / name).rename(side / name)
        self.write(".ai-kit/" + TRACE, (side / TRACE).read_text(encoding="utf-8").replace(
            "src/持仓/PositionList.vue,server/PositionController.java", "docs/实现索引.md"))
        self.write(".ai-kit/docs/实现索引.md", "实现见业务根")
        self.write(".ai-kit/ai/sessions/demo.md", "# T-021 QA-021\n验收结论：通过\n")
        for field, path in (("integration", ".ai-kit/docs/联调.md"), ("delivery", ".ai-kit/docs/交付.md")):
            self.extra["T-021"][field] = [path]
        self.write(".ai-kit/" + EXT, json.dumps(self.extra, ensure_ascii=False))
        for cwd in (side, self.project):
            item = self.report("trace", "src/持仓/PositionList.vue", cwd=cwd)["链路"][0]
            self.assertEqual(item["原型"], [".ai-kit/ui/position.html"])
            self.assertEqual(item["交付"], [".ai-kit/docs/交付.md"])
            self.assertEqual(self.report("trace", "docs/实现索引.md", cwd=cwd)["直接任务"], ["T-021"])

    def test_project_validation_with_optional_extension(self):
        for name in ("AGENTS.md", "CLAUDE.md", "aikit.py"):
            shutil.copyfile(ROOT / name, self.project / name)
        for path in (ROOT / "ai").glob("*.md"):
            if path.name != "TASK_BOARD.md":
                shutil.copyfile(path, self.project / "ai" / path.name)
        shutil.copytree(ROOT / "scripts", self.project / "scripts",
                        ignore=shutil.ignore_patterns("__pycache__", "distribution.json"))

        def check(*args, ok=True):
            proc = subprocess.run([sys.executable, "-B", "scripts/check-project.py", "--json", *args],
                                  env=self.env, cwd=self.project, capture_output=True,
                                  encoding="utf-8", timeout=30)
            self.assertEqual(proc.returncode, 0 if ok else 1, proc.stderr + proc.stdout[:600])
            self.assertFalse(proc.stderr)
            self.assertNotIn("sensitive-secret", proc.stdout)
            return json.loads(proc.stdout)

        self.assertFalse(check("--strict")["错误"])
        (self.project / EXT).unlink()
        self.assertFalse(check("--strict")["错误"])
        self.write(EXT, '{"T-999":{"tests":["tests/future.py"]}}')
        self.assertIn("T-999", str(check()["提醒"]))
        self.assertFalse(check("--strict", ok=False)["错误"])
        self.assertIn("T-999", str(self.report("trace")["提醒"]))
        for broken in ('{', '[]', '{"T-01":{}}', '{"T-021":{},"T-021":{}}',
                       '{"T-021":{"tests":["../sensitive-secret"]}}',
                       '{"T-021":{"tables":["bad table"]}}', '{"T-021":{"endpoints":["url"]}}',
                       '{"T-021":{"frontend":["dup","dup"]}}', '{"T-021":{"bad":[]}}',
                       '{"T-021":{"tests":"tests/example.py"}}'):
            self.write(EXT, broken)
            self.assertIn(EXT, str(check(ok=False)["错误"]))

    def test_bad_and_missing_files(self):
        self.write(EXT, '{"T-021":{"tests":["../bad"]}}')
        self.assertIn(EXT, str(self.report("trace", ok=False)["错误"]))
        (self.project / EXT).unlink()
        self.write(TRACE, "损坏的表格\nsecret-do-not-print")
        r = self.report("trace", ok=False)
        self.assertNotIn("secret-do-not-print", str(r))
        self.assertIn(TRACE, str(r["错误"]))
        self.assertTrue(r["链路"])
        self.write(BOARD, "敏感标题")
        self.assertTrue(self.report("impact", "R-021", ok=False)["错误"])

    def test_no_git_and_security(self):
        self.internal(ok=False)
        self.assertTrue(self.report("impact", "--changed", ok=False)["错误"])
        self.assertEqual(self.report("impact", "missing.py")["未映射"], ["missing.py"])
        self.assertTrue(self.report("impact", "missing.py", "--strict", ok=False)["未映射"])
        for unsafe in ("../bad", ".env", ".git/config", "api_key=123", "https://example.invalid?p=123"):
            output = self.report("trace", unsafe, ok=False)
            self.assertNotIn(unsafe, str(output))
        target = self.base / "outside"
        target.write_text("外部机密", encoding="utf-8")
        try:
            (self.project / "linked").symlink_to(target)
        except OSError:
            return
        self.assertNotIn("外部机密", str(self.report("trace", "linked", ok=False)))

    @unittest.skipUnless(GIT, "Git 不可用")
    def test_git_real_changes_and_scope(self):
        self.git("init", "-q")
        self.git("add", ".")
        self.git("commit", "-qm", "base")
        base = self.git("rev-parse", "HEAD")
        self.write("ui/position.html", "新版原型")
        self.git("add", "ui/position.html")
        self.git("commit", "-qm", "ui")
        self.git("mv", "server/PositionController.java", "server/Renamed.java")
        self.write("src/持仓/PositionList.vue", "更新")
        (self.project / "tests/PositionTest.java").unlink()
        self.write("untracked.py", "print('never')")
        self.write(".env", "not-for-output")
        self.write(".gitignore", "ignored.log\n")
        self.write("ignored.log", "ignored")
        before = (self.project / ".git/index").read_bytes()
        r = self.report("impact", "--base", base)
        self.assertEqual(r["直接任务"], ["T-021"])
        self.assertEqual(r["变更"]["ui/position.html"], ["基线至 HEAD"])
        self.assertIn("暂存区", r["变更"]["server/PositionController.java"])
        self.assertIn("暂存区", r["变更"]["server/Renamed.java"])
        self.assertIn("工作区删除", r["变更"]["tests/PositionTest.java"])
        self.assertIn("工作区修改", r["变更"]["src/持仓/PositionList.vue"])
        self.assertIn("未跟踪", r["变更"]["untracked.py"])
        self.assertNotIn(".env", str(r))
        self.assertNotIn("ignored.log", str(r))
        raw = self.internal()
        for name in (".env", "server/PositionController.java", "server/Renamed.java"):
            self.assertIn(name, raw)
        self.assertEqual((self.project / ".git/index").read_bytes(), before)
        self.assertTrue(self.report("impact", "--base", "invalid", ok=False)["错误"])

    @unittest.skipUnless(GIT, "Git 不可用")
    def test_git_does_not_run_filters(self):
        self.git("init", "-q")
        self.git("add", ".")
        self.git("commit", "-qm", "base")
        self.git("config", "filter.local.clean", "echo leaked > marker")
        self.write(".gitattributes", "*.py filter=local\n")
        self.write("src/022.py", "changed")
        self.assertIn("T-022", self.report("impact")["直接任务"])
        self.assertFalse((self.project / "marker").exists())


if __name__ == "__main__":
    unittest.main()
