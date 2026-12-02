# ======================================================
# Digital Evidence EPRA
# Module : CBIR
# File   : preprocessing.py
# Author : Member 3
# Purpose: Validate and standardize evidence images before
#          feature extraction without modifying originals.
# ======================================================

import os
from pathlib import Path
from typing import Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageFile

from cbir_config import (
    IMAGE_SIZE,
    MAX_IMAGE_FILE_BYTES,
    MAX_IMAGE_PIXELS,
    SUPPORTED_EXTENSIONS,
)

Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
ImageFile.LOAD_TRUNCATED_IMAGES = False


def validate_image_file(image_path: str) -> Tuple[bool, Optional[str]]:
    """
    Validate an image file safely without modifying the original evidence file.
    Checks existence, non-empty size, maximum size, extension/format,
    decompression-bomb limits, and actual image decode integrity.
    """
    if not image_path or not isinstance(image_path, (str, os.PathLike)):
        return False, "Image path was not provided."

    path = Path(image_path)
    if not path.exists() or not path.is_file():
        return False, f"Image file does not exist: {image_path}"

    try:
        file_size = path.stat().st_size
    except OSError as exc:
        return False, f"Unable to inspect image file size: {exc}"

    if file_size <= 0:
        return False, f"Image file is empty (0 bytes): {path.name}"

    if file_size > MAX_IMAGE_FILE_BYTES:
        return (
            False,
            f"Image file exceeds maximum allowed size ({MAX_IMAGE_FILE_BYTES} bytes): {path.name}",
        )

    ext = path.suffix.lower()
    if ext and ext not in SUPPORTED_EXTENSIONS:
        return False, f"Unsupported image format '{ext}' for file: {path.name}"

    try:
        with Image.open(path) as img:
            width, height = img.size
            if width <= 0 or height <= 0:
                return False, f"Invalid image dimensions ({width}x{height}): {path.name}"
            if width * height > MAX_IMAGE_PIXELS:
                return False, f"Image pixel count exceeds safety limit: {path.name}"
            img.verify()
        # Re-open and force pixel decode to catch truncated/corrupted payloads
        with Image.open(path) as img:
            img.load()
    except Image.DecompressionBombError:
        return False, f"Image exceeds decompression bomb limit: {path.name}"
    except Exception as exc:
        return False, f"Corrupted or unreadable image file '{path.name}': {exc}"

    return True, None


def normalize_image_channels(image: Optional[np.ndarray]) -> Optional[np.ndarray]:
    """
    Normalize decoded image array to 3-channel uint8 BGR so grayscale,
    BGRA/RGBA, and 16-bit images are handled consistently.
    """
    if image is None or not isinstance(image, np.ndarray) or image.size == 0:
        return None

    arr = image
    if arr.dtype != np.uint8:
        if np.issubdtype(arr.dtype, np.floating):
            max_val = float(np.max(arr)) if arr.size else 1.0
            scale = 255.0 if max_val <= 1.0 else 1.0
            arr = np.clip(arr * scale, 0, 255).astype(np.uint8)
        else:
            # e.g., uint16 TIFF
            max_val = float(np.max(arr)) if arr.size else 255.0
            if max_val > 255.0:
                arr = np.clip((arr.astype(np.float32) / 65535.0) * 255.0, 0, 255).astype(np.uint8)
            else:
                arr = np.clip(arr, 0, 255).astype(np.uint8)

    if arr.ndim == 2:
        return cv2.cvtColor(arr, cv2.COLOR_GRAY2BGR)
    if arr.ndim == 3:
        channels = arr.shape[2]
        if channels == 1:
            return cv2.cvtColor(arr[:, :, 0], cv2.COLOR_GRAY2BGR)
        if channels == 3:
            return arr
        if channels == 4:
            return cv2.cvtColor(arr, cv2.COLOR_BGRA2BGR)
        return arr[:, :, :3]

    return None


def load_image(image_path: str) -> Optional[np.ndarray]:
    """
    Validate and decode an image from disk into a 3-channel uint8 BGR array
    without resizing yet or altering the source file.
    """
    is_valid, err = validate_image_file(image_path)
    if not is_valid:
        print(f"Error: {err}")
        return None

    image = cv2.imread(str(image_path), cv2.IMREAD_UNCHANGED)
    normalized = normalize_image_channels(image)
    if normalized is not None:
        return normalized

    # Pillow fallback for multi-page TIFF, GIF, Unicode paths, or CMYK images
    try:
        with Image.open(image_path) as pil_img:
            pil_img.seek(0)
            rgb_img = pil_img.convert("RGB")
            rgb_arr = np.asarray(rgb_img, dtype=np.uint8)
            return cv2.cvtColor(rgb_arr, cv2.COLOR_RGB2BGR)
    except Exception as exc:
        print(f"Error: Unable to load image -> {image_path}: {exc}")
        return None


def resize_image(image: np.ndarray, target_size: Tuple[int, int] = IMAGE_SIZE) -> np.ndarray:
    """
    Resize image to standard CBIR dimensions using area interpolation.
    """
    return cv2.resize(image, target_size, interpolation=cv2.INTER_AREA)


def reduce_noise(image: np.ndarray) -> np.ndarray:
    """
    Optional light Gaussian smoothing.
    """
    return cv2.GaussianBlur(image, (3, 3), 0)


def normalize_image(image: np.ndarray) -> np.ndarray:
    """
    Normalize image dynamic range safely.
    """
    return cv2.normalize(image, None, 0, 255, cv2.NORM_MINMAX)


def preprocess_image(
    image_path: str,
    apply_noise_reduction: bool = False,
    apply_brightness_norm: bool = False,
) -> Optional[np.ndarray]:
    """
    Consistent CBIR preprocessing pipeline:
    Validate -> Decode -> Channel-normalize (BGR) -> Resize (224x224).
    Preserves forensic edge/color fidelity by default.
    """
    image = load_image(image_path)
    if image is None:
        return None

    image = resize_image(image, IMAGE_SIZE)

    if apply_noise_reduction:
        image = reduce_noise(image)

    if apply_brightness_norm:
        image = normalize_image(image)

    return image
