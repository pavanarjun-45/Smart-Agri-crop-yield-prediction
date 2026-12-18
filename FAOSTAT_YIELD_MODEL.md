# FAOSTAT historical yield model

SmartAgri keeps the supplied six-input Decision Tree model unchanged for its
1990–2013 training range. The separate FAOSTAT model adds a country-level
historical estimate for supported years and country/crop combinations.

## Data source and coverage

- Source: [FAOSTAT Crops and Livestock Products](https://www.fao.org/faostat/en/#data/QCL)
  normalized bulk archive:
  [download archive](https://bulks-faostat.fao.org/production/Production_Crops_Livestock_E_All_Data_(Normalized).zip).
- The generated dataset includes only `Yield` records with FAOSTAT flag `A`
  (official figure), unit `kg/ha`, positive numeric values, and years from 1990.
  Estimated, imputed, missing, and other-flagged records are excluded.
- The source archive used to build the checked-in model had SHA-256
  `c5835418c18f9322e7decbd6800f93a216eaae3cdfa31acb08f0518c0c6d6853`.
- The derived dataset contains 15,491 records, 101 reporting areas, 10 crops,
  and years 1990–2024. The year 2024 is the latest year present in this source
  snapshot; later years are intentionally rejected by the form and route.
- 2024 coverage is incomplete: 340 records span 71 of the 101 areas. A
  country/crop pair is selectable only when that pair has official source
  records. Selecting a supported pair does not mean every year is an observed
  record.
- Source yields are converted from kg/ha to the app's hg/ha target by
  multiplying by 10. The output is a model estimate, not the source's observed
  yield for the requested year.

The UI identifies the source, distinguishes this estimate from an observation,
and does not imply farm- or district-level precision.

## Model and validation

The Random Forest uses only year, reporting area, and crop. It was selected
against Linear Regression and Decision Tree models using a time-ordered
holdout: train on 1990–2018 and evaluate on 2019–2024 (2,549 test records).

| Model | MAE (hg/ha) | RMSE (hg/ha) | R² |
|---|---:|---:|---:|
| Linear Regression | 33,175.29 | 48,656.96 | 0.7648 |
| Decision Tree | 13,570.40 | 25,698.17 | 0.9344 |
| Random Forest | 11,948.16 | 22,598.84 | 0.9493 |

These are global, historical, time-split metrics and are not guarantees for
future years, individual farms, or Karnataka districts. No calibrated
prediction interval is available. See
[`analysis/faostat_yield/validation_report.json`](analysis/faostat_yield/validation_report.json)
for the machine-readable report.

The dashboard also reports a separate five-fold geographic validation, with
entire reporting areas held out in each fold:

| Model | MAE (hg/ha) | RMSE (hg/ha) | R² |
|---|---:|---:|---:|
| Random Forest | 36,970.3 ± 8,505.8 | 62,416.5 ± 16,467.5 | 0.510 ± 0.098 |

This global area-held-out result is not evidence of Karnataka district
accuracy. The dashboard's actual-versus-predicted plot is generated from
held-out predictions and is stored at
[`static/img/model_performance/faostat_geographic.png`](static/img/model_performance/faostat_geographic.png).

## Application behavior

- `POST /faostat-predict` accepts a whole year within the model's actual
  1990–2024 range and only supported reporting-area/crop combinations.
- FAOSTAT estimates are saved in their own SQLite history table. They are
  labelled separately from the original model and do not display fabricated
  rainfall, pesticide, or temperature values.
- `/health` reports the loaded model and its actual supported year range.
- The original `/predict` endpoint and saved model artifacts remain unchanged.

## Rebuild

Use the project's Python 3.12.14 environment with scikit-learn 1.5.1. Download
the official archive from the source link above, then run from the project
directory:

```powershell
python -m smartagri.faostat_yield --source-zip "C:\path\to\Production_Crops_Livestock_E_All_Data_(Normalized).zip"
```

The command recreates the derived dataset, model, and validation report. The
application checks the scikit-learn version before loading model artifacts.
The FAOSTAT model is saved as a compressed joblib file to keep the deployable
artifact below GitHub's per-file size limit; the loader also accepts the prior
uncompressed pickle format.

## Attribution and redistribution

Attribute the source to FAOSTAT and preserve source provenance when using the
derived data. The FAOSTAT interface and catalog metadata surfaced different
license labels during this work (CC BY 4.0 and CC BY-NC-SA 4.0, respectively).
Confirm the applicable terms with FAO before redistributing the archive or
derived data/model. Do not treat this note as a legal determination.
