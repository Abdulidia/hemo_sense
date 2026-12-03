# Hemo Sense — context for Claude Code

Graduation project: a Flask web app that classifies anemia from a CBC (complete blood count) test
with a supervised ML model, and lets patients track their tests over time and talk to their doctor.
The student writes in Arabic; reply in Arabic unless asked otherwise. The UI is Arabic (RTL) by
default with an English (LTR) switch; code, identifiers and comments are English.

## Commands

```bash
pip install -r requirements.txt
flask --app run seed-demo        # demo users + sample tests (see README for logins)
flask --app run run              # http://127.0.0.1:5000
python -m ml.train               # retrain from ml/data/anemia.csv -> ml/artifacts/
pytest -q                        # 5 end-to-end tests, all roles
```

Delete `instance/hemo_sense.db` to reset the database. There are no migrations: schema changes
need a DB reset (or add Flask-Migrate if the schema must evolve with real data).

## Architecture

- `run.py` → `app.create_app()` (factory in `app/__init__.py`): SQLAlchemy, Flask-Login, CSRF,
  5 blueprints, Jinja globals `class_ar`, `CLASS_INFO`, `CLASSES`, `REQUIRED`.
- `app/models.py` — 10 tables: users, patients, doctors, patient_doctor, cbc_tests,
  classifications, doctor_reviews, messages, reference_ranges, model_records, audit_log.
  `CBCTest.final_label` = the doctor's approved label if any, else the model's.
- Blueprints: `auth` (register/login/profile), `patient` (dashboard, new test, upload+extract,
  result, history, compare, charts, PDF, link doctor by invite code), `doctor` (dashboard,
  patients, record, review), `messages` (threads + JSON polling every 8 s), `admin` (users,
  doctor verification, reference ranges, model training from the UI, audit log).
- `app/services/`: `classifier.py` (loads `ml/artifacts/model.joblib`, reloads on change, falls back
  to rules), `analysis.py` (save+classify, value status vs ranges, compare, progress trend,
  permissions `can_view_patient`), `extraction.py` (pdfplumber / Tesseract → regex), `report.py`
  (ReportLab PDF, Arabic via arabic-reshaper + python-bidi, font DejaVuSans in `static/fonts`).
- `ml/common.py` is the single source of truth: 14 FEATURES, REQUIRED (8), OPTIONAL (6),
  6 CLASSES, Arabic labels, plausibility limits, `consistency_issues`, `rule_based`.
- `ml/train.py`: load (auto-detects `,`/`;`) → detect placeholder values → rebuild HCT →
  drop features missing >30% → dedupe → keep 6 classes → plausibility + index consistency
  → stratified 80/20 → 5-fold CV over 4 models (class_weight balanced) → pick best macro-F1
  → refit on all clean data → save model bundle, metrics.json, report.md, figures, tree_rules.txt.
- Front-end is offline: Bootstrap 5.3 RTL, Bootstrap Icons, Chart.js 4, IBM Plex Sans Arabic in
  `app/static/vendor` and `app/static/fonts`. No CDN.

## Key decisions and findings (do not undo without discussing)

1. **Six classes** = Healthy + Iron deficiency, Other microcytic, Normocytic hypochromic,
   Normocytic normochromic, Macrocytic. Thrombocytopenia, Leukemia and Leukemia with
   thrombocytopenia are excluded (not anemia types).
2. **Dataset** = `ml/data/anemia.csv` (the student's `after_clean.csv`, Kaggle "Anemia Types
   Classification" derivative, `;`-separated, 1,212 rows). In 747 rows (62%) LYMp, NEUTp, LYMn,
   NEUTn, HCT, PCT hold one constant mean-imputed value; PDW in 393 rows. `train.py` turns these
   into NaN, rebuilds HCT = MCV × RBC / 10, and drops the other six from the model.
3. **Model** = Decision Tree on 8 features (WBC, RBC, HGB, HCT, MCV, MCH, MCHC, PLT).
   703 clean rows. CV macro-F1 0.984; test accuracy 0.979, macro-F1 0.940. Rule baseline
   (ml/common.rule_based) macro-F1 0.671.
4. **Caveat for the thesis**: the tree splits on MCV 80/100, MCHC 32, HGB 13 — the labels were
   most likely produced by threshold rules, so the high score means the model recovered those
   rules. Minority classes are tiny (Other microcytic 22, Macrocytic 16 → 3–4 test cases).
5. The dataset has no sex column and treats HGB < 13 as anemic for everyone; WHO uses 12 for
   women. The result page shows a note for women with 12 ≤ HGB < 13. Reference ranges in the UI
   are sex-specific and editable by the admin.
6. The 6 non-model fields are optional in the input form; the DB columns are nullable.
7. Explanations: for a Decision Tree, the exact decision path; plus a perturbation-based
   "which values pushed this class" list; plus the textbook rule reading for comparison.
8. Without `model.joblib` the app still works with the rule-based classifier and says so.

## Conventions

- Keep Arabic UI strings in templates; numbers and units go inside `class="num"` / `class="ltr"`
  spans so bidi does not reorder them.
- Language switch (`/lang/ar|en`, stored in the session): wrap every UI string in `_('…')`
  (Jinja global and `app/i18n.py`) and add its English to `app/translations.py`, keyed by the exact
  Arabic text. Use `{name}` fields for values; `{}` keys translate text already built in Arabic
  (flash f-strings, rule reasons stored in the DB). A missing entry falls back to Arabic.
  `base.html` loads `bootstrap.rtl.min.css` or `bootstrap.min.css` and sets `dir` from `lang`;
  use logical classes (`ms-*`/`me-*`, `text-start`) and `back_icon` instead of left/right.
- Every patient-data route must check access with `can_view_patient` or `role_required`.
  Admins must not see medical data. Doctor views are written to `audit_log`.
- Forms post with `csrf_token`. Uploads are stored in `instance/uploads` with random names and
  served only through `patient.original_file`.
- Medical disclaimer ("أداة مساعدة وليست تشخيصاً") must stay on results and PDFs.

## Demo logins (local only; from `flask seed-demo`)

admin@hemo.local / Admin@12345 · doctor@hemo.local / Doctor@12345 (invite code HEMO01) ·
patient@hemo.local / Patient@12345 · patient2@hemo.local / Patient@12345

## Open work

See `docs/NEXT_STEPS.md` (Arabic). Main items: update the thesis document to match the app
(class diagram, use cases UC-10..14, FR-06..12, dataset section, chapters 3–4), optional
deployment, `datetime.utcnow()` deprecation cleanup, optional Flask-Migrate.
