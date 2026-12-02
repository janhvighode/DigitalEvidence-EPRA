"""
Dual-Mode CBIR Integration, Security, Error-Handling & IR Evaluation Tests:
- Mode A (Image-Based Search): 110,464-dim vector preserved, stored compare & uploaded image search,
  corrupt/unsupported upload rejection (400), strict case isolation.
- Mode B (Text-Based Search): CLIP ViT-B/32 natural-language semantic image-text matching,
  ground-truth IR benchmark (Precision@5, Recall@5, F1@5, mAP, retrieval latency),
  empty/whitespace query handling (400), corrupt/unsupported evidence skipped honestly,
  unavailable CLIP model honest reporting (never fabricating keyword matches).
- RBAC & Multi-Modal Preservation + EPRA SI integration verification.
"""

import io
import os
import sys
import tempfile
import uuid
import zlib
from pathlib import Path

import numpy as np
import cv2
from fastapi.testclient import TestClient
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
BACKEND_DIR = PROJECT_ROOT / "backend"
CBIR_DIR = PROJECT_ROOT / "ai_modules" / "cbir"

_DUAL_TMP = Path(tempfile.mkdtemp(prefix="dual_cbir_test_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_DUAL_TMP / 'dual_cbir.db').as_posix()}"
os.environ["CBIR_DATABASE_PATH"] = str(_DUAL_TMP / "dual_images.db")
os.environ["JWT_SECRET_KEY"] = "DualModeCBIRSecretKey_Min32Chars_2026"
os.environ["CBIR_CLIP_LOCAL_ONLY"] = "1"
os.environ.pop("CBIR_CLIP_ENABLED", None)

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
from clip_semantic_search import reset_clip_cache, search_images_by_semantic_text  # noqa: E402
from unified_retrieval import retrieve_evidence  # noqa: E402

cbir_config.DEFAULT_FEATURE_FOLDER = str(_DUAL_TMP / "features")
feature_database.DATABASE_PATH = str(_DUAL_TMP / "dual_images.db")
feature_extractor.FEATURE_FOLDER = str(_DUAL_TMP / "features")
storage_service.BASE_UPLOAD_DIR = _DUAL_TMP / "uploads"

Base.metadata.create_all(bind=engine)
client = TestClient(app)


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


def _setup_two_users_and_cases():
    db = SessionLocal()
    try:
        if not db.query(Role).filter(Role.id == 3).first():
            db.add(Role(id=3, role_name="Cyber Expert"))
        if not db.query(City).filter(City.id == 1).first():
            db.add(City(id=1, city_name="Mumbai"))
        if not db.query(CyberCell).filter(CyberCell.id == 1).first():
            db.add(CyberCell(id=1, cyber_cell_name="Mumbai Cell", admin_email="a@dual.test", city_id=1))
        db.commit()

        exp1 = db.query(User).filter(User.email == "dual_expert1@epra.test").first()
        if not exp1:
            exp1 = User(
                full_name="Dual Expert One",
                username=f"dual_exp1_{uuid.uuid4().hex[:6]}",
                email="dual_expert1@epra.test",
                phone_number="9990001111",
                password="dummy",
                role_id=3,
                cyber_cell_id=1,
                is_active=True,
            )
            db.add(exp1)
            db.commit()
            db.refresh(exp1)

        exp2 = db.query(User).filter(User.email == "dual_expert2@epra.test").first()
        if not exp2:
            exp2 = User(
                full_name="Dual Expert Two",
                username=f"dual_exp2_{uuid.uuid4().hex[:6]}",
                email="dual_expert2@epra.test",
                phone_number="9990002222",
                password="dummy",
                role_id=3,
                cyber_cell_id=1,
                is_active=True,
            )
            db.add(exp2)
            db.commit()
            db.refresh(exp2)

        case_a_code = f"CASE-DUAL-A-{uuid.uuid4().hex[:6].upper()}"
        case_b_code = f"CASE-DUAL-B-{uuid.uuid4().hex[:6].upper()}"

        case_a = Case(
            case_id=case_a_code,
            title="Dual-Mode Forensic Investigation A",
            description="Multi-category seized devices and crime scene images",
            priority="High",
            status="In Progress",
            cyber_expert_id=exp1.id,
            created_by=exp1.id,
        )
        case_b = Case(
            case_id=case_b_code,
            title="Isolated Investigation B",
            description="Separate case handled by Expert Two",
            priority="Medium",
            status="Open",
            cyber_expert_id=exp2.id,
            created_by=exp2.id,
        )
        db.add_all([case_a, case_b])
        db.commit()

        h1 = {"Authorization": f"Bearer {create_access_token({'user_id': exp1.id, 'role_id': exp1.role_id})}"}
        h2 = {"Authorization": f"Bearer {create_access_token({'user_id': exp2.id, 'role_id': exp2.role_id})}"}
        return h1, h2, case_a_code, case_b_code
    finally:
        db.close()


def _upload_dataset_image(headers, case_id: str, rel_path: str, category: str, target_name: str | None = None) -> str:
    img_path = PROJECT_ROOT / "datasets" / "images" / rel_path
    assert img_path.exists(), f"Missing dataset image: {img_path}"
    fname = target_name or img_path.name
    r = client.post(
        f"/cases/{case_id}/evidence",
        headers=headers,
        files={"file": (fname, img_path.read_bytes(), "image/jpeg")},
        data={"category": category},
    )
    assert r.status_code == 201, f"Upload failed for {rel_path}: {r.text}"
    return r.json()["evidence_id"]


def _average_precision_at_k(ranked_ids: list[str], relevant_ids: set[str], k: int = 5) -> float:
    if not relevant_ids:
        return 0.0
    hits = 0
    precision_sum = 0.0
    for idx, eid in enumerate(ranked_ids[:k], start=1):
        if eid in relevant_ids:
            hits += 1
            precision_sum += hits / idx
    return precision_sum / min(len(relevant_ids), k)


def test_mode_a_preserved_110464_stored_upload_and_error_cases():
    h1, h2, case_a, case_b = _setup_two_users_and_cases()

    ev_laptop = _upload_dataset_image(h1, case_a, "laptops/laptop1.jpg", "Laptops")
    ev_mobile = _upload_dataset_image(h1, case_a, "mobiles/mobile1.jpg", "Mobiles")
    ev_vehicle = _upload_dataset_image(h1, case_a, "vehicles/car 1.jpg", "Vehicles")
    ev_weapon = _upload_dataset_image(h1, case_a, "weapons/gun1.jpg", "Weapons")
    ev_doc = _upload_dataset_image(h1, case_a, "documents/invoce.jpg", "Documents")
    ev_scene = _upload_dataset_image(h1, case_a, "crime_scene/scene1.jpg", "Crime Scene")
    ev_person = _upload_dataset_image(h1, case_a, "persons/person1.jpg", "Persons")

    # Isolated evidence in Case B
    ev_case_b = _upload_dataset_image(h2, case_b, "laptops/laptop1.jpg", "Laptops", target_name="caseb_laptop.jpg")

    # 1. Verify exact 110,464-dim preserved feature extraction
    img_bgr = cv2.imread(str(PROJECT_ROOT / "datasets" / "images" / "laptops" / "laptop1.jpg"))
    assert img_bgr is not None
    vec = feature_extractor.extract_features(img_bgr)
    assert vec is not None and vec.shape == (110464,)

    # 2. Stored image CBIR compare (Mode A)
    res = client.post(
        f"/cases/{case_a}/cbir/compare",
        headers=h1,
        json={"query_evidence_id": ev_laptop, "top_k": 5},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["mode"] == "image_based"
    assert body["query_evidence_id"] == ev_laptop
    assert len(body["matches"]) == 5
    for m in body["matches"]:
        assert m["evidence_id"] != ev_case_b
        assert m["retrieval_method"] == "CBIR 110,464-dim Multi-Signal Fusion"
        assert 0.0 <= float(m["relevance_score"]) <= 1.0
        assert isinstance(m["explanation"], str) and len(m["explanation"]) > 10

    # 3. Uploaded image CBIR search (Mode A) with modified JPEG crop
    src = Image.open(PROJECT_ROOT / "datasets" / "images" / "laptops" / "laptop1.jpg").convert("RGB")
    buf = io.BytesIO()
    src.save(buf, format="PNG")
    up_res = client.post(
        f"/cases/{case_a}/cbir/search-upload",
        headers=h1,
        files={"file": ("query_laptop.png", buf.getvalue(), "image/png")},
        data={"top_k": "5"},
    )
    assert up_res.status_code == 200, up_res.text
    up_body = up_res.json()
    assert up_body["mode"] == "image_based"
    assert str(up_body["query_evidence_id"]).startswith("QUERY_")
    assert "110,464-dim" in up_body["retrieval_method"]
    assert up_body["matches"][0]["evidence_id"] == ev_laptop
    assert all(m["evidence_id"] != ev_case_b for m in up_body["matches"])

    # 4. Corrupt image and unsupported file rejected cleanly on /search-upload
    bad_img = client.post(
        f"/cases/{case_a}/cbir/search-upload",
        headers=h1,
        files={"file": ("corrupt.jpg", b"not-a-real-jpeg-stream", "image/jpeg")},
        data={"top_k": "5"},
    )
    assert bad_img.status_code == 400

    bad_ext = client.post(
        f"/cases/{case_a}/cbir/search-upload",
        headers=h1,
        files={"file": ("script.txt", b"black laptop text", "text/plain")},
        data={"top_k": "5"},
    )
    assert bad_ext.status_code == 400

    # Ensure unused IDs still exercised
    assert all(eid for eid in (ev_mobile, ev_vehicle, ev_weapon, ev_doc, ev_scene, ev_person))


def test_mode_b_clip_text_search_ir_metrics_security_and_failures():
    h1, h2, case_a, case_b = _setup_two_users_and_cases()

    # Populate Case A with all 6 object/scene categories + 6 distinct person images
    # Note: upload filenames intentionally neutral (item_01..item_12) to prove ranking uses
    # visual CLIP semantics rather than filename keywords.
    ev_laptop = _upload_dataset_image(h1, case_a, "laptops/laptop1.jpg", "Laptops", target_name="ev_01.jpg")
    ev_mobile = _upload_dataset_image(h1, case_a, "mobiles/mobile1.jpg", "Mobiles", target_name="ev_02.jpg")
    ev_vehicle = _upload_dataset_image(h1, case_a, "vehicles/car 1.jpg", "Vehicles", target_name="ev_03.jpg")
    ev_weapon = _upload_dataset_image(h1, case_a, "weapons/gun1.jpg", "Weapons", target_name="ev_04.jpg")
    ev_doc = _upload_dataset_image(h1, case_a, "documents/invoce.jpg", "Documents", target_name="ev_05.jpg")
    ev_scene = _upload_dataset_image(h1, case_a, "crime_scene/scene1.jpg", "Crime Scene", target_name="ev_06.jpg")

    person_ids: set[str] = set()
    for idx in range(1, 7):
        person_ids.add(
            _upload_dataset_image(
                h1,
                case_a,
                f"persons/person{idx}.jpg",
                "Persons",
                target_name=f"ev_p_{idx:02d}.jpg",
            )
        )

    # Corrupt image rejected cleanly on upload (400), and non-image TXT in Case A must NOT receive fake CLIP scores
    corrupt_r = client.post(
        f"/cases/{case_a}/evidence",
        headers=h1,
        files={"file": ("broken_photo.jpg", b"corrupt-jpeg-payload", "image/jpeg")},
        data={"category": "Mobiles"},
    )
    assert corrupt_r.status_code == 400

    txt_r = client.post(
        f"/cases/{case_a}/evidence",
        headers=h1,
        files={"file": ("notes.txt", b"Find a black laptop with a broken screen", "text/plain")},
        data={"category": "Documents"},
    )
    assert txt_r.status_code == 201
    ev_txt = txt_r.json()["evidence_id"]

    # Direct CLIP engine check with corrupt image + unsupported format on disk -> honest invalid_skipped
    corrupt_disk_path = _DUAL_TMP / "corrupt_on_disk.jpg"
    corrupt_disk_path.write_bytes(b"corrupt-jpeg-payload")
    exe_disk_path = _DUAL_TMP / "payload.exe"
    exe_disk_path.write_bytes(b"MZ-dummy")
    skip_check = search_images_by_semantic_text(
        case_id=case_a,
        query_text="Find a black laptop with a broken screen.",
        case_evidence=[
            {"case_id": case_a, "evidence_id": "EV_CORRUPT_DISK", "file_name": "corrupt_on_disk.jpg", "image_path": str(corrupt_disk_path), "category": "Mobiles"},
            {"case_id": case_a, "evidence_id": "EV_EXE_DISK", "file_name": "payload.exe", "image_path": str(exe_disk_path), "category": "Documents"},
            {"case_id": case_a, "evidence_id": ev_laptop, "file_name": "ev_01.jpg", "image_path": str(PROJECT_ROOT / "datasets" / "images" / "laptops" / "laptop1.jpg"), "category": "Laptops"},
        ],
        top_k=5,
    )
    skipped_ids = {s["evidence_id"] for s in skip_check["invalid_skipped"]}
    assert {"EV_CORRUPT_DISK", "EV_EXE_DISK"}.issubset(skipped_ids)
    assert [m["evidence_id"] for m in skip_check["matches"]] == [ev_laptop]

    # Case B distinct evidence (must NEVER leak into Case A)
    ev_case_b = _upload_dataset_image(h2, case_b, "laptops/laptop1.jpg", "Laptops", target_name="secret_b.jpg")

    # 1. Capabilities endpoint
    cap_r = client.get(f"/cases/{case_a}/cbir/capabilities", headers=h1)
    assert cap_r.status_code == 200, cap_r.text
    caps = cap_r.json()
    assert caps["mode_a_image_based"]["available"] is True
    assert "110,464-dim" in caps["mode_a_image_based"]["retrieval_method"]
    assert caps["mode_b_text_based"]["available"] is True
    assert caps["mode_b_text_based"]["embedding_dim"] == 512

    # 2. Ground-truth IR evaluation over 7 natural-language semantic queries
    benchmark = [
        ("Find a black laptop with a broken screen.", {ev_laptop}),
        ("A smartphone mobile phone with a cracked glass display.", {ev_mobile}),
        ("A parked car motor vehicle outdoors.", {ev_vehicle}),
        ("A handgun firearm pistol weapon.", {ev_weapon}),
        ("A printed invoice document sheet of paper.", {ev_doc}),
        ("An indoor crime scene room.", {ev_scene}),
        ("Close-up portrait of a person's face.", person_ids),
    ]

    p5_list, r5_list, f1_list, ap_list, lat_list = [], [], [], [], []
    top1_hits = 0

    print("\n--- Mode B CLIP Text-to-Image IR Evaluation ---")
    for query_text, relevant in benchmark:
        resp = client.post(
            f"/cases/{case_a}/cbir/search-text",
            headers=h1,
            json={"query_text": query_text, "top_k": 5},
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["status"] == "Success"
        assert data["processing_status"] == "MEASURED"
        assert data["mode"] == "text_based"
        assert "CLIP ViT-B/32" in data["retrieval_method"]
        assert len(data["matches"]) == 5

        ranked_ids = [m["evidence_id"] for m in data["matches"]]
        assert ev_case_b not in ranked_ids
        assert ev_txt not in ranked_ids

        for m in data["matches"]:
            assert 0.0 <= float(m["relevance_score"]) <= 1.0
            assert 0.0 <= float(m["relevance_percentage"]) <= 100.0
            assert "raw_clip_cosine" in m
            assert query_text in m["explanation"]
            assert "CLIP ViT-B/32" in m["retrieval_method"]

        hits_in_k = sum(1 for eid in ranked_ids if eid in relevant)
        prec5 = hits_in_k / 5.0
        rec5 = hits_in_k / len(relevant)
        f1_5 = (2 * prec5 * rec5 / (prec5 + rec5)) if (prec5 + rec5) > 0 else 0.0
        ap5 = _average_precision_at_k(ranked_ids, relevant, k=5)

        if ranked_ids[0] in relevant:
            top1_hits += 1

        p5_list.append(prec5)
        r5_list.append(rec5)
        f1_list.append(f1_5)
        ap_list.append(ap5)
        lat_list.append(float(data["retrieval_time_ms"]))

        top1 = data["matches"][0]
        print(
            f"Query={query_text!r} -> Top1={top1['evidence_id']} [{top1['category']}] "
            f"rel={top1['relevance_percentage']}% cos={top1['raw_clip_cosine']} "
            f"P@5={prec5:.3f} R@5={rec5:.3f} F1={f1_5:.3f} AP={ap5:.3f} t={data['retrieval_time_ms']}ms"
        )

    mean_p5 = sum(p5_list) / len(p5_list)
    mean_r5 = sum(r5_list) / len(r5_list)
    mean_f1 = sum(f1_list) / len(f1_list)
    map5 = sum(ap_list) / len(ap_list)
    mean_lat = sum(lat_list) / len(lat_list)

    print(
        f"Aggregate (N={len(benchmark)} queries): Top-1={top1_hits}/{len(benchmark)} "
        f"Precision@5={mean_p5:.4f} Recall@5={mean_r5:.4f} F1@5={mean_f1:.4f} "
        f"mAP@5={map5:.4f} AvgLatency={mean_lat:.2f}ms"
    )

    assert top1_hits == len(benchmark), f"Expected 7/7 Top-1 semantic hits, got {top1_hits}"
    assert map5 >= 0.90

    # 3. Unified retrieval module direct check for clip_text query_type
    direct = retrieve_evidence(
        case_id=case_a,
        query_type="clip_text",
        query_text="Find a black laptop with a broken screen.",
        top_k=5,
    )
    assert direct["status"] == "Success"
    assert direct["matches"][0]["evidence_id"] == ev_laptop

    # 4. Empty / whitespace queries rejected with 400
    for empty_q in ("", "   \t\n  "):
        bad_q = client.post(
            f"/cases/{case_a}/cbir/search-text",
            headers=h1,
            json={"query_text": empty_q, "top_k": 5},
        )
        assert bad_q.status_code == 400

    # 5. Case isolation & RBAC enforcement
    unauth = client.post(f"/cases/{case_a}/cbir/search-text", json={"query_text": "laptop", "top_k": 5})
    assert unauth.status_code == 401

    forbidden = client.post(
        f"/cases/{case_a}/cbir/search-text",
        headers=h2,
        json={"query_text": "laptop", "top_k": 5},
    )
    assert forbidden.status_code == 403

    # 6. Unavailable CLIP model must return honest unavailable status (NO fake keyword fallback)
    try:
        os.environ["CBIR_CLIP_ENABLED"] = "false"
        reset_clip_cache()
        unavail_r = client.post(
            f"/cases/{case_a}/cbir/search-text",
            headers=h1,
            json={"query_text": "Find a black laptop with a broken screen.", "top_k": 5},
        )
        assert unavail_r.status_code == 200, unavail_r.text
        unavail = unavail_r.json()
        assert unavail["status"] == "unavailable"
        assert unavail["processing_status"] == "MODEL_UNAVAILABLE"
        assert unavail["matches"] == []
        assert unavail["semantic_score"] is None
    finally:
        os.environ.pop("CBIR_CLIP_ENABLED", None)
        reset_clip_cache()


def test_multimodal_and_epra_si_preserved():
    h1, _, case_a, _ = _setup_two_users_and_cases()

    ev_laptop = _upload_dataset_image(h1, case_a, "laptops/laptop1.jpg", "Laptops")
    ev_scene = _upload_dataset_image(h1, case_a, "crime_scene/scene1.jpg", "Crime Scene")

    pdf_bytes = _make_flate_pdf_bytes("Forensic wire fraud invoice and black laptop serial inspection")
    r_pdf = client.post(
        f"/cases/{case_a}/evidence",
        headers=h1,
        files={"file": ("audit_report.pdf", pdf_bytes, "application/pdf")},
        data={"category": "Documents"},
    )
    assert r_pdf.status_code == 201
    ev_pdf = r_pdf.json()["evidence_id"]

    # Existing multi-modal search still works cleanly
    mm_r = client.post(
        f"/cases/{case_a}/retrieval/search",
        headers=h1,
        json={"query_evidence_id": ev_laptop, "top_k": 5},
    )
    assert mm_r.status_code == 200, mm_r.text
    assert any(item["evidence_id"] == ev_scene for item in mm_r.json()["results"])

    # Mode B also runs cleanly alongside PDF evidence (PDF does not get scored as fake image)
    txt_r = client.post(
        f"/cases/{case_a}/cbir/search-text",
        headers=h1,
        json={"query_text": "black laptop broken screen", "top_k": 5},
    )
    assert txt_r.status_code == 200
    assert txt_r.json()["matches"][0]["evidence_id"] == ev_laptop
    assert all(m["evidence_id"] != ev_pdf for m in txt_r.json()["matches"])

    # EPRA prioritization pipeline calculates genuine SI & EPRA Score = round(IPI * 100, 2)
    epra_proc = client.post(f"/cases/{case_a}/epra/process", headers=h1)
    assert epra_proc.status_code == 200, epra_proc.text

    epra_ev = client.get(f"/cases/{case_a}/epra/evidence", headers=h1)
    assert epra_ev.status_code == 200, epra_ev.text
    rows = epra_ev.json()["items"] if "items" in epra_ev.json() else epra_ev.json()
    assert len(rows) >= 3
    for row in rows:
        si = float(row["semantic_intelligence"])
        ipi = float(row["ipi"])
        score = float(row["epra_score"])
        assert 0.0 <= si <= 1.0
        assert abs(score - round(ipi * 100.0, 2)) <= 0.02
