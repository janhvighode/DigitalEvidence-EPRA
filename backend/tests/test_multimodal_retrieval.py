"""
Comprehensive Multi-Modal Evidence Retrieval & EPRA Integration Tests:
Covers Images (JPG/JPEG/PNG/BMP/TIFF/grayscale/RGBA), PDF, DOCX/DOC/RTF,
XLSX/XLS/CSV, EML/MSG/LOG/JSON, Video (real frames via OpenCV -> CBIR),
Audio (real WAV PCM spectral + transcript), SQLite Database, Archive,
EXE safe non-execution, corrupted/empty/password-protected/unsupported files,
ranking, case isolation, file integrity, and unified API endpoints.
"""

import io
import json
import math
import os
import sqlite3
import struct
import sys
import tempfile
import wave
import zipfile
import zlib
from pathlib import Path

import cv2
import numpy as np
from fastapi.testclient import TestClient
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
BACKEND_DIR = PROJECT_ROOT / "backend"
CBIR_DIR = PROJECT_ROOT / "ai_modules" / "cbir"

_MM_TMP = Path(tempfile.mkdtemp(prefix="mm_epra_test_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_MM_TMP / 'mm_test.db').as_posix()}"
os.environ["CBIR_DATABASE_PATH"] = str(_MM_TMP / "mm_images.db")
os.environ["JWT_SECRET_KEY"] = "MultiModalVerificationSecretKey_Min32Chars_2026"

for p in (str(BACKEND_DIR), str(PROJECT_ROOT), str(CBIR_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.main import app  # noqa: E402
from database.database import Base, SessionLocal, engine  # noqa: E402
from models.case import Case  # noqa: E402
from models.city import City  # noqa: E402
from models.cyber_cell import CyberCell  # noqa: E402
from models.role import Role  # noqa: E402
from models.user import User  # noqa: E402
from services import storage_service  # noqa: E402
from utils.jwt_handler import create_access_token  # noqa: E402

import cbir_config  # noqa: E402
import feature_database  # noqa: E402
import feature_extractor  # noqa: E402
from hash_verifier import compute_sha256  # noqa: E402
from multimodal_extractor import extract_evidence_content  # noqa: E402
from multimodal_retrieval import retrieve_multimodal_evidence  # noqa: E402

cbir_config.DEFAULT_FEATURE_FOLDER = str(_MM_TMP / "features")
feature_database.DATABASE_PATH = str(_MM_TMP / "mm_images.db")
feature_extractor.FEATURE_FOLDER = str(_MM_TMP / "features")
storage_service.BASE_UPLOAD_DIR = _MM_TMP / "uploads"

Base.metadata.create_all(bind=engine)
client = TestClient(app)


# ---------------------------------------------------------------------------
# Builders for genuine in-memory binary forensic test files
# ---------------------------------------------------------------------------

def _make_flate_pdf_bytes(text_line: str) -> bytes:
    stream_src = f"BT\n/F1 12 Tf\n72 720 Td\n({text_line}) Tj\nET\n".encode("latin-1")
    compressed = zlib.compress(stream_src)
    return (
        b"%PDF-1.4\n"
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n"
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /Contents 4 0 R >>\nendobj\n"
        + f"4 0 obj\n<< /Length {len(compressed)} /Filter /FlateDecode >>\nstream\n".encode("ascii")
        + compressed
        + b"\nendstream\nendobj\n%%EOF\n"
    )


def _make_docx_bytes(paragraphs: list[str]) -> bytes:
    buf = io.BytesIO()
    body_xml = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body_xml}</w:body></w:document>"
    )
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", doc_xml)
    return buf.getvalue()


def _make_xlsx_bytes(sheet_name: str, rows: list[list[tuple[str, str]]]) -> bytes:
    # rows: list of rows, each cell is (value_or_string, formula_or_empty)
    buf = io.BytesIO()
    shared: list[str] = []
    sheet_rows_xml = []
    for r_idx, row in enumerate(rows, start=1):
        cells_xml = []
        for c_idx, (val, formula) in enumerate(row):
            col_letter = chr(ord("A") + c_idx)
            ref = f"{col_letter}{r_idx}"
            f_tag = f"<f>{formula}</f>" if formula else ""
            if val.replace(".", "", 1).isdigit():
                cells_xml.append(f'<c r="{ref}">{f_tag}<v>{val}</v></c>')
            else:
                if val not in shared:
                    shared.append(val)
                s_idx = shared.index(val)
                cells_xml.append(f'<c r="{ref}" t="s">{f_tag}<v>{s_idx}</v></c>')
        sheet_rows_xml.append(f'<row r="{r_idx}">{"".join(cells_xml)}</row>')

    wb_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheets><sheet name="{sheet_name}" sheetId="1" r:id="rId1" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"/></sheets>'
        "</workbook>"
    )
    ss_items = "".join(f"<si><t>{s}</t></si>" for s in shared)
    ss_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"{ss_items}</sst>"
    )
    ws_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(sheet_rows_xml)}</sheetData></worksheet>'
    )
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("xl/workbook.xml", wb_xml)
        zf.writestr("xl/sharedStrings.xml", ss_xml)
        zf.writestr("xl/worksheets/sheet1.xml", ws_xml)
    return buf.getvalue()


