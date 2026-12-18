from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

from flask import current_app
from sqlalchemy import (
    and_,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    URL,
    create_engine,
    event,
    func,
    inspect,
    make_url,
    or_,
    select,
    text,
)
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    mapped_column,
    relationship,
    sessionmaker,
)
from sqlalchemy.pool import NullPool


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('farmer', 'public')", name="ck_users_role"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(254), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="farmer")
    created_at: Mapped[str] = mapped_column(String, nullable=False)

    preferences: Mapped[UserPreference | None] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        uselist=False,
    )
    predictions: Mapped[list[PredictionHistory]] = relationship(
        back_populates="user"
    )
    faostat_predictions: Mapped[list[FaostatPredictionHistory]] = relationship(
        back_populates="user"
    )
    calendar_tasks: Mapped[list[CropCalendarTask]] = relationship(
        back_populates="user"
    )
    soil_reports: Mapped[list[SoilReport]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )
    feedback: Mapped[list[Feedback]] = relationship(back_populates="user")


class UserPreference(Base):
    __tablename__ = "user_preferences"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    state: Mapped[str | None] = mapped_column(String, nullable=True)
    district: Mapped[str | None] = mapped_column(String, nullable=True)
    taluk: Mapped[str | None] = mapped_column(String, nullable=True)
    language: Mapped[str] = mapped_column(String, nullable=False, default="en")

    user: Mapped[User] = relationship(back_populates="preferences")


