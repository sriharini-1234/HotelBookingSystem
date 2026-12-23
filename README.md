# Two guests, one room — Hotel Booking System
Sriharini Chennu · T00018 · Batch 1 · Application Development

A hotel-chain reservation demo with one central booking API and a PostgreSQL database invariant that prevents two confirmed bookings for overlapping dates of the same room.

## Quick start (Windows / macOS / Linux)
Install and start Docker Desktop. Extract this ZIP, open a terminal in the extracted HotelBookingSystem directory, and run:

```bash
# Windows PowerShell
Copy-Item .env.example .env
# macOS/Linux
cp .env.example .env
# Edit .env and replace ADMIN_PASSWORD with a unique password of at least 8 characters.
docker compose up --build
```

Wait until services are healthy. Open:
- React frontend: http://localhost:5174
- FastAPI Swagger documentation: http://localhost:8001/docs
- Database health: http://localhost:8001/api/health

Sign in with the initial admin account for staff access, or choose **Create a customer account** to register as a guest. Customers can browse rooms, create website reservations, view their own bookings, and cancel their own reservations. Staff accounts remain separate; the initial admin account is created the first time the backend starts, and admins can create receptionist accounts from **Staff access**. Admin passwords are bootstrapped from `.env` only when the admin account is first created. Admins can open **Channel demo** and send simultaneous website, front-desk, and travel-site booking requests for the same room and dates. The winning request creates a real demo booking in the local database; cancel it from **Booking history** after the demonstration to release the room. A confirmed booking or cancellation pushes an immediate availability refresh to connected screens. A 30-second polling fallback is used if the WebSocket disconnects. If a stale screen submits a conflicting booking, the database still rejects it with HTTP 409: Room just taken.

### Local admin login
- Username: `admin`
- Password: use the `ADMIN_PASSWORD` value in the project-root `.env` file.

The `.env` file is local and excluded from Git; do not copy the password into this README or commit it. The initial admin password comes from `.env` when the account is first created. After changing it in the app, the database password is authoritative; the `.env` value is only used to bootstrap a fresh database.

Stop services with `docker compose down`. Data remains in the local Docker volume. **Only for resetting demo data**, use `docker compose down -v` (deletes all database data in that volume), then start again.

## Manual setup (without Docker)
Install Python 3.11+ (3.12 recommended), Node.js 20.19+ or 22.12+, and PostgreSQL 16. Create a development database/user with permission to create the btree_gist extension (ask a DBA if needed). Default sample credentials: user hotel, password hotel_demo_password, database hotel. Do not use these for public deployment.

In the backend folder:

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

Set DATABASE_URL if your PostgreSQL credentials differ:
- PowerShell: `$env:DATABASE_URL="postgresql+psycopg://USER:PASSWORD@localhost:5432/DB"`
- macOS/Linux: `export DATABASE_URL="postgresql+psycopg://USER:PASSWORD@localhost:5432/DB"`

Then:
```bash
python init_db.py
python -m uvicorn app.main:app --reload
```

Set `ADMIN_USERNAME` and a unique `ADMIN_PASSWORD` (at least 8 characters) in the environment before starting the backend. The backend creates its first admin account on startup; later restarts do not reset existing account passwords.

In a second terminal, from frontend:
```bash
npm install
npm run dev
```
If needed, copy frontend/.env.example to frontend/.env and set VITE_API_URL to the backend base URL. The Docker setup uses host port 8001 for the API, 5174 for the frontend, and 5433 for PostgreSQL so it can run alongside other local services. CORS_ORIGINS is configurable on the backend. For production frontend builds, run npm run build.

## Vercel production deployment
Deploy the frontend and backend as separate Vercel projects. Set the frontend project's **Root Directory** to `frontend`; its build command is `npm run build` and its output directory is `dist`. The `frontend/vercel.json` rewrite proxies `/api/*` requests to the backend project so browser API calls remain same-origin.

