from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import av
import cv2
import streamlit as st
from streamlit_webrtc import RTCConfiguration, VideoProcessorBase, WebRtcMode, webrtc_streamer

from wms_packing.auth import login_box
from wms_packing.config import get_ice_servers, get_setting
from wms_packing.models import STATUS_MISSING, STATUS_REVIEW, STATUS_SCANNED
from wms_packing.scanner import decode_barcode_from_array
from wms_packing.storage import get_repository

st.set_page_config(page_title="Escaner WMS", layout="centered")

operator = login_box("Escaner WMS")
if not operator:
    st.stop()

if not get_setting("SUPABASE_URL") or not get_setting("SUPABASE_KEY"):
    st.error("Faltan SUPABASE_URL y/o SUPABASE_KEY en Streamlit Cloud > Settings > Secrets.")
    st.stop()

repo = get_repository()
st.title("Escaner WMS")
st.sidebar.caption("Base activa: Supabase")


class LiveBarcodeProcessor(VideoProcessorBase):
    def __init__(self, order_id: str, operator: str) -> None:
        self.order_id = order_id
        self.operator = operator
        self.repo = get_repository()
        self.lock = threading.Lock()
        self.frame_count = 0
        self.last_code = ""
        self.last_message = ""
        self.last_ok = False
        self.last_scan_ts = 0.0

    def recv(self, frame: av.VideoFrame) -> av.VideoFrame:
        image_bgr = frame.to_ndarray(format="bgr24")
        self.frame_count += 1

        if self.frame_count % 8 == 0:
            image_rgb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
            decoded = decode_barcode_from_array(image_rgb).upper().strip()
            now = time.time()
            if decoded and (decoded != self.last_code or now - self.last_scan_ts > 4):
                ok, message = self.repo.record_scan(self.order_id, decoded, self.operator, "")
                with self.lock:
                    self.last_code = decoded
                    self.last_message = message
                    self.last_ok = ok
                    self.last_scan_ts = now

        with self.lock:
            label = f"{self.last_code} - {self.last_message}" if self.last_code else "Buscando codigo..."
            color = (0, 180, 0) if self.last_ok else (0, 0, 220)
        cv2.rectangle(image_bgr, (0, 0), (image_bgr.shape[1], 54), (0, 0, 0), -1)
        cv2.putText(image_bgr, label[:70], (12, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2, cv2.LINE_AA)
        return av.VideoFrame.from_ndarray(image_bgr, format="bgr24")

    def latest_result(self) -> tuple[str, bool, str]:
        with self.lock:
            return self.last_code, self.last_ok, self.last_message


try:
    orders = repo.list_orders()
except Exception as exc:
    st.error("No se pudo conectar a Supabase. Revisa SUPABASE_URL, SUPABASE_KEY y que ejecutaste supabase_schema.sql.")
    st.exception(exc)
    st.stop()
if orders.empty:
    st.info("No hay pedidos publicados.")
    st.stop()

available_orders = orders[orders["status"] != "cerrado"] if "status" in orders else orders
order_id = st.selectbox("Pedido", available_orders["order_id"].tolist())
boxes = repo.get_boxes(order_id)
if boxes.empty:
    st.warning("Este pedido no tiene cajas publicadas.")
    st.stop()

total = len(boxes)
scanned = int((boxes["status"] == STATUS_SCANNED).sum())
missing = int((boxes["status"] == STATUS_MISSING).sum())
review = int((boxes["status"] == STATUS_REVIEW).sum())
pending = total - scanned
st.progress(scanned / total if total else 0)
cols = st.columns(4)
cols[0].metric("Escaneadas", scanned)
cols[1].metric("Pendientes", pending)
cols[2].metric("Faltantes", missing)
cols[3].metric("Revision", review)

with st.form("scan_form", clear_on_submit=True):
    barcode = st.text_input("Barcode de caja", placeholder="YLB072764U001").upper().strip()
    origin_cell = st.text_input("Ubicacion origen si la app la solicita", placeholder="cellNo")
    submitted = st.form_submit_button("Validar escaneo", type="primary")
    if submitted and barcode:
        ok, message = repo.record_scan(order_id, barcode, operator, origin_cell.strip())
        if ok:
            st.success(message)
        else:
            st.error(message)
        st.rerun()

with st.expander("Escaner en vivo con camara", expanded=True):
    rtc_configuration = RTCConfiguration({"iceServers": get_ice_servers()})
    ctx = webrtc_streamer(
        key=f"live-barcode-{order_id}",
        mode=WebRtcMode.SENDRECV,
        rtc_configuration=rtc_configuration,
        media_stream_constraints={
            "video": {"facingMode": {"ideal": "environment"}},
            "audio": False,
        },
        video_processor_factory=lambda: LiveBarcodeProcessor(order_id, operator),
        async_processing=True,
    )

    if ctx.video_processor:
        code, ok, message = ctx.video_processor.latest_result()
        if code:
            st.success(f"{code}: {message}") if ok else st.error(f"{code}: {message}")
            if st.button("Actualizar lista"):
                st.rerun()

st.subheader("Pendientes")
pending_boxes = boxes[~boxes["status"].isin([STATUS_SCANNED, STATUS_MISSING])].copy()
st.dataframe(
    pending_boxes[["barcode", "base_code", "sequence_no", "status", "origin_cell", "notes"]].head(100),
    use_container_width=True,
    height=300,
)

with st.expander("Marcar faltante"):
    missing_barcode = st.selectbox("Caja faltante", pending_boxes["barcode"].tolist() if not pending_boxes.empty else [])
    note = st.text_input("Nota")
    if st.button("Registrar faltante", disabled=not missing_barcode):
        repo.mark_missing(order_id, missing_barcode, operator, note)
        st.success("Faltante registrado.")
        st.rerun()

if pending_boxes.empty:
    if st.button("Cerrar pedido", type="primary"):
        repo.close_order(order_id)
        st.success("Pedido cerrado.")
        st.rerun()

