"""Lightweight schema checks; no database required."""
from datetime import date, time, timedelta
from pathlib import Path
import sys
from pydantic import ValidationError
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.schemas import BookingRequest, CustomerBookingRequest

base = dict(room_id=1,guest_name="  Guest  ",check_in=date.today(),
            check_out=date.today()+timedelta(days=1),channel="website")
assert BookingRequest(**base).guest_name == "Guest"
day_use = BookingRequest(
    room_id=1,
    guest_name="Day Guest",
    check_in=date.today(),
    check_out=date.today(),
    check_in_time=time(9),
    check_out_time=time(10),
    channel="website",
)
assert day_use.check_in == day_use.check_out
customer_day_use = CustomerBookingRequest(
    room_id=1,
    check_in=date.today(),
    check_out=date.today(),
    check_in_time=time(9),
    check_out_time=time(10),
)
assert customer_day_use.check_out_time == time(10)
for overrides in [
    {"guest_name":"  "}, {"room_id":0}, {"channel":"other"},
    {"check_out":base["check_in"]}, {"check_out":base["check_in"]-timedelta(days=1)},
    {"unknown":"ignored"},
]:
    try:
        BookingRequest(**(base|overrides))
    except ValidationError:
        continue
    raise AssertionError(f"Accepted invalid input: {overrides}")
for overrides in [
    {"check_out_time": time(10)},
    {"check_in_time": time(9), "check_out_time": time(9, 59)},
    {"check_in_time": time(8), "check_out_time": time(10)},
    {"check_in_time": time(16), "check_out_time": time(17, 1)},
    {"check_in_time": time(11), "check_out_time": time(10)},
    {"check_in_time": time.fromisoformat("09:00+05:30"), "check_out_time": time(10)},
]:
    request = {
        "room_id": 1,
        "guest_name": "Day Guest",
        "check_in": date.today(),
        "check_out": date.today(),
        "channel": "website",
        **overrides,
    }
    try:
        BookingRequest(**request)
    except ValidationError:
        continue
    raise AssertionError(f"Accepted invalid day-use input: {overrides}")
print("PASS — overnight validation and day-use time rules.")