class PredictionHistory(Base):
    __tablename__ = "prediction_history"
    __table_args__ = (
        Index("idx_prediction_history_browser_id", "browser_id", "id"),
        Index("idx_prediction_history_user_id", "user_id", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    browser_id: Mapped[str] = mapped_column(String, nullable=False)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
    )
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    model_name: Mapped[str] = mapped_column(
        String,
        nullable=False,
        default="Original Climate Model · Decision Tree Regressor",
    )
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    area: Mapped[str] = mapped_column(String, nullable=False)
    crop: Mapped[str] = mapped_column(String, nullable=False)
    rainfall_mm: Mapped[float] = mapped_column(Float, nullable=False)
    pesticide_tonnes: Mapped[float] = mapped_column(Float, nullable=False)
    avg_temp_c: Mapped[float] = mapped_column(Float, nullable=False)
    yield_hg_per_ha: Mapped[float] = mapped_column(Float, nullable=False)

    user: Mapped[User | None] = relationship(back_populates="predictions")


class FaostatPredictionHistory(Base):
    __tablename__ = "faostat_prediction_history"
    __table_args__ = (
        Index("idx_faostat_prediction_history_browser_id", "browser_id", "id"),
        Index("idx_faostat_prediction_history_user_id", "user_id", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    browser_id: Mapped[str] = mapped_column(String, nullable=False)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
    )
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    model_name: Mapped[str] = mapped_column(
        String,
        nullable=False,
        default="FAOSTAT Historical Model · Random Forest",
    )
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    area: Mapped[str] = mapped_column(String, nullable=False)
    crop: Mapped[str] = mapped_column(String, nullable=False)
    yield_hg_per_ha: Mapped[float] = mapped_column(Float, nullable=False)

    user: Mapped[User | None] = relationship(back_populates="faostat_predictions")


class CropCalendarTask(Base):
    __tablename__ = "crop_calendar_tasks"
    __table_args__ = (
        Index(
            "idx_crop_calendar_tasks_browser_date",
            "browser_id",
            "activity_date",
            "id",
        ),
        Index("idx_crop_calendar_tasks_user_date", "user_id", "activity_date", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    browser_id: Mapped[str] = mapped_column(String, nullable=False)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
    )
    created_at: Mapped[str | None] = mapped_column(String, nullable=True)
    activity_date: Mapped[str] = mapped_column(String, nullable=False)
    crop: Mapped[str] = mapped_column(String, nullable=False)
    activity: Mapped[str] = mapped_column(String, nullable=False)
    notes: Mapped[str] = mapped_column(String, nullable=False, default="")

    user: Mapped[User | None] = relationship(back_populates="calendar_tasks")


class BrowserProfile(Base):
    __tablename__ = "browser_profiles"

    browser_id: Mapped[str] = mapped_column(String, primary_key=True)
    state: Mapped[str | None] = mapped_column(String, nullable=True)
    district: Mapped[str | None] = mapped_column(String, nullable=True)
    taluk: Mapped[str | None] = mapped_column(String, nullable=True)
    language: Mapped[str] = mapped_column(String, nullable=False, default="en")


class SoilReport(Base):
    __tablename__ = "soil_reports"
    __table_args__ = (Index("idx_soil_reports_user_created", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    location: Mapped[str] = mapped_column(String, nullable=False, default="")
    test_date: Mapped[str | None] = mapped_column(String, nullable=True)
    source: Mapped[str] = mapped_column(String, nullable=False, default="")
    notes: Mapped[str] = mapped_column(String, nullable=False, default="")
    ph: Mapped[float | None] = mapped_column(Float, nullable=True)
    ec_ds_per_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    nitrogen_kg_per_ha: Mapped[float | None] = mapped_column(Float, nullable=True)
    phosphorus_kg_per_ha: Mapped[float | None] = mapped_column(Float, nullable=True)
    potassium_kg_per_ha: Mapped[float | None] = mapped_column(Float, nullable=True)
    organic_carbon_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    status_json: Mapped[str | None] = mapped_column(String, nullable=True)

    user: Mapped[User] = relationship(back_populates="soil_reports")


class Feedback(Base):
    __tablename__ = "feedback"
    __table_args__ = (
        CheckConstraint(
            "user_id IS NOT NULL OR browser_id IS NOT NULL",
            name="ck_feedback_owner",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
    )
    browser_id: Mapped[str | None] = mapped_column(String, nullable=True)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    message: Mapped[str] = mapped_column(String(2000), nullable=False)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="new")

    user: Mapped[User | None] = relationship(back_populates="feedback")


class WeatherLookupHistory(Base):
    __tablename__ = "weather_lookup_history"
    __table_args__ = (
        Index(
            "idx_weather_lookup_browser_created",
            "browser_id",
            "created_at",
        ),
        Index("idx_weather_lookup_user_created", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    browser_id: Mapped[str] = mapped_column(String, nullable=False)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
    )
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    state: Mapped[str] = mapped_column(String, nullable=False)
    district: Mapped[str] = mapped_column(String, nullable=False)
    taluk: Mapped[str] = mapped_column(String, nullable=False, default="")
    location: Mapped[str] = mapped_column(String, nullable=False)
    condition: Mapped[str] = mapped_column(String, nullable=False)
    temperature_c: Mapped[float] = mapped_column(Float, nullable=False)
    observed_at: Mapped[str] = mapped_column(String, nullable=False)
    source: Mapped[str] = mapped_column(String, nullable=False)

    user: Mapped[User | None] = relationship()


def initialize_database(app):
    configured_url = app.config.get("DATABASE_URL", "").strip()
    if configured_url:
        database_url = make_url(configured_url)
        if database_url.drivername in {"postgres", "postgresql"}:
            database_url = database_url.set(
                drivername="postgresql+psycopg"
            )
    else:
        database_path = Path(app.config["DATABASE"])
        database_path.parent.mkdir(parents=True, exist_ok=True)
        database_url = URL.create(
            "sqlite+pysqlite",
            database=str(database_path),
        )

    engine_options = {"poolclass": NullPool}
    if database_url.get_backend_name() == "sqlite":
        engine_options["connect_args"] = {"timeout": 5}
    engine = create_engine(database_url, **engine_options)
    if engine.dialect.name == "sqlite":
        event.listen(
            engine,
            "connect",
            lambda connection, _: connection.execute("PRAGMA foreign_keys=ON"),
        )
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        migrations = {
            "prediction_history": {
                "user_id": (
                    "INTEGER REFERENCES users(id) ON DELETE CASCADE"
                ),
                "model_name": (
                    "TEXT NOT NULL DEFAULT "
                    "'Original Climate Model · Decision Tree Regressor'"
                ),
            },
            "soil_reports": {
                "ph": "REAL",
                "ec_ds_per_m": "REAL",
                "nitrogen_kg_per_ha": "REAL",
                "phosphorus_kg_per_ha": "REAL",
                "potassium_kg_per_ha": "REAL",
                "organic_carbon_percent": "REAL",
                "status_json": "TEXT",
            },
            "faostat_prediction_history": {
                "user_id": (
                    "INTEGER REFERENCES users(id) ON DELETE CASCADE"
                ),
                "model_name": (
                    "TEXT NOT NULL DEFAULT "
                    "'FAOSTAT Historical Model · Random Forest'"
                ),
            },
            "crop_calendar_tasks": {
                "created_at": "TEXT",
                "user_id": (
                    "INTEGER REFERENCES users(id) ON DELETE CASCADE"
                ),
            },
            "weather_lookup_history": {
                "user_id": (
                    "INTEGER REFERENCES users(id) ON DELETE CASCADE"
                ),
            },
        }
        inspector = inspect(connection)
        for table_name, columns_to_add in migrations.items():
            existing_columns = {
                column["name"]
                for column in inspector.get_columns(table_name)
            }
            for column_name, column_definition in columns_to_add.items():
                if column_name not in existing_columns:
                    connection.execute(
                        text(
                            f"ALTER TABLE {table_name} ADD COLUMN "
                            f"{column_name} {column_definition}"
                        )
                    )
        for index_sql in (
            "CREATE INDEX IF NOT EXISTS "
            "idx_crop_calendar_tasks_browser_created_at "
            "ON crop_calendar_tasks (browser_id, created_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_prediction_history_user_id "
            "ON prediction_history (user_id, id)",
            "CREATE INDEX IF NOT EXISTS "
            "idx_faostat_prediction_history_user_id "
            "ON faostat_prediction_history (user_id, id)",
            "CREATE INDEX IF NOT EXISTS idx_crop_calendar_tasks_user_date "
            "ON crop_calendar_tasks (user_id, activity_date, id)",
            "CREATE INDEX IF NOT EXISTS idx_weather_lookup_user_created "
            "ON weather_lookup_history (user_id, created_at)",
        ):
            connection.execute(text(index_sql))
    app.extensions["database_engine"] = engine
    app.extensions["database_session_factory"] = sessionmaker(
        bind=engine,
        expire_on_commit=False,
    )


def _session_factory():
    return current_app.extensions["database_session_factory"]


def _owner_condition(model, browser_id, user_id):
    if user_id is not None:
        return model.user_id == user_id
    return and_(
        model.browser_id == browser_id,
        model.user_id.is_(None),
    )


def create_user(email, password_hash, role="farmer"):
    user = User(
        email=email,
        password_hash=password_hash,
        role=role,
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    with _session_factory()() as database_session:
        database_session.add(user)
        database_session.commit()
        return user.id


def get_auth_user_by_email(email):
    with _session_factory()() as database_session:
        user = database_session.scalar(
            select(User).where(User.email == email)
        )
    if user is None:
        return None
    return {
        "id": user.id,
        "email": user.email,
        "password_hash": user.password_hash,
        "role": user.role,
    }


def get_user(user_id):
    with _session_factory()() as database_session:
        user = database_session.get(User, user_id)
    if user is None:
        return None
    return {
        "id": user.id,
        "email": user.email,
        "role": user.role,
        "created_at": user.created_at,
    }


def backup_database(destination_path=None):
    source_path = Path(current_app.config["DATABASE"])
    if not source_path.is_file():
        raise FileNotFoundError(f"SmartAgri database does not exist: {source_path}")

    if destination_path is None:
        backup_directory = Path(current_app.config["INSTANCE_PATH"]) / "backups"
        backup_directory.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        destination_path = backup_directory / f"smartagri-{timestamp}.sqlite3"
    else:
        destination_path = Path(destination_path)
        destination_path.parent.mkdir(parents=True, exist_ok=True)

    if source_path.resolve() == destination_path.resolve():
        raise ValueError("The backup destination must differ from the database.")
    if destination_path.exists():
        raise FileExistsError(f"Backup destination already exists: {destination_path}")

    with closing(sqlite3.connect(str(source_path))) as source, closing(
        sqlite3.connect(str(destination_path))
    ) as destination:
        source.backup(destination)
    return destination_path


def save_prediction(browser_id, values, estimate, user_id=None):
    record = PredictionHistory(
        browser_id=browser_id,
        user_id=user_id,
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        year=int(values["Year"]),
        area=values["Area"],
        crop=values["Item"],
        rainfall_mm=float(values["average_rain_fall_mm_per_year"]),
        pesticide_tonnes=float(values["pesticides_tonnes"]),
        avg_temp_c=float(values["avg_temp"]),
        yield_hg_per_ha=float(estimate),
    )
    with _session_factory()() as database_session:
        database_session.add(record)
        database_session.commit()
        return record.id


def list_predictions(
    browser_id,
    limit=100,
    user_id=None,
    search=None,
    year=None,
):
    statement = select(PredictionHistory).where(
        _owner_condition(PredictionHistory, browser_id, user_id)
    )
    if search:
        search_pattern = f"%{search}%"
        statement = statement.where(
            or_(
                PredictionHistory.crop.ilike(search_pattern),
                PredictionHistory.area.ilike(search_pattern),
            )
        )
    if year is not None:
        statement = statement.where(PredictionHistory.year == year)
    with _session_factory()() as database_session:
        records = database_session.scalars(
            statement
            .order_by(PredictionHistory.id.desc())
            .limit(limit)
        ).all()
    return [
        {
            "id": record.id,
            "created_at": record.created_at,
            "model_name": record.model_name,
            "year": record.year,
            "area": record.area,
            "crop": record.crop,
            "rainfall_mm": record.rainfall_mm,
            "pesticide_tonnes": record.pesticide_tonnes,
            "avg_temp_c": record.avg_temp_c,
            "yield_hg_per_ha": record.yield_hg_per_ha,
        }
        for record in records
    ]


def save_faostat_prediction(
    browser_id,
    year,
    area,
    crop,
    estimate,
    user_id=None,
):
    record = FaostatPredictionHistory(
        browser_id=browser_id,
        user_id=user_id,
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        year=int(year),
        area=area,
        crop=crop,
        yield_hg_per_ha=float(estimate),
    )
    with _session_factory()() as database_session:
        database_session.add(record)
        database_session.commit()
        return record.id


def list_faostat_predictions(
    browser_id,
    limit=100,
    user_id=None,
    search=None,
    year=None,
):
    statement = select(FaostatPredictionHistory).where(
        _owner_condition(FaostatPredictionHistory, browser_id, user_id)
    )
    if search:
        search_pattern = f"%{search}%"
        statement = statement.where(
            or_(
                FaostatPredictionHistory.crop.ilike(search_pattern),
                FaostatPredictionHistory.area.ilike(search_pattern),
            )
        )
    if year is not None:
        statement = statement.where(FaostatPredictionHistory.year == year)
    with _session_factory()() as database_session:
        records = database_session.scalars(
            statement
            .order_by(FaostatPredictionHistory.id.desc())
            .limit(limit)
        ).all()
    return [
        {
            "id": record.id,
            "created_at": record.created_at,
            "model_name": record.model_name,
            "year": record.year,
            "area": record.area,
            "crop": record.crop,
            "yield_hg_per_ha": record.yield_hg_per_ha,
        }
        for record in records
    ]


def get_prediction(browser_id, model, record_id, user_id=None):
    record_model = {
        "original": PredictionHistory,
        "faostat": FaostatPredictionHistory,
    }.get(model)
    if record_model is None:
        return None
    with _session_factory()() as database_session:
        record = database_session.scalar(
            select(record_model).where(
                _owner_condition(record_model, browser_id, user_id),
                record_model.id == record_id,
            )
        )
    if record is None:
        return None
    result = {
        "id": record.id,
        "created_at": record.created_at,
        "year": record.year,
        "area": record.area,
        "crop": record.crop,
        "yield_hg_per_ha": record.yield_hg_per_ha,
        "model": record.model_name,
    }
    if model == "original":
        result.update(
            {
                "annual_rainfall_mm": record.rainfall_mm,
                "pesticide_tonnes": record.pesticide_tonnes,
                "average_temperature_c": record.avg_temp_c,
            }
        )
    return result


def get_browser_profile(browser_id, user_id=None):
    with _session_factory()() as database_session:
        profile = (
            database_session.get(UserPreference, user_id)
            if user_id is not None
            else database_session.get(BrowserProfile, browser_id)
        )
    if profile is None:
        return {
            "state": "Karnataka",
            "district": "",
            "taluk": "",
            "language": "en",
        }
    return {
        "state": profile.state or "Karnataka",
        "district": profile.district or "",
        "taluk": profile.taluk or "",
        "language": profile.language,
    }


def save_browser_location(browser_id, state, district, taluk, user_id=None):
    with _session_factory()() as database_session:
        profile = (
            database_session.get(UserPreference, user_id)
            if user_id is not None
            else database_session.get(BrowserProfile, browser_id)
        )
        if profile is None:
            profile = (
                UserPreference(user_id=user_id)
                if user_id is not None
                else BrowserProfile(browser_id=browser_id)
            )
            database_session.add(profile)
        profile.state = state
        profile.district = district
        profile.taluk = taluk
        database_session.commit()


def save_browser_language(browser_id, language, user_id=None):
    with _session_factory()() as database_session:
        profile = (
            database_session.get(UserPreference, user_id)
            if user_id is not None
            else database_session.get(BrowserProfile, browser_id)
        )
        if profile is None:
            profile = (
                UserPreference(user_id=user_id)
                if user_id is not None
                else BrowserProfile(browser_id=browser_id)
            )
            database_session.add(profile)
        profile.language = language
        database_session.commit()


def save_soil_report(
    user_id,
    location,
    test_date,
    measurements,
    status_json,
):
    record = SoilReport(
        user_id=user_id,
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        location=location,
        test_date=test_date,
        source="User-entered soil-test report",
        notes="No fertilizer dose or crop suitability claim is generated.",
        ph=measurements.get("ph"),
        ec_ds_per_m=measurements.get("ec_ds_per_m"),
        nitrogen_kg_per_ha=measurements.get("nitrogen_kg_per_ha"),
        phosphorus_kg_per_ha=measurements.get("phosphorus_kg_per_ha"),
        potassium_kg_per_ha=measurements.get("potassium_kg_per_ha"),
        organic_carbon_percent=measurements.get("organic_carbon_percent"),
        status_json=status_json,
    )
    with _session_factory()() as database_session:
        database_session.add(record)
        database_session.commit()
        return record.id


def list_soil_reports(user_id):
    with _session_factory()() as database_session:
        records = database_session.scalars(
            select(SoilReport)
            .where(SoilReport.user_id == user_id)
            .order_by(SoilReport.id.desc())
            .limit(50)
        ).all()
    return [
        {
            "id": record.id,
            "created_at": record.created_at,
            "location": record.location,
            "test_date": record.test_date,
            "source": record.source,
            "ph": record.ph,
            "ec_ds_per_m": record.ec_ds_per_m,
            "nitrogen_kg_per_ha": record.nitrogen_kg_per_ha,
            "phosphorus_kg_per_ha": record.phosphorus_kg_per_ha,
            "potassium_kg_per_ha": record.potassium_kg_per_ha,
            "organic_carbon_percent": record.organic_carbon_percent,
            "status_json": record.status_json,
        }
        for record in records
    ]


def save_weather_lookup(
    browser_id,
    state,
    district,
    taluk,
    weather,
    user_id=None,
):
    record = WeatherLookupHistory(
        browser_id=browser_id,
        user_id=user_id,
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        state=state,
        district=district,
        taluk=taluk,
        location=weather["location"],
        condition=weather["current"]["condition"],
        temperature_c=float(weather["current"]["temperature"]),
        observed_at=weather["observed_at"],
        source=weather["source"],
    )
    with _session_factory()() as database_session:
        database_session.add(record)
        database_session.commit()


def get_dashboard_data(browser_id, activity_limit=8, user_id=None):
    owner_filters = {
        "prediction": _owner_condition(
            PredictionHistory,
            browser_id,
            user_id,
        ),
        "faostat": _owner_condition(
            FaostatPredictionHistory,
            browser_id,
            user_id,
        ),
        "weather": _owner_condition(
            WeatherLookupHistory,
            browser_id,
            user_id,
        ),
        "calendar": _owner_condition(
            CropCalendarTask,
            browser_id,
            user_id,
        ),
    }
    with _session_factory()() as database_session:
        original_count = database_session.scalar(
            select(func.count())
            .select_from(PredictionHistory)
            .where(owner_filters["prediction"])
        )
        faostat_count = database_session.scalar(
            select(func.count())
            .select_from(FaostatPredictionHistory)
            .where(owner_filters["faostat"])
        )
        weather_count = database_session.scalar(
            select(func.count())
            .select_from(WeatherLookupHistory)
            .where(owner_filters["weather"])
        )
        soil_report_count = (
            database_session.scalar(
                select(func.count())
                .select_from(SoilReport)
                .where(SoilReport.user_id == user_id)
            )
            if user_id is not None
            else 0
        )
        latest_weather = database_session.scalar(
            select(WeatherLookupHistory)
            .where(owner_filters["weather"])
            .order_by(WeatherLookupHistory.id.desc())
            .limit(1)
        )
        original_records = database_session.scalars(
            select(PredictionHistory)
            .where(owner_filters["prediction"])
            .order_by(PredictionHistory.id.desc())
            .limit(activity_limit)
        ).all()
        faostat_records = database_session.scalars(
            select(FaostatPredictionHistory)
            .where(owner_filters["faostat"])
            .order_by(FaostatPredictionHistory.id.desc())
            .limit(activity_limit)
        ).all()
        calendar_records = database_session.scalars(
            select(CropCalendarTask)
            .where(owner_filters["calendar"])
            .order_by(CropCalendarTask.id.desc())
            .limit(activity_limit)
        ).all()
        weather_records = database_session.scalars(
            select(WeatherLookupHistory)
            .where(owner_filters["weather"])
            .order_by(WeatherLookupHistory.id.desc())
            .limit(activity_limit)
        ).all()

    activity_rows = [
        {
            "activity_id": record.id,
            "created_at": record.created_at,
            "kind": "original_yield",
            "crop": record.crop,
            "area": record.area,
            "year": record.year,
            "yield_hg_per_ha": record.yield_hg_per_ha,
            "calendar_activity": None,
            "activity_date": None,
            "notes": None,
        }
        for record in original_records
    ]
    activity_rows.extend(
        {
            "activity_id": record.id,
            "created_at": record.created_at,
            "kind": "faostat_yield",
            "crop": record.crop,
            "area": record.area,
            "year": record.year,
            "yield_hg_per_ha": record.yield_hg_per_ha,
            "calendar_activity": None,
            "activity_date": None,
            "notes": None,
        }
        for record in faostat_records
    )
    activity_rows.extend(
        {
            "activity_id": record.id,
            "created_at": record.created_at,
            "kind": "calendar_task",
            "crop": record.crop,
            "area": None,
            "year": None,
            "yield_hg_per_ha": None,
            "calendar_activity": record.activity,
            "activity_date": record.activity_date,
            "notes": record.notes,
        }
        for record in calendar_records
    )
    activity_rows.extend(
        {
            "activity_id": record.id,
            "created_at": record.created_at,
            "kind": "weather_lookup",
            "crop": None,
            "area": record.location,
            "year": None,
            "yield_hg_per_ha": None,
            "calendar_activity": record.condition,
            "activity_date": record.observed_at,
            "notes": f"{record.temperature_c:g} °C · {record.source}",
        }
        for record in weather_records
    )
    activity_rows.sort(
        key=lambda activity: (
            activity["created_at"] is not None,
            activity["created_at"] or "",
            activity["activity_id"],
        ),
        reverse=True,
    )
    return {
        "yield_prediction_count": (original_count or 0) + (faostat_count or 0),
        "soil_report_count": soil_report_count or 0,
        "weather_lookup_count": weather_count or 0,
        "latest_weather": (
            {
                "location": latest_weather.location,
                "condition": latest_weather.condition,
                "temperature_c": latest_weather.temperature_c,
                "observed_at": latest_weather.observed_at,
                "source": latest_weather.source,
            }
            if latest_weather is not None
            else None
        ),
        "recent_activity": activity_rows[:activity_limit],
    }


def save_calendar_task(
    browser_id,
    activity_date,
    crop,
    activity,
    notes,
    user_id=None,
):
    record = CropCalendarTask(
        browser_id=browser_id,
        user_id=user_id,
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        activity_date=activity_date,
        crop=crop,
        activity=activity,
        notes=notes,
    )
    with _session_factory()() as database_session:
        database_session.add(record)
        database_session.commit()


def list_calendar_tasks(browser_id, start_date, end_date, user_id=None):
    with _session_factory()() as database_session:
        records = database_session.scalars(
            select(CropCalendarTask)
            .where(
                _owner_condition(CropCalendarTask, browser_id, user_id),
                CropCalendarTask.activity_date.between(start_date, end_date),
            )
            .order_by(CropCalendarTask.activity_date, CropCalendarTask.id)
        ).all()
    return [
        {
            "id": record.id,
            "activity_date": record.activity_date,
            "crop": record.crop,
            "activity": record.activity,
            "notes": record.notes,
        }
        for record in records
    ]


def delete_calendar_task(browser_id, task_id, user_id=None):
    with _session_factory()() as database_session:
        record = database_session.scalar(
            select(CropCalendarTask).where(
                _owner_condition(CropCalendarTask, browser_id, user_id),
                CropCalendarTask.id == task_id,
            )
        )
        if record is None:
            return False
        database_session.delete(record)
        database_session.commit()
        return True
