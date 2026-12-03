"""Business logic shared by patient and doctor pages."""
from __future__ import annotations

import json
from datetime import date

from ml.common import (CLASS_INFO, FEATURES, LABELS_AR, OPTIONAL, UNITS, consistency_issues,
                       out_of_plausible)

from ..i18n import _
from ..models import AuditLog, CBCTest, Classification, PatientDoctor, ReferenceRange, User, db
from .classifier import predict


def ranges_map() -> dict:
    return {r.param: r for r in ReferenceRange.query.all()}


def value_rows(test: CBCTest, sex: str | None) -> list[dict]:
    """One row per parameter: value, unit, normal range and low/normal/high status."""
    rm = ranges_map()
    rows = []
    for f in FEATURES:
        v = getattr(test, f)
        if v is None:
            continue
        r = rm.get(f)
        lo, hi = r.bounds(sex) if r else (None, None)
        status = "normal"
        if lo is not None and v < lo:
            status = "low"
        elif hi is not None and v > hi:
            status = "high"
        rows.append({"param": f, "label": LABELS_AR[f], "value": v, "unit": UNITS[f],
                     "low": lo, "high": hi, "status": status})
    return rows


def parse_values(form) -> tuple[dict, list[str]]:
    values, errors = {}, []
    for f in FEATURES:
        raw = (form.get(f) or "").strip().replace(",", ".")
        if not raw and f in OPTIONAL:
            values[f] = None
            continue
        try:
            values[f] = float(raw)
        except ValueError:
            errors.append(f"{f}: أدخل رقماً صحيحاً")
    if not errors:
        errors = out_of_plausible(values)
    return values, errors


def create_test(patient: User, values: dict, test_date: date, lab_name: str,
                source: str, file_path: str | None, created_by: User) -> CBCTest:
    t = CBCTest(patient_id=patient.id, test_date=test_date, lab_name=lab_name or None,
                source=source, file_path=file_path, created_by=created_by.id, **values)
    db.session.add(t)
    db.session.flush()
    sex = patient.patient.gender if patient.patient else None
    res = predict(values, sex)
    db.session.add(Classification(
        test_id=t.id, predicted=res["label"], rule_label=res.get("rule_label"),
        confidence=res["confidence"], method=res["method"], model_version=res["model_version"],
        probabilities_json=json.dumps(res["probabilities"]),
        explanation_json=json.dumps({"contributions": res["contributions"],
                                     "tree_path": res.get("tree_path", []),
                                     "reasons": res["reasons"],
                                     "warnings": consistency_issues(values)}, ensure_ascii=False),
    ))
    db.session.commit()
    return t


def class_ar(label: str | None) -> str:
    """Display name of a class in the visitor's language (Arabic by default)."""
    if not label:
        return "—"
    return _(CLASS_INFO.get(label, {}).get("ar", label))


def compare(a: CBCTest, b: CBCTest, sex: str | None) -> list[dict]:
    """Side-by-side comparison; `better` says whether b moved toward the normal range."""
    rm = ranges_map()
    rows = []
    for f in FEATURES:
        va, vb = getattr(a, f), getattr(b, f)
        if va is None or vb is None:
            continue
        r = rm.get(f)
        lo, hi = r.bounds(sex) if r else (None, None)
        diff = vb - va
        pct = (diff / va * 100) if va else 0

        def dist(v):
            if lo is not None and v < lo:
                return lo - v
            if hi is not None and v > hi:
                return v - hi
            return 0
        da, db_ = dist(va), dist(vb)
        better = None if abs(da - db_) < 1e-9 else db_ < da
        rows.append({"param": f, "label": LABELS_AR[f], "unit": UNITS[f], "a": va, "b": vb,
                     "diff": diff, "pct": pct, "better": better})
    return rows


def progress(tests: list[CBCTest], sex: str | None) -> dict | None:
    """Overall trend between the two most recent tests, driven by hemoglobin."""
    if len(tests) < 2:
        return None
    prev, last = tests[-2], tests[-1]
    cutoff = 13.0 if sex == "M" else 12.0
    d = last.HGB - prev.HGB
    was_anemic, is_anemic = prev.HGB < cutoff, last.HGB < cutoff
    if was_anemic and not is_anemic:
        state, text = "improved", "تحسّن: الهيموغلوبين عاد إلى النطاق الطبيعي"
    elif d >= 0.5 and is_anemic:
        state, text = "improved", f"تحسّن: ارتفع الهيموغلوبين {d:.1f} g/dL"
    elif d <= -0.5:
        state, text = "worse", f"تراجع: انخفض الهيموغلوبين {abs(d):.1f} g/dL"
    else:
        state, text = "stable", "مستقر: تغيّر الهيموغلوبين أقل من 0.5 g/dL"
    return {"state": state, "text": text, "prev": prev, "last": last, "delta": d}


def doctor_of(patient: User) -> User | None:
    link = PatientDoctor.query.filter_by(patient_id=patient.id).first()
    return link.doctor if link else None


def can_view_patient(viewer: User, patient: User) -> bool:
    if viewer.id == patient.id:
        return True
    if viewer.role == "doctor":
        return PatientDoctor.query.filter_by(patient_id=patient.id, doctor_id=viewer.id).first() is not None
    return False


def audit(user: User, action: str, target: str = ""):
    db.session.add(AuditLog(user_id=user.id, action=action, target=target))
    db.session.commit()


def chart_series(tests: list[CBCTest]) -> dict:
    return {
        "dates": [t.test_date.isoformat() for t in tests],
        "values": {f: [getattr(t, f) for t in tests] for f in FEATURES},
    }
