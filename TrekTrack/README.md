# TREKTRACK — Live Trek Monitoring and Family Safety

A Flask, Flask-Login, Flask-SQLAlchemy and SQLite trekking application with booking-specific family access, staff location sharing, checkpoints, notifications, customer-consented geofence monitoring and an admin safety console.

## Demo accounts

Run the seed script to create these accounts. These are **local classroom demo credentials only**; do not reuse them on a public deployment.

| Role | Email | Password | What to demonstrate |
|---|---|---|---|
| Admin | `admin@gmail.com` | `admin12345`* | Create/configure treks, monitor live locations and investigate alerts |
| Trek staff | `rahul@trek.com` | `staffdemo123` | Start/end a trek, share GPS or run simulated GPS movement |
| Trekker / customer | `amit@gmail.com` | `customer123` | Browse treks, view booking, invite family and see notifications |
| Family member | `family@trek.com` | `familydemo123` | View the shared booking, staff live location, checkpoints and notifications |

`* `admin12345` is the default admin password when `TREKTRACK_DEMO_ADMIN_PASSWORD` is not set. If you set that environment variable before seeding, use its value instead. The seed script is idempotent: it creates missing demo users but does not overwrite an existing account's password. It only converts the known demo accounts from the previous hashed-password version to the documented demo passwords. If an account already exists with a different plaintext password, use that existing password or reset it in your local demo database.

## Quick start (Windows PowerShell)

From the `TrekTrack` directory:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python migrate_db.py
python create_initial_data.py
$env:TREKTRACK_DEMO_MODE = '1'
python run.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000).

The database defaults to `instance/trek.db`. The migration creates a timestamped backup before modifying an existing database. The seed creates a sample **Kudremukh Trek** booking shared with the family demo account, and preconfigures an illustrative route plus two checkpoint coordinates. No manual route setup is needed for the simulated GPS walkthrough.

## Live simulation — no phone or GPS needed

1. Keep the server running with `TREKTRACK_DEMO_MODE=1`.
2. Open four separate browser profiles/incognito windows so each role can stay signed in:
   - **Admin:** `admin@gmail.com` / `admin12345` → open **Safety operations**.
   - **Family:** `family@trek.com` / `familydemo123` → keep the shared trek map open.
   - **Customer:** `amit@gmail.com` / `customer123` → show the confirmed booking and family access.
   - **Staff:** `rahul@trek.com` / `staffdemo123` → open **My treks**.
3. In the Staff window click **Start simulated trek**.
4. Watch the simulated staff marker move along the seeded route. Checkpoint visits are recorded by the normal location endpoint, and in-app notifications are created for the customer and authorized family account.
5. Watch the Admin safety map and Family map refresh automatically. The staff page labels the feed as **SIMULATED GPS**.
6. Let the short simulation complete, or click **Stop simulation**. Click **End trek** when you want to close the active sharing session.

The simulation sends a sequence of location points through the same authenticated endpoint used by real staff GPS. It exercises the actual tracking, checkpoint and notification workflow rather than merely animating a marker in the browser. The seeded route coordinates are illustrative software-demo points near the Kudremukh area, **not a verified trail and not for real-world navigation**.

If the demo-mode controls do not appear, stop the server with `Ctrl+C`, set `$env:TREKTRACK_DEMO_MODE = '1'`, then restart `python run.py`. The environment variable must be set before startup.

## Real GPS mode

Leave `TREKTRACK_DEMO_MODE` unset (or set it to `0`) to use browser GPS. Staff must allow location access and use localhost or HTTPS. Location updates are foreground-only; a suspended or closed browser may pause them. Customer GPS is optional, separate from staff GPS, and requires explicit consent.

## Features

- Customer trek browsing, booking, booking history, staff assignment and admin operations.
- Booking-scoped family invitations with single-use random tokens stored as SHA-256 digests, seven-day expiry and revocation.
- Staff GPS updates visible only to the assigned trek's authorized family members and admins. Family endpoints never return customer coordinates.
- Checkpoint visits create one record and in-app notifications for active bookings and authorized family members.
- Admin trek setup with route endpoints, ordered checkpoint pins and a permitted route corridor.
- Staff start/end controls; checkpoint arrivals are detected automatically from location updates.
- Customer GPS monitoring begins only after explicit consent during an active trek with a configured corridor.
- Admin Safety operations page shows in-progress treks, staff paths, customer deviation alerts and recent checkpoint arrivals.
- State-changing forms and JSON endpoints require CSRF tokens. Server routes check role, booking ownership, family access and assigned-staff ownership.
- Trek cancellation retains booking history. Migration backs up an existing SQLite file before adding tables.

## Security and privacy notes

- **Demo passwords:** This local classroom version intentionally stores demo passwords in readable plaintext so they can be inspected in SQLite. Never deploy this configuration with real accounts or real user data. Replace it with password hashing before production.
- Change demo passwords and the secret key before sharing a deployed instance.
- Staff and customer GPS histories are stored separately. This version does not automatically delete old location history; define and implement a retention policy before real use.
- Customer coordinates and admin alert locations are sensitive. Do not use real customer data in a public demo.
- Browser GPS is foreground-only and depends on user permission. TREKTRACK does not claim background tracking.
- No outbound email provider is configured. Family invitations are shown as copyable links in the customer dashboard.
- Leaflet/OpenStreetMap tiles and place search need a network connection.
- Run behind HTTPS with a production WSGI server for deployment. `python run.py` is for local demonstration.

## Database migration

`migrate_db.py` backs up the configured SQLite database before applying additive schema changes. It creates missing tables and indexes without dropping existing tables, normalizes legacy trek status values, and stops for review if duplicate active bookings are found.
