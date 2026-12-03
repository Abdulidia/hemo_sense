"""Command-line helpers:  flask --app run create-admin | seed-demo | train"""
import os
from datetime import date

import click

from .models import DoctorProfile, PatientDoctor, PatientProfile, User, db


def register_cli(app):
    @app.cli.command("create-admin")
    @click.option("--email", prompt=True)
    @click.option("--name", default="مدير النظام")
    @click.password_option()
    def create_admin(email, name, password):
        """Create an administrator account."""
        if User.query.filter_by(email=email.lower()).first():
            raise click.ClickException("This email already exists.")
        u = User(name=name, email=email.lower(), role="admin")
        u.set_password(password)
        db.session.add(u)
        db.session.commit()
        click.echo(f"Admin created: {email}")

    @app.cli.command("train")
    @click.option("--csv", default=None, help="Path to the Kaggle CSV (default ml/data/anemia.csv)")
    def train_cmd(csv):
        """Train the classifier and save it to ml/artifacts/."""
        from pathlib import Path
        from ml.common import DATA_DIR
        from ml.train import train
        train(Path(csv) if csv else DATA_DIR / "anemia.csv")

    @app.cli.command("seed-demo")
    def seed_demo():
        """Create demo accounts and sample tests for the presentation."""
        from .services.analysis import create_test
        if User.query.filter_by(email="patient@hemo.local").first():
            click.echo("Demo data already exists.")
            return

        # Online, the README passwords are public, so one private password replaces them.
        demo_pw = os.environ.get("DEMO_PASSWORD")
        if os.environ.get("RENDER") and not demo_pw:
            raise click.ClickException("Set DEMO_PASSWORD before seeding an online server.")

        def mk(name, email, role, pw):
            u = User(name=name, email=email, role=role)
            u.set_password(demo_pw or pw)
            db.session.add(u)
            return u

        mk("مدير النظام", "admin@hemo.local", "admin", "Admin@12345")
        doc = mk("د. سارة العتيبي", "doctor@hemo.local", "doctor", "Doctor@12345")
        doc.doctor = DoctorProfile(specialty="أمراض الدم", license_no="SCFHS-12345",
                                   is_verified=True, invite_code="HEMO01")
        p1 = mk("نورة أحمد", "patient@hemo.local", "patient", "Patient@12345")
        p1.patient = PatientProfile(gender="F", birth_date=date(1998, 4, 12))
        p2 = mk("خالد محمد", "patient2@hemo.local", "patient", "Patient@12345")
        p2.patient = PatientProfile(gender="M", birth_date=date(1975, 9, 3))
        db.session.commit()
        db.session.add_all([PatientDoctor(patient_id=p1.id, doctor_id=doc.id),
                            PatientDoctor(patient_id=p2.id, doctor_id=doc.id)])
        db.session.commit()

        keys = ["WBC", "LYMp", "NEUTp", "LYMn", "NEUTn", "RBC", "HGB", "HCT",
                "MCV", "MCH", "MCHC", "PLT", "PDW", "PCT"]
        series = [  # an iron-deficiency patient improving on treatment
            (date(2026, 6, 10), [7.2, 30.7, 60.7, 2.2, 4.4, 3.97, 9.0, 30.5, 77.0, 22.6, 29.5, 148, 14.3, 0.14]),
            (date(2026, 8, 12), [6.8, 32.0, 58.0, 2.2, 3.9, 4.20, 10.4, 34.2, 81.4, 24.8, 30.4, 210, 13.0, 0.20]),
            (date(2026, 10, 15), [6.5, 33.0, 57.0, 2.1, 3.7, 4.45, 11.6, 36.8, 82.7, 26.1, 31.5, 240, 12.4, 0.22]),
            (date(2026, 11, 28), [6.3, 34.0, 56.0, 2.1, 3.5, 4.60, 12.6, 39.0, 84.8, 27.4, 32.3, 230, 12.0, 0.21]),
        ]
        for d, v in series:
            create_test(p1, dict(zip(keys, v)), d, "مختبر البرج", "manual", None, p1)
        create_test(p2, dict(zip(keys, [5.4, 35.0, 55.0, 1.9, 3.0, 3.20, 10.9, 34.6, 108.1, 34.1, 31.5,
                                         165, 13.5, 0.17])), date(2026, 11, 20), "مختبر الشفاء", "manual", None, p2)
        click.echo("Demo data created. See README for the demo logins.")
