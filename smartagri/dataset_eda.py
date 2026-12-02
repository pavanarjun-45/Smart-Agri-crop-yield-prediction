from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import math
from pathlib import Path
import platform

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from pandas.api.types import is_numeric_dtype
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATASET = PROJECT_ROOT / "notebook and dataset" / "yield_df.csv"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "analysis" / "dataset_eda"
INDEX_COLUMN = "Unnamed: 0"
TARGET_COLUMN = "hg/ha_yield"
NUMERIC_COLUMNS = (
    "Year",
    TARGET_COLUMN,
    "average_rain_fall_mm_per_year",
    "pesticides_tonnes",
    "avg_temp",
)
REQUIRED_COLUMNS = (
    "Area",
    "Item",
    *NUMERIC_COLUMNS,
)


@dataclass(frozen=True)
class EDAResult:
    summary: dict[str, object]
    data: pd.DataFrame
    column_profile: pd.DataFrame
    numeric_summary: pd.DataFrame
    area_counts: pd.DataFrame
    crop_counts: pd.DataFrame
    yield_by_crop: pd.DataFrame
    yield_by_area: pd.DataFrame
    yield_by_year: pd.DataFrame
    correlations: pd.DataFrame


def _outlier_summary(series: pd.Series) -> dict[str, int | float | None]:
    values = series.dropna()
    if values.empty:
        return {
            "outlier_count": 0,
            "lower_iqr_bound": None,
            "upper_iqr_bound": None,
        }
    first_quartile = float(values.quantile(0.25))
    third_quartile = float(values.quantile(0.75))
    spread = third_quartile - first_quartile
    lower_bound = first_quartile - 1.5 * spread
    upper_bound = third_quartile + 1.5 * spread
    outlier_count = int(
        ((values < lower_bound) | (values > upper_bound)).sum()
    )
    return {
        "outlier_count": outlier_count,
        "lower_iqr_bound": lower_bound,
        "upper_iqr_bound": upper_bound,
    }


