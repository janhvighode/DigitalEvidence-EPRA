import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

root_dir = Path(__file__).resolve().parent.parent.parent
rel_graph_dir = root_dir / "ai_modules" / "relationship_graph"
for p in (str(root_dir), str(rel_graph_dir)):
    if p not in sys.path:
        sys.path.insert(0, p)

import networkx as nx
from sqlalchemy.orm import Session, joinedload

from models.case import Case
from models.evidence import Evidence
from models.evidence_hash import EvidenceHash
from models.possible_entity import PossibleEntity, PossibleEntityEvidenceLink
from services.cbir_integration_service import (
    compute_epra_cbir_inputs_for_case,
    is_image_evidence_record,
    resolve_evidence_category,
)

from ai_modules.relationship_graph.case_graph_engine import (
    add_qualified_edge,
    build_case_relationship_graph,
    serialize_graph,
)
from ai_modules.relationship_graph.metadata_adapter import MetadataAdapter


def _build_integrated_case_graph(db: Session, case: Case) -> nx.Graph:
    """
    Constructs a strictly case-isolated Relationship Graph backed by:
    1. Real Case and Evidence records from the SQL database
    2. Exact SHA-256 duplicate pairs from EvidenceHash
    3. Real CBIR visual matches computed across eligible case images
    4. Real PossibleEntity / PossibleEntityEvidenceLink suspect-entity correlations
    5. Any case-scoped records in the relationship graph store
    """
    case_code = str(case.case_id)

    evidence_records = (
        db.query(Evidence)
        .filter(Evidence.case_id == case.id)
        .order_by(Evidence.id.asc())
        .all()
    )

    # Precompute CBIR matches and exact SHA-256 duplicates across case evidence
    cbir_map = compute_epra_cbir_inputs_for_case(db=db, case=case, top_k=5)
    cbir_rels: List[Dict[str, Any]] = []
    seen_cbir_pairs = set()

    for ev_id, cbir_info in cbir_map.items():
        if not cbir_info.get("valid"):
            continue
        for m in cbir_info.get("matches", []):
            target_id = str(m.get("evidence_id") or "").strip()
            if not target_id or target_id == ev_id:
                continue
            pair_key = tuple(sorted([ev_id, target_id]))
            if pair_key in seen_cbir_pairs:
                continue
            seen_cbir_pairs.add(pair_key)

            cat_lower = str(m.get("category") or "").strip().lower()
            cbir_rels.append(
                {
                    "source_evidence": ev_id,
                    "target_evidence": target_id,
                    "similarity": float(m.get("similarity", 0.0)),
                    "confidence": float(m.get("similarity", 0.0)),
                    "classification": m.get("classification", "Visual Match"),
                    "relationship": m.get("classification", "Visual Match"),
                    "sha256_exact_duplicate": bool(m.get("sha256_exact_duplicate", False)),
                    "category": cat_lower,
                    "is_person_candidate": cat_lower in ("persons", "person"),
                    "investigation_status": "Exact Duplicate"
                    if m.get("sha256_exact_duplicate")
                    else "Candidate (Verification Required)",
                }
            )

    # Merge SQLite case links (if any exist for this case) and CBIR links
    graph = build_case_relationship_graph(
        case_id=case_code,
        cbir_relationships=cbir_rels,
        duplicate_relationships=None,
    )

    # Ensure Case Root node uses genuine DB case title & status
    if not graph.has_node(case_code):
        case_details = MetadataAdapter.build_clean_node_details(
            case_code,
            {
                "type": "Case Root",
                "label": case.title or case_code,
                "case_id": case_code,
                "status": case.status or "Active",
            },
        )
        graph.add_node(
            case_code,
            type="Case Root",
            label=f"{case_code}: {case.title}" if case.title else case_code,
            entity_id=case_code,
            case_id=case_code,
            status=case.status or "Active",
            node_details=case_details,
        )

    # Load all EvidenceHash records in this case for exact duplicate linking
    ev_ids = [ev.id for ev in evidence_records]
    hash_by_ev_pk: Dict[int, EvidenceHash] = {}
    if ev_ids:
        for h in db.query(EvidenceHash).filter(EvidenceHash.evidence_id.in_(ev_ids)).all():
            hash_by_ev_pk[h.evidence_id] = h

    sha_groups: Dict[str, List[str]] = {}
    for ev in evidence_records:
        ev_id = str(ev.evidence_id)
        is_img = is_image_evidence_record(ev)
        ev_cat = resolve_evidence_category(case_code, ev) if is_img else ev.file_type
        h_rec = hash_by_ev_pk.get(ev.id)
        integrity_status = h_rec.integrity_status if h_rec else "Unknown"

        if h_rec and h_rec.current_hash:
            sha_groups.setdefault(h_rec.current_hash, []).append(ev_id)

        clean_details = {
            "evidence_id": ev_id,
            "filename": ev.file_name,
            "file_type": ev.file_type,
            "category": ev_cat,
            "file_size": ev.file_size,
            "integrity_status": integrity_status,
            "case_id": case_code,
            "source": "Case Database",
        }
        if not graph.has_node(ev_id):
            graph.add_node(
                ev_id,
                type="Evidence",
                label=ev.file_name or ev_id,
                entity_id=ev_id,
                category=ev_cat,
                filename=ev.file_name,
                source="Case Database",
                status=integrity_status,
                metadata=clean_details,
                node_details=clean_details,
            )
        else:
            existing_meta = dict(graph.nodes[ev_id].get("node_details") or {})
            existing_meta.update(clean_details)
            graph.nodes[ev_id]["label"] = ev.file_name or ev_id
            graph.nodes[ev_id]["category"] = ev_cat
            graph.nodes[ev_id]["filename"] = ev.file_name
            graph.nodes[ev_id]["status"] = integrity_status
            graph.nodes[ev_id]["node_details"] = existing_meta

        add_qualified_edge(
            graph,
            ev_id,
            case_code,
            {
                "relationship": "BELONGS_TO_CASE",
                "relationship_type": "BELONGS_TO_CASE",
                "confidence": 1.0,
                "source": "Case Registry",
                "status": "Confirmed Case Evidence",
                "verification_required": False,
                "investigative_status": "Confirmed Case Evidence",
                "reason": f"{ev_id} is registered under case {case_code}.",
                "case_id": case_code,
            },
        )

    # Link exact SHA-256 duplicate pairs for non-image and image files alike
    for sha_val, matching_ids in sha_groups.items():
        if len(matching_ids) < 2:
            continue
        base_id = matching_ids[0]
        for other_id in matching_ids[1:]:
            add_qualified_edge(
                graph,
                base_id,
                other_id,
                {
                    "relationship": "Exact Duplicate File",
                    "relationship_type": "EXACT_FILE_DUPLICATE",
                    "confidence": 1.0,
                    "similarity": 1.0,
                    "source": "SHA-256 Hash Verification",
                    "status": "Exact Duplicate File",
                    "verification_required": False,
                    "investigative_status": "Exact Duplicate",
                    "reason": f"{base_id} and {other_id} share identical SHA-256 file content.",
                    "case_id": case_code,
                },
            )

    # Integrate persisted PossibleEntity (Suspect / Entity Ranking) nodes & links
    entities = (
        db.query(PossibleEntity)
        .options(
            joinedload(PossibleEntity.evidence_links).joinedload(
                PossibleEntityEvidenceLink.evidence
            )
        )
        .filter(PossibleEntity.case_id == case.id)
        .order_by(PossibleEntity.rank.asc())
        .all()
    )
    for entity in entities:
        node_key = str(entity.suspect_id)
        entity_details = {
            "suspect_id": entity.suspect_id,
            "suspect_name": entity.suspect_name,
            "entity_type": entity.entity_type,
            "rank": entity.rank,
            "total_epra_score": entity.total_epra_score,
            "linked_evidence_count": entity.linked_evidence_count,
            "confidence_score": entity.confidence_score,
            "case_id": case_code,
            "entity_category": "Possible Suspect",
            "verification_required": True,
        }
        if not graph.has_node(node_key):
            graph.add_node(
                node_key,
                type="Possible Suspect",
                label=f"{entity.suspect_name} (#{entity.rank})",
                entity_id=node_key,
                category=entity.entity_type,
                source="Suspect / Entity Correlation",
                status=f"Rank #{entity.rank} • Score {entity.total_epra_score}",
                is_possible_suspect=True,
                is_cbir_candidate=True,
                metadata=entity_details,
                node_details=entity_details,
            )

        for link in entity.evidence_links or []:
            if not link.evidence or not link.evidence.evidence_id:
                continue
            ev_id = str(link.evidence.evidence_id)
            if graph.has_node(ev_id):
                add_qualified_edge(
                    graph,
                    ev_id,
                    node_key,
                    {
                        "relationship": f"EXTRACTED_{entity.entity_type.replace(' ', '_')}",
                        "relationship_type": "ENTITY_EXTRACTED_FROM_EVIDENCE",
                        "confidence": float(entity.confidence_score or 0.5),
                        "source": "Suspect / Entity Correlation",
                        "status": "Candidate Entity Link (Verification Required)",
                        "verification_required": True,
                        "investigative_status": "Candidate Entity Link",
                        "reason": f"Identifier '{entity.suspect_name}' extracted from evidence {ev_id}.",
                        "case_id": case_code,
                    },
                )

    return graph


