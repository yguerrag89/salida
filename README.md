# App movil para Streamlit Cloud

Esta carpeta contiene la app que se despliega en Streamlit Cloud.

## Archivo principal

En Streamlit Cloud selecciona:

```text
streamlit_cloud_mobile/app.py
```

## Secrets requeridos

Configura en **Settings > Secrets**:

```toml
SUPABASE_URL = "https://TU-PROYECTO.supabase.co"
SUPABASE_KEY = "TU_SUPABASE_KEY"
DESTINATION_LOCATION = "SALIDA"

[auth.users]
admin = "cambia-esta-clave"
operador1 = "clave-operador-1"
```

La app movil no carga Excel ni genera movimientos; solo lee pedidos publicados y registra escaneos.

## Camara en vivo

Si aparece este mensaje:

```text
Connection is taking longer than expected. Check your network or ask the developer for STUN/TURN settings if the problem persists.
```

la app cargo, pero WebRTC no logro conectar el video de la camara. Primero prueba:

- Abrir la app con URL `https://...streamlit.app`, no `http`.
- Dar permiso de camara en el navegador.
- Probar otra red, por ejemplo datos moviles en vez de WiFi corporativo.
- Cerrar VPN/proxy si aplica.

Si persiste, agrega un servidor TURN en **Settings > Secrets**:

```toml
RTC_ICE_SERVERS_JSON = '[{"urls":["stun:stun.l.google.com:19302"]},{"urls":["turn:TU-TURN:3478"],"username":"USUARIO","credential":"PASSWORD"}]'
```

El TURN lo puedes obtener con proveedores como Twilio, Metered o Xirsys.
