import os
from pyspark.sql import SparkSession
from pyspark.sql.functions import current_timestamp

CASSANDRA_HOST = os.getenv("CASSANDRA_HOST", "cassandra1")
CASSANDRA_PORT = os.getenv("CASSANDRA_PORT", "9042")
CASSANDRA_USER = os.getenv("CASSANDRA_ANALYST_USER", "ais_analyst")
CASSANDRA_PASS = os.getenv("CASSANDRA_ANALYST_PASSWORD", "")
LAKEHOUSE_DIR = os.getenv("LAKEHOUSE_DIR", "/lake")

def get_spark() -> SparkSession:
    return (
        SparkSession.builder.appName("AIS-Etapa4-01-BronzeIngest")
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config(
            "spark.sql.catalog.spark_catalog",
            "org.apache.spark.sql.delta.catalog.DeltaCatalog",
        )
        .config("spark.cassandra.connection.host", CASSANDRA_HOST)
        .config("spark.cassandra.connection.port", CASSANDRA_PORT)
        .config("spark.cassandra.auth.username", CASSANDRA_USER)
        .config("spark.cassandra.auth.password", CASSANDRA_PASS)
        .getOrCreate()
    )


def main():
    spark = get_spark()
    spark.sparkContext.setLogLevel("WARN")

    tables = ["position_by_vessel_day", "vessel_static"]

    for table in tables:
        print(f"[BRONZE] Leyendo ais.{table} desde Cassandra...")
        df_raw = (
            spark.read.format("org.apache.spark.sql.cassandra")
            .options(keyspace="ais", table=table)
            .load()
            .withColumn("bronze_ingested_at", current_timestamp())
        )

        out_path = f"{LAKEHOUSE_DIR}/bronze/{table}"
        df_raw.write.format("delta").mode("overwrite").option(
            "overwriteSchema", "true"
        ).save(out_path)

        count = spark.read.format("delta").load(out_path).count()
        print(f"[BRONZE] Guardado {out_path} -> {count:,} registros.")

    spark.stop()


if __name__ == "__main__":
    main()