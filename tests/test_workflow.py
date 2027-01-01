"""用真实命令行进行端到端回归。仅从解压后的干净母版运行。

在母版根目录执行 python -m unittest discover -s tests -v。
测试只写入临时项目，不需要网络、Git 配置、模型帐号或第三方库。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "scripts" / "distribution.json"
BOARD = "ai/TASK_BOARD.md"
FOCUS = "ai/CURRENT_STATUS.md"
HANDOFF = "ai/HANDOFF.md"


@unittest.skipUnless(MANIFEST.is_file(), "只从含 scripts/distribution.json 的模板母版运行")
class WorkflowTests(unittest.TestCase):
    """每个用例独占临时目录，覆盖空格、中文路径与命令行实参。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="kit-tests-")
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()
        self.project = self.work / "测试 项目"
        self.name = "离线 阅读器"
        self.code = "reader-app"

    def command(self, script, *args, root=None, ok=True):
        """直接走脚本入口，不导入被测模块，确保失败是业务校验而非崩溃。"""
        root = root or self.project
        path = root / "scripts" / (script + ".py")
        self.assertTrue(path.is_file(), f"缺少入口 {path}")
        proc = subprocess.run(
            [sys.executable, "-B", str(path), *map(str, args)],
            cwd=root,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            timeout=60,
            env=dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8"),
        )
        output = proc.stdout + proc.stderr
        self.assertNotIn("Traceback (most recent call last)", output, output)
        if ok:
            self.assertEqual(proc.returncode, 0, f"{script} {args}: {output}")
        else:
            self.assertGreater(proc.returncode, 0, f"应拒绝 {script} {args}: {output}")
            self.assertTrue(output.strip(), "异常应说明原因")
        return proc.stdout if ok else output

    def init(self, *args, apply=True, ok=True, mode="new", root=ROOT, target=None):
        return self.command(
            "init-project", "--target", target or self.project, "--mode", mode,
            "--name", self.name, "--code", self.code,
            "--description", "在本地导入并阅读一份文本。",
            *args, *(["--apply"] if apply else []), root=root, ok=ok,
        )

    def text(self, path):
        return (self.project / path).read_text(encoding="utf-8")

    def write(self, path, data):
        path = self.project / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data, encoding="utf-8")

    def snapshot(self):
        return {
            p.relative_to(self.project).as_posix(): p.read_bytes()
            for p in self.project.rglob("*") if p.is_file()
        }

    def progress(self):
        return json.loads(self.command("check-progress", "--json"))

    def state(self, name, *args, task="T-001", apply=True, ok=True):
        return self.command(
            "update-task", task, "--state", name, "--owner", "测试负责人",
            "--next", "核对测试项目中的初始化记录", *args,
            *(["--apply"] if apply else []), ok=ok,
        )

    def handoff(self, verdict="通过", *, apply=True, ok=True, files="AGENTS.md"):
        # 验证的是脚本能否正确保存人工记录，不能由此推断真实项目已经通过验收。
        self.assertTrue(self.text("AGENTS.md").strip())
        before = set((self.project / "ai/sessions").glob("*.md"))
        self.command(
            "save-handoff", "--task", "T-001", "--summary", "核对临时项目中的入口文件",
            "--files", files, "--check", "检查根目录入口文件存在且内容非空",
            "--result", "入口文件非空" if verdict == "通过" else "演练失败记录拒绝分支",
            "--next", "按任务依赖核对下一个候选项", "--base", "测试夹具未建仓",
            "--verdict", verdict, *(["--apply"] if apply else []), ok=ok,
        )
        new = set((self.project / "ai/sessions").glob("*.md")) - before
        if not (ok and apply):
            self.assertFalse(new)
            return None
        self.assertEqual(len(new), 1)
        rel = new.pop().relative_to(self.project).as_posix()
        self.assertIn(rel, self.text(HANDOFF))
        self.assertIn("QA-001", self.text(rel))
        self.assertIn("验收结论：" + verdict, self.text(rel))
        return rel

    def assert_focus(self, task):
        for path in (FOCUS, HANDOFF):
            self.assertEqual(re.findall(r"^当前任务：(.+)$", self.text(path), re.M), [task])

    def test_preview_and_initialize(self):
        self.init("--stack", "python", apply=False)
        self.assertFalse(self.project.exists(), "预览不可创建目标目录")
        self.init("--stack", "python")
        self.assertIn(self.name, self.text("ai/PROJECT_CONTEXT.md"))
        self.assertIn(self.code, self.text("project.yaml"))
        self.assertTrue((self.project / "standards/python/README.md").is_file())
        self.assertTrue(self.text("CLAUDE.md").strip())
        self.assertFalse((self.project / "scripts/distribution.json").exists())
        self.assertFalse((self.project / ".git").exists())
        self.assert_focus("T-001")
        check = json.loads(self.command("check-project", "--json"))
        self.assertEqual(check["错误"], [])
        self.assertEqual(check["概览"]["项目"], self.name)

    def test_no_derived_template_copy(self):
        self.init()
        target = self.work / "禁止派生"
        self.init(root=self.project, target=target, ok=False)
        self.assertFalse(target.exists())

    def test_existing_target_is_not_overwritten(self):
        self.write("README.md", "# 原项目\n")
        before = self.snapshot()
        self.init(ok=False)
        self.assertEqual(before, self.snapshot())

    def test_adopt_preserves_entries_and_user_data(self):
        for path in ("AGENTS.md", "CLAUDE.md", "README.md", ".gitignore", "src/a.py"):
            self.write(path, "# 既有文件\n")
        before = self.snapshot()
        self.init(mode="adopt", apply=False)
        self.assertEqual(before, self.snapshot())
        self.init(mode="adopt")
        for path, data in before.items():
            self.assertEqual((self.project / path).read_bytes(), data)
        for path in ("AGENTS.md", "CLAUDE.md", "README.md", ".gitignore"):
            suggestion = self.text(".ai-template/merge/" + path + ".suggestion.md")
            self.assertIn(path, suggestion)
        self.command("check-project")
        self.command("check-project", "--strict", ok=False)

    def test_conflicting_adopt_is_atomic(self):
        self.write(BOARD, "# 既有项目任务板，不可覆盖\n")
        before = self.snapshot()
        self.init(mode="adopt", ok=False)
        self.assertEqual(before, self.snapshot(), "冲突不能留下半套文件")

    def test_sidecar_is_isolated_and_not_replaced(self):
        self.write("AGENTS.md", "# 原项目入口\n")
        self.write("project.yaml", "原有配置")
        self.init(mode="sidecar")
        self.assertEqual(self.text("project.yaml"), "原有配置")
        self.assertEqual(self.text("AGENTS.md"), "# 原项目入口\n")
        root = self.project / ".ai-kit"
        self.command("check-project", root=root)
        self.assertFalse((self.project / "ai").exists())
        before = self.snapshot()
        self.init(mode="sidecar", ok=False)
        self.assertEqual(self.snapshot(), before)

    def test_invalid_config_and_unknown_standard(self):
        cfg = self.work / "非法配置.yaml"
        cfg.write_text('{"project": ', encoding="utf-8")
        self.init("--config", cfg, ok=False)
        self.assertFalse(self.project.exists())
        self.init("--stack", "not-a-real-standard", ok=False)
        self.assertFalse(self.project.exists())

    def test_progress_and_dependencies(self):
        self.init()
        report = self.progress()
        total = report["总览"]
        self.assertIn("T-001", total["可开始"])
        self.assertNotIn("T-002", total["可开始"])
        self.assertGreaterEqual(total["状态"]["未开始"], 2)
        self.assertEqual(total["状态"]["已完成"], 0)
        self.assertTrue(report["按阶段"])
        for data in report["按阶段"].values():
            self.assertNotIn("T-002", data["可开始"])
        before = self.snapshot()
        self.state("进行中", task="T-002", ok=False)
        self.assertEqual(before, self.snapshot())

    def test_reject_invalid_transition_and_block_without_reason(self):
        self.init()
        before = self.snapshot()
        self.state("已完成", ok=False)
        self.state("阻塞", ok=False)
        self.state("进行中", apply=False)
        self.assertEqual(before, self.snapshot())
        self.state("阻塞", "--note", "模拟外部依赖暂不可用")
        self.assertEqual(self.progress()["总览"]["状态"]["阻塞"], 1)

    def test_handoff_preview_and_completion(self):
        self.init()
        self.state("进行中")
        self.state("待验收")
        before = self.snapshot()
        self.handoff(apply=False)
        self.handoff(files="missing-file.md", ok=False)
        self.state("已完成", ok=False)
        self.state("已完成", "--evidence", "ai/sessions/unavailable.md", ok=False)
        self.assertEqual(before, self.snapshot())
        failed = self.handoff("失败")
        self.state("已完成", "--evidence", failed, ok=False)
        passed = self.handoff()
        self.assertNotEqual(passed, failed)
        self.assertTrue((self.project / failed).is_file())
        self.assertEqual(self.progress()["总览"]["状态"]["待验收"], 1)
        self.state("已完成", "--evidence", passed, "--focus", "T-002")
        self.assert_focus("T-002")
        self.assertIn(passed, self.text(BOARD))
        total = self.progress()["总览"]
        self.assertEqual(total["状态"]["已完成"], 1)
        self.assertIn("T-002", total["可开始"])
        self.assertGreater(float(total["完成率"].rstrip("%")), 0)
        self.command("check-project")
        # 删除通过记录后应能识别过期证据，不能再报告可信的完成率。
        (self.project / passed).unlink()
        self.command("check-project", ok=False)
        self.command("check-progress", "--json", ok=False)

    def test_reject_dependency_cycle(self):
        self.init()
        rows = self.text(BOARD).splitlines()
        for i, row in enumerate(rows):
            cells = row.strip().strip("|").split("|")
            if len(cells) == 9 and cells[0].strip() == "T-001":
                cells[3] = " T-002 "
                rows[i] = "|" + "|".join(cells) + "|"
                break
        else:
            self.fail("未找到 T-001 看板记录")
        self.write(BOARD, "\n".join(rows) + "\n")
        self.command("check-project", ok=False)
        self.command("check-progress", "--json", ok=False)

    def test_mismatching_focus_is_reported(self):
        self.init()
        self.write(FOCUS, self.text(FOCUS).replace("当前任务：T-001", "当前任务：T-002"))
        self.command("check-project", ok=False)
        self.command("generate-context", ok=False)

    def test_context_budget_and_safe_output(self):
        self.init()
        before = self.snapshot()
        text = self.command("generate-context", "--limit", "1000")
        self.assertIn("T-001", text)
        self.assertIn(self.name, text)
        self.assertLessEqual(len(text.rstrip("\n")), 1000)
        self.assertEqual(before, self.snapshot())
        archive = "ai/archive/测试恢复摘要.md"
        self.command("generate-context", "--task", "T-002", "--output", archive)
        data = self.text(archive)
        self.assertIn("T-002", data)
        self.command("generate-context", "--output", archive, ok=False)
        self.assertEqual(self.text(archive), data)
        self.command("generate-context", "--output", "ai/archive/../../误写.md", ok=False)
        self.assertFalse((self.project / "误写.md").exists())
        self.command("generate-context", "--task", "T-999999", ok=False)
        self.command("generate-context", "--limit", "500", ok=False)

    def test_reject_automatic_push_and_ambiguous_config(self):
        self.init()
        cfg = json.loads(self.text("project.yaml"))
        cfg["ai"]["auto_push"] = True
        self.write("project.yaml", json.dumps(cfg, ensure_ascii=False))
        self.command("check-project", ok=False)
        self.write("project.yaml", '{"project": {}, "project": {}}')
        self.command("check-project", ok=False)

    def test_cancel_is_not_completion(self):
        self.init()
        total = self.progress()["总览"]
        self.state("已取消", "--note", "隔离样例中取消前置任务")
        after = self.progress()["总览"]
        self.assertEqual(after["有效任务"], total["有效任务"] - 1)
        self.assertEqual(after["状态"]["已完成"], 0)
        self.assertNotIn("T-002", after["可开始"])
        self.assert_focus("无")

    def test_active_lock_does_not_overwrite_changes(self):
        self.init()
        self.write(".ai-kit.lock", "12345")
        before = self.snapshot()
        self.state("进行中", ok=False)
        self.assertEqual(before, self.snapshot(), "不得删除其他进程的锁或修改受保护文件")

    def test_missing_managed_marker_blocks_update(self):
        self.init()
        self.write(HANDOFF, self.text(HANDOFF).replace("<!-- ACTION -->", ""))
        before = self.snapshot()
        self.state("进行中", ok=False)
        self.assertEqual(before, self.snapshot())

    def test_trace_checks_real_file_and_registered_heading(self):
        self.init()
        registry = "docs/00-project/ARTIFACTS.md"
        trace = "docs/00-project/TRACEABILITY.md"
        sample = "docs/00-project/回归样例.md"
        def append_rows(path, lines):
            text = self.text(path)
            self.assertEqual(text.count("<!-- END -->"), 1)
            self.write(path, text.replace("<!-- END -->", lines + "\n<!-- END -->"))

        self.write(sample, "# R-9876 需求\n")
        append_rows(registry, f"| R-9876 | 需求 | {sample} |\n| F-9876 | 功能 | {sample} |")
        append_rows(trace, "| R-9876 | F-9876 | T-001 | - | - | - | QA-001 | - | 回归样例 |")
        self.assertIn("F-9876", self.command("check-project", ok=False))
        self.write(sample, "# R-9876 需求\n\n## F-9876 功能\n")
        self.command("check-project")
        (self.project / sample).unlink()
        self.command("check-project", ok=False)


    def test_register_feature_preview_and_protection(self):
        self.init()
        args = ["--id","4","--title","预约","--goal","用户预约会议室","--accept","相同时间不能重复预订","--api","--db"]
        before = self.snapshot()
        self.command("add-feature", *args)
        self.assertEqual(before, self.snapshot())
        self.command("add-feature", *args, "--apply")
        for rel in ["docs/01-product/R-004.md","docs/02-features/F-004.md",
                    "docs/06-database/DB-004.md","docs/07-api/API-004.md","docs/10-testing/QA-004.md"]:
            self.assertIn("相同时间不能重复预订", self.text(rel))
        self.assertEqual(self.progress()["总览"]["有效任务"],4)
        self.assertIn("API-004", self.command("generate-context","--task","T-004"))
        before=self.snapshot()
        self.command("add-feature",*args,"--apply",ok=False)
        self.assertEqual(before,self.snapshot())
        self.command("check-project","--strict",ok=False)

    def test_feature_pending_requires_real_design(self):
        self.init()
        self.command("add-feature","--id","4","--title","解析","--goal","本地读取",
                     "--accept","空输入报错","--depends","-","--apply")
        self.state("进行中",task="T-004")
        self.state("待验收",task="T-004",ok=False)
        for key in ["docs/01-product/R-004.md","docs/02-features/F-004.md","docs/10-testing/QA-004.md"]:
            self.write(key,self.text(key).split("草稿提示")[0])
        self.command("check-project","--strict")
        self.state("待验收",task="T-004")
        self.command("save-handoff","--task","T-004","--summary","测试夹具记录",
                     "--files","AGENTS.md","--check","结构核查测试",
                     "--result","关联文件正确","--base","隔离测试","--next","演练追踪",
                     "--verdict","通过","--apply")
        ev=next((self.project/"ai/sessions").glob("*T-004*.md")).relative_to(self.project).as_posix()
        self.state("已完成","--evidence",ev,task="T-004",ok=False)
        key="docs/00-project/TRACEABILITY.md"
        self.write("src/demo.py","# 用于路径检查的最小夹具")
        self.write(key,self.text(key).replace("| - | 首次登记","| src/demo.py | 首次登记"))
        self.state("已完成","--evidence",ev,task="T-004")
        self.command("check-project","--strict")
        (self.project/"src/demo.py").unlink()
        self.command("check-project",ok=False)

    def test_requirements_flag_and_path_safety(self):
        self.init()
        before=self.snapshot()
        args=["--id","4","--title","保存","--goal","存档数据","--accept","读取一致","--apply"]
        self.command("add-feature",*args,"--prototype","../outside.html",ok=False)
        self.assertEqual(self.snapshot(),before)
        config=json.loads(self.text("project.yaml"))
        config["development"]["prototype_required"]=True
        config["development"]["api_document_required"]=True
        self.write("project.yaml", json.dumps(config))
        self.command("add-feature",*args)
        check=self.command("check-project")
        self.assertIn("prototype_required",check)
        self.assertIn("api_document_required",check)

    def test_symlink_refused(self):
        self.init()
        out=self.work/"外部"
        out.mkdir()
        try:
            (self.project/"ai/archive/external").symlink_to(out,target_is_directory=True)
        except OSError as e:
            self.skipTest("当前系统不能创建链接："+str(e))
        self.command("generate-context","--output","ai/archive/external/copy.md",ok=False)
        self.assertFalse((out/"copy.md").exists())

    def test_motherboard_guard(self):
        self.command("update-task","T-001","--state","进行中","--owner","测试",
                     "--next","验证母版保护",root=ROOT,ok=False)

    def test_all_example_profiles(self):
        profiles = sorted((ROOT/"examples").glob("*.yaml"))
        self.assertEqual(len(profiles),5)
        for path in profiles:
            target=self.work/path.stem
            self.command("init-project","--config",path,"--target",target,"--apply",root=ROOT)
            self.assertEqual(json.loads((target/"project.yaml").read_text(encoding="utf-8")),
                             json.loads(path.read_text(encoding="utf-8")))
            self.command("check-project",root=target)
            self.command("generate-context",root=target)

    def test_invalid_assessment_does_not_complete(self):
        self.init()
        self.state("进行中")
        self.state("待验收")
        rel=self.handoff()
        self.write(rel,self.text(rel).replace("QA-001","QA-0010"))
        self.state("已完成","--evidence",rel,ok=False)
        self.assertEqual(self.progress()["总览"]["状态"]["待验收"],1)

    def test_unknown_dependency_is_rejected(self):
        self.init()
        before=self.snapshot()
        self.command("add-feature","--id","8","--title","重复预约","--goal","避免冲突",
                     "--accept","仅一单成功","--depends","T-999","--apply",ok=False)
        self.assertEqual(before,self.snapshot())

    def test_merge_suggestions_can_be_reviewed(self):
        self.write("README.md","原始项目文档")
        self.init(mode="adopt")
        self.assertTrue((self.project/".ai-template/merge/README.md.suggestion.md").is_file())
        self.assertEqual(self.text("README.md"),"原始项目文档")
        self.assertIn("合并建议",self.command("check-project"))

    def test_duplicate_number_and_missing_header(self):
        self.init()
        body=self.text(BOARD)
        self.write(BOARD,body.replace("| T-003 |","| T-002 |"))
        self.command("check-project",ok=False)
        self.write(BOARD,body.replace("| 验收 |","| 自定义 |"))
        self.command("check-project",ok=False)

if __name__ == "__main__":
    unittest.main()
