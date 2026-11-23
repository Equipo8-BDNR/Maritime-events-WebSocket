#!/usr/bin/env python3
"""Verificación independiente de la ingesta.

Lee Cassandra con el rol de solo lectura (ais_analyst), sin usar los
contadores del consumidor, y reporta:
  1. Cuántos eventos hay en ais.raw_events (por tipo de mensaje).
  2. Si el estado operativo (vessel_latest) coincide con el último evento
     crudo de una muestra de barcos.

Uso:
  uv run python scripts/verify_ingest.py --hours 2 [--expected N]
"""

import argparse
import json
import os
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

from cassandra import ConsistencyLevel
from cassandra.auth import PlainTextAuthProvider
from cassandra.cluster import Cluster, ExecutionProfile, EXEC_PROFILE_DEFAULT
from cassandra.policies import WhiteListRoundRobinPolicy

load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=True)

SHARDS = 16
SAMPLE = 300


def event_time_ms(payload):
    # "2026-10-12 15:20:31.123456789 +0000 UTC" -> milisegundos (como Cassandra)
    value = json.loads(payload)["MetaData"]["time_utc"].replace(" +0000 UTC", "")
    date, clock = value.split(" ")
    hms, _, frac = clock.partition(".")
    dt = datetime.strptime(f"{date} {hms}", "%Y-%m-%d %H:%M:%S")
    return dt, int((frac + "000")[:3])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--hours", type=int, default=2,
                        help="Horas hacia atrás (UTC) a revisar")
    parser.add_argument("--expected", type=int, default=None,
                        help="Eventos que reportó el consumidor")
    args = parser.parse_args()

    profile = ExecutionProfile(
        load_balancing_policy=WhiteListRoundRobinPolicy(["127.0.0.1"]),
        consistency_level=ConsistencyLevel.QUORUM,
        request_timeout=30,
    )
    cluster = Cluster(
        ["127.0.0.1"], port=9042,
        auth_provider=PlainTextAuthProvider(
            "ais_analyst", os.environ["CASSANDRA_ANALYST_PASSWORD"]),
        execution_profiles={EXEC_PROFILE_DEFAULT: profile},
    )
    session = cluster.connect("ais")

    select = session.prepare(
        "SELECT message_type, mmsi, payload FROM raw_events "
        "WHERE event_day = ? AND event_hour = ? AND shard = ?")

    now = datetime.now(timezone.utc).replace(tzinfo=None, minute=0,
                                             second=0, microsecond=0)
    types = Counter()
    sin_mmsi = 0
    ultimo = {}

    for h in range(args.hours + 1):
        hour = now - timedelta(hours=h)
        for shard in range(SHARDS):
            for row in session.execute(select, (hour.date(), hour, shard)):
                types[row.message_type] += 1
                if row.mmsi is None:
                    sin_mmsi += 1
                    continue
                if row.message_type == "PositionReport":
                    t = event_time_ms(row.payload)
                    if row.mmsi not in ultimo or t > ultimo[row.mmsi]:
                        ultimo[row.mmsi] = t

    total = sum(types.values())
    print("\n===== raw_events =====")
    for name, n in types.most_common():
        print(f"{name:<16}{n}")
    print(f"{'TOTAL':<16}{total}")
    print(f"Sin MMSI:       {sin_mmsi}")
    if args.expected is not None:
        estado = "OK" if total == args.expected else "NO COINCIDE"
        print(f"Esperado:       {args.expected}  -> {estado}")

    latest = session.prepare(
        "SELECT event_time FROM vessel_latest WHERE mmsi = ?")
    muestra = list(ultimo.items())[:SAMPLE]
    ok = faltan = distintos = 0
    for mmsi, (dt, ms) in muestra:
        row = session.execute(latest, (mmsi,)).one()
        if row is None:
            faltan += 1
            continue
        got = row.event_time.replace(tzinfo=None)
        expected_dt = dt.replace(microsecond=ms * 1000)
        if got == expected_dt:
            ok += 1
        else:
            distintos += 1

    print("\n===== vessel_latest vs raw_events (muestra) =====")
    print(f"Barcos revisados: {len(muestra)}")
    print(f"Coinciden:        {ok}")
    print(f"Ausentes:         {faltan}")
    print(f"Hora distinta:    {distintos}")

    cluster.shutdown()


if __name__ == "__main__":
    main()
