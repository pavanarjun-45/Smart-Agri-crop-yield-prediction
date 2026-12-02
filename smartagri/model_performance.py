import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder
from sklearn.compose import ColumnTransformer
from sklearn.tree import DecisionTreeRegressor

from .faostat_yield import (
    FEATURE_COLUMNS as FAOSTAT_FEATURE_COLUMNS,
    HOLDOUT_YEARS,
    TARGET_COLUMN as FAOSTAT_TARGET_COLUMN,
    evaluate_faostat_model,
    _validate_model_dataset,
)
from .model_evaluation import (
    FEATURE_COLUMNS as ORIGINAL_FEATURE_COLUMNS,
    TARGET_COLUMN as ORIGINAL_TARGET_COLUMN,
    build_pipeline,
    validate_dataset,
)


ORIGINAL_TEST_START_YEAR = 2010
FOLDS = 5


def _scores(
    actual: np.ndarray,
    predicted: np.ndarray,
) -> dict[str, float | None]:
    r2 = (
        None
        if len(actual) < 2 or np.ptp(actual) == 0
        else float(r2_score(actual, predicted))
    )
    return {
        "mae_hg_ha": float(mean_absolute_error(actual, predicted)),
        "rmse_hg_ha": float(mean_squared_error(actual, predicted) ** 0.5),
        "r2": r2,
    }


def _fold_summary(
    scores: list[dict[str, float | None]],
) -> dict[str, dict[str, float | None]]:
    summary = {}
    for metric in ("mae_hg_ha", "rmse_hg_ha", "r2"):
        values = [
            score[metric]
            for score in scores
            if score[metric] is not None
        ]
        summary[metric] = {
            "mean": float(np.mean(values)) if values else None,
            "std": (
                float(np.std(values, ddof=1))
                if len(values) > 1
                else (0.0 if values else None)
            ),
        }
    return summary


def _grouped_metrics(
    group_values: pd.Series,
    observed: np.ndarray,
    predicted: np.ndarray,
) -> dict[str, dict[str, float | int | None]]:
    labels = group_values.astype(str).to_numpy()
    if len(labels) != len(observed) or len(observed) != len(predicted):
        raise ValueError("Group labels and predictions must have equal lengths.")

    metrics_by_group = {}
    for label in sorted(np.unique(labels)):
        mask = labels == label
        metrics_by_group[label] = {
            "record_count": int(mask.sum()),
            **_scores(observed[mask], predicted[mask]),
        }
    return metrics_by_group


def _save_parity_chart(
    actual: np.ndarray,
    predicted: np.ndarray,
    title: str,
    output_path: Path,
) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure, axis = plt.subplots(figsize=(7, 6))
    axis.scatter(actual, predicted, alpha=0.28, s=12, edgecolors="none")
    limits = (
        float(min(np.min(actual), np.min(predicted))),
        float(max(np.max(actual), np.max(predicted))),
    )
    axis.plot(limits, limits, color="#b34235", linestyle="--", linewidth=1.5)
    axis.set_xlim(limits)
    axis.set_ylim(limits)
    axis.set_xlabel("Observed yield (hg/ha)")
    axis.set_ylabel("Predicted yield (hg/ha)")
    axis.set_title(title)
    axis.grid(alpha=0.2)
    figure.tight_layout()
    figure.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close(figure)


def _geographic_predictions(
    features: pd.DataFrame,
    target: pd.Series,
    groups: pd.Series,
    build_model,
) -> tuple[np.ndarray, np.ndarray, list[dict[str, float | None]]]:
    splitter = GroupKFold(n_splits=FOLDS)
    observed = target.to_numpy(dtype=float)
    predicted = np.empty_like(observed)
    fold_scores = []
    for training_indices, testing_indices in splitter.split(
        features,
        target,
        groups,
    ):
        model = build_model()
        model.fit(
            features.iloc[training_indices],
            target.iloc[training_indices],
        )
        fold_prediction = model.predict(features.iloc[testing_indices])
        predicted[testing_indices] = fold_prediction
        fold_scores.append(
            _scores(observed[testing_indices], fold_prediction)
        )
    return observed, predicted, fold_scores


def _geographic_summary(
    features: pd.DataFrame,
    groups: pd.Series,
    observed: np.ndarray,
    predicted: np.ndarray,
    fold_scores: list[dict[str, float | None]],
) -> dict[str, object]:
    return {
        "method": f"{FOLDS}-fold area-held-out cross-validation",
        "area_count": int(groups.nunique()),
        "record_count": int(len(observed)),
        "fold_metrics": _fold_summary(fold_scores),
        "pooled_metrics": _scores(observed, predicted),
        "per_area_metrics": _grouped_metrics(
            groups,
            observed,
            predicted,
        ),
        "per_crop_metrics": _grouped_metrics(
            features["Item"],
            observed,
            predicted,
        ),
    }


def _geographic_metrics(
    features: pd.DataFrame,
    target: pd.Series,
    groups: pd.Series,
    build_model,
) -> dict[str, object]:
    observed, predicted, fold_scores = _geographic_predictions(
        features,
        target,
        groups,
        build_model,
    )
    return _geographic_summary(
        features,
        groups,
        observed,
        predicted,
        fold_scores,
    )


def _geographic_validation(
    features: pd.DataFrame,
    target: pd.Series,
    groups: pd.Series,
    build_model,
    chart_title: str,
    chart_path: Path,
) -> dict[str, object]:
    observed, predicted, fold_scores = _geographic_predictions(
        features,
        target,
        groups,
        build_model,
    )
    _save_parity_chart(observed, predicted, chart_title, chart_path)
    result = _geographic_summary(
        features,
        groups,
        observed,
        predicted,
        fold_scores,
    )
    result["chart"] = f"img/model_performance/{chart_path.name}"
    return result


def _time_predictions(
    frame: pd.DataFrame,
    year_column: str,
    feature_columns: tuple[str, ...],
    target_column: str,
    test_start_year: int,
    build_model,
):
    training = frame.loc[frame[year_column] < test_start_year]
    testing = frame.loc[frame[year_column] >= test_start_year]
    if training.empty or testing.empty:
        raise ValueError("The time-based validation split is empty.")

    model = build_model()
    model.fit(training.loc[:, feature_columns], training[target_column])
    observed = testing[target_column].to_numpy(dtype=float)
    predicted = model.predict(testing.loc[:, feature_columns])
    return training, testing, observed, predicted


def _time_summary(
    training: pd.DataFrame,
    testing: pd.DataFrame,
    year_column: str,
    observed: np.ndarray,
    predicted: np.ndarray,
) -> dict[str, object]:
    return {
        "method": "time-ordered holdout",
        "training_years": [
            int(training[year_column].min()),
            int(training[year_column].max()),
        ],
        "test_years": [
            int(testing[year_column].min()),
            int(testing[year_column].max()),
        ],
        "training_record_count": int(len(training)),
        "test_record_count": int(len(testing)),
        "metrics": _scores(observed, predicted),
    }


def _time_metrics(
    frame: pd.DataFrame,
    year_column: str,
    feature_columns: tuple[str, ...],
    target_column: str,
    test_start_year: int,
    build_model,
) -> dict[str, object]:
    training, testing, observed, predicted = _time_predictions(
        frame,
        year_column,
        feature_columns,
        target_column,
        test_start_year,
        build_model,
    )
    return _time_summary(
        training,
        testing,
        year_column,
        observed,
        predicted,
    )


def _time_validation(
    frame: pd.DataFrame,
    year_column: str,
    feature_columns: tuple[str, ...],
    target_column: str,
    test_start_year: int,
    build_model,
    chart_title: str,
    chart_path: Path,
) -> dict[str, object]:
    training, testing, observed, predicted = _time_predictions(
        frame,
        year_column,
        feature_columns,
        target_column,
        test_start_year,
        build_model,
    )
    _save_parity_chart(observed, predicted, chart_title, chart_path)
    result = _time_summary(
        training,
        testing,
        year_column,
        observed,
        predicted,
    )
    result["chart"] = f"img/model_performance/{chart_path.name}"
    return result


