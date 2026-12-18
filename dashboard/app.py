import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import duckdb
import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(
    page_title="Monitor AIS — Arquitectura Medallion",
    page_icon="🚢",
    layout="wide",
)

BASE_DIR = Path(__file__).resolve().parent.parent

# Cargar variables desde .env para autenticación con Cassandra
env_path = BASE_DIR / ".env"
if env_path.exists():
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, val = line.split("=", 1)
            os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))

GOLD_DIR = BASE_DIR / "data" / "lake" / "gold"
LIVE_CONSUMER_SCRIPT = BASE_DIR / "scripts" / "live_consumer.py"
RUN_ETAPA4_SCRIPT = BASE_DIR / "spark" / "run_etapa4.sh"

GOLD_DIR = BASE_DIR / "data" / "lake" / "gold"
LIVE_CONSUMER_SCRIPT = BASE_DIR / "scripts" / "live_consumer.py"
RUN_ETAPA4_SCRIPT = BASE_DIR / "spark" / "run_etapa4.sh"


# ---------------------------------------------------------------------------
# Utilidades de estado de servicios (no bloqueantes)
# ---------------------------------------------------------------------------
def is_port_open(host: str, port: int, timeout: float = 0.6) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def get_cassandra_credentials() -> tuple[str, int, str, str]:
    host = os.getenv("CASSANDRA_HOST", "127.0.0.1")
    port = int(os.getenv("CASSANDRA_PORT", "9042"))
    user = os.getenv("CASSANDRA_ANALYST_USER", os.getenv("CASSANDRA_USER", "ais_analyst"))
    password = os.getenv("CASSANDRA_ANALYST_PASSWORD", os.getenv("CASSANDRA_PASSWORD", ""))
    return host, port, user, password


@st.cache_data(ttl=300)
def load_gold_tables():
    con = duckdb.connect()
    con.execute("INSTALL delta; LOAD delta;")
    enriched = con.execute(f"SELECT * FROM delta_scan('{GOLD_DIR / 'enriched_events'}')").df()
    routes = con.execute(f"SELECT * FROM delta_scan('{GOLD_DIR / 'routes_and_destinations'}')").df()
    traffic = con.execute(f"SELECT * FROM delta_scan('{GOLD_DIR / 'cargo_traffic_summary'}')").df()
    con.close()
    return enriched, routes, traffic


CATEGORY_COLORS = {
    "Sin datos estáticos": "black",
    "No especificado": "#2ca02c",
    "Carga": "#d62728",
    "Pasajeros": "#ff7f0e",
    "Servicio y Remolque": "#9467bd",
    "Tanquero": "#8c564b",
    "Recreo y Vela": "#bcbd22",
    "Pesca": "#e377c2",
    "Búsqueda y Rescate": "#ffd700",
    "Militar y Oficial": "#7f7f7f",
}


def fetch_live_vessels(limit: int = 500) -> pd.DataFrame:
    from cassandra.auth import PlainTextAuthProvider
    from cassandra.cluster import Cluster

    host, port, user, password = get_cassandra_credentials()
    auth = PlainTextAuthProvider(username=user, password=password) if password else None
    cluster = Cluster([host], port=port, auth_provider=auth, connect_timeout=3)
    session = cluster.connect("ais")
    try:
        rows = session.execute(f"SELECT * FROM vessel_latest LIMIT {limit};")
        return pd.DataFrame(list(rows))
    finally:
        cluster.shutdown()


# ---------------------------------------------------------------------------
# Estado de sesión para procesos en segundo plano
# ---------------------------------------------------------------------------
if "ingestor_proc" not in st.session_state:
    st.session_state.ingestor_proc = None

def is_ingestor_running() -> bool:
    proc = st.session_state.ingestor_proc
    return proc is not None and proc.poll() is None


# ---------------------------------------------------------------------------
# Barra lateral: Estado, Control de Stream, Batch y Filtros
# ---------------------------------------------------------------------------
cass_host, cass_port, _, _ = get_cassandra_credentials()
cass_up = is_port_open(cass_host, cass_port)
spark_up = is_port_open("127.0.0.1", 7077) or is_port_open("127.0.0.1", 8080)

st.sidebar.title("Control del Pipeline")

st.sidebar.markdown("**Estado de servicios:**")
st.sidebar.markdown(f"- Cassandra (`:{cass_port}`): {'🟢 ACTIVO' if cass_up else '🔴 APAGADO'}")
st.sidebar.markdown(f"- Spark Master: {'🟢 ACTIVO' if spark_up else '🔴 APAGADO'}")

