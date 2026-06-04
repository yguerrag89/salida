from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


STATUS_PENDING = "pendiente"
STATUS_READY = "listo_para_escanear"
STATUS_REVIEW = "requiere_revision"
STATUS_SCANNED = "escaneado"
STATUS_MISSING = "faltante"
STATUS_CLOSED = "cerrado"


@dataclass(slots=True)
class OrderLine:
    order_id: str
    line_no: int
    warehouse: str
    container: str
    base_code: str
    source_qr: str
    quantity: int
    cbm: float | None = None


@dataclass(slots=True)
class ExpectedBox:
    order_id: str
    barcode: str
    base_code: str
    sequence_no: int
    source_qr: str = ""
    warehouse: str = ""
    container: str = ""
    cbm: float | None = None
    wms_sku: str = ""
    box_type_no: str = ""
    origin_cell: str = ""
    origin_area: str = ""
    available_stock: float = 0
    locked_inventory: float = 0
    status: str = STATUS_PENDING
    suggestions: list[dict[str, Any]] = field(default_factory=list)
    confirmed_origin_cell: str = ""
    scanned_by: str = ""
    scanned_at: datetime | None = None
    notes: str = ""


@dataclass(slots=True)
class InventoryRecord:
    barcode: str
    origin_cell: str
    origin_area: str
    available_stock: float
    locked_inventory: float
    total_stock: float
    wms_sku: str
    box_type_no: str
    product_name: str = ""
    product_alias: str = ""
    warehouse: str = ""
    customer: str = ""


@dataclass(slots=True)
class ParsedOrder:
    order_id: str
    customer_name: str
    lines: list[OrderLine]
    boxes: list[ExpectedBox]
    source_file: str = ""

