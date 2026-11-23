#!/usr/bin/env python3

import argparse
import asyncio
import json
import os
import random
import time
import uuid

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import websockets
from dotenv import load_dotenv

from cassandra import ConsistencyLevel
from cassandra.auth import PlainTextAuthProvider
from cassandra.cluster import Cluster, DCAwareRoundRobinPolicy


# --------------------------------------------------
# Configuración
# --------------------------------------------------

load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=True)

AIS_URL = "wss://stream.aisstream.io/v0/stream"

SHARDS = 16

EVENT_TYPES = {"PositionReport", "ShipStaticData"}

INSERT_CQL = """
INSERT INTO raw_events (
    event_day,
    event_hour,
    shard,
    event_id,
    message_type,
    mmsi,
    payload,
    received_at
) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
"""


# Tablas de estado operativo (Etapa 2). Además de guardar el evento crudo
# en raw_events, el consumidor mantiene al día estas tablas para consultas
# puntuales de baja latencia.
LATEST_CQL = """
INSERT INTO vessel_latest (
    mmsi, event_time, message_id, ship_name, latitude, longitude, sog, cog,
    true_heading, rate_of_turn, nav_status, position_accuracy, raim,
    report_second
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) USING TIMESTAMP ?
"""

HISTORY_CQL = """
INSERT INTO position_by_vessel_day (
    mmsi, day, event_time, event_nanos, message_id, ship_name, latitude,
    longitude, sog, cog, true_heading, rate_of_turn, nav_status,
    position_accuracy, raim, report_second
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

STATIC_CQL = """
INSERT INTO vessel_static (
    mmsi, updated_at, name, call_sign, imo_number, ship_type, dim_a, dim_b,
    dim_c, dim_d, max_draught, destination, eta_month, eta_day, eta_hour,
    eta_minute, fix_type, ais_version
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) USING TIMESTAMP ?
"""

EPOCH = datetime(1970, 1, 1)


# --------------------------------------------------
# Utilidades
# --------------------------------------------------

def get_mmsi(message):
    metadata = message.get("MetaData") or {}

    mmsi = metadata.get("MMSI")

    if mmsi is None:
        body = message.get("Message") or {}
        mmsi = body.get("MMSI")

    try:
        return int(mmsi) if mmsi is not None else None
    except (ValueError, TypeError):
        return None


def build_event(message):
    now = datetime.now(timezone.utc)

    # Cassandra recibirá fechas UTC sin zona horaria.
    received_at = now.replace(tzinfo=None)

    event_hour = now.replace(
        minute=0,
        second=0,
        microsecond=0,
        tzinfo=None
    )

    mmsi = get_mmsi(message)

    # Distribución determinista por MMSI.
    # Si no hay MMSI, se asigna un shard aleatorio.
    shard = mmsi % SHARDS if mmsi is not None else random.randrange(SHARDS)

    return (
        now.date(),
        event_hour,
        shard,
        uuid.uuid1(),
        message.get("MessageType", "UNKNOWN"),
        mmsi,
        json.dumps(message, separators=(",", ":"), ensure_ascii=False),
        received_at,
    )


def parse_time(value):
    # Formato de AISStream: "2026-10-12 15:20:31.123456789 +0000 UTC"
    value = value.replace(" +0000 UTC", "")
    date, clock = value.split(" ")
    hms, _, frac = clock.partition(".")
    frac9 = (frac + "000000000")[:9]
    dt = datetime.strptime(f"{date} {hms}.{frac9[:6]}", "%Y-%m-%d %H:%M:%S.%f")
    sub_ms = int(frac9[3:])
    return dt, sub_ms


def micros(dt):
    return (dt - EPOCH) // timedelta(microseconds=1)


def build_derived(message):
    """Filas para las tablas de estado operativo.

    Devuelve una lista de (nombre_de_sentencia, argumentos). Si el mensaje no
    es un PositionReport / ShipStaticData o le faltan campos, devuelve [].
    """
    kind = message.get("MessageType")
    meta = message.get("MetaData") or {}
    mmsi = get_mmsi(message)

    if mmsi is None:
        return []

    body = (message.get("Message") or {})

    if kind == "PositionReport":
        p = body["PositionReport"]
        t, sub_ms = parse_time(meta["time_utc"])
        vals = (
            t,
            p["MessageID"],
            (meta.get("ShipName") or "").strip(),
            p["Latitude"],
            p["Longitude"],
            p["Sog"],
            p["Cog"],
            p["TrueHeading"],
            p["RateOfTurn"],
            p["NavigationalStatus"],
            p["PositionAccuracy"],
            p["Raim"],
            p["Timestamp"],
        )
        return [
            ("latest", (mmsi, *vals, micros(t))),
            ("history", (mmsi, t.date(), vals[0], sub_ms, *vals[1:])),
        ]

    if kind == "ShipStaticData":
        st = body["ShipStaticData"]
        t, _ = parse_time(meta["time_utc"])
        d, e = st["Dimension"], st["Eta"]
        return [
            (
                "static",
                (
                    mmsi,
                    t,
                    st["Name"].strip(),
                    st["CallSign"].strip(),
                    st["ImoNumber"],
                    st["Type"],
                    d["A"], d["B"], d["C"], d["D"],
                    st["MaximumStaticDraught"],
                    st["Destination"].strip(),
                    e["Month"], e["Day"], e["Hour"], e["Minute"],
                    st["FixType"],
                    st["AisVersion"],
                    micros(t),
                ),
            )
        ]

    return []


# --------------------------------------------------
# Productor: recibe mensajes de AISStream
# --------------------------------------------------

async def producer(queue, duration, stats):

    api_key = os.getenv("AISSTREAM_API_KEY")

    if not api_key:
        raise RuntimeError("Falta AISSTREAM_API_KEY en .env")

    start = time.monotonic()
    last_report = start
    backoff = 1

    # Si el WebSocket se cae, se reconecta con espera creciente
    # hasta completar la duración solicitada.
    while time.monotonic() - start < duration:

        try:

            async with websockets.connect(
                AIS_URL,
                max_size=None,
                ping_interval=20,
                ping_timeout=20
            ) as ws:

                await ws.send(json.dumps({
                    "APIKey": api_key,
                    "BoundingBoxes": [[[-90, -180], [90, 180]]],
                    "FilterMessageTypes": [
                        "PositionReport",
                        "ShipStaticData"
                    ]
                }))

                print("Conectado a AISStream. Recibiendo mensajes...")
                backoff = 1

                while True:

                    elapsed = time.monotonic() - start
                    remaining = duration - elapsed

                    if remaining <= 0:
                        break

                    try:
                        raw = await asyncio.wait_for(
                            ws.recv(),
                            timeout=min(1.0, remaining)
                        )
                    except asyncio.TimeoutError:
                        continue

                    message = json.loads(raw)

                    if "error" in message:
                        raise RuntimeError(
                            f"Error de AISStream: {message['error']}"
                        )

                    # Los mensajes de control no se guardan como eventos.
                    if message.get("MessageType") not in EVENT_TYPES:
                        stats["control"] += 1
                        continue

                    stats["received"] += 1

                    event = build_event(message)

                    try:
                        derived = build_derived(message)
                    except (KeyError, TypeError, ValueError, AttributeError):
                        # El evento crudo se guarda igual; solo se omite
                        # la fila derivada y se contabiliza.
                        derived = []
                        stats["derived_skipped"] += 1

                    # Si la cola está llena, espera en lugar de descartar.
                    await queue.put((event, derived))

                    stats["enqueued"] += 1

                    now = time.monotonic()

                    if now - last_report >= 10:

                        print(
                            f"Recibidos={stats['received']} | "
                            f"Encolados={stats['enqueued']} | "
                            f"Guardados={stats['persisted']} | "
                            f"Fallidos={stats['failed']} | "
                            f"En cola={queue.qsize()}"
                        )

                        last_report = now

        except (
            websockets.WebSocketException,
            OSError,
            asyncio.TimeoutError
        ) as error:

            stats["reconnects"] += 1

            print(
                f"Conexión con AISStream perdida "
                f"({type(error).__name__}: {error}). "
                f"Reintentando en {backoff} s..."
            )

            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30)


# --------------------------------------------------
# Consumidores: escriben en Cassandra
# --------------------------------------------------

async def execute_with_retry(loop, executor, session, statement, args):

    for attempt in range(3):

        try:

            await loop.run_in_executor(
                executor,
                session.execute,
                statement,
                args
            )

            return True

        except Exception as error:

            if attempt == 2:

                print(f"Error definitivo al guardar evento: {error}")
                return False

            await asyncio.sleep(2 ** attempt)


async def worker(queue, session, prepared, executor, stats):

    loop = asyncio.get_running_loop()

    while True:

        event, derived = await queue.get()

        try:

            # Evento crudo + filas de estado operativo, en paralelo.
            jobs = [
                execute_with_retry(
                    loop, executor, session, prepared["raw"], event
                )
            ] + [
                execute_with_retry(
                    loop, executor, session, prepared[name], args
                )
                for name, args in derived
            ]

            results = await asyncio.gather(*jobs)

            if results[0]:
                stats["persisted"] += 1
            else:
                stats["failed"] += 1

            for (name, _), ok in zip(derived, results[1:]):
                stats[f"derived_{name}" if ok else "derived_failed"] += 1

        finally:
            queue.task_done()


# --------------------------------------------------
# Programa principal
# --------------------------------------------------

async def main():

    parser = argparse.ArgumentParser(
        description="Consumidor AISStream -> Cassandra"
    )

    parser.add_argument(
        "--duration",
        type=int,
        default=60,
        help="Duración de captura en segundos"
    )

    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="Número de trabajadores de Cassandra"
    )

    parser.add_argument(
        "--queue-size",
        type=int,
        default=5000,
        help="Capacidad máxima de la cola"
    )

    args = parser.parse_args()

    # Variables de Cassandra.
    hosts = os.getenv("CASSANDRA_HOSTS", "127.0.0.1").split(",")

    hosts = [host.strip() for host in hosts if host.strip()]

    port = int(os.getenv("CASSANDRA_PORT", "9042"))

    username = os.getenv("CASSANDRA_INGEST_USER", "ais_ingest")
    password = os.getenv("CASSANDRA_INGEST_PASSWORD")

    if not hosts:
        raise RuntimeError("Falta CASSANDRA_HOSTS en .env")

    if not password:
        raise RuntimeError("Falta CASSANDRA_INGEST_PASSWORD en .env")

    # Conexión a Cassandra.
    auth_provider = PlainTextAuthProvider(
        username=username,
        password=password
    )

    cluster = Cluster(
        contact_points=hosts,
        port=port,
        auth_provider=auth_provider,
        load_balancing_policy=DCAwareRoundRobinPolicy(
            local_dc="dc1"
        )
    )

    session = cluster.connect("ais")

    prepared = {
        "raw": session.prepare(INSERT_CQL),
        "latest": session.prepare(LATEST_CQL),
        "history": session.prepare(HISTORY_CQL),
        "static": session.prepare(STATIC_CQL),
    }

    for statement in prepared.values():
        statement.consistency_level = ConsistencyLevel.LOCAL_QUORUM

    print("Conexión con Cassandra establecida.")

    # Cola limitada.
    queue = asyncio.Queue(maxsize=args.queue_size)

    stats = Counter()

    # Executor con un número limitado de hilos.
    executor = ThreadPoolExecutor(
        max_workers=args.workers
    )

    workers = [
        asyncio.create_task(
            worker(queue, session, prepared, executor, stats)
        )
        for _ in range(args.workers)
    ]

    start = time.monotonic()

    try:

        await producer(
            queue,
            args.duration,
            stats
        )

    finally:

        print("\nRecepción finalizada. Vaciando la cola...")

        # Espera a que Cassandra procese todos los eventos pendientes.
        await queue.join()

        # Detiene los trabajadores.
        for task in workers:
            task.cancel()

        await asyncio.gather(
            *workers,
            return_exceptions=True
        )

        executor.shutdown(wait=True)

        session.shutdown()
        cluster.shutdown()

    elapsed = time.monotonic() - start

    print("\n========== RESUMEN ==========")
    print(f"Duración:       {elapsed:.1f} s")
    print(f"Recibidos:      {stats['received']}")
    print(f"Encolados:      {stats['enqueued']}")
    print(f"Guardados:      {stats['persisted']}")
    print(f"Fallidos:       {stats['failed']}")
    print(f"Control:        {stats['control']}")
    print(f"Reconexiones:   {stats['reconnects']}")
    print(
        f"Derivados:      latest={stats['derived_latest']} "
        f"history={stats['derived_history']} "
        f"static={stats['derived_static']} "
        f"fallidos={stats['derived_failed']} "
        f"omitidos={stats['derived_skipped']}"
    )

    if elapsed > 0:
        print(
            f"Rendimiento:    "
            f"{stats['persisted'] / elapsed:.1f} escrituras/s"
        )


if __name__ == "__main__":
    asyncio.run(main())