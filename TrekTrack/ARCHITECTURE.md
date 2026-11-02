# TREKTRACK architecture and data model

## Application structure

- app/auth: customer and staff registration, login and plaintext demo-password verification (with compatibility for existing hashed rows).
- app/admin: administrative dashboard, account status, trek management and retained trek cancellation.
- app/staff: assigned trek management, booking operations and profile.
- app/user: trek browsing, booking, customer dashboard and profile.
- app/family: booking-scoped invitation, acceptance, access and revocation.
- app/safety: staff/customer tracking endpoints, geofence checks, checkpoint workflows, notifications and safety administration.
- app/models.py: SQLAlchemy schema.
- migrate_db.py: SQLite backup plus additive table/index/route-field setup and legacy status normalization.

## Tables and relationships

The original user, trek, and booking tables remain. New tables are additive:

| Table | Relationship and purpose |
|---|---|
| family_invitation | One invitation belongs to a booking. Stores invited email, SHA-256 token digest, expiry and lifecycle timestamps. |
| family_access | Links a family-role user to one booking. Unique per booking/account; revocation timestamps remove access. |
| staff_tracking_session | A staff member's explicit sharing period for an assigned trek. |
| staff_location | Timestamped GPS samples attached to a staff tracking session, trek and staff account. |
| trek_checkpoint | Ordered checkpoint belonging to one trek, with optional legacy-safe latitude/longitude coordinates for map placement. Sequence is unique within a trek. |
| checkpoint_visit | One arrival per checkpoint, including staff and server arrival timestamp. |
| notification | User recipient, booking, title/message, created/read timestamps, optional checkpoint visit for deduplication. |
| geofence | At most one permitted corridor per trek: route radius and active state. Centre fields are retained for legacy database compatibility. |
| customer_tracking_session | Per-booking customer consent and active foreground tracking period. |
| customer_location | Timestamped customer GPS samples, stored separately from staff coordinates. |
| geofence_alert | Booking, customer, trek, violating coordinate, distance, detection time and admin investigation state. |

The booking table has a partial unique index preventing more than one Confirmed or Completed booking per customer and trek while still allowing a customer to cancel and rebook.

## Authorization boundaries

- Staff location writes require the signed-in staff account to be assigned to the trek and have an active sharing session.
- Family location reads require a live family_access row for the exact booking and return only the assigned staff's latest sample.
- Family pages and APIs never query or serialize customer_location.
- Customer writes require ownership of the exact booking, an active booking, an active geofence and explicit consent at tracking start.
- Geofence alerts and reported customer coordinates are served only from administrator routes.
- Checkpoint completion requires assigned staff ownership. Checkpoint visits and their notifications are unique/deduplicated.
- State-changing requests require a CSRF token, including JSON location requests via X-CSRF-Token.

## Migration and data preservation

The supplied ZIP had no SQLite database file, so the original uploaded database rows could not be examined. migrate_db.py backs up the configured SQLite file first if it exists, then creates missing tables, adds nullable route/checkpoint coordinate columns and the corridor-mode flag, and creates the booking partial index without dropping or rebuilding existing tables. Existing checkpoints and treks are kept with no guessed coordinates until an admin searches for route endpoints and places checkpoint pins. It also normalizes legacy status labels and closes treks already marked completed. Existing duplicate active bookings cause migration to stop with a review message instead of deleting records.

SQLite foreign-key enforcement is enabled on application connections. New records use explicit cascade/restrict behavior. Trek deletion has been changed to cancellation so historical bookings remain.

## Known first-version limits

- Invitations are not emailed because no mail service credentials/provider were supplied. The customer gets a one-time link to share with the invited email.
- Browser GPS requires permission and HTTPS (localhost is allowed by modern browsers). It is foreground tracking and may pause when a browser is suspended or closed.
- Location history retention is documented but automated deletion is not implemented.
- Leaflet and OpenStreetMap public tile services require network access.
- The app is intended for a demonstrable local project. Production deployment needs HTTPS, a strong secret key, operational backups, an email delivery provider and a defined GPS retention policy.
