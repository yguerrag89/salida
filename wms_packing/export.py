from __future__ import annotations

from io import BytesIO

import pandas as pd

from .models import STATUS_SCANNED


MOVEMENT_COLUMNS = [
    "pedido",
    "barcode_caja",
    "sku_wms",
    "ubicacion_origen",
    "ubicacion_destino",
    "operador",
    "fecha_hora",
    "estado",
    "codigo_base",
    "codigo_qr_referencia",
    "contenedor",
]


def build_movement_dataframe(boxes: pd.DataFrame, destination_location: str) -> pd.DataFrame:
    if boxes.empty:
        return pd.DataFrame(columns=MOVEMENT_COLUMNS)
    scanned = boxes[boxes["status"] == STATUS_SCANNED].copy()
    if scanned.empty:
        return pd.DataFrame(columns=MOVEMENT_COLUMNS)
    return pd.DataFrame(
        {
            "pedido": scanned["order_id"],
            "barcode_caja": scanned["barcode"],
            "sku_wms": scanned.get("wms_sku", ""),
            "ubicacion_origen": scanned.get("confirmed_origin_cell", "").fillna("").where(
                scanned.get("confirmed_origin_cell", "").fillna("") != "",
                scanned.get("origin_cell", ""),
            ),
            "ubicacion_destino": destination_location,
            "operador": scanned.get("scanned_by", ""),
            "fecha_hora": scanned.get("scanned_at", ""),
            "estado": scanned["status"],
            "codigo_base": scanned["base_code"],
            "codigo_qr_referencia": scanned.get("source_qr", ""),
            "contenedor": scanned.get("container", ""),
        }
    )


def dataframe_to_xlsx_bytes(df: pd.DataFrame, sheet_name: str = "Movimiento") -> bytes:
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name=sheet_name, index=False)
        ws = writer.book[sheet_name]
        ws.freeze_panes = "A2"
        for column_cells in ws.columns:
            max_len = max(len(str(cell.value or "")) for cell in column_cells)
            ws.column_dimensions[column_cells[0].column_letter].width = min(max(max_len + 2, 12), 40)
    return output.getvalue()

