from pathlib import Path

import duckdb
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
GOLD_DIR = BASE_DIR / "data" / "lake" / "gold"

ABIERTO, TRAD = "Registro abierto", "Registro tradicional"

# (MID, país, tipo de registro, pertenece a la UE). Lista resumida y ajustada a mano:
# registros abiertos más conocidos (según la lista de la ITF) y principales banderas nacionales.
BANDERAS = [
    *[(m, "Panamá", ABIERTO, False) for m in (351, 352, 353, 354, 355, 356, 357, 370, 371, 372, 373, 374)],
    *[(m, "Liberia", ABIERTO, False) for m in (636, 637)],
    (538, "Islas Marshall", ABIERTO, False),
    *[(m, "Bahamas", ABIERTO, False) for m in (308, 309, 311)],
    *[(m, "Malta", ABIERTO, True) for m in (215, 229, 248, 249, 256)],
    *[(m, "Chipre", ABIERTO, True) for m in (209, 210, 212)],
    *[(m, "Antigua y Barbuda", ABIERTO, False) for m in (304, 305)],
    *[(m, "San Vicente y las Granadinas", ABIERTO, False) for m in (375, 376, 377)],
    (616, "Comoras", ABIERTO, False), (319, "Islas Caimán", ABIERTO, False),
    (310, "Bermudas", ABIERTO, False), (312, "Belice", ABIERTO, False),
    (314, "Barbados", ABIERTO, False), (334, "Honduras", ABIERTO, False),
    (236, "Gibraltar", ABIERTO, False), (576, "Vanuatu", ABIERTO, False),
    (577, "Vanuatu", ABIERTO, False), (671, "Togo", ABIERTO, False),
    (457, "Mongolia", ABIERTO, False), (667, "Sierra Leona", ABIERTO, False),
    (511, "Palaos", ABIERTO, False), (677, "Tanzania", ABIERTO, False),
    *[(m, "Camboya", ABIERTO, False) for m in (514, 515)],
    *[(m, "Países Bajos", TRAD, True) for m in (244, 245, 246)],
    *[(m, "Alemania", TRAD, True) for m in (211, 218)],
    (205, "Bélgica", TRAD, True), (224, "España", TRAD, True), (225, "España", TRAD, True),
    *[(m, "Francia", TRAD, True) for m in (226, 227, 228)],
    (247, "Italia", TRAD, True),
    *[(m, "Grecia", TRAD, True) for m in (237, 239, 240, 241)],
    *[(m, "Dinamarca", TRAD, True) for m in (219, 220)],
    *[(m, "Suecia", TRAD, True) for m in (265, 266)],
    (230, "Finlandia", TRAD, True), (261, "Polonia", TRAD, True), (250, "Irlanda", TRAD, True),
    (263, "Portugal", TRAD, True),
    *[(m, "Noruega", TRAD, False) for m in (257, 258, 259)],
    *[(m, "Reino Unido", TRAD, False) for m in (232, 233, 234, 235)],
    *[(m, "Estados Unidos", TRAD, False) for m in (303, 338, 366, 367, 368, 369)],
    *[(m, "China", TRAD, False) for m in (412, 413, 414)],
    *[(m, "Japón", TRAD, False) for m in (431, 432)],
    *[(m, "Corea del Sur", TRAD, False) for m in (440, 441)],
    *[(m, "Singapur", TRAD, False) for m in (563, 564, 565, 566)],
    (477, "Hong Kong", TRAD, False), (525, "Indonesia", TRAD, False), (316, "Canadá", TRAD, False),
    (345, "México", TRAD, False), (271, "Turquía", TRAD, False), (273, "Rusia", TRAD, False),
    (269, "Suiza", TRAD, False), (503, "Australia", TRAD, False), (231, "Islas Feroe", TRAD, False),
]

EU = "AT|BE|BG|HR|CY|CZ|DK|EE|FI|FR|DE|GR|HU|IE|IT|LV|LT|LU|MT|NL|PL|PT|RO|SK|SI|ES|SE"
PUERTOS_UE = "'Netherlands', 'Belgium', 'Germany', 'Spain'"

BARCOS = f"""
WITH barcos AS (
    SELECT mmsi,
           mmsi // 1000000 AS mid,
           arg_max(cargo_category, event_time) AS categoria,
           arg_max(length_meters, event_time) AS eslora,
           arg_max(beam_meters, event_time) AS manga,
           arg_max(draught_meters, event_time) AS calado,
           arg_max(normalized_destination, event_time) AS destino,
           arg_max(dest_port_country, event_time) AS pais_puerto,
           arg_max(dest_unlocode, event_time) AS unlocode
    FROM {{enriched}}
    GROUP BY mmsi
),
flota AS (
    SELECT b.*,
           COALESCE(f.pais, 'Otras banderas') AS bandera,
           COALESCE(f.registro, 'Otros / no catalogado') AS registro,
           COALESCE(f.ue, FALSE) AS bandera_ue,
           (b.pais_puerto IN ({PUERTOS_UE})
            OR regexp_matches(upper(b.destino), '(^|[^A-Z])({EU})\\s?[A-Z]{{{{3}}}}($|[^A-Z])')) AS destino_ue,
           b.eslora * b.manga * b.calado AS volumen_casco
    FROM barcos b
    LEFT JOIN banderas f ON b.mid = f.mid
)
"""


