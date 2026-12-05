import os
from pyspark.sql import SparkSession
from pyspark.sql.functions import (
    col,
    substring,
    coalesce,
    lit,
    count,
    countDistinct,
    avg,
    max as spark_max,
    round as spark_round,
    split,
    explode,
    trim,
    upper,
    current_timestamp,
)

LAKEHOUSE_DIR = os.getenv("LAKEHOUSE_DIR", "/lake")
REF_DIR = os.getenv("REF_DIR", "/reference")

def get_spark() -> SparkSession:
    return (
        SparkSession.builder.appName("AIS-Etapa4-03-GoldAnalytics")
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config(
            "spark.sql.catalog.spark_catalog",
            "org.apache.spark.sql.delta.catalog.DeltaCatalog",
        )
        .getOrCreate()
    )


def main():
    spark = get_spark()
    spark.sparkContext.setLogLevel("WARN")

    pos = spark.read.format("delta").load(f"{LAKEHOUSE_DIR}/silver/positions")
    static = spark.read.format("delta").load(f"{LAKEHOUSE_DIR}/silver/vessel_static")

    # Cargar datasets estáticos de referencia
    mid_df = spark.read.option("header", True).csv(f"{REF_DIR}/mid_countries.csv")
    types_df = spark.read.option("header", True).csv(f"{REF_DIR}/ship_types.csv")
    status_df = spark.read.option("header", True).csv(
        f"{REF_DIR}/navigational_status.csv"
    )
    zones_df = spark.read.option("header", True).csv(f"{REF_DIR}/maritime_zones.csv")
    ports_raw = spark.read.option("header", True).csv(f"{REF_DIR}/ports_unlocode.csv")

    # Expandir aliases de puertos para cruce exacto con destination_clean
    ports_lookup = (
        ports_raw.withColumn("alias", explode(split(col("aliases"), r"\|")))
        .select(
            trim(upper(col("alias"))).alias("alias_key"),
            col("unlocode").alias("dest_unlocode"),
            col("port_name").alias("dest_port_name"),
            col("port_country").alias("dest_port_country"),
        )
        .dropDuplicates(["alias_key"])
    )

    # 1. Enriquecer datos estáticos del barco (bandera, tipo de carga, puerto normalizado)
    static_enriched = (
        static.withColumn("mid", substring(col("mmsi").cast("string"), 1, 3))
        .join(mid_df, on="mid", how="left")
        .join(
            types_df,
            static["ship_type_code"] == types_df["type_code"].cast("int"),
            how="left",
        )
        .join(
            ports_lookup,
            static["destination_clean"] == ports_lookup["alias_key"],
            how="left",
        )
        .select(
            col("mmsi"),
            col("ship_name").alias("static_ship_name"),
            col("imo_number"),
            coalesce(col("country"), lit("Otro / No catalogado")).alias("flag_country"),
            coalesce(col("region"), lit("Otras regiones")).alias("flag_region"),
            col("ship_type_code"),
            coalesce(col("cargo_category"), lit("No especificado")).alias(
                "cargo_category"
            ),
            coalesce(col("ship_subtype"), lit("Sin clasificar")).alias("ship_subtype"),
            col("length_meters"),
            col("beam_meters"),
            col("draught_meters"),
            col("destination_clean"),
            col("dest_unlocode"),
            coalesce(
                col("dest_port_name"), col("destination_clean"), lit("Sin destino")
            ).alias("normalized_destination"),
            coalesce(col("dest_port_country"), lit("Desconocido")).alias(
                "dest_port_country"
            ),
        )
    )

    # 2. Enriquecer posiciones con estado de navegación, zona marítima y datos del buque
    pos_with_status = pos.join(
        status_df,
        pos["nav_status"] == status_df["status_code"].cast("int"),
        how="left",
    )

    pos_with_zone = pos_with_status.join(
        zones_df,
        (pos_with_status["latitude"] >= zones_df["min_lat"].cast("double"))
        & (pos_with_status["latitude"] <= zones_df["max_lat"].cast("double"))
        & (pos_with_status["longitude"] >= zones_df["min_lon"].cast("double"))
        & (pos_with_status["longitude"] <= zones_df["max_lon"].cast("double")),
        how="left",
    )

    gold_events = (
        pos_with_zone.join(static_enriched, on="mmsi", how="left")
        .select(
            pos_with_zone["mmsi"],
            coalesce(col("static_ship_name"), pos_with_zone["ship_name"]).alias(
                "vessel_name"
            ),
            col("imo_number"),
            coalesce(col("flag_country"), lit("Desconocido")).alias("flag_country"),
            coalesce(col("cargo_category"), lit("Sin datos estáticos")).alias(
                "cargo_category"
            ),
            col("ship_subtype"),
            col("length_meters"),
            col("beam_meters"),
            col("draught_meters"),
            pos_with_zone["event_time"],
            pos_with_zone["event_date"],
            pos_with_zone["event_hour"],
            pos_with_zone["latitude"],
            pos_with_zone["longitude"],
            coalesce(col("zone_name"), lit("Océano Abierto / Otras Zonas")).alias(
                "maritime_zone"
            ),
            pos_with_zone["sog"],
            pos_with_zone["cog"],
            pos_with_zone["true_heading"],
            coalesce(col("status_label"), lit("Desconocido")).alias(
                "nav_status_label"
            ),
            coalesce(col("normalized_destination"), lit("Sin destino")).alias(
                "normalized_destination"
            ),
            col("dest_unlocode"),
            col("dest_port_country"),
        )
        .withColumn("gold_processed_at", current_timestamp())
    )

    gold_events_path = f"{LAKEHOUSE_DIR}/gold/enriched_events"
    gold_events.write.format("delta").mode("overwrite").option(
        "overwriteSchema", "true"
    ).save(gold_events_path)
    print(f"[GOLD] Guardado {gold_events_path} -> {gold_events.count():,} eventos.")

    # 3. Tabla Gold de Rutas Declaradas y Destinos Frecuentes por Tipo de Carga
    gold_routes = (
        gold_events.filter(col("normalized_destination") != "Sin destino")
        .groupBy(
            "maritime_zone",
            "normalized_destination",
            "dest_unlocode",
            "dest_port_country",
            "cargo_category",
        )
        .agg(
            countDistinct("mmsi").alias("distinct_vessels"),
            count("*").alias("position_reports"),
            spark_round(avg("sog"), 2).alias("avg_speed_knots"),
            spark_round(avg("draught_meters"), 2).alias("avg_draught_meters"),
            spark_round(avg("length_meters"), 1).alias("avg_length_meters"),
        )
        .orderBy(col("distinct_vessels").desc())
    )

    gold_routes_path = f"{LAKEHOUSE_DIR}/gold/routes_and_destinations"
    gold_routes.write.format("delta").mode("overwrite").option(
        "overwriteSchema", "true"
    ).save(gold_routes_path)
    print(
        f"[GOLD] Guardado {gold_routes_path} -> {gold_routes.count():,} rutas agregadas."
    )

    # 4. Tabla Gold de Tráfico por Tipo de Carga y Bandera
    gold_cargo = (
        gold_events.groupBy("cargo_category", "flag_country", "maritime_zone")
        .agg(
            countDistinct("mmsi").alias("distinct_vessels"),
            count("*").alias("total_reports"),
            spark_round(avg("sog"), 2).alias("avg_speed_knots"),
            spark_round(spark_max("sog"), 2).alias("max_speed_knots"),
            spark_round(avg("draught_meters"), 2).alias("avg_draught_meters"),
        )
        .orderBy(col("distinct_vessels").desc())
    )

    gold_cargo_path = f"{LAKEHOUSE_DIR}/gold/cargo_traffic_summary"
    gold_cargo.write.format("delta").mode("overwrite").option(
        "overwriteSchema", "true"
    ).save(gold_cargo_path)
    print(
        f"[GOLD] Guardado {gold_cargo_path} -> {gold_cargo.count():,} filas de tráfico."
    )

    spark.stop()


if __name__ == "__main__":
    main()