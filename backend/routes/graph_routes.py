from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from database.database import get_db
from models.user import User
from services.evidence_service import authorize_case_access
from services.relationship_graph_service import (
    find_case_graph_path,
    get_case_graph_node_details,
    get_case_relationship_graph,
)
from utils.current_user import get_current_user


router = APIRouter(
    prefix="/cases",
    tags=["Relationship Graph"],
)


@router.get(
    "/{case_id}/graph",
    status_code=status.HTTP_200_OK,
    summary="Get serialized Relationship Graph for a case",
)
def fetch_case_relationship_graph(
    case_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Returns case-isolated Relationship Graph nodes, edges, legend, filter categories,
    and summary metrics built from genuine DB evidence, SHA-256 duplicates, CBIR matches,
    and PossibleEntity correlations.
    """
    case = authorize_case_access(db, case_id, current_user)
    return get_case_relationship_graph(db, case)


@router.get(
    "/{case_id}/graph/node/{node_id}",
    status_code=status.HTTP_200_OK,
    summary="Get clean metadata details for a node in the case Relationship Graph",
)
def fetch_case_graph_node_details(
    case_id: str,
    node_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    case = authorize_case_access(db, case_id, current_user)
    details = get_case_graph_node_details(db, case, node_id)
    if details.get("status") == "not_found":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=details.get("message", "Node not found"),
        )
    return details


@router.get(
    "/{case_id}/graph/path",
    status_code=status.HTTP_200_OK,
    summary="Find shortest forensic relationship path between two nodes in a case",
)
def fetch_case_graph_path(
    case_id: str,
    source_id: str = Query(..., description="Source node ID"),
    target_id: str = Query(..., description="Target node ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    case = authorize_case_access(db, case_id, current_user)
    return find_case_graph_path(db, case, source_id=source_id, target_id=target_id)
