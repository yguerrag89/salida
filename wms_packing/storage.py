from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

from .config import get_setting
from .models import ExpectedBox, ParsedOrder, STATUS_CLOSED, STATUS_MISSING, STATUS_READY, STATUS_REVIEW, STATUS_SCANNED


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _box_to_record(box: ExpectedBox) -> dict[str, Any]:
    record = asdict(box)
    if record.get("scanned_at") and not isinstance(record["scanned_at"], str):
        record["scanned_at"] = record["scanned_at"].isoformat()
    record["suggestions"] = json.dumps(record.get("suggestions") or [], ensure_ascii=False)
    return record


def _json_load(value: Any) -> list[dict[str, Any]]:
    if not value:
        return []
    if isinstance(value, list):
        return value
    return json.loads(value)


class SQLiteRepository:
    def __init__(self, db_path: str | Path = "data/wms_packing.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    @contextmanager
    def connect(self):
        con = sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        try:
            yield con
            con.commit()
        finally:
            con.close()

    def init_schema(self) -> None:
        with self.connect() as con:
            con.executescript(
                """
                create table if not exists orders (
                  order_id text primary key,
                  customer_name text,
                  source_file text,
                  destination_location text,
                  status text not null,
                  total_boxes integer not null,
                  ready_boxes integer not null,
                  missing_boxes integer not null,
                  review_boxes integer not null,
                  created_at text not null,
                  updated_at text not null
                );
                create table if not exists boxes (
                  order_id text not null,
                  barcode text not null,
                  base_code text not null,
                  sequence_no integer not null,
                  source_qr text,
                  warehouse text,
                  container text,
                  cbm real,
                  wms_sku text,
                  box_type_no text,
                  origin_cell text,
                  origin_area text,
                  available_stock real,
                  locked_inventory real,
                  status text not null,
                  suggestions text,
                  confirmed_origin_cell text,
                  scanned_by text,
                  scanned_at text,
                  notes text,
                  created_at text not null,
                  updated_at text not null,
                  primary key(order_id, barcode)
                );
                create table if not exists scans (
                  id integer primary key autoincrement,
                  order_id text not null,
                  barcode text not null,
                  operator text not null,
                  result text not null,
                  message text,
                  origin_cell text,
                  created_at text not null
                );
                """
            )

    def publish_order(self, order: ParsedOrder, boxes: Iterable[ExpectedBox], destination_location: str) -> None:
        box_list = list(boxes)
        now = utc_now_iso()
        ready = sum(1 for box in box_list if box.status == STATUS_READY)
        missing = sum(1 for box in box_list if box.status == "pendiente")
        review = sum(1 for box in box_list if box.status == STATUS_REVIEW)
        status = STATUS_READY if missing == 0 and review == 0 else "pendiente"
        with self.connect() as con:
            con.execute(
                """
                insert into orders(order_id, customer_name, source_file, destination_location, status, total_boxes,
                  ready_boxes, missing_boxes, review_boxes, created_at, updated_at)
                values(?,?,?,?,?,?,?,?,?,?,?)
                on conflict(order_id) do update set
                  customer_name=excluded.customer_name,
                  source_file=excluded.source_file,
                  destination_location=excluded.destination_location,
                  status=excluded.status,
                  total_boxes=excluded.total_boxes,
                  ready_boxes=excluded.ready_boxes,
                  missing_boxes=excluded.missing_boxes,
                  review_boxes=excluded.review_boxes,
                  updated_at=excluded.updated_at
                """,
                (
                    order.order_id,
                    order.customer_name,
                    order.source_file,
                    destination_location,
                    status,
                    len(box_list),
                    ready,
                    missing,
                    review,
                    now,
                    now,
                ),
            )
            for box in box_list:
                record = _box_to_record(box)
                con.execute(
                    """
                    insert into boxes(order_id, barcode, base_code, sequence_no, source_qr, warehouse, container, cbm,
                      wms_sku, box_type_no, origin_cell, origin_area, available_stock, locked_inventory, status,
                      suggestions, confirmed_origin_cell, scanned_by, scanned_at, notes, created_at, updated_at)
                    values(:order_id, :barcode, :base_code, :sequence_no, :source_qr, :warehouse, :container, :cbm,
                      :wms_sku, :box_type_no, :origin_cell, :origin_area, :available_stock, :locked_inventory, :status,
                      :suggestions, :confirmed_origin_cell, :scanned_by, :scanned_at, :notes, :created_at, :updated_at)
                    on conflict(order_id, barcode) do update set
                      status=excluded.status,
                      suggestions=excluded.suggestions,
                      origin_cell=excluded.origin_cell,
                      origin_area=excluded.origin_area,
                      available_stock=excluded.available_stock,
                      locked_inventory=excluded.locked_inventory,
                      wms_sku=excluded.wms_sku,
                      box_type_no=excluded.box_type_no,
                      notes=excluded.notes,
                      updated_at=excluded.updated_at
                    """,
                    {**record, "created_at": now, "updated_at": now},
                )

    def list_orders(self) -> pd.DataFrame:
        with self.connect() as con:
            return pd.read_sql_query("select * from orders order by updated_at desc", con)

    def get_boxes(self, order_id: str) -> pd.DataFrame:
        with self.connect() as con:
            return pd.read_sql_query(
                "select * from boxes where order_id = ? order by base_code, sequence_no",
                con,
                params=(order_id,),
            )

    def get_box(self, order_id: str, barcode: str) -> dict[str, Any] | None:
        with self.connect() as con:
            row = con.execute(
                "select * from boxes where order_id = ? and barcode = ?",
                (order_id, barcode.upper()),
            ).fetchone()
        return dict(row) if row else None

    def record_scan(self, order_id: str, barcode: str, operator: str, origin_cell: str = "") -> tuple[bool, str]:
        barcode = barcode.upper().strip()
        now = utc_now_iso()
        with self.connect() as con:
            row = con.execute(
                "select * from boxes where order_id = ? and barcode = ?",
                (order_id, barcode),
            ).fetchone()
            if not row:
                con.execute(
                    "insert into scans(order_id, barcode, operator, result, message, origin_cell, created_at) values(?,?,?,?,?,?,?)",
                    (order_id, barcode, operator, "rechazado", "Caja fuera del pedido.", origin_cell, now),
                )
                return False, "Caja fuera del pedido seleccionado."
            if row["status"] == STATUS_SCANNED:
                con.execute(
                    "insert into scans(order_id, barcode, operator, result, message, origin_cell, created_at) values(?,?,?,?,?,?,?)",
                    (order_id, barcode, operator, "rechazado", "Caja duplicada.", origin_cell, now),
                )
                return False, "Caja ya escaneada."
            if row["status"] == STATUS_REVIEW and not origin_cell:
                con.execute(
                    "insert into scans(order_id, barcode, operator, result, message, origin_cell, created_at) values(?,?,?,?,?,?,?)",
                    (order_id, barcode, operator, "requiere_ubicacion", "Requiere confirmar ubicacion.", origin_cell, now),
                )
                return False, "Esta caja requiere confirmar ubicacion origen."
            con.execute(
                """
                update boxes set status=?, scanned_by=?, scanned_at=?, confirmed_origin_cell=?, updated_at=?
                where order_id=? and barcode=?
                """,
                (STATUS_SCANNED, operator, now, origin_cell or row["origin_cell"], now, order_id, barcode),
            )
            con.execute(
                "insert into scans(order_id, barcode, operator, result, message, origin_cell, created_at) values(?,?,?,?,?,?,?)",
                (order_id, barcode, operator, "aceptado", "Escaneo aceptado.", origin_cell or row["origin_cell"], now),
            )
            self._refresh_order_counts(con, order_id)
            return True, "Escaneo aceptado."

    def mark_missing(self, order_id: str, barcode: str, operator: str, notes: str = "") -> None:
        now = utc_now_iso()
        with self.connect() as con:
            con.execute(
                "update boxes set status=?, scanned_by=?, scanned_at=?, notes=?, updated_at=? where order_id=? and barcode=?",
                (STATUS_MISSING, operator, now, notes, now, order_id, barcode.upper()),
            )
            con.execute(
                "insert into scans(order_id, barcode, operator, result, message, origin_cell, created_at) values(?,?,?,?,?,?,?)",
                (order_id, barcode.upper(), operator, "faltante", notes, "", now),
            )
            self._refresh_order_counts(con, order_id)

    def close_order(self, order_id: str) -> None:
        now = utc_now_iso()
        with self.connect() as con:
            con.execute("update orders set status=?, updated_at=? where order_id=?", (STATUS_CLOSED, now, order_id))

    def _refresh_order_counts(self, con: sqlite3.Connection, order_id: str) -> None:
        rows = con.execute("select status, count(*) count from boxes where order_id=? group by status", (order_id,)).fetchall()
        counts = {row["status"]: row["count"] for row in rows}
        total = sum(counts.values())
        ready = counts.get(STATUS_READY, 0)
        missing = counts.get(STATUS_MISSING, 0) + counts.get("pendiente", 0)
        review = counts.get(STATUS_REVIEW, 0)
        now = utc_now_iso()
        con.execute(
            "update orders set total_boxes=?, ready_boxes=?, missing_boxes=?, review_boxes=?, updated_at=? where order_id=?",
            (total, ready, missing, review, now, order_id),
        )


class SupabaseRepository:
    def __init__(self, url: str, key: str) -> None:
        from supabase import create_client

        self.client = create_client(url, key)

    def publish_order(self, order: ParsedOrder, boxes: Iterable[ExpectedBox], destination_location: str) -> None:
        box_list = list(boxes)
        ready = sum(1 for box in box_list if box.status == STATUS_READY)
        missing = sum(1 for box in box_list if box.status == "pendiente")
        review = sum(1 for box in box_list if box.status == STATUS_REVIEW)
        self.client.table("orders").upsert(
            {
                "order_id": order.order_id,
                "customer_name": order.customer_name,
                "source_file": order.source_file,
                "destination_location": destination_location,
                "status": STATUS_READY if missing == 0 and review == 0 else "pendiente",
                "total_boxes": len(box_list),
                "ready_boxes": ready,
                "missing_boxes": missing,
                "review_boxes": review,
                "updated_at": utc_now_iso(),
            }
        ).execute()
        payload = []
        for box in box_list:
            record = _box_to_record(box)
            record["suggestions"] = _json_load(record["suggestions"])
            record["updated_at"] = utc_now_iso()
            payload.append(record)
        for start in range(0, len(payload), 500):
            self.client.table("boxes").upsert(payload[start : start + 500], on_conflict="order_id,barcode").execute()

    def list_orders(self) -> pd.DataFrame:
        result = self.client.table("orders").select("*").order("updated_at", desc=True).execute()
        return pd.DataFrame(result.data or [])

    def get_boxes(self, order_id: str) -> pd.DataFrame:
        result = self.client.table("boxes").select("*").eq("order_id", order_id).order("base_code").order("sequence_no").execute()
        return pd.DataFrame(result.data or [])

    def record_scan(self, order_id: str, barcode: str, operator: str, origin_cell: str = "") -> tuple[bool, str]:
        barcode = barcode.upper().strip()
        result = self.client.table("boxes").select("*").eq("order_id", order_id).eq("barcode", barcode).limit(1).execute()
        box = result.data[0] if result.data else None
        if not box:
            self._insert_scan(order_id, barcode, operator, "rechazado", "Caja fuera del pedido.", origin_cell)
            return False, "Caja fuera del pedido seleccionado."
        if box.get("status") == STATUS_SCANNED:
            self._insert_scan(order_id, barcode, operator, "rechazado", "Caja duplicada.", origin_cell)
            return False, "Caja ya escaneada."
        if box.get("status") == STATUS_REVIEW and not origin_cell:
            self._insert_scan(order_id, barcode, operator, "requiere_ubicacion", "Requiere confirmar ubicacion.", origin_cell)
            return False, "Esta caja requiere confirmar ubicacion origen."
        now = utc_now_iso()
        self.client.table("boxes").update(
            {
                "status": STATUS_SCANNED,
                "scanned_by": operator,
                "scanned_at": now,
                "confirmed_origin_cell": origin_cell or box.get("origin_cell") or "",
                "updated_at": now,
            }
        ).eq("order_id", order_id).eq("barcode", barcode).execute()
        self._insert_scan(order_id, barcode, operator, "aceptado", "Escaneo aceptado.", origin_cell or box.get("origin_cell") or "")
        return True, "Escaneo aceptado."

    def mark_missing(self, order_id: str, barcode: str, operator: str, notes: str = "") -> None:
        now = utc_now_iso()
        self.client.table("boxes").update(
            {"status": STATUS_MISSING, "scanned_by": operator, "scanned_at": now, "notes": notes, "updated_at": now}
        ).eq("order_id", order_id).eq("barcode", barcode.upper()).execute()
        self._insert_scan(order_id, barcode.upper(), operator, "faltante", notes, "")

    def close_order(self, order_id: str) -> None:
        self.client.table("orders").update({"status": STATUS_CLOSED, "updated_at": utc_now_iso()}).eq("order_id", order_id).execute()

    def _insert_scan(self, order_id: str, barcode: str, operator: str, result: str, message: str, origin_cell: str) -> None:
        self.client.table("scans").insert(
            {
                "order_id": order_id,
                "barcode": barcode,
                "operator": operator,
                "result": result,
                "message": message,
                "origin_cell": origin_cell,
            }
        ).execute()


def get_repository_info() -> dict[str, str | bool]:
    """Return which backend will be used without exposing secrets.

    This is intentionally simple: the local admin must publish to the
    same Supabase project that the mobile app reads from. If SUPABASE_URL
    or SUPABASE_KEY are missing, the app falls back to SQLite and mobile
    will not see the orders.
    """
    url = get_setting("SUPABASE_URL", "").strip()
    key = get_setting("SUPABASE_KEY", "").strip()
    if url and key:
        return {"backend": "supabase", "url": url, "key_present": True}
    return {
        "backend": "sqlite",
        "path": get_setting("WMS_SQLITE_PATH", "data/wms_packing.db"),
        "key_present": bool(key),
        "url_present": bool(url),
    }


def get_repository() -> SQLiteRepository | SupabaseRepository:
    url = get_setting("SUPABASE_URL", "").strip()
    key = get_setting("SUPABASE_KEY", "").strip()
    if url and key:
        return SupabaseRepository(url, key)
    return SQLiteRepository(get_setting("WMS_SQLITE_PATH", "data/wms_packing.db"))
