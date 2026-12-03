"""Shared definitions for training and for the web app.

Everything the model depends on (feature order, class list, cleaning rules,
plausibility limits) lives here so training and prediction never drift apart.
"""
from __future__ import annotations

import math
from pathlib import Path

ML_DIR = Path(__file__).resolve().parent
DATA_DIR = ML_DIR / "data"
ARTIFACTS_DIR = ML_DIR / "artifacts"
MODEL_PATH = ARTIFACTS_DIR / "model.joblib"
METRICS_PATH = ARTIFACTS_DIR / "metrics.json"

# The 14 CBC inputs, in the exact column names of the Kaggle
# "Anemia Types Classification" dataset.
FEATURES = [
    "WBC", "LYMp", "NEUTp", "LYMn", "NEUTn",
    "RBC", "HGB", "HCT", "MCV", "MCH", "MCHC",
    "PLT", "PDW", "PCT",
]
TARGET = "Diagnosis"

# Values every report must have (the model uses these). The white-cell
# differential and platelet indices are optional: in the Kaggle file they are
# placeholders in 62% of rows, so the model does not use them.
REQUIRED = ["WBC", "RBC", "HGB", "HCT", "MCV", "MCH", "MCHC", "PLT"]
OPTIONAL = [f for f in FEATURES if f not in REQUIRED]

# The six categories the project classifies (healthy + five anemia types).
CLASSES = [
    "Healthy",
    "Iron deficiency anemia",
    "Other microcytic anemia",
    "Normocytic hypochromic anemia",
    "Normocytic normochromic anemia",
    "Macrocytic anemia",
]

# Diagnoses present in the dataset that are not anemia types and are excluded.
EXCLUDED_CLASSES = [
    "Thrombocytopenia",
    "Leukemia",
    "Leukemia with thrombocytopenia",
]

CLASS_INFO = {
    "Healthy": {
        "ar": "سليم — لا توجد علامات فقر دم",
        "desc": "قيم الهيموغلوبين ومؤشرات كريات الدم الحمراء ضمن النطاق المتوقع.",
        "tests": [],
    },
    "Iron deficiency anemia": {
        "ar": "فقر الدم بنقص الحديد",
        "desc": "كريات حمراء صغيرة وفقيرة بالهيموغلوبين، وهو أشيع أنواع فقر الدم.",
        "tests": ["Ferritin", "Serum iron / TIBC"],
    },
    "Other microcytic anemia": {
        "ar": "فقر دم صغير الكريات (أسباب أخرى)",
        "desc": "كريات صغيرة لسبب غير نقص الحديد، مثل صفة الثلاسيميا.",
        "tests": ["Hb electrophoresis", "Ferritin"],
    },
    "Normocytic hypochromic anemia": {
        "ar": "فقر دم سوي الكريات ناقص الصباغ",
        "desc": "حجم الكريات طبيعي مع انخفاض تركيز الهيموغلوبين فيها.",
        "tests": ["Ferritin", "Reticulocyte count", "CRP"],
    },
    "Normocytic normochromic anemia": {
        "ar": "فقر دم سوي الكريات سوي الصباغ",
        "desc": "حجم الكريات وتركيز الهيموغلوبين طبيعيان لكن العدد الكلي منخفض؛ قد يرتبط بالأمراض المزمنة أو فقد الدم أو الانحلال.",
        "tests": ["Reticulocyte count", "Kidney function", "CRP"],
    },
    "Macrocytic anemia": {
        "ar": "فقر دم كبير الكريات",
        "desc": "كريات حمراء أكبر من الطبيعي، وغالباً ما يرتبط بنقص فيتامين B12 أو الفوليك.",
        "tests": ["Vitamin B12", "Folate"],
    },
}

# Hard plausibility limits: values outside these are rejected as entry errors.
PLAUSIBLE = {
    "WBC": (0.1, 200), "LYMp": (0, 100), "NEUTp": (0, 100),
    "LYMn": (0, 100), "NEUTn": (0, 150), "RBC": (0.5, 9),
    "HGB": (1, 25), "HCT": (5, 75), "MCV": (40, 150),
    "MCH": (10, 50), "MCHC": (20, 45), "PLT": (1, 2000),
    "PDW": (1, 40), "PCT": (0.01, 2),
}

UNITS = {
    "WBC": "×10³/µL", "LYMp": "%", "NEUTp": "%", "LYMn": "×10³/µL",
    "NEUTn": "×10³/µL", "RBC": "×10⁶/µL", "HGB": "g/dL", "HCT": "%",
    "MCV": "fL", "MCH": "pg", "MCHC": "g/dL", "PLT": "×10³/µL",
    "PDW": "fL", "PCT": "%",
}

