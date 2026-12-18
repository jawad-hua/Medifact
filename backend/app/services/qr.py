import base64
import io

import qrcode


def make_qr_png_data_uri(content: str) -> str:
    qr = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=6, border=3)
    qr.add_data(content)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0B2545", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
