"""크롬으로 PDF 를 만들고 쪽수를 센다."""
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

CANDIDATES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
              "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Chromium.app/Contents/MacOS/Chromium")


class Browser:
    def __init__(self, path=None):
        self.path = next(filter(None, map(shutil.which, [path] if path else CANDIDATES)), None)

    def pdf(self, page, out):
        """만들었으면 True. 실패했을 때 전에 만든 파일을 새 결과로 착각하지 않게 임시 파일을 거친다."""
        if not self.path:
            return False
        with tempfile.TemporaryDirectory() as t:
            made = Path(t) / "page.pdf"
            try:
                subprocess.run([self.path, "--headless=new", "--disable-gpu", f"--user-data-dir={t}/profile", "--no-first-run",
                                "--no-pdf-header-footer", f"--print-to-pdf={made}", Path(page).resolve().as_uri()],
                               capture_output=True, timeout=90)
            except (OSError, subprocess.TimeoutExpired):
                return False
            if not made.is_file():
                return False
            shutil.copyfile(made, out)
            return True

    def pages(self, page):
        """쪽수. 셀 수 없으면 None"""
        if not shutil.which("pdfinfo"):
            return None
        with tempfile.TemporaryDirectory() as t:
            out = Path(t) / "count.pdf"
            if not self.pdf(page, out):
                return None
            r = subprocess.run(["pdfinfo", str(out)], capture_output=True, text=True)
            m = re.search(r"Pages:\s+(\d+)", r.stdout)
            return int(m[1]) if m else None
