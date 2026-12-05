import os
from pyspark.sql import SparkSession, Window
from pyspark.sql.functions import (
    col,
    when,
    trim,
    upper,
    regexp_replace,
    length,
    to_date,
    hour,
    row_number,
    current_timestamp,
)

LAKEHOUSE_DIR = os.getenv("LAKEHOUSE_DIR", "/lake")


def get_spark() -> SparkSession:
    return (
        SparkSession.builder.appName("AIS-Etapa4-02-SilverTransform")
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config(
            "spark.sql.catalog.spark_catalog",
            "org.apache.spark.sql.delta.catalog.DeltaCatalog",
        )
        .getOrCreate()
    )


def clean_positions(spark: SparkSession):
    print("[SILVER] Transformando position_by_vessel_day...")
    df = spark.read.format("delta").load(
        f"{LAKEHOUSE_DIR}/bronze/position_by_vessel_day"
    )

    df = df.filter((col("mmsi") >= 100000000) & (col("mmsi") <= 999999999))

    w_dedup = Window.partitionBy("mmsi", "event_time", "event_nanos").orderBy(
        col("bronze_ingested_at").desc()
    )
    df = (
        df.withColumn("rn", row_number().over(w_dedup))
        .filter(col("rn") == 1)
        .drop("rn")
    )

    df_silver = (
        df.withColumn(
            "ship_name",
            when(trim(col("ship_name")) == "", None).otherwise(trim(col("ship_name"))),
        )
        .withColumn(
            "latitude",
            when((col("latitude") < -90.0) | (col("latitude") > 90.0), None).otherwise(
                col("latitude").cast("double")
            ),
        )
        .withColumn(
            "longitude",
            when(
                (col("longitude") < -180.0) | (col("longitude") > 180.0), None
            ).otherwise(col("longitude").cast("double")),
        )
        .withColumn(
            "sog",
            when((col("sog") < 0.0) | (col("sog") >= 102.3), None).otherwise(
                col("sog").cast("double")
            ),
        )
        .withColumn(
            "cog",
            when((col("cog") < 0.0) | (col("cog") >= 360.0), None).otherwise(
                col("cog").cast("double")
            ),
        )
        .withColumn(
            "true_heading",
            when(
                (col("true_heading") < 0) | (col("true_heading") >= 360), None
            ).otherwise(col("true_heading").cast("int")),
        )
        .withColumn(
            "rate_of_turn",
            when(col("rate_of_turn") == -128, None).otherwise(
                col("rate_of_turn").cast("int")
            ),
        )
        .withColumn("event_date", to_date(col("event_time")))
        .withColumn("event_hour", hour(col("event_time")))
        .withColumn("silver_processed_at", current_timestamp())
        .filter(col("latitude").isNotNull() & col("longitude").isNotNull())
    )

    out_path = f"{LAKEHOUSE_DIR}/silver/positions"
    df_silver.write.format("delta").mode("overwrite").option(
        "overwriteSchema", "true"
    ).partitionBy("event_date").save(out_path)
    print(f"[SILVER] Guardado {out_path} -> {df_silver.count():,} registros válidos.")


def clean_static(spark: SparkSession):
    print("[SILVER] Transformando vessel_static...")
    df = spark.read.format("delta").load(f"{LAKEHOUSE_DIR}/bronze/vessel_static")

    df = df.filter((col("mmsi") >= 100000000) & (col("mmsi") <= 999999999))

    w_latest = Window.partitionBy("mmsi").orderBy(col("updated_at").desc())
    df = (
        df.withColumn("rn", row_number().over(w_latest))
        .filter(col("rn") == 1)
        .drop("rn")
    )

    dest_clean = trim(
        regexp_replace(upper(col("destination")), r"[^A-Z0-9\s\-/]", "")
    )
    dest_clean = regexp_replace(dest_clean, r"\s+", " ")

    df_silver = (
        df.withColumn(
            "ship_name",
            when(trim(col("name")) == "", None).otherwise(trim(col("name"))),
        )
        .withColumn(
            "call_sign_clean",
            when(trim(col("call_sign")) == "", None).otherwise(trim(col("call_sign"))),
        )
        .withColumn(
            "imo_number",
            when(col("imo_number") <= 0, None).otherwise(col("imo_number").cast("long")),
        )
        .withColumn(
            "ship_type_code",
            when((col("ship_type") <= 0) | (col("ship_type") > 255), None).otherwise(
                col("ship_type").cast("int")
            ),
        )
        .withColumn(
            "draught_meters",
            when(
                (col("max_draught") <= 0) | (col("max_draught") > 30.0),
                None,
            ).otherwise(col("max_draught").cast("double")),
        )
        .withColumn(
            "length_meters",
            when(
                (col("dim_a").isNotNull())
                & (col("dim_b").isNotNull())
                & ((col("dim_a") + col("dim_b")) > 0),
                (col("dim_a") + col("dim_b")).cast("int"),
            ).otherwise(None),
        )
        .withColumn(
            "beam_meters",
            when(
                (col("dim_c").isNotNull())
                & (col("dim_d").isNotNull())
                & ((col("dim_c") + col("dim_d")) > 0),
                (col("dim_c") + col("dim_d")).cast("int"),
            ).otherwise(None),
        )
        .withColumn(
            "destination_clean",
            when(
                (dest_clean.isNull())
                | (length(dest_clean) < 2)
                | (dest_clean.isin("UNKNOWN", "NONE", "NULL", "NA", "0", "0000")),
                None,
            ).otherwise(dest_clean),
        )
        .withColumn(
            "eta_valid",
            when(
                (col("eta_month") <= 0)
                | (col("eta_month") > 12)
                | (col("eta_day") <= 0)
                | (col("eta_day") > 31)
                | (col("eta_hour") >= 24)
                | (col("eta_minute") >= 60),
                False,
            ).otherwise(True),
        )
        .withColumn("silver_processed_at", current_timestamp())
    )

    out_path = f"{LAKEHOUSE_DIR}/silver/vessel_static"
    df_silver.write.format("delta").mode("overwrite").option(
        "overwriteSchema", "true"
    ).save(out_path)
    print(f"[SILVER] Guardado {out_path} -> {df_silver.count():,} embarcaciones únicas.")


def main():
    spark = get_spark()
    spark.sparkContext.setLogLevel("WARN")
    clean_positions(spark)
    clean_static(spark)
    spark.stop()


if __name__ == "__main__":
    main()