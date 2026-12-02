# Crop Yield Model Validation

## Summary

The supplied Decision Tree remains the deployed model. The results below are a reproducible baseline comparison, not a model replacement or a claim of Karnataka accuracy. The shipped pickle files were not changed.

The Decision Tree scores very highly when rows from known areas are split randomly, but performs substantially worse when all records from test areas are held out. On that stricter split, the linear baselines performed better than the Decision Tree, though none have been validated on Karnataka district data.

## Dataset and method

- Source: `notebook and dataset/yield_df.csv`
- 28,242 rows, 101 country/region categories, 10 crop categories, 1990–2013
- Features: year, average annual rainfall, pesticide use, average temperature, area, and crop
- Target: `hg/ha_yield`
- Five-fold shuffled `KFold` estimates performance when the same areas can occur in training and validation.
- Five-fold `GroupKFold`, grouped by `Area`, measures transfer to areas absent from each fold's training data.
- Each fold fits scaling and one-hot encoding inside a scikit-learn `Pipeline`, avoiding preprocessing leakage.
- The encoder uses `handle_unknown="ignore"` and retains all categories. An unseen area therefore has an all-zero area encoding; this is a diagnostic fallback, not a learned regional effect.
- The Decision Tree uses `random_state=42`; Lasso uses `max_iter=10000` to converge. No hyperparameter search was performed.
- Values are means and sample standard deviations across folds. MAE and RMSE are in `hg/ha`.

Run the evaluation again from the project directory with the pinned environment:

```powershell
python -m smartagri.model_evaluation
```

Use `--dataset` to provide another CSV with the required columns or `--folds` to change the number of folds.

## Results

### Shuffled five-fold validation

| Model | MAE (hg/ha) | RMSE (hg/ha) | R² |
|---|---:|---:|---:|
| Linear Regression | 29,406.1 ± 396.4 | 42,112.3 ± 786.4 | 0.7542 ± 0.0077 |
| Lasso | 29,386.1 ± 396.1 | 42,112.0 ± 785.9 | 0.7542 ± 0.0077 |
| Ridge | 29,364.4 ± 394.7 | 42,112.3 ± 785.7 | 0.7542 ± 0.0076 |
| Decision Tree | 3,656.2 ± 198.5 | 11,878.1 ± 764.4 | 0.9804 ± 0.0027 |

### Five-fold validation grouped by area

| Model | MAE (hg/ha) | RMSE (hg/ha) | R² |
|---|---:|---:|---:|
| Linear Regression | 36,265.6 ± 6,926.4 | 56,172.6 ± 10,787.5 | 0.5482 ± 0.0421 |
| Lasso | 35,738.5 ± 8,379.5 | 56,295.0 ± 12,265.2 | 0.5492 ± 0.0529 |
| Ridge | 35,944.3 ± 6,887.8 | 55,950.1 ± 10,784.4 | 0.5519 ± 0.0418 |
| Decision Tree | 38,126.8 ± 6,743.6 | 64,292.4 ± 11,551.0 | 0.4008 ± 0.1130 |

## Interpretation and limits

- The Decision Tree's shuffled-fold score is not a reliable estimate for new locations. Its area-held-out mean R² is about 0.401, with substantial fold-to-fold variation.
- Ridge had the strongest mean R² among these area-held-out baselines (about 0.552), but that result alone is not sufficient to replace the shipped model.
- Grouped folds use areas already present somewhere in the CSV, not an external dataset. The dataset has no district-level Karnataka fields or soil measurements; Karnataka-specific forecasts remain unvalidated.
- The current web app accepts only categories known to the saved preprocessor. This evaluation's area-held-out pipeline deliberately handles unknown categories for diagnosis; its scores are not a direct benchmark of an input the current form accepts.
- No final test set or independent field observations were available. Do not use these results as guaranteed yield accuracy.

The next evidence needed is a representative, independently collected Karnataka dataset with district/season context and consistent yield units. Keep the existing model until it can be compared on such data with a held-out final evaluation.

## Dashboard model-performance report

The yield page also presents validation for each active model separately. The
original climate model uses the original 1990–2013 CSV, while the FAOSTAT model
uses only its own official-yield dataset through 2024. The dashboard report is
generated from held-out predictions with
`python -m smartagri.model_performance`; the checked-in
[`analysis/model_performance/validation_report.json`](analysis/model_performance/validation_report.json)
contains the full metrics, dataset row counts, date ranges, and chart paths.

| Model and dataset | Validation | MAE (hg/ha) | RMSE (hg/ha) | R² |
|---|---|---:|---:|---:|
| Original Decision Tree, 1990–2013 | Five-fold area-held-out | 38,126.8 ± 6,743.6 | 64,292.4 ± 11,551.0 | 0.401 ± 0.113 |
| Original Decision Tree, 1990–2013 | Train 1990–2009; test 2010–2013 | 11,742.3 | 24,049.8 | 0.937 |
| FAOSTAT Random Forest, 1990–2024 | Five-fold area-held-out | 36,970.3 ± 8,505.8 | 62,416.5 ± 16,467.5 | 0.510 ± 0.098 |
| FAOSTAT Random Forest, 1990–2024 | Train 1990–2018; test 2019–2024 | 11,948.2 | 22,598.8 | 0.949 |