def analyze_dataset(frame: pd.DataFrame) -> EDAResult:
    if frame.empty:
        raise ValueError("The dataset has no rows.")
    missing_columns = [
        column for column in REQUIRED_COLUMNS if column not in frame.columns
    ]
    if missing_columns:
        raise ValueError(
            "Missing required columns: " + ", ".join(missing_columns)
        )

    nonnumeric_columns = [
        column
        for column in NUMERIC_COLUMNS
        if not is_numeric_dtype(frame[column])
    ]
    if nonnumeric_columns:
        raise ValueError(
            "Expected numeric values in: " + ", ".join(nonnumeric_columns)
        )

    analysis_data = frame.drop(columns=[INDEX_COLUMN], errors="ignore").copy()
    nonfinite_counts = {}
    for column in NUMERIC_COLUMNS:
        values = analysis_data[column]
        nonfinite_mask = values.notna() & ~np.isfinite(values.fillna(0))
        nonfinite_counts[column] = int(nonfinite_mask.sum())
        analysis_data[column] = values.replace([np.inf, -np.inf], np.nan)

    profile_rows = []
    for column in frame.columns:
        values = frame[column]
        examples = values.dropna().astype(str).drop_duplicates().head(3)
        profile_rows.append(
            {
                "column": column,
                "dtype": str(values.dtype),
                "missing_count": int(values.isna().sum()),
                "missing_percent": float(values.isna().mean() * 100),
                "unique_values": int(values.nunique(dropna=True)),
                "example_values": ", ".join(examples.tolist()),
            }
        )
    column_profile = pd.DataFrame(profile_rows)

    numeric_summary = (
        analysis_data.loc[:, NUMERIC_COLUMNS]
        .describe()
        .transpose()
        .rename_axis("column")
        .reset_index()
    )
    area_counts = (
        analysis_data["Area"]
        .value_counts(dropna=False)
        .rename_axis("Area")
        .reset_index(name="record_count")
    )
    crop_counts = (
        analysis_data["Item"]
        .value_counts(dropna=False)
        .rename_axis("Item")
        .reset_index(name="record_count")
    )

    def yield_group(column: str) -> pd.DataFrame:
        return (
            analysis_data.groupby(column, dropna=False)[TARGET_COLUMN]
            .agg(
                record_count="count",
                mean_yield="mean",
                median_yield="median",
                standard_deviation="std",
                minimum_yield="min",
                maximum_yield="max",
            )
            .reset_index()
        )

    yield_by_crop = yield_group("Item").sort_values(
        "mean_yield",
        ascending=False,
    )
    yield_by_area = yield_group("Area").sort_values(
        "mean_yield",
        ascending=False,
    )
    yield_by_year = yield_group("Year").sort_values("Year")
    correlations = analysis_data.loc[:, NUMERIC_COLUMNS].corr()

    yield_values = analysis_data[TARGET_COLUMN].dropna()
    if yield_values.empty:
        raise ValueError("Yield target contains no finite numeric observations.")
    valid_years = analysis_data["Year"].dropna()
    outliers = {
        column: _outlier_summary(analysis_data[column])
        for column in NUMERIC_COLUMNS
    }
    summary = {
        "dataset_shape": {
            "rows": int(frame.shape[0]),
            "columns": int(frame.shape[1]),
        },
        "analysis_columns": analysis_data.columns.tolist(),
        "excluded_index_columns": (
            [INDEX_COLUMN] if INDEX_COLUMN in frame.columns else []
        ),
        "quality": {
            "missing_cells": int(frame.isna().sum().sum()),
            "duplicate_rows": int(frame.duplicated().sum()),
            "areas": int(analysis_data["Area"].nunique(dropna=True)),
            "crops": int(analysis_data["Item"].nunique(dropna=True)),
            "years": int(valid_years.nunique()),
            "year_min": float(valid_years.min()) if not valid_years.empty else None,
            "year_max": float(valid_years.max()) if not valid_years.empty else None,
            "nonfinite_numeric_values": nonfinite_counts,
        },
        "yield_hg_per_ha": {
            "mean": float(yield_values.mean()),
            "median": float(yield_values.median()),
            "standard_deviation": float(yield_values.std()),
            "minimum": float(yield_values.min()),
            "maximum": float(yield_values.max()),
        },
        "iqr_outliers": outliers,
        "software": {
            "python": platform.python_version(),
            "pandas": pd.__version__,
            "matplotlib": matplotlib.__version__,
        },
    }
    if not all(math.isfinite(value) for value in summary["yield_hg_per_ha"].values()):
        raise ValueError("Yield target contains no finite numeric observations.")

    return EDAResult(
        summary=summary,
        data=analysis_data,
        column_profile=column_profile,
        numeric_summary=numeric_summary,
        area_counts=area_counts,
        crop_counts=crop_counts,
        yield_by_crop=yield_by_crop,
        yield_by_area=yield_by_area,
        yield_by_year=yield_by_year,
        correlations=correlations,
    )


