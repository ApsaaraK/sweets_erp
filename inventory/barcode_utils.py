"""
inventory/barcode_utils.py

Code128 barcode image rendering via python-barcode. Sequence generation
lives in inventory/models.py (BarcodeSequence, generate_barcode_value)
since it needs to be a real model.
"""

from io import BytesIO

import barcode as barcode_lib
from barcode.writer import ImageWriter


def generate_barcode_image(code: str) -> BytesIO:
    """Renders a Code128 barcode image for the given code value. Returns an in-memory PNG."""
    buffer = BytesIO()
    code128 = barcode_lib.get_barcode_class("code128")
    instance = code128(code, writer=ImageWriter())
    instance.write(buffer, options={"write_text": False, "module_height": 10.0, "quiet_zone": 2.0})
    buffer.seek(0)
    return buffer