"""Back up an existing SQLite DB, then add TREKTRACK tables and route fields safely."""
from datetime import datetime
from pathlib import Path
import sqlite3

from run import app
from app.extensions import db
from app.models import Trek


with app.app_context():
    engine = db.engine
    if engine.dialect.name != "sqlite":
        raise SystemExit("This migration helper is for the configured SQLite database only.")
    raw_path = engine.url.database
    database = Path(raw_path)
    if not database.is_absolute():
        # Flask-SQLAlchemy resolves relative sqlite URIs under instance/.
        database = Path(app.instance_path) / database
    database.parent.mkdir(parents=True, exist_ok=True)
    if database.exists():
        backup_dir = Path("backups")
        backup_dir.mkdir(exist_ok=True)
        backup = backup_dir / f"trek-pre-trektrack-{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}.sqlite3"
        with sqlite3.connect(database) as source, sqlite3.connect(backup) as target:
            source.backup(target)
        print(f"Database backup created: {backup.resolve()}")
    else:
        print(f"No prior database found at {database}; a new database will be created.")
    # create_all only creates missing tables; it does not drop tables or alter existing columns.
    db.create_all()
    # Add checkpoint coordinates to existing installations without rebuilding the table.
    checkpoint_columns = {row[1] for row in db.session.execute(db.text("PRAGMA table_info(trek_checkpoint)")).all()}
    if "latitude" not in checkpoint_columns:
        db.session.execute(db.text("ALTER TABLE trek_checkpoint ADD COLUMN latitude FLOAT"))
    if "longitude" not in checkpoint_columns:
        db.session.execute(db.text("ALTER TABLE trek_checkpoint ADD COLUMN longitude FLOAT"))
    trek_columns = {row[1] for row in db.session.execute(db.text("PRAGMA table_info(trek)")).all()}
    for name, sql_type in (("start_place", "VARCHAR(240)"), ("start_latitude", "FLOAT"), ("start_longitude", "FLOAT"), ("end_place", "VARCHAR(240)"), ("end_latitude", "FLOAT"), ("end_longitude", "FLOAT")):
        if name not in trek_columns:
            db.session.execute(db.text(f"ALTER TABLE trek ADD COLUMN {name} {sql_type}"))
    geofence_columns = {row[1] for row in db.session.execute(db.text("PRAGMA table_info(geofence)")).all()}
    if "corridor_mode" not in geofence_columns:
        db.session.execute(db.text("ALTER TABLE geofence ADD COLUMN corridor_mode BOOLEAN NOT NULL DEFAULT 0"))
    duplicates = db.session.execute(db.text("SELECT user_id, trek_id, COUNT(*) FROM booking WHERE status IN ('Confirmed', 'Completed') GROUP BY user_id, trek_id HAVING COUNT(*) > 1")).all()
    if duplicates:
        raise SystemExit(f"Cannot add the active-booking uniqueness index until existing duplicate rows are reviewed: {duplicates!r}. Backup retained.")
    db.session.execute(db.text("CREATE UNIQUE INDEX IF NOT EXISTS uq_booking_one_active_user_trek ON booking(user_id, trek_id) WHERE status IN ('Confirmed', 'Completed')"))
    db.session.execute(db.update(Trek).where(Trek.status_2.in_(["Started", "Ongoing"])).values(status_2="In Progress"))
    db.session.execute(db.update(Trek).where(Trek.status == "Close").values(status="Closed"))
    db.session.execute(db.update(Trek).where(Trek.status_2 == "Completed", Trek.status == "Open").values(status="Closed"))
    db.session.commit()
    print("TREKTRACK tables are ready. Existing user, trek, booking, and staff-assignment rows were retained.")
