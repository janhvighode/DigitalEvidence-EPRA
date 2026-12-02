import cv2
import numpy as np

from cbir_config import (
    ORB_EDGE_THRESHOLD,
    ORB_MAX_FEATURES,
    ORB_N_LEVELS,
    ORB_PATCH_SIZE,
    ORB_SCALE_FACTOR,
)
from preprocessing import normalize_image_channels


def create_orb_detector():
    """
    Create and return the ORB feature detector.
    """
    return cv2.ORB_create(
        nfeatures=ORB_MAX_FEATURES,
        scaleFactor=ORB_SCALE_FACTOR,
        nlevels=ORB_N_LEVELS,
        edgeThreshold=ORB_EDGE_THRESHOLD,
        patchSize=ORB_PATCH_SIZE,
    )


def extract_orb_features(image):
    """
    Extract ORB keypoints and descriptors from an image.
    Handles grayscale, BGR, and BGRA images, and images with 0 keypoints.
    """
    if image is None or not isinstance(image, np.ndarray) or image.size == 0:
        return [], None

    if len(image.shape) == 3:
        bgr = normalize_image_channels(image)
        if bgr is None:
            return [], None
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    else:
        gray = image.astype(np.uint8) if image.dtype != np.uint8 else image

    orb = create_orb_detector()
    keypoints, descriptors = orb.detectAndCompute(gray, None)
    keypoints = list(keypoints) if keypoints is not None else []

    if descriptors is not None and len(descriptors) == 0:
        descriptors = None

    return keypoints, descriptors


def get_orb_descriptor_count(descriptors):
    """
    Return the number of ORB descriptors detected.
    """
    if descriptors is None:
        return 0
    return int(len(descriptors))


def get_orb_feature_info(image):
    """
    Return useful information about ORB features.
    """
    keypoints, descriptors = extract_orb_features(image)
    return {
        "keypoints": len(keypoints),
        "descriptors": get_orb_descriptor_count(descriptors),
        "descriptor_shape": None if descriptors is None else tuple(descriptors.shape),
    }


if __name__ == "__main__":
    print("=" * 55)
    print("ORB FEATURE EXTRACTION TEST")
    print("=" * 55)
    print(f"Maximum ORB features : {ORB_MAX_FEATURES}")
    print(f"Scale factor         : {ORB_SCALE_FACTOR}")
    print(f"ORB levels           : {ORB_N_LEVELS}")
    print("\nORB module loaded successfully.")
    print("=" * 55)
