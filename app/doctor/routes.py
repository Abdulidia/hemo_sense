from datetime import datetime

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from ml.common import CLASSES

from ..models import CBCTest, DoctorReview, PatientDoctor, User, db
from ..services.analysis import audit, chart_series, progress, ranges_map
from ..utils import role_required

bp = Blueprint("doctor", __name__, url_prefix="/doctor")


def _my_patient_ids():
    return [l.patient_id for l in PatientDoctor.query.filter_by(doctor_id=current_user.id)]


@bp.route("/")
@role_required("doctor")
def dashboard():
    ids = _my_patient_ids()
    pending = (CBCTest.query.filter(CBCTest.patient_id.in_(ids))
               .filter(~CBCTest.review.has()).order_by(CBCTest.created_at.desc()).all()) if ids else []
    return render_template("doctor/dashboard.html", n_patients=len(ids), pending=pending,
                           verified=current_user.doctor.is_verified)


@bp.route("/patients")
@role_required("doctor")
def patients():
    q = request.args.get("q", "").strip()
    links = PatientDoctor.query.filter_by(doctor_id=current_user.id).all()
    rows = []
    for l in links:
        p = l.patient
        if q and q.lower() not in p.name.lower():
            continue
        tests = CBCTest.query.filter_by(patient_id=p.id).order_by(CBCTest.test_date, CBCTest.id).all()
        rows.append({"p": p, "n": len(tests), "last": tests[-1] if tests else None,
                     "progress": progress(tests, p.patient.gender if p.patient else None)})
    return render_template("doctor/patients.html", rows=rows, q=q)


@bp.route("/patients/<int:pid>")
@role_required("doctor")
def patient_record(pid):
    if pid not in _my_patient_ids():
        abort(403)
    p = db.session.get(User, pid) or abort(404)
    tests = CBCTest.query.filter_by(patient_id=pid).order_by(CBCTest.test_date, CBCTest.id).all()
    audit(current_user, "view_record", f"patient:{pid}")
    sex = p.patient.gender if p.patient else None
    return render_template("doctor/patient_record.html", p=p, tests=list(reversed(tests)),
                           series=chart_series(tests), ranges=ranges_map(), sex=sex,
                           progress=progress(tests, sex))


@bp.route("/tests/<int:test_id>/review", methods=["POST"])
@role_required("doctor")
def review(test_id):
    t = db.session.get(CBCTest, test_id) or abort(404)
    if t.patient_id not in _my_patient_ids():
        abort(403)
    label = request.form.get("final_label")
    if label not in CLASSES:
        flash("اختر فئة صحيحة.", "danger")
        return redirect(url_for("patient.test_detail", test_id=t.id))
    r = t.review or DoctorReview(test_id=t.id, doctor_id=current_user.id)
    r.final_label, r.note = label, request.form.get("note", "").strip() or None
    r.status, r.reviewed_at, r.doctor_id = "approved", datetime.utcnow(), current_user.id
    db.session.add(r)
    db.session.commit()
    audit(current_user, "review", f"test:{t.id}")
    flash("تم حفظ المراجعة.", "success")
    return redirect(url_for("patient.test_detail", test_id=t.id))
