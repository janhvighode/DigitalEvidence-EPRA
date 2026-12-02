# ============================================================
# Digital Evidence EPRA
# Module : Multi-Modal Content & Feature Extractor
# File   : multimodal_extractor.py
# Purpose: Safe, genuine content, schema, frame, acoustic, and
#          signature extraction across all supported digital
#          evidence formats without fabricating values or
#          mutating original evidence files.
# ============================================================

import csv
import email
from email import policy
import html
import json
from pathlib import Path
import re
import sqlite3
import wave
import xml.etree.ElementTree as ET
import zipfile
import zlib
from typing import Any, Dict, List

import cv2
import numpy as np
from scipy.fft import rfft, rfftfreq

from cbir_config import SUPPORTED_EXTENSIONS as IMAGE_SUPPORTED_EXTENSIONS
from feature_extractor import extract_features, load_image
from hash_verifier import compute_sha256
from preprocessing import validate_image_file

OLE2_MAGIC = b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1"
SQLITE_MAGIC = b"SQLite format 3\x00"

DOCUMENT_EXTENSIONS = {".pdf", ".docx", ".doc", ".txt", ".rtf"}
SPREADSHEET_EXTENSIONS = {".xlsx", ".xls", ".csv", ".tsv"}
EMAIL_LOG_EXTENSIONS = {".eml", ".msg", ".log", ".json", ".xml"}
VIDEO_EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv", ".wmv", ".flv", ".webm"}
AUDIO_EXTENSIONS = {".wav", ".mp3", ".aac", ".flac", ".ogg", ".m4a"}
DATABASE_EXTENSIONS = {".db", ".sqlite", ".sqlite3", ".mdb", ".accdb"}
BINARY_EXTENSIONS = {".exe", ".dll", ".bat", ".msi", ".com"}
ARCHIVE_EXTENSIONS = {".zip", ".rar", ".7z", ".tar", ".gz"}

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
IPV4_RE = re.compile(
    r"\b(?:(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\b"
)
WALLET_RE = re.compile(r"\b(?:bc1[a-z0-9]{25,59}|0x[a-fA-F0-9]{40})\b")
TIMESTAMP_RE = re.compile(
    r"\b\d{4}-\d{2}-\d{2}[T\s]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:?\d{2})?\b"
)


def detect_modality(file_path_or_name: str) -> str:
    ext = Path(str(file_path_or_name or "")).suffix.lower()
    if ext in IMAGE_SUPPORTED_EXTENSIONS:
        return "IMAGE"
    if ext in DOCUMENT_EXTENSIONS:
        return "DOCUMENT"
    if ext in SPREADSHEET_EXTENSIONS:
        return "SPREADSHEET"
    if ext in EMAIL_LOG_EXTENSIONS:
        return "EMAIL_LOG"
    if ext in VIDEO_EXTENSIONS:
        return "VIDEO"
    if ext in AUDIO_EXTENSIONS:
        return "AUDIO"
    if ext in DATABASE_EXTENSIONS:
        return "DATABASE"
    if ext in ARCHIVE_EXTENSIONS:
        return "ARCHIVE"
    if ext in BINARY_EXTENSIONS:
        return "BINARY"
    return "UNKNOWN"


def extract_forensic_entities(text: str) -> Dict[str, List[str]]:
    if not text:
        return {"emails": [], "ips": [], "wallets": [], "timestamps": []}
    return {
        "emails": sorted({m.lower() for m in EMAIL_RE.findall(text)}),
        "ips": sorted(set(IPV4_RE.findall(text))),
        "wallets": sorted(set(WALLET_RE.findall(text))),
        "timestamps": sorted(set(TIMESTAMP_RE.findall(text)))[:25],
    }


def _load_companion_transcript(path: Path) -> str:
    stem = path.with_suffix("")
    candidates = [
        Path(f"{stem}_transcript.txt"),
        Path(f"{stem}.transcript.txt"),
        Path(f"{path}.txt"),
    ]
    for cand in candidates:
        if cand != path and cand.is_file():
            try:
                txt = cand.read_text(encoding="utf-8", errors="ignore").strip()
                if txt:
                    return txt[:100000]
            except OSError:
                pass
    return ""


def _decode_pdf_text_tokens(raw_stream: bytes) -> str:
    parts: List[str] = []
    for match in re.finditer(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)", raw_stream):
        token = (
            match.group(1)
            .replace(rb"\(", b"(")
            .replace(rb"\)", b")")
            .replace(rb"\\", b"\\")
            .replace(rb"\n", b" ")
            .replace(rb"\r", b" ")
            .replace(rb"\t", b" ")
        )
        decoded = token.decode("latin-1", errors="ignore").strip()
        if decoded and any(ch.isalnum() for ch in decoded):
            parts.append(decoded)

    for hex_match in re.finditer(rb"<([0-9A-Fa-f\s]{8,})>\s*(?:Tj|TJ)", raw_stream):
        hex_clean = re.sub(rb"\s+", b"", hex_match.group(1))
        if len(hex_clean) % 2 == 0:
            try:
                raw_bytes = bytes.fromhex(hex_clean.decode("ascii"))
                decoded = raw_bytes.decode("utf-16-be", errors="ignore").strip()
                if decoded and any(ch.isalnum() for ch in decoded):
                    parts.append(decoded)
            except Exception:
                pass
    return " ".join(parts)