def get_case_relationship_graph(db: Session, case: Case) -> Dict[str, Any]:
    """
    Serializes the integrated, case-isolated Relationship Graph for JSON API consumption.
    """
    case_code = str(case.case_id)
    graph = _build_integrated_case_graph(db, case)
    serialized = serialize_graph(graph, case_id=case_code)

    # Normalize edge source_id vs provenance string cleanly
    normalized_edges = []
    for edge in serialized.get("edges", []):
        clean_edge = dict(edge)
        clean_edge["source"] = clean_edge.get("source_id", "")
        clean_edge["target"] = clean_edge.get("target_id", "")
        normalized_edges.append(clean_edge)

    serialized["edges"] = normalized_edges
    serialized["summary"] = {
        "total_nodes": serialized["total_nodes"],
        "total_edges": serialized["total_edges"],
        "evidence_nodes": sum(
            1 for n in serialized["nodes"] if "evidence" in str(n.get("display_type", "")).lower()
        ),
        "possible_suspect_nodes": sum(
            1 for n in serialized["nodes"] if n.get("is_possible_suspect")
        ),
        "cbir_edges": sum(
            1 for e in normalized_edges if e.get("relationship_type") == "CBIR_VISUAL_RELATIONSHIP"
        ),
        "duplicate_edges": sum(
            1 for e in normalized_edges if e.get("relationship_type") == "EXACT_FILE_DUPLICATE"
        ),
        "entity_edges": sum(
            1 for e in normalized_edges if e.get("relationship_type") == "ENTITY_EXTRACTED_FROM_EVIDENCE"
        ),
    }
    return serialized


