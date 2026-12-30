#!/usr/bin/env python3
"""Benchmark Qdrant (RAM HNSW, NVMe SQ, NVMe BQ) and pgvector HNSW on Azure."""
import argparse
import csv
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import psycopg
from qdrant_client import QdrantClient, models


def make_dataset(n_vectors: int, dim: int, n_queries: int, seed: int = 42):
    rng = np.random.default_rng(seed)
    n_clusters = 64
    centers = rng.standard_normal((n_clusters, dim), dtype=np.float32)
    centers /= np.linalg.norm(centers, axis=1, keepdims=True) + 1e-12

    labels = rng.integers(0, n_clusters, size=n_vectors)
    vectors = centers[labels] + 0.15 * rng.standard_normal((n_vectors, dim), dtype=np.float32)
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True) + 1e-12

    q_labels = rng.integers(0, n_clusters, size=n_queries)
    queries = centers[q_labels] + 0.15 * rng.standard_normal((n_queries, dim), dtype=np.float32)
    queries /= np.linalg.norm(queries, axis=1, keepdims=True) + 1e-12
    return vectors, queries


def exact_topk(vectors: np.ndarray, queries: np.ndarray, k: int = 10, chunk: int = 50000):
    n_q = queries.shape[0]
    best_scores = np.full((n_q, k), -np.inf, dtype=np.float32)
    best_ids = np.full((n_q, k), -1, dtype=np.int64)

    for start in range(0, vectors.shape[0], chunk):
        end = min(start + chunk, vectors.shape[0])
        sims = queries @ vectors[start:end].T
        local_k = min(k, end - start)
        loc_idx = np.argpartition(sims, -local_k, axis=1)[:, -local_k:]
        loc_scores = np.take_along_axis(sims, loc_idx, axis=1)
        loc_ids = loc_idx + start

        comb_scores = np.concatenate([best_scores, loc_scores], axis=1)
        comb_ids = np.concatenate([best_ids, loc_ids], axis=1)
        top_idx = np.argpartition(comb_scores, -k, axis=1)[:, -k:]
        best_scores = np.take_along_axis(comb_scores, top_idx, axis=1)
        best_ids = np.take_along_axis(comb_ids, top_idx, axis=1)

    return [set(row.tolist()) for row in best_ids]


def wait_qdrant_green(client: QdrantClient, name: str, expected_points: int, timeout_s: int = 1800):
    time.sleep(2.0)
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        info = client.get_collection(name)
        count = info.points_count or 0
        if info.status == models.CollectionStatus.GREEN and count >= expected_points:
            return
        time.sleep(2.0)
    raise TimeoutError(f"Collection {name} did not reach GREEN with {expected_points} points within {timeout_s}s")


