import json

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func

from ml.common import ARTIFACTS_DIR, CLASSES, DATA_DIR, FEATURES, LABELS_AR, METRICS_PATH

from ..models import (AuditLog, CBCTest, Classification, DoctorProfile, ModelRecord,
                      ReferenceRange, User, db)
from ..services.classifier import model_info
from ..utils import role_required

bp = Blueprint("admin", __name__, url_prefix="/admin")


@bp.route("/")
@role_required("admin")
def dashboard():
    counts = dict(db.session.query(User.role, func.count()).group_by(User.role).all())
    by_class = dict(db.session.query(Classification.predicted, func.count())
                    .group_by(Classification.predicted).all())
    pending_docs = DoctorProfile.query.filter_by(is_verified=False).count()
    return render_template("admin/dashboard.html", counts=counts, n_tests=CBCTest.query.count(),
                           by_class=by_class, pending_docs=pending_docs, model=model_info())


@bp.route("/users")
@role_required("admin")
def users():
    role = request.args.get("role")
    q = User.query.order_by(User.created_at.desc())
    if role in ("patient", "doctor", "admin"):
        q = q.filter_by(role=role)
    return render_template("admin/users.html", users=q.all(), role=role)


@bp.route("/users/<int:uid>/toggle", methods=["POST"])
@role_required("admin")
def toggle_user(uid):
    u = db.session.get(User, uid) or abort(404)
    if u.id == current_user.id:
        flash("لا يمكنك إيقاف حسابك.", "warning")
    else:
        u.is_active_flag = not u.is_active_flag
        db.session.commit()
        flash(f"تم {'تفعيل' if u.is_active_flag else 'إيقاف'} حساب {u.name}.", "success")
    return redirect(request.referrer or url_for("admin.users"))


@bp.route("/doctors/<int:uid>/verify", methods=["POST"])
@role_required("admin")
def verify_doctor(uid):
    u = db.session.get(User, uid) or abort(404)
    if u.role != "doctor":
        abort(400)
    u.doctor.is_verified = not u.doctor.is_verified
    db.session.commit()
    flash(f"{'تم توثيق' if u.doctor.is_verified else 'أُلغي توثيق'} الطبيب {u.name}.", "success")
    return redirect(request.referrer or url_for("admin.users", role="doctor"))


@bp.route("/ranges", methods=["GET", "POST"])
@role_required("admin")
def ranges():
    rs = {r.param: r for r in ReferenceRange.query.all()}
    if request.method == "POST":
        for p, r in rs.items():
            for fld in ("low", "high", "low_f", "high_f"):
                raw = request.form.get(f"{p}_{fld}", "").strip()
                try:
                    setattr(r, fld, float(raw) if raw else None)
                except ValueError:
                    flash(f"قيمة غير صحيحة في {p}.", "danger")
                    return redirect(url_for("admin.ranges"))
        db.session.commit()
        flash("تم حفظ المدى الطبيعي.", "success")
        return redirect(url_for("admin.ranges"))
    return render_template("admin/ranges.html", rs=rs, FEATURES=FEATURES, LABELS_AR=LABELS_AR)


@bp.route("/model", methods=["GET", "POST"])
@role_required("admin")
def model():
    if request.method == "POST":
        f = request.files.get("csv")
        if f and f.filename:
            if not f.filename.lower().endswith(".csv"):
                flash("ارفع ملف CSV.", "danger")
                return redirect(url_for("admin.model"))
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            csv_path = DATA_DIR / "anemia.csv"
            f.save(csv_path)
        else:
            csv_path = DATA_DIR / "anemia.csv"
        if not csv_path.exists():
            flash("لا يوجد ملف بيانات. ارفع ملف CSV أولاً.", "warning")
            return redirect(url_for("admin.model"))
        from ml.train import train
        try:
            m = train(csv_path, ARTIFACTS_DIR)
        except SystemExit as e:
            flash(f"فشل التدريب: {e}", "danger")
            return redirect(url_for("admin.model"))
        except Exception as e:  # show the reason instead of a 500 page
            flash(f"فشل التدريب: {type(e).__name__}: {e}", "danger")
            return redirect(url_for("admin.model"))
        db.session.add(ModelRecord(version=m["version"], algorithm=m["algorithm"],
                                   accuracy=m["accuracy"], macro_f1=m["macro_f1"],
                                   rows_clean=m["cleaning"]["rows_clean"], trained_by=current_user.id))
        db.session.commit()
        flash(f"اكتمل التدريب: {m['algorithm']} — Macro-F1 = {m['macro_f1']:.3f}", "success")
        return redirect(url_for("admin.model"))
    metrics = json.loads(METRICS_PATH.read_text(encoding="utf-8")) if METRICS_PATH.exists() else None
    history = ModelRecord.query.order_by(ModelRecord.trained_at.desc()).all()
    return render_template("admin/model.html", metrics=metrics, history=history,
                           info=model_info(), CLASSES=CLASSES,
                           has_csv=(DATA_DIR / "anemia.csv").exists())


@bp.route("/model/figure/<name>")
@role_required("admin")
def figure(name):
    from flask import send_from_directory
    if name not in ("confusion_matrix.png", "class_distribution.png"):
        abort(404)
    return send_from_directory(ARTIFACTS_DIR, name)


@bp.route("/audit")
@role_required("admin")
def audit_log():
    logs = AuditLog.query.order_by(AuditLog.at.desc()).limit(200).all()
    names = {u.id: u.name for u in User.query.all()}
    return render_template("admin/audit.html", logs=logs, names=names)
