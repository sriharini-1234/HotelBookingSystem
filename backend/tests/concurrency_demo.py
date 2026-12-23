"""100-request comparison. The legacy endpoint is a simulation, never production.
Run from backend: python tests/concurrency_demo.py --legacy-only
                 python tests/concurrency_demo.py
Use a local test database only. The new test creates and deletes its own room.
"""
import argparse
import asyncio
from collections import Counter
from datetime import date, timedelta
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

import httpx
from fastapi import FastAPI

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

N = 100
CHANNELS = ("website", "front_desk", "travel_site")
BASE = os.getenv("BOOKING_API_URL", "http://localhost:8000/api").rstrip("/")

def admin_credentials():
    username = os.getenv("ADMIN_USERNAME")
    password = os.getenv("ADMIN_PASSWORD")
    if not username or not password:
        env_file = Path(__file__).resolve().parents[2] / ".env"
        if env_file.exists():
            for line in env_file.read_text().splitlines():
                if "=" not in line or line.lstrip().startswith("#"):
                    continue
                key, value = line.split("=", 1)
                if key == "ADMIN_USERNAME" and not username:
                    username = value.strip()
                elif key == "ADMIN_PASSWORD" and not password:
                    password = value.strip()
    if not username or not password:
        raise RuntimeError("Set ADMIN_USERNAME and ADMIN_PASSWORD or configure the project .env file.")
    return username, password

def request_body(room_id, start, end, i):
    return {"room_id": room_id, "guest_name": f"Demo Guest {i}",
            "check_in": str(start), "check_out": str(end),
            "channel": CHANNELS[i % len(CHANNELS)]}

def day_use_body(room_id, stay_date, start_time, end_time, i):
    return {
        "room_id": room_id,
        "guest_name": f"Day-use Guest {i}",
        "check_in": str(stay_date),
        "check_out": str(stay_date),
        "check_in_time": start_time,
        "check_out_time": end_time,
        "channel": CHANNELS[i % len(CHANNELS)],
    }

async def burst(client, room_id, start, end, path):
    gate = asyncio.Event()
    async def send(i):
        await gate.wait()
        response = await client.post(path, json=request_body(room_id,start,end,i))
        return response.status_code
    tasks = [asyncio.create_task(send(i)) for i in range(N)]
    await asyncio.sleep(0)
    gate.set()
    return dict(Counter(await asyncio.gather(*tasks)))

async def old_flow(start, end):
    app = FastAPI()
    saved = []
    barrier = asyncio.Barrier(N)

    @app.post("/bookings", status_code=201)
    async def legacy(body: dict):
        # Deliberately flawed: every request sees the same empty inventory.
        available = not any(b["room_id"] == body["room_id"] and
                            b["check_in"] < body["check_out"] and
                            b["check_out"] > body["check_in"] for b in saved)
        await barrier.wait()  # Force the race window, reproducibly.
        if not available:
            from fastapi import HTTPException
            raise HTTPException(409, "Taken")
        saved.append(body)  # No database overlap rule.
        return {"id": len(saved)}

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://legacy") as client:
        result = await burst(client, 1, start, end, "/bookings")
    assert result == {201: N}
    return {"statuses": result, "stored_bookings": len(saved), "double_bookings": len(saved)-1}