def _extract_pdf(path: Path) -> Dict[str, Any]:
    raw = path.read_bytes()
    if not raw.lstrip().startswith(b"%PDF"):
        return {
            "processing_status": "CORRUPTED",
            "text": "",
            "structured_metadata": {"reason": "Missing %PDF header signature"},
            "error": "Invalid or corrupted PDF header.",
        }

    if re.search(rb"/Encrypt\s+(\d+\s+\d+\s+R|<<)", raw):
        return {
            "processing_status": "PASSWORD_PROTECTED",
            "text": "",
            "structured_metadata": {"encrypted": True},
            "error": "PDF is encrypted / password-protected.",
        }

    for mod_name in ("pypdf", "PyPDF2"):
        try:
            mod = __import__(mod_name)
            reader = mod.PdfReader(str(path))
            if getattr(reader, "is_encrypted", False):
                return {
                    "processing_status": "PASSWORD_PROTECTED",
                    "text": "",
                    "structured_metadata": {"encrypted": True},
                    "error": "PDF is encrypted / password-protected.",
                }
            pages_text = [(page.extract_text() or "").strip() for page in reader.pages]
            joined = "\n".join(t for t in pages_text if t).strip()
            if joined:
                return {
                    "processing_status": "MEASURED",
                    "text": joined[:200000],
                    "structured_metadata": {"parser": mod_name, "pages": len(reader.pages)},
                }
        except Exception:
            pass

    text_chunks: List[str] = []
    stream_count = 0
    for st_match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL):
        stream_count += 1
        st_bytes = st_match.group(1)
        candidates = [st_bytes]
        for wbits in (zlib.MAX_WBITS, -zlib.MAX_WBITS):
            try:
                candidates.append(zlib.decompress(st_bytes, wbits))
                break
            except Exception:
                pass
        for cand in candidates:
            if b"BT" in cand or b"Tj" in cand or b"TJ" in cand:
                txt = _decode_pdf_text_tokens(cand)
                if txt:
                    text_chunks.append(txt)

    if not text_chunks:
        fallback = _decode_pdf_text_tokens(raw)
        if fallback:
            text_chunks.append(fallback)

    joined = "\n".join(text_chunks).strip()
    if not joined:
        return {
            "processing_status": "PENDING",
            "text": "",
            "structured_metadata": {"parser": "builtin_pdf", "streams_inspected": stream_count},
            "error": "No extractable text layer found in PDF (scanned image PDF or empty streams).",
        }

    return {
        "processing_status": "MEASURED",
        "text": joined[:200000],
        "structured_metadata": {"parser": "builtin_pdf", "streams_inspected": stream_count},
    }


def _extract_docx(path: Path) -> Dict[str, Any]:
    raw_head = path.read_bytes()[:16]
    if raw_head.startswith(OLE2_MAGIC):
        return {
            "processing_status": "PASSWORD_PROTECTED",
            "text": "",
            "structured_metadata": {"encrypted": True, "container": "OLE2_EncryptedPackage"},
            "error": "DOCX file is encrypted / password-protected.",
        }

    if not zipfile.is_zipfile(path):
        return {
            "processing_status": "CORRUPTED",
            "text": "",
            "structured_metadata": {"reason": "Not a valid OOXML zip archive"},
            "error": "Corrupted or invalid DOCX archive.",
        }

    try:
        paragraphs: List[str] = []
        xml_targets: List[str] = []
        with zipfile.ZipFile(path, "r") as zf:
            names = zf.namelist()
            if "EncryptedPackage" in names or "EncryptionInfo" in names:
                return {
                    "processing_status": "PASSWORD_PROTECTED",
                    "text": "",
                    "structured_metadata": {"encrypted": True},
                    "error": "DOCX is encrypted / password-protected.",
                }
            for name in sorted(names):
                if re.match(r"^word/(document|header\d+|footer\d+|footnotes|comments)\.xml$", name):
                    xml_targets.append(name)
            if not xml_targets:
                return {
                    "processing_status": "CORRUPTED",
                    "text": "",
                    "structured_metadata": {"reason": "Missing word/document.xml"},
                    "error": "Invalid DOCX structure: word/document.xml not found.",
                }
            for xml_name in xml_targets:
                root = ET.fromstring(zf.read(xml_name))
                for elem in root.iter():
                    if elem.tag.endswith("}p"):
                        runs = [
                            t.text
                            for t in elem.iter()
                            if (t.tag.endswith("}t") or t.tag.endswith("}instrText")) and t.text
                        ]
                        line = "".join(runs).strip()
                        if line:
                            paragraphs.append(line)
        joined = "\n".join(paragraphs).strip()
        if not joined:
            return {
                "processing_status": "EMPTY",
                "text": "",
                "structured_metadata": {"xml_parts": xml_targets},
                "error": "DOCX contains no readable text content.",
            }
        return {
            "processing_status": "MEASURED",
            "text": joined[:200000],
            "structured_metadata": {"parser": "ooxml_zip", "paragraph_count": len(paragraphs), "xml_parts": xml_targets},
        }
    except zipfile.BadZipFile:
        return {
            "processing_status": "CORRUPTED",
            "text": "",
            "structured_metadata": {"reason": "BadZipFile"},
            "error": "Corrupted DOCX zip container.",
        }
    except Exception as exc:
        return {
            "processing_status": "CORRUPTED",
            "text": "",
            "structured_metadata": {"error": str(exc)},
            "error": f"Failed to parse DOCX: {exc}",
        }


