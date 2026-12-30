"""한 쪽의 기계 검사. 검사는 (쪽, 처음 쪽)을 받아 (수준, 말)을 내는 함수나 객체다. 새 검사는 checklist() 에 더한다."""
import re

from page import Page, bare, visible
from render import Browser

FAIL, UNABLE, NOTE = "FAIL", "검사 불가", "알림"
SPOKEN = re.compile(r"그건|그게|뭘 |좀 |해요[.<]|거든요|[가-힣]죠[.,<]|네요[.<]|더라고요|하필|통째로|멀쩡|무너진|—")


class Banned:
    """정규식에 걸리는 말을 찾는다. hidden 이면 값을 화면에 옮기지 않는다."""

    def __init__(self, name, patterns, hidden=False):
        self.name, self.patterns, self.hidden = name, patterns, hidden

    def find(self, body):
        """태그까지 있는 원문과 화면에 보이는 글을 모두 본다. 태그나 &amp;, 줄바꿈으로 나뉜 말도 찾는다."""
        for pattern in self.patterns:
            seen = set()
            for text in (body, visible(body)):
                now = [m for m in pattern.finditer(text) if m[0] not in seen]
                seen |= {m[0] for m in now}
                for m in now:
                    yield "(값 숨김)" if self.hidden else f"…{bare(text[max(0, m.start() - 20):m.end() + 10])}…"

    def __call__(self, page, first):
        for around in self.find(page.body):
            yield FAIL, f"{self.name}: {around}"


def tags(page, first):
    for tag, (opened, closed) in page.tag_counts().items():
        if opened != closed:
            yield FAIL, f"태그 짝: <{tag}> {opened}개, </{tag}> {closed}개"


def formal(page, first):
    for m in re.finditer(r"[^.<>]*(?<!니)다\.", page.plain()):
        yield FAIL, f"격식체가 아닌 문장: {m[0].strip()[-50:]}"


def bold(page, first):
    found = page.bold()
    if len(found) > 3 or any(b.rstrip().endswith("다.") for b in found):
        yield FAIL, f"굵은 글씨는 셋까지, 문장 통째로는 안 된다: {found}"


def headings(page, first):
    found = page.headings()
    if sum(h.endswith("도록") for h in found) > 2:
        yield FAIL, f"소제목 모양이 되풀이된다(~도록): {found}"


def titles(page, first):
    found = page.titles()
    if len(set(found.values())) != 1 or not all(found.values()):
        yield FAIL, f"제목이 없거나 서로 다르다: {found}"


def numbers(page, first):
    if not first:
        return
    for word, changed in (("사라진", first.numbers() - page.numbers()), ("새로 생긴", page.numbers() - first.numbers())):
        if changed:
            yield NOTE, f"{word} 숫자: {', '.join(sorted(changed))} (이유를 댈 수 있어야 한다)"


class Fixed:
    """작업자가 고치지 않기로 한 곳. 사람이 그림을 고친 뒤 저장할 때만 그림의 차이를 알림으로 낮춘다."""

    def __init__(self, figures_edited):
        self.levels = {"svg": NOTE} if figures_edited else {}

    def __call__(self, page, first):
        now = page.fixed()
        for name, before in (first.fixed() if first else {}).items():
            if before != now[name]:
                yield self.levels.get(name, FAIL), f"{name} 가 처음 글과 다르다"


def secret(settings):
    return Banned("비밀값", settings.secrets, hidden=True)


def banned(settings):
    return [Banned("구어체나 금지 표현", [SPOKEN]), secret(settings), Banned("비공개 값이나 빼기로 한 말", settings.private)]


def checklist(settings, figures_edited):
    return [tags, *banned(settings), formal, bold, headings, titles, numbers, Fixed(figures_edited)]


def one_page(path, browser):
    n = browser.pages(path)
    if n is None:
        yield UNABLE, "쪽수를 세지 못했다. Chrome 이나 Chromium, pdfinfo(poppler)가 필요하다"
    elif n != 1:
        yield FAIL, f"한 쪽을 넘었다: {n}쪽"


def check(path, first, settings, figures_edited=False):
    """통과 0, 결함 1, 검사 불가 2"""
    if not path.is_file():
        print(FAIL, "글 파일이 없다:", path)
        return 1
    page, before = Page.read(path), Page.read(first) if first and first.is_file() else None
    found = [x for c in checklist(settings, figures_edited) for x in c(page, before)] + list(one_page(path, Browser(settings.browser)))
    for level, message in found:
        print(level, message)
    levels = {level for level, _ in found}
    rc = 1 if FAIL in levels else 2 if UNABLE in levels else 0
    print("통과 못 함" if rc else "통과")
    return rc


def before_start(source, settings, will_edit):
    """작업자를 부르기 전에 알 수 있는 문제. (등록을 멈출 것, 퇴고에서 고칠 것)을 낸다."""
    page = Page(source)
    fixed = "\n".join(block for name, blocks in page.fixed().items() if name != "style" for block in blocks)
    stop = [f"{secret(settings).name}: {x}" for x in secret(settings).find(source)]
    if will_edit:
        stop += [f"하네스가 고치지 않는 곳(그림·머리띠·footer)에 있다. {b.name}: {x}" for b in banned(settings) for x in b.find(fixed)]
    return stop, [f"{b.name}: {x}" for b in banned(settings) for x in b.find(page.body)]
