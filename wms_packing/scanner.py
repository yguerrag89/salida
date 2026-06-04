from __future__ import annotations

from io import BytesIO

import cv2
import numpy as np
from PIL import Image


def _decode_with_zxing(image: Image.Image) -> str:
    try:
        import zxingcpp
    except ImportError:
        return ""

    results = zxingcpp.read_barcodes(image)
    if not results:
        return ""
    return (results[0].text or "").strip()


def _decode_qr_with_opencv(image: Image.Image) -> str:
    frame = cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)
    detector = cv2.QRCodeDetector()
    value, _, _ = detector.detectAndDecode(frame)
    return (value or "").strip()


def decode_barcode_from_image(image_bytes: bytes) -> str:
    image = Image.open(BytesIO(image_bytes)).convert("RGB")
    return decode_barcode_from_pil(image)


def decode_barcode_from_pil(image: Image.Image) -> str:
    image = image.convert("RGB")
    decoded = _decode_with_zxing(image)
    if decoded:
        return decoded
    return _decode_qr_with_opencv(image)


def decode_barcode_from_array(frame_rgb: np.ndarray) -> str:
    image = Image.fromarray(frame_rgb).convert("RGB")
    return decode_barcode_from_pil(image)
