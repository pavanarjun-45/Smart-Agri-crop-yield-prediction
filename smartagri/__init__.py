from datetime import timedelta
import os
from pathlib import Path
import secrets
import sqlite3

import click
from flask import Flask, jsonify

from .database import backup_database, initialize_database
from .dashboard_data import load_dashboard_dataset_info
from .faostat_yield import load_faostat_yield_predictor
from .model_service import load_yield_predictor
from .routes import main


def _load_or_create_secret_key(instance_path):
    instance_path.mkdir(parents=True, exist_ok=True)
    key_path = instance_path / "secret_key"
    try:
        with key_path.open("x", encoding="utf-8") as key_file:
            secret_key = secrets.token_urlsafe(48)
            key_file.write(secret_key)
            return secret_key
    except FileExistsError:
        secret_key = key_path.read_text(encoding="utf-8").strip()
        if not secret_key:
            raise RuntimeError(f"Flask secret key file is empty: {key_path}")
        return secret_key


def create_app(test_config=None):
    project_root = Path(__file__).resolve().parent.parent
    instance_path = project_root / "instance"
    app = Flask(
        __name__,
        template_folder=str(project_root / "templates"),
        static_folder=str(project_root / "static"),
        instance_path=str(instance_path),
    )
    app.config.from_mapping(
        DATABASE=os.environ.get(
            "SMARTAGRI_DATABASE",
            str(instance_path / "smartagri.sqlite3"),
        ),
        DATABASE_URL=os.environ.get("SMARTAGRI_DATABASE_URL", ""),
        DATA_GOV_API_KEY=os.environ.get(
            "SMARTAGRI_DATA_GOV_API_KEY",
            "",
        ).strip(),
        PERMANENT_SESSION_LIFETIME=timedelta(days=365),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    if test_config:
        app.config.update(test_config)
    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = os.environ.get(
            "SMARTAGRI_SECRET_KEY"
        ) or _load_or_create_secret_key(instance_path)

    app.config["PROJECT_ROOT"] = project_root
    app.config["INSTANCE_PATH"] = instance_path
    app.extensions["yield_predictor"] = load_yield_predictor(
        project_root / "models"
    )
    app.extensions["faostat_yield_predictor"] = load_faostat_yield_predictor(
        project_root / "models" / "faostat_yield_model.pkl",
        project_root
        / "notebook and dataset"
        / "faostat_official_yield.csv",
    )
    app.extensions["dashboard_dataset_info"] = (
        load_dashboard_dataset_info(project_root)
    )
    initialize_database(app)
    app.register_blueprint(main)

    @app.cli.command("backup-db")
    @click.option(
        "--destination",
        type=click.Path(path_type=Path),
        default=None,
        help="Backup file path; defaults to instance/backups with a UTC timestamp.",
    )
    def backup_db_command(destination):
        try:
            backup_path = backup_database(destination)
        except (OSError, sqlite3.Error, ValueError) as error:
            raise click.ClickException(str(error)) from error
        click.echo(f"Database backup created: {backup_path}")

    @app.get("/health")
    def health():
        faostat_predictor = app.extensions["faostat_yield_predictor"]
        return jsonify(
            {
                "status": "ok",
                "yield_model": "ready",
                "faostat_yield_model": "ready",
                "faostat_year_range": [
                    faostat_predictor.min_year,
                    faostat_predictor.max_year,
                ],
            }
        )

    return app
