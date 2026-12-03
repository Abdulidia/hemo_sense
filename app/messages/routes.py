from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import and_, or_

from ..models import CBCTest, Message, PatientDoctor, User, db
from ..utils import role_required

bp = Blueprint("messages", __name__, url_prefix="/messages")


def contacts_for(user):
    """Patients talk to their doctor; doctors talk to their linked patients."""
    if user.role == "patient":
        links = PatientDoctor.query.filter_by(patient_id=user.id).all()
        return [l.doctor for l in links]
    if user.role == "doctor":
        links = PatientDoctor.query.filter_by(doctor_id=user.id).all()
        return [l.patient for l in links]
    return []


def _thread(a, b):
    return (Message.query.filter(or_(and_(Message.sender_id == a, Message.receiver_id == b),
                                     and_(Message.sender_id == b, Message.receiver_id == a)))
            .order_by(Message.sent_at))


@bp.route("/")
@role_required("patient", "doctor")
def inbox():
    contacts = contacts_for(current_user)
    if len(contacts) == 1 and current_user.role == "patient":
        return redirect(url_for("messages.thread", uid=contacts[0].id,
                                test=request.args.get("test", type=int)))
    if not contacts and current_user.role == "patient":
        flash("اربط حسابك بطبيب أولاً لتتمكن من مراسلته.", "info")
        return redirect(url_for("patient.link_doctor"))
    items = []
    for c in contacts:
        last = _thread(current_user.id, c.id).order_by(None).order_by(Message.sent_at.desc()).first()
        unread = Message.query.filter_by(sender_id=c.id, receiver_id=current_user.id, is_read=False).count()
        items.append({"user": c, "last": last, "unread": unread})
    items.sort(key=lambda i: i["last"].sent_at if i["last"] else i["user"].created_at, reverse=True)
    return render_template("messages/inbox.html", items=items)


@bp.route("/<int:uid>", methods=["GET", "POST"])
@role_required("patient", "doctor")
def thread(uid):
    other = db.session.get(User, uid) or abort(404)
    if other not in contacts_for(current_user):
        abort(403)
    if request.method == "POST":
        body = request.form.get("body", "").strip()
        test_id = request.form.get("test_id", type=int)
        if test_id:
            t = db.session.get(CBCTest, test_id)
            pid = current_user.id if current_user.role == "patient" else other.id
            if not t or t.patient_id != pid:
                test_id = None
        if body:
            db.session.add(Message(sender_id=current_user.id, receiver_id=other.id,
                                   body=body[:4000], test_id=test_id))
            db.session.commit()
        else:
            flash("اكتب نص الرسالة.", "warning")
        return redirect(url_for("messages.thread", uid=uid))
    msgs = _thread(current_user.id, other.id).all()
    for m in msgs:
        if m.receiver_id == current_user.id and not m.is_read:
            m.is_read = True
    db.session.commit()
    pid = current_user.id if current_user.role == "patient" else other.id
    tests = CBCTest.query.filter_by(patient_id=pid).order_by(CBCTest.test_date.desc()).all()
    return render_template("messages/thread.html", other=other, msgs=msgs, tests=tests,
                           preselect=request.args.get("test", type=int))


@bp.route("/<int:uid>/poll")
@login_required
def poll(uid):
    """Lightweight polling endpoint: returns messages newer than `after`."""
    other = db.session.get(User, uid) or abort(404)
    if other not in contacts_for(current_user):
        abort(403)
    after = request.args.get("after", 0, type=int)
    msgs = _thread(current_user.id, uid).filter(Message.id > after).all()
    for m in msgs:
        if m.receiver_id == current_user.id:
            m.is_read = True
    db.session.commit()
    return jsonify([{"id": m.id, "mine": m.sender_id == current_user.id, "body": m.body,
                     "at": m.sent_at.strftime("%Y-%m-%d %H:%M"),
                     "test": url_for("patient.test_detail", test_id=m.test_id) if m.test_id else None}
                    for m in msgs])
