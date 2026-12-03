"""Extract CBC values from an uploaded lab report (PDF or image).

Text PDFs are read with pdfplumber; images (and scanned PDFs, if possible)
go through Tesseract OCR. The result only pre-fills the review form: the
user always checks and corrects the values before they are saved.
"""
from __future__ import annotations

import re
from pathlib import Path

from ml.common import FEATURES

# Names labs commonly print for each parameter (matched case-insensitively).
ALIASES = {
    "WBC": [r"WBC", r"White\s*Blood\s*Cells?", r"Leukocytes?", r"TLC"],
    "LYMp": [r"LYM%", r"LYMPH%", r"LY%", r"Lymphocytes?\s*%", r"Lymphocytes?\s*\(%\)"],
    "NEUTp": [r"NEU%", r"NEUT%", r"NE%", r"Neutrophils?\s*%", r"Neutrophils?\s*\(%\)", r"GRA%"],
    "LYMn": [r"LYM#", r"LYMPH#", r"LY#", r"Lymphocytes?\s*#", r"Abs\.?\s*Lymph\w*"],
    "NEUTn": [r"NEU#", r"NEUT#", r"NE#", r"Neutrophils?\s*#", r"Abs\.?\s*Neut\w*", r"GRA#"],
    "RBC": [r"RBC", r"Red\s*Blood\s*Cells?", r"Erythrocytes?"],
    "HGB": [r"HGB", r"Hb", r"Ha?emoglobin"],
    "HCT": [r"HCT", r"Ha?ematocrit", r"PCV"],
    "MCV": [r"MCV"],
    "MCH": [r"MCH(?!C)"],
    "MCHC": [r"MCHC"],
    "PLT": [r"PLT", r"Platelets?(?:\s*Count)?"],
    "PDW": [r"PDW"],
    "PCT": [r"PCT", r"Plateletcrit"],
}

UNIT_NOISE = [
    r"\(.*?\)",                                   # anything in brackets, e.g. (fL)
    r"[x×]?\s*10\s*\^?\s*[0-9³⁶]+\s*/\s*[a-zµμ]+",  # x10^3/uL, 10³/µL
    r"\b\d+\s*/\s*[a-zµμ]+",                       # e.g. 10/L
]
NUMBER = re.compile(r"(\d+(?:[.,]\d+)?)")


def _text_from_pdf(path: Path) -> str:
    import pdfplumber
    with pdfplumber.open(path) as pdf:
        text = "\n".join(p.extract_text() or "" for p in pdf.pages)
        if text.strip():
            return text
        # Scanned PDF: OCR each page image.
        try:
            import pytesseract
            return "\n".join(pytesseract.image_to_string(p.to_image(resolution=300).original)
                             for p in pdf.pages)
        except Exception:
            return ""


def _text_from_image(path: Path) -> str:
    try:
        import pytesseract
        from PIL import Image
        return pytesseract.image_to_string(Image.open(path))
    except Exception:
        return ""


def parse_text(text: str) -> dict:
    found = {}
    for line in text.splitlines():
        line = line.strip()
        for f in FEATURES:
            if f in found:
                continue
            for a in ALIASES[f]:
                m = re.match(rf"^\s*{a}(?![A-Za-z#%])", line, flags=re.IGNORECASE)
                if not m:
                    continue
                rest = line[m.end():]
                for pat in UNIT_NOISE:
                    rest = re.sub(pat, " ", rest, flags=re.IGNORECASE)
                n = NUMBER.search(rest)
                if n:
                    found[f] = float(n.group(1).replace(",", "."))
                break
    return found


def extract(path: str | Path) -> tuple[dict, str]:
    """Return (values found, status message in Arabic)."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".pdf":
        text = _text_from_pdf(path)
    elif ext in {".png", ".jpg", ".jpeg"}:
        text = _text_from_image(path)
    else:
        return {}, "نوع الملف غير مدعوم."
    if not text.strip():
        return {}, "تعذّرت قراءة النص من الملف. أدخل القيم يدوياً في النموذج أدناه."
    values = parse_text(text)
    missing = [f for f in FEATURES if f not in values]
    if not values:
        return {}, "لم نجد قيم CBC في الملف. أدخلها يدوياً."
    if missing:
        return values, f"استُخرجت {len(values)} من 14 قيمة. أكمل الناقص وراجع الباقي: {', '.join(missing)}"
    return values, "استُخرجت القيم الـ14. راجعها بعناية قبل الحفظ."
