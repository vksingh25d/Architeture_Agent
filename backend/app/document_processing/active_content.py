"""Judges an uploaded HTML or Markdown standard the way a browser would show it. Markdown is rendered by cmark, the CommonMark reference
implementation, with raw HTML kept; HTML goes through lexbor, an HTML5 parser that builds the same tree a browser does, and every element's
attributes are judged after entity decoding, with the first of any duplicate kept. <noscript> is read as raw text, as a browser with scripting
on reads it. Comments, raw-text elements, code blocks and escaped text never count. Both parsers are C libraries, so a 20 MB file is checked
in seconds. Run as a module, it reads a file on stdin and prints 1 (active content) or 0, so the server checks uploads in a child process
with a time and memory limit."""

import asyncio
import re
import sys
import weakref
from collections import defaultdict
from pathlib import Path

import cmarkgfm
from cmarkgfm.cmark import Options
from selectolax.lexbor import LexborHTMLParser

SCAN_TIMEOUT_SECONDS = 10.0
SCAN_SECONDS_PER_MB = 1.0
SCAN_MEMORY_BYTES = 1536 * 1024 * 1024
MAX_SCANS = 4
ACTIVE_ELEMENTS = {"script", "iframe", "frame", "frameset", "object", "embed", "applet", "base", "form", "portal"}
URL_ATTRS = {"href", "src", "action", "formaction", "xlink:href", "data", "poster", "background", "codebase", "srcset", "ping"}
ANIMATION = {"animate", "set", "animatemotion", "animatetransform"}
IMAGE_ELEMENTS = {"img", "image", "source"}
RASTER = ("data:image/png", "data:image/jpeg", "data:image/jpg", "data:image/gif", "data:image/webp", "data:image/bmp", "data:image/avif")
_NOSCRIPT = re.compile(r"(</?)noscript(?=[\s/>]|$)", re.I)
_CHARSET = re.compile(rb"charset\s*=\s*[\"']?\s*([A-Za-z0-9_.:-]{2,40})", re.I)
_BACKEND_DIR = Path(__file__).resolve().parents[2]
_LIMITS: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


class ScanTooComplex(Exception):
    """The file could not be judged within the time or memory limit."""


