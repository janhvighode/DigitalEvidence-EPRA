"""
Forwarding module to Deepak's shared FileHashService in backend/app/services/file_hash_service.py.
"""
import sys
import os

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
APP_DIR = os.path.join(BACKEND_DIR, "app")
for p in [BACKEND_DIR, APP_DIR]:
    if p not in sys.path:
        sys.path.insert(0, p)

try:
    from app.services.file_hash_service import FileHashService
except ImportError:
    from backend.app.services.file_hash_service import FileHashService

__all__ = ["FileHashService"]
