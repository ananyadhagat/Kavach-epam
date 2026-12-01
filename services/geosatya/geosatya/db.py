
from pathlib import Path

from sqlalchemy import Engine, create_engine, event, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from geosatya.models import Base


def make_engine(database_url: str) -> Engine:
    kwargs: dict = {}

    if database_url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        db_path = database_url.split("///", 1)[-1]

        if db_path and db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    engine = create_engine(database_url, **kwargs)

    if database_url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _enable_foreign_keys(dbapi_connection, _record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


def init_schema(engine: Engine) -> None:
    """Create missing tables and safely upgrade existing tables.

    Existing data is preserved. Missing nullable columns are added, existing
    worker coordinates are backfilled with H3 cells, and the H3 lookup index
    is created for both new and existing databases.
    """
    import geosatya.platform_models  # noqa: F401

    Base.metadata.create_all(engine)
    add_missing_columns(engine)
    backfill_worker_h3_cells(engine)

    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS "
                "ux_users_login_id ON users (login_id)"
            )
        )

        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS "
                "ix_worker_profiles_h3_cell "
                "ON worker_profiles (last_h3_cell)"
            )
        )


def add_missing_columns(engine: Engine) -> list[str]:
    """Add missing nullable columns without dropping or rewriting data."""
    added = []
    inspector = inspect(engine)

    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if not inspector.has_table(table.name):
                continue

            existing = {
                column["name"]
                for column in inspector.get_columns(table.name)
            }

            for column in table.columns:
                if column.name in existing or not column.nullable:
                    continue

                kind = column.type.compile(dialect=engine.dialect)

                conn.execute(
                    text(
                        f'ALTER TABLE "{table.name}" '
                        f'ADD COLUMN "{column.name}" {kind}'
                    )
                )

                added.append(f"{table.name}.{column.name}")

    return added


def backfill_worker_h3_cells(engine: Engine) -> int:
    """Populate missing H3 cells from existing worker coordinates.

    Invalid or incomplete coordinates are skipped. Existing H3 values are
    never overwritten.
    """
    from geosatya.dispatch.spatial_index import cell_for_location

    updated = 0

    with engine.begin() as conn:
        if not inspect(engine).has_table("worker_profiles"):
            return updated

        workers = conn.execute(
            text(
                """
                SELECT user_id, last_latitude, last_longitude
                FROM worker_profiles
                WHERE last_h3_cell IS NULL
                  AND last_latitude IS NOT NULL
                  AND last_longitude IS NOT NULL
                """
            )
        ).mappings()

        for worker in workers:
            try:
                h3_cell = cell_for_location(
                    worker["last_latitude"],
                    worker["last_longitude"],
                )
            except (TypeError, ValueError):
                continue

            result = conn.execute(
                text(
                    """
                    UPDATE worker_profiles
                    SET last_h3_cell = :h3_cell
                    WHERE user_id = :user_id
                      AND last_h3_cell IS NULL
                    """
                ),
                {
                    "h3_cell": h3_cell,
                    "user_id": worker["user_id"],
                },
            )

            updated += result.rowcount or 0

    return updated


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)