st.sidebar.divider()
st.sidebar.markdown("**Control del Stream en vivo:**")

if is_ingestor_running():
    st.sidebar.success("Ingesta en ejecución (PID: " + str(st.session_state.ingestor_proc.pid) + ")")
    if st.sidebar.button("⏹ Detener ingesta", use_container_width=True):
        st.session_state.ingestor_proc.terminate()
        try:
            st.session_state.ingestor_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            st.session_state.ingestor_proc.kill()
        st.session_state.ingestor_proc = None
        st.rerun()
else:
    start_disabled = not cass_up or not LIVE_CONSUMER_SCRIPT.exists()
    if st.sidebar.button("▶ Iniciar ingesta", disabled=start_disabled, use_container_width=True):
        st.session_state.ingestor_proc = subprocess.Popen(
            [sys.executable, str(LIVE_CONSUMER_SCRIPT), "--duration", "3600"], # 1 hora (o el número que se desee)
            cwd=str(BASE_DIR),
        )
        st.rerun()
    if not cass_up:
        st.sidebar.caption("Enciende Cassandra para habilitar la ingesta en vivo.")
    elif not LIVE_CONSUMER_SCRIPT.exists():
        st.sidebar.caption("No se encontró `scripts/live_consumer.py`.")

st.sidebar.divider()
st.sidebar.markdown("**Procesamiento Batch (Medallion):**")
if st.sidebar.button(
    "🔄 Actualizar capa Gold (Spark)",
    disabled=not spark_up or not RUN_ETAPA4_SCRIPT.exists(),
    use_container_width=True,
):
    with st.spinner("Ejecutando pipeline Bronze → Silver → Gold en Spark..."):
        res = subprocess.run(
            ["bash", str(RUN_ETAPA4_SCRIPT)],
            cwd=str(BASE_DIR),
            capture_output=True,
            text=True,
        )
    if res.returncode == 0:
        load_gold_tables.clear()
        st.sidebar.success("Capa Gold actualizada correctamente.")
        st.rerun()
    else:
        st.sidebar.error("Error al ejecutar Spark.")
        st.sidebar.code(res.stderr[-400:] if res.stderr else res.stdout[-400:])

if not spark_up:
    st.sidebar.caption("Requiere el clúster Spark activo para reprocesar datos:")
    st.sidebar.code(
        "docker compose --env-file .env -f infra/spark/docker-compose.yml start",
        language="bash",
    )

st.sidebar.divider()
auto_refresh = st.sidebar.selectbox("Auto-refresh en vivo (seg)", [0, 3, 5, 10], index=0)

# ---------------------------------------------------------------------------
# Encabezado principal y pestañas
# ---------------------------------------------------------------------------
st.title("🚢 Monitor de Tráfico Marítimo AIS")
st.caption("Arquitectura Medallion — Capa de velocidad (Cassandra) y Capa analítica (Delta Lake Gold + DuckDB)")

tab_live, tab_gold = st.tabs(["📡 En vivo (Cassandra)", "📊 Histórico / Analítica (Gold)"])

