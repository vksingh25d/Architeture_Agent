"""Judges an uploaded HTML or Markdown standard the way a browser would show it. Markdown is rendered by markdown-it with raw HTML kept;
HTML goes through html5lib, a full HTML5 parser run with scripting on, and each start tag is judged as its tokenizer emits it (entity-decoded,
first duplicate attribute kept), so comments, raw-text elements, code blocks and escaped text never count. Run as a module, it reads a file
on stdin and prints 1 (active content) or 0, which lets the server check uploads in a child process."""

import asyncio
import re
import sys
from pathlib import Path

import html5lib
from html5lib.constants import tokenTypes
from markdown_it import MarkdownIt

SCAN_TIMEOUT_SECONDS = 10.0
ACTIVE_ELEMENTS = {"script", "iframe", "frame", "frameset", "object", "embed", "applet", "base", "form", "portal"}
URL_ATTRS = {"href", "src", "action", "formaction", "xlink:href", "data", "poster", "background", "codebase", "srcset", "ping"}
ANIMATION = {"animate", "set", "animatemotion", "animatetransform"}
IMAGE_ELEMENTS = {"img", "image", "source"}
RASTER = ("data:image/png", "data:image/jpeg", "data:image/jpg", "data:image/gif", "data:image/webp", "data:image/bmp", "data:image/avif")
_START = {tokenTypes["StartTag"], tokenTypes["EmptyTag"]}
_MD = MarkdownIt("commonmark", {"html": True})
_MD.validateLink = lambda url: True  # keep every link so the HTML check judges it
_SLOTS = asyncio.Semaphore(4)
_BACKEND_DIR = Path(__file__).resolve().parents[2]


class ScanTimeout(Exception):
    """The file could not be judged within SCAN_TIMEOUT_SECONDS."""


def decode(data: bytes) -> str:
    """UTF-16 files (with or without a BOM) must be read as UTF-16, or their tags hide behind null bytes."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "ignore")
    head = data[:400]
    if head.count(0) > len(head) // 4:
        return data.decode("utf-16-le" if head[1::2].count(0) > head[0::2].count(0) else "utf-16-be", "ignore")
    return data.decode("utf-8-sig", "ignore")


def _unsafe_url(value: str, image: bool = False) -> bool:
    """javascript:/vbscript: targets and data: documents run code; an image may still show any data: image, since images cannot run scripts."""
    v = re.sub(r"[\x00-\x20]+", "", value).lower()
    if v.startswith(("javascript:", "vbscript:")):
        return True
    return v.startswith("data:") and not v.startswith("data:image/" if image else RASTER)


def _active_tag(tag: str, attrs: dict) -> bool:
    a = {str(k).lower(): v or "" for k, v in attrs.items()}
    image = tag in IMAGE_ELEMENTS
    return (
        tag in ACTIVE_ELEMENTS
        or any(k.startswith("on") for k in a)
        or (tag == "meta" and a.get("http-equiv", "").strip().lower() == "refresh")
        or any(_unsafe_url(u, image) for k in URL_ATTRS & a.keys() for u in (a[k].split(",") if k == "srcset" else [a[k]]))
        or (tag in ANIMATION and any(_unsafe_url(u) for k in ("to", "from", "by", "values") for u in a.get(k, "").split(";")))
    )


class _Tokens:
    """Hands the parser its tokens unchanged, judging each start tag on the way; the tree builder still switches the tokenizer's states."""

    def __init__(self, inner, verdict: list[bool]) -> None:
        object.__setattr__(self, "_inner", inner)
        object.__setattr__(self, "_verdict", verdict)

    def __iter__(self):
        for token in self._inner:
            if token["type"] in _START and not self._verdict[0]:
                self._verdict[0] = _active_tag(token["name"], token["data"])
            yield token

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def __setattr__(self, name, value) -> None:
        setattr(self._inner, name, value)


class _Parser(html5lib.HTMLParser):
    def __init__(self) -> None:
        super().__init__(namespaceHTMLElements=False)
        self.verdict = [False]

    def mainLoop(self) -> None:
        if not isinstance(self.tokenizer, _Tokens):
            self.tokenizer = _Tokens(self.tokenizer, self.verdict)
        super().mainLoop()


def _html_active(doc: str | bytes) -> bool:
    parser = _Parser()
    parser.parse(doc, scripting=True)
    return parser.verdict[0]


def active_content(data: bytes, markdown: bool = False) -> bool:
    """HTML is judged both as the browser would sniff its bytes (BOM, <meta charset>) and as decoded text; either finding counts."""
    if markdown:
        return _html_active(_MD.render(decode(data)))
    return _html_active(data) or _html_active(decode(data))


async def has_active_content(data: bytes, markdown: bool = False) -> bool:
    """Checks in a child process so a pathological file cannot stall the server; one that cannot be judged in time raises ScanTimeout."""
    async with _SLOTS:
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "app.document_processing.active_content",
            *(["--markdown"] if markdown else []),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            cwd=_BACKEND_DIR,
        )
        try:
            out, _ = await asyncio.wait_for(proc.communicate(data), SCAN_TIMEOUT_SECONDS)
        except TimeoutError:
            proc.kill()
            await proc.wait()
            raise ScanTimeout from None
    return out.strip() != b"0"


if __name__ == "__main__":
    sys.stdout.write("1" if active_content(sys.stdin.buffer.read(), "--markdown" in sys.argv[1:]) else "0")
