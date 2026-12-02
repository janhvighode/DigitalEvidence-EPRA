"""
Forwarding module to shared HashService in backend/app/services/hash_service.py
without shadowing backend/routes or backend/services on sys.path.
"""
import os
import sys

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
ROOT_DIR = os.path.abspath(os.path.join(BACKEND_DIR, ".."))
for p in [ROOT_DIR, BACKEND_DIR]:
    if p not in sys.path:
        sys.path.append(p)

from backend.app.services.hash_service import HashService

__all__ = ["HashService"]
