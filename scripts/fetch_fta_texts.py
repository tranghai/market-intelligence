"""Download the rules-of-origin circulars that have a text layer into data/docs/fta.

  python scripts/fetch_fta_texts.py                 # registry/fta_sources.yaml -> data/docs/fta
  python scripts/fetch_fta_texts.py --only RCEP     # names containing RCEP

For each text: a file already there under that name which passes the checks is kept. Otherwise each url
is tried in turn, one request each, and the file is kept only if it passes the checks in the YAML file.
Web pages are saved as .txt from the "Số: .../TT-BCT" line on, without the site's menus. Word 97 files
(.doc) are saved as .docx through Microsoft Word when it is installed.
Files in the folder with no readable text (scans) are moved to data/docs/fta_scan, never deleted.
sources.txt gets one "file|address" line per text; other lines stay, the old file is kept as sources.bak.
Exit code 0 when every text is in place, 2 when some are missing.
"""
from __future__ import annotations

import argparse
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import yaml

from mi.data_pipeline.infrastructure.parsing.text import CONTENT_TYPES, extract
from mi.shared.domain.legal import doc_number_of

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) market-intelligence/0.1 (one-off download of public legal texts)"
MAX_BYTES = 60_000_000


def text_of(path: Path) -> str:
    try:
        return "\n".join(extract(path.read_bytes(), path.name).pages)
    except Exception:  # noqa: BLE001 - an unreadable file has no text
        return ""


def articles(text: str) -> int:
    """n when "Điều 1." to "Điều n." all start a line."""
    nums = {int(m) for m in re.findall(r"(?m)^[\W_]*Điều\s+(\d{1,3})\s*[.:]", unicodedata.normalize("NFC", text))}
    n = 0
    while n + 1 in nums:
        n += 1
    return n


def problem(path: Path, want: dict[str, Any]) -> str | None:
    """Why this file is not the wanted text, or None."""
    text = text_of(path)
    n = len(re.sub(r"\s+", " ", text))
    if n < 200:
        return "không có chữ (bản scan)"
    if n < want.get("min_chars", 0):
        return f"chỉ có {n} ký tự, cần ít nhất {want['min_chars']}"
    num = doc_number_of(text, path.name)
    if num != want["doc_number"]:
        return f"đọc ra số {num}, cần {want['doc_number']}"
    if articles(text) < want.get("min_articles", 0):
        return f"chỉ liền mạch đến Điều {articles(text)}, cần Điều {want['min_articles']}"
    return None


def download(url: str) -> bytes:
    url = urllib.parse.quote(url, safe=":/?&=%~+,;@!$'()*#")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
        with urllib.request.urlopen(req, timeout=90) as r:
            return r.read(MAX_BYTES)
    except (ssl.SSLError, urllib.error.URLError) as exc:
        # Some .gov.vn sites send an incomplete certificate chain; curl on Windows completes it
        # from the system store and still checks the certificate.
        if isinstance(exc, urllib.error.HTTPError) or "SSL" not in str(exc).upper() or not shutil.which("curl"):
            raise
        out = subprocess.run(["curl", "-fsSL", "--max-time", "90", "-A", UA, url], capture_output=True)
        if out.returncode:
            raise RuntimeError(f"curl: {out.stderr.decode(errors='replace').strip()}") from exc
        return out.stdout[:MAX_BYTES]


def word_to_docx(src: Path, dst: Path) -> None:
    try:
        import win32com.client
    except ImportError as exc:
        raise RuntimeError("file Word 97 (.doc): cần Microsoft Word để đổi sang .docx") from exc
    try:
        word = win32com.client.DispatchEx("Word.Application")
    except Exception as exc:
        raise RuntimeError("file Word 97 (.doc): máy không có Microsoft Word") from exc
    try:
        word.Visible = False
        word.DisplayAlerts = 0
        word.AutomationSecurity = 3                       # never run macros from the file
        doc = word.Documents.Open(str(src.resolve()), ReadOnly=True, AddToRecentFiles=False)
        doc.SaveAs2(str(dst.resolve()), FileFormat=16)    # .docx
        doc.Close(False)
    finally:
        word.Quit()


