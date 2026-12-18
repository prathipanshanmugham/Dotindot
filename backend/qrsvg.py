"""A small, sharp QR code as SVG (one path) — for UPI payments on the share page and authenticator set-up."""
from reportlab.graphics.barcode import qrencoder


def qr_svg(text: str, border: int = 4, dark: str = "#111827") -> str:
    q = qrencoder.QRCode(None, qrencoder.QRErrorCorrectLevel.M)
    q.addData(text)
    q.make()
    n = q.getModuleCount()
    path = "".join(f"M{c + border},{r + border}h1v1h-1z" for r in range(n) for c in range(n) if q.isDark(r, c))
    size = n + 2 * border
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" shape-rendering="crispEdges" role="img">'
            f'<rect width="{size}" height="{size}" fill="#ffffff"/><path d="{path}" fill="{dark}"/></svg>')
