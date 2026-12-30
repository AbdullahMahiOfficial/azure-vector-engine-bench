import pandas as pd
import matplotlib.pyplot as plt

df = pd.read_csv("results/bench_1m_all.csv")
d8 = df[df["concurrency"] == 8]

colors = {
    "qdrant_hnsw_ram": "#0284c7",
    "qdrant_nvme_sq": "#059669",
    "qdrant_nvme_bq": "#d97706",
    "pgvector_hnsw": "#7c3aed",
}

plt.figure(figsize=(8, 5))
for mode, g in d8.groupby("mode"):
    g = g.sort_values("recall_at_10")
    plt.plot(g["recall_at_10"], g["qps"], marker="o", linewidth=2, label=mode, color=colors.get(mode))
plt.title("1M Vectors (768d): Recall@10 vs. QPS (concurrency=8)")
plt.xlabel("Recall@10")
plt.ylabel("QPS (higher is better)")
plt.grid(True, alpha=0.3)
plt.legend()
plt.tight_layout()
plt.savefig("results/qps_vs_recall.png", dpi=200)

plt.figure(figsize=(8, 5))
for mode, g in d8.groupby("mode"):
    g = g.sort_values("ef_search")
    plt.plot(g["ef_search"], g["p99_ms"], marker="s", linewidth=2, label=mode, color=colors.get(mode))
plt.title("1M Vectors (768d): p99 Tail Latency vs. ef_search (concurrency=8)")
plt.xlabel("ef_search")
plt.ylabel("p99 Latency in ms (lower is better)")
plt.grid(True, alpha=0.3)
plt.legend()
plt.tight_layout()
plt.savefig("results/p99_vs_ef.png", dpi=200)
print("Saved results/qps_vs_recall.png and results/p99_vs_ef.png")
