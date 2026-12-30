## Benchmark Results (1,000,000 Vectors, 768d, `ef_search = 256`, `concurrency = 8`)

| Engine / Mode | Build Time | QPS | p50 (ms) | p95 (ms) | p99 (ms) | Recall@10 |
|---|---:|---:|---:|---:|---:|---:|
| **`qdrant_hnsw_ram` (FP32)** | 118.93 s | 1,863.00 | 4.15 | 5.17 | 5.76 | **0.6808** |
| **`qdrant_nvme_sq` (INT8)** | 135.47 s | **2,561.24** | **3.02** | **3.89** | **4.82** | 0.6350 |
| **`qdrant_nvme_bq` (Binary)** | 133.88 s | 2,474.76 | 3.10 | 4.98 | 5.99 | 0.0646 |
| **`pgvector_hnsw` (PG16)** | 475.31 s | 603.07 | 11.39 | 23.92 | 41.62 | 0.4706 |

### Resource Footprint (Server VM: `Standard_E48ds_v6` — 48 vCPU, 384 GiB RAM + Local NVMe)

| Container | RAM Usage | NVMe Disk Usage |
|---|---:|---:|
| `bench-pgvector` (1M table + HNSW) | 9.349 GiB | 8.8 GiB (`/mnt/nvme/pgdata`) |
| `bench-qdrant` (3 × 1M collections combined) | 1.569 GiB | 9.9 GiB (`/mnt/nvme/qdrant`) |

### Key Takeaways
- **`qdrant_nvme_sq` (INT8)** outperformed `pgvector_hnsw` by **4.2× QPS**, **8.6× lower p99 latency**, and **3.5× faster index build**, while achieving higher Recall@10 (`0.6350` vs `0.4706`).
- Compared to `qdrant_hnsw_ram` (FP32), **NVMe INT8** delivered **~37% higher QPS** (`2,561` vs `1,863`) and lower p99 (`4.82 ms` vs `5.76 ms`) with only ~4.5% recall trade-off.
- Binary Quantization (`qdrant_nvme_bq`) with `oversampling = 2.0` yielded low recall (`0.0646`) on 768d clustered synthetic data—highlighting the need for higher oversampling/rescoring on uncalibrated binary codes.