"""Seed the demo database with deterministic, fictional data.

Usage: ``python -m ifs_erp_mcp.seed --db data/demo.db``

The generator uses a fixed random seed and a fixed anchor date so every run (and every
test) produces exactly the same rows.
"""

from __future__ import annotations

import argparse
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from .schema import create_schema

ANCHOR_DATE = date(2026, 11, 15)

SITES = [
    ("HEL1", "Helsinki Plant", "FI"),
    ("TMP1", "Tampere Warehouse", "FI"),
    ("STO1", "Stockholm Distribution", "SE"),
]

CUSTOMERS = [
    ("C1001", "Nordic Machinery Oy", "FI"),
    ("C1002", "Baltic Marine AB", "SE"),
    ("C1003", "Aurora Energy Oy", "FI"),
    ("C1004", "Fjord Logistics AS", "NO"),
    ("C1005", "Helios Robotics GmbH", "DE"),
    ("C1006", "Lakeside Paper Oy", "FI"),
    ("C1007", "Polar Foods AB", "SE"),
    ("C1008", "Arctic Build Oy", "FI"),
]

SUPPLIERS = [
    ("S2001", "Steelworks Finland Oy", "FI"),
    ("S2002", "Precision Bearings AB", "SE"),
    ("S2003", "Hydraulix GmbH", "DE"),
    ("S2004", "Nordic Electronics Oy", "FI"),
    ("S2005", "Coastal Plastics AS", "NO"),
]

# part_no, description, unit, unit_cost, safety_stock
PARTS = [
    ("P-100", "Steel shaft 40 mm", "pcs", 18.5, 50),
    ("P-101", "Ball bearing 6204", "pcs", 4.2, 200),
    ("P-102", "Hydraulic cylinder HC-80", "pcs", 310.0, 10),
    ("P-103", "Control board CB-2", "pcs", 145.0, 25),
    ("P-104", "Gearbox GB-12", "pcs", 820.0, 5),
    ("P-105", "Rubber seal kit", "set", 12.9, 100),
    ("P-106", "Polymer housing PH-3", "pcs", 22.0, 60),
    ("P-107", "Hex bolt M12 (box of 100)", "box", 15.0, 40),
    ("P-108", "Sensor module SM-5", "pcs", 64.0, 30),
    ("P-109", "Conveyor belt 5 m", "pcs", 240.0, 8),
]

# Which supplier delivers which parts, and how reliable they are (prob. on time).
SUPPLIER_PARTS = {
    "S2001": (["P-100", "P-107"], 0.92),
    "S2002": (["P-101", "P-105"], 0.97),
    "S2003": (["P-102", "P-104"], 0.70),
    "S2004": (["P-103", "P-108"], 0.85),
    "S2005": (["P-106", "P-109"], 0.60),
}

CO_STATES = ["Planned", "Released", "Reserved", "PartiallyDelivered", "Delivered", "Invoiced"]
LOCATIONS = ["A-01", "B-02"]


def _email(name: str, domain_hint: str) -> str:
    local = name.split()[0].lower()
    return f"orders@{local}.{domain_hint.lower()}.example"


def seed(conn: sqlite3.Connection, *, rng_seed: int = 17071994) -> dict[str, int]:
    """Insert all demo rows. Returns row counts per table."""
    rng = random.Random(rng_seed)
    create_schema(conn)

    conn.executemany("INSERT INTO site VALUES (?, ?, ?)", SITES)
    conn.executemany(
        "INSERT INTO customer_info VALUES (?, ?, ?, ?, ?)",
        [
            (cid, name, cc, _email(name, cc), f"+358 40 {rng.randint(1000000, 9999999)}")
            for cid, name, cc in CUSTOMERS
        ],
    )
    conn.executemany(
        "INSERT INTO supplier_info VALUES (?, ?, ?, ?)",
        [(sid, name, cc, _email(name, cc)) for sid, name, cc in SUPPLIERS],
    )

    for contract, _, _ in SITES:
        for part_no, desc, unit, cost, safety in PARTS:
            conn.execute(
                "INSERT INTO inventory_part VALUES (?, ?, ?, ?, ?, ?)",
                (part_no, contract, desc, unit, cost, safety),
            )
            for loc in LOCATIONS:
                onhand = rng.randint(0, int(safety * 2.5))
                reserved = rng.randint(0, onhand) if onhand else 0
                conn.execute(
                    "INSERT INTO inventory_part_in_stock VALUES (?, ?, ?, ?, ?)",
                    (part_no, contract, loc, onhand, reserved),
                )

    # Customer orders over the 120 days before the anchor date.
    for i in range(1, 61):
        entered = ANCHOR_DATE - timedelta(days=rng.randint(0, 120))
        wanted = entered + timedelta(days=rng.randint(7, 30))
        state = "Cancelled" if rng.random() < 0.05 else rng.choice(CO_STATES)
        order_no = f"CO-{i:05d}"
        conn.execute(
            "INSERT INTO customer_order VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                order_no,
                rng.choice(CUSTOMERS)[0],
                rng.choice(SITES)[0],
                state,
                entered.isoformat(),
                wanted.isoformat(),
                "EUR",
            ),
        )
        for line_no in range(1, rng.randint(1, 4) + 1):
            part_no, _, _, cost, _ = rng.choice(PARTS)
            conn.execute(
                "INSERT INTO customer_order_line VALUES (?, ?, ?, ?, ?)",
                (order_no, line_no, part_no, rng.randint(1, 40), round(cost * 1.35, 2)),
            )

    # Purchase orders: older ones are received (on time or late), newer ones are open.
    po_no = 0
    for supplier_id, (part_nos, on_time_rate) in SUPPLIER_PARTS.items():
        for _ in range(8):
            po_no += 1
            ordered = ANCHOR_DATE - timedelta(days=rng.randint(5, 150))
            planned = ordered + timedelta(days=rng.randint(10, 25))
            received = planned < ANCHOR_DATE - timedelta(days=3) and rng.random() < 0.85
            if received:
                late_days = 0 if rng.random() < on_time_rate else rng.randint(1, 14)
                arrival = planned + timedelta(days=late_days)
                state = "Closed"
            else:
                arrival = None
                state = rng.choice(["Released", "Confirmed"])
            order_no = f"PO-{po_no:05d}"
            conn.execute(
                "INSERT INTO purchase_order VALUES (?, ?, ?, ?, ?, ?)",
                (order_no, supplier_id, rng.choice(SITES)[0], state, ordered.isoformat(), "EUR"),
            )
            part_no = rng.choice(part_nos)
            cost = next(p[3] for p in PARTS if p[0] == part_no)
            conn.execute(
                "INSERT INTO purchase_order_line VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    order_no,
                    1,
                    part_no,
                    rng.randint(10, 300),
                    cost,
                    planned.isoformat(),
                    arrival.isoformat() if arrival else None,
                ),
            )

    conn.commit()
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in sorted(tables)}


def build_database(path: Path, *, overwrite: bool = True) -> dict[str, int]:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if not overwrite:
            raise FileExistsError(path)
        path.unlink()
    conn = sqlite3.connect(path)
    try:
        return seed(conn)
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Create and seed the demo IFS database")
    parser.add_argument("--db", type=Path, default=Path("data/demo.db"))
    args = parser.parse_args(argv)
    counts = build_database(args.db)
    for table, n in counts.items():
        print(f"{table:28s} {n:5d}")


if __name__ == "__main__":
    main()