def _make_wav_bytes(freq_hz: float, duration_sec: float = 0.5, sample_rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    n_samples = int(sample_rate * duration_sec)
    samples = [
        int(18000 * math.sin(2.0 * math.pi * freq_hz * i / sample_rate))
        for i in range(n_samples)
    ]
    pcm = struct.pack(f"<{n_samples}h", *samples)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)
    return buf.getvalue()


def _make_avi_bytes_from_image(img_path: Path, n_frames: int = 8) -> bytes:
    out_path = _MM_TMP / f"tmp_{img_path.stem}.avi"
    frame = cv2.imread(str(img_path))
    frame_resized = cv2.resize(frame, (224, 224))
    writer = cv2.VideoWriter(
        str(out_path),
        cv2.VideoWriter_fourcc(*"MJPG"),
        8.0,
        (224, 224),
    )
    assert writer.isOpened(), "OpenCV MJPG VideoWriter must open"
    for _ in range(n_frames):
        writer.write(frame_resized)
    writer.release()
    return out_path.read_bytes()


def _setup_case():
    db = SessionLocal()
    try:
        if not db.query(Role).filter(Role.id == 3).first():
            db.add(Role(id=3, role_name="Cyber Expert"))
        if not db.query(City).filter(City.id == 1).first():
            db.add(City(id=1, city_name="Mumbai"))
        if not db.query(CyberCell).filter(CyberCell.id == 1).first():
            db.add(CyberCell(id=1, cyber_cell_name="Mumbai Cell", admin_email="a@mm.test", city_id=1))
        db.commit()

        exp = db.query(User).filter(User.email == "mm_expert@epra.test").first()
        if not exp:
            exp = User(
                full_name="MM Expert",
                username="mm_expert",
                email="mm_expert@epra.test",
                phone_number="9998887776",
                password="dummy",
                role_id=3,
                cyber_cell_id=1,
                is_active=True,
            )
            db.add(exp)
            db.commit()
            db.refresh(exp)

        import uuid
        code_a = f"CASE-MM-{uuid.uuid4().hex[:6].upper()}"
        code_b = f"CASE-MM-{uuid.uuid4().hex[:6].upper()}"
        case_a = Case(
            case_id=code_a,
            title="Phishing Wire Fraud & Ransomware Malware Case",
            description="Wire transfer phishing attack, suspect invoice ledger, ransomware payload",
            priority="Critical",
            status="In Progress",
            cyber_expert_id=exp.id,
            created_by=exp.id,
        )
        case_b = Case(
            case_id=code_b,
            title="Isolated Case B",
            description="Unrelated mobile theft",
            priority="Low",
            status="Open",
            cyber_expert_id=exp.id,
            created_by=exp.id,
        )
        db.add_all([case_a, case_b])
        db.commit()
        tok = create_access_token({"user_id": exp.id, "role_id": exp.role_id})
        return {"Authorization": f"Bearer {tok}"}, code_a, code_b
    finally:
        db.close()


# ---------------------------------------------------------------------------
# 1. Image Retrieval (JPG/JPEG/PNG/BMP/TIFF/Grayscale/RGBA preserved)
# ---------------------------------------------------------------------------

