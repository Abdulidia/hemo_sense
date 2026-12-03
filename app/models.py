"""Database tables (SQLAlchemy). SQLite by default; set DATABASE_URL for MySQL."""
from __future__ import annotations

import json
import secrets
from datetime import date, datetime

from flask_login import UserMixin
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash

from ml.common import FEATURES

db = SQLAlchemy()


class User(UserMixin, db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(10), nullable=False)  # patient | doctor | admin
    phone = db.Column(db.String(30))
    is_active_flag = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    patient = db.relationship("PatientProfile", uselist=False, back_populates="user",
                              cascade="all, delete-orphan")
    doctor = db.relationship("DoctorProfile", uselist=False, back_populates="user",
                             cascade="all, delete-orphan")

    @property
    def is_active(self):
        return self.is_active_flag

    def set_password(self, pw: str):
        self.password_hash = generate_password_hash(pw)

    def check_password(self, pw: str) -> bool:
        return check_password_hash(self.password_hash, pw)

    @property
    def role_ar(self):
        return {"patient": "مريض", "doctor": "طبيب", "admin": "مدير"}[self.role]


class PatientProfile(db.Model):
    __tablename__ = "patients"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), unique=True, nullable=False)
    gender = db.Column(db.String(1))  # M | F
    birth_date = db.Column(db.Date)
    chronic_conditions = db.Column(db.Text)
    user = db.relationship("User", back_populates="patient")

    @property
    def age(self):
        if not self.birth_date:
            return None
        t = date.today()
        b = self.birth_date
        return t.year - b.year - ((t.month, t.day) < (b.month, b.day))


class DoctorProfile(db.Model):
    __tablename__ = "doctors"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), unique=True, nullable=False)
    specialty = db.Column(db.String(120))
    license_no = db.Column(db.String(60))
    is_verified = db.Column(db.Boolean, default=False, nullable=False)
    invite_code = db.Column(db.String(12), unique=True,
                            default=lambda: secrets.token_hex(3).upper())
    user = db.relationship("User", back_populates="doctor")


class PatientDoctor(db.Model):
    __tablename__ = "patient_doctor"
    patient_id = db.Column(db.Integer, db.ForeignKey("users.id"), primary_key=True)
    doctor_id = db.Column(db.Integer, db.ForeignKey("users.id"), primary_key=True)
    linked_at = db.Column(db.DateTime, default=datetime.utcnow)
    patient = db.relationship("User", foreign_keys=[patient_id])
    doctor = db.relationship("User", foreign_keys=[doctor_id])


class CBCTest(db.Model):
    __tablename__ = "cbc_tests"
    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    test_date = db.Column(db.Date, nullable=False)
    lab_name = db.Column(db.String(120))
    source = db.Column(db.String(10), default="manual")  # manual | upload
    file_path = db.Column(db.String(255))
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    WBC = db.Column(db.Float, nullable=False)
    LYMp = db.Column(db.Float)
    NEUTp = db.Column(db.Float)
    LYMn = db.Column(db.Float)
    NEUTn = db.Column(db.Float)
    RBC = db.Column(db.Float, nullable=False)
    HGB = db.Column(db.Float, nullable=False)
    HCT = db.Column(db.Float, nullable=False)
    MCV = db.Column(db.Float, nullable=False)
    MCH = db.Column(db.Float, nullable=False)
    MCHC = db.Column(db.Float, nullable=False)
    PLT = db.Column(db.Float, nullable=False)
    PDW = db.Column(db.Float)
    PCT = db.Column(db.Float)

    patient = db.relationship("User", foreign_keys=[patient_id])
    classification = db.relationship("Classification", uselist=False, back_populates="test",
                                     cascade="all, delete-orphan")
    review = db.relationship("DoctorReview", uselist=False, back_populates="test",
                             cascade="all, delete-orphan")

    def values(self) -> dict:
        return {f: getattr(self, f) for f in FEATURES}

    @property
    def final_label(self) -> str | None:
        """Doctor's approved label wins over the model's prediction."""
        if self.review and self.review.status == "approved" and self.review.final_label:
            return self.review.final_label
        return self.classification.predicted if self.classification else None


