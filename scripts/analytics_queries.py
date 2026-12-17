from pathlib import Path
import duckdb

BASE_DIR = Path(__file__).resolve().parent.parent
GOLD_DIR = BASE_DIR / "data" / "lake" / "gold"

con = duckdb.connect()
# Cargar extensión delta de DuckDB (se descarga automáticamente en Linux/macOS)
con.execute("INSTALL delta; LOAD delta;")

enriched = str(GOLD_DIR / "enriched_events")
routes = str(GOLD_DIR / "routes_and_destinations")
traffic = str(GOLD_DIR / "cargo_traffic_summary")

def run_query(title: str, sql: str):
    print(f"\n{'=' * 75}")
    print(title)
    print('=' * 75)
    df = con.execute(sql).df()
    print(df.to_string(index=False))

# Pregunta 1: Principales puertos de destino (UN/LOCODE y país) y regiones
run_query(
    "1. TOP 10 PUERTOS DE DESTINO Y ZONAS MARITIMAS",
    f"""
    SELECT
        normalized_destination,
        dest_unlocode,
        dest_port_country,
        maritime_zone,
        SUM(distinct_vessels) AS barcos_unicos,
        SUM(position_reports) AS reportes
    FROM delta_scan('{routes}')
    WHERE dest_unlocode IS NOT NULL
    GROUP BY 1, 2, 3, 4
    ORDER BY barcos_unicos DESC, reportes DESC
    LIMIT 10;
    """
)

# Pregunta 2: Características físicas y velocidad promedio por ruta/zona
run_query(
    "2. ESLORA, CALADO Y VELOCIDAD PROMEDIO POR ZONA MARITIMA Y TIPO DE CARGA",
    f"""
    SELECT
        maritime_zone,
        cargo_category,
        ROUND(AVG(avg_length_meters), 2) AS eslora_prom_m,
        ROUND(AVG(avg_draught_meters), 2) AS calado_prom_m,
        ROUND(AVG(avg_speed_knots), 2) AS velocidad_prom_nudos,
        SUM(distinct_vessels) AS barcos_unicos
    FROM delta_scan('{routes}')
    GROUP BY 1, 2
    ORDER BY barcos_unicos DESC
    LIMIT 15;
    """
)

# Pregunta 3: Distribución del tráfico por categoría de carga/embarcación
run_query(
    "3. DISTRIBUCION DEL TRAFICO POR CATEGORIA DE CARGA",
    f"""
    SELECT
        cargo_category,
        SUM(distinct_vessels) AS barcos_unicos,
        SUM(total_reports) AS total_reportes,
        ROUND(100.0 * SUM(total_reports) / (SELECT SUM(total_reports) FROM delta_scan('{traffic}')), 2) AS pct_reportes
    FROM delta_scan('{traffic}')
    GROUP BY 1
    ORDER BY total_reportes DESC;
    """
)

# Pregunta 4: Países de bandera y zonas con mayor tráfico
run_query(
    "4. TOP 10 PAISES DE BANDERA Y ZONAS CON MAYOR TRAFICO",
    f"""
    SELECT
        flag_country,
        maritime_zone,
        SUM(distinct_vessels) AS barcos_unicos,
        SUM(total_reports) AS total_reportes
    FROM delta_scan('{traffic}')
    GROUP BY 1, 2
    ORDER BY total_reportes DESC
    LIMIT 10;
    """
)

# Pregunta 5: Velocidades promedio y máximas por región y tipo de buque
run_query(
    "5. VELOCIDADES PROMEDIO Y MAXIMAS POR REGION Y TIPO DE BUQUE",
    f"""
    SELECT
        maritime_zone,
        cargo_category,
        ROUND(AVG(avg_speed_knots), 2) AS vel_promedio_nudos,
        ROUND(MAX(max_speed_knots), 2) AS vel_maxima_nudos
    FROM delta_scan('{traffic}')
    GROUP BY 1, 2
    ORDER BY vel_maxima_nudos DESC
    LIMIT 15;
    """
)

# Pregunta 6: Muestra de eventos enriquecidos (posición + estado + catálogos)
run_query(
    "6. MUESTRA DE EVENTOS ENRIQUECIDOS (CRUCE DINAMICO + ESTATICO + CATALOGOS)",
    f"""
    SELECT
        mmsi,
        vessel_name,
        flag_country,
        cargo_category,
        nav_status_label,
        maritime_zone,
        ROUND(sog, 2) AS sog_nudos,
        normalized_destination
    FROM delta_scan('{enriched}')
    WHERE cargo_category != 'Sin datos estáticos'
    LIMIT 10;
    """
)

# Pregunta 7: Cobertura de enriquecimiento estático
run_query(
    "7. COBERTURA DE DATOS ESTATICOS EN EVENTOS GOLD",
    f"""
    SELECT
        CASE
            WHEN cargo_category = 'Sin datos estáticos' THEN 'Sin datos estáticos (solo Posición)'
            ELSE 'Enriquecido completo (Posición + Estático)'
        END AS estado_cobertura,
        COUNT(*) AS eventos,
        ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM delta_scan('{enriched}')), 2) AS porcentaje
    FROM delta_scan('{enriched}')
    GROUP BY 1
    ORDER BY eventos DESC;
    """
)