def _faostat_pipeline(estimator=None):
    if estimator is None:
        estimator = RandomForestRegressor(
            n_estimators=200,
            min_samples_leaf=2,
            max_features=0.8,
            n_jobs=-1,
            random_state=42,
        )
    preprocessor = ColumnTransformer(
        transformers=[
            (
                "categories",
                OneHotEncoder(handle_unknown="ignore"),
                ["Area", "Item"],
            ),
            ("year", "passthrough", ["Year"]),
        ]
    )
    return make_pipeline(preprocessor, estimator)


def _without_chart(validation: dict[str, object]) -> dict[str, object]:
    return {
        key: value
        for key, value in validation.items()
        if key != "chart"
    }


def evaluate_model_performance(
    project_root: Path,
    output_directory: Path | None = None,
    chart_directory: Path | None = None,
) -> dict[str, object]:
    output_directory = output_directory or (
        project_root / "analysis" / "model_performance"
    )
    chart_directory = chart_directory or (
        project_root / "static" / "img" / "model_performance"
    )
    output_directory.mkdir(parents=True, exist_ok=True)
    chart_directory.mkdir(parents=True, exist_ok=True)

    data_directory = project_root / "notebook and dataset"
    original_path = data_directory / "yield_df.csv"
    original_raw = pd.read_csv(
        original_path,
        usecols=[
            *ORIGINAL_FEATURE_COLUMNS,
            ORIGINAL_TARGET_COLUMN,
        ],
    )
    original_frame = validate_dataset(original_raw, folds=FOLDS)
    original_chart_root = Path("img") / "model_performance"

    original_geo_path = chart_directory / "original_geographic.png"
    original_time_path = chart_directory / "original_time.png"
    original_pipeline = lambda: build_pipeline(
        DecisionTreeRegressor(random_state=42)
    )
    original_geographic = _geographic_validation(
        original_frame.loc[:, ORIGINAL_FEATURE_COLUMNS],
        original_frame[ORIGINAL_TARGET_COLUMN],
        original_frame["Area"],
        original_pipeline,
        "Original climate model · held-out areas",
        original_geo_path,
    )
    original_time = _time_validation(
        original_frame,
        "Year",
        ORIGINAL_FEATURE_COLUMNS,
        ORIGINAL_TARGET_COLUMN,
        ORIGINAL_TEST_START_YEAR,
        original_pipeline,
        "Original climate model · future-year holdout",
        original_time_path,
    )
    original = {
        "model": "Decision Tree Regressor",
        "source_file": original_path.relative_to(project_root).as_posix(),
        "record_count": int(len(original_frame)),
        "year_range": [
            int(original_frame["Year"].min()),
            int(original_frame["Year"].max()),
        ],
        "geographic_validation": original_geographic,
        "time_validation": original_time,
    }
    ridge_pipeline = lambda: build_pipeline(Ridge())
    ridge_geographic = _geographic_metrics(
        original_frame.loc[:, ORIGINAL_FEATURE_COLUMNS],
        original_frame[ORIGINAL_TARGET_COLUMN],
        original_frame["Area"],
        ridge_pipeline,
    )
    ridge_time = _time_metrics(
        original_frame,
        "Year",
        ORIGINAL_FEATURE_COLUMNS,
        ORIGINAL_TARGET_COLUMN,
        ORIGINAL_TEST_START_YEAR,
        ridge_pipeline,
    )
    original["algorithm_comparison"] = {
        "production_model": "Decision Tree Regressor",
        "note": (
            "Evaluation only. The saved production model and preprocessor "
            "were not changed."
        ),
        "models": {
            "Decision Tree Regressor": {
                "geographic_validation": _without_chart(
                    original_geographic
                ),
                "time_validation": _without_chart(original_time),
            },
            "Ridge Regression": {
                "geographic_validation": ridge_geographic,
                "time_validation": ridge_time,
            },
        },
    }

    faostat_path = data_directory / "faostat_official_yield.csv"
    faostat_frame = _validate_model_dataset(pd.read_csv(faostat_path))
    faostat_features = faostat_frame.loc[:, FAOSTAT_FEATURE_COLUMNS]
    faostat_target = faostat_frame[FAOSTAT_TARGET_COLUMN]
    faostat_geo_path = chart_directory / "faostat_geographic.png"
    faostat_time_path = chart_directory / "faostat_time.png"
    latest_year = int(faostat_frame["Year"].max())
    faostat_test_start_year = latest_year - HOLDOUT_YEARS + 1
    faostat_geographic = _geographic_validation(
        faostat_features,
        faostat_target,
        faostat_frame["Area"],
        _faostat_pipeline,
        "FAOSTAT model · held-out reporting areas",
        faostat_geo_path,
    )
    faostat_time = _time_validation(
        faostat_frame,
        "Year",
        FAOSTAT_FEATURE_COLUMNS,
        FAOSTAT_TARGET_COLUMN,
        faostat_test_start_year,
        _faostat_pipeline,
        "FAOSTAT model · future-year holdout",
        faostat_time_path,
    )
    faostat_time_comparison = evaluate_faostat_model(faostat_frame)
    faostat_time_scores = {
        score["model"]: score
        for score in faostat_time_comparison["scores"]
    }
    faostat_geographic_candidates = {
        "Random Forest": _without_chart(faostat_geographic),
        "Decision Tree": _geographic_metrics(
            faostat_features,
            faostat_target,
            faostat_frame["Area"],
            lambda: _faostat_pipeline(
                DecisionTreeRegressor(
                    min_samples_leaf=5,
                    random_state=42,
                )
            ),
        ),
        "Linear Regression": _geographic_metrics(
            faostat_features,
            faostat_target,
            faostat_frame["Area"],
            lambda: _faostat_pipeline(LinearRegression()),
        ),
    }
    faostat_time_candidates = {}
    for model_name, score in faostat_time_scores.items():
        faostat_time_candidates[model_name] = {
            "method": faostat_time_comparison["validation"],
            "training_years": faostat_time_comparison["training_years"],
            "test_years": faostat_time_comparison["test_years"],
            "training_record_count": faostat_time_comparison[
                "training_rows"
            ],
            "test_record_count": faostat_time_comparison["test_rows"],
            "metrics": {
                metric: score[metric]
                for metric in ("mae_hg_ha", "rmse_hg_ha", "r2")
            },
        }
    faostat = {
        "model": "Random Forest",
        "source_file": faostat_path.relative_to(project_root).as_posix(),
        "record_count": int(len(faostat_frame)),
        "year_range": [
            int(faostat_frame["Year"].min()),
            int(faostat_frame["Year"].max()),
        ],
        "geographic_validation": faostat_geographic,
        "time_validation": faostat_time,
        "algorithm_comparison": {
            "production_model": "Random Forest",
            "note": (
                "Evaluation only. The saved FAOSTAT model and its "
                "preprocessing pipeline were not changed."
            ),
            "geographic_validation": faostat_geographic_candidates,
            "time_validation": faostat_time_candidates,
        },
    }

    report = {
        "original": original,
        "faostat": faostat,
    }
    report_path = output_directory / "validation_report.json"
    report_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    return report


def main(argv: list[str] | None = None) -> None:
    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(
        description=(
            "Evaluate the climate and FAOSTAT yield models separately using "
            "held-out areas and future years."
        )
    )
    parser.add_argument(
        "--output-directory",
        type=Path,
        default=project_root / "analysis" / "model_performance",
    )
    parser.add_argument(
        "--chart-directory",
        type=Path,
        default=project_root / "static" / "img" / "model_performance",
    )
    arguments = parser.parse_args(argv)
    report = evaluate_model_performance(
        project_root,
        output_directory=arguments.output_directory,
        chart_directory=arguments.chart_directory,
    )
    print(json.dumps(report, indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()
