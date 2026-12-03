"""End-to-end tests for every role. Run:  pytest -q"""
import re

import pytest

from app import create_app
from app.models import db

VALS = dict(WBC=6.1, RBC=4.7, HGB=12.9, HCT=39.5, MCV=84, MCH=27.4, MCHC=32.7, PLT=250)


@pytest.fixture()
def client(tmp_path):
    app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False,
                      "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 't.db'}",
                      "UPLOAD_DIR": str(tmp_path / "uploads")})
    with app.app_context():
        db.create_all()
    runner = app.test_cli_runner()
    assert "Demo data created" in runner.invoke(args=["seed-demo"]).output
    with app.test_client() as c:
        yield c


def login(c, email, pw):
    return c.post("/auth/login", data={"email": email, "password": pw}, follow_redirects=True)


def test_public_pages(client):
    for url in ["/", "/about", "/auth/login", "/auth/register"]:
        assert client.get(url).status_code == 200


def test_patient_flow(client):
    login(client, "patient@hemo.local", "Patient@12345")
    for url in ["/patient/", "/patient/tests/new", "/patient/history", "/patient/compare",
                "/patient/charts", "/patient/doctor", "/auth/profile"]:
        assert client.get(url).status_code == 200, url
    r = client.post("/patient/tests/new", data={**VALS, "test_date": "2026-12-01"}, follow_redirects=True)
    assert "تم حفظ التحليل" in r.text
    tid = re.search(r"/patient/tests/(\d+)/report.pdf", r.text).group(1)
    pdf = client.get(f"/patient/tests/{tid}/report.pdf")
    assert pdf.data[:4] == b"%PDF"
    # invalid value is rejected
    r = client.post("/patient/tests/new", data={**VALS, "HGB": "abc", "test_date": "2026-12-01"})
    assert "أدخل رقماً" in r.text
    # patient cannot reach other roles' pages
    assert client.get("/doctor/").status_code == 403
    assert client.get("/admin/").status_code == 403


def test_messages_and_review(client):
    login(client, "patient@hemo.local", "Patient@12345")
    r = client.get("/messages/", follow_redirects=True)
    doc_id = re.search(r"/messages/(\d+)/poll", r.text).group(1)
    client.post(f"/messages/{doc_id}", data={"body": "مرحباً"})
    assert client.get(f"/messages/{doc_id}/poll?after=0").json[-1]["body"] == "مرحباً"
    client.post("/auth/logout")

    login(client, "doctor@hemo.local", "Doctor@12345")
    r = client.post("/doctor/tests/1/review", data={"final_label": "Iron deficiency anemia",
                                                    "note": "مكمل حديد"}, follow_redirects=True)
    assert "تم حفظ المراجعة" in r.text
    assert client.get("/doctor/patients").status_code == 200


def test_admin_pages(client):
    login(client, "admin@hemo.local", "Admin@12345")
    for url in ["/admin/", "/admin/users", "/admin/ranges", "/admin/model", "/admin/audit"]:
        assert client.get(url).status_code == 200, url
    # admin must not see patient medical data
    assert client.get("/patient/tests/1").status_code == 403


def test_extraction_parses_common_lines():
    from app.services.extraction import parse_text
    v = parse_text("Hemoglobin 9.0 g/dL 12-15.5\nWBC 7.2 x10^3/uL\nMCV 77.0 fL\nMCHC 29.5\nMCH 22.6 pg")
    assert v == {"HGB": 9.0, "WBC": 7.2, "MCV": 77.0, "MCHC": 29.5, "MCH": 22.6}