LABELS_AR = {
    "WBC": "كريات الدم البيضاء", "LYMp": "الخلايا الليمفاوية %",
    "NEUTp": "العدلات %", "LYMn": "الخلايا الليمفاوية (عدد)",
    "NEUTn": "العدلات (عدد)", "RBC": "كريات الدم الحمراء",
    "HGB": "الهيموغلوبين", "HCT": "الهيماتوكريت",
    "MCV": "متوسط حجم الكرية", "MCH": "متوسط هيموغلوبين الكرية",
    "MCHC": "متوسط تركيز هيموغلوبين الكرية", "PLT": "الصفائح الدموية",
    "PDW": "توزّع حجم الصفائح", "PCT": "نسبة الصفائح (Plateletcrit)",
}


def consistency_issues(v: dict) -> list[str]:
    """Check that the derived red-cell indices agree with the raw counts.

    MCHC = HGB / HCT × 100, MCH = HGB / RBC × 10, MCV = HCT / RBC × 10.
    A gap above 12% almost always means a typing error in one of the values.
    """
    issues = []
    try:
        hgb, hct, rbc = float(v["HGB"]), float(v["HCT"]), float(v["RBC"])
        mchc, mch, mcv = float(v["MCHC"]), float(v["MCH"]), float(v["MCV"])
    except (KeyError, TypeError, ValueError):
        return issues
    if hct > 0 and mchc > 0 and abs(hgb / hct * 100 - mchc) / mchc > 0.12:
        issues.append(f"MCHC ({mchc}) لا يتوافق مع HGB ÷ HCT ({hgb / hct * 100:.1f})")
    if rbc > 0 and mch > 0 and abs(hgb / rbc * 10 - mch) / mch > 0.12:
        issues.append(f"MCH ({mch}) لا يتوافق مع HGB ÷ RBC ({hgb / rbc * 10:.1f})")
    if rbc > 0 and mcv > 0 and abs(hct / rbc * 10 - mcv) / mcv > 0.12:
        issues.append(f"MCV ({mcv}) لا يتوافق مع HCT ÷ RBC ({hct / rbc * 10:.1f})")
    return issues


def out_of_plausible(v: dict) -> list[str]:
    bad = []
    for f in FEATURES:
        x = v.get(f)
        if x is None or (isinstance(x, float) and math.isnan(x)):
            if f in REQUIRED:
                bad.append(f"{f}: قيمة مطلوبة")
            continue
        lo, hi = PLAUSIBLE[f]
        if not lo <= float(x) <= hi:
            bad.append(f"{f}: القيمة {x} خارج الحدود المنطقية ({lo}–{hi})")
    return bad


def rule_based(v: dict, sex: str | None = None) -> tuple[str, list[str]]:
    """Baseline classifier from textbook thresholds (used when no model is trained).

    Returns the class and the reasons, in Arabic, that led to it.
    """
    hgb, mcv = float(v["HGB"]), float(v["MCV"])
    mch, mchc, rbc = float(v["MCH"]), float(v["MCHC"]), float(v["RBC"])
    cutoff = 13.0 if sex == "M" else 12.0
    reasons = []
    if hgb >= cutoff:
        reasons.append(f"HGB = {hgb} g/dL ليس أقل من حدّ فقر الدم ({cutoff})")
        return "Healthy", reasons
    reasons.append(f"HGB = {hgb} g/dL أقل من حدّ فقر الدم ({cutoff})")
    if mcv < 80:
        mentzer = mcv / rbc if rbc else 0
        reasons.append(f"MCV = {mcv} fL أقل من 80 ← كريات صغيرة")
        if mentzer > 13:
            reasons.append(f"مؤشر Mentzer = {mentzer:.1f} أكبر من 13 ← يرجّح نقص الحديد")
            return "Iron deficiency anemia", reasons
        reasons.append(f"مؤشر Mentzer = {mentzer:.1f} لا يتجاوز 13 ← يرجّح سبباً آخر كالثلاسيميا")
        return "Other microcytic anemia", reasons
    if mcv > 100:
        reasons.append(f"MCV = {mcv} fL أكبر من 100 ← كريات كبيرة")
        return "Macrocytic anemia", reasons
    reasons.append(f"MCV = {mcv} fL بين 80 و100 ← كريات طبيعية الحجم")
    if mchc < 32 or mch < 27:
        reasons.append(f"MCHC = {mchc} أو MCH = {mch} منخفض ← ناقص الصباغ")
        return "Normocytic hypochromic anemia", reasons
    reasons.append(f"MCHC = {mchc} وMCH = {mch} طبيعيان ← سوي الصباغ")
    return "Normocytic normochromic anemia", reasons
