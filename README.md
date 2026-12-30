# Tiered Vector Search Benchmark: High-RAM HNSW vs. NVMe Quantization on Azure

Empirical evaluation of recall, tail latency, and cost trade-offs across **Qdrant** (RAM FP32 HNSW, NVMe INT8 Scalar Quantization, NVMe Binary Quantization) and **PostgreSQL 16 + pgvector (HNSW)** on Azure E-Series (`swedencentral`).

## Architecture

- **Load-Gen VM (`Standard_D16ds_v6`)** — 16 vCPU, 64 GiB RAM, SSH restricted to admin `/32`.
- **Server VM (`Standard_E48ds_v6`)** — 48 vCPU, 384 GiB RAM, local ephemeral NVMe SSD, private VNet only (`10.40.1.10`, no public IP).

## Quick Start

1. Provision infrastructure:
   ```powershell
   cd infra
   \$myIp = (Invoke-RestMethod "[https://api.ipify.org](https://api.ipify.org)").Trim()
   terraform init
   terraform apply -var="admin_cidr=\$myIp/32"