import re
import uuid
from datetime import date
from pathlib import Path

from flask import (Blueprint, abort, current_app, flash, redirect, render_template, request,
                   send_file, url_for)
from flask_login import current_user, login_required

from ml.common import FEATURES, LABELS_AR, UNITS

from ..models import CBCTest, DoctorProfile, PatientDoctor, db
from ..services import extraction
from ..services.analysis import (audit, can_view_patient, chart_series, compare, create_test,
                                 doctor_of, parse_values, progress, ranges_map, value_rows)
from ..services.classifier import model_info
from ..services.report import build_pdf
from ..utils import role_required

bp = Blueprint("patient", __name__, url_prefix="/patient")
ALLOWED = {".pdf", ".png", ".jpg", ".jpeg"}


def _tests(user_id):
    return (CBCTest.query.filter_by(patient_id=user_id)
            .order_by(CBCTest.test_date, CBCTest.id).all())


def _sex(user):
    return user.patient.gender if user.patient else None


def _get_test(test_id) -> CBCTest:
    t = db.session.get(CBCTest, test_id) or abort(404)
    if not can_view_patient(current_user, t.patient):
        abort(403)
    return t


@bp.route("/")
@role_required("patient")
def dashboard():
    tests = _tests(current_user.id)
    last = tests[-1] if tests else None
    return render_template("patient/dashboard.html", tests=tests, last=last,
                           progress=progress(tests, _sex(current_user)),
                           doctor=doctor_of(current_user), series=chart_series(tests[-8:]))


@bp.route("/tests/new", methods=["GET", "POST"])
@role_required("patient")
def new_test():
    values, form = {}, request.form
    if request.method == "POST":
        values, errors = parse_values(form)
        try:
            tdate = date.fromisoformat(form.get("test_date", ""))
            if tdate > date.today():
                errors.append("تاريخ التحليل لا يمكن أن يكون في المستقبل.")
        except ValueError:
            errors.append("أدخل تاريخ التحليل.")
        token = form.get("file_token") or None
        if token and (not re.fullmatch(r"[0-9a-f]{32}\.(pdf|png|jpe?g)", token)
                      or not (Path(current_app.config["UPLOAD_DIR"]) / token).exists()):
            token = None
        if errors:
            for e in errors:
                flash(e, "danger")
        else:
            t = create_test(current_user, values, tdate, form.get("lab_name", "").strip(),
                            "upload" if token else "manual", token, current_user)
            flash("تم حفظ التحليل وتصنيفه.", "success")
            return redirect(url_for("patient.test_detail", test_id=t.id))
    return render_template("patient/new_test.html", values=values or form, form=form,
                           FEATURES=FEATURES, LABELS_AR=LABELS_AR, UNITS=UNITS,
                           ranges=ranges_map(), today=date.today().isoformat())


@bp.route("/tests/upload", methods=["POST"])
@role_required("patient")
def upload():
    f = request.files.get("report")
    if not f or not f.filename:
        flash("اختر ملفاً أولاً.", "warning")
        return redirect(url_for("patient.new_test"))
    ext = Path(f.filename).suffix.lower()
    if ext not in ALLOWED:
        flash("الملفات المسموحة: PDF أو PNG أو JPG.", "danger")
        return redirect(url_for("patient.new_test"))
    token = f"{uuid.uuid4().hex}{ext}"
    path = Path(current_app.config["UPLOAD_DIR"]) / token
    f.save(path)
    values, msg = extraction.extract(path)
    flash(msg, "info" if values else "warning")
    return render_template("patient/new_test.html", values=values, form={"file_token": token},
                           file_token=token, FEATURES=FEATURES, LABELS_AR=LABELS_AR, UNITS=UNITS,
                           ranges=ranges_map(), today=date.today().isoformat(), extracted=True)


@bp.route("/tests/<int:test_id>")
@login_required
def test_detail(test_id):
    t = _get_test(test_id)
    sex = _sex(t.patient)
    history = _tests(t.patient_id)
    idx = next(i for i, h in enumerate(history) if h.id == t.id)
    prev = history[idx - 1] if idx > 0 else None
    if current_user.role == "doctor":
        audit(current_user, "view_test", f"test:{t.id}")
    return render_template("patient/test_detail.html", t=t, rows=value_rows(t, sex),
                           c=t.classification, prev=prev,
                           cmp=compare(prev, t, sex) if prev else None, model=model_info())


@bp.route("/tests/<int:test_id>/report.pdf")
@login_required
def report(test_id):
    t = _get_test(test_id)
    pdf = build_pdf(t, value_rows(t, _sex(t.patient)), _tests(t.patient_id))
    from io import BytesIO
    return send_file(BytesIO(pdf), mimetype="application/pdf", as_attachment=True,
                     download_name=f"HemoSense-report-{t.test_date}-{t.id}.pdf")


@bp.route("/tests/<int:test_id>/file")
@login_required
def original_file(test_id):
    t = _get_test(test_id)
    if not t.file_path:
        abort(404)
    return send_file(Path(current_app.config["UPLOAD_DIR"]) / t.file_path)


@bp.route("/tests/<int:test_id>/delete", methods=["POST"])
@role_required("patient")
def delete_test(test_id):
    t = _get_test(test_id)
    if t.patient_id != current_user.id:
        abort(403)
    db.session.delete(t)
    db.session.commit()
    flash("تم حذف التحليل.", "info")
    return redirect(url_for("patient.history"))


@bp.route("/history")
@role_required("patient")
def history():
    tests = list(reversed(_tests(current_user.id)))
    return render_template("patient/history.html", tests=tests, patient=current_user)


@bp.route("/compare")
@login_required
def compare_view():
    pid = request.args.get("patient", type=int) or current_user.id
    tests = _tests(pid)
    if not tests:
        flash("لا توجد تحاليل للمقارنة.", "warning")
        return redirect(url_for("index"))
    if not can_view_patient(current_user, tests[0].patient):
        abort(403)
    a_id, b_id = request.args.get("a", type=int), request.args.get("b", type=int)
    by_id = {t.id: t for t in tests}
    a = by_id.get(a_id) or (tests[-2] if len(tests) > 1 else None)
    b = by_id.get(b_id) or tests[-1]
    if a and b and a.test_date > b.test_date:
        a, b = b, a
    rows = compare(a, b, _sex(tests[0].patient)) if a and a.id != b.id else None
    return render_template("patient/compare.html", tests=tests, a=a, b=b, rows=rows,
                           patient=tests[0].patient)


@bp.route("/charts")
@role_required("patient")
def charts():
    tests = _tests(current_user.id)
    return render_template("patient/charts.html", series=chart_series(tests),
                           ranges=ranges_map(), sex=_sex(current_user), patient=current_user,
                           tests=tests)


@bp.route("/doctor", methods=["GET", "POST"])
@role_required("patient")
def link_doctor():
    if request.method == "POST":
        code = request.form.get("code", "").strip().upper()
        doc = DoctorProfile.query.filter_by(invite_code=code).first()
        if not doc or not doc.is_verified or not doc.user.is_active:
            flash("الكود غير صحيح أو أن الطبيب غير موثّق بعد.", "danger")
        else:
            PatientDoctor.query.filter_by(patient_id=current_user.id).delete()
            db.session.add(PatientDoctor(patient_id=current_user.id, doctor_id=doc.user_id))
            db.session.commit()
            flash(f"تم ربط حسابك بالطبيب {doc.user.name}.", "success")
            return redirect(url_for("patient.dashboard"))
    return render_template("patient/link_doctor.html", doctor=doctor_of(current_user))
