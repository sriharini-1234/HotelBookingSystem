"""Authentication helpers and input validation; no database required."""
from pathlib import Path
import sys

from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.auth import hash_password, verify_password
from app.schemas import (
    CustomerBookingRequest,
    CustomerRegistration,
    LoginRequest,
    PasswordChange,
    UserCreate,
)

stored = hash_password("a strong sample password")
assert verify_password("a strong sample password", stored)
assert not verify_password("wrong password", stored)
assert not verify_password("a strong sample password", "invalid")
assert PasswordChange(
    current_password="old-password",
    new_password="eight888",
).new_password == "eight888"

assert LoginRequest(username=" staff ", password="  secret  ").password == "  secret  "
assert LoginRequest(username=" staff ", password="  secret  ").username == "staff"
for values in [
    {"username": "ab", "password": "eight888"},
    {"username": "bad name", "password": "eight888"},
    {"username": "staff", "password": "short"},
    {"username": "staff", "password": "eight888", "role": "admin"},
]:
    try:
        UserCreate(**values)
    except ValidationError:
        continue
    raise AssertionError(f"Accepted invalid user: {values}")

assert UserCreate(username="staff", password="eight888").password == "eight888"
customer = CustomerRegistration(
    username="guest01",
    display_name="  Guest One  ",
    password=" customer-password-8 ",
)
assert customer.display_name == "Guest One"
assert customer.password == " customer-password-8 "
assert CustomerBookingRequest(
    room_id=1,
    check_in="2027-01-15",
    check_out="2027-01-17",
).room_id == 1
for values in [
    {"username": "guest01", "display_name": "Guest", "password": "short"},
    {"username": "bad name", "display_name": "Guest", "password": "customer-password-8"},
    {"username": "guest01", "display_name": "  ", "password": "customer-password-8"},
]:
    try:
        CustomerRegistration(**values)
    except ValidationError:
        continue
    raise AssertionError(f"Accepted invalid customer account: {values}")
try:
    PasswordChange(current_password="old-password", new_password="short")
except ValidationError:
    pass
else:
    raise AssertionError("Accepted a password shorter than eight characters")
print("PASS — password hashing, customer registration, and password validation.")
