# MySQL for Real-Time Data Monitoring in Healthcare Systems

Empirical DBMS benchmark evaluating **MySQL 8.0 (InnoDB)** for high-frequency patient vital-sign monitoring using **174,721 one-second physiological records across 25 surgical patients** from the open-access [VitalDB](https://physionet.org/content/vitaldb/) dataset.

**Author:** Sudeep Sajjan (`PES1PG25MB415`)  
**Guide:** Dr. Gopal Krishna Sharma — Department of Management Studies, PES University

---

## Key Features & Optimizations
- **Relational Schema (`sql/schema.sql`):** Compares an unoptimized baseline table (`vital_readings_baseline`) against an optimized table (`vital_readings_optimized`) using a composite B-Tree index `(patient_id, recorded_at)` and hourly `RANGE COLUMNS (recorded_at)` partitioning.
- **In-Database Real-Time Alerting:** `AFTER INSERT` SQL trigger (`trg_vital_alert_optimized`) automatically logs `CRITICAL` ($\text{SpO}_2 < 90\%$, $\text{HR} > 120$ or $< 45$ bpm) and `WARNING` ($\text{BP\_SYS} > 160$ or $< 80$ mmHg) events into `clinical_alerts`.
- **Empirical Benchmarks (`scripts/benchmark_mysql.py`):**
  - **Ingestion:** `513.59 rows/s` (single-row autocommit) → `30,461.51 rows/s` (baseline batched, `59.3×`) → `13,923.94 rows/s` (optimized batched + trigger, `27.1×`), generating `15,264` clinical alerts.
  - **Query Speedup:** `6.39×` faster on 15-min patient windows (`76.72 ms` → `12.00 ms`) and `5.45×` faster on 1-hr aggregations (`74.17 ms` → `13.61 ms`).

---

## Repository Structure
- `sql/schema.sql` — Database, tables, partitions, and real-time alerting trigger
- `queries.txt` — Step-by-step SQL commands (`EXPLAIN`, `SHOW PROFILES`, Q1–Q4, storage audit)
- `scripts/download_vitaldb.py` — Downloads the 25-patient VitalDB subset via Python
- `scripts/benchmark_mysql.py` — Runs the ingestion and clinical query benchmarks
- `scripts/generate_charts.py` — Generates benchmark plots in `figures/`
- `results/benchmark_results.json` — Raw measured benchmark metrics
- `figures/` — Benchmark charts and terminal output screenshot

---

## Quick Start
```powershell
pip install vitaldb pandas mysql-connector-python matplotlib
python scripts\download_vitaldb.py
python scripts\benchmark_mysql.py --user root --password "YOUR_MYSQL_PASSWORD"
python scripts\generate_charts.py
```
