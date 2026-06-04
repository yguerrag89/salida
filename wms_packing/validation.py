from __future__ import annotations

import difflib
import re
from collections import defaultdict

from .models import (
    ExpectedBox,
    InventoryRecord,
    ParsedOrder,
    STATUS_PENDING,
    STATUS_READY,
    STATUS_REVIEW,
)

BASE_RE = re.compile(r"^(?P<base>.+)U\d{3,}$")


def _base_from_barcode(barcode: str) -> str:
    match = BASE_RE.match(barcode.upper())
    return match.group("base") if match else barcode.upper()


def build_inventory_index(records: list[InventoryRecord]) -> dict[str, list[InventoryRecord]]:
    index: dict[str, list[InventoryRecord]] = defaultdict(list)
    for record in records:
        index[record.barcode.upper()].append(record)
    return dict(index)


def build_base_counts(records: list[InventoryRecord]) -> dict[str, int]:
    counts: dict[str, int] = defaultdict(int)
    for record in records:
        counts[_base_from_barcode(record.barcode)] += 1
    return dict(counts)


def suggest_similar_bases(base_code: str, base_counts: dict[str, int], limit: int = 5) -> list[dict[str, object]]:
    base_code = base_code.upper()
    candidates = list(base_counts)
    matches = difflib.get_close_matches(base_code, candidates, n=limit, cutoff=0.78)
    if len(matches) < limit:
        prefix = base_code[:6]
        extras = [candidate for candidate in candidates if candidate.startswith(prefix) and candidate not in matches]
        extras = sorted(extras, key=lambda value: abs(len(value) - len(base_code)))[: limit - len(matches)]
        matches.extend(extras)
    return [{"base_code": match, "available_boxes": base_counts[match]} for match in matches[:limit]]


def validate_order_against_inventory(order: ParsedOrder, inventory: list[InventoryRecord]) -> list[ExpectedBox]:
    index = build_inventory_index(inventory)
    base_counts = build_base_counts(inventory)
    validated: list[ExpectedBox] = []

    for box in order.boxes:
        records = index.get(box.barcode.upper(), [])
        if not records:
            box.status = STATUS_PENDING
            box.suggestions = suggest_similar_bases(box.base_code, base_counts)
            validated.append(box)
            continue

        available_records = [record for record in records if record.available_stock > 0]
        unique_cells = {record.origin_cell for record in available_records if record.origin_cell}
        if len(records) == 1 and len(available_records) == 1 and len(unique_cells) == 1:
            record = available_records[0]
            box.status = STATUS_READY
            box.origin_cell = record.origin_cell
            box.origin_area = record.origin_area
            box.available_stock = record.available_stock
            box.locked_inventory = record.locked_inventory
            box.wms_sku = record.wms_sku
            box.box_type_no = record.box_type_no
        else:
            record = available_records[0] if available_records else records[0]
            box.status = STATUS_REVIEW
            box.origin_cell = record.origin_cell
            box.origin_area = record.origin_area
            box.available_stock = record.available_stock
            box.locked_inventory = record.locked_inventory
            box.wms_sku = record.wms_sku
            box.box_type_no = record.box_type_no
            if not available_records:
                box.notes = "Sin stock disponible o stock bloqueado."
            elif len(records) > 1:
                box.notes = "Barcode duplicado en inventario."
            elif len(unique_cells) != 1:
                box.notes = "Ubicacion origen faltante o contradictoria."
        validated.append(box)
    return validated

