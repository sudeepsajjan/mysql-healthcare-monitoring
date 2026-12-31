import os
import sys
import json
import time
import argparse
import statistics
import pandas as pd
import mysql.connector

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_PATH = os.path.join(BASE_DIR, "data", "vitaldb_subset.csv")
SCHEMA_PATH = os.path.join(BASE_DIR, "sql", "schema.sql")
RESULTS_DIR = os.path.join(BASE_DIR, "results")
os.makedirs(RESULTS_DIR, exist_ok=True)


def percentile(values, p):
    if not values:
        return 0.0
    s = sorted(values)
    k = (len(s) - 1) * (p / 100.0)
    f = int(k)
    c = min(f + 1, len(s) - 1)
    return s[f] + (s[c] - s[f]) * (k - f)


def execute_schema(conn):
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        sql_text = f.read()

    # Parse statements respecting DELIMITER //
    statements = []
    delimiter = ";"
    buf = []
    for raw_line in sql_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("--"):
            continue
        if line.upper().startswith("DELIMITER "):
            delimiter = line.split()[1]
            continue
        buf.append(raw_line)
        joined = "\n".join(buf).strip()
        if joined.endswith(delimiter):
            stmt = joined[: -len(delimiter)].strip()
            if stmt:
                statements.append(stmt)
            buf = []

    cur = conn.cursor()
    for stmt in statements:
        cur.execute(stmt)
    conn.commit()
    cur.close()


