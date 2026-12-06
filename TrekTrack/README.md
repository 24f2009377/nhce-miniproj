# TREKTRACK — Live Trek Monitoring & Family Safety

Flask + SQLite trekking management application with Admin, Trek Staff, Customer and read-only Family views.

## Demo credentials

These accounts are for a local classroom demonstration only. The current project stores passwords in plaintext for the demo; never deploy these credentials or this configuration with real users.

| Role | Email | Password |
|---|---|---|
| Admin | admin@gmail.com | admin12345 |
| Trek staff | rahul@trek.com | staffdemo123 |
| Customer / trekker | amit@gmail.com | customer123 |
| Family viewer 1 | family@trek.com | familydemo123 |
| Family viewer 2 | family2@trek.com | familydemo123 |
| Family viewer 3 | family3@trek.com | familydemo123 |

All three family logins are read-only and are pre-authorized for the sample booking so you can open several family screens during the presentation. Normal family access remains booking-scoped and is granted by the customer invitation flow.

Set `TREKTRACK_DEMO_ADMIN_PASSWORD` before seeding to override the default admin password.

## First-time setup — Windows PowerShell

```powershell
cd TrekTrack
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt

```

Open http://127.0.0.1:5000.

python reset_demo_data.py
python create_initial_data.py
python run.py

python migrate_db.py

$env:TREKTRACK_DEMO_MODE = '1'

python create_initial_data.py
python run.py

## Start the demo next time

```powershell
cd TrekTrack
.\.venv\Scripts\Activate.ps1
$env:TREKTRACK_DEMO_MODE = '1'
python create_initial_data.py
python run.py
```

The seed script is repeatable: it keeps the same demo accounts, sample booking, family access and treks without decrementing capacity or creating duplicate booking grants each time.

## Reset demo activity

To reset tracking history, alerts, checkpoint visits and trek state for the named demo treks:

```powershell
cd TrekTrack
.\.venv\Scripts\Activate.ps1
$env:TREKTRACK_DEMO_MODE = '1'
python reset_demo_data.py
python create_initial_data.py
python run.py
```

This reset is scoped to the named demo treks and sample booking; it does not delete unrelated accounts or treks. Back up your database before running it.

## Four-window live walkthrough

Use separate browser profiles or Incognito windows so logins remain independent.

1. **Admin:** log in as `admin@gmail.com`; open **Safety operations** and keep the live map and alert area visible.
2. **Family:** log in using one of the family viewers; keep the staff map and checkpoint progress visible. Open additional family accounts in separate windows if you want to show multiple authorized viewers.
3. **Customer:** log in as `amit@gmail.com`; show the sample confirmed booking and family access.
4. **Staff:** log in as `rahul@trek.com`; open **My treks**.

From Staff:
- Click **Start simulated trek** to move the separate staff indicator along the seeded multi-waypoint route.
- Watch checkpoint progress update as the staff route reaches checkpoint coordinates.
- Click **Simulate customer leaving zone** to create a synthetic customer location outside the allowed corridor. This creates a geofence alert and admin notifications.
- Switch to Admin **Safety operations** to inspect, acknowledge or close the alert.
- Switch to a Family window to watch staff movement and checkpoint progress.
- Click **End trek** to close the session.

The staff location is sent through the normal authenticated location endpoint, so checkpoint detection and notifications use the app workflow. The customer deviation is clearly labelled synthetic and only available with demo mode enabled.

## Map data warning

The seeded coordinates are illustrative software-demo geometry—not verified hiking routes, trail GPX data or safe navigation instructions. Do not use the paths for real-world travel. Leaflet and OpenStreetMap tiles require internet access.

## Real GPS mode

Set demo mode off before startup:

```powershell
$env:TREKTRACK_DEMO_MODE = '0'
python run.py
```

Staff browser GPS requires permission and an open foreground page. Customer GPS is separate, opt-in and requires explicit consent. Family views receive staff location and checkpoint status only; they do not receive customer coordinates.

## Useful commands

```powershell
# Apply schema migration; creates a timestamped SQLite backup
python migrate_db.py

# Recreate missing demo fixtures safely
python create_initial_data.py

# Reset only seeded demo activity
python reset_demo_data.py

# Start server
python run.py

# Stop server
# Ctrl+C

# Leave virtual environment
deactivate
```

## Project and privacy notes

- Default local SQLite database: `instance/trek.db`.
- Migrations are additive and make a timestamped backup before changing an existing database.
- Demo password handling is intentionally simplified; replace with secure password hashing before production.
- Change the secret key and passwords before sharing a deployed instance.
- GPS coordinates and tracking history are sensitive. Implement retention and deletion policies before real use.
- No email provider is configured; family invitation links are displayed in the customer dashboard.
- Use HTTPS and a production WSGI server for deployment. `python run.py` is for local demonstration only.
