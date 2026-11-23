#!/usr/bin/env python3
"""Prueba de carga de la capa de ingesta.

Reproduce mensajes reales de data/sample.jsonl a una tasa objetivo y los
escribe con el mismo pipeline del consumidor (cola + workers, LOCAL_QUORUM).
El evento crudo va a ais.raw_events_loadtest (para no mezclar datos sintéticos
con los reales); las tablas de estado operativo se escriben igual, y como
usan las mismas llaves del muestreo, la escritura es idempotente.

Al final cuenta con una lectura independiente cuántas filas quedaron.

Uso:
  uv run python scripts/load_test.py --rate 1000 --workers 8 --seconds 30
"""

import argparse
import asyncio
import json
import os
import statistics
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cassandra import ConsistencyLevel
from cassandra.auth import PlainTextAuthProvider
from cassandra.cluster import Cluster, ExecutionProfile, EXEC_PROFILE_DEFAULT
from cassandra.policies import WhiteListRoundRobinPolicy

sys.path.insert(0, str(Path(__file__).resolve().parent))
import live_consumer as lc  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "data" / "sample.jsonl"
TABLE = "raw_events_loadtest"


def load_messages():
    messages = []
    with open(SAMPLE, encoding="utf-8") as f:
        for line in f:
            m = json.loads(line)
            if m.get("MessageType") in lc.EVENT_TYPES:
                messages.append(m)
    return messages


async def writer(queue, session, prepared, executor, stats, latencies):
    loop = asyncio.get_running_loop()

    while True:
        event, derived = await queue.get()
        try:
            t0 = time.perf_counter()
            ok = True
            jobs = [("raw", event)] + list(derived)
            for name, args in jobs:
                for attempt in range(3):
                    try:
                        await loop.run_in_executor(
                            executor, session.execute, prepared[name], args)
                        break
                    except Exception:
                        if attempt == 2:
                            ok = False
                        else:
                            await asyncio.sleep(2 ** attempt)
            latencies.append((time.perf_counter() - t0) * 1000)
            stats["persisted" if ok else "failed"] += 1
        finally:
            queue.task_done()


async def run(args):
    profile = ExecutionProfile(
        load_balancing_policy=WhiteListRoundRobinPolicy(["127.0.0.1"]),
        consistency_level=ConsistencyLevel.LOCAL_QUORUM,
        request_timeout=30,
    )
    cluster = Cluster(
        ["127.0.0.1"], port=9042,
        auth_provider=PlainTextAuthProvider(
            "ais_ingest", os.environ["CASSANDRA_INGEST_PASSWORD"]),
        execution_profiles={EXEC_PROFILE_DEFAULT: profile},
    )
    session = cluster.connect("ais")

    prepared = {
        "raw": session.prepare(lc.INSERT_CQL.replace("INTO raw_events", f"INTO {TABLE}")),
        "latest": session.prepare(lc.LATEST_CQL),
        "history": session.prepare(lc.HISTORY_CQL),
        "static": session.prepare(lc.STATIC_CQL),
    }
    session.execute(f"TRUNCATE {TABLE}")

    messages = load_messages()
    total = args.rate * args.seconds
    print(f"Mensajes de muestra: {len(messages)} | a enviar: {total} "
          f"({args.rate}/s durante {args.seconds}s) | workers: {args.workers}")

    queue = asyncio.Queue(maxsize=args.queue_size)
    stats, latencies = Counter(), []
    executor = ThreadPoolExecutor(max_workers=args.workers)
    tasks = [asyncio.create_task(
        writer(queue, session, prepared, executor, stats, latencies))
        for _ in range(args.workers)]

    first_hour = datetime.now(timezone.utc).replace(
        tzinfo=None, minute=0, second=0, microsecond=0)
    max_depth = 0
    start = time.monotonic()

    for i in range(total):
        # ritmo: el mensaje i debe salir en start + i/rate
        delay = start + i / args.rate - time.monotonic()
        if delay > 0:
            await asyncio.sleep(delay)
        message = messages[i % len(messages)]
        event = lc.build_event(message)
        try:
            derived = lc.build_derived(message)
        except (KeyError, TypeError, ValueError, AttributeError):
            derived = []
        await queue.put((event, derived))
        stats["sent"] += 1
        max_depth = max(max_depth, queue.qsize())

    sent_elapsed = time.monotonic() - start
    await queue.join()
    elapsed = time.monotonic() - start

    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    executor.shutdown(wait=True)

    # Conteo independiente por lectura
    last_hour = datetime.now(timezone.utc).replace(
        tzinfo=None, minute=0, second=0, microsecond=0)
    select = session.prepare(
        f"SELECT event_id FROM {TABLE} WHERE event_day = ? AND event_hour = ? AND shard = ?")
    stored = 0
    hour = first_hour
    while hour <= last_hour:
        for shard in range(lc.SHARDS):
            stored += sum(1 for _ in session.execute(select, (hour.date(), hour, shard)))
        hour += timedelta(hours=1)

    lat = sorted(latencies)
    pct = lambda p: lat[min(len(lat) - 1, int(len(lat) * p))] if lat else 0

    print("\n========== RESULTADO ==========")
    print(f"Tasa objetivo:        {args.rate} msg/s | workers: {args.workers}")
    print(f"Enviados:             {stats['sent']}")
    print(f"Guardados:            {stats['persisted']}")
    print(f"Fallidos:             {stats['failed']}")
    print(f"Filas en Cassandra:   {stored}  -> "
          f"{'SIN PÉRDIDA' if stored == stats['sent'] else 'PÉRDIDA / REVISAR'}")
    print(f"Tasa de envío real:   {stats['sent'] / sent_elapsed:.0f} msg/s")
    print(f"Rendimiento total:    {stats['persisted'] / elapsed:.0f} msg/s "
          f"({elapsed:.1f} s para vaciar)")
    print(f"Cola máxima:          {max_depth}")
    print(f"Latencia por evento:  p50={pct(0.50):.1f} ms | "
          f"p95={pct(0.95):.1f} ms | p99={pct(0.99):.1f} ms")
    cluster.shutdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--rate", type=int, default=500, help="msg/s objetivo")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--seconds", type=int, default=30)
    parser.add_argument("--queue-size", type=int, default=5000)
    asyncio.run(run(parser.parse_args()))
