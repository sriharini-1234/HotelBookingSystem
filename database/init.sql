-- PostgreSQL: the exclusion constraint is the final authority for every writer.
CREATE EXTENSION IF NOT EXISTS btree_gist;
CREATE TABLE IF NOT EXISTS rooms (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  hotel_name VARCHAR(100) NOT NULL,
  room_number VARCHAR(30) NOT NULL,
  room_type VARCHAR(50) NOT NULL,
  capacity INTEGER NOT NULL CHECK (capacity > 0),
  nightly_rate NUMERIC(10,2) NOT NULL CHECK (nightly_rate >= 0),
  UNIQUE (hotel_name, room_number)
);
CREATE TABLE IF NOT EXISTS bookings (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  room_id BIGINT NOT NULL REFERENCES rooms(id),
  guest_name VARCHAR(120) NOT NULL CHECK (length(trim(guest_name)) > 0),
  check_in DATE NOT NULL,
  check_out DATE NOT NULL,
  check_in_time TIME,
  check_out_time TIME,
  channel VARCHAR(20) NOT NULL CHECK (channel IN ('website', 'front_desk', 'travel_site')),
  status VARCHAR(15) NOT NULL DEFAULT 'confirmed' CHECK (status IN ('confirmed', 'cancelled')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT booking_window_valid CHECK (
    (check_in_time IS NULL AND check_out_time IS NULL AND check_out > check_in)
    OR
    (check_in = check_out
     AND check_in_time IS NOT NULL AND check_out_time IS NOT NULL
     AND check_in_time >= TIME '09:00' AND check_out_time <= TIME '17:00'
     AND check_out_time > check_in_time
     AND check_out_time - check_in_time >= INTERVAL '1 hour')
  ),
  CONSTRAINT no_overlapping_bookings EXCLUDE USING gist (
    room_id WITH =,
    tsrange(
      check_in + COALESCE(check_in_time, TIME '00:00'),
      check_out + COALESCE(check_out_time, TIME '00:00'),
      '[)'
    ) WITH &&
  ) WHERE (status = 'confirmed')
);
CREATE TABLE IF NOT EXISTS app_users (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  username VARCHAR(64) NOT NULL UNIQUE,
  password_hash VARCHAR(256) NOT NULL,
  role VARCHAR(20) NOT NULL CHECK (role IN ('admin', 'receptionist', 'customer')),
  display_name VARCHAR(120),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS app_sessions (
  session_hash CHAR(64) PRIMARY KEY,
  user_id BIGINT NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
  expires_at TIMESTAMPTZ NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS customer_id BIGINT
  REFERENCES app_users(id);
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS check_in_time TIME;
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS check_out_time TIME;
CREATE INDEX IF NOT EXISTS bookings_customer_id_idx ON bookings(customer_id);
INSERT INTO rooms(hotel_name, room_number, room_type, capacity, nightly_rate) VALUES
 ('Harbor & Pine Hotel', '101', 'Deluxe King', 2, 4200),
 ('Harbor & Pine Hotel', '102', 'Classic Twin', 2, 3600),
 ('Harbor & Pine Hotel', '201', 'Executive Suite', 3, 6500),
 ('Harbor & Pine Hotel', '202', 'Family Suite', 4, 7800),
 ('Harbor & Pine Hotel', '203', 'Classic Queen', 2, 3200),
 ('Harbor & Pine Hotel', '301', 'Premium King', 2, 5200)
ON CONFLICT (hotel_name, room_number) DO NOTHING;
