"""Invented sample documents for trying the document checker. Plainly marked as samples; no seals or logos."""
import io


def text_pdf(lines: list[str], producer: str = "AI Advocate sample") -> bytes:
    """A minimal one-page PDF with a real text layer (Helvetica)."""
    def esc(s):
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    body = "BT /F1 14 Tf 60 780 Td 18 TL " + " ".join(f"({esc(l)}) '" for l in lines) + " ET"
    stream = body.encode("latin-1")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Producer (" + esc(producer).encode("latin-1") + b") >>",
    ]
    out, offsets = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for i, o in enumerate(objs, 1):
        offsets.append(out.tell())
        out.write(f"{i} 0 obj\n".encode() + o + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R /Info 6 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()


def text_png(lines: list[str]) -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (1400, 120 + 70 * len(lines)), "white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=44)
    for i, line in enumerate(lines):
        draw.text((60, 60 + 70 * i), line, fill="black", font=font)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


ID_CARD = ["SAMPLE - NOT A REAL DOCUMENT", "Rechtsanwaltskammer Berlin", "Anwaltsausweis", "Katarzyna Nowak",
           "Rechtsanwaeltin", "zugelassen seit 01.04.2023", "gueltig bis 31.12.2028"]
SPECIALIST = ["SAMPLE - NOT A REAL DOCUMENT", "Rechtsanwaltskammer Berlin", "Urkunde",
              "Frau Rechtsanwaeltin Katarzyna Nowak", "ist berechtigt, die Bezeichnung",
              "Fachanwaeltin fuer Arbeitsrecht", "zu fuehren.", "Berlin, 15.05.2026"]