def _extract_rtf(path: Path) -> Dict[str, Any]:
    text_raw = path.read_bytes().decode("cp1252", errors="ignore")
    if not text_raw.lstrip().startswith("{\\rtf"):
        return {
            "processing_status": "CORRUPTED",
            "text": "",
            "structured_metadata": {"reason": "Missing {\\rtf header"},
            "error": "Invalid or corrupted RTF header.",
        }

    skip_groups = {"fonttbl", "colortbl", "stylesheet", "info", "pict", "object", "datastore", "themedata"}
    out: List[str] = []
    stack: List[bool] = [False]
    i = 0
    n = len(text_raw)
    while i < n:
        ch = text_raw[i]
        if ch == "{":
            peek = text_raw[i + 1 : i + 30]
            m = re.match(r"\\\*?\\([a-zA-Z]+)", peek)
            stack.append(stack[-1] or (bool(m) and m.group(1) in skip_groups))
            i += 1
        elif ch == "}":
            if len(stack) > 1:
                stack.pop()
            i += 1
        elif ch == "\\":
            if i + 1 < n and text_raw[i + 1] == "'":
                hex_part = text_raw[i + 2 : i + 4]
                if not stack[-1] and len(hex_part) == 2:
                    try:
                        out.append(bytes.fromhex(hex_part).decode("cp1252", errors="ignore"))
                    except ValueError:
                        pass
                i += 4
                continue
            m = re.match(r"\\([a-zA-Z]+)(-?\d+)? ?", text_raw[i:])
            if m:
                word = m.group(1)
                if not stack[-1] and word in ("par", "line", "tab"):
                    out.append("\n" if word in ("par", "line") else "\t")
                i += len(m.group(0))
            else:
                if i + 1 < n and not stack[-1] and text_raw[i + 1] in ("\\", "{", "}"):
                    out.append(text_raw[i + 1])
                i += 2
        else:
            if not stack[-1] and ch not in ("\r", "\n"):
                out.append(ch)
            i += 1

    cleaned = re.sub(r"[ \t]+", " ", "".join(out)).strip()
    if not cleaned:
        return {
            "processing_status": "EMPTY",
            "text": "",
            "structured_metadata": {"parser": "builtin_rtf"},
            "error": "RTF document contains no readable text.",
        }
    return {
        "processing_status": "MEASURED",
        "text": cleaned[:200000],
        "structured_metadata": {"parser": "builtin_rtf"},
    }


def _extract_ole_printable_runs(raw: bytes) -> str:
    runs: List[str] = []
    for r in re.findall(rb"(?:[ -~]\x00){4,}", raw):
        txt = r.decode("utf-16-le", errors="ignore").strip()
        if txt and any(c.isalpha() for c in txt):
            runs.append(txt)

    for r in re.findall(rb"[A-Za-z0-9][A-Za-z0-9@._:/+\-,;()'\"!? \t]{4,}", raw):
        txt = r.decode("latin-1", errors="ignore").strip()
        if any(c.isalpha() for c in txt) and not txt.startswith(("Root Entry", "WordDocument", "SummaryInformation")):
            runs.append(txt)

    seen = set()
    deduped = []
    for item in runs:
        if item not in seen:
            seen.add(item)
            deduped.append(item)
    return "\n".join(deduped).strip()