class Classification(db.Model):
    __tablename__ = "classifications"
    id = db.Column(db.Integer, primary_key=True)
    test_id = db.Column(db.Integer, db.ForeignKey("cbc_tests.id"), unique=True, nullable=False)
    predicted = db.Column(db.String(60), nullable=False)
    rule_label = db.Column(db.String(60))
    confidence = db.Column(db.Float)
    method = db.Column(db.String(10))  # ml | rules
    model_version = db.Column(db.String(40))
    probabilities_json = db.Column(db.Text, default="{}")
    explanation_json = db.Column(db.Text, default="{}")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    test = db.relationship("CBCTest", back_populates="classification")

    @property
    def probabilities(self):
        return json.loads(self.probabilities_json or "{}")

    @property
    def explanation(self):
        return json.loads(self.explanation_json or "{}")


class DoctorReview(db.Model):
    __tablename__ = "doctor_reviews"
    id = db.Column(db.Integer, primary_key=True)
    test_id = db.Column(db.Integer, db.ForeignKey("cbc_tests.id"), unique=True, nullable=False)
    doctor_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    final_label = db.Column(db.String(60))
    note = db.Column(db.Text)
    status = db.Column(db.String(10), default="approved")  # approved
    reviewed_at = db.Column(db.DateTime, default=datetime.utcnow)
    test = db.relationship("CBCTest", back_populates="review")
    doctor = db.relationship("User")


class Message(db.Model):
    __tablename__ = "messages"
    id = db.Column(db.Integer, primary_key=True)
    sender_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    receiver_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    test_id = db.Column(db.Integer, db.ForeignKey("cbc_tests.id"))
    body = db.Column(db.Text, nullable=False)
    is_read = db.Column(db.Boolean, default=False, nullable=False)
    sent_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    sender = db.relationship("User", foreign_keys=[sender_id])
    receiver = db.relationship("User", foreign_keys=[receiver_id])
    test = db.relationship("CBCTest")


class ReferenceRange(db.Model):
    """Normal ranges shown beside each value; editable by the admin."""
    __tablename__ = "reference_ranges"
    id = db.Column(db.Integer, primary_key=True)
    param = db.Column(db.String(10), unique=True, nullable=False)
    unit = db.Column(db.String(20))
    low = db.Column(db.Float)
    high = db.Column(db.Float)
    low_f = db.Column(db.Float)   # female-specific, optional
    high_f = db.Column(db.Float)

    def bounds(self, sex: str | None):
        if sex == "F" and self.low_f is not None:
            return self.low_f, self.high_f
        return self.low, self.high


class ModelRecord(db.Model):
    """One row per training run, for the admin's model management page."""
    __tablename__ = "model_records"
    id = db.Column(db.Integer, primary_key=True)
    version = db.Column(db.String(40), unique=True)
    algorithm = db.Column(db.String(60))
    accuracy = db.Column(db.Float)
    macro_f1 = db.Column(db.Float)
    rows_clean = db.Column(db.Integer)
    trained_at = db.Column(db.DateTime, default=datetime.utcnow)
    trained_by = db.Column(db.Integer, db.ForeignKey("users.id"))


class AuditLog(db.Model):
    __tablename__ = "audit_log"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    action = db.Column(db.String(60))
    target = db.Column(db.String(120))
    at = db.Column(db.DateTime, default=datetime.utcnow)


# Adult reference ranges (common lab values; adjust to your lab in the admin page).
DEFAULT_RANGES = {
    "WBC": (4.0, 11.0, None, None), "LYMp": (20, 40, None, None),
    "NEUTp": (40, 70, None, None), "LYMn": (1.0, 4.0, None, None),
    "NEUTn": (2.0, 7.5, None, None), "RBC": (4.5, 5.9, 4.0, 5.2),
    "HGB": (13.0, 17.5, 12.0, 15.5), "HCT": (40, 52, 36, 46),
    "MCV": (80, 100, None, None), "MCH": (27, 33, None, None),
    "MCHC": (32, 36, None, None), "PLT": (150, 450, None, None),
    "PDW": (9, 17, None, None), "PCT": (0.10, 0.28, None, None),
}