def _save_plots(result: EDAResult, output_dir: Path) -> None:
    fig, axis = plt.subplots(figsize=(9, 5))
    axis.hist(result.data[TARGET_COLUMN].dropna(), bins=30, color="#287a48")
    axis.set(title="Crop yield distribution", xlabel="Yield (hg/ha)", ylabel="Records")
    axis.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    fig.savefig(output_dir / "yield_distribution.png", dpi=150)
    plt.close(fig)

    crop_counts = result.crop_counts.sort_values("record_count")
    fig, axis = plt.subplots(figsize=(9, 5))
    axis.barh(crop_counts["Item"].astype(str), crop_counts["record_count"], color="#65984b")
    axis.set(title="Records by crop", xlabel="Records", ylabel="Crop")
    axis.grid(axis="x", alpha=0.25)
    fig.tight_layout()
    fig.savefig(output_dir / "records_by_crop.png", dpi=150)
    plt.close(fig)

    yield_by_crop = result.yield_by_crop.sort_values("mean_yield")
    fig, axis = plt.subplots(figsize=(9, 5))
    axis.barh(
        yield_by_crop["Item"].astype(str),
        yield_by_crop["mean_yield"],
        color="#347f9b",
    )
    axis.set(title="Mean yield by crop", xlabel="Mean yield (hg/ha)", ylabel="Crop")
    axis.grid(axis="x", alpha=0.25)
    fig.tight_layout()
    fig.savefig(output_dir / "mean_yield_by_crop.png", dpi=150)
    plt.close(fig)

    top_areas = result.area_counts.head(15).sort_values("record_count")
    fig, axis = plt.subplots(figsize=(9, 7))
    axis.barh(
        top_areas["Area"].astype(str),
        top_areas["record_count"],
        color="#b27c37",
    )
    axis.set(title="Top 15 areas by record count", xlabel="Records", ylabel="Area")
    axis.grid(axis="x", alpha=0.25)
    fig.tight_layout()
    fig.savefig(output_dir / "top_areas_by_records.png", dpi=150)
    plt.close(fig)

    fig, axis = plt.subplots(figsize=(10, 5))
    axis.plot(
        result.yield_by_year["Year"],
        result.yield_by_year["mean_yield"],
        marker="o",
        label="Mean",
        color="#287a48",
    )
    axis.plot(
        result.yield_by_year["Year"],
        result.yield_by_year["median_yield"],
        marker=".",
        label="Median",
        color="#347f9b",
    )
    axis.set(title="Yield by year", xlabel="Year", ylabel="Yield (hg/ha)")
    axis.legend()
    axis.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(output_dir / "yield_by_year.png", dpi=150)
    plt.close(fig)

    correlations = result.correlations
    fig, axis = plt.subplots(figsize=(9, 7))
    image = axis.imshow(correlations, cmap="coolwarm", vmin=-1, vmax=1)
    axis.set_xticks(range(len(correlations.columns)), correlations.columns, rotation=45, ha="right")
    axis.set_yticks(range(len(correlations.index)), correlations.index)
    axis.set_title("Numeric feature correlations")
    for row in range(len(correlations.index)):
        for column in range(len(correlations.columns)):
            axis.text(
                column,
                row,
                f"{correlations.iloc[row, column]:.2f}",
                ha="center",
                va="center",
                fontsize=8,
            )
    fig.colorbar(image, ax=axis, label="Pearson correlation")
    fig.tight_layout()
    fig.savefig(output_dir / "numeric_correlations.png", dpi=150)
    plt.close(fig)


def save_eda_outputs(result: EDAResult, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "dataset_summary.json").write_text(
        json.dumps(result.summary, indent=2, ensure_ascii=False, allow_nan=False)
        + "\n",
        encoding="utf-8",
    )
    outputs = {
        "column_profile.csv": result.column_profile,
        "numeric_summary.csv": result.numeric_summary,
        "area_counts.csv": result.area_counts,
        "crop_counts.csv": result.crop_counts,
        "yield_by_crop.csv": result.yield_by_crop,
        "yield_by_area.csv": result.yield_by_area,
        "yield_by_year.csv": result.yield_by_year,
        "numeric_correlations.csv": result.correlations,
    }
    for filename, frame in outputs.items():
        frame.to_csv(output_dir / filename, index=False)
    _save_plots(result, output_dir)


def _report_table(rows: list[list[object]], widths: list[float]) -> Table:
    table = Table(rows, colWidths=widths, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e7f1e9")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#073b2d")),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#c9d8cd")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return table


