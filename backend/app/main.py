from datetime import date, time
import os
import re
import secrets
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool

from .auth import (
    SESSION_COOKIE,
    admin_user,
    current_user,
    hash_password,
    session_digest,
    verify_password,
)
from .database import engine
from .realtime import manager
from .schemas import (
    BookingRequest,
    CustomerBookingRequest,
    CustomerRegistration,
    LoginRequest,
    PasswordChange,
    UserCreate,
    validate_booking_window,
)

app = FastAPI(title="Hotel Booking API", version="1.0.0")
origins = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://localhost:3000").split(",")
allowed_origins = {origin.strip() for origin in origins}
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(allowed_origins),
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Content-Type"],
    allow_credentials=True,
)


@app.on_event("startup")
def initialize_auth():
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS app_users (
                id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                username VARCHAR(64) NOT NULL UNIQUE,
                password_hash VARCHAR(256) NOT NULL,
                role VARCHAR(20) NOT NULL CHECK (role IN ('admin', 'receptionist', 'customer')),
                display_name VARCHAR(120),
                created_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
        """))
        conn.execute(text("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS display_name VARCHAR(120)"))
        conn.execute(text("ALTER TABLE app_users DROP CONSTRAINT IF EXISTS app_users_role_check"))
        conn.execute(text("""
            ALTER TABLE app_users ADD CONSTRAINT app_users_role_check
            CHECK (role IN ('admin', 'receptionist', 'customer'))
        """))
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS app_sessions (
                session_hash VARCHAR(64) PRIMARY KEY,
                user_id BIGINT NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
                expires_at TIMESTAMPTZ NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
        """))
        conn.execute(text("""
            ALTER TABLE bookings ADD COLUMN IF NOT EXISTS customer_id BIGINT
            REFERENCES app_users(id)
        """))
        conn.execute(text("ALTER TABLE bookings ADD COLUMN IF NOT EXISTS check_in_time TIME"))
        conn.execute(text("ALTER TABLE bookings ADD COLUMN IF NOT EXISTS check_out_time TIME"))
        conn.execute(text("""
            DO $$
            BEGIN
                IF EXISTS (
                    SELECT 1 FROM pg_constraint
                    WHERE conrelid = 'bookings'::regclass
                      AND conname = 'bookings_check'
                ) THEN
                    ALTER TABLE bookings DROP CONSTRAINT bookings_check;
                END IF;
                IF NOT EXISTS (
                    SELECT 1 FROM pg_constraint
                    WHERE conrelid = 'bookings'::regclass
                      AND conname = 'booking_window_valid'
                ) THEN
                    ALTER TABLE bookings ADD CONSTRAINT booking_window_valid CHECK (
                        (check_in_time IS NULL AND check_out_time IS NULL AND check_out > check_in)
                        OR
                        (check_in = check_out
                         AND check_in_time IS NOT NULL AND check_out_time IS NOT NULL
                         AND check_in_time >= TIME '09:00' AND check_out_time <= TIME '17:00'
                         AND check_out_time > check_in_time
                         AND check_out_time - check_in_time >= INTERVAL '1 hour')
                    );
                END IF;
                IF EXISTS (
                    SELECT 1 FROM pg_constraint
                    WHERE conrelid = 'bookings'::regclass
                      AND conname = 'no_overlapping_bookings'
                      AND pg_get_constraintdef(oid) LIKE '%daterange%'
                ) THEN
                    ALTER TABLE bookings DROP CONSTRAINT no_overlapping_bookings;
                END IF;
                IF NOT EXISTS (
                    SELECT 1 FROM pg_constraint
                    WHERE conrelid = 'bookings'::regclass
                      AND conname = 'no_overlapping_bookings'
                ) THEN
                    ALTER TABLE bookings ADD CONSTRAINT no_overlapping_bookings
                    EXCLUDE USING gist (
                        room_id WITH =,
                        tsrange(
                            check_in + COALESCE(check_in_time, TIME '00:00'),
                            check_out + COALESCE(check_out_time, TIME '00:00'),
                            '[)'
                        ) WITH &&
                    ) WHERE (status = 'confirmed');
                END IF;
            END $$;
        """))
        conn.execute(text("""
            CREATE INDEX IF NOT EXISTS bookings_customer_id_idx ON bookings(customer_id)
        """))

        username = os.getenv("ADMIN_USERNAME")
        password = os.getenv("ADMIN_PASSWORD")
        if not username or not password:
            raise RuntimeError("ADMIN_USERNAME and ADMIN_PASSWORD must be configured.")
        if len(username) < 3 or not re.fullmatch(r"[a-zA-Z0-9_.-]{3,64}", username):
            raise RuntimeError("ADMIN_USERNAME must be 3-64 letters, digits, dots, underscores or hyphens.")
        if len(password) < 8:
            raise RuntimeError("ADMIN_PASSWORD must contain at least 8 characters.")

        has_admin = conn.execute(text(
            "SELECT EXISTS (SELECT 1 FROM app_users WHERE role = 'admin')"
        )).scalar_one()
        if not has_admin:
            conn.execute(text("""
                INSERT INTO app_users(username, password_hash, role)
                VALUES (:username, :password_hash, 'admin')
            """), {"username": username, "password_hash": hash_password(password)})