Set these Production environment variables in the frontend project:
- `VITE_API_URL=/api`

Set these Production environment variables in the backend project:
- `DATABASE_URL`: the Neon pooled connection string
- `ADMIN_USERNAME`: the initial administrator username
- `ADMIN_PASSWORD`: a unique password of at least eight characters
- `COOKIE_SECURE=true`
- `CORS_ORIGINS`: include the frontend's exact HTTPS origin and any local development origins that are needed

Do not commit database connection strings or passwords. Redeploy the relevant project after changing its environment variables. The API's `SameSite=Lax` session cookie works with the same-origin rewrite; direct cross-origin frontend-to-backend requests require additional cookie and CORS configuration. Vercel WebSockets can disconnect when a function reaches its duration limit, and the in-memory connection manager does not broadcast across function instances. The client reconnects and polls availability every 30 seconds; guaranteed cross-instance fan-out requires a shared event broker.

## Technical architecture
React (Vite, CSS, fetch and WebSockets) → FastAPI (Python, Pydantic) → SQLAlchemy / psycopg → PostgreSQL.
Staff and customers use 12-hour HttpOnly sessions. Customers can self-register; customer bookings are linked to their account, and the API limits customers to viewing and cancelling their own reservations. Admins can create receptionist accounts. Booking and cancellation events are pushed to connected clients, with 30-second polling as a fallback. The admin-only channel simulator fires concurrent requests from the three example channels through the same booking API; the successful demo reservation persists until cancelled. The in-memory WebSocket manager is intended for this single-backend demo; a multi-instance deployment needs a shared event broker such as Redis or PostgreSQL notifications.

The booking API does not perform a separate availability check followed by an unprotected save. INSERT runs inside a single transaction. A PostgreSQL exclusion constraint combines room_id equality with overlapping half-open time ranges, restricted to confirmed bookings. Concurrent writers wait on the conflicting constraint; only one can commit for an overlapping room/time. SQLSTATE 23P01 maps to HTTP 409. Adjacent reservations are allowed when one ends exactly as the next begins. Cancellation changes status and releases the room time. The database protects data even against direct overlapping SQL inserts using the same table and constraint.

Guests can book either an overnight stay or day use. Overnight bookings keep the existing check-in/check-out date behavior. Day-use bookings are for one calendar day, with selectable local hotel times between 09:00 and 17:00 and a minimum duration of one hour. Day-use intervals are half-open, so a booking ending at 11:00 does not conflict with one starting at 11:00. Day use and overnight stays use the same database overlap rule.

## API
| Method | Endpoint | Purpose |
|---|---|---|
| GET | /api/health | Database connectivity |
| POST | /api/auth/login | Sign in and create a session |
| POST | /api/auth/register | Create a customer account and sign in |
| POST | /api/auth/change-password | Change the signed-in user’s password |
| GET | /api/auth/me | Current signed-in user |
| POST | /api/auth/logout | End the current session |
| GET / POST | /api/users | List staff / create receptionist (admin only) |
| GET | /api/rooms?check_in=2027-01-15&check_out=2027-01-17 | Overnight availability (signed in) |
| GET | /api/rooms?check_in=2027-01-15&check_out=2027-01-15&check_in_time=09:00&check_out_time=11:00 | Day-use availability (signed in) |
| POST | /api/bookings | Create staff booking (signed in as staff) |
| POST | /api/customer/bookings | Create website booking for the signed-in customer |
| GET | /api/bookings | Staff: latest 200 bookings; customer: own bookings only |
| PATCH | /api/bookings/1/cancel | Staff: cancel any booking; customer: cancel own booking only |
| WebSocket | /api/ws | Authenticated booking-change events |

Booking-history filters can be combined. `stay_start` and `stay_end` return reservations whose stay overlaps the chosen half-open date range; `channel` and `status` narrow results, and `search` matches guest names or booking numbers. The dashboard totals reflect the filtered rows.

