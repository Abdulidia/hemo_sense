"""Hemo Sense — Flask application factory."""
from __future__ import annotations

import os
from pathlib import Path

from urllib.parse import urlparse

from flask import Flask, redirect, render_template, request, session, url_for
from flask_login import LoginManager, current_user
from flask_wtf.csrf import CSRFProtect

from .i18n import LANGS, _, get_lang
from .models import DEFAULT_RANGES, Message, ReferenceRange, User, db

login_manager = LoginManager()
csrf = CSRFProtect()


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    hosted = bool(os.environ.get("RENDER"))  # Render sets RENDER=true on its servers
    if hosted and not os.environ.get("SECRET_KEY"):
        raise RuntimeError("Set the SECRET_KEY environment variable before running online.")
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", "change-me-in-production"),
        SESSION_COOKIE_SECURE=hosted,  # cookies only over HTTPS online
        REMEMBER_COOKIE_SECURE=hosted,
        SQLALCHEMY_DATABASE_URI=os.environ.get(
            "DATABASE_URL", f"sqlite:///{Path(app.instance_path) / 'hemo_sense.db'}"),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        UPLOAD_DIR=str(Path(app.instance_path) / "uploads"),
        MAX_CONTENT_LENGTH=10 * 1024 * 1024,  # 10 MB uploads
    )
    if test_config:
        app.config.update(test_config)
    Path(app.config["UPLOAD_DIR"]).mkdir(parents=True, exist_ok=True)

    db.init_app(app)
    csrf.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "سجّل الدخول للمتابعة."
    login_manager.login_message_category = "warning"
    login_manager.localize_callback = _

    from .admin.routes import bp as admin_bp
    from .auth.routes import bp as auth_bp
    from .doctor.routes import bp as doctor_bp
    from .messages.routes import bp as messages_bp
    from .patient.routes import bp as patient_bp
    for bp in (auth_bp, patient_bp, doctor_bp, admin_bp, messages_bp):
        app.register_blueprint(bp)

    from .services.analysis import class_ar
    from ml.common import CLASS_INFO, CLASSES, REQUIRED

    # Globals (not context) so imported macros can use them too.
    app.jinja_env.globals.update(class_ar=class_ar, CLASS_INFO=CLASS_INFO, CLASSES=CLASSES,
                                 REQUIRED=REQUIRED, _=_, get_lang=get_lang)

    @app.context_processor
    def inject():
        unread = 0
        if current_user.is_authenticated:
            unread = Message.query.filter_by(receiver_id=current_user.id, is_read=False).count()
        lang = get_lang()
        return {"unread_count": unread, "lang": lang,
                "dir": "rtl" if lang == "ar" else "ltr",
                # "back" arrows point toward the start of the line
                "back_icon": "bi-arrow-right" if lang == "ar" else "bi-arrow-left"}

    @app.route("/lang/<code>")
    def set_lang(code):
        if code in LANGS:
            session["lang"] = code
            session.permanent = True  # remember the choice after the browser closes
        ref = request.referrer
        # Go back to the same page, but only on this site and never to a POST-only URL.
        if ref and urlparse(ref).netloc == request.host and not urlparse(ref).path.endswith("/upload"):
            return redirect(ref)
        return redirect(url_for("index"))

    @app.route("/")
    def index():
        if current_user.is_authenticated:
            return redirect(url_for(f"{current_user.role}.dashboard"))
        return render_template("index.html")

    @app.route("/about")
    def about():
        return render_template("about.html")

    @app.errorhandler(403)
    def forbidden(e):
        return render_template("error.html", code=403, msg=_("ليست لديك صلاحية لهذه الصفحة.")), 403

    @app.errorhandler(404)
    def not_found(e):
        return render_template("error.html", code=404, msg=_("الصفحة غير موجودة.")), 404

    @app.errorhandler(413)
    def too_large(e):
        return render_template("error.html", code=413, msg=_("حجم الملف أكبر من 10 ميغابايت.")), 413

    with app.app_context():
        db.create_all()
        seed_ranges()

    from .cli import register_cli
    register_cli(app)
    return app


@login_manager.user_loader
def load_user(uid):
    return db.session.get(User, int(uid))


def seed_ranges():
    if ReferenceRange.query.count():
        return
    from ml.common import UNITS
    for p, (lo, hi, lf, hf) in DEFAULT_RANGES.items():
        db.session.add(ReferenceRange(param=p, unit=UNITS[p], low=lo, high=hi, low_f=lf, high_f=hf))
    db.session.commit()