def main():
    parser = argparse.ArgumentParser(description="Benchmark MySQL for Real-Time Healthcare Monitoring")
    parser.add_argument("--host", default=os.getenv("MYSQL_HOST", "localhost"))
    parser.add_argument("--port", type=int, default=int(os.getenv("MYSQL_PORT", "3306")))
    parser.add_argument("--user", default=os.getenv("MYSQL_USER", "root"))
    parser.add_argument("--password", default=os.getenv("MYSQL_PASSWORD", ""))
    args = parser.parse_args()

    if not os.path.exists(DATA_PATH):
        print(f"ERROR: Dataset not found at {DATA_PATH}. Run download_vitaldb.py first.")
        sys.exit(1)

    print("Connecting to MySQL...")
    conn = mysql.connector.connect(
        host=args.host,
        port=args.port,
        user=args.user,
        password=args.password,
    )
    print("Initializing schema...")
    execute_schema(conn)
    conn.database = "healthcare_monitoring"

    print(f"Loading dataset from {DATA_PATH}...")
    df = pd.read_csv(DATA_PATH)
    df = df.where(pd.notnull(df), None)
    total_rows = len(df)
    print(f"Loaded {total_rows:,} rows across {df['patient_id'].nunique()} patients.")

    # Populate patients table
    cur = conn.cursor()
    patient_rows = (
        df[["patient_id", "case_id"]]
        .drop_duplicates()
        .apply(lambda r: (int(r["patient_id"]), int(r["case_id"])), axis=1)
        .tolist()
    )
    cur.executemany(
        "INSERT INTO patients (patient_id, external_case_id) VALUES (%s, %s)",
        patient_rows,
    )
    conn.commit()

    # Prepare tuples for vital readings
    records = []
    for row in df.itertuples(index=False):
        records.append((
            int(row.patient_id),
            row.recorded_at,
            None if pd.isna(row.heart_rate) else float(row.heart_rate),
            None if pd.isna(row.spo2) else float(row.spo2),
            None if pd.isna(row.bp_sys) else float(row.bp_sys),
            None if pd.isna(row.bp_dia) else float(row.bp_dia),
            None if pd.isna(row.temp_c) else float(row.temp_c),
        ))

    results = {"dataset_rows": total_rows, "patients": len(patient_rows), "ingestion": {}, "queries": {}, "storage": {}}

    # 1A. Baseline single-row autocommit sample (first 2,000 rows)
    sample_n = min(2000, len(records))
    conn.autocommit = True
    insert_base_sql = (
        "INSERT INTO vital_readings_baseline "
        "(patient_id, recorded_at, heart_rate, spo2, bp_sys, bp_dia, temp_c) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s)"
    )
    latencies_single = []
    t0 = time.perf_counter()
    for rec in records[:sample_n]:
        ts = time.perf_counter()
        cur.execute(insert_base_sql, rec)
        latencies_single.append((time.perf_counter() - ts) * 1000.0)
    t_single = time.perf_counter() - t0
    results["ingestion"]["baseline_single_row"] = {
        "rows": sample_n,
        "total_sec": round(t_single, 3),
        "rows_per_sec": round(sample_n / t_single, 2),
        "mean_ms": round(statistics.mean(latencies_single), 3),
        "p95_ms": round(percentile(latencies_single, 95), 3),
    }
    print(f"[Baseline Single-Row] {sample_n} rows in {t_single:.2f}s ({sample_n/t_single:.1f} rows/s)")

    # 1B. Baseline batched load for remaining rows
    conn.autocommit = False
    batch_size = 500
    t0 = time.perf_counter()
    for i in range(sample_n, len(records), batch_size):
        cur.executemany(insert_base_sql, records[i : i + batch_size])
        conn.commit()
    t_base_batch = time.perf_counter() - t0
    rem_n = len(records) - sample_n
    results["ingestion"]["baseline_batched"] = {
        "rows": rem_n,
        "batch_size": batch_size,
        "total_sec": round(t_base_batch, 3),
        "rows_per_sec": round(rem_n / t_base_batch, 2) if t_base_batch > 0 else 0,
    }
    print(f"[Baseline Batched] {rem_n:,} rows in {t_base_batch:.2f}s ({rem_n/t_base_batch:.1f} rows/s)")

    # 1C. Optimized batched load (with composite index, RANGE partitioning, and real-time alert trigger)
    insert_opt_sql = (
        "INSERT INTO vital_readings_optimized "
        "(patient_id, recorded_at, heart_rate, spo2, bp_sys, bp_dia, temp_c) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s)"
    )
    batch_latencies = []
    t0 = time.perf_counter()
    for i in range(0, len(records), batch_size):
        tb = time.perf_counter()
        cur.executemany(insert_opt_sql, records[i : i + batch_size])
        conn.commit()
        batch_latencies.append((time.perf_counter() - tb) * 1000.0)
    t_opt_batch = time.perf_counter() - t0
    results["ingestion"]["optimized_batched_with_triggers"] = {
        "rows": len(records),
        "batch_size": batch_size,
        "total_sec": round(t_opt_batch, 3),
        "rows_per_sec": round(len(records) / t_opt_batch, 2),
        "mean_batch_ms": round(statistics.mean(batch_latencies), 3),
        "p95_batch_ms": round(percentile(batch_latencies, 95), 3),
    }
    print(f"[Optimized Batched + Trigger] {len(records):,} rows in {t_opt_batch:.2f}s ({len(records)/t_opt_batch:.1f} rows/s)")

    # Check alerts generated
    cur.execute("SELECT severity, COUNT(*) FROM clinical_alerts GROUP BY severity")
    alert_counts = {row[0]: int(row[1]) for row in cur.fetchall()}
    results["alerts_generated"] = alert_counts
    print(f"Real-time alerts generated by MySQL trigger: {alert_counts}")

    # 2. Clinical Dashboard Query Benchmarks (10 iterations each)
    queries = {
        "Q1_patient_15min_window": """
            SELECT recorded_at, heart_rate, spo2, bp_sys, bp_dia, temp_c
            FROM {table}
            WHERE patient_id = 5
              AND recorded_at BETWEEN '2026-12-31 01:15:00' AND '2026-12-31 01:30:00'
            ORDER BY recorded_at DESC
        """,
        "Q2_patient_1hr_aggregation": """
            SELECT DATE_FORMAT(recorded_at, '%Y-%m-%d %H:%i:00') AS minute_bucket,
                   ROUND(AVG(heart_rate), 1) AS avg_hr,
                   MIN(spo2) AS min_spo2,
                   MAX(bp_sys) AS max_sbp
            FROM {table}
            WHERE patient_id = 5
              AND recorded_at BETWEEN '2026-12-31 01:00:00' AND '2026-12-31 02:00:00'
            GROUP BY minute_bucket
            ORDER BY minute_bucket
        """,
        "Q3_ward_anomaly_scan": """
            SELECT patient_id, COUNT(*) AS critical_events, MIN(spo2) AS lowest_spo2, MAX(heart_rate) AS peak_hr
            FROM {table}
            WHERE recorded_at BETWEEN '2026-12-31 01:00:00' AND '2026-12-31 02:00:00'
              AND (spo2 < 90.0 OR heart_rate > 120.0)
            GROUP BY patient_id
        """,
        "Q4_latest_patient_vitals": """
            SELECT patient_id, MAX(recorded_at) AS last_seen, AVG(heart_rate) AS avg_hr
            FROM {table}
            WHERE recorded_at >= '2026-12-31 02:00:00'
            GROUP BY patient_id
        """,
    }

    iterations = 10
    for qname, qtemplate in queries.items():
        results["queries"][qname] = {}
        for label, tbl in [("baseline", "vital_readings_baseline"), ("optimized", "vital_readings_optimized")]:
            sql = qtemplate.format(table=tbl)
            times_ms = []
            row_count = 0
            for _ in range(iterations):
                tq = time.perf_counter()
                cur.execute(sql)
                rows = cur.fetchall()
                times_ms.append((time.perf_counter() - tq) * 1000.0)
                row_count = len(rows)
            results["queries"][qname][label] = {
                "rows_returned": row_count,
                "mean_ms": round(statistics.mean(times_ms), 2),
                "min_ms": round(min(times_ms), 2),
                "max_ms": round(max(times_ms), 2),
                "p95_ms": round(percentile(times_ms, 95), 2),
            }
        b_ms = results["queries"][qname]["baseline"]["mean_ms"]
        o_ms = results["queries"][qname]["optimized"]["mean_ms"]
        speedup = round(b_ms / o_ms, 2) if o_ms > 0 else 0
        results["queries"][qname]["speedup_x"] = speedup
        print(f"[{qname}] Baseline: {b_ms} ms | Optimized: {o_ms} ms | Speedup: {speedup}x")

    # 3. Storage & Partition Metrics
    cur.execute("ANALYZE TABLE vital_readings_baseline, vital_readings_optimized, clinical_alerts")
    cur.fetchall()
    cur.execute("""
        SELECT TABLE_NAME, TABLE_ROWS,
               ROUND(DATA_LENGTH / 1024 / 1024, 2) AS data_mb,
               ROUND(INDEX_LENGTH / 1024 / 1024, 2) AS index_mb
        FROM information_schema.TABLES
        WHERE TABLE_SCHEMA = 'healthcare_monitoring'
          AND TABLE_NAME IN ('vital_readings_baseline', 'vital_readings_optimized', 'clinical_alerts')
    """)
    for tbl_name, tbl_rows, data_mb, idx_mb in cur.fetchall():
        results["storage"][tbl_name] = {
            "approx_rows": int(tbl_rows or 0),
            "data_mb": float(data_mb or 0),
            "index_mb": float(idx_mb or 0),
            "total_mb": round(float(data_mb or 0) + float(idx_mb or 0), 2),
        }

    # Partition breakdown
    cur.execute("""
        SELECT PARTITION_NAME, TABLE_ROWS
        FROM information_schema.PARTITIONS
        WHERE TABLE_SCHEMA = 'healthcare_monitoring'
          AND TABLE_NAME = 'vital_readings_optimized'
    """)
    results["partitions"] = [
        {"partition": row[0], "approx_rows": int(row[1] or 0)} for row in cur.fetchall()
    ]

    cur.close()
    conn.close()

    out_json = os.path.join(RESULTS_DIR, "benchmark_results.json")
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(f"\nBenchmark complete! Results saved to {out_json}")


if __name__ == "__main__":
    main()
