"""One-time seed script to insert test QuickRoll users into Supabase."""

import uuid

from werkzeug.security import generate_password_hash

from api.db import get_supabase

TEST_USERS = [
    {
        "roll_no": "ADMIN01",
        "name": "Workshop Admin",
        "mobile_no": "9999999999",
        "role": "admin",
    },
    {
        "roll_no": "COORD01",
        "name": "Workshop Coordinator",
        "mobile_no": "8888888888",
        "role": "coordinator",
    },
    {
        "roll_no": "WS-1001",
        "name": "Student One",
        "mobile_no": "9000000001",
        "role": "student",
    },
    {
        "roll_no": "WS-1002",
        "name": "Student Two",
        "mobile_no": "9000000002",
        "role": "student",
    },
]


def seed_users() -> None:
    supabase = get_supabase()
    inserted = 0
    skipped = 0

    for entry in TEST_USERS:
        roll_no = entry["roll_no"]
        existing = (
            supabase.table("users")
            .select("id")
            .eq("roll_no", roll_no)
            .limit(1)
            .execute()
        )
        if existing.data:
            print(f"[SKIP] {roll_no} already exists.")
            skipped += 1
            continue

        record = {
            "roll_no": roll_no,
            "name": entry["name"],
            "mobile_no_hash": generate_password_hash(entry["mobile_no"]),
            "role": entry["role"],
            "qr_token": uuid.uuid4().hex,
        }
        supabase.table("users").insert(record).execute()
        print(f"[INSERT] {roll_no} ({entry['role']}) created.")
        inserted += 1

    print(f"Done. Inserted: {inserted}, Skipped: {skipped}.")


if __name__ == "__main__":
    seed_users()