def build_queries(enriched: str):
    base = BARCOS.format(enriched=enriched)
    return [
        (
            "8. FLOTA COMERCIAL (CARGA + TANQUERO) POR TIPO DE REGISTRO DE BANDERA",
            base + """
            SELECT registro,
                   COUNT(*) AS barcos,
                   ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1) AS pct_barcos,
                   ROUND(AVG(eslora), 1) AS eslora_prom_m,
                   ROUND(100.0 * SUM(volumen_casco) / SUM(SUM(volumen_casco)) OVER (), 1) AS pct_volumen_casco
            FROM flota
            WHERE categoria IN ('Carga', 'Tanquero')
            GROUP BY registro
            ORDER BY barcos DESC;
            """,
        ),
        (
            "9. TOP 12 BANDERAS DE LA FLOTA COMERCIAL (CARGA + TANQUERO)",
            base + """
            SELECT bandera, registro,
                   COUNT(*) AS barcos,
                   ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1) AS pct_barcos,
                   ROUND(AVG(eslora), 1) AS eslora_prom_m
            FROM flota
            WHERE categoria IN ('Carga', 'Tanquero')
            GROUP BY bandera, registro
            ORDER BY barcos DESC
            LIMIT 12;
            """,
        ),
        (
            "10. BUQUES COMERCIALES GRANDES (>= 120 m) CON DESTINO A PUERTOS DE LA UE: BANDERA",
            base + """
            SELECT CASE WHEN bandera_ue THEN 'Bandera de la UE' ELSE 'Bandera de fuera de la UE' END AS bandera_grupo,
                   COUNT(*) AS barcos,
                   ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1) AS pct_barcos,
                   SUM((registro = 'Registro abierto')::INT) AS con_registro_abierto
            FROM flota
            WHERE categoria IN ('Carga', 'Tanquero') AND eslora >= 120 AND destino_ue
            GROUP BY 1
            ORDER BY barcos DESC;
            """,
        ),
        (
            "11. CONCENTRACION DE CAPACIDAD EN PUERTOS HOMOLOGADOS (CARGA + TANQUERO)",
            base + """
            SELECT destino AS puerto,
                   COUNT(*) AS barcos,
                   ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1) AS pct_barcos,
                   ROUND(SUM(volumen_casco) / 1e6, 1) AS volumen_casco_millones_m3,
                   ROUND(100.0 * SUM(volumen_casco) / SUM(SUM(volumen_casco)) OVER (), 1) AS pct_volumen
            FROM flota
            WHERE categoria IN ('Carga', 'Tanquero') AND unlocode IS NOT NULL
            GROUP BY destino
            ORDER BY barcos DESC
            LIMIT 8;
            """,
        ),
        (
            "12. VELOCIDAD DE CRUCERO DE BUQUES COMERCIALES GRANDES Y SENSIBILIDAD DEL COMBUSTIBLE",
            f"""
            WITH v AS (
                SELECT sog FROM {enriched}
                WHERE cargo_category IN ('Carga', 'Tanquero')
                  AND length_meters >= 120
                  AND nav_status_label = 'Navegando a motor' AND sog >= 10
            ), r AS (
                SELECT COUNT(*) AS reportes,
                       ROUND(AVG(sog), 1) AS vel_prom_nudos,
                       ROUND(quantile_cont(sog, 0.5), 1) AS vel_mediana_nudos,
                       ROUND(quantile_cont(sog, 0.9), 1) AS vel_p90_nudos,
                       ROUND(100.0 * AVG((sog >= 14)::INT), 1) AS pct_reportes_14_nudos_o_mas
                FROM v
            )
            SELECT r.*,
                   ROUND(100 * (1 - POWER((vel_mediana_nudos - 1) / vel_mediana_nudos, 3)), 1) AS ahorro_diario_pct_por_nudo_menos,
                   ROUND(100 * (1 - POWER((vel_mediana_nudos - 1) / vel_mediana_nudos, 2)), 1) AS ahorro_por_milla_pct_por_nudo_menos
            FROM r;
            """,
        ),
    ]


def main():
    con = duckdb.connect()
    con.execute("INSTALL delta; LOAD delta;")
    con.register("banderas", pd.DataFrame(BANDERAS, columns=["mid", "pais", "registro", "ue"]))
    enriched = f"delta_scan('{GOLD_DIR / 'enriched_events'}')"
    for title, sql in build_queries(enriched):
        print(f"\n{'=' * 75}\n{title}\n{'=' * 75}")
        print(con.execute(sql).df().to_string(index=False))


if __name__ == "__main__":
    main()