def test_images_cbir_formats_preserved():
    headers, case_id, _ = _setup_case()
    person_img = sorted((PROJECT_ROOT / "datasets" / "images" / "persons").glob("*"))[0]
    orig_sha = compute_sha256(str(person_img))

    pil_src = Image.open(person_img)
    uploads = [
        ("p.jpg", "image/jpeg", pil_src.convert("RGB"), "JPEG"),
        ("p.jpeg", "image/jpeg", pil_src.convert("RGB"), "JPEG"),
        ("p.png", "image/png", pil_src.convert("RGB"), "PNG"),
        ("p.bmp", "image/bmp", pil_src.convert("RGB"), "BMP"),
        ("p.tiff", "image/tiff", pil_src.convert("RGB"), "TIFF"),
        ("p_gray.png", "image/png", pil_src.convert("L"), "PNG"),
        ("p_rgba.png", "image/png", pil_src.convert("RGBA"), "PNG"),
    ]
    ev_ids = []
    for fname, mime, im, fmt in uploads:
        buf = io.BytesIO()
        im.save(buf, format=fmt)
        r = client.post(
            f"/cases/{case_id}/evidence",
            headers=headers,
            files={"file": (fname, buf.getvalue(), mime)},
            data={"category": "Persons"},
        )
        assert r.status_code == 201, r.text
        ev_ids.append(r.json()["evidence_id"])

    # Existing CBIR compare + new unified retrieval both succeed and agree cleanly
    cbir_r = client.post(f"/cases/{case_id}/cbir/compare", headers=headers, json={"query_evidence_id": ev_ids[0], "top_k": 5})
    assert cbir_r.status_code == 200
    assert len(cbir_r.json()["matches"]) == 5

    mm_r = client.post(f"/cases/{case_id}/retrieval/search", headers=headers, json={"query_evidence_id": ev_ids[0], "top_k": 5})
    assert mm_r.status_code == 200
    assert mm_r.json()["results"][0]["matching_method"] in ("IMAGE_CBIR_FUSION", "EXACT_FILE_DUPLICATE")
    assert compute_sha256(str(person_img)) == orig_sha


# ---------------------------------------------------------------------------
# 2. PDF Retrieval & Edge Cases
# ---------------------------------------------------------------------------

def test_pdf_extraction_retrieval_and_epra():
    headers, case_id, _ = _setup_case()
    pdf_a = _make_flate_pdf_bytes("Wire transfer phishing fraud invoice payment bank account 998877")
    pdf_b = _make_flate_pdf_bytes("Wire transfer phishing payment alert account 998877 verified")
    pdf_scan = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF\n"
    pdf_enc = b"%PDF-1.4\n1 0 obj\n<< /Encrypt 5 0 R >>\nendobj\n%%EOF\n"

    id_a = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("doc_a.pdf", pdf_a, "application/pdf")}).json()["evidence_id"]
    id_b = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("doc_b.pdf", pdf_b, "application/pdf")}).json()["evidence_id"]
    id_scan = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("scan.pdf", pdf_scan, "application/pdf")}).json()["evidence_id"]
    id_enc = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("locked.pdf", pdf_enc, "application/pdf")}).json()["evidence_id"]

    res = client.post(f"/cases/{case_id}/retrieval/search", headers=headers, json={"query_evidence_id": id_a, "top_k": 5}).json()
    assert res["query_processing_status"] == "MEASURED"
    by_ev = {r["evidence_id"]: r for r in res["results"] + res["unscored_items"]}
    assert by_ev[id_b]["processing_status"] == "MEASURED"
    assert by_ev[id_b]["similarity_score"] > 0.4
    assert by_ev[id_scan]["similarity_score"] is None
    assert by_ev[id_scan]["processing_status"] == "PENDING"
    assert by_ev[id_enc]["similarity_score"] is None
    assert by_ev[id_enc]["processing_status"] == "PASSWORD_PROTECTED"

    # EPRA SI: pdf_a MEASURED, scan/locked PENDING & None
    epra = client.post(f"/cases/{case_id}/epra/process", headers=headers, json={"demo_mode": False}).json()["ranked_evidence"]
    e_map = {x["evidence_id"]: x for x in epra}
    assert e_map[id_a]["semantic_status"] == "MEASURED" and e_map[id_a]["semantic_intelligence"] > 0.0
    assert e_map[id_scan]["semantic_status"] == "PENDING" and e_map[id_scan]["semantic_intelligence"] is None
    assert e_map[id_enc]["semantic_status"] == "PENDING" and e_map[id_enc]["semantic_intelligence"] is None


# ---------------------------------------------------------------------------
# 3. DOCX / DOC / RTF / TXT Retrieval & Edge Cases
# ---------------------------------------------------------------------------

