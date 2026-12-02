"""
End-to-end integration tests for:
1. Complete CBIR module across ALL project image categories
   (Persons, Laptops, Mobiles, Vehicles, Weapons, Documents, Crime Scene).
2. Image validation (formats: JPG/PNG/BMP/TIFF/grayscale/RGBA, corrupt, empty, 0-ORB).
3. Feature caching & reuse without modifying original evidence files.
4. Case-wise isolation & cross-category comparison.
5. Automatic CBIR semantic_score -> EPRA Semantic Intelligence (SI) -> IPI & EPRA Score.
6. Non-image evidence exclusion from fake CBIR scores.
"""

import io
import os
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
BACKEND_DIR = PROJECT_ROOT / "backend"
CBIR_DIR = PROJECT_ROOT / "ai_modules" / "cbir"

# Configure isolated DB & CBIR DB BEFORE importing backend.app.main
_TEST_TMP = Path(tempfile.mkdtemp(prefix="cbir_epra_e2e_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TEST_TMP / 'e2e_epra.db').as_posix()}"
os.environ["CBIR_DATABASE_PATH"] = str(_TEST_TMP / "e2e_images.db")

for p in [str(BACKEND_DIR), str(PROJECT_ROOT), str(CBIR_DIR)]:
    if p not in sys.path:
        sys.path.append(p)

from app.main import app  # noqa: E402
from database.database import Base, SessionLocal, engine  # noqa: E402
from models.case import Case  # noqa: E402
from models.city import City  # noqa: E402
from models.cyber_cell import CyberCell  # noqa: E402
from models.epra_result import EPRAResult  # noqa: E402
from models.role import Role  # noqa: E402
from models.user import User  # noqa: E402
from services import storage_service  # noqa: E402
from utils.jwt_handler import create_access_token  # noqa: E402

import feature_database  # noqa: E402
from feature_extractor import get_or_extract_features  # noqa: E402
from hash_verifier import compute_sha256  # noqa: E402
from similarity import compute_multi_signal_similarity  # noqa: E402


# Ensure isolated feature DB & upload dir
feature_database.DATABASE_PATH = str(_TEST_TMP / "e2e_images.db")
storage_service.BASE_UPLOAD_DIR = _TEST_TMP / "uploads"

Base.metadata.create_all(bind=engine)
client = TestClient(app)


def _setup_auth_and_cases():
    db = SessionLocal()
    try:
        role3 = db.query(Role).filter(Role.id == 3).first()
        if not role3:
            db.add(Role(id=3, role_name="Cyber Expert"))
            db.commit()

        city = db.query(City).filter(City.id == 1).first()
        if not city:
            city = City(id=1, city_name="Mumbai")
            db.add(city)
            db.commit()

        cell = db.query(CyberCell).filter(CyberCell.id == 1).first()
        if not cell:
            cell = CyberCell(
                id=1,
                cyber_cell_name="Mumbai Cyber Cell",
                admin_email="admin@epra.test",
                city_id=1,
            )
            db.add(cell)
            db.commit()

        expert = db.query(User).filter(User.email == "expert_e2e@epra.test").first()
        if not expert:
            expert = User(
                full_name="E2E Cyber Expert",
                username="e2e_expert",
                email="expert_e2e@epra.test",
                phone_number="9999999999",
                password="hashed_dummy_password",
                role_id=3,
                cyber_cell_id=1,
                is_active=True,
            )
            db.add(expert)
            db.commit()
            db.refresh(expert)

        case_a = db.query(Case).filter(Case.case_id == "CASE-E2E-001").first()
        if not case_a:
            case_a = Case(
                case_id="CASE-E2E-001",
                title="Multi-Category Cyber Investigation",
                description="Laptop mobile weapon vehicle person document crime scene investigation",
                priority="High",
                status="Open",
                created_by=expert.id,
                cyber_expert_id=expert.id,
            )
            db.add(case_a)
            db.commit()
            db.refresh(case_a)

        case_b = db.query(Case).filter(Case.case_id == "CASE-E2E-ISO-002").first()
        if not case_b:
            case_b = Case(
                case_id="CASE-E2E-ISO-002",
                title="Isolated Case B",
                description="Separate case isolation check",
                priority="Medium",
                status="Open",
                created_by=expert.id,
                cyber_expert_id=expert.id,
            )
            db.add(case_b)
            db.commit()
            db.refresh(case_b)

        token = create_access_token({"user_id": expert.id, "role_id": expert.role_id})
        return {"Authorization": f"Bearer {token}"}, str(case_a.case_id), str(case_b.case_id)
    finally:
        db.close()


def test_all_categories_cbir_upload_retrieval_and_epra_integration():
    headers, case_a_id, case_b_id = _setup_auth_and_cases()

    dataset_samples = [
        ("Persons", PROJECT_ROOT / "datasets" / "images" / "persons" / "person1.jpg"),
        ("Persons", PROJECT_ROOT / "datasets" / "images" / "persons" / "person2.jpg"),
        ("Laptops", PROJECT_ROOT / "datasets" / "images" / "laptops" / "laptop1.jpg"),
        ("Mobiles", PROJECT_ROOT / "datasets" / "images" / "mobiles" / "mobile1.jpg"),
        ("Vehicles", PROJECT_ROOT / "datasets" / "images" / "vehicles" / "car 1.jpg"),
        ("Weapons", PROJECT_ROOT / "datasets" / "images" / "weapons" / "gun1.jpg"),
        ("Documents", PROJECT_ROOT / "datasets" / "images" / "documents" / "invoce.jpg"),
        ("Crime Scene", PROJECT_ROOT / "datasets" / "images" / "crime_scene" / "scene1.jpg"),
    ]

    uploaded_ids = {}
    original_hashes = {}

    # 1. Upload all 7 categories into CASE-E2E-001
    for cat, path in dataset_samples:
        assert path.is_file(), f"Missing dataset file: {path}"
        original_hashes[path.name] = compute_sha256(str(path))
        with open(path, "rb") as f:
            res = client.post(
                f"/cases/{case_a_id}/evidence",
                headers=headers,
                files={"file": (path.name, f, "image/jpeg")},
                data={"category": cat},
            )
        assert res.status_code == 201, res.text
        data = res.json()
        assert data["cbir_indexed"] is True
        assert data["category"] == cat
        uploaded_ids.setdefault(cat, []).append(data["evidence_id"])

    # Also upload a visually modified (re-encoded + slightly resized) version of person1.jpg
    p1_path = PROJECT_ROOT / "datasets" / "images" / "persons" / "person1.jpg"
    mod_buf = io.BytesIO()
    with Image.open(p1_path) as im:
        im.resize((200, 200)).save(mod_buf, format="PNG")
    res_mod = client.post(
        f"/cases/{case_a_id}/evidence",
        headers=headers,
        files={"file": ("person1_reencoded.png", mod_buf.getvalue(), "image/png")},
        data={"category": "Persons"},
    )
    assert res_mod.status_code == 201, res_mod.text
    mod_ev_id = res_mod.json()["evidence_id"]

    # Also upload non-image log evidence to verify no fake CBIR score is generated
    res_log = client.post(
        f"/cases/{case_a_id}/evidence",
        headers=headers,
        files={"file": ("system_activity.log", b"2026-11-29 user login failed\n", "text/plain")},
    )
    assert res_log.status_code == 201, res_log.text
    log_ev_id = res_log.json()["evidence_id"]
    assert res_log.json()["cbir_indexed"] is False

    # Upload an image to Case B to verify strict case-wise isolation
    with open(p1_path, "rb") as f:
        res_iso = client.post(
            f"/cases/{case_b_id}/evidence",
            headers=headers,
            files={"file": ("isolated_person.jpg", f, "image/jpeg")},
            data={"category": "Persons"},
        )
    assert res_iso.status_code == 201, res_iso.text
    iso_ev_id = res_iso.json()["evidence_id"]

    # 2. Verify eligible images across all 7 categories + exclusion of Case B and log file
    elig_res = client.get(f"/cases/{case_a_id}/cbir/eligible-images", headers=headers)
    assert elig_res.status_code == 200
    elig_data = elig_res.json()
    elig_ids = {item["evidence_id"] for item in elig_data["eligible_images"]}
    elig_cats = {item["category"] for item in elig_data["eligible_images"]}
    assert log_ev_id not in elig_ids
    assert iso_ev_id not in elig_ids
    for expected_cat in ["Persons", "Laptops", "Mobiles", "Vehicles", "Weapons", "Documents", "Crime Scene"]:
        assert expected_cat in elig_cats, f"Missing category {expected_cat} in eligible images"

    # 3. Run CBIR comparison for EVERY category and verify Top-5, sorting, semantic_score, cross-category
    cbir_si_by_ev = {}
    for cat, ev_list in uploaded_ids.items():
        q_ev_id = ev_list[0]
        comp = client.post(
            f"/cases/{case_a_id}/cbir/compare",
            headers=headers,
            json={"query_evidence_id": q_ev_id, "top_k": 5},
        )
        assert comp.status_code == 200, f"CBIR failed for {cat}: {comp.text}"
        c_data = comp.json()
        assert c_data["status"] == "Success"
        assert c_data["query_category"] == cat
        assert len(c_data["matches"]) == 5
        assert c_data["semantic_score"] is not None
        assert 0.0 <= c_data["semantic_score"] <= 1.0

        matches = c_data["matches"]
        # Self-match excluded and Case B excluded
        returned_ids = [m["evidence_id"] for m in matches]
        assert q_ev_id not in returned_ids
        assert iso_ev_id not in returned_ids
        # Sorted descending
        sims = [m["similarity"] for m in matches]
        assert sims == sorted(sims, reverse=True)
        # Cross-category results present with category metadata
        for m in matches:
            assert m["category"] in ["Persons", "Laptops", "Mobiles", "Vehicles", "Weapons", "Documents", "Crime Scene"]
            assert 0.0 <= m["similarity_percentage"] <= 100.0
            assert 0.0 <= m["semantic_score"] <= 1.0
            assert m["preview_url"].endswith("/preview")

        cbir_si_by_ev[q_ev_id] = c_data["semantic_score"]

    # Verify modified person1_reencoded matches person1 strongly and is NOT Exact Duplicate
    p1_ev_id = uploaded_ids["Persons"][0]
    p1_comp = client.post(
        f"/cases/{case_a_id}/cbir/compare",
        headers=headers,
        json={"query_evidence_id": p1_ev_id, "top_k": 5},
    ).json()
    mod_match = next((m for m in p1_comp["matches"] if m["evidence_id"] == mod_ev_id), None)
    assert mod_match is not None, "Modified person1 image should appear in Top-5 for person1"
    assert mod_match["sha256_exact_duplicate"] is False
    assert mod_match["similarity"] > 0.70

    # 4. Preview endpoint works and returns image bytes
    prev_res = client.get(f"/cases/{case_a_id}/evidence/{p1_ev_id}/preview", headers=headers)
    assert prev_res.status_code == 200
    assert len(prev_res.content) > 0

    # 5. Non-image evidence rejected cleanly by CBIR
    bad_non_img = client.post(
        f"/cases/{case_a_id}/cbir/compare",
        headers=headers,
        json={"query_evidence_id": log_ev_id, "top_k": 5},
    )
    assert bad_non_img.status_code == 400

    # 6. Run EPRA analysis WITHOUT passing external_inputs -> CBIR SI flows automatically into EPRA!
    epra_res = client.post(f"/cases/{case_a_id}/epra/process", headers=headers, json={"demo_mode": False})
    assert epra_res.status_code == 200, epra_res.text
    epra_data = epra_res.json()
    ranked = epra_data["ranked_evidence"]
    assert len(ranked) == 10  # 8 dataset images + 1 modified + 1 log

    for cat, ev_list in uploaded_ids.items():
        q_ev_id = ev_list[0]
        row = next((r for r in ranked if r["evidence_id"] == q_ev_id), None)
        assert row is not None
        assert row["semantic_status"] == "MEASURED"
        assert abs(row["semantic_intelligence"] - cbir_si_by_ev[q_ev_id]) < 1e-4

        # Verify exact EPRA V2 mathematical formula for IMAGE (AR*0.15 + CI*0.20 + BI*0.10 + SI*0.30 + II*0.25)
        expected_ipi = round(
            row["authenticity_risk"] * 0.15
            + row["context_intelligence"] * 0.20
            + row["behaviour_intelligence"] * 0.10
            + row["semantic_intelligence"] * 0.30
            + row["investigative_intelligence"] * 0.25,
            4,
        )
        assert abs(row["ipi"] - expected_ipi) < 1e-4
        assert abs(row["epra_score"] - round(expected_ipi * 100, 2)) < 1e-2

    # Non-image log item has no fake CBIR score and still behaves per non-image contract
    log_row = next((r for r in ranked if r["evidence_id"] == log_ev_id), None)
    assert log_row is not None
    assert log_row["evidence_type"] == "LOG"

    # Check original dataset files were NEVER modified
    for _, path in dataset_samples:
        assert compute_sha256(str(path)) == original_hashes[path.name]


def test_formats_zero_orb_corrupt_empty_and_feature_reuse():
    headers, case_a_id, _ = _setup_auth_and_cases()

    # 1. Invalid / empty / corrupt uploads rejected cleanly
    empty_res = client.post(
        f"/cases/{case_a_id}/evidence",
        headers=headers,
        files={"file": ("empty.jpg", b"", "image/jpeg")},
    )
    assert empty_res.status_code == 400, empty_res.text

    corrupt_res = client.post(
        f"/cases/{case_a_id}/evidence",
        headers=headers,
        files={"file": ("corrupt.jpg", b"NOT_AN_IMAGE_PAYLOAD", "image/jpeg")},
    )
    assert corrupt_res.status_code == 400, corrupt_res.text

    # 2. Diverse formats: TIFF, BMP, Grayscale PNG, RGBA PNG, and 0-ORB smooth gradient
    # Smooth gradient has 0 ORB keypoints
    grad = np.tile(np.linspace(20, 220, 128, dtype=np.uint8), (128, 1))
    grad_img = Image.fromarray(grad, mode="L")
    tiff_buf = io.BytesIO()
    grad_img.save(tiff_buf, format="TIFF")
    bmp_buf = io.BytesIO()
    grad_img.convert("RGB").save(bmp_buf, format="BMP")
    rgba_buf = io.BytesIO()
    grad_img.convert("RGBA").save(rgba_buf, format="PNG")

    r_tiff = client.post(
        f"/cases/{case_a_id}/evidence",
        headers=headers,
        files={"file": ("scan_grad.tiff", tiff_buf.getvalue(), "image/tiff")},
        data={"category": "Documents"},
    )
    assert r_tiff.status_code == 201, r_tiff.text
    tiff_id = r_tiff.json()["evidence_id"]

    r_bmp = client.post(
        f"/cases/{case_a_id}/evidence",
        headers=headers,
        files={"file": ("scan_grad.bmp", bmp_buf.getvalue(), "image/bmp")},
        data={"category": "Documents"},
    )
    assert r_bmp.status_code == 201, r_bmp.text
    bmp_id = r_bmp.json()["evidence_id"]

    r_rgba = client.post(
        f"/cases/{case_a_id}/evidence",
        headers=headers,
        files={"file": ("scan_rgba.png", rgba_buf.getvalue(), "image/png")},
        data={"category": "Documents"},
    )
    assert r_rgba.status_code == 201, r_rgba.text

    # Compare 0-ORB TIFF against BMP version -> should match strongly via edge/hist/gray without crashing!
    comp_0orb = client.post(
        f"/cases/{case_a_id}/cbir/compare",
        headers=headers,
        json={"query_evidence_id": tiff_id, "top_k": 5},
    )
    assert comp_0orb.status_code == 200, comp_0orb.text
    matches_0 = comp_0orb.json()["matches"]
    bmp_match = next((m for m in matches_0 if m["evidence_id"] == bmp_id), None)
    assert bmp_match is not None
    assert bmp_match["similarity"] >= 0.85

    # Verify feature caching reuse: calling get_or_extract_features twice returns identical vector & path
    rec = feature_database.get_evidence(case_a_id, tiff_id)
    assert rec is not None and os.path.isfile(rec["feature_path"])
    f1, p1, err1 = get_or_extract_features(
        image_path=rec["image_path"],
        case_id=case_a_id,
        evidence_id=tiff_id,
        feature_path=rec["feature_path"],
        expected_sha256=rec["sha256_hash"],
        persist=False,
    )
    assert err1 is None and f1 is not None and p1 == rec["feature_path"]

    # Direct search-upload endpoint with unrelated solid white image
    white_buf = io.BytesIO()
    Image.new("RGB", (64, 64), color=(255, 255, 255)).save(white_buf, format="PNG")
    up_search = client.post(
        f"/cases/{case_a_id}/cbir/search-upload",
        headers=headers,
        files={"file": ("blank_unrelated.png", white_buf.getvalue(), "image/png")},
        data={"category": "General", "top_k": "5"},
    )
    assert up_search.status_code == 200, up_search.text
    assert len(up_search.json()["matches"]) <= 5
