# Hemo Sense

موقع لتصنيف فقر الدم من تحليل صورة الدم الكاملة (CBC) باستخدام التعلّم الآلي، مع سجل التحاليل والمقارنة والرسوم البيانية والمراسلة مع الطبيب وتقرير PDF.

**الفئات الست:** Healthy · Iron deficiency anemia · Other microcytic anemia · Normocytic hypochromic anemia · Normocytic normochromic anemia · Macrocytic anemia.

## التشغيل لأول مرة

يحتاج Python 3.10 أو أحدث.

```bash
cd hemo_sense
python -m venv .venv
# Windows:  .venv\Scripts\activate
# Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt

flask --app run seed-demo      # حسابات وتحاليل تجريبية للعرض
flask --app run run            # ثم افتح http://127.0.0.1:5000
```

### حسابات العرض (بعد `seed-demo`)

| الدور | البريد | كلمة المرور |
| --- | --- | --- |
| مدير | admin@hemo.local | Admin@12345 |
| طبيبة | doctor@hemo.local | Doctor@12345 |
| مريضة (4 تحاليل تتحسّن) | patient@hemo.local | Patient@12345 |
| مريض (فقر دم كبير الكريات) | patient2@hemo.local | Patient@12345 |

كود دعوة الطبيبة التجريبية: `HEMO01`. غيّر كلمات المرور هذه قبل أي نشر حقيقي.

## تدريب النموذج

1. ضع ملف Kaggle «Anemia Types Classification» في `ml/data/anemia.csv`.
2. شغّل:

```bash
python -m ml.train
```

أو من الموقع: سجّل دخول المدير ← **النموذج** ← ارفع ملف CSV ← **رفع وتدريب**.

السكربت يحذف المكرر والقيم غير المنطقية وغير المتناسقة، ويستبعد الفئات الثلاث غير المتعلقة بفقر الدم، ثم يقارن 4 خوارزميات (Decision Tree، Random Forest، Gradient Boosting، Logistic Regression) بـ 5-fold cross-validation ويختار الأعلى في Macro-F1.

المخرجات في `ml/artifacts/`:

- `model.joblib`: النموذج الذي يستخدمه الموقع (يُحمَّل تلقائياً).
- `metrics.json`: كل الأرقام.
- `report.md`: جداول جاهزة لنسخها في الفصل الثالث والرابع.
- `confusion_matrix.png` و`class_distribution.png`: أشكال للتوثيق.

**قبل التدريب** يعمل الموقع بمصنّف احتياطي بالقواعد (MCV وMCH وMCHC وHGB ومؤشر Mentzer)، ويُكتب ذلك بوضوح في صفحة النتيجة. وهذا المصنّف هو أيضاً خط الأساس (Baseline) للمقارنة.

## النتائج الحالية (ملف after_clean.csv)

النموذج المدرَّب موجود في `ml/artifacts/` ويعمل مباشرة.

- **البيانات:** 1,212 سجلاً، ثم 703 بعد التنظيف.
- **قيم بديلة:** 747 صفاً (62%) فيها LYMp وNEUTp وLYMn وNEUTn وHCT وPCT بقيمة ثابتة مُعبّأة مكان بيانات مفقودة. أُعيد حساب HCT من MCV × RBC ÷ 10، واستُبعدت الأعمدة الستة الأخرى من النموذج.
- **النموذج:** Decision Tree على 8 قيم: WBC، RBC، HGB، HCT، MCV، MCH، MCHC، PLT.
- **الدقة:** CV Macro-F1 = 0.984، وعلى بيانات الاختبار Accuracy = 0.979 وMacro-F1 = 0.940.
- **تنبيه للمناقشة:** الشجرة تقسم عند MCV = 80 و100، وMCHC = 32، وHGB = 13. هذا يدل على أن تصنيفات البيانات وُضعت غالباً بقواعد ثابتة، فالدقة العالية تعني أن النموذج تعلّم هذه القواعد، لا أنه يشخّص أفضل من الطبيب.
- **فئات قليلة السجلات:** Other microcytic فيها 22 سجلاً، وMacrocytic فيها 16، فنتائجهما على بيانات الاختبار مبنية على 3–4 حالات فقط.

## أوامر مفيدة

```bash
flask --app run create-admin          # إنشاء حساب مدير حقيقي
flask --app run train --csv path.csv  # تدريب من سطر الأوامر
```

حذف `instance/hemo_sense.db` يعيد قاعدة البيانات من الصفر.

## استخراج القيم من التقرير

- **PDF نصي** (أغلب تقارير المختبرات): يعمل مباشرة عبر pdfplumber.
- **صور وملفات PDF ممسوحة ضوئياً**: تحتاج تثبيت برنامج [Tesseract OCR](https://github.com/tesseract-ocr/tesseract) على الجهاز، وإلا يُطلب من المستخدم إدخال القيم يدوياً.

في كل الحالات تظهر القيم المستخرجة في نموذج يراجعه المستخدم قبل الحفظ.

## هيكل المشروع

```
app/
  __init__.py        إنشاء التطبيق وتسجيل الأجزاء
  models.py          جداول قاعدة البيانات (10 جداول)
  auth/              التسجيل والدخول والملف الشخصي
  patient/           لوحة المريض، تحليل جديد، النتيجة، السجل، المقارنة، الرسوم، PDF
  doctor/            لوحة الطبيب، المرضى، مراجعة واعتماد التصنيف
  admin/             المستخدمون، توثيق الأطباء، المدى الطبيعي، النموذج، سجل الاطلاع
  messages/          المراسلة بين المريض والطبيب
  services/          التصنيف والشرح، استخراج القيم، تقرير PDF، المقارنة والتحسّن
  templates/         صفحات الموقع (عربي RTL)
  static/            Bootstrap RTL وChart.js والخطوط (تعمل بدون إنترنت)
ml/
  common.py          الخصائص الـ14، الفئات الست، قواعد التنظيف، المصنّف بالقواعد
  train.py           التنظيف والتدريب والتقييم والحفظ
  data/              ضع ملف CSV هنا
  artifacts/         النموذج والنتائج بعد التدريب
```

## النشر على الإنترنت (Render)

الملف `render.yaml` يجهّز الموقع للنشر المجاني على [Render](https://render.com) من هذا المستودع:
**New → Blueprint** ← اختر المستودع ← **Deploy Blueprint**.

- `SECRET_KEY` و`DEMO_PASSWORD` يولّدهما Render تلقائياً، والموقع يرفض العمل على Render بدونهما.
- حسابات العرض الأربعة تُنشأ تلقائياً، لكن بكلمة المرور `DEMO_PASSWORD` لا بالكلمات المكتوبة أعلاه (لأن هذا الملف عام). تجدها في Render: الخدمة ← **Environment** ← أيقونة العين بجانب `DEMO_PASSWORD`.
- الخطة المجانية: قاعدة البيانات تعود لبيانات العرض بعد كل نشر أو إعادة تشغيل، والموقع ينام بعد 15 دقيقة بلا زيارات فتأخذ أول زيارة بعدها قرابة دقيقة.

## ملاحظات أمان

- اضبط متغير البيئة `SECRET_KEY` بقيمة عشوائية عند النشر.
- لاستخدام MySQL بدل SQLite: `DATABASE_URL=mysql+pymysql://user:pass@host/db` (مع `pip install pymysql`).
- الملفات المرفوعة تُحفظ في `instance/uploads` ولا تُعرض إلا لصاحبها وطبيبه.

> النظام أداة مساعدة ولا يُعد تشخيصاً طبياً.
