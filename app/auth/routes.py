import re

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from ..models import DoctorProfile, PatientProfile, User, db

bp = Blueprint("auth", __name__, url_prefix="/auth")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("index"))
    form = request.form
    if request.method == "POST":
        name = form.get("name", "").strip()
        email = form.get("email", "").strip().lower()
        pw = form.get("password", "")
        role = form.get("role", "patient")
        errors = []
        if len(name) < 3:
            errors.append("الاسم قصير جداً.")
        if not EMAIL_RE.match(email):
            errors.append("البريد الإلكتروني غير صحيح.")
        if len(pw) < 8:
            errors.append("كلمة المرور يجب ألا تقل عن 8 أحرف.")
        if pw != form.get("password2", ""):
            errors.append("كلمتا المرور غير متطابقتين.")
        if role not in ("patient", "doctor"):
            errors.append("نوع الحساب غير صحيح.")
        if role == "doctor" and not form.get("license_no", "").strip():
            errors.append("رقم الترخيص مطلوب لحساب الطبيب.")
        if User.query.filter_by(email=email).first():
            errors.append("هذا البريد مسجّل مسبقاً.")
        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("auth/register.html", form=form)

        u = User(name=name, email=email, role=role, phone=form.get("phone", "").strip() or None)
        u.set_password(pw)
        if role == "patient":
            u.patient = PatientProfile(gender=form.get("gender") or None)
        else:
            u.doctor = DoctorProfile(specialty=form.get("specialty", "").strip(),
                                     license_no=form.get("license_no", "").strip())
        db.session.add(u)
        db.session.commit()
        if role == "doctor":
            flash("تم إنشاء حسابك. سيُفعَّل الوصول إلى المرضى بعد توثيق المدير لترخيصك.", "info")
        else:
            flash("تم إنشاء الحساب بنجاح.", "success")
        login_user(u)
        return redirect(url_for("index"))
    return render_template("auth/register.html", form=form)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("index"))
    if request.method == "POST":
        u = User.query.filter_by(email=request.form.get("email", "").strip().lower()).first()
        if not u or not u.check_password(request.form.get("password", "")):
            flash("البريد أو كلمة المرور غير صحيحة.", "danger")
        elif not u.is_active:
            flash("هذا الحساب موقوف. تواصل مع مدير النظام.", "danger")
        else:
            login_user(u, remember=bool(request.form.get("remember")))
            nxt = request.args.get("next")
            if nxt and nxt.startswith("/") and not nxt.startswith("//"):
                return redirect(nxt)
            return redirect(url_for("index"))
    return render_template("auth/login.html")


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("تم تسجيل الخروج.", "info")
    return redirect(url_for("index"))


@bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    u = current_user
    if request.method == "POST":
        u.name = request.form.get("name", u.name).strip() or u.name
        u.phone = request.form.get("phone", "").strip() or None
        if u.role == "patient":
            from datetime import date
            u.patient.gender = request.form.get("gender") or None
            bd = request.form.get("birth_date")
            try:
                u.patient.birth_date = date.fromisoformat(bd) if bd else None
            except ValueError:
                flash("تاريخ الميلاد غير صحيح.", "danger")
            u.patient.chronic_conditions = request.form.get("chronic_conditions", "").strip() or None
        if u.role == "doctor":
            u.doctor.specialty = request.form.get("specialty", "").strip()
        new_pw = request.form.get("new_password", "")
        if new_pw:
            if not u.check_password(request.form.get("current_password", "")):
                flash("كلمة المرور الحالية غير صحيحة.", "danger")
                return redirect(url_for("auth.profile"))
            if len(new_pw) < 8:
                flash("كلمة المرور الجديدة قصيرة.", "danger")
                return redirect(url_for("auth.profile"))
            u.set_password(new_pw)
        db.session.commit()
        flash("تم حفظ الملف الشخصي.", "success")
        return redirect(url_for("auth.profile"))
    return render_template("auth/profile.html")