# ---------------------------------------------------------------------------
# PESTANA 1: EN VIVO (CASSANDRA)
# ---------------------------------------------------------------------------
with tab_live:
    if not cass_up:
        st.warning(
            "Cassandra está apagado en este momento. La pestaña **Histórico / Analítica (Gold)** "
            "sigue funcionando al 100 % con los datos locales."
        )
        st.code("docker compose -f infra/cassandra/docker-compose.yml start", language="bash")
    else:
        try:
            df_live = fetch_live_vessels(limit=50000)

            # Guardar hora de inicio de sesión para detectar eventos nuevos reales
            if "live_session_start" not in st.session_state:
                st.session_state.live_session_start = pd.Timestamp.utcnow().tz_localize(None)

            last_event_str = "Sin datos"
            new_events_count = 0

            if not df_live.empty and "event_time" in df_live.columns:
                ts = pd.to_datetime(df_live["event_time"], errors="coerce")
                # Quitar zona horaria si viene con tz para comparar de forma segura
                if ts.dt.tz is not None:
                    ts = ts.dt.tz_convert(None)
                max_ts = ts.max()
                if pd.notna(max_ts):
                    last_event_str = max_ts.strftime("%Y-%m-%d %H:%M:%S")
                new_events_count = int((ts >= st.session_state.live_session_start).sum())
                df_live = df_live.assign(event_time=ts).sort_values("event_time", ascending=False)
                df_live["estado"] = (
                    df_live["event_time"] >= st.session_state.live_session_start
                ).map({True: "Nuevo en esta sesión", False: "Previo"})

            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Eventos nuevos (sesión)", f"{new_events_count:,}")
            c2.metric("Último evento (UTC)", last_event_str)
            c3.metric("Barcos en Cassandra", f"{len(df_live):,}")
            c4.metric("Stream local", "ACTIVO" if is_ingestor_running() else "EN ESPERA")

            if not df_live.empty and {"latitude", "longitude"}.issubset(df_live.columns):
                map_live = df_live.head(500).dropna(subset=["latitude", "longitude"])
                if not map_live.empty:
                    st.caption(
                        "Mapa con los 500 barcos de actividad más reciente. "
                        "Negro: dato previo a esta sesión. Rojo: llegó durante esta sesión."
                    )
                    fig_live = px.scatter_map(
                        map_live,
                        lat="latitude",
                        lon="longitude",
                        color="estado" if "estado" in map_live.columns else None,
                        color_discrete_map={"Previo": "black", "Nuevo en esta sesión": "red"},
                        hover_name="mmsi" if "mmsi" in map_live.columns else None,
                        hover_data=[c for c in ["name", "sog", "cog", "nav_status", "updated_at"] if c in map_live.columns],
                        zoom=1.5,
                        height=420,
                    )
                    fig_live.update_layout(
                        map_style="open-street-map",
                        margin={"r": 0, "t": 0, "l": 0, "b": 0},
                    )
                    st.plotly_chart(fig_live, use_container_width=True)
            else:
                st.info("No hay registros aún en `ais.vessel_latest`. Inicia la ingesta para ver barcos en vivo.")

            st.subheader("Últimos registros en Cassandra")
            st.dataframe(df_live.head(50), use_container_width=True, hide_index=True)

            if auto_refresh > 0:
                time.sleep(auto_refresh)
                st.rerun()

        except Exception as e:
            st.error(f"No se pudo leer `ais.vessel_latest` en Cassandra: {e}")

