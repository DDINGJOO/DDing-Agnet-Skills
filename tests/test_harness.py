"""Exercise the portable CLI from an unrelated working directory."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ASSETS = Path(__file__).resolve().parents[1] / "runtime/writing-harness/assets"


class HarnessTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.work = self.root / "글 모음"
        self.work.mkdir()
        self.run_dir = self.root / "기록"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(HOME=str(self.root), GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        self.script = ASSETS / "harness.py"

    def cli(self, *args, rc=0):
        proc = subprocess.run([sys.executable, "-I", self.script, *args],
                              cwd=self.work, env=self.env, text=True, capture_output=True)
        self.assertEqual(proc.returncode, rc, proc.stdout + proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        return proc.stdout + proc.stderr

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.work, env=self.env, check=True, capture_output=True)

    def register(self, path, *args, mode="review", key="post", rc=0):
        return self.cli("init", self.run_dir, "--id", key, "--mode", mode, "--post", path,
                        *args, rc=rc)

    def test_installed_paths_without_git(self):
        installed = self.root / "install" / "writing-harness"
        shutil.copytree(ASSETS, installed / "assets")
        link = self.root / "skill"
        link.symlink_to(installed, target_is_directory=True)
        self.script = link / "assets/harness.py"
        self.env["PATH"] = ""
        post = self.work / "메모.MD"
        post.write_text("표본")
        (self.work / "근거.txt").write_text("자료")
        self.register(post.name, "--evidence", "근거.txt", "--evidence", "https://example.org/",
                      "--diagnosis", "근거.txt", "--note", "편집 메모", mode="revise")
        data = json.loads((self.run_dir / "args.json").read_text())
        self.assertEqual(data["skill"], str(installed))
        self.assertEqual(data["root"], str(self.work))
        item, = data["posts"]
        self.assertEqual(item["figures"], "off")
        self.assertEqual(item["path"], str(post))
        self.assertEqual(item["evidence"], [str(self.work / "근거.txt"), "https://example.org/"])
        self.assertEqual(item["diagnosis"], str(self.work / "근거.txt"))
        self.assertEqual(item["note"], "편집 메모")
        self.assertEqual((self.run_dir / "post/v1.MD").read_text(), "표본")
        self.assertEqual(self.cli("text", post).strip(), "표본")
        self.cli("check", post)

    def test_validation_and_new_post(self):
        post = self.work / "draft.html"
        self.register(post, mode="new", rc=1)
        self.register(post, "--topic", "질문", "--evidence", "http-missing", mode="new", rc=1)
        self.register(post, mode="probe", rc=1)
        self.register(post, "--topic", "질문", "--evidence", "https://example.org",
                      "--no-figures", mode="new")
        self.assertFalse(post.exists())
        self.assertEqual(json.loads((self.run_dir / "args.json").read_text())["posts"][0]["figures"], "off")
        post.write_text("<p>이미 작성됨</p>")
        self.register(post, "--topic", "새 글", "--evidence", post, mode="new", key="dup", rc=1)
        self.register(post, key="../other", rc=1)

    def test_unique_registration_limit_and_freeze(self):
        posts = [self.work / f"post-{i}.md" for i in range(11)]
        for path in posts:
            path.write_text("첫 원고")
        self.register(posts[0])
        self.register(posts[1], rc=1)
        alias = self.work / "alias.md"
        alias.symlink_to(posts[0])
        self.register(alias, key="duplicate", rc=1)
        for i in range(1, 10):
            self.register(posts[i], key=f"topic-{i}")
        self.register(posts[10], key="eleventh", rc=1)
        args = self.run_dir / "args.json"
        self.assertEqual(len(json.loads(args.read_text())["posts"]), 10)
        for marker in ("codex-input.json", "result.json", "workflow-input.json", "jobs"):
            with self.subTest(marker=marker):
                folder = self.root / marker
                folder.mkdir()
                (folder / marker).touch()
                self.cli("init", folder, "--id", "fresh", "--mode", "probe", "--post", posts[0], rc=1)
                self.assertFalse((folder / "args.json").exists())

    def test_snapshots_logs_and_figure_base(self):
        post = self.work / "post.htm"
        post.write_text("<h2>제목</h2><p>3 &amp; 4</p><svg><text>제외</text></svg>")
        self.register(post, mode="figures")
        self.assertEqual(self.cli("text", post).strip(), "## 제목\n3 & 4[그림]")
        folder = self.run_dir / "post"
        self.cli("snapshot", post, folder)
        self.assertFalse((folder / "v2.htm").exists())
        self.cli("figbase", post, folder)
        post.write_text("<p>다음 판</p>")
        self.cli("figbase", post, folder)
        self.assertEqual((folder / "before-fig.html").read_bytes(), (folder / "v1.htm").read_bytes())
        (folder / "view.htm").touch()
        (folder / "v3.htm").write_text("세 번째")
        self.cli("snapshot", post, folder)
        self.assertEqual((folder / "v4.htm").read_bytes(), post.read_bytes())
        self.assertEqual((folder / "v3.htm").read_text(), "세 번째")
        report = self.run_dir / "result.json"
        data = [{"id": "post", "status": "probed", "mode": "probe", "rounds": [],
                 "critics": [{"who": "독자", "verdict": "근거 부족", "issues": []}],
                 "score1": {"valid": True, "axis": dict(S=4, E=1, W=5, O=4), "sum": 14, "pass": False}}]
        report.write_text(json.dumps({"result": json.dumps(data)}))
        self.cli("log", report, self.run_dir)
        self.assertIn("근거 부족", (folder / "2-critique.md").read_text())
        self.assertIn("| 14 | 미달 |", (folder / "3-eval.md").read_text())
        data[0]["id"] = "../escaped"
        report.write_text(json.dumps(data))
        self.cli("log", report, self.run_dir, rc=1)
        self.assertFalse((self.root / "escaped").exists())

    def test_html_and_markdown_with_and_without_git(self):
        for repo in (False, True):
            if repo:
                self.git("init", "-q")
            for ext, protected in ((".markdown", "```py\nprint(42)\n```"),
                                   (".htm", '<style media="screen">b{color:red}</style><pre>42</pre>'),
                                   (".html", '<nav>42</nav><svg></svg>'),
                                   (".HTML", '<div class="obsv-code"><div>42</div></div>')):
                with self.subTest(repo=repo, ext=ext):
                    post = self.work / f"문서 [{repo}] {ext.isupper()}{ext}"
                    post.write_text(protected + "\n본문")
                    self.cli("check", post)
                    if repo:
                        self.git("add", "--", post.name)
                        self.cli("check", post)
                        self.git("-c", "user.name=Tester", "-c", "user.email=test@example.org",
                                 "commit", "-qm", "baseline")
                    base = self.root / "baseline"
                    base.write_bytes(post.read_bytes())
                    post.write_text(protected + "\n다른 문장")
                    self.cli("check", post)
                    post.write_text(post.read_text().replace("42", "99"))
                    self.assertIn("보존", self.cli("check", post, "--base", base, rc=1))
                    if repo:
                        self.assertIn("보존", self.cli("check", post, rc=1))

    def test_check_stops_on_invalid_input(self):
        for ext, content in ((".html", "<p>누락"), (".htm", "<section><b>불일치</section></b>"),
                             (".md", "~~~sh\n잘못된 코드 블록"), (".md", "연락처 test@example.org"),
                             (".md", ""), (".html", " ")):
            with self.subTest(content=content):
                post = self.work / ("원고" + ext)
                post.write_text(content)
                self.cli("check", post, rc=1)
        post.write_text("<p>정상</p>")
        self.cli("check", post, "--base", "missing", rc=2)
        self.cli("figs", post, self.run_dir, rc=2)

    def test_masked_values_remain_private(self):
        post = self.work / "draft.md"
        post.write_text("test@example.org private-phrase")
        config = self.root / ".config"
        config.mkdir(exist_ok=True)
        (config / "blog-mask.txt").write_text("private-phrase=REDACTED")
        output = self.cli("check", post, rc=1)
        self.assertIn("이메일", output)
        self.assertIn("[조직]", output)
        self.assertNotIn("test@example.org", output)
        self.assertNotIn("private-phrase", output)

    def test_first_figure_style(self):
        old, post = self.work / "old.html", self.work / "post.html"
        old.write_text("<p>글</p>")
        svg = (ASSETS.parent / "references/figure-examples/steps.svg").read_text()
        kit = (ASSETS / "fm-kit.css").read_text()
        for extra, rc in [("", 2), ("body{color:red}", 1)]:
            post.write_text(f"<style>{kit}{extra}</style>{old.read_text()}{svg}")
            proc = subprocess.run([sys.executable, "-I", "-S", ASSETS / "fig-check.py", post,
                "--id", "post", "--base", old, "--out", self.run_dir, "--no-shots"],
                cwd=self.work, env=self.env, text=True, capture_output=True)
            self.assertEqual(proc.returncode, rc, proc.stdout + proc.stderr)
            if rc == 2:
                self.assertIn("Playwright", proc.stderr)


if __name__ == "__main__":
    unittest.main()