@app.get("/api/health")
def health():
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"status": "ok"}

@app.post("/api/auth/login")
def login(request: LoginRequest, response: Response):
    with engine.connect() as conn:
        user = conn.execute(text("""
            SELECT id, username, display_name, password_hash, role
            FROM app_users WHERE username = :username
        """), {"username": request.username}).mappings().first()
    if user is None or not verify_password(request.password, user["password_hash"]):
        raise HTTPException(401, "Invalid username or password.")

    set_session_cookie(response, user["id"])
    return {
        "id": user["id"],
        "username": user["username"],
        "display_name": user["display_name"],
        "role": user["role"],
    }


def set_session_cookie(response: Response, user_id: int):
    token = secrets.token_urlsafe(32)
    with engine.begin() as conn:
        conn.execute(text("""
            DELETE FROM app_sessions WHERE expires_at <= now()
        """))
        conn.execute(text("""
            INSERT INTO app_sessions(session_hash, user_id, expires_at)
            VALUES (:session_hash, :user_id, now() + interval '12 hours')
        """), {"session_hash": session_digest(token), "user_id": user_id})
    response.set_cookie(
        SESSION_COOKIE,
        token,
        httponly=True,
        secure=os.getenv("COOKIE_SECURE", "false").lower() == "true",
        samesite="lax",
        max_age=12 * 60 * 60,
        path="/",
    )


@app.post("/api/auth/register", status_code=201)
def register_customer(request: CustomerRegistration, response: Response):
    try:
        with engine.begin() as conn:
            user = conn.execute(text("""
                INSERT INTO app_users(username, password_hash, role, display_name)
                VALUES (:username, :password_hash, 'customer', :display_name)
                RETURNING id, username, display_name, role
            """), {
                "username": request.username,
                "password_hash": hash_password(request.password),
                "display_name": request.display_name,
            }).mappings().one()
    except IntegrityError as exc:
        if getattr(exc.orig, "sqlstate", None) == "23505":
            raise HTTPException(409, "That username already exists.") from exc
        raise
    set_session_cookie(response, user["id"])
    return dict(user)


@app.get("/api/auth/me")
def who_am_i(user=Depends(current_user)):
    return user


@app.post("/api/auth/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM app_sessions WHERE session_hash = :hash"),
                         {"hash": session_digest(token)})
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="lax")
    return {"status": "ok"}


@app.post("/api/auth/change-password")
def change_password(
    request: PasswordChange,
    http_request: Request,
    user=Depends(current_user),
):
    with engine.begin() as conn:
        row = conn.execute(text("""
            SELECT password_hash FROM app_users WHERE id = :id
        """), {"id": user["id"]}).mappings().one()
        if not verify_password(request.current_password, row["password_hash"]):
            raise HTTPException(400, "Current password is incorrect.")
        if request.current_password == request.new_password:
            raise HTTPException(422, "Choose a new password different from your current one.")
        conn.execute(text("""
            UPDATE app_users SET password_hash = :password_hash WHERE id = :id
        """), {"password_hash": hash_password(request.new_password), "id": user["id"]})
        token = http_request.cookies.get(SESSION_COOKIE)
        if token:
            conn.execute(text("""
                DELETE FROM app_sessions
                WHERE user_id = :user_id AND session_hash <> :current_session
            """), {
                "user_id": user["id"],
                "current_session": session_digest(token),
            })
    return {"status": "ok"}