def bench_qdrant_mode(host: str, api_key: str, mode: str, vectors: np.ndarray, queries: np.ndarray, gt, ef_values, concurrencies, batch_size: int):
    client = QdrantClient(
        host=host,
        port=6333,
        grpc_port=6334,
        api_key=api_key or None,
        https=False,
        prefer_grpc=True,
        timeout=120,
    )
    col = f"bench_{mode}"
    dim = vectors.shape[1]

    if client.collection_exists(col):
        client.delete_collection(col)

    if mode == "qdrant_hnsw_ram":
        vcfg = models.VectorParams(size=dim, distance=models.Distance.COSINE, on_disk=False)
        hcfg = models.HnswConfigDiff(m=16, ef_construct=200, on_disk=False)
        ocfg = models.OptimizersConfigDiff(memmap_threshold=100000000)
        qcfg = None
        qsearch = None
    elif mode == "qdrant_nvme_sq":
        vcfg = models.VectorParams(size=dim, distance=models.Distance.COSINE, on_disk=True)
        hcfg = models.HnswConfigDiff(m=16, ef_construct=200, on_disk=True)
        ocfg = models.OptimizersConfigDiff(memmap_threshold=1000)
        qcfg = models.ScalarQuantization(
            scalar=models.ScalarQuantizationConfig(type=models.ScalarType.INT8, quantile=0.99, always_ram=True)
        )
        qsearch = models.QuantizationSearchParams(rescore=True, oversampling=1.5)
    elif mode == "qdrant_nvme_bq":
        vcfg = models.VectorParams(size=dim, distance=models.Distance.COSINE, on_disk=True)
        hcfg = models.HnswConfigDiff(m=16, ef_construct=200, on_disk=True)
        ocfg = models.OptimizersConfigDiff(memmap_threshold=1000)
        qcfg = models.BinaryQuantization(
            binary=models.BinaryQuantizationConfig(always_ram=True)
        )
        qsearch = models.QuantizationSearchParams(rescore=True, oversampling=2.0)
    else:
        raise ValueError(f"Unknown mode: {mode}")

    client.create_collection(
        collection_name=col,
        vectors_config=vcfg,
        hnsw_config=hcfg,
        optimizers_config=ocfg,
        quantization_config=qcfg,
    )

    t0 = time.perf_counter()
    n = vectors.shape[0]
    for s in range(0, n, batch_size):
        e = min(s + batch_size, n)
        client.upsert(
            collection_name=col,
            points=models.Batch(
                ids=list(range(s, e)),
                vectors=vectors[s:e].tolist(),
            ),
            wait=(e >= n),
        )
    wait_qdrant_green(client, col, n)
    build_sec = time.perf_counter() - t0
    print(f"[{mode}] Indexed {n} vectors in {build_sec:.2f}s")

    q_lists = [q.tolist() for q in queries]
    rows = []

    for ef in ef_values:
        sp = models.SearchParams(hnsw_ef=ef, quantization=qsearch)
        for q in q_lists[: min(20, len(q_lists))]:
            client.query_points(collection_name=col, query=q, limit=10, search_params=sp)

        for conc in concurrencies:
            def run_one(idx):
                ts = time.perf_counter()
                res = client.query_points(collection_name=col, query=q_lists[idx], limit=10, search_params=sp)
                lat_ms = (time.perf_counter() - ts) * 1000.0
                got = {p.id for p in res.points}
                return lat_ms, len(got & gt[idx]) / 10.0

            tw = time.perf_counter()
            with ThreadPoolExecutor(max_workers=conc) as pool:
                out = list(pool.map(run_one, range(len(q_lists))))
            wall = time.perf_counter() - tw

            lats = np.array([x[0] for x in out])
            rec_mean = float(np.mean([x[1] for x in out]))
            rows.append({
                "engine": "qdrant",
                "mode": mode,
                "n_vectors": n,
                "dim": dim,
                "ef_search": ef,
                "concurrency": conc,
                "build_sec": round(build_sec, 2),
                "qps": round(len(q_lists) / wall, 2),
                "p50_ms": round(float(np.percentile(lats, 50)), 2),
                "p95_ms": round(float(np.percentile(lats, 95)), 2),
                "p99_ms": round(float(np.percentile(lats, 99)), 2),
                "recall_at_10": round(rec_mean, 4),
            })
            print(rows[-1])

    return rows