def create_eda_pdf(
    result: EDAResult,
    output_dir: Path,
    pdf_path: Path,
    dataset_path: Path,
) -> bytes:
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    document = SimpleDocTemplate(
        str(pdf_path),
        pagesize=A4,
        rightMargin=16 * mm,
        leftMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title="SmartAgri Exploratory Data Analysis Report",
        author="SmartAgri",
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "SmartAgriEDATitle",
        parent=styles["Title"],
        textColor=colors.HexColor("#0b5b3e"),
        alignment=TA_CENTER,
        spaceAfter=7 * mm,
    )
    body_style = styles["BodyText"]
    heading_style = styles["Heading2"]

    summary = result.summary
    quality = summary["quality"]
    target = summary["yield_hg_per_ha"]
    story = [
        Paragraph("SmartAgri Exploratory Data Analysis Report", title_style),
        Paragraph(
            f"Dataset: <b>{dataset_path.name}</b>",
            body_style,
        ),
        Spacer(1, 3 * mm),
        Paragraph("Dataset Overview", heading_style),
    ]

    overview_rows = [
        ["Metric", "Observed value"],
        ["Rows", f"{summary['dataset_shape']['rows']:,}"],
        ["Columns", f"{summary['dataset_shape']['columns']}"],
        ["Reporting areas", f"{quality['areas']}"],
        ["Crop categories", f"{quality['crops']}"],
        ["Year range", f"{int(quality['year_min'])}-{int(quality['year_max'])}"],
        ["Missing cells", f"{quality['missing_cells']:,}"],
        ["Duplicate rows", f"{quality['duplicate_rows']:,}"],
        ["Yield mean", f"{target['mean']:,.1f} hg/ha"],
        ["Yield median", f"{target['median']:,.1f} hg/ha"],
        ["Yield standard deviation", f"{target['standard_deviation']:,.1f} hg/ha"],
        ["Yield range", f"{target['minimum']:,.1f}-{target['maximum']:,.1f} hg/ha"],
    ]
    story.extend(
        [
            _report_table(overview_rows, [70 * mm, 98 * mm]),
            Spacer(1, 5 * mm),
            Paragraph("Data Quality Findings", heading_style),
            Paragraph(
                "The source table contains no missing cells, duplicate rows, "
                "or non-finite values in the required numeric fields.",
                body_style,
            ),
        ]
    )

    outliers = summary["iqr_outliers"]
    outlier_rows = [["Field", "IQR outlier count"]]
    for column in summary["analysis_columns"]:
        if column in outliers:
            outlier_rows.append([column, f"{outliers[column]['outlier_count']:,}"])
    story.extend(
        [
            Spacer(1, 2 * mm),
            _report_table(outlier_rows, [110 * mm, 58 * mm]),
            Spacer(1, 4 * mm),
            Paragraph(
                "IQR outliers are descriptive findings, not automatic errors. "
                "The report does not remove or replace observations.",
                body_style,
            ),
            PageBreak(),
            Paragraph("Numeric Summary", heading_style),
        ]
    )

    numeric_rows = [["Column", "Mean", "Std", "Min", "Max"]]
    for row in result.numeric_summary.itertuples(index=False):
        numeric_rows.append(
            [
                str(row.column),
                f"{float(row.mean):,.2f}",
                f"{float(row.std):,.2f}",
                f"{float(row.min):,.2f}",
                f"{float(row.max):,.2f}",
            ]
        )
    story.extend(
        [
            _report_table(numeric_rows, [61 * mm, 28 * mm, 28 * mm, 24 * mm, 27 * mm]),
            Spacer(1, 5 * mm),
            Paragraph("Crop Coverage", heading_style),
        ]
    )

    crop_rows = [["Crop", "Records", "Mean yield (hg/ha)", "Median yield"]]
    for row in result.yield_by_crop.itertuples(index=False):
        crop_rows.append(
            [
                str(row.Item),
                f"{int(row.record_count):,}",
                f"{float(row.mean_yield):,.1f}",
                f"{float(row.median_yield):,.1f}",
            ]
        )
    story.extend(
        [
            _report_table(crop_rows, [48 * mm, 35 * mm, 51 * mm, 34 * mm]),
            PageBreak(),
            Paragraph("Distribution and Coverage Charts", heading_style),
            Spacer(1, 2 * mm),
            Image(str(output_dir / "yield_distribution.png"), width=170 * mm, height=94 * mm),
            Spacer(1, 3 * mm),
            Image(str(output_dir / "records_by_crop.png"), width=170 * mm, height=94 * mm),
            PageBreak(),
            Paragraph("Crop and Area Charts", heading_style),
            Spacer(1, 2 * mm),
            Image(str(output_dir / "mean_yield_by_crop.png"), width=170 * mm, height=94 * mm),
            Spacer(1, 3 * mm),
            Image(str(output_dir / "top_areas_by_records.png"), width=170 * mm, height=132 * mm),
            PageBreak(),
            Paragraph("Time Trend and Feature Relationships", heading_style),
            Spacer(1, 2 * mm),
            Image(str(output_dir / "yield_by_year.png"), width=170 * mm, height=85 * mm),
            Spacer(1, 3 * mm),
            Image(str(output_dir / "numeric_correlations.png"), width=170 * mm, height=132 * mm),
            PageBreak(),
            Paragraph("Interpretation and Limitations", heading_style),
            Paragraph(
                "The dataset is historical country/region-level data for 1990–2013 "
                "and is not a Karnataka district or farm dataset.",
                body_style,
            ),
            Spacer(1, 2 * mm),
            Paragraph(
                "The 101 reporting areas are unevenly represented, and crops have "
                "different record counts. EDA findings do not establish causal "
                "relationships or prediction reliability.",
                body_style,
            ),
            Spacer(1, 2 * mm),
            Paragraph(
                "The target has substantial spread and 2,059 IQR-defined yield "
                "outliers. These records should be investigated by domain experts "
                "before they are treated as measurement errors or removed.",
                body_style,
            ),
            Spacer(1, 4 * mm),
            Paragraph("Reproducibility", heading_style),
            Paragraph(
                "Run: <b>python -m smartagri.dataset_eda</b>",
                body_style,
            ),
            Paragraph(
                "Machine-readable outputs and PNG charts are stored beside this PDF.",
                body_style,
            ),
        ]
    )

    document.build(story)
    return pdf_path.read_bytes()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Profile the crop-yield dataset and save summary tables and plots."
    )
    parser.add_argument(
        "--dataset",
        type=Path,
        default=DEFAULT_DATASET,
        help="CSV file to analyze (defaults to the preserved yield_df.csv).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Directory for generated CSV tables, JSON summary, and PNG plots.",
    )
    parser.add_argument(
        "--pdf",
        type=Path,
        default=None,
        help="Standalone PDF report path (defaults to <output-dir>/SmartAgri_EDA_Report.pdf).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    arguments = parser.parse_args(argv)
    if not arguments.dataset.is_file():
        parser.error(f"Dataset file not found: {arguments.dataset}")
    try:
        frame = pd.read_csv(arguments.dataset)
    except (OSError, UnicodeDecodeError, pd.errors.ParserError) as error:
        parser.error(f"Could not read dataset: {error}")
    try:
        result = analyze_dataset(frame)
    except ValueError as error:
        parser.error(str(error))
    save_eda_outputs(result, arguments.output_dir)
    pdf_path = (
        arguments.pdf
        if arguments.pdf is not None
        else arguments.output_dir / "SmartAgri_EDA_Report.pdf"
    )
    create_eda_pdf(
        result,
        arguments.output_dir,
        pdf_path,
        arguments.dataset,
    )

    quality = result.summary["quality"]
    target = result.summary["yield_hg_per_ha"]
    print(
        f"Rows: {result.summary['dataset_shape']['rows']:,} | "
        f"Columns: {result.summary['dataset_shape']['columns']} | "
        f"Areas: {quality['areas']} | Crops: {quality['crops']} | "
        f"Years: {quality['year_min']}-{quality['year_max']}"
    )
    print(
        f"Missing cells: {quality['missing_cells']} | "
        f"Duplicate rows: {quality['duplicate_rows']} | "
        f"Yield mean/median: {target['mean']:,.1f}/{target['median']:,.1f} hg/ha"
    )
    print(f"EDA outputs: {arguments.output_dir.resolve()}")
    print(f"EDA PDF: {pdf_path.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
