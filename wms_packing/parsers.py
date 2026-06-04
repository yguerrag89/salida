from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import BinaryIO

import pandas as pd
from openpyxl import load_workbook

from .models import ExpectedBox, InventoryRecord, OrderLine, ParsedOrder


def _text(value: object) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _to_float(value: object) -> float | None:
    text = _text(value)
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _to_int(value: object) -> int:
    number = _to_float(value)
    if number is None:
        return 0
    return int(number)


def _norm(value: object) -> str:
    text = unicodedata.normalize("NFKD", _text(value))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", text).lower()


def _find_header_row(ws) -> int:
    for row in ws.iter_rows():
        labels = [_norm(cell.value) for cell in row]
        joined = " | ".join(labels)
        if "codigo origen" in joined and "cantidad" in joined:
            return row[0].row
    raise ValueError("No se encontro la fila de encabezados con Codigo origen y CANTIDAD.")


def _column_map(ws, header_row: int) -> dict[str, int]:
    aliases = {
        "warehouse": ["bodega"],
        "container": ["contenedor"],
        "base_code": ["codigo origen"],
        "source_qr": ["codigo qr"],
        "quantity": ["cantidad"],
        "cbm": ["cbm"],
    }
    result: dict[str, int] = {}
    for cell in ws[header_row]:
        label = _norm(cell.value)
        for key, needles in aliases.items():
            if any(needle in label for needle in needles):
                result[key] = cell.column
    missing = {"base_code", "quantity"} - set(result)
    if missing:
        raise ValueError(f"Faltan columnas obligatorias en pedido: {', '.join(sorted(missing))}")
    return result


def parse_order_workbook(path_or_file: str | Path | BinaryIO, source_file: str = "") -> ParsedOrder:
    wb = load_workbook(path_or_file, data_only=True)
    ws = wb.active
    order_id = _text(ws["J3"].value)
    if not order_id:
        raise ValueError("No se encontro el numero de pedido en J3.")

    customer_name = ""
    for row in ws.iter_rows():
        values = [_text(cell.value) for cell in row]
        if any("NOMBRE DEL CLIENTE" in value for value in values):
            for value in reversed(values):
                if value and "NOMBRE DEL CLIENTE" not in value and "客户名称" not in value:
                    customer_name = value
                    break
            break

    header_row = _find_header_row(ws)
    columns = _column_map(ws, header_row)
    lines: list[OrderLine] = []

    row_no = header_row + 1
    while row_no <= ws.max_row:
        base_code = _text(ws.cell(row_no, columns["base_code"]).value).upper()
        if not base_code:
            row_no += 1
            continue
        if base_code in {"合计", "TOTAL"}:
            break
        quantity = _to_int(ws.cell(row_no, columns["quantity"]).value)
        if quantity <= 0:
            row_no += 1
            continue
        line = OrderLine(
            order_id=order_id,
            line_no=len(lines) + 1,
            warehouse=_text(ws.cell(row_no, columns.get("warehouse", 0)).value) if columns.get("warehouse") else "",
            container=_text(ws.cell(row_no, columns.get("container", 0)).value) if columns.get("container") else "",
            base_code=base_code,
            source_qr=_text(ws.cell(row_no, columns.get("source_qr", 0)).value) if columns.get("source_qr") else "",
            quantity=quantity,
            cbm=_to_float(ws.cell(row_no, columns.get("cbm", 0)).value) if columns.get("cbm") else None,
        )
        lines.append(line)
        row_no += 1

    boxes: list[ExpectedBox] = []
    for line in lines:
        for sequence_no in range(1, line.quantity + 1):
            boxes.append(
                ExpectedBox(
                    order_id=order_id,
                    barcode=f"{line.base_code}U{sequence_no:03d}",
                    base_code=line.base_code,
                    sequence_no=sequence_no,
                    source_qr=line.source_qr,
                    warehouse=line.warehouse,
                    container=line.container,
                    cbm=line.cbm,
                )
            )

    return ParsedOrder(
        order_id=order_id,
        customer_name=customer_name,
        lines=lines,
        boxes=boxes,
        source_file=source_file,
    )


def parse_inventory_workbook(path_or_file: str | Path | BinaryIO) -> list[InventoryRecord]:
    df = pd.read_excel(path_or_file, dtype=str).fillna("")
    required = {
        "Customize Barcode/自定义箱条码": "barcode",
        "cellNo": "origin_cell",
        "Area/库区": "origin_area",
        "Available stock/可用库存": "available_stock",
        "Locked Inventory/锁定库存": "locked_inventory",
        "Total Stock/总库存": "total_stock",
        "sku": "wms_sku",
        "Box type No./箱类型号": "box_type_no",
    }
    missing = [column for column in required if column not in df.columns]
    if missing:
        raise ValueError(f"Faltan columnas obligatorias en inventario: {', '.join(missing)}")

    records: list[InventoryRecord] = []
    for _, row in df.iterrows():
        barcode = _text(row["Customize Barcode/自定义箱条码"]).upper()
        if not barcode:
            continue
        records.append(
            InventoryRecord(
                barcode=barcode,
                origin_cell=_text(row["cellNo"]),
                origin_area=_text(row["Area/库区"]),
                available_stock=float(pd.to_numeric(row["Available stock/可用库存"], errors="coerce") or 0),
                locked_inventory=float(pd.to_numeric(row["Locked Inventory/锁定库存"], errors="coerce") or 0),
                total_stock=float(pd.to_numeric(row["Total Stock/总库存"], errors="coerce") or 0),
                wms_sku=_text(row["sku"]),
                box_type_no=_text(row["Box type No./箱类型号"]),
                product_name=_text(row.get("Product name/产品名称", "")),
                product_alias=_text(row.get("Product alias/产品别名", "")),
                warehouse=_text(row.get("Warehouse/仓库", "")),
                customer=_text(row.get("Customer/客户", "")),
            )
        )
    return records