def _extract_legacy_ole_text(path: Path, expected_kind: str) -> Dict[str, Any]:
    raw = path.read_bytes()
    if raw.startswith(OLE2_MAGIC):
        if b"E\x00n\x00c\x00r\x00y\x00p\x00t\x00e\x00d\x00" in raw or b"EncryptionInfo" in raw:
            return {
                "processing_status": "PASSWORD_PROTECTED",
                "text": "",
                "structured_metadata": {"encrypted": True, "container": "OLE2"},
                "error": f"{expected_kind} file appears encrypted / password-protected.",
            }
        extracted = _extract_ole_printable_runs(raw[:500000])
        if extracted:
            return {
                "processing_status": "MEASURED",
                "text": extracted[:200000],
                "structured_metadata": {"parser": "ole2_strings", "kind": expected_kind},
            }
        return {
            "processing_status": "PENDING",
            "text": "",
            "structured_metadata": {"parser": "ole2_strings", "kind": expected_kind},
            "error": f"No readable text extracted from OLE2 {expected_kind}.",
        }

    head_l = raw[:64].lstrip().lower()
    if head_l.startswith(b"{\\rtf"):
        return _extract_rtf(path)
    if head_l.startswith((b"<html", b"<?xml", b"<workbook")):
        txt = re.sub(r"<[^>]+>", " ", raw.decode("utf-8", errors="ignore"))
        txt = re.sub(r"\s+", " ", html.unescape(txt)).strip()
        if txt:
            return {
                "processing_status": "MEASURED",
                "text": txt[:200000],
                "structured_metadata": {"parser": "markup_fallback", "kind": expected_kind},
            }

    sample = raw[:4096]
    if b"\x00" in sample and sum(32 <= b <= 126 or b in (9, 10, 13) for b in sample) / max(len(sample), 1) < 0.7:
        return {
            "processing_status": "CORRUPTED",
            "text": "",
            "structured_metadata": {"reason": "Invalid binary signature"},
            "error": f"Corrupted or unrecognized {expected_kind} binary container.",
        }

    txt = raw.decode("utf-8", errors="ignore").strip()
    if not txt:
        return {"processing_status": "EMPTY", "text": "", "structured_metadata": {}, "error": "Empty file."}
    return {
        "processing_status": "MEASURED",
        "text": txt[:200000],
        "structured_metadata": {"parser": "plain_text_fallback", "kind": expected_kind},
    }


def _extract_xlsx(path: Path) -> Dict[str, Any]:
    raw_head = path.read_bytes()[:16]
    if raw_head.startswith(OLE2_MAGIC):
        return {
            "processing_status": "PASSWORD_PROTECTED",
            "text": "",
            "structured_metadata": {"encrypted": True, "container": "OLE2_EncryptedPackage"},
            "error": "XLSX workbook is encrypted / password-protected.",
        }
    if not zipfile.is_zipfile(path):
        return {
            "processing_status": "CORRUPTED",
            "text": "",
            "structured_metadata": {"reason": "Not a valid OOXML zip archive"},
            "error": "Corrupted or invalid XLSX workbook.",
        }

    try:
        sheet_names: List[str] = []
        shared_strings: List[str] = []
        cell_values: List[str] = []
        formulas: List[str] = []
        row_count = 0

        with zipfile.ZipFile(path, "r") as zf:
            names = zf.namelist()
            if "EncryptedPackage" in names or "EncryptionInfo" in names:
                return {
                    "processing_status": "PASSWORD_PROTECTED",
                    "text": "",
                    "structured_metadata": {"encrypted": True},
                    "error": "XLSX workbook is encrypted / password-protected.",
                }
            if "xl/workbook.xml" in names:
                wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
                for elem in wb_root.iter():
                    if elem.tag.endswith("}sheet") and elem.attrib.get("name"):
                        sheet_names.append(elem.attrib["name"])
            if "xl/sharedStrings.xml" in names:
                ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in ss_root.iter():
                    if si.tag.endswith("}si"):
                        t_parts = [t.text for t in si.iter() if t.tag.endswith("}t") and t.text]
                        shared_strings.append("".join(t_parts))

            sheet_files = sorted(n for n in names if re.match(r"^xl/worksheets/sheet\d+\.xml$", n))
            if not sheet_files and not sheet_names:
                return {
                    "processing_status": "CORRUPTED",
                    "text": "",
                    "structured_metadata": {"reason": "Missing xl/worksheets/sheet*.xml"},
                    "error": "Invalid XLSX structure: no worksheets found.",
                }

            for sfile in sheet_files:
                s_root = ET.fromstring(zf.read(sfile))
                for row_el in s_root.iter():
                    if row_el.tag.endswith("}row"):
                        row_count += 1
                    elif row_el.tag.endswith("}c"):
                        ctype = row_el.attrib.get("t", "")
                        f_txt = ""
                        v_txt = ""
                        is_txt = ""
                        for child in row_el:
                            if child.tag.endswith("}f") and child.text:
                                f_txt = child.text.strip()
                                formulas.append(f"={f_txt}")
                            elif child.tag.endswith("}v") and child.text is not None:
                                v_txt = child.text.strip()
                            elif child.tag.endswith("}is"):
                                is_txt = "".join(t.text for t in child.iter() if t.tag.endswith("}t") and t.text)
                        if is_txt:
                            val = is_txt
                        elif ctype == "s" and v_txt.isdigit() and int(v_txt) < len(shared_strings):
                            val = shared_strings[int(v_txt)]
                        else:
                            val = v_txt
                        if val:
                            cell_values.append(val)

        full_text = "\n".join(
            [
                f"Sheets: {', '.join(sheet_names)}" if sheet_names else "",
                "Cells: " + " ".join(cell_values) if cell_values else "",
                "Formulas: " + " ".join(formulas) if formulas else "",
            ]
        ).strip()

        if not full_text:
            return {
                "processing_status": "EMPTY",
                "text": "",
                "structured_metadata": {"sheet_names": sheet_names, "row_count": row_count},
                "error": "Workbook has no cell values or formulas.",
            }

        return {
            "processing_status": "MEASURED",
            "text": full_text[:200000],
            "structured_metadata": {
                "parser": "ooxml_xlsx",
                "sheet_names": sheet_names,
                "row_count": row_count,
                "cell_count": len(cell_values),
                "formula_count": len(formulas),
                "formulas": formulas[:50],
            },
        }
    except zipfile.BadZipFile:
        return {
            "processing_status": "CORRUPTED",
            "text": "",
            "structured_metadata": {"reason": "BadZipFile"},
            "error": "Corrupted XLSX archive.",
        }
    except Exception as exc:
        return {
            "processing_status": "CORRUPTED",
            "text": "",
            "structured_metadata": {"error": str(exc)},
            "error": f"Failed to parse XLSX: {exc}",
        }


