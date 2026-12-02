# ======================================================
# Digital Evidence EPRA
# Module : CBIR
# File   : histogram_features.py
# Author : Member 3
# Purpose: Extract normalized color histogram features
#          from evidence images (grayscale & color safe).
# ======================================================

import cv2
import numpy as np

from preprocessing import normalize_image_channels


def extract_color_histogram(image):
    """
    Extract L2-normalized 8x8x8 BGR color histogram (512 bins).
    Safely normalizes grayscale or BGRA/RGBA images to 3-channel BGR.
    """
    bgr = normalize_image_channels(image)
    if bgr is None:
        return np.zeros(512, dtype=np.float32)

    histogram = cv2.calcHist(
        [bgr],
        [0, 1, 2],
        None,
        [8, 8, 8],
        [0, 256, 0, 256, 0, 256],
    )
    histogram = cv2.normalize(histogram, histogram)
    return histogram.flatten().astype(np.float32)


if __name__ == "__main__":
    image_path = "datasets/images/persons/person2.jpg"
    image = cv2.imread(image_path)
    if image is None:
        print("Image not found!")
    else:
        histogram = extract_color_histogram(image)
        print("Feature Vector Length :", len(histogram))
        print("First 20 Values:\n", histogram[:20])
