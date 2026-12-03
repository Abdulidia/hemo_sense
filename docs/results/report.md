# Hemo Sense — Model training report

Trained: 2026-12-03T13:21:45  ·  Selected model: **Decision Tree**

## Placeholder (imputed) values found

| Feature | Repeated value | Rows | Share |
| --- | --- | --- | --- |
| LYMp | 25.845 | 747 | 61.6% |
| NEUTp | 77.511 | 747 | 61.6% |
| LYMn | 1.88076 | 747 | 61.6% |
| NEUTn | 5.14094 | 747 | 61.6% |
| HCT | 46.1526 | 747 | 61.6% |
| PDW | 14.31251157 | 393 | 32.4% |
| PCT | 0.26028 | 747 | 61.6% |

HCT rebuilt from MCV × RBC ÷ 10 in 747 rows.
Features used by the model (8): WBC, RBC, HGB, HCT, MCV, MCH, MCHC, PLT.
Left out (missing in over 30% of rows): LYMp, NEUTp, LYMn, NEUTn, PDW, PCT.

## Data cleaning

| Step | Rows removed |
| --- | --- |
| Missing values | 0 |
| Duplicate rows | 324 |
| Classes outside the six (Thrombocytopenia, Leukemia, ...) | 123 |
| Implausible values | 4 |
| Inconsistent indices (MCHC / MCH / MCV) | 58 |

Rows: 1212 raw → 703 clean.

| Class | Records (clean) |
| --- | --- |
| Healthy | 133 |
| Iron deficiency anemia | 174 |
| Other microcytic anemia | 22 |
| Normocytic hypochromic anemia | 242 |
| Normocytic normochromic anemia | 116 |
| Macrocytic anemia | 16 |

## Model comparison (5-fold CV on training set)

| Algorithm | CV macro-F1 (mean ± sd) |
| --- | --- |
| Decision Tree | 0.984 ± 0.020 |
| Random Forest | 0.966 ± 0.028 |
| Gradient Boosting | 0.916 ± 0.044 |
| Logistic Regression | 0.828 ± 0.059 |

## Test-set results (selected model)

Accuracy: **0.979**  ·  Macro-F1: **0.940**

| Class | Precision | Recall | F1 | Support |
| --- | --- | --- | --- | --- |
| Healthy | 0.93 | 0.96 | 0.95 | 27 |
| Iron deficiency anemia | 1.00 | 1.00 | 1.00 | 35 |
| Other microcytic anemia | 1.00 | 0.75 | 0.86 | 4 |
| Normocytic hypochromic anemia | 1.00 | 1.00 | 1.00 | 49 |
| Normocytic normochromic anemia | 1.00 | 0.96 | 0.98 | 23 |
| Macrocytic anemia | 0.75 | 1.00 | 0.86 | 3 |

## Most important features (permutation importance)

| Feature | Importance |
| --- | --- |
| MCV | 0.479 |
| MCHC | 0.298 |
| HGB | 0.233 |
| RBC | 0.096 |
| MCH | 0.091 |
| HCT | 0.022 |
| WBC | 0.000 |
| PLT | 0.000 |