async def new_flow(start, end):
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError
    from app.database import engine

    with engine.begin() as conn:
        room_id = conn.execute(text("""
            INSERT INTO rooms(hotel_name, room_number, room_type, capacity, nightly_rate)
            VALUES ('Concurrency test', :room_number, 'Test room', 2, 1)
            RETURNING id
        """), {"room_number": "test-" + uuid4().hex[:16]}).scalar_one()
    customer_id = None
    password_test_user_id = None
    try:
        async with httpx.AsyncClient(base_url=BASE+"/", timeout=90,
            limits=httpx.Limits(max_connections=N, max_keepalive_connections=N)) as client:
            assert (await client.get("health")).status_code == 200
            username, password = admin_credentials()
            login = await client.post("auth/login", json={"username":username,"password":password})
            assert login.status_code == 200, login.text
            test_username = "pwtest_" + uuid4().hex[:12]
            old_password = "old-test-password"
            new_password = "new-test-password"
            staff_created = await client.post("users", json={
                "username": test_username,
                "password": old_password,
                "role": "receptionist",
            })
            assert staff_created.status_code == 201, staff_created.text
            password_test_user_id = staff_created.json()["id"]
            password_session = httpx.AsyncClient(base_url=BASE+"/", timeout=30)
            try:
                staff_login = await password_session.post("auth/login", json={
                    "username": test_username,
                    "password": old_password,
                })
                assert staff_login.status_code == 200, staff_login.text
                wrong_password = await password_session.post("auth/change-password", json={
                    "current_password": "incorrect-password",
                    "new_password": new_password,
                })
                assert wrong_password.status_code == 400
                changed = await password_session.post("auth/change-password", json={
                    "current_password": old_password,
                    "new_password": new_password,
                })
                assert changed.status_code == 200, changed.text
                assert (await password_session.get("auth/me")).status_code == 200
                async with httpx.AsyncClient(base_url=BASE+"/", timeout=30) as old_login:
                    old_login_response = await old_login.post("auth/login", json={
                        "username": test_username,
                        "password": old_password,
                    })
                    assert old_login_response.status_code == 401
                async with httpx.AsyncClient(base_url=BASE+"/", timeout=30) as new_login:
                    new_login_response = await new_login.post("auth/login", json={
                        "username": test_username,
                        "password": new_password,
                    })
                    assert new_login_response.status_code == 200
            finally:
                await password_session.aclose()
            result = await burst(client, room_id, start, end, "bookings")
            with engine.connect() as conn:
                rows = conn.execute(text("""
                    SELECT id FROM bookings WHERE room_id=:room AND status='confirmed'
                """), {"room": room_id}).scalars().all()
            assert result == {201: 1, 409: 99}, result
            assert len(rows) == 1, rows

            # Direct SQL cannot bypass the invariant either.
            try:
                with engine.begin() as conn:
                    conn.execute(text("""
                        INSERT INTO bookings(room_id, guest_name, check_in, check_out, channel)
                        VALUES (:room, 'Direct DB test', :start, :end, 'website')
                    """), {"room": room_id, "start": start, "end": end})
                raise AssertionError("Direct overlapping database insert was accepted")
            except IntegrityError as err:
                assert getattr(err.orig, "sqlstate", None) == "23P01"

            overlap = await client.post("bookings", json=request_body(room_id,start+timedelta(days=1),end+timedelta(days=1),101))
            assert overlap.status_code == 409, overlap.text
            adjacent = await client.post("bookings", json=request_body(room_id,end,end+timedelta(days=1),102))
            assert adjacent.status_code == 201, adjacent.text
            filtered = await client.get("bookings", params={
                "stay_start": str(end),
                "stay_end": str(end+timedelta(days=1)),
                "channel": "website",
                "status": "confirmed",
                "search": "Demo Guest 102",
            })
            assert filtered.status_code == 200, filtered.text
            filtered_bookings = filtered.json()
            assert len(filtered_bookings) == 1, filtered_bookings
            assert filtered_bookings[0]["id"] == adjacent.json()["id"], filtered_bookings
            by_booking_number = await client.get(
                "bookings", params={"search": str(adjacent.json()["id"])}
            )
            assert any(b["id"] == adjacent.json()["id"] for b in by_booking_number.json())
            invalid_filter_dates = await client.get("bookings", params={
                "stay_start": str(end+timedelta(days=1)),
                "stay_end": str(end),
            })
            assert invalid_filter_dates.status_code == 422, invalid_filter_dates.text
            invalid = await client.post("bookings", json=request_body(room_id,end,start,103))
            assert invalid.status_code == 422, invalid.text
            cancel = await client.patch(f"bookings/{rows[0]}/cancel")
            assert cancel.status_code == 200, cancel.text
            cancelled_filter = await client.get(
                "bookings", params={"status": "cancelled", "search": str(rows[0])}
            )
            assert cancelled_filter.status_code == 200, cancelled_filter.text
            assert len(cancelled_filter.json()) == 1
            assert cancelled_filter.json()[0]["status"] == "cancelled"
            rebook = await client.post("bookings", json=request_body(room_id,start,end,104))
            assert rebook.status_code == 201, rebook.text
            day_use_date = end + timedelta(days=10)
            day_rooms = await client.get("rooms", params={
                "check_in": str(day_use_date),
                "check_out": str(day_use_date),
                "check_in_time": "09:00",
                "check_out_time": "11:00",
            })
            assert day_rooms.status_code == 200, day_rooms.text
            assert next(room for room in day_rooms.json() if room["id"] == room_id)["available"]
            day_use = await client.post(
                "bookings",
                json=day_use_body(room_id, day_use_date, "09:00", "11:00", 105),
            )
            assert day_use.status_code == 201, day_use.text
            day_use_overlap = await client.post(
                "bookings",
                json=day_use_body(room_id, day_use_date, "10:00", "12:00", 106),
            )
            assert day_use_overlap.status_code == 409, day_use_overlap.text
            day_use_adjacent = await client.post(
                "bookings",
                json=day_use_body(room_id, day_use_date, "11:00", "12:00", 107),
            )
            assert day_use_adjacent.status_code == 201, day_use_adjacent.text
            overnight_conflict = await client.post(
                "bookings",
                json=request_body(room_id, day_use_date, day_use_date + timedelta(days=1), 108),
            )
            assert overnight_conflict.status_code == 409, overnight_conflict.text
            customer_name = "Customer Test"
            customer_username = "cust_" + uuid4().hex[:12]
            customer_password = "customer-test-password"
            customer_session = httpx.AsyncClient(base_url=BASE+"/", timeout=30)
            try:
                registration = await customer_session.post("auth/register", json={
                    "username": customer_username,
                    "display_name": customer_name,
                    "password": customer_password,
                })
                assert registration.status_code == 201, registration.text
                customer_id = registration.json()["id"]
                assert registration.json()["role"] == "customer"
                assert (await customer_session.get("auth/me")).json()["role"] == "customer"
                assert (await customer_session.get("users")).status_code == 403
                assert (await customer_session.patch(f"bookings/{rows[0]}/cancel")).status_code == 404
                assert (await customer_session.get("rooms", params={
                    "check_in": str(end+timedelta(days=5)),
                    "check_out": str(end+timedelta(days=6)),
                })).status_code == 200
                customer_booking = await customer_session.post("customer/bookings", json={
                    "room_id": room_id,
                    "check_in": str(end+timedelta(days=5)),
                    "check_out": str(end+timedelta(days=6)),
                })
                assert customer_booking.status_code == 201, customer_booking.text
                customer_booking_data = customer_booking.json()
                assert customer_booking_data["customer_id"] == customer_id
                assert customer_booking_data["guest_name"] == customer_name
                assert customer_booking_data["channel"] == "website"
                own_bookings = await customer_session.get("bookings")
                assert [item["id"] for item in own_bookings.json()] == [customer_booking_data["id"]]
                forbidden_staff_booking = await customer_session.post("bookings", json={
                    "room_id": room_id,
                    "guest_name": "Impersonated Guest",
                    "check_in": str(end+timedelta(days=7)),
                    "check_out": str(end+timedelta(days=8)),
                    "channel": "front_desk",
                })
                assert forbidden_staff_booking.status_code == 403
                customer_cancel = await customer_session.patch(
                    f"bookings/{customer_booking_data['id']}/cancel"
                )
                assert customer_cancel.status_code == 200, customer_cancel.text
                assert customer_cancel.json()["status"] == "cancelled"
            finally:
                await customer_session.aclose()
            return {"statuses": result, "stored_bookings_after_burst": len(rows),
                    "double_bookings": 0, "direct_db_conflict": "pass",
                    "partial_overlap": "pass", "adjacent_dates": "pass",
                    "booking_filters": "pass",
                    "invalid_dates": "pass", "cancel_then_rebook": "pass",
                    "day_use_overlap_and_adjacency": "pass",
                    "password_change": "pass",
                    "customer_registration_and_ownership": "pass"}
    finally:
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM bookings WHERE room_id=:room"), {"room": room_id})
            conn.execute(text("DELETE FROM rooms WHERE id=:room"), {"room": room_id})
            if customer_id is not None:
                conn.execute(text("DELETE FROM app_users WHERE id=:id"), {"id": customer_id})
            if password_test_user_id is not None:
                conn.execute(text("DELETE FROM app_users WHERE id=:id"), {"id": password_test_user_id})

async def main(legacy_only):
    start = date.today()+timedelta(days=14)
    end = start+timedelta(days=2)
    old = await old_flow(start,end)
    results = {"requests":N, "legacy_simulation":old}
    print("Legacy simulation:", old, flush=True)
    if not legacy_only:
        results["new_api"] = await new_flow(start,end)
        print("New API:", results["new_api"], flush=True)
    Path("test-results.json").write_text(json.dumps(results,indent=2))
    print("PASS — results written to test-results.json")

if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--legacy-only",action="store_true")
    asyncio.run(main(parser.parse_args().legacy_only))