def decode(data: bytes) -> str:
    """UTF-16 files (with or without a BOM) must be read as UTF-16, or their tags hide behind null bytes."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "ignore")
    head = data[:400]
    if head.count(0) > len(head) // 4:
        return data.decode("utf-16-le" if head[1::2].count(0) > head[0::2].count(0) else "utf-16-be", "ignore")
    return data.decode("utf-8-sig", "ignore")


# Labels, per the WHATWG Encoding Standard, of the multi-byte encodings a browser can read a page in. Every other encoding a page can declare
# is single-byte and keeps ASCII bytes as they are, so its tags read the same as in the default reading.
_MULTIBYTE = {
    **dict.fromkeys(("big5", "big5-hkscs", "cn-big5", "csbig5", "x-x-big5"), "big5hkscs"),
    **dict.fromkeys(("cseucpkdfmtjapanese", "euc-jp", "x-euc-jp"), "euc_jp"),
    **dict.fromkeys(("csiso2022jp", "iso-2022-jp"), "iso2022_jp"),
    **dict.fromkeys(("csshiftjis", "ms932", "ms_kanji", "shift-jis", "shift_jis", "sjis", "windows-31j", "x-sjis"), "cp932"),
    **dict.fromkeys(
        ("cseuckr", "csksc56011987", "euc-kr", "iso-ir-149", "korean", "ks_c_5601-1987", "ks_c_5601-1989", "ksc5601", "ksc_5601", "windows-949"), "cp949"
    ),
    **dict.fromkeys(("chinese", "csgb2312", "csiso58gb231280", "gb18030", "gb2312", "gb_2312", "gb_2312-80", "gbk", "iso-ir-58", "x-gbk"), "gb18030"),
}


def _readings(data: bytes) -> list[str]:
    """Every way a browser might decode the file: as read above, in each multi-byte encoding it declares, and as ISO-2022-JP when escape
    bytes appear, since browsers detect that encoding from them. There are only six such encodings, so every one declared is read and
    decoy labels cannot crowd one out."""
    texts = [decode(data)]
    labels = {m.group(1).decode().lower() for m in _CHARSET.finditer(data)}
    names = {_MULTIBYTE[label] for label in labels if label in _MULTIBYTE} | ({"iso2022_jp"} if b"\x1b" in data else set())
    for name in sorted(names):
        text = data.decode(name, "replace")
        if text not in texts:
            texts.append(text)
    return texts


def _unsafe_url(value: str, image: bool = False) -> bool:
    """javascript:/vbscript: targets and data: documents run code; an image may still show any data: image, since images cannot run scripts."""
    v = re.sub(r"[\x00-\x20]+", "", value).lower()
    if v.startswith(("javascript:", "vbscript:")):
        return True
    return v.startswith("data:") and not v.startswith("data:image/" if image else RASTER)


def _active_element(tag: str, attrs: dict) -> bool:
    a: dict[str, str] = {}
    for k, v in attrs.items():
        a.setdefault(k.lower(), v or "")
    image = tag in IMAGE_ELEMENTS or (tag == "link" and "icon" in a.get("rel", "").lower())
    return (
        tag in ACTIVE_ELEMENTS
        or any(k.startswith("on") for k in a)
        or (tag == "meta" and a.get("http-equiv", "").strip().lower() == "refresh")
        or any(_unsafe_url(u, image or k == "poster") for k in URL_ATTRS & a.keys() for u in (a[k].split(",") if k == "srcset" else [a[k]]))
        or (
            tag in ANIMATION
            and (
                a.get("attributename", "").strip().lower().startswith("on")
                or any(_unsafe_url(u) for k in ("to", "from", "by", "values") for u in a.get(k, "").split(";"))
            )
        )
    )


def _html_active(doc: str) -> bool:
    root = LexborHTMLParser(_NOSCRIPT.sub(r"\1xmp", doc)).root
    if root is None:
        return False
    for node in root.traverse():
        attrs = node.attributes
        tag = node.tag.lower()
        if (attrs or tag in ACTIVE_ELEMENTS) and _active_element(tag, attrs):
            return True
    return False


def active_content(data: bytes, markdown: bool = False) -> bool:
    if markdown:
        return _html_active(cmarkgfm.markdown_to_html(decode(data), options=Options.CMARK_OPT_UNSAFE))
    return any(_html_active(text) for text in _readings(data))


def _slots(user: str) -> tuple[asyncio.Semaphore, asyncio.Semaphore]:
    """At most MAX_SCANS checks run at once, and one per user, so one user's uploads cannot keep everyone else's waiting."""
    loop = asyncio.get_running_loop()
    if loop not in _LIMITS:
        _LIMITS[loop] = (asyncio.Semaphore(MAX_SCANS), defaultdict(lambda: asyncio.Semaphore(1)))
    total, per_user = _LIMITS[loop]
    return per_user[user], total


async def _run_child(data: bytes, markdown: bool, timeout: float) -> bytes:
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
        out, _ = await asyncio.wait_for(proc.communicate(data), timeout)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        raise ScanTooComplex from None
    if proc.returncode != 0 or out.strip() not in (b"0", b"1"):
        raise ScanTooComplex
    return out.strip()


async def has_active_content(data: bytes, markdown: bool = False, user: str = "") -> bool:
    """Checks in a child process so no file can stall the server; the time limit grows with the file's size."""
    own, total = _slots(user)
    async with own, total:
        out = await _run_child(data, markdown, SCAN_TIMEOUT_SECONDS + SCAN_SECONDS_PER_MB * len(data) / 1_048_576)
    return out == b"1"


if __name__ == "__main__":
    import resource

    resource.setrlimit(resource.RLIMIT_AS, (SCAN_MEMORY_BYTES, SCAN_MEMORY_BYTES))
    sys.stdout.write("1" if active_content(sys.stdin.buffer.read(), "--markdown" in sys.argv[1:]) else "0")