def test_docx_doc_rtf_txt_retrieval():
    headers, case_id, _ = _setup_case()
    docx_a = _make_docx_bytes(["Phishing invoice fraud report targeting corporate wire account"])
    docx_b = _make_docx_bytes(["Corporate wire account phishing fraud ledger analysis"])
    docx_enc = b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1" + b"\x00" * 64 + b"EncryptedPackage"
    rtf_bytes = br"{\rtf1\ansi {\fonttbl\f0 Arial;} Phishing wire transfer fraud investigation report \par }"
    doc_bytes = b"Forensic phishing fraud summary document matching wire investigation"
    txt_bytes = b"Phishing wire transfer fraud memorandum"

    id_dx_a = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("a.docx", docx_a, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}).json()["evidence_id"]
    id_dx_b = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("b.docx", docx_b, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}).json()["evidence_id"]
    id_dx_enc = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("enc.docx", docx_enc, "application/octet-stream")}).json()["evidence_id"]
    id_rtf = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("memo.rtf", rtf_bytes, "application/rtf")}).json()["evidence_id"]
    id_doc = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("legacy.doc", doc_bytes, "application/msword")}).json()["evidence_id"]
    id_txt = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("note.txt", txt_bytes, "text/plain")}).json()["evidence_id"]

    res = client.post(f"/cases/{case_id}/retrieval/search", headers=headers, json={"query_evidence_id": id_dx_a, "top_k": 10}).json()
    scored_ids = {r["evidence_id"]: r for r in res["results"]}
    assert id_dx_b in scored_ids and scored_ids[id_dx_b]["similarity_score"] > 0.3
    assert id_rtf in scored_ids and scored_ids[id_rtf]["similarity_score"] > 0.2
    assert id_doc in scored_ids
    assert id_txt in scored_ids
    unscored_map = {r["evidence_id"]: r for r in res["unscored_items"]}
    assert unscored_map[id_dx_enc]["processing_status"] == "PASSWORD_PROTECTED"


# ---------------------------------------------------------------------------
# 4. XLSX / XLS / CSV Spreadsheet Retrieval
# ---------------------------------------------------------------------------

def test_xlsx_xls_csv_spreadsheet_retrieval():
    headers, case_id, _ = _setup_case()
    xlsx_a = _make_xlsx_bytes("WireLedger", [[("Account", ""), ("Amount", "")], [("ACC-998877", ""), ("50000", "SUM(B2:B2)")]])
    xlsx_b = _make_xlsx_bytes("WireLedger", [[("Account", ""), ("Amount", "")], [("ACC-998877", ""), ("50000", "SUM(B2:B2)")]])
    csv_c = b"Account,Amount,Formula\nACC-998877,50000,WireLedger\n"
    xls_d = b"WireLedger\tACC-998877\t50000\n"

    id_xa = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("ledger_a.xlsx", xlsx_a, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}).json()["evidence_id"]
    id_xb = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("ledger_b.xlsx", xlsx_b, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}).json()["evidence_id"]
    id_csv = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("ledger_c.csv", csv_c, "text/csv")}).json()["evidence_id"]
    id_xls = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("ledger_d.xls", xls_d, "application/vnd.ms-excel")}).json()["evidence_id"]

    res = client.post(f"/cases/{case_id}/retrieval/search", headers=headers, json={"query_evidence_id": id_xa, "top_k": 10}).json()
    assert res["query_metadata"]["formula_count"] == 1
    assert "WireLedger" in res["query_metadata"]["sheet_names"]
    scored = {r["evidence_id"]: r for r in res["results"]}
    assert scored[id_xb]["matching_method"] in ("STRUCTURED_SPREADSHEET_SIMILARITY", "EXACT_FILE_DUPLICATE")
    assert scored[id_xb]["similarity_score"] >= 0.99
    assert id_csv in scored and scored[id_csv]["similarity_score"] > 0.3
    assert id_xls in scored


# ---------------------------------------------------------------------------
# 5. EML / MSG / LOG / JSON Retrieval
# ---------------------------------------------------------------------------

def test_eml_msg_log_json_retrieval():
    headers, case_id, _ = _setup_case()
    eml_bytes = (
        b"From: attacker@evil.example\r\nTo: finance@victim.test\r\n"
        b"Date: Sun, 29 Nov 2026 10:15:00 +0000\r\nSubject: Urgent wire transfer\r\n\r\n"
        b"Login from 198.51.100.77 authorized wire transfer.\r\n"
    )
    msg_bytes = b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1" + b"\x00" * 32 + "attacker@evil.example Urgent wire transfer 198.51.100.77".encode("utf-16-le")
    log_bytes = b"2026-11-29T10:15:00Z ERROR Failed wire auth attacker@evil.example from 198.51.100.77\n"
    json_bytes = json.dumps({"timestamp": "2026-11-29T10:15:00Z", "actor": "attacker@evil.example", "ip": "198.51.100.77", "action": "wire transfer"}).encode("utf-8")
    bad_json = b"{broken: json"

    id_eml = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("mail.eml", eml_bytes, "message/rfc822")}).json()["evidence_id"]
    id_msg = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("mail.msg", msg_bytes, "application/octet-stream")}).json()["evidence_id"]
    id_log = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("sec.log", log_bytes, "text/plain")}).json()["evidence_id"]
    id_jsn = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("evt.json", json_bytes, "application/json")}).json()["evidence_id"]
    id_bad = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("bad.json", bad_json, "application/json")}).json()["evidence_id"]

    res = client.post(f"/cases/{case_id}/retrieval/search", headers=headers, json={"query_evidence_id": id_eml, "top_k": 10}).json()
    scored = {r["evidence_id"]: r for r in res["results"]}
    assert id_msg in scored and scored[id_msg]["similarity_score"] > 0.3
    assert id_log in scored and scored[id_log]["similarity_score"] > 0.3
    assert id_jsn in scored and scored[id_jsn]["similarity_score"] > 0.3
    assert scored[id_log]["matching_method"] == "EMAIL_LOG_ENTITY_TEXT"
    unscored = {r["evidence_id"]: r for r in res["unscored_items"]}
    assert unscored[id_bad]["processing_status"] == "CORRUPTED"


# ---------------------------------------------------------------------------
# 6. Video Keyframe Extraction -> CBIR & EPRA Integration
# ---------------------------------------------------------------------------

def test_video_keyframe_cbir_and_epra():
    headers, case_id, _ = _setup_case()
    person_img = sorted((PROJECT_ROOT / "datasets" / "images" / "persons").glob("*"))[0]
    vehicle_img = sorted((PROJECT_ROOT / "datasets" / "images" / "vehicles").glob("*"))[0]

    vid_person = _make_avi_bytes_from_image(person_img)
    vid_vehicle = _make_avi_bytes_from_image(vehicle_img)
    vid_corrupt = b"\x00\x00\x00\x18ftypmp42\x00\x00NOT_A_REAL_STREAM"

    id_vp = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("cam_person.avi", vid_person, "video/x-msvideo")}).json()["evidence_id"]
    id_vv = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("cam_vehicle.avi", vid_vehicle, "video/x-msvideo")}).json()["evidence_id"]
    id_img_p = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("ref_person.jpg", person_img.read_bytes(), "image/jpeg")}, data={"category": "Persons"}).json()["evidence_id"]
    id_vbad = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("corrupt.mp4", vid_corrupt, "video/mp4")}).json()["evidence_id"]

    res = client.post(f"/cases/{case_id}/retrieval/search", headers=headers, json={"query_evidence_id": id_vp, "top_k": 5}).json()
    assert res["query_processing_status"] == "MEASURED"
    assert res["query_metadata"]["keyframes_extracted"] >= 1
    scored = {r["evidence_id"]: r for r in res["results"]}
    # Keyframe CBIR against ref_person.jpg must beat unrelated vehicle video
    assert scored[id_img_p]["similarity_score"] > scored[id_vv]["similarity_score"]
    assert scored[id_img_p]["matching_method"] == "VIDEO_KEYFRAME_CBIR"
    unscored = {r["evidence_id"]: r for r in res["unscored_items"]}
    assert unscored[id_vbad]["processing_status"] in ("CORRUPTED", "NOT_APPLICABLE")

    # Video with valid keyframes gets MEASURED EPRA SI; corrupt video stays NOT_APPLICABLE
    epra = client.post(f"/cases/{case_id}/epra/process", headers=headers, json={"demo_mode": False}).json()["ranked_evidence"]
    e_map = {x["evidence_id"]: x for x in epra}
    assert e_map[id_vp]["semantic_status"] == "MEASURED" and e_map[id_vp]["semantic_intelligence"] is not None
    assert e_map[id_vbad]["semantic_status"] == "NOT_APPLICABLE" and e_map[id_vbad]["semantic_intelligence"] is None


# ---------------------------------------------------------------------------
# 7. Audio PCM Spectral + Transcript Retrieval
# ---------------------------------------------------------------------------

def test_audio_spectral_and_transcript_retrieval():
    headers, case_id, _ = _setup_case()
    wav_440_a = _make_wav_bytes(440.0)
    wav_440_b = _make_wav_bytes(445.0)
    wav_2400 = _make_wav_bytes(2400.0)
    wav_corrupt = b"RIFF_BROKEN_AUDIO"

    id_a1 = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("tone440_a.wav", wav_440_a, "audio/wav")}).json()["evidence_id"]
    id_a2 = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("tone445_b.wav", wav_440_b, "audio/wav")}).json()["evidence_id"]
    id_a3 = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("tone2400.wav", wav_2400, "audio/wav")}).json()["evidence_id"]
    id_abad = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("broken.wav", wav_corrupt, "audio/wav")}).json()["evidence_id"]

    res = client.post(f"/cases/{case_id}/retrieval/search", headers=headers, json={"query_evidence_id": id_a1, "top_k": 5}).json()
    scored = {r["evidence_id"]: r for r in res["results"]}
    assert scored[id_a2]["matching_method"] in ("AUDIO_SPECTRAL_COSINE", "EXACT_FILE_DUPLICATE")
    assert scored[id_a2]["similarity_score"] >= scored[id_a3]["similarity_score"]
    unscored = {r["evidence_id"]: r for r in res["unscored_items"]}
    assert unscored[id_abad]["processing_status"] == "CORRUPTED"

    # Also test companion transcript-enabled retrieval cleanly
    tr_dir = _MM_TMP / "tr_audio"
    tr_dir.mkdir(exist_ok=True)
    w1 = tr_dir / "call1.wav"
    w2 = tr_dir / "call2.wav"
    w1.write_bytes(wav_440_a)
    w2.write_bytes(wav_440_b)
    (tr_dir / "call1_transcript.txt").write_text("wire transfer phishing password reset", encoding="utf-8")
    (tr_dir / "call2_transcript.txt").write_text("wire transfer phishing confirmation", encoding="utf-8")
    tr_res = retrieve_multimodal_evidence(
        case_id="C_TR",
        case_evidence=[
            {"evidence_id": "A1", "file_path": str(w1), "case_id": "C_TR"},
            {"evidence_id": "A2", "file_path": str(w2), "case_id": "C_TR"},
        ],
        query_evidence_id="A1",
    )
    assert tr_res["results"][0]["matching_method"] == "AUDIO_SPECTRAL_AND_TRANSCRIPT"


# ---------------------------------------------------------------------------
# 8. Database, Archive, EXE Non-Execution & Edge Cases (Empty / Corrupt / Protected)
# ---------------------------------------------------------------------------

def test_database_binary_archive_and_edge_cases():
    headers, case_a, case_b = _setup_case()

    # Build two real SQLite evidence DBs safely in temp dir
    def _make_sqlite_bytes(tbl_sql: str, rows_sql: list[str]) -> bytes:
        p = _MM_TMP / f"ev_{os.urandom(4).hex()}.db"
        c = sqlite3.connect(str(p))
        c.execute(tbl_sql)
        for stmt in rows_sql:
            c.execute(stmt)
        c.commit()
        c.close()
        return p.read_bytes()

    db_a = _make_sqlite_bytes(
        "CREATE TABLE messages (sender TEXT, msg TEXT)",
        ["INSERT INTO messages VALUES ('attacker@evil.example', 'Send wire transfer payment')"],
    )
    db_b = _make_sqlite_bytes(
        "CREATE TABLE messages (sender TEXT, msg TEXT)",
        ["INSERT INTO messages VALUES ('attacker@evil.example', 'Wire transfer payment confirmed')"],
    )
    exe_bytes = b"MZ\x90\x00\x03\x00\x00\x00" + b"\x00" * 64
    empty_bytes = b""

    # Encrypted ZIP via raw ZipInfo flag_bits & 0x1
    enc_zip_buf = io.BytesIO()
    with zipfile.ZipFile(enc_zip_buf, "w") as zf:
        zf.writestr("secret_note.txt", b"hidden")
    zip_raw = bytearray(enc_zip_buf.getvalue())
    # Set bit 0 (encryption flag) in local file header (offset 6) & central directory (first PK\x01\x02)
    zip_raw[6] |= 0x01
    cd_idx = zip_raw.find(b"PK\x01\x02")
    if cd_idx != -1:
        zip_raw[cd_idx + 8] |= 0x01

    id_dba = client.post(f"/cases/{case_a}/evidence", headers=headers, files={"file": ("wa_a.db", db_a, "application/octet-stream")}).json()["evidence_id"]
    id_dbb = client.post(f"/cases/{case_a}/evidence", headers=headers, files={"file": ("wa_b.db", db_b, "application/octet-stream")}).json()["evidence_id"]
    id_exe = client.post(f"/cases/{case_a}/evidence", headers=headers, files={"file": ("malware.exe", exe_bytes, "application/x-msdownload")}).json()["evidence_id"]
    id_emp = client.post(f"/cases/{case_a}/evidence", headers=headers, files={"file": ("empty.txt", empty_bytes, "text/plain")}).json()["evidence_id"]
    id_zip = client.post(f"/cases/{case_a}/evidence", headers=headers, files={"file": ("locked.zip", bytes(zip_raw), "application/zip")}).json()["evidence_id"]

    # Case B upload to verify strict case isolation
    client.post(f"/cases/{case_b}/evidence", headers=headers, files={"file": ("iso_db.db", db_b, "application/octet-stream")})

    # Database retrieval works and isolates Case B
    res = client.post(f"/cases/{case_a}/retrieval/search", headers=headers, json={"query_evidence_id": id_dba, "top_k": 10}).json()
    assert res["candidates_evaluated"] == 4  # Case B item excluded!
    scored = {r["evidence_id"]: r for r in res["results"]}
    assert scored[id_dbb]["matching_method"] == "DATABASE_SCHEMA_CONTENT"
    assert scored[id_dbb]["similarity_score"] > 0.5

    unscored = {r["evidence_id"]: r for r in res["unscored_items"]}
    assert unscored[id_exe]["processing_status"] == "UNSUPPORTED_BINARY"
    assert unscored[id_exe]["similarity_score"] is None
    assert unscored[id_emp]["processing_status"] == "EMPTY"
    assert unscored[id_zip]["processing_status"] == "PASSWORD_PROTECTED"

    # Querying malware.exe directly returns safe static binary status without execution
    exe_query = client.post(f"/cases/{case_a}/retrieval/search", headers=headers, json={"query_evidence_id": id_exe, "top_k": 5}).json()
    assert exe_query["status"] == "UNSUPPORTED_BINARY"
    assert exe_query["query_metadata"]["executed"] is False

    # Direct file upload unified search endpoint
    up_r = client.post(
        f"/cases/{case_a}/retrieval/search-upload",
        headers=headers,
        files={"file": ("query.db", db_a, "application/octet-stream")},
        data={"target_modality": "DATABASE", "top_k": "5"},
    )
    assert up_r.status_code == 200, up_r.text
    assert up_r.json()["results"][0]["evidence_id"] in (id_dba, id_dbb)

    # Eligible listing endpoint
    el_r = client.get(f"/cases/{case_a}/retrieval/eligible", headers=headers)
    assert el_r.status_code == 200
    assert el_r.json()["total_items"] == 5


# ---------------------------------------------------------------------------
# 9. EPRA semantic_method Consistency, Audio Transcript SI, & Authorized PDF Download
# ---------------------------------------------------------------------------

