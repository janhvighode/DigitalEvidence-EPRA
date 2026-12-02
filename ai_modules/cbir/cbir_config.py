# ============================================================
# Digital Evidence EPRA
# Module : CBIR
# File   : cbir_config.py
# Purpose: Centralized configuration for CBIR preprocessing,
#          feature extraction, similarity fusion, and thresholds.
# ============================================================

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

# Image preprocessing & validation
IMAGE_SIZE = (224, 224)
MAX_IMAGE_FILE_BYTES = int(os.getenv("CBIR_MAX_IMAGE_BYTES", str(50 * 1024 * 1024)))
MAX_IMAGE_PIXELS = 89478485  # ~89 MP decompression-bomb threshold

SUPPORTED_EXTENSIONS = (
    ".jpg",
    ".jpeg",
    ".png",
    ".bmp",
    ".webp",
    ".tiff",
    ".tif",
    ".gif",
)

SUPPORTED_EVIDENCE_CATEGORIES = (
    "persons",
    "laptops",
    "mobiles",
    "vehicles",
    "weapons",
    "documents",
    "crime_scene",
    "general",
    "image",
)

# ORB feature configuration
ORB_MAX_FEATURES = 500
ORB_SCALE_FACTOR = 1.2
ORB_N_LEVELS = 8
ORB_EDGE_THRESHOLD = 31
ORB_PATCH_SIZE = 31
ORB_MAX_KEYPOINTS = 300
ORB_DESCRIPTOR_SIZE = 32

# Multi-signal feature block dimensions
LEN_GRAY = 50176   # 224 * 224
LEN_EDGE = 50176   # 224 * 224
LEN_ORB = ORB_MAX_KEYPOINTS * ORB_DESCRIPTOR_SIZE  # 9,600
LEN_HIST = 512     # 8 * 8 * 8
TOTAL_FEATURE_LEN = LEN_GRAY + LEN_EDGE + LEN_ORB + LEN_HIST  # 110,464

# Transparent heuristic similarity weights (Edge, ORB, Color Histogram, Grayscale)
WEIGHT_EDGE = 0.35
WEIGHT_ORB = 0.25
WEIGHT_HIST = 0.20
WEIGHT_GRAY = 0.20

# Forensic classification thresholds
VERY_STRONG_MATCH_THRESHOLD = 0.93
NEAR_DUPLICATE_THRESHOLD = 0.93
STRONG_MATCH_THRESHOLD = 0.85
POSSIBLE_MATCH_THRESHOLD = 0.70
WEAK_MATCH_THRESHOLD = 0.50
VISUAL_RESEMBLANCE_THRESHOLD = 0.50

# Human-readable similarity level thresholds
VERY_HIGH_THRESHOLD = 0.90
HIGH_THRESHOLD = 0.75
MEDIUM_THRESHOLD = 0.60
LOW_THRESHOLD = 0.40

# Retrieval & Storage
DEFAULT_TOP_K = 5
DEFAULT_FEATURE_FOLDER = str(PROJECT_ROOT / "datasets" / "features")
DEFAULT_CBIR_DB_PATH = str(PROJECT_ROOT / "database" / "images.db")