def _extract_csv(path: Path) -> Dict[str, Any]:
    try:
        raw_text = path.read_text(encoding="utf-8", errors="ignore")
        if not raw_text.strip():
            return {"processing_status": "EMPTY", "text": "", "structured_metadata": {}, "error": "Empty CSV."}
        rows = list(csv.reader(raw_text.splitlines()))
        headers = rows[0] if rows else []
        flat_vals = " ".join(" ".join(cell.strip() for cell in r if cell.strip()) for r in rows[:2000]).strip()
        return {
            "processing_status": "MEASURED",
            "text": flat_vals[:200000],
            "structured_metadata": {"parser": "csv", "headers": headers, "row_count": len(rows)},
        }
    except Exception as exc:
        return {"processing_status": "CORRUPTED", "text": "", "structured_metadata": {}, "error": str(exc)}


def _extract_email_or_log(path: Path) -> Dict[str, Any]:
    ext = path.suffix.lower()
    if ext == ".eml":
        try:
            with open(path, "rb") as f:
                msg = email.message_from_binary_file(f, policy=policy.default)
            sender = str(msg.get("from", "") or "")
            receiver = str(msg.get("to", "") or "")
            cc = str(msg.get("cc", "") or "")
            subject = str(msg.get("subject", "") or "")
            date_hdr = str(msg.get("date", "") or "")
            body_parts: List[str] = []
            if msg.is_multipart():
                for part in msg.walk():
                    ctype = part.get_content_type()
                    if ctype == "text/plain":
                        body_parts.append(str(part.get_content() or ""))
                    elif ctype == "text/html" and not body_parts:
                        body_parts.append(html.unescape(re.sub(r"<[^>]+>", " ", str(part.get_content() or ""))))
            else:
                content = str(msg.get_content() or "")
                if msg.get_content_type() == "text/html":
                    content = html.unescape(re.sub(r"<[^>]+>", " ", content))
                body_parts.append(content)
            body = "\n".join(body_parts).strip()
            combined = f"From: {sender}\nTo: {receiver}\nCc: {cc}\nDate: {date_hdr}\nSubject: {subject}\n{body}".strip()
            if not any([sender, receiver, subject, body]):
                return {"processing_status": "CORRUPTED", "text": "", "structured_metadata": {}, "error": "Invalid or empty EML."}
            return {
                "processing_status": "MEASURED",
                "text": combined[:200000],
                "structured_metadata": {
                    "parser": "rfc822_eml",
                    "sender": sender,
                    "receiver": receiver,
                    "cc": cc,
                    "subject": subject,
                    "date": date_hdr,
                },
            }
        except Exception as exc:
            return {"processing_status": "CORRUPTED", "text": "", "structured_metadata": {}, "error": str(exc)}

    if ext == ".msg":
        return _extract_legacy_ole_text(path, "MSG Email")

    if ext == ".json":
        try:
            data = json.loads(path.read_text(encoding="utf-8", errors="ignore"))
        except Exception as exc:
            return {"processing_status": "CORRUPTED", "text": "", "structured_metadata": {}, "error": f"Invalid JSON: {exc}"}

        tokens: List[str] = []
        top_keys: List[str] = list(data.keys()) if isinstance(data, dict) else []

        def _walk(node: Any, depth: int = 0) -> None:
            if depth > 12 or len(tokens) > 5000:
                return
            if isinstance(node, dict):
                for k, v in node.items():
                    tokens.append(str(k))
                    _walk(v, depth + 1)
            elif isinstance(node, list):
                for item in node[:500]:
                    _walk(item, depth + 1)
            elif node is not None:
                tokens.append(str(node))

        _walk(data)
        joined = " ".join(tokens).strip()
        if not joined:
            return {"processing_status": "EMPTY", "text": "", "structured_metadata": {}, "error": "Empty JSON payload."}
        return {
            "processing_status": "MEASURED",
            "text": joined[:200000],
            "structured_metadata": {"parser": "json", "top_level_keys": top_keys[:30]},
        }

    raw_str = path.read_text(encoding="utf-8", errors="ignore").strip()
    if not raw_str:
        return {"processing_status": "EMPTY", "text": "", "structured_metadata": {}, "error": "Empty log/text file."}
    levels = re.findall(r"\b(ERROR|CRITICAL|FATAL|WARN|WARNING|FAILED|INFO|DENIED)\b", raw_str, re.IGNORECASE)
    return {
        "processing_status": "MEASURED",
        "text": raw_str[:200000],
        "structured_metadata": {
            "parser": "log_parser",
            "line_count": len(raw_str.splitlines()),
            "severity_events": len(levels),
        },
    }