def test_epra_semantic_method_and_pdf_report_download():
    from ai_modules.epra_v2.intelligence.semantic_analyzer import SemanticAnalyzer
    from ai_modules.epra_v2.models.evidence import Evidence as JanhviEvidence
    from ai_modules.epra_v2.models.metadata import Metadata as JanhviMetadata

    # Verify companion transcript audio extraction returns transcript text (MEASURED)
    wav_with_tr = _MM_TMP / "call_recording.wav"
    wav_with_tr.write_bytes(_make_wav_bytes(440.0))
    (_MM_TMP / "call_recording_transcript.txt").write_text(
        "Wire transfer phishing instruction confirmed over phone call",
        encoding="utf-8",
    )
    wav_no_tr = _MM_TMP / "ambient_noise.wav"
    wav_no_tr.write_bytes(_make_wav_bytes(440.0))

    ev_tr = JanhviEvidence(metadata=JanhviMetadata(
        file_name=wav_with_tr.name,
        extension=".wav",
        mime_type="audio/wav",
        size=wav_with_tr.stat().st_size,
        absolute_path=str(wav_with_tr),
        evidence_id="EV-TR-1",
        evidence_type="AUDIO",
    ))
    ev_no_tr = JanhviEvidence(metadata=JanhviMetadata(
        file_name=wav_no_tr.name,
        extension=".wav",
        mime_type="audio/wav",
        size=wav_no_tr.stat().st_size,
        absolute_path=str(wav_no_tr),
        evidence_id="EV-TR-0",
        evidence_type="AUDIO",
    ))

    assert "Wire transfer phishing" in (SemanticAnalyzer.extract_readable_text(ev_tr) or "")
    assert SemanticAnalyzer.extract_readable_text(ev_no_tr) is None

    headers, case_id, _ = _setup_case()
    pdf_a = _make_flate_pdf_bytes("Wire transfer phishing attack invoice ledger ransomware payload")
    wav_bytes = _make_wav_bytes(600.0)
    exe_bytes = b"MZ\x90\x00\x03\x00\x00\x00" + b"\x00" * 64

    id_pdf = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("report_src.pdf", pdf_a, "application/pdf")}).json()["evidence_id"]
    id_wav = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("clip.wav", wav_bytes, "audio/wav")}).json()["evidence_id"]
    id_exe = client.post(f"/cases/{case_id}/evidence", headers=headers, files={"file": ("dropper.exe", exe_bytes, "application/x-msdownload")}).json()["evidence_id"]

    # Run EPRA analysis and verify semantic_method + normalized evidence_type
    proc_r = client.post(f"/cases/{case_id}/epra/process", headers=headers, json={"demo_mode": False})
    assert proc_r.status_code == 200, proc_r.text
    proc_map = {x["evidence_id"]: x for x in proc_r.json()["ranked_evidence"]}
    assert proc_map[id_pdf]["semantic_status"] == "MEASURED"
    assert proc_map[id_pdf]["semantic_method"] == "Text / Content TF-IDF"
    assert proc_map[id_wav]["semantic_status"] == "NOT_APPLICABLE"
    assert proc_map[id_wav]["semantic_method"] == "Not Applicable"
    assert proc_map[id_exe]["semantic_status"] == "NOT_APPLICABLE"
    assert proc_map[id_exe]["semantic_intelligence"] is None

    # GET /epra/evidence & /summary & /epra/evidence/{id} stay normalized & consistent
    ranked_r = client.get(f"/cases/{case_id}/epra/evidence", headers=headers)
    assert ranked_r.status_code == 200
    r_map = {x["evidence_id"]: x for x in ranked_r.json()}
    assert r_map[id_pdf]["evidence_type"] == "PDF"
    assert r_map[id_pdf]["semantic_method"] == "Text / Content TF-IDF"
    assert r_map[id_wav]["evidence_type"] == "AUDIO"
    assert r_map[id_wav]["semantic_method"] == "Not Applicable"

    det_r = client.get(f"/cases/{case_id}/epra/evidence/{id_pdf}", headers=headers)
    assert det_r.status_code == 200
    assert det_r.json()["evidence_type"] == "PDF"
    assert det_r.json()["semantic_method"] == "Text / Content TF-IDF"

    # PDF Report Download: 401 unauthenticated, 403 unauthorized Cyber Expert, 200 authorized PDF
    no_auth = client.get(f"/reports/{case_id}/download")
    assert no_auth.status_code in (401, 403)

    db = SessionLocal()
    try:
        other_exp = db.query(User).filter(User.email == "mm_other_expert@epra.test").first()
        if not other_exp:
            other_exp = User(
                full_name="Other Expert",
                username="mm_other_expert",
                email="mm_other_expert@epra.test",
                phone_number="9991112223",
                password="dummy",
                role_id=3,
                cyber_cell_id=1,
                is_active=True,
            )
            db.add(other_exp)
            db.commit()
            db.refresh(other_exp)
        other_tok = create_access_token({"user_id": other_exp.id, "role_id": other_exp.role_id})
    finally:
        db.close()

    unauth_user = client.get(f"/reports/{case_id}/download", headers={"Authorization": f"Bearer {other_tok}"})
    assert unauth_user.status_code == 403

    dl_r = client.get(f"/reports/{case_id}/download", headers=headers)
    assert dl_r.status_code == 200, dl_r.text
    assert dl_r.headers.get("content-type", "").startswith("application/pdf")
    assert dl_r.content.startswith(b"%PDF-1.")
    assert len(dl_r.content) > 1500
