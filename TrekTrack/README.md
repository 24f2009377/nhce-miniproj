# TREKTRACK — Live Trek Monitoring & Family Safety

Flask + SQLite trekking management application with Admin, Trek Staff, Customer and read-only Family views.

## 1. Demo logins

All accounts below are local classroom-demo accounts only. Do not deploy these passwords or the current plaintext-password demo configuration.

| Role | Email | Password |
|---|---|---|
| Admin | admin@gmail.com | admin12345 |
| Trek staff | rahul@trek.com | staffdemo123 |
| Customer / trekker | amit@gmail.com | customer123 |
| Family viewer 1 | family@trek.com | familydemo123 |
| Family viewer 2 | family2@trek.com | familydemo123 |
| Family viewer 3 | family3@trek.com | familydemo123 |

Each family login is read-only and is explicitly granted access to the seeded sample booking. These accounts are only for the demo booking. A real family user must be invited by a customer and can only view the booking they were granted access to.

Set `TREKTRACK_DEMO_ADMIN_PASSWORD` before seeding to override the admin password. The default is `admin12345`.

## 2. First-time setup (Windows PowerShell)

Open PowerShell and enter the project folder:

```powershell
cd TrekTrack
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python migrate_db.py
$env:TREKTRACK_DEMO_MODE = '1'
python create_initial_data.py
python run.py
```

Open http://127.0.0.1:5000

## 3. Every subsequent demo startup

When the database has already been migrated and seeded:

```powershell
cd TrekTrack
.\.venv\Scripts\Activate.ps1
$env:TREKTRACK_DEMO_MODE = '1'
python create_initial_data.py
python run.py
```

The seed is repeatable and does not decrement sample trek capacity or create duplicate bookings/access grants on every run. It recreates missing demo users and seed data. It does not delete or reset unrelated accounts or treks.

## 4. Reset the demo data

To restore a clean demo dataset (only the seeded demo records) without deleting other app users/treks, run:

```powershell
cd TrekTrack
.\.venv\Scripts\Activate.ps1
$env:TREKTRACK_DEMO_MODE = '1'
python reset_demo_data.py
python run.py
```

The reset command is intended for a local classroom database. It clears demo tracking sessions, locations, checkpoint visits and geofence alerts for the seeded booking/treks, resets the seeded treks to Scheduled/Open, reopens the sample booking, and reseeds family grants. Back up your database before using it on a database containing important data.

## 5. Four-window presentation flow

Use separate browser profiles or Incognito windows so the role sessions do not overwrite one another.

1. **Admin** — sign in as `admin@gmail.com`, open **Safety operations**. Leave the live map and alert panel visible.
2. **Family** — sign in using any of the three family accounts. Keep the shared trek map and checkpoint progress visible.
3. **Customer** — sign in as `amit@gmail.com`. Show the confirmed booking and family access.
4. **Staff** — sign in as `rahul@trek.com`, open **My treks**.

From the Staff window:

- Click **Start simulated trek**. The staff marker follows the multi-waypoint demo route using frequent location updates.
- Watch the checkpoint progress update as the simulated staff movement reaches checkpoint coordinates.
- Click **Simulate customer leaving zone**. This sends an explicitly synthetic customer location beyond the permitted route corridor, creates a geofence alert, and notifies every active admin.
- Switch to Admin **Safety operations** to acknowledge or close the alert.
- Switch to a Family window to see staff movement and checkpoint progress.
- Click **End trek** after the walkthrough.

The moving staff indicator is a distinct circular marker; checkpoint and route endpoint symbols remain separate map features. Movement uses interpolated short steps to look smoother than jumping between a few large points.

## 6. Demo route and location notes

The seeded trail points are illustrative coordinates generated for demonstrating map rendering, checkpoint detection, live updates and geofence calculations. They are **not verified hiking tracks and must never be used for real navigation**. Leaflet map tiles come from OpenStreetMap and require internet access.

## 7. Real GPS mode

To use staff browser GPS instead of the simulator, set demo mode to zero or leave it unset:

```powershell
$env:TREKTRACK_DEMO_MODE = '0'
python run.py
```

The staff browser must grant location permission and remain open in the foreground. The application does not claim background tracking. Customer tracking is separate and requires explicit consent during an active trek. Family accounts only receive staff location and checkpoint progress for bookings they are authorized to view; they never receive customer GPS coordinates.

## 8. Useful commands

```powershell
# Start app
python run.py

# Recreate any missing demo fixtures (safe to repeat)
python create_initial_data.py

# Apply schema migration (makes a backup of an existing SQLite database)
python migrate_db.py

# Stop app
# Press Ctrl+C in the server terminal

# Leave the virtual environment
deactivate
```

## 9. Project notes and safety

- Default local database: `instance/trek.db`.
- Migration is additive and creates a timestamped database backup before applying schema changes.
- Demo credentials are intentionally simple for evaluation. The project currently supports plaintext demo passwords; replace this with secure password hashing before any real deployment.
- Change the secret key and credentials before sharing a deployed instance.
- Location history is sensitive data. Add a retention policy before real use.
- No outbound email service is configured; family invitations are displayed as copyable links.
- Use HTTPS and a production WSGI server for deployment. `python run.py` is for local demonstration only.