def _extract_video(path: Path, max_keyframes: int = 5) -> Dict[str, Any]:
    transcript = _load_companion_transcript(path)
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        cap.release()
        return {
            "processing_status": "CORRUPTED",
            "text": transcript,
            "video_keyframes": [],
            "structured_metadata": {"reason": "VideoCapture failed to open file"},
            "error": "Corrupted or unreadable video container.",
        }

    try:
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)

        keyframes: List[Dict[str, Any]] = []
        if total_frames > 0:
            sample_count = min(max_keyframes, total_frames)
            indices = sorted({int(round(i)) for i in np.linspace(0, max(total_frames - 1, 0), sample_count)})
            for idx in indices:
                cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
                ok, frame = cap.read()
                if ok and frame is not None and frame.size > 0:
                    vec = extract_features(frame)
                    if vec is not None:
                        keyframes.append({"frame_index": idx, "features": vec})
        else:
            idx = 0
            while len(keyframes) < max_keyframes:
                ok, frame = cap.read()
                if not ok or frame is None:
                    break
                if idx % 10 == 0:
                    vec = extract_features(frame)
                    if vec is not None:
                        keyframes.append({"frame_index": idx, "features": vec})
                idx += 1
    finally:
        cap.release()

    if not keyframes and not transcript:
        return {
            "processing_status": "NOT_APPLICABLE",
            "text": "",
            "video_keyframes": [],
            "structured_metadata": {"total_frames": total_frames, "fps": fps},
            "error": "No readable video frames extracted from video file.",
        }

    return {
        "processing_status": "MEASURED",
        "text": transcript,
        "video_keyframes": keyframes,
        "structured_metadata": {
            "parser": "opencv_keyframe_cbir",
            "total_frames": total_frames,
            "fps": round(fps, 2),
            "duration_sec": round(total_frames / fps, 2) if fps > 0 else None,
            "resolution": f"{width}x{height}" if width and height else None,
            "keyframes_extracted": len(keyframes),
        },
    }


