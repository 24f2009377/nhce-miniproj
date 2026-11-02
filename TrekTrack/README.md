# TREKTRACK — Live Trek Monitoring and Family Safety

A Flask, Flask-Login, Flask-SQLAlchemy and SQLite trekking app upgraded with booking-specific family access, staff location sharing, checkpoints, notifications, customer-consented geofence monitoring and admin alert handling.

## Features

- Existing customer browsing, booking, booking history, staff assignment and admin operations.
- Passwords are intentionally stored as readable plaintext for this local college demo, so they can be inspected in SQLite. Do not deploy this configuration with real accounts.
- Family invites are scoped to one booking, use single-use random tokens stored as SHA-256 digests, expire after seven days and can be revoked by the customer.
- Staff GPS updates are available to the assigned trek's authorized family members and admins only. Family endpoints never return customer coordinates.
- Checkpoint visits create one record and in-app notifications for active bookings and their authorized family members.
- Trek setup is completed in one creation form: search/select endpoints, place checkpoint pins, and set the permitted radius around the connector line.
- The blue trek line connects the selected start, checkpoints in order, and end. Admin, staff, customer, and family maps use the same saved line; customer geofence checks use it too.
- Staff have one Start trek and one End trek control. Starting requests GPS and shares the path; checkpoint arrivals are recorded automatically when an accurate GPS fix reaches the next checkpoint.
- Customer GPS starts only after explicit consent during an active trek with a configured route corridor. The browser reports in the foreground; a suspended or closed browser may stop updates. Missing updates never create a geofence alert.
- The Safety operations page shows all in-progress treks together, live staff paths, customer deviation alerts, and recent checkpoint arrivals. Admins can acknowledge and close alerts and record investigation notes there.
- All state-changing forms and JSON endpoints require a session CSRF token. Server routes check role, booking ownership, family access, and assigned staff ownership.
- Trek cancellation retains booking history. The migration script backs up an existing SQLite file before adding the new tables.

## Setup (Windows PowerShell)

From this folder:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Optionally set a development secret and a custom demo admin password. If the secret is omitted, the app creates a random local key in the ignored `instance/` folder and reuses it across restarts:

```powershell
$env:TREKTRACK_SECRET_KEY = [Convert]::ToBase64String([Security.Cryptography.RandomNumberGenerator]::GetBytes(48))
$env:TREKTRACK_DEMO_ADMIN_PASSWORD = 'choose-a-local-demo-password'
```

Create or safely upgrade the database, then add idempotent demo data. The migration backs up an existing SQLite DB and adds route, checkpoint, and routed-geometry columns without deleting existing trek or checkpoint rows:

```powershell
python migrate_db.py
python create_initial_data.py
python run.py
```

Run automated access-control and safety-flow checks with `python -m unittest discover -s tests -v`.

Open <http://127.0.0.1:5000>. Browser geolocation works on localhost in modern browsers; deployed use requires HTTPS. Change the development secret before deployment and set `TREKTRACK_HTTPS=1` behind HTTPS so session cookies use the Secure flag.

For a classroom-only simulated staff trek, enable the explicit demo controls before starting the app:

```powershell
$env:TREKTRACK_DEMO_MODE = '1'
python run.py
```

The staff page then offers **Start simulated trek**. It sends labeled simulated coordinates through the normal staff location endpoint; it does not require browser GPS. Customer and authorized family notification lists refresh automatically, while the admin Safety operations page shows checkpoint arrivals. Leave this flag off outside the local demo.

The database defaults to `instance/trek.db`. Override it with `DATABASE_URL`, for example `sqlite:///trek.db`. `migrate_db.py` prints the resolved database location and writes a timestamped backup under `backups/` when a database already exists. Keep the backup outside the deployment host as well.

## Development demo accounts

The seed is idempotent and does not overwrite existing accounts. It converts only seeded accounts from the previous hashed-password version to their demo passwords and pre-shares the sample booking with a family account. On a fresh database:

- Admin: `admin@gmail.com`; password is `TREKTRACK_DEMO_ADMIN_PASSWORD`, or `admin12345` if unset.
- Staff: `rahul@trek.com` / `staffdemo123`.
- Customer: `amit@gmail.com` / `customer123`.
- Family: `family@trek.com` / `familydemo123` (already linked to Amit's sample booking).

Change demo passwords before sharing a deployed instance. Family accounts are created by accepting booking invitations.

## Demonstration flow

1. Sign in as admin and create a trek. Search for the start and end places and select the matching result. Click **Add checkpoint pins** and click the map in the order the group will visit them. A blue line connects the selected points automatically. Set the allowed distance and create the trek.
2. Sign in as the seeded customer. From the dashboard invite a family email. For this demo, no outbound email service is configured: the one-time invitation link is shown to the booking owner to copy and share with that invitee. It expires after seven days.
3. The invitee opens the link and creates a separate family login. The family dashboard only shows bookings with active permission, checkpoint updates and staff location while sharing is active.
4. Sign in as the assigned staff member, open **Treks**, allow browser location, and press **Start trek**. Admin and family maps show the route, checkpoint pins and the staff GPS path. Checkpoints are recorded automatically as staff reaches them. Press **End trek** to stop sharing and complete the trek.
5. During an in-progress trek, a customer can explicitly consent to share GPS. Locations farther from the route than the configured radius create an admin alert; returning inside resolves the continuous breach. Admins investigate alerts and monitor checkpoint arrivals at **Safety operations**.

## Data and privacy notes

- Staff and customer GPS histories are stored separately with server timestamps and coordinate validation. This first version does not include automatic retention deletion; remove old location rows under an approved retention policy.
- Admin alert coordinates are sensitive. The map link opens OpenStreetMap in a new tab. Avoid using real customer data in a public demo.
- Leaflet and OpenStreetMap maps/place search use public services, so a network connection is needed. Place search is user-triggered (not autocomplete) and rate-limited/cached to respect the public geocoder's usage policy.
- The blue line is a visual connector between waypoints. It does not follow terrain or verify that paths between points are walkable; staff should confirm the trek path.
- Browser geolocation is foreground-only and depends on user permission and device availability. TREKTRACK does not claim background tracking.
- There is no outbound email provider configured. Invitation delivery is a copyable link in the customer dashboard; add a verified mail provider before real deployment.
- Run behind HTTPS with a production WSGI server for deployment; `python run.py` is for local demonstration.

## Database migration behavior

`migrate_db.py` makes a timestamped SQLite backup before applying changes, then uses SQLAlchemy `create_all()` to add missing tables without dropping or recreating existing tables. It maps legacy trek progress values `Started` / `Ongoing` to `In Progress`, maps `Close` to `Closed`, and closes treks already marked completed. Review and preserve the generated backup before production use.
