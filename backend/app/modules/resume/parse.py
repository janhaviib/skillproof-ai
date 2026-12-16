"""Turn an uploaded resume (PDF, DOCX or plain text) into text.

Everything happens in memory and nothing is written to disk or the database: a resume holds
personal data we have no reason to keep. Limits are tight on purpose (a resume is 1-3 pages),
so a hostile file can't cost much CPU or memory on a 512 MB host.
"""

import io
import re
import zipfile
from pathlib import PurePosixPath
from xml.etree import ElementTree

MAX_BYTES = 2 * 1024 * 1024
MAX_PAGES = 6
MAX_CHARS = 30_000
_DOCX_XML_LIMIT = 5 * 1024 * 1024  # uncompressed: guards against zip bombs
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class ResumeError(ValueError):
    """A file we can't use, with a message the user can act on."""

    def __init__(self, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.status = status


def extract_text(filename: str, data: bytes) -> str:
    if len(data) > MAX_BYTES:
        raise ResumeError(f"file is larger than {MAX_BYTES // (1024 * 1024)} MB", 413)
    suffix = PurePosixPath(filename.lower()).suffix
    if suffix == ".pdf":
        text = _pdf(data)
    elif suffix == ".docx":
        text = _docx(data)
    elif suffix in {".txt", ".md"}:
        text = data.decode("utf-8", errors="replace")
    else:
        raise ResumeError("upload a PDF, DOCX or plain text (.txt, .md) file", 415)
    text = _tidy(text)[:MAX_CHARS]
    if not text.strip():
        raise ResumeError("the file has no text in it")
    return text


def _pdf(data: bytes) -> str:
    from pypdf import PdfReader  # imported lazily: only resume uploads need it
    from pypdf.errors import PyPdfError

    try:
        reader = PdfReader(io.BytesIO(data))
        pages = [p.extract_text() or "" for p in reader.pages[:MAX_PAGES]]
    except (PyPdfError, ValueError, KeyError, TypeError, OSError) as e:
        raise ResumeError("could not read this PDF; try exporting it again") from e
    text = "\n".join(pages)
    if not text.strip():
        raise ResumeError(
            "this PDF has no selectable text (a scanned image?); export it from your editor "
            "as a text PDF, or upload DOCX"
        )
    return text


def _docx(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            info = z.getinfo("word/document.xml")
            if info.file_size > _DOCX_XML_LIMIT:
                raise ResumeError("this DOCX is unusually large")
            root = ElementTree.fromstring(z.read(info))
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as e:
        raise ResumeError("could not read this DOCX; try saving it again") from e
    lines = []
    for para in root.iter(f"{_W}p"):
        lines.append("".join(t.text or "" for t in para.iter(f"{_W}t")))
    return "\n".join(lines)


_SPACES = re.compile(r"[ \t ]+")


def _tidy(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("•", "-")
    lines = [_SPACES.sub(" ", line).strip() for line in text.split("\n")]
    return "\n".join(lines)