Customer registration accepts `username`, `display_name`, and a password of at least eight characters. Customer booking requests accept `room_id`, `check_in`, and `check_out`; day-use requests also provide `check_in_time` and `check_out_time` on the same date. The server sets the guest name and website channel from the authenticated account. Day-use times use the hotel's local clock; this demo has one hotel and does not configure property time zones.

Sample POST body:
```json
{"room_id":1,"guest_name":"Demo Guest","check_in":"2027-01-15","check_out":"2027-01-17","channel":"front_desk"}
```
Sample day-use request:
```json
{"room_id":1,"guest_name":"Day Guest","check_in":"2027-01-15","check_out":"2027-01-15","check_in_time":"09:00","check_out_time":"11:00","channel":"front_desk"}
```
Possible responses: 201 success; 409 overlapping booking; 404 unknown room; 422 invalid request.

## Test proof (run against your local demo only)
Start the stack first. In the backend folder create/activate a Python virtual environment and install requirements as described above, then:
```bash
python tests/validation_test.py
python tests/concurrency_demo.py
```
The concurrency script uses the same 100-request burst payload pattern (website, front desk and travel site channels). It creates a separate temporary test room in the configured PostgreSQL instance, checks the database record count, verifies the direct SQL constraint, tests partial overlaps, adjacent dates, day-use overlap/adjacency, invalid dates, and cancellation/rebooking, then deletes only its test data. Do not run against a live guest database.

Old flow: intentionally synchronized in-process FastAPI simulation of a vulnerable check-then-save design, forcing the race window (not a measurement of the client's original system).
New flow: actual HTTP requests against the new running API and PostgreSQL.

Expected comparison:
| Scenario | Successful (201) | Rejected (409) | Extra confirmed overlapping bookings |
|---|---:|---:|---:|
| Old flow simulation | 100 | 0 | 99 |
| New API target | 1 | 99 | 0 |

The script asserts these results and writes actual observed values to backend/test-results.json (relative to your terminal's current folder). It also checks booking-history date, channel, status, and guest/booking-number filters. If any assertion fails, the test fails. The old simulation can be run independently with `python tests/concurrency_demo.py --legacy-only`.

## Presentation
1. Business problem: reported 40 double-booking incidents/month. Compensation, refund and poor review.
2. Root cause: two guests can both read "available" between check and save; lagging channel sync; missing database overlap rule.
3. Solution: centralized API and exclusion constraint, half-open date intervals and clear HTTP 409.
4. Demo: live UI, 100 simultaneous requests, stored record count and test results.
5. Business impact: target 0 monthly double bookings for integrated channels. Track actual incidents and compensation costs after rollout.

## Scope & safety
This is a local academic proof-of-concept, not a production-ready or externally deployed hotel service. It includes customer self-registration and per-customer booking ownership, but does not include email verification, payment, account recovery, rate limiting, multi-property admin, audit logging or actual external travel-site integration. Use fictional guest names. Channel labels are user-selectable demo inputs, not authenticated source identities. Database integrity is the central protection; every real channel must use the same inventory/booking service or a reliable provider integration. A channel that sells independently outside it can still cause business-level overselling. For real deployment, use HTTPS and secure cookies, protect `.env`, add account recovery and rate limiting, provider synchronization, idempotency, audit logging and operational monitoring. The 40-to-0 figure is a business target, not a measured deployment result.

Database initialization is designed for a fresh demo database. Existing schemas and inconsistent historical bookings require a reviewed migration before applying the constraint.

## Folder structure
- database/init.sql: schema, exclusion constraint and sample rooms
- backend/app: API, validation and database connectivity
- backend/tests: concurrency comparison and validation checks
- backend/init_db.py: manual schema initialization
- frontend/src: responsive React screens, API client and styles
- compose.yaml: local container orchestration