def bench_pgvector(host: str, password: str, vectors: np.ndarray, queries: np.ndarray, gt, ef_values, concurrencies):
    dsn = f"host={host} port=5432 dbname=vectordb user=bench password={password}"
    n, dim = vectors.shape

    with psycopg.connect(dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
            cur.execute("DROP TABLE IF EXISTS items;")
            cur.execute(f"CREATE TABLE items (id bigint PRIMARY KEY, embedding vector({dim}));")

            t0 = time.perf_counter()
            with cur.copy("COPY items (id, embedding) FROM STDIN") as copy:
                for i in range(n):
                    vec_str = "[" + ",".join(f"{x:.6f}" for x in vectors[i]) + "]"
                    copy.write_row((i, vec_str))

            cur.execute("CREATE INDEX items_hnsw_idx ON items USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 200);")
            cur.execute("ANALYZE items;")
            build_sec = time.perf_counter() - t0
            print(f"[pgvector_hnsw] Indexed {n} vectors in {build_sec:.2f}s")

    q_strs = ["[" + ",".join(f"{x:.6f}" for x in q) + "]" for q in queries]
    rows = []

    for ef in ef_values:
        ef_int = int(ef)
        # Warmup
        with psycopg.connect(dsn, autocommit=False) as wconn:
            with wconn.cursor() as wcur:
                for q in q_strs[: min(20, len(q_strs))]:
                    wcur.execute(f"SET LOCAL hnsw.ef_search = {ef_int};")
                    wcur.execute("SELECT id FROM items ORDER BY embedding <=> %s::vector LIMIT 10;", (q,))
                    wcur.fetchall()
            wconn.commit()

        for conc in concurrencies:
            tls = threading.local()
            conns = []
            conns_lock = threading.Lock()

            def get_conn():
                if not hasattr(tls, "conn") or tls.conn.closed:
                    c = psycopg.connect(dsn, autocommit=False)
                    tls.conn = c
                    with conns_lock:
                        conns.append(c)
                return tls.conn

            def run_one(idx):
                c = get_conn()
                ts = time.perf_counter()
                with c.cursor() as cur:
                    cur.execute(f"SET LOCAL hnsw.ef_search = {ef_int};")
                    cur.execute("SELECT id FROM items ORDER BY embedding <=> %s::vector LIMIT 10;", (q_strs[idx],))
                    got = {r[0] for r in cur.fetchall()}
                c.commit()
                lat_ms = (time.perf_counter() - ts) * 1000.0
                return lat_ms, len(got & gt[idx]) / 10.0

            try:
                tw = time.perf_counter()
                with ThreadPoolExecutor(max_workers=conc) as pool:
                    out = list(pool.map(run_one, range(len(q_strs))))
                wall = time.perf_counter() - tw
            finally:
                for c in conns:
                    try:
                        c.close()
                    except Exception:
                        pass

            lats = np.array([x[0] for x in out])
            rec_mean = float(np.mean([x[1] for x in out]))
            rows.append({
                "engine": "pgvector",
                "mode": "pgvector_hnsw",
                "n_vectors": n,
                "dim": dim,
                "ef_search": ef_int,
                "concurrency": conc,
                "build_sec": round(build_sec, 2),
                "qps": round(len(q_strs) / wall, 2),
                "p50_ms": round(float(np.percentile(lats, 50)), 2),
                "p95_ms": round(float(np.percentile(lats, 95)), 2),
                "p99_ms": round(float(np.percentile(lats, 99)), 2),
                "recall_at_10": round(rec_mean, 4),
            })
            print(rows[-1])

    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="10.40.1.10")
    ap.add_argument("--n-vectors", type=int, default=100000)
    ap.add_argument("--dim", type=int, default=768)
    ap.add_argument("--n-queries", type=int, default=300)
    ap.add_argument("--batch-size", type=int, default=500)
    ap.add_argument("--engines", default="qdrant_hnsw_ram,qdrant_nvme_sq,qdrant_nvme_bq,pgvector")
    ap.add_argument("--ef", default="32,64,128,256")
    ap.add_argument("--conc", default="1,8,32")
    ap.add_argument("--out", default="results/benchmark_results.csv")
    args = ap.parse_args()

    ef_values = [int(x) for x in args.ef.split(",")]
    concurrencies = [int(x) for x in args.conc.split(",")]
    engines = [x.strip() for x in args.engines.split(",")]

    print(f"Generating {args.n_vectors} vectors (dim={args.dim}) + {args.n_queries} queries...")
    vectors, queries = make_dataset(args.n_vectors, args.dim, args.n_queries)
    print("Computing exact top-10 ground truth...")
    gt = exact_topk(vectors, queries, k=10)

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    all_rows = []
    q_key = os.getenv("QDRANT_API_KEY", "")
    pg_pw = os.getenv("POSTGRES_PASSWORD", "")

    for eng in engines:
        if eng.startswith("qdrant_"):
            all_rows.extend(bench_qdrant_mode(args.host, q_key, eng, vectors, queries, gt, ef_values, concurrencies, args.batch_size))
        elif eng == "pgvector":
            all_rows.extend(bench_pgvector(args.host, pg_pw, vectors, queries, gt, ef_values, concurrencies))

    if all_rows:
        with open(args.out, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(all_rows[0].keys()))
            writer.writeheader()
            writer.writerows(all_rows)
        print(f"Saved {len(all_rows)} rows to {args.out}")


if __name__ == "__main__":
    main()