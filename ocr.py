"""Run Tesseract OCR on one image file."""
import os
from pathlib import Path

import pytesseract
from PIL import Image

# Windows installers put tesseract.exe here but do not always add it to PATH.
WINDOWS_DEFAULT = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
if os.environ.get("TESSERACT_CMD"):
    pytesseract.pytesseract.tesseract_cmd = os.environ["TESSERACT_CMD"]
elif WINDOWS_DEFAULT.exists():
    pytesseract.pytesseract.tesseract_cmd = str(WINDOWS_DEFAULT)


def ocr_image(path):
    with Image.open(path) as image:
        # Grayscale is usually enough for clean, printed invoices.
        # --psm 6 = "one uniform block of text", keeps "Label: value" on one line.
        return pytesseract.image_to_string(image.convert("L"), config="--psm 6")
