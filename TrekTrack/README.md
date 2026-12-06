# TREKTRACK — Live Trek Monitoring and Family Safety

A Flask, Flask-Login, Flask-SQLAlchemy and SQLite trekking application with booking-specific family access, staff location sharing, checkpoints, notifications, customer-consented geofence monitoring and an admin safety console.

## Demo accounts

Run the seed script (see setup below) to create these accounts. These are **local classroom demo credentials only**; do not reuse them on a public deployment.

| Role | Email | Password | What to demonstrate |
|---|---|---|---|
| Admin | `admin@gmail.com` | `admin12345`* | Create/configure treks, routes, checkpoints, monitor live locations and investigate alerts |
| Trek staff | `rahul@trek.com` | `staffdemo123` | Start/end a trek, share GPS or run simulated GPS movement |
| Trekker / customer | `amit@gmail.com` | `customer123` | Browse and book treks, invite family, view checkpoint notifications, optionally consent to GPS |
| Family member | `family@trek.com` | `familydemo123` | View the shared booking, staff live location, checkpoint progress and notifications |

`* `admin12345` is the default admin password when `TREKTRACK_DEMO_ADMIN_PASSWORD` is not set. If you set that environment variable before seeding, use its value instead. The seed script is idempotent: it creates missing demo users but does not overwrite an existing account's password. If an account already exists with a different password, use that existing password or reset it in your local demo database.

## Quick start (Windows PowerShell)

From the `TrekTrack` directory:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python migrate_db.py
python create_initial_data.py
python run.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000).

The database defaults to `instance/trek.db`. The migration creates a timestamped backup before modifying an existing database. The seed data creates a sample **Kudremukh Trek** booking shared with the family demo account.

## One-command live simulation

You do not need a phone, GPS permission or to walk around to demonstrate live movement. TREKTRACK already has a simulated staff GPS mode that sends coordinates through the same authenticated location endpoint used by real GPS updates. The normal admin map, family map, checkpoint logic and notification pipeline receive those updates.

In PowerShell, enable demo mode **before starting the server**:

```powershell
$env:TREKTRACK_DEMO_MODE = '1'
python run.py
```

If the server is already running, stop it with `Ctrl+C` and restart it after setting the variable. Demo mode adds the **Start simulated trek** control to the staff trek page. It moves along the saved route, posts a sequence of location updates and automatically triggers checkpoint arrival when a checkpoint is reached. The simulation is deliberately labelled as simulated GPS.

### Configure a route once

1. Sign in as Admin.
2. Open **Treks & routes** and edit the seeded Kudremukh Trek (or create a trek).
3. Set a valid start and end place using the map/place search.
4. Add checkpoint pins in the order they should be visited. The demo seed includes two checkpoint names, but they need map coordinates configured.
5. Save the route and permitted corridor radius.
6. Sign in as Trek staff, open **My treks**, and start **Simulated trek**.

The simulator requires at least two saved route points. The blue line is a visual connector between waypoints, not a terrain-verified hiking path.

### Recommended four-role presentation flow

Use separate browser profiles/incognito windows so the four accounts stay signed in independently.

1. **Admin window:** Open **Safety operations**. Keep the live map, active treks, checkpoint events and alerts visible.
2. **Family window:** Sign in as `family@trek.com`. Open the shared Kudremukh booking. The map refreshes staff location automatically and the checkpoint list updates as the simulation reaches pins.
3. **Customer window:** Sign in as `amit@gmail.com`. Show the booking, family access and checkpoint notifications. Customer GPS is optional and requires explicit consent; it is separate from staff GPS.
4. **Staff window:** Sign in as `rahul@trek.com`, open **My treks**, and click **Start simulated trek**. Watch the marker move on the staff, admin and family maps. Stop the simulation or let it complete, then use **End trek** to stop sharing.

The simulation moves through each segment in short steps, so the full route can take a little while. Keep the admin and family pages open while it runs.

## Real GPS mode

Leave `TREKTRACK_DEMO_MODE` unset (or set it to `0`) to use browser GPS. Staff must allow location access and use localhost or HTTPS. Location updates are foreground-only; a suspended or closed browser may pause them. The customer GPS workflow is optional and consent-based.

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