@app.get("/api/users")
def list_users(_admin=Depends(admin_user)):
    with engine.connect() as conn:
        users = conn.execute(text("""
            SELECT id, username, role, created_at
            FROM app_users WHERE role IN ('admin', 'receptionist') ORDER BY username
        """)).mappings()
        return [dict(user) for user in users]


@app.post("/api/users", status_code=201)
def create_user(request: UserCreate, _admin=Depends(admin_user)):
    try:
        with engine.begin() as conn:
            user = conn.execute(text("""
                INSERT INTO app_users(username, password_hash, role)
                VALUES (:username, :password_hash, :role)
                RETURNING id, username, role, created_at
            """), {
                "username": request.username,
                "password_hash": hash_password(request.password),
                "role": request.role,
            }).mappings().one()
        return dict(user)
    except IntegrityError as exc:
        if getattr(exc.orig, "sqlstate", None) == "23505":
            raise HTTPException(409, "That username already exists.") from exc
        raise


@app.get("/api/rooms")
def rooms(
    check_in: date,
    check_out: date,
    check_in_time: time | None = None,
    check_out_time: time | None = None,
    _user=Depends(current_user),
):
    try:
        validate_booking_window(check_in, check_out, check_in_time, check_out_time)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    with engine.connect() as conn:
        # Display availability is a snapshot, not a guarantee of reservation.
        result = conn.execute(text("""
            SELECT r.*, NOT EXISTS (
                SELECT 1 FROM bookings b
                WHERE b.room_id = r.id AND b.status = 'confirmed'
                  AND tsrange(
                    b.check_in + COALESCE(b.check_in_time, TIME '00:00'),
                    b.check_out + COALESCE(b.check_out_time, TIME '00:00'),
                    '[)'
                  ) && tsrange(
                    :check_in + COALESCE(CAST(:check_in_time AS TIME), TIME '00:00'),
                    :check_out + COALESCE(CAST(:check_out_time AS TIME), TIME '00:00'),
                    '[)'
                  )
            ) AS available
            FROM rooms r ORDER BY r.hotel_name, r.room_number
        """), {
            "check_in": check_in,
            "check_out": check_out,
            "check_in_time": check_in_time,
            "check_out_time": check_out_time,
        }).mappings()
        return [dict(row) for row in result]

@app.post("/api/bookings", status_code=201)
async def book(request: BookingRequest, _user=Depends(current_user)):
    if _user["role"] == "customer":
        raise HTTPException(403, "Use the customer booking form to make a reservation.")
    try:
        booking = await run_in_threadpool(insert_booking, request, None)
    except IntegrityError as exc:
        # PostgreSQL exclusion violation (SQLSTATE 23P01).
        code = getattr(exc.orig, "sqlstate", None)
        if code == "23P01":
            raise HTTPException(409, "Room just taken. Please choose another room or dates.") from exc
        if code == "23503":
            raise HTTPException(404, "Room not found.") from exc
        raise
    await manager.broadcast({
        "type": "booking_changed",
        "room_id": booking["room_id"],
        "check_in": str(booking["check_in"]),
        "check_out": str(booking["check_out"]),
    })
    return booking


@app.post("/api/customer/bookings", status_code=201)
async def customer_book(
    request: CustomerBookingRequest,
    user=Depends(current_user),
):
    if user["role"] != "customer":
        raise HTTPException(403, "Customer access required.")
    booking_request = BookingRequest(
        room_id=request.room_id,
        guest_name=user["display_name"],
        check_in=request.check_in,
        check_out=request.check_out,
        check_in_time=request.check_in_time,
        check_out_time=request.check_out_time,
        channel="website",
    )
    try:
        booking = await run_in_threadpool(insert_booking, booking_request, user["id"])
    except IntegrityError as exc:
        code = getattr(exc.orig, "sqlstate", None)
        if code == "23P01":
            raise HTTPException(409, "Room just taken. Please choose another room or dates.") from exc
        if code == "23503":
            raise HTTPException(404, "Room not found.") from exc
        raise
    await manager.broadcast({
        "type": "booking_changed",
        "room_id": booking["room_id"],
        "check_in": str(booking["check_in"]),
        "check_out": str(booking["check_out"]),
    })
    return booking