Charts show observed versus predicted yields from the corresponding held-out
records; they are not training-set fit plots. Geographic validation holds out
entire reporting areas, but cannot establish performance in Karnataka because
the source data has no Karnataka district-level observations. The date ranges
and scores for the two sources must not be combined.

## Area- and crop-level diagnostics

The dashboard report now also contains `per_area_metrics` and
`per_crop_metrics` for the out-of-fold predictions from the area-held-out
validation. These are diagnostic breakdowns of the same held-out records, not
additional independent validation sets. The report adds evaluation-only
candidate comparisons: Ridge for the original climate data, and Linear
Regression and Decision Tree for FAOSTAT. No saved model or preprocessor is
changed.

| Dataset and candidate | Area-held-out MAE (hg/ha) | Area-held-out RMSE (hg/ha) | Area-held-out R² | Time-held-out MAE (hg/ha) | Time-held-out RMSE (hg/ha) | Time-held-out R² |
|---|---:|---:|---:|---:|---:|---:|
| Original Decision Tree | 38,126.8 ± 6,743.6 | 64,292.4 ± 11,551.0 | 0.401 ± 0.113 | 11,742.3 | 24,049.8 | 0.937 |
| Original Ridge | 35,944.3 ± 6,887.8 | 55,950.1 ± 10,784.4 | 0.552 ± 0.042 | 33,420.6 | 50,103.6 | 0.725 |
| FAOSTAT Random Forest | 36,970.3 ± 8,505.8 | 62,416.5 ± 16,467.5 | 0.510 ± 0.098 | 11,948.2 | 22,598.8 | 0.949 |
| FAOSTAT Decision Tree | 37,659.1 ± 8,770.5 | 63,176.7 ± 16,473.8 | 0.498 ± 0.098 | 13,570.4 | 25,698.2 | 0.934 |
| FAOSTAT Linear Regression | 37,358.6 ± 5,398.0 | 57,012.0 ± 10,987.8 | 0.576 ± 0.103 | 33,175.3 | 48,657.0 | 0.765 |

Area-held-out MAE, RMSE and R² entries are the mean and sample standard
deviation across five folds; time-held-out entries are from one chronological
holdout. On the original data, Ridge improves the area-held-out averages but
is materially worse on the later-year holdout. For FAOSTAT, Linear Regression
has the highest mean geographic R² and lowest geographic RMSE among these
candidates, while the existing Random Forest performs best on the later-year
holdout. These trade-offs do not establish that either alternative is a better
production model.

The crop breakdowns show substantial unevenness under area holdout:

| Crop | Original Decision Tree R² (records) | FAOSTAT Random Forest R² (records) |
|---|---:|---:|
| Cassava | -0.518 (2,045) | -0.045 (926) |
| Maize | -0.089 (4,121) | -0.484 (2,695) |
| Plantains and others | 0.092 (556) | -0.259 (396) |
| Potatoes | -0.330 (4,276) | -0.286 (2,535) |
| Rice, paddy | -0.218 (3,388) | -0.108 (1,929) |
| Sorghum | -0.995 (3,039) | -0.377 (1,725) |
| Soybeans | -0.391 (3,223) | -0.154 (1,535) |
| Sweet potatoes | -1.217 (2,890) | -0.334 (1,043) |
| Wheat | -0.054 (3,857) | -0.368 (2,355) |
| Yams | -0.383 (847) | -0.251 (352) |

These are R² values computed across each crop's pooled out-of-fold
predictions; negative values mean the model's squared error exceeds a
constant-mean baseline for that crop. Per-area R² can also be unstable for
areas with few records. Area-level R² is negative for 25 of 101 original
reporting areas and 17 of 101 FAOSTAT areas. A region's score must not be read
as a district-level or Karnataka validation result.

Reproduce the expanded report and its dashboard charts with:

```powershell
python -m smartagri.model_performance
```

The report keeps the existing top-level `original` and `faostat` objects and
their geographic/time validation fields, adding diagnostics and
`algorithm_comparison` objects. The comparison results are offline diagnostics
only; the application continues to use its existing fitted model artifacts.

## Dataset exploratory analysis

The standalone Python EDA profiles the preserved CSV, checks missing/non-finite values and duplicate rows, summarizes numeric columns and crop/area/year yields, and exports charts. It does not modify the source dataset.

Run it from the project directory with the pinned environment:

```powershell
python -m smartagri.dataset_eda
```

By default, the source is `notebook and dataset/yield_df.csv` and generated files are written to `analysis/dataset_eda/`. Use `--dataset` and `--output-dir` to select another CSV or output directory. The CSV tables and `dataset_summary.json` provide machine-readable results; PNG files visualize yield distribution, records and mean yield by crop, area coverage, yearly yield, and numeric correlations.