def get_case_graph_node_details(db: Session, case: Case, node_id: str) -> Dict[str, Any]:
    graph = _build_integrated_case_graph(db, case)
    nid = str(node_id).strip()
    if not graph.has_node(nid):
        return {
            "status": "not_found",
            "message": f"Node '{nid}' not found in case '{case.case_id}'",
        }
    data = graph.nodes[nid]
    details = dict(data.get("node_details") or MetadataAdapter.build_clean_node_details(nid, data))
    details["id"] = nid
    details["label"] = data.get("label", nid)
    details["type"] = data.get("type", "Entity")
    return details


def find_case_graph_path(
    db: Session,
    case: Case,
    source_id: str,
    target_id: str,
) -> Dict[str, Any]:
    case_code = str(case.case_id)
    src = str(source_id).strip()
    tgt = str(target_id).strip()
    graph = _build_integrated_case_graph(db, case)

    if not graph.has_node(src) or not graph.has_node(tgt):
        return {
            "status": "no_relationship_found",
            "message": f"No supported relationship path found between '{src}' and '{tgt}' in {case_code}.",
            "case_id": case_code,
            "source_id": src,
            "target_id": tgt,
            "relationship_path": None,
            "segments": [],
        }

    subgraph = graph.copy()
    if src != case_code and tgt != case_code and subgraph.has_node(case_code):
        subgraph.remove_node(case_code)

    if not nx.has_path(subgraph, src, tgt):
        return {
            "status": "no_relationship_found",
            "message": f"No supported relationship path found between '{src}' and '{tgt}' in {case_code}.",
            "case_id": case_code,
            "source_id": src,
            "target_id": tgt,
            "relationship_path": None,
            "segments": [],
        }

    node_path = nx.shortest_path(subgraph, src, tgt)
    segments = []
    steps = []
    for i in range(len(node_path) - 1):
        u, v = node_path[i], node_path[i + 1]
        edge_data = subgraph.get_edge_data(u, v) or {}
        rel_type = edge_data.get("relationship_type", edge_data.get("relationship", "ASSOCIATED_WITH"))
        u_label = subgraph.nodes[u].get("label", u)
        v_label = subgraph.nodes[v].get("label", v)
        segments.append(
            {
                "from_id": u,
                "from_label": u_label,
                "to_id": v,
                "to_label": v_label,
                "relationship_type": rel_type,
                "confidence": float(edge_data.get("confidence", 1.0)),
                "verification_required": bool(edge_data.get("verification_required", True)),
            }
        )
        steps.append(f"{u_label} -> {rel_type} -> {v_label}" if i == 0 else f"{rel_type} -> {v_label}")

    full_path = " -> ".join(steps)
    return {
        "status": "success",
        "case_id": case_code,
        "source_id": src,
        "target_id": tgt,
        "path_length": len(node_path) - 1,
        "nodes": node_path,
        "segments": segments,
        "relationship_path": full_path,
    }