@app.get("/api/bookings")
def bookings(
    stay_start: date | None = None,
    stay_end: date | None = None,
    channel: Literal["website", "front_desk", "travel_site"] | None = None,
    status: Literal["confirmed", "cancelled"] | None = None,
    search: str | None = None,
    _user=Depends(current_user),
):
    if stay_start and stay_end and stay_end <= stay_start:
        raise HTTPException(422, "Stay end must be after stay start.")

    conditions = []
    params = {}
    booking_start = "b.check_in + COALESCE(b.check_in_time, TIME '00:00')"
    booking_end = "b.check_out + COALESCE(b.check_out_time, TIME '00:00')"
    if stay_start:
        conditions.append(f"{booking_end} > CAST(:stay_start AS DATE)")
        params["stay_start"] = stay_start
    if stay_end:
        conditions.append(f"{booking_start} < CAST(:stay_end AS DATE)")
        params["stay_end"] = stay_end
    if channel:
        conditions.append("b.channel = :channel")
        params["channel"] = channel
    if status:
        conditions.append("b.status = :status")
        params["status"] = status
    if search and search.strip():
        conditions.append("(CAST(b.id AS TEXT) ILIKE :search OR b.guest_name ILIKE :search)")
        params["search"] = "%" + search.strip() + "%"
    if _user["role"] == "customer":
        conditions.append("b.customer_id = :customer_id")
        params["customer_id"] = _user["id"]
    where_clause = "WHERE " + " AND ".join(conditions) if conditions else ""

    with engine.connect() as conn:
        result = conn.execute(text(f"""
            SELECT b.*, r.room_number, r.hotel_name, r.room_type
            FROM bookings b JOIN rooms r ON b.room_id = r.id
            {where_clause}
            ORDER BY b.created_at DESC LIMIT 200
        """), params).mappings()
        return [dict(row) for row in result]

@app.patch("/api/bookings/{booking_id}/cancel")
async def cancel(booking_id: int, _user=Depends(current_user)):
    customer_id = _user["id"] if _user["role"] == "customer" else None
    response = await run_in_threadpool(cancel_booking, booking_id, customer_id)
    if response is None:
        raise HTTPException(404, "Booking not found.")
    await manager.broadcast({
        "type": "booking_changed",
        "room_id": response["room_id"],
        "check_in": str(response["check_in"]),
        "check_out": str(response["check_out"]),
    })
    return response


def insert_booking(request: BookingRequest, customer_id: int | None):
    # One transaction and the database constraint decide availability atomically.
    with engine.begin() as conn:
        row = conn.execute(text("""
            INSERT INTO bookings(
                room_id, guest_name, check_in, check_out, check_in_time, check_out_time,
                channel, customer_id
            )
            VALUES (
                :room_id, :guest_name, :check_in, :check_out, :check_in_time, :check_out_time,
                :channel, :customer_id
            )
            RETURNING *
        """), {**request.model_dump(), "customer_id": customer_id}).mappings().one()
        return dict(row)


def cancel_booking(booking_id: int, customer_id: int | None):
    owner_condition = " AND customer_id = :customer_id" if customer_id is not None else ""
    params = {"id": booking_id}
    if customer_id is not None:
        params["customer_id"] = customer_id
    with engine.begin() as conn:
        row = conn.execute(text(f"""
            UPDATE bookings SET status = 'cancelled'
            WHERE id = :id{owner_condition}
            RETURNING *
        """), params).mappings().first()
        return dict(row) if row is not None else None


@app.websocket("/api/ws")
async def live_updates(websocket: WebSocket):
    origin = websocket.headers.get("origin")
    if origin and origin not in allowed_origins:
        await websocket.close(code=4403)
        return
    if not await manager.connect(websocket):
        return
    try:
        while True:
            message = await websocket.receive_text()
            if message == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        manager.disconnect(websocket)