def save(body: bytes, name: str, doc_number: str, tmp: Path) -> Path:
    """Write the download in a form the document loader reads, and return its path."""
    if body[:5] == b"%PDF-":
        out = tmp / f"{name}.pdf"
        out.write_bytes(body)
    elif body[:2] == b"PK":
        out = tmp / f"{name}.docx"
        out.write_bytes(body)
    elif body[:4] == b"\xd0\xcf\x11\xe0":
        src = tmp / f"{name}.doc"
        src.write_bytes(body)
        out = tmp / f"{name}.docx"
        word_to_docx(src, out)
    elif b"<html" in body[:5000].lower() or b"<!doctype" in body[:5000].lower():
        page = unicodedata.normalize("NFC", "\n".join(extract(body, "page.html", "text/html").pages))
        m = re.search(r"Số\s*:\s*" + re.escape(doc_number), page)
        if not m:
            raise RuntimeError(f"trang web không có dòng Số: {doc_number}")
        out = tmp / f"{name}.txt"
        out.write_text(page[m.start():], encoding="utf-8")
    else:
        raise RuntimeError("không phải PDF, Word hay trang web")
    return out


def read_sources(path: Path) -> dict[str, str]:
    urls = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            name, sep, url = re.sub(r"^[-*]\s+", "", line.strip()).partition("|")
            if sep and name.strip():
                urls[name.strip()] = url.strip()
    return urls


def main(argv: list[str] | None = None) -> int:  # noqa: C901 - to be split
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", type=Path, default=Path("data/docs/fta"))
    ap.add_argument("--list", type=Path, default=Path("registry/fta_sources.yaml"))
    ap.add_argument("--only", help="names containing this")
    args = ap.parse_args(argv)
    folder: Path = args.dir
    folder.mkdir(parents=True, exist_ok=True)
    wants = [w for w in yaml.safe_load(args.list.read_text(encoding="utf-8"))["texts"]
             if not args.only or args.only.lower() in w["name"].lower()]

    scans = folder.with_name(folder.name + "_scan")
    for f in sorted(folder.iterdir()):
        if f.suffix.lower() == ".pdf" and len(text_of(f).strip()) < 200:
            scans.mkdir(exist_ok=True)
            target, i = scans / f.name, 1
            while target.exists():
                target, i = scans / f"{f.stem}_{i}{f.suffix}", i + 1
            shutil.move(str(f), str(target))
            print(f"SCAN     {f.name}: không có chữ, chuyển sang {scans}")

    src_file = folder / "sources.txt"
    urls = read_sources(src_file)
    before = dict(urls)
    missing = 0
    for w in wants:
        have = [f for f in folder.glob(w["name"] + ".*") if f.suffix.lower() in CONTENT_TYPES and not problem(f, w)]
        if have:
            print(f"ĐÃ CÓ    {have[0].name}")
            urls.setdefault(have[0].name, w["urls"][0])
            continue
        for url in w["urls"]:
            with tempfile.TemporaryDirectory() as t:
                try:
                    got = save(download(url), w["name"], w["doc_number"], Path(t))
                    why = problem(got, w)
                    if why:
                        raise RuntimeError(why)
                except Exception as exc:  # noqa: BLE001 - try the next address
                    print(f"  bỏ qua {url[:95]}: {str(exc)[:160]}")
                    continue
                target = folder / got.name
                shutil.copyfile(got, target)
            urls[target.name] = w.get("cite_url") or urllib.parse.quote(url, safe=":/?&=%~+,;@!$'()*#")
            text = text_of(target)
            print(f"TẢI XONG {target.name}: {len(text):,} ký tự, đến Điều {articles(text)}")
            break
        else:
            missing += 1
            print(f"THIẾU    {w['name']} ({w['doc_number']})")

    urls = {n: u for n, u in urls.items() if (folder / n).exists()}
    if urls != before:
        if src_file.exists():
            shutil.copyfile(src_file, folder / "sources.bak")
        src_file.write_text("".join(f"{n}|{u}\n" for n, u in urls.items()), encoding="utf-8")
    print(f"\n{len(wants) - missing}/{len(wants)} văn bản sẵn sàng trong {folder}")
    return 2 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