def _extract_audio(path: Path) -> Dict[str, Any]:
    ext = path.suffix.lower()
    transcript = _load_companion_transcript(path)

    if ext == ".wav":
        try:
            with wave.open(str(path), "rb") as wf:
                channels = wf.getnchannels()
                sampwidth = wf.getsampwidth()
                framerate = wf.getframerate()
                nframes = wf.getnframes()
                raw_frames = wf.readframes(min(nframes, framerate * 30))
        except Exception as exc:
            return {
                "processing_status": "CORRUPTED",
                "text": transcript,
                "audio_features": None,
                "structured_metadata": {},
                "error": f"Invalid or corrupted WAV audio file: {exc}",
            }

        if nframes <= 0 or not raw_frames or framerate <= 0:
            return {
                "processing_status": "EMPTY",
                "text": transcript,
                "audio_features": None,
                "structured_metadata": {"sample_rate": framerate, "nframes": nframes},
                "error": "WAV audio contains zero PCM samples.",
            }

        dtype_map = {1: np.uint8, 2: np.int16, 4: np.int32}
        if sampwidth in dtype_map:
            samples = np.frombuffer(raw_frames, dtype=dtype_map[sampwidth]).astype(np.float32)
            samples = (samples - 128.0) / 128.0 if sampwidth == 1 else samples / float(1 << (8 * sampwidth - 1))
        else:
            samples = np.frombuffer(raw_frames, dtype=np.uint8).astype(np.float32) / 128.0 - 1.0

        if channels > 1 and samples.size >= channels:
            samples = samples[: (samples.size // channels) * channels].reshape(-1, channels).mean(axis=1)

        if samples.size < 16:
            return {
                "processing_status": "EMPTY",
                "text": transcript,
                "audio_features": None,
                "structured_metadata": {"sample_rate": framerate},
                "error": "Audio signal too short for spectral analysis.",
            }

        rms = float(np.sqrt(np.mean(samples ** 2)))
        zcr = float(np.mean(np.abs(np.diff(np.signbit(samples).astype(np.float32)))))
        win = np.hanning(samples.size)
        spec = np.abs(rfft(samples * win))
        freqs = rfftfreq(samples.size, d=1.0 / float(framerate))
        spec_sum = float(np.sum(spec)) + 1e-12
        centroid = float(np.sum(freqs * spec) / spec_sum) / max(framerate / 2.0, 1.0)
        cum_spec = np.cumsum(spec) / spec_sum
        rolloff_idx = int(np.searchsorted(cum_spec, 0.85))
        rolloff = float(freqs[min(rolloff_idx, freqs.size - 1)]) / max(framerate / 2.0, 1.0)

        bins = np.array_split(np.log1p(spec), 24)
        band_vec = np.array([float(np.mean(b)) if b.size else 0.0 for b in bins], dtype=np.float32)
        band_norm = np.linalg.norm(band_vec)
        if band_norm > 0:
            band_vec = band_vec / band_norm

        descriptor = np.concatenate([[rms, zcr, centroid, rolloff], band_vec]).astype(np.float32)
        d_norm = float(np.linalg.norm(descriptor))
        if d_norm > 0:
            descriptor = descriptor / d_norm

        return {
            "processing_status": "MEASURED",
            "text": transcript,
            "audio_features": descriptor,
            "structured_metadata": {
                "parser": "wav_pcm_spectral",
                "sample_rate": framerate,
                "channels": channels,
                "duration_sec": round(nframes / float(framerate), 3),
                "rms_energy": round(rms, 4),
                "zero_crossing_rate": round(zcr, 4),
                "spectral_centroid_norm": round(centroid, 4),
                "has_transcript": bool(transcript),
            },
        }

    raw_head = path.read_bytes()[:32]
    valid_sigs = (b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2", b"fLaC", b"OggS")
    if not (raw_head.startswith(valid_sigs) or b"ftyp" in raw_head[:16]):
        return {
            "processing_status": "CORRUPTED",
            "text": transcript,
            "audio_features": None,
            "structured_metadata": {},
            "error": f"Unrecognized or corrupted {ext} audio header.",
        }

    if transcript:
        return {
            "processing_status": "MEASURED",
            "text": transcript,
            "audio_features": None,
            "structured_metadata": {"parser": "audio_companion_transcript", "has_transcript": True},
        }

    return {
        "processing_status": "NOT_APPLICABLE",
        "text": "",
        "audio_features": None,
        "structured_metadata": {"parser": "compressed_audio_header", "has_transcript": False},
        "error": f"No PCM waveform or transcript available for compressed {ext} without external codec/STT.",
    }


def _extract_sqlite_db(path: Path) -> Dict[str, Any]:
    raw_head = path.read_bytes()[:100]
    if len(raw_head) < 100 or not raw_head.startswith(SQLITE_MAGIC):
        return {
            "processing_status": "CORRUPTED" if len(raw_head) < 100 else "NOT_APPLICABLE",
            "text": "",
            "structured_metadata": {"reason": "Missing valid 100-byte SQLite header"},
            "error": "Not a complete SQLite database file.",
        }

    uri = f"file:{path.resolve().as_posix()}?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=3.0)
        cur = conn.cursor()
        tables = [
            r[0]
            for r in cur.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
        ]
        schema_parts: List[str] = []
        row_samples: List[str] = []
        total_rows_sampled = 0
        for tbl in tables[:30]:
            safe_tbl = tbl.replace('"', '""')
            cols = [c[1] for c in cur.execute(f'PRAGMA table_info("{safe_tbl}")').fetchall()]
            schema_parts.append(f"Table {tbl} columns: {', '.join(cols)}")
            rows = cur.execute(f'SELECT * FROM "{safe_tbl}" LIMIT 25').fetchall()
            for r in rows:
                total_rows_sampled += 1
                vals = [str(v)[:120] for v in r if v is not None and not isinstance(v, (bytes, bytearray))]
                if vals:
                    row_samples.append(" ".join(vals))
        conn.close()
    except sqlite3.DatabaseError as exc:
        return {
            "processing_status": "CORRUPTED",
            "text": "",
            "structured_metadata": {"error": str(exc)},
            "error": f"Corrupted or encrypted SQLite database: {exc}",
        }

    if not tables:
        return {
            "processing_status": "EMPTY",
            "text": "",
            "structured_metadata": {"tables": []},
            "error": "SQLite database has zero user tables.",
        }

    combined = "\n".join(schema_parts + row_samples).strip()
    return {
        "processing_status": "MEASURED",
        "text": combined[:200000],
        "structured_metadata": {
            "parser": "sqlite_readonly",
            "tables": tables,
            "table_count": len(tables),
            "rows_sampled": total_rows_sampled,
        },
    }


def _extract_archive_or_binary(path: Path) -> Dict[str, Any]:
    ext = path.suffix.lower()
    raw_head = path.read_bytes()[:64]

    if ext == ".zip":
        if not zipfile.is_zipfile(path):
            return {"processing_status": "CORRUPTED", "text": "", "structured_metadata": {}, "error": "Invalid ZIP archive."}
        try:
            with zipfile.ZipFile(path, "r") as zf:
                infos = zf.infolist()
                encrypted = any((info.flag_bits & 0x1) != 0 for info in infos)
                names = [info.filename for info in infos[:200]]
                if encrypted:
                    return {
                        "processing_status": "PASSWORD_PROTECTED",
                        "text": " ".join(names),
                        "structured_metadata": {"encrypted": True, "entries": names},
                        "error": "ZIP archive contains password-protected entries.",
                    }
                return {
                    "processing_status": "MEASURED" if names else "EMPTY",
                    "text": " ".join(names),
                    "structured_metadata": {"parser": "zip_listing", "entry_count": len(infos), "entries": names},
                }
        except Exception as exc:
            return {"processing_status": "CORRUPTED", "text": "", "structured_metadata": {}, "error": str(exc)}

    sig_label = "UNKNOWN_BINARY"
    if raw_head.startswith(b"MZ"):
        sig_label = "PE_WINDOWS_EXECUTABLE"
    elif raw_head.startswith(b"\x7fELF"):
        sig_label = "ELF_BINARY"
    elif raw_head.startswith(OLE2_MAGIC):
        sig_label = "OLE2_COMPOUND"

    sha256_val = compute_sha256(str(path))
    return {
        "processing_status": "UNSUPPORTED_BINARY",
        "text": "",
        "binary_info": {
            "signature": sig_label,
            "extension": ext,
            "size_bytes": path.stat().st_size,
            "sha256": sha256_val,
            "executed": False,
        },
        "structured_metadata": {"parser": "static_binary_header", "signature": sig_label, "executed": False},
        "error": f"Executable/binary ({sig_label}) analyzed via safe static metadata only; never executed.",
    }


def extract_evidence_content(file_path: str) -> Dict[str, Any]:
    """
    Unified, read-only forensic content & feature extractor for any evidence file.
    """
    path = Path(str(file_path or ""))
    if not path.is_file():
        return {
            "modality": detect_modality(file_path),
            "extension": path.suffix.lower(),
            "processing_status": "CORRUPTED",
            "text": "",
            "structured_metadata": {},
            "entities": {"emails": [], "ips": [], "wallets": [], "timestamps": []},
            "video_keyframes": [],
            "audio_features": None,
            "image_features": None,
            "binary_info": None,
            "error": "Evidence file does not exist on disk.",
        }

    ext = path.suffix.lower()
    modality = detect_modality(str(path))
    size_bytes = path.stat().st_size

    if size_bytes == 0:
        return {
            "modality": modality,
            "extension": ext,
            "processing_status": "EMPTY",
            "text": "",
            "structured_metadata": {"size_bytes": 0},
            "entities": {"emails": [], "ips": [], "wallets": [], "timestamps": []},
            "video_keyframes": [],
            "audio_features": None,
            "image_features": None,
            "binary_info": None,
            "error": "Evidence file is 0 bytes (empty).",
        }

    base: Dict[str, Any] = {
        "modality": modality,
        "extension": ext,
        "processing_status": "NOT_APPLICABLE",
        "text": "",
        "structured_metadata": {"size_bytes": size_bytes},
        "entities": {"emails": [], "ips": [], "wallets": [], "timestamps": []},
        "video_keyframes": [],
        "audio_features": None,
        "image_features": None,
        "binary_info": None,
        "error": None,
    }

    if modality == "IMAGE":
        valid_img, img_err = validate_image_file(str(path))
        if not valid_img:
            base["processing_status"] = "CORRUPTED"
            base["error"] = img_err or "Invalid or corrupted image file."
            return base
        img = load_image(str(path))
        vec = extract_features(img) if img is not None else None
        if vec is None:
            base["processing_status"] = "CORRUPTED"
            base["error"] = "Failed to extract visual features from image."
            return base
        base["processing_status"] = "MEASURED"
        base["image_features"] = vec
        base["structured_metadata"].update({"parser": "cbir_visual_pipeline"})
        return base

    if ext == ".pdf":
        res = _extract_pdf(path)
    elif ext == ".docx":
        res = _extract_docx(path)
    elif ext == ".rtf":
        res = _extract_rtf(path)
    elif ext == ".doc":
        res = _extract_legacy_ole_text(path, "DOC Document")
    elif ext == ".txt":
        txt = path.read_text(encoding="utf-8", errors="ignore").strip()
        res = (
            {"processing_status": "MEASURED", "text": txt[:200000], "structured_metadata": {"parser": "plain_text"}}
            if txt
            else {"processing_status": "EMPTY", "text": "", "structured_metadata": {}, "error": "Empty text file."}
        )
    elif ext == ".xlsx":
        res = _extract_xlsx(path)
    elif ext == ".xls":
        res = _extract_legacy_ole_text(path, "XLS Spreadsheet")
    elif ext in (".csv", ".tsv"):
        res = _extract_csv(path)
    elif ext in EMAIL_LOG_EXTENSIONS:
        res = _extract_email_or_log(path)
    elif modality == "VIDEO":
        res = _extract_video(path)
    elif modality == "AUDIO":
        res = _extract_audio(path)
    elif ext in (".db", ".sqlite", ".sqlite3"):
        res = _extract_sqlite_db(path)
    elif modality in ("BINARY", "ARCHIVE", "DATABASE", "UNKNOWN"):
        res = _extract_archive_or_binary(path)
    else:
        res = {"processing_status": "NOT_APPLICABLE", "text": "", "structured_metadata": {}}

    base.update(res)
    if base.get("text"):
        base["entities"] = extract_forensic_entities(base["text"])
    return base

