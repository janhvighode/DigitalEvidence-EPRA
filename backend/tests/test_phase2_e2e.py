"""
Phase 2 End-to-End Integration Verification Suite:
1. All 8 EPRA evidence types (Image, Video, PDF/Document, Audio, Email, System Log, Mobile Device, Computer/Digital File).
2. All 7 CBIR image categories (Persons, Laptops, Mobiles, Vehicles, Weapons, Documents, Crime Scene).
3. CBIR Semantic Score -> EPRA Semantic Intelligence (SI) & exact IPI/EPRA math verification.
4. Relationship Graph API (/cases/{case_id}/graph, /graph/node/{node_id}, /graph/path) + strict case isolation.
5. Suspect / Entity Ranking API (/cases/{case_id}/possible-entities*) + RBAC + ranking order.
"""

import io
import os
import sys
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
BACKEND_DIR = PROJECT_ROOT / "backend"
CBIR_DIR = PROJECT_ROOT / "ai_modules" / "cbir"

_PHASE2_TMP = Path(tempfile.mkdtemp(prefix="phase2_e2e_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_PHASE2_TMP / 'phase2_e2e.db').as_posix()}"
os.environ["CBIR_DATABASE_PATH"] = str(_PHASE2_TMP / "phase2_images.db")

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

import feature_database  # noqa: E402
from hash_verifier import compute_sha256  # noqa: E402

feature_database.DATABASE_PATH = str(_PHASE2_TMP / "phase2_images.db")
storage_service.BASE_UPLOAD_DIR = _PHASE2_TMP / "uploads"

Base.metadata.create_all(bind=engine)
client = TestClient(app)


def _setup_phase2_actors():
    db = SessionLocal()
    try:
        for rid, rname in [(1, "Administrator"), (2, "Investigator"), (3, "Cyber Expert")]:
            if not db.query(Role).filter(Role.id == rid).first():
                db.add(Role(id=rid, role_name=rname))
        db.commit()

        if not db.query(City).filter(City.id == 1).first():
            db.add(City(id=1, city_name="Mumbai"))
            db.commit()

        if not db.query(CyberCell).filter(CyberCell.id == 1).first():
            db.add(
                CyberCell(
                    id=1,
                    cyber_cell_name="Mumbai Cyber Cell",
                    admin_email="admin_p2@epra.test",
                    city_id=1,
                )
            )
            db.commit()

        expert = db.query(User).filter(User.email == "expert_p2@epra.test").first()
        if not expert:
            expert = User(
                full_name="Phase2 Cyber Expert",
                username="p2_expert",
                email="expert_p2@epra.test",
                phone_number="9999999991",
                password="hashed_dummy_password",
                role_id=3,
                cyber_cell_id=1,
                is_active=True,
            )
            db.add(expert)

        investigator = db.query(User).filter(User.email == "inv_p2@epra.test").first()
        if not investigator:
            investigator = User(
                full_name="Phase2 Investigator",
                username="p2_investigator",
                email="inv_p2@epra.test",
                phone_number="9999999992",
                password="hashed_dummy_password",
                role_id=2,
                cyber_cell_id=1,
                is_active=True,
            )
            db.add(investigator)
        db.commit()
        db.refresh(expert)
        db.refresh(investigator)

        case_a = db.query(Case).filter(Case.case_id == "CASE-P2-001").first()
        if not case_a:
            case_a = Case(
                case_id="CASE-P2-001",
                title="Ransomware Phishing Bank Fraud Investigation",
                description="Wire transfer phishing attack, bitcoin ransom wallet, malicious login from attacker IP",
                priority="High",
                status="In Progress",
                investigator_id=investigator.id,
                cyber_expert_id=expert.id,
                created_by=expert.id,
            )
            db.add(case_a)

        case_b = db.query(Case).filter(Case.case_id == "CASE-P2-002").first()
        if not case_b:
            case_b = Case(
                case_id="CASE-P2-002",
                title="Isolated Secondary Case",
                description="Separate device seizure",
                priority="Medium",
                status="Open",
                cyber_expert_id=expert.id,
                created_by=expert.id,
            )
            db.add(case_b)

        db.commit()
        db.refresh(case_a)
        db.refresh(case_b)

        expert_token = create_access_token({"user_id": expert.id, "role_id": expert.role_id})
        inv_token = create_access_token({"user_id": investigator.id, "role_id": investigator.role_id})
        return (
            {"Authorization": f"Bearer {expert_token}"},
            {"Authorization": f"Bearer {inv_token}"},
            case_a.case_id,
            case_b.case_id,
        )
    finally:
        db.close()


def test_all_8_evidence_types_cbir_epra_graph_and_suspect_ranking():
    expert_headers, inv_headers, case_a_id, case_b_id = _setup_phase2_actors()

    # ------------------------------------------------------------------
    # 1. Upload ALL 7 CBIR image categories (actual dataset files) + 1 exact duplicate image
    # ------------------------------------------------------------------
    cat_dirs = {
        "Persons": "persons",
        "Laptops": "laptops",
        "Mobiles": "mobiles",
        "Vehicles": "vehicles",
        "Weapons": "weapons",
        "Documents": "documents",
        "Crime Scene": "crime_scene",
    }
    original_hashes = {}
    uploaded_img_ids = {}

    for label, subdir in cat_dirs.items():
        img_file = sorted((PROJECT_ROOT / "datasets" / "images" / subdir).glob("*"))[0]
        original_hashes[label] = (img_file, compute_sha256(str(img_file)))
        res = client.post(
            f"/cases/{case_a_id}/evidence",
            headers=expert_headers,
            files={"file": (f"{subdir}_{img_file.name}", img_file.read_bytes(), "image/jpeg")},
            data={"category": label},
        )
        assert res.status_code == 201, res.text
        data = res.json()
        assert data["cbir_indexed"] is True
        uploaded_img_ids[label] = data["evidence_id"]

    # Exact duplicate copy of Persons image to verify SHA-256 duplicate edge + suspect scoring
    person_img_path = original_hashes["Persons"][0]
    dup_res = client.post(
        f"/cases/{case_a_id}/evidence",
        headers=expert_headers,
        files={"file": ("persons_dup_copy.jpg", person_img_path.read_bytes(), "image/jpeg")},
        data={"category": "Persons"},
    )
    assert dup_res.status_code == 201
    dup_img_id = dup_res.json()["evidence_id"]

    # ------------------------------------------------------------------
    # 2. Upload all non-image evidence categories among the 8 types
    # ------------------------------------------------------------------
    non_image_samples = [
        # Type 2: Video
        ("cctv_clip.mp4", b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom", "video/mp4", "Video", "VIDEO", "NOT_APPLICABLE"),
        # Type 3a: PDF (raw PDF container without text extractor -> PENDING / None)
        ("bank_statement.pdf", b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF", "application/pdf", "PDF Document", "PDF", "PENDING"),
        # Type 3b: Text Document (readable text with suspect identifier)
        ("fraud_notes.txt", b"Urgent phishing bank transfer notes linking attacker@evil.example and account ACC-998877.", "text/plain", "Document", "DOCUMENT", "MEASURED"),
        # Type 4: Audio
        ("call_recording.wav", b"RIFF\x24\x00\x00\x00WAVEfmt ", "audio/wav", "Audio", "AUDIO", "NOT_APPLICABLE"),
        # Type 5: Email
        ("phishing_mail.eml", b"From: attacker@evil.example\r\nTo: victim@bank.test\r\nSubject: Urgent wire transfer phishing\r\n\r\nSend bitcoin ransom payment to bc1qxy2kgdygjrsqtzq2n0yrf2493p83kkfjhx0wlh via 198.51.100.77.\r\n", "message/rfc822", "Email", "EMAIL", "MEASURED"),
        # Type 6: System Log
        ("auth_security.log", b"2026-11-29T10:00:00Z Failed login phishing attempt from 198.51.100.77 for attacker@evil.example\n", "text/plain", "Log", "LOG", "MEASURED"),
        # Type 7a: Mobile Device JSON extraction
        ("mobile_whatsapp_export.json", b'{"account": "ACC-998877", "sender": "attacker@evil.example", "ip": "198.51.100.77", "note": "wire transfer ransom"}', "application/json", "Document", "DOCUMENT", "MEASURED"),
        # Type 7b: Mobile Device SQLite DB
        ("msgstore.db", b"SQLite format 3\x00", "application/octet-stream", "Database / Mobile", "DATABASE", "NOT_APPLICABLE"),
        # Type 8a: Computer / Digital File (Executable)
        ("payload.exe", b"MZ\x90\x00\x03\x00\x00\x00", "application/x-msdownload", "Executable", "EXECUTABLE", "NOT_APPLICABLE"),
        # Type 8b: Computer / Digital File (CSV spreadsheet)
        ("transactions.csv", b"tx_id,account,notes\nTXN-101,ACC-998877,phishing wire transfer fraud\n", "text/csv", "Document", "SPREADSHEET", "MEASURED"),
    ]

    uploaded_non_images = {}
    for fname, payload, mime, expected_upload_type, expected_epra_type, expected_sem_status in non_image_samples:
        r = client.post(
            f"/cases/{case_a_id}/evidence",
            headers=expert_headers,
            files={"file": (fname, io.BytesIO(payload), mime)},
        )
        assert r.status_code == 201, f"Upload failed for {fname}: {r.text}"
        ev_id = r.json()["evidence_id"]
        assert r.json()["cbir_indexed"] is False
        assert r.json()["category"] == expected_upload_type, f"{fname}: got {r.json()['category']} expected {expected_upload_type}"
        uploaded_non_images[fname] = (ev_id, expected_epra_type, expected_sem_status)

    # Verify CBIR works across ALL 7 image categories
    for label, ev_id in uploaded_img_ids.items():
        c_res = client.post(
            f"/cases/{case_a_id}/cbir/compare",
            headers=expert_headers,
            json={"query_evidence_id": ev_id, "top_k": 5},
        )
        assert c_res.status_code == 200, c_res.text
        c_data = c_res.json()
        assert 1 <= len(c_data["matches"]) <= 5
        assert 0.0 <= c_data["semantic_score"] <= 1.0

    # ------------------------------------------------------------------
    # 3. Run EPRA and verify ALL 8 evidence types
    # ------------------------------------------------------------------
    epra_res = client.post(
        f"/cases/{case_a_id}/epra/process",
        headers=expert_headers,
        json={"demo_mode": False},
    )
    assert epra_res.status_code == 200, epra_res.text
    ranked = epra_res.json()["ranked_evidence"]
    by_id = {row["evidence_id"]: row for row in ranked}

    # Check Images (SI MEASURED and mathematically exact)
    for label, ev_id in uploaded_img_ids.items():
        row = by_id[ev_id]
        assert row["evidence_type"] == "IMAGE"
        assert row["semantic_status"] == "MEASURED"
        assert row["semantic_intelligence"] is not None
        expected_ipi = round(
            row["authenticity_risk"] * 0.15
            + row["context_intelligence"] * 0.20
            + row["behaviour_intelligence"] * 0.10
            + row["semantic_intelligence"] * 0.30
            + row["investigative_intelligence"] * 0.25,
            4,
        )
        assert abs(row["ipi"] - expected_ipi) < 1e-4

    # Check all non-image types for honest SI & status (NO fake scores!)
    for fname, (ev_id, expected_epra_type, expected_sem_status) in uploaded_non_images.items():
        row = by_id[ev_id]
        assert row["evidence_type"] == expected_epra_type, f"{fname}: got {row['evidence_type']}"
        assert row["semantic_status"] == expected_sem_status, f"{fname}: got {row['semantic_status']}"
        if expected_sem_status == "MEASURED":
            assert row["semantic_intelligence"] is not None
            assert 0.0 <= row["semantic_intelligence"] <= 1.0
        else:
            assert row["semantic_intelligence"] is None, f"{fname} must not fabricate SI!"

    # ------------------------------------------------------------------
    # 4. Run Suspect / Entity Ranking & verify API + RBAC
    # ------------------------------------------------------------------
    # Investigator should be denied (Cyber Expert only)
    forbidden_sr = client.post(f"/cases/{case_a_id}/possible-entities/process", headers=inv_headers)
    assert forbidden_sr.status_code == 403

    sr_res = client.post(f"/cases/{case_a_id}/possible-entities/process", headers=expert_headers)
    assert sr_res.status_code == 200, sr_res.text
    sr_data = sr_res.json()
    assert sr_data["total_entities_identified"] >= 4
    assert sr_data["limitations_note"] is not None  # binary video/audio/pdf/exe/db skipped safely

    entities = sr_data["ranked_entities"]
    # Verify descending EPRA score ranking
    scores = [e["total_epra_score"] for e in entities]
    assert scores == sorted(scores, reverse=True)
    # attacker@evil.example appears across fraud_notes.txt, phishing_mail.eml, auth_security.log, mobile_whatsapp_export.json
    top_entity = entities[0]
    assert top_entity["suspect_name"] == "attacker@evil.example"
    assert top_entity["linked_evidence_count"] == 4
    assert top_entity["rank"] == 1

    # Detail & Summary endpoints
    sum_res = client.get(f"/cases/{case_a_id}/possible-entities/summary", headers=expert_headers)
    assert sum_res.status_code == 200
    assert sum_res.json()["email_addresses"] >= 1

    det_res = client.get(
        f"/cases/{case_a_id}/possible-entities/{top_entity['suspect_id']}",
        headers=expert_headers,
    )
    assert det_res.status_code == 200
    assert len(det_res.json()["linked_evidence"]) == 4

    # ------------------------------------------------------------------
    # 5. Relationship Graph API + Path + Node Details + Case Isolation
    # ------------------------------------------------------------------
    graph_res = client.get(f"/cases/{case_a_id}/graph", headers=expert_headers)
    assert graph_res.status_code == 200, graph_res.text
    g = graph_res.json()
    assert g["case_id"] == case_a_id
    assert g["summary"]["duplicate_edges"] >= 1  # Persons + exact duplicate copy
    assert g["summary"]["cbir_edges"] >= 1
    assert g["summary"]["entity_edges"] >= 4
    assert g["summary"]["possible_suspect_nodes"] >= 4

    # Verify duplicate edge exists between Persons image and its duplicate copy
    p_id = uploaded_img_ids["Persons"]
    dup_edges = [
        e for e in g["edges"]
        if e["relationship_type"] == "EXACT_FILE_DUPLICATE"
        and {e["source_id"], e["target_id"]} == {p_id, dup_img_id}
    ]
    assert len(dup_edges) == 1

    # Node details endpoint
    node_res = client.get(
        f"/cases/{case_a_id}/graph/node/{top_entity['suspect_id']}",
        headers=expert_headers,
    )
    assert node_res.status_code == 200
    assert node_res.json()["suspect_name"] == "attacker@evil.example"

    missing_node = client.get(f"/cases/{case_a_id}/graph/node/NONEXISTENT_999", headers=expert_headers)
    assert missing_node.status_code == 404

    # Path between attacker@evil.example and phishing_mail.eml evidence node
    eml_ev_id = uploaded_non_images["phishing_mail.eml"][0]
    path_res = client.get(
        f"/cases/{case_a_id}/graph/path",
        headers=expert_headers,
        params={"source_id": eml_ev_id, "target_id": top_entity["suspect_id"]},
    )
    assert path_res.status_code == 200
    assert path_res.json()["status"] == "success"
    assert path_res.json()["path_length"] == 1

    # Case B isolation: empty graph & zero ranked entities
    g_b = client.get(f"/cases/{case_b_id}/graph", headers=expert_headers).json()
    assert g_b["summary"]["evidence_nodes"] == 0
    assert g_b["summary"]["possible_suspect_nodes"] == 0

    sr_b = client.get(f"/cases/{case_b_id}/possible-entities", headers=expert_headers).json()
    assert sr_b == []

    # Verify original dataset images were NEVER altered
    for label, (orig_path, orig_hash) in original_hashes.items():
        assert compute_sha256(str(orig_path)) == orig_hash, f"{label} original modified!"