# ---------------------------------------------------------------------------
# PESTANA 2: HISTÓRICO / ANALÍTICA (DELTA LAKE GOLD + DUCKDB)
# ---------------------------------------------------------------------------
with tab_gold:
    if not GOLD_DIR.exists():
        st.error(f"No se encontró la capa Gold en `{GOLD_DIR}`. Ejecuta `bash spark/run_etapa4.sh`.")
        st.stop()

    enriched, routes, traffic = load_gold_tables()

    # Filtros en línea para no saturar la barra lateral
    f1, f2, f3 = st.columns([2, 2, 1.5])
    with f1:
        zonas = ["Todas"] + sorted(enriched["maritime_zone"].dropna().unique().tolist())
        zona_sel = st.selectbox("Zona marítima", zonas)
    with f2:
        categorias = ["Todas"] + sorted(enriched["cargo_category"].dropna().unique().tolist())
        cat_sel = st.selectbox("Categoría de carga", categorias)
    with f3:
        st.write("")
        solo_estaticos = st.checkbox("Solo datos estáticos completos", value=False)

    df_map = enriched.copy()
    df_traffic = traffic.copy()
    df_routes = routes.copy()

    if zona_sel != "Todas":
        df_map = df_map[df_map["maritime_zone"] == zona_sel]
        df_traffic = df_traffic[df_traffic["maritime_zone"] == zona_sel]
        df_routes = df_routes[df_routes["maritime_zone"] == zona_sel]

    if cat_sel != "Todas":
        df_map = df_map[df_map["cargo_category"] == cat_sel]
        df_traffic = df_traffic[df_traffic["cargo_category"] == cat_sel]
        df_routes = df_routes[df_routes["cargo_category"] == cat_sel]

    if solo_estaticos:
        df_map = df_map[df_map["cargo_category"] != "Sin datos estáticos"]
        df_traffic = df_traffic[df_traffic["cargo_category"] != "Sin datos estáticos"]
        df_routes = df_routes[df_routes["cargo_category"] != "Sin datos estáticos"]

    # KPIs (responden a los filtros de arriba)
    k1, k2, k3, k4, k5, k6 = st.columns(6)
    k1.metric("Eventos Gold", f"{len(df_map):,}")
    k2.metric("Buques únicos (MMSI)", f"{df_map['mmsi'].nunique():,}")
    sog_valid = df_map["sog"].dropna()
    en_mov = sog_valid[sog_valid >= 0.5]
    pct_mov = len(en_mov) / len(sog_valid) * 100 if len(sog_valid) else 0.0
    k3.metric("En movimiento", f"{pct_mov:.1f}%", help="Reportes con velocidad >= 0.5 nudos, sobre los reportes que traen velocidad.")
    k4.metric("Mediana vel. en mov. (nudos)", f"{en_mov.median():.1f}" if len(en_mov) else "—")
    k5.metric("Vel. máxima (nudos)", f"{sog_valid.max():.1f}" if len(sog_valid) else "—", help="Tras el filtro de Silver: velocidades > 50 nudos se anulan.")
    pct_enrich = (
        (df_map["cargo_category"] != "Sin datos estáticos").mean() * 100
        if not df_map.empty else 0.0
    )
    k6.metric("Cobertura estática", f"{pct_enrich:.1f}%")

    # Mapa histórico
    st.subheader("Mapa de posiciones históricas (enriched_events)")
    map_valid = df_map.dropna(subset=["latitude", "longitude"])
    if not map_valid.empty:
        fig_map = px.scatter_map(
            map_valid,
            lat="latitude",
            lon="longitude",
            color="cargo_category",
            color_discrete_map=CATEGORY_COLORS,
            hover_name="vessel_name",
            hover_data=["mmsi", "flag_country", "nav_status_label", "sog", "normalized_destination"],
            zoom=1.5,
            height=440,
        )
        fig_map.update_layout(
            map_style="open-street-map",
            margin={"r": 0, "t": 0, "l": 0, "b": 0},
        )
        st.plotly_chart(fig_map, use_container_width=True)
    else:
        st.info("No hay coordenadas válidas para los filtros seleccionados.")

    # Gráficas de tráfico
    g_left, g_right = st.columns(2)
    with g_left:
        st.subheader("Tráfico por zona marítima")
        if not df_traffic.empty:
            tz = (
                df_traffic.groupby("maritime_zone", as_index=False)["total_reports"]
                .sum()
                .sort_values("total_reports", ascending=True)
            )
            fig_z = px.bar(
                tz, x="total_reports", y="maritime_zone", orientation="h",
                labels={"total_reports": "Reportes", "maritime_zone": ""},
            )
            fig_z.update_layout(height=360, margin={"r": 10, "t": 10, "l": 10, "b": 10})
            st.plotly_chart(fig_z, use_container_width=True)
        else:
            st.info("Sin datos de tráfico para estos filtros.")

    with g_right:
        st.subheader("Distribución por tipo de carga")
        df_cat = traffic.copy()
        if zona_sel != "Todas":
            df_cat = df_cat[df_cat["maritime_zone"] == zona_sel]
        if solo_estaticos:
            df_cat = df_cat[df_cat["cargo_category"] != "Sin datos estáticos"]
        if not df_cat.empty:
            tc = (
                df_cat.groupby("cargo_category", as_index=False)["total_reports"]
                .sum()
                .sort_values("total_reports", ascending=True)
            )
            tc["pct"] = (100 * tc["total_reports"] / tc["total_reports"].sum()).round(1)
            tc["etiqueta"] = tc["pct"].astype(str) + " %"
            tc["resaltar"] = tc["cargo_category"].map(
                lambda c: "Seleccionada" if c == cat_sel else "Otras"
            )
            fig_c = px.bar(
                tc, x="total_reports", y="cargo_category", orientation="h",
                color="resaltar", text="etiqueta",
                color_discrete_map={"Seleccionada": "red", "Otras": "#444444"},
                labels={"total_reports": "Reportes", "cargo_category": ""},
            )
            fig_c.update_layout(height=360, margin={"r": 10, "t": 10, "l": 10, "b": 10}, showlegend=False)
            st.plotly_chart(fig_c, use_container_width=True)
            st.caption("Muestra todas las categorías de la zona elegida; la categoría del filtro se resalta en rojo.")
        else:
            st.info("Sin datos de carga para estos filtros.")

    # Puertos UN/LOCODE
    st.subheader("Puertos de destino homologados (UN/LOCODE)")
    routes_norm = df_routes[df_routes["dest_unlocode"].notna()]
    if not routes_norm.empty:
        st.dataframe(
            routes_norm.sort_values("distinct_vessels", ascending=False),
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("No hay destinos con código UN/LOCODE para los filtros actuales.")