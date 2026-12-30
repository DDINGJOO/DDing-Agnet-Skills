import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts/skills.py"


class Installation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="skills test ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.remote = self.root / "remote"
        self.remote.mkdir()
        self.home = self.root / "first"
        self.settings = self.home / ".claude/settings.json"
        self.codex = self.home / "custom codex/hooks.json"
        self.dest = self.home / ".agents/skills"
        self.other = self.home / ".claude/skills"
        self.env = dict(PATH=os.environ["PATH"], HOME=str(self.home),
                        CODEX_HOME=str(self.codex.parent), GIT_CONFIG_NOSYSTEM="1")
        self.git("init", "-q", "-b", "main")
        self.skill("tools", "sample")
        self.commit()

    def git(self, *args):
        return subprocess.check_output(["git", "-c", "user.name=Test", "-c",
            "user.email=test@example.invalid", *args], cwd=self.remote, env=self.env)

    def skill(self, category, name):
        folder = self.remote / "skills" / category / name
        folder.mkdir(parents=True)
        path = folder / "SKILL.md"
        path.write_text(f"---\nname: {name}\ndescription: A test skill\n---\nOriginal\n")
        return path

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-qm", "sample")

    def cli(self, *args, fail=False, env=None):
        if args[0] == "install":
            args += ("--source", str(self.remote))
            if not (self.remote / "runtime").exists():
                args += ("--docs-only",)
        result = subprocess.run([sys.executable, "-I", SCRIPT, *args], cwd=self.root,
                                env=env or self.env, capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, not fail, result.stderr + result.stdout)
        return result.stdout

    def test_two_machines_hooks_and_removal(self):
        previous = {"other": "보존", "hooks": {"SessionStart": [{"matcher": "resume", "hooks": []}]}}
        self.settings.parent.mkdir(parents=True)
        self.settings.write_text(json.dumps(previous))
        self.cli("install")
        self.cli("install")
        self.assertEqual(len(json.loads(self.settings.read_text())["hooks"]["SessionStart"]), 2)
        command = json.loads(self.codex.read_text())["hooks"]["SessionStart"][0]["hooks"][0]["command"]
        self.assertTrue((self.dest / "sample").samefile(self.other / "sample"))
        second = self.root / "second"
        env = dict(self.env, HOME=str(second), CODEX_HOME=str(second / ".codex"))
        self.cli("install", "--agent", "codex", "--manual", env=env)
        self.assertFalse((second / ".claude").exists())
        self.assertFalse((second / ".codex/hooks.json").exists())
        path = self.remote / "skills/tools/sample/SKILL.md"
        path.write_text(path.read_text().replace("Original", "Updated"))
        self.skill("other", "more")
        self.commit()
        subprocess.run(command, shell=True, env=self.env, cwd=self.root, check=True)
        self.assertIn("Updated", (self.other / "sample/SKILL.md").read_text())
        self.assertTrue((self.dest / "more").exists())
        self.assertIn("Original", (second / ".agents/skills/sample/SKILL.md").read_text())
        self.cli("sync", env=env)
        self.assertEqual((self.dest / "sample/SKILL.md").read_bytes(),
                         (second / ".agents/skills/sample/SKILL.md").read_bytes())
        shutil.rmtree(path.parent)
        self.commit()
        self.cli("sync")
        self.assertFalse((self.dest / "sample").is_symlink())
        self.cli("uninstall")
        self.assertFalse((self.other / "more").is_symlink())
        self.assertEqual(json.loads(self.settings.read_text()), previous)

    def test_new_name_conflict_preserves_all_old_links(self):
        self.cli("install")
        original = (self.dest / "sample").resolve()
        self.skill("tools", "taken")
        self.skill("tools", "other")
        self.commit()
        (self.other / "taken").mkdir()
        self.cli("sync", fail=True)
        self.assertEqual(original, (self.dest / "sample").resolve())
        self.assertFalse((self.dest / "other").is_symlink())
        self.cli("uninstall")
        self.assertTrue((self.other / "taken").is_dir())

    def test_bad_releases_and_offline_keep_previous(self):
        self.cli("install")
        old = self.cli("status")
        duplicate = self.skill("different", "sample")
        self.commit()
        self.cli("sync", fail=True)
        duplicate.unlink()
        bad = self.skill("another", "bad")
        bad.write_text("no metadata")
        self.commit()
        self.cli("sync", fail=True)
        bad.unlink()
        bad.symlink_to("/tmp/never-read-this")
        self.commit()
        self.cli("sync", fail=True)
        self.remote.rename(self.root / "offline")
        self.cli("sync", fail=True)
        self.cli("hook")
        self.assertEqual(old, self.cli("status"))

    def test_dry_run_and_bad_settings(self):
        self.cli("install", "--dry-run")
        self.assertFalse(self.home.exists())
        self.settings.parent.mkdir(parents=True)
        self.settings.write_text("broken")
        self.cli("install", fail=True)
        self.assertFalse(self.dest.exists())
        self.assertFalse(self.codex.exists())
        self.assertEqual(self.settings.read_text(), "broken")

    def test_shared_target_and_changed_environment(self):
        custom = self.home / "custom claude"
        custom.mkdir(parents=True)
        self.dest.parent.mkdir()
        self.dest.symlink_to(custom / "skills")
        self.cli("install", env=dict(self.env, CLAUDE_CONFIG_DIR=str(custom)))
        self.cli("status")
        self.assertTrue((custom / "skills/sample").samefile(self.dest / "sample"))
        self.cli("uninstall")
        self.assertFalse((custom / "skills/sample").is_symlink())
        self.assertTrue(self.dest.is_symlink())
        self.assertEqual(json.loads((custom / "settings.json").read_text()), {})

    def test_missing_release_file_detected(self):
        self.cli("install")
        (self.dest / "sample/SKILL.md").unlink()
        self.cli("status", fail=True)

    def test_home_link_is_allowed_but_linked_runtime_is_rejected(self):
        self.home.mkdir()
        alias = self.root / "home link"
        alias.symlink_to(self.home, target_is_directory=True)
        self.env["HOME"] = str(alias)
        runtime = self.remote / "runtime"
        code = runtime / "sample/tool.py"
        code.parent.mkdir(parents=True)
        code.write_text("# original")
        (runtime / "manifest.json").write_text(json.dumps({"sample": ["tool.py"]}))
        self.commit()
        self.cli("install")
        code.rename(code.with_name("other.py"))
        code.symlink_to("other.py")
        self.commit()
        self.cli("sync", fail=True)
        self.assertEqual((self.dest / "sample/tool.py").read_text(), "# original")

    def test_docs_only_then_default_runtime_persists_across_sync(self):
        runtime = self.remote / "runtime"
        code = runtime / "sample/assets/runner.py"
        code.parent.mkdir(parents=True)
        marker = self.root / "ran"
        code.write_text(f"open({str(marker)!r}, 'w').close()")
        manifest = runtime / "manifest.json"
        manifest.write_text(json.dumps({"sample": ["assets/runner.py"]}))
        self.commit()
        self.cli("install", "--docs-only")
        installed = self.dest / "sample/assets/runner.py"
        self.assertFalse(installed.exists())
        self.cli("install")
        self.assertEqual(installed.read_bytes(), code.read_bytes())
        self.assertFalse(marker.exists())
        code.write_text("# changed")
        self.commit()
        self.cli("hook")
        self.assertEqual(installed.read_text(), "# changed")
        for invalid in ("../runner.py", "/tmp/script.py", "assets/not-here.py"):
            manifest.write_text(json.dumps({"sample": [invalid]}))
            self.commit()
            self.cli("sync", fail=True)
            self.assertEqual(installed.read_text(), "# changed")

    def test_installed_harness_from_another_directory(self):
        for folder in ("skills", "runtime"):
            shutil.copytree(REPO / folder, self.remote / folder, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("__pycache__", ".DS_Store"))
        self.commit()
        self.cli("install")
        assets = self.dest / "writing-harness/assets"
        post = self.root / "독립 원고.md"
        post.write_text("# 제목\n\n독립 실행 시험입니다.\n")
        run = self.root / "replay"
        def command(*args):
            return subprocess.check_output(args, cwd=self.root, env=self.env)
        command(sys.executable, assets / "harness.py", "init", run,
                "--id", "first", "--mode", "probe", "--post", post)
        saved = Path(json.loads((run / "args.json").read_text())["skill"])
        self.assertTrue(saved.samefile(assets.parent))
        first = json.loads(command("node", assets / "codex.mjs", run))
        self.assertEqual(len(first["pending"]), 4)
        self.assertFalse((run / "result.json").exists())
        self.assertTrue((assets / "revise-check.py").is_file())
        self.assertTrue((saved / "references/rubric.md").is_file())
        self.skill("tools", "another")
        self.commit()
        self.cli("sync")
        self.assertFalse(saved.samefile(assets.parent))
        self.assertEqual(first, json.loads(command("node", saved / "assets/codex.mjs", run)))
