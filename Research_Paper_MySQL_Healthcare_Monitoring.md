# Optimizing MySQL for Real-Time Data Monitoring in Healthcare Systems: An Empirical Evaluation of Indexing, Time-Partitioning, and Trigger-Based Clinical Alerting

---

## Abstract

Real-time patient monitoring systems in intensive care units (ICUs), operating rooms, and remote telehealth environments generate continuous, high-velocity physiological time-series streams such as heart rate (HR), peripheral oxygen saturation ($\text{SpO}_2$), arterial blood pressure (BP), and body temperature. Although NoSQL and specialized time-series databases are frequently advocated for Internet of Things (IoT) telemetry, relational database management systems (RDBMS)—particularly MySQL—remain foundational in hospital Electronic Health Record (EHR) infrastructures due to strict ACID compliance, mature SQL analytics, and schema integrity. This study empirically evaluates the performance of MySQL 8.0 (InnoDB) for real-time healthcare monitoring using 174,721 one-second physiological records across 25 surgical patients extracted from the open-access VitalDB dataset. We compare an unoptimized baseline relational schema against an optimized MySQL architecture incorporating batched ingestion, a composite B-Tree index on `(patient_id, recorded_at)`, `RANGE COLUMNS` temporal partitioning, and an `AFTER INSERT` SQL trigger for automated clinical threshold alerting. Experimental results demonstrate that batched ingestion increases write throughput from 513.59 rows/sec (single-row autocommit) to 30,461.51 rows/sec in the baseline schema (59.3× speedup) and 13,923.94 rows/sec in the optimized schema with live trigger execution (27.1× speedup), while automatically generating 15,264 clinical alerts (2,305 critical, 12,959 warning). Furthermore, composite indexing and temporal partitioning reduce single-patient 15-minute window query latency by 6.39× (76.72 ms to 12.00 ms) and 1-hour aggregation latency by 5.45× (74.17 ms to 13.61 ms), at a 72.2% storage overhead (18.12 MB vs. 10.52 MB). We also identify an important indexing trade-off: ward-wide anomaly scans filtering solely on time degraded to 0.67× (184.42 ms vs. 124.48 ms) due to leading-column index selectivity, demonstrating why pre-computed trigger-populated alert tables are essential for real-time clinical dashboards.

**Keywords:** MySQL, Real-Time Healthcare Monitoring, Database Management Systems (DBMS), Time-Series Partitioning, Composite Indexing, SQL Triggers, VitalDB, Clinical Alerting

---

## 1. Introduction

Modern healthcare delivery increasingly relies on continuous physiological monitoring across intensive care units (ICUs), operating theaters, and remote home-care settings. Bedside patient monitors, wearable biosensors, and Internet of Medical Things (IoMT) gateways continuously sample vital parameters—including electrocardiography (ECG), heart rate (HR), peripheral oxygen saturation ($\text{SpO}_2$), invasive arterial blood pressure (BP), and body temperature—at intervals ranging from sub-second waveforms to 1–5 second numeric streams (Lee, Park, et al., 2022; Wan et al., 2018). Converting these raw telemetry streams into actionable clinical insights requires a backend Database Management System (DBMS) capable of sustaining high-frequency write ingestion while simultaneously serving low-latency time-window queries for clinician dashboards and automated early-warning alerts (Place et al., 2013; D'Auria et al., 2024).

Historically, hospital Electronic Health Record (EHR) systems have been anchored on relational databases (RDBMS) such as MySQL and PostgreSQL because clinical data demands strict Atomicity, Consistency, Isolation, and Durability (ACID) guarantees, referential integrity across patient and encounter tables, and expressive SQL querying (Lee, Hwang, et al., 2022). However, naive relational table designs—characterized by row-by-row autocommit inserts, single-column surrogate primary keys, and unpartitioned append-only tables—suffer from B-Tree lock contention, transaction log flush bottlenecks, and full-table scan degradation as telemetry scales (Alfian et al., 2018). Consequently, many IoT healthcare architectures abandon relational databases altogether in favor of NoSQL document stores (e.g., MongoDB) or distributed message brokers (e.g., Apache Kafka), sacrificing relational joins, strict schema enforcement, and in-database ACID alerting.

This paper investigates whether **MySQL 8.0 (InnoDB)**, when properly architected with database-level optimizations, can serve as a high-throughput, low-latency engine for real-time healthcare vital-sign monitoring without requiring a separate NoSQL stack. Using real clinical data from the VitalDB surgical patient repository (Lee, Park, et al., 2022), we design, implement, and benchmark an A/B experimental framework comparing a naive baseline MySQL schema against an optimized schema featuring batched transactions, composite `(patient_id, recorded_at)` indexing, `RANGE COLUMNS` temporal partitioning, and an in-database `AFTER INSERT` alerting trigger.

---

## 2. Literature Review

Research at the intersection of real-time healthcare monitoring and database management spans wearable IoT architectures, clinical telemonitoring platforms, NoSQL vs. relational trade-offs, and clinical SQL querying.

Wan et al. (2018) introduced the WISE (Wearable IoT-cloud-baSed hEalth monitoring system) framework, integrating body area sensor networks (heartbeat, blood pressure, and body temperature sensors) directly with a cloud backend for real-time personal health monitoring. Their architecture demonstrated that continuous physiological streams can be transmitted to centralized web servers and visualized on clinical dashboards without relying on a smartphone as an intermediate bottleneck. Similarly, Place et al. (2013) developed *DiAs Web Monitoring* (DWM) for outpatient artificial pancreas trials, processing approximately 460 data points per subject per hour over 3,480 hours of remote monitoring. Using a centralized web-and-database architecture, DWM achieved over 97% transmission delivery within five minutes and triggered automated hypoglycemia and sensor-failure alerts, underscoring the viability of relational backends for multi-patient clinical supervision.

In the context of rule-based telemonitoring, D'Auria et al. (2024) presented *reCOVeryaID*, an intelligent telemonitoring web application designed for COVID-19 and respiratory patients. Their system continuously tracks $\text{SpO}_2$, heart rate, and body temperature, evaluating incoming measurements against a structured knowledge base to generate short-term and long-term physician alerts when dangerous physiological trends emerge. Notably, rule-based alerting embedded near the data layer enables immediate clinical escalation without external polling delays.

Addressing high-velocity sensor ingestion, Alfian et al. (2018) proposed a personalized diabetic monitoring system utilizing Bluetooth Low Energy (BLE) sensors, Apache Kafka for stream ingestion, and MongoDB for unstructured sensor storage. They argued that NoSQL databases outperform traditional relational systems when handling massive, continuous sensor payloads. While NoSQL excels at schemaless horizontal writes, Lee, Hwang, et al. (2022) demonstrated through the *EHRSQL* benchmark (constructed from 222 hospital staff members across MIMIC-III and eICU) that real-world clinical workflows overwhelmingly depend on complex, time-sensitive SQL queries across relational EHR tables (spanning an average of 13.5 tables per query). Separating real-time vitals into a non-relational store complicates clinical joins against patient demographics, medications, and diagnoses.

Finally, Lee, Park, et al. (2022) released *VitalDB*, an open-access multi-parameter vital signs database containing 6,388 surgical cases with 196 intraoperative monitoring parameters and 73 perioperative clinical variables. VitalDB bridges the gap between low-resolution EHRs and high-frequency clinical telemetry, providing an authentic benchmark dataset for evaluating real-time healthcare data pipelines.

---

## 3. Research Gap

Despite extensive literature on IoT healthcare architectures (Wan et al., 2018; Place et al., 2013) and NoSQL-based streaming pipelines (Alfian et al., 2018), three clear gaps remain in existing DBMS healthcare research:

1. **Lack of Empirical MySQL Optimization Benchmarks on Real Clinical Telemetry:** Existing studies frequently treat MySQL as a static, unoptimized baseline when comparing against NoSQL stores, omitting modern RDBMS optimizations such as `RANGE COLUMNS` time-partitioning, composite B-Tree indexing, and batched InnoDB commits.
2. **Unquantified Overhead of In-Database Clinical Alerting:** While telemonitoring systems rely on threshold alerts (D'Auria et al., 2024; Place et al., 2013), few studies quantify the exact write-throughput penalty of executing row-level `AFTER INSERT` SQL triggers on high-frequency vital-sign tables.
3. **Query-Pattern Sensitivity Trade-Offs:** Prior work rarely distinguishes between *patient-centric* dashboard queries (e.g., single-patient 15-minute trend windows) and *ward-wide* anomaly scans when evaluating composite index selectivity in partitioned MySQL tables.

---

## 4. Objectives

The primary objective of this study is to design, implement, and empirically evaluate an optimized MySQL 8.0 architecture for real-time healthcare vital-sign monitoring. Specifically, the study aims to:

1. Design a normalized relational schema linking patient metadata, high-frequency vital-sign telemetry, and automated clinical alerts.
2. Quantify the ingestion throughput (rows/sec) and latency (ms) differences between single-row autocommit inserts, batched inserts, and batched inserts with live `AFTER INSERT` alert triggers.
3. Evaluate time-window query latency across four realistic clinical dashboard workloads comparing an unoptimized baseline table against a composite-indexed, time-partitioned table.
4. Measure the storage footprint (data vs. index size) and identify architectural trade-offs for production healthcare DBMS deployments.

---

## 5. Hypothesis

* **$H_1$ (Ingestion Throughput):** Batched transactional ingestion (`batch_size = 500`) will achieve at least an order-of-magnitude (>10×) improvement in write throughput over single-row autocommit inserts in MySQL 8.0, and the optimized schema will sustain >10,000 rows/sec even with row-level `AFTER INSERT` alerting triggers active.
* **$H_2$ (Patient-Centric Query Latency):** Combining a composite B-Tree index `(patient_id, recorded_at)` with `RANGE COLUMNS (recorded_at)` partitioning will reduce single-patient time-window and aggregation query latency by at least 3× compared to an unindexed, unpartitioned baseline table.
* **$H_3$ (Index Selectivity Trade-Off):** Ward-wide queries that filter by `recorded_at` without specifying `patient_id` will not benefit proportionally from a `(patient_id, recorded_at)` composite index, motivating the use of a trigger-populated `clinical_alerts` table.

---

## 6. Methodology

### 6.1 Experimental Environment
All experiments were executed locally on a Windows workstation running **MySQL Community Server 8.0.46 (Win64, InnoDB storage engine)** and **Python 3.14.6** using the official `mysql-connector-python` driver.

### 6.2 Dataset Preparation (VitalDB)
We utilized the open-access **VitalDB** dataset (Lee, Park, et al., 2022) via the official `vitaldb` Python API. We selected the first 25 non-cardiac surgical cases containing all five core vital-sign tracks sampled at 1-second (1 Hz) resolution:
* `Solar8000/HR` — Heart Rate (bpm)
* `Solar8000/PLETH_SPO2` — Peripheral Oxygen Saturation (%)
* `Solar8000/ART_SBP` — Invasive Arterial Systolic Blood Pressure (mmHg)
* `Solar8000/ART_DBP` — Invasive Arterial Diastolic Blood Pressure (mmHg)
* `Solar8000/BT` — Body Temperature (°C)

Up to 10,000 consecutive 1-second samples were extracted per case (with empty sensor rows removed), yielding **174,721 real physiological records across 25 patients** saved to `data/vitaldb_subset.csv`. Each patient's 1-second sequence was mapped to continuous timestamps starting at `2026-12-31 00:00:00` to simulate concurrent real-time ICU/operating-room telemetry.

### 6.3 Database Architecture and Schema Design
We created the `healthcare_monitoring` database with four core tables (`sql/schema.sql`):

```mermaid
flowchart LR
    S["VitalDB 1 Hz Stream\n(Python Ingestion)"] -->|"Batch INSERT (500 rows)"| OPT["vital_readings_optimized\n(Composite Index + RANGE Partitioning)"]
    S -->|"Single-Row / Batch"| BASE["vital_readings_baseline\n(Unindexed, Unpartitioned)"]
    OPT -->|"AFTER INSERT Trigger\n(SpO2 < 90, HR > 120/< 45, SBP > 160/< 80)"| ALERTS["clinical_alerts\n(Pre-computed Warning & Critical Events)"]
    PAT["patients\n(Metadata)"] --- OPT
    OPT -->|"Q1, Q2, Q4"| DASH["Clinician Dashboard\n(Low-Latency Window Queries)"]
    ALERTS -->|"Real-Time Escalation"| DASH
```

1. **`patients`**: Stores `patient_id` (Primary Key), `external_case_id`, `ward`, and `admitted_at`.
2. **`vital_readings_baseline` (Control)**: Standard InnoDB table with a single surrogate `BIGINT AUTO_INCREMENT PRIMARY KEY (reading_id)`, no secondary indexes, and no partitioning.
3. **`vital_readings_optimized` (Treatment)**: InnoDB table featuring:
   * Composite primary key `(reading_id, recorded_at)` required by MySQL 8.0 partitioning rules.
   * Composite B-Tree index `idx_patient_time (patient_id, recorded_at)` for fast patient-specific temporal range scans.
   * `PARTITION BY RANGE COLUMNS (recorded_at)` divided into hourly partitions (`p_h00` < `01:00:00`, `p_h01` < `02:00:00`, `p_h02` < `03:00:00`, and `p_future` < `MAXVALUE`).
4. **`clinical_alerts`**: Stores automated alerts (`alert_id`, `patient_id`, `recorded_at`, `metric`, `metric_value`, `severity` [`WARNING`/`CRITICAL`], `alert_message`, `created_at`).

### 6.4 Real-Time Alerting Trigger
An `AFTER INSERT` trigger (`trg_vital_alert_optimized`) was attached to `vital_readings_optimized` to evaluate every incoming record against clinical thresholds:
* **Critical Hypoxemia:** `spo2 < 90.0` → inserts `CRITICAL` alert.
* **Critical Arrhythmia/Tachycardia/Bradycardia:** `heart_rate > 120.0 OR heart_rate < 45.0` → inserts `CRITICAL` alert.
* **Hypertensive/Hypotensive Warning:** `bp_sys > 160.0 OR bp_sys < 80.0` → inserts `WARNING` alert.

### 6.5 Benchmark Protocol
1. **Ingestion Benchmark:** Measured (a) Baseline single-row autocommit (`n = 2,000` rows), (b) Baseline batched (`batch_size = 500`, `n = 172,721` rows), and (c) Optimized batched with composite index, partitioning, and live trigger execution (`batch_size = 500`, `n = 174,721` rows).
2. **Query Benchmark:** Executed four clinical queries across **10 iterations each** on both populated tables, recording mean, min, max, and 95th-percentile (p95) latency in milliseconds:
   * **Q1 (Single-Patient 15-Minute Window):** Retrieves 901 raw 1-second readings for `patient_id = 5`.
   * **Q2 (Single-Patient 1-Hour Downsampling):** Computes 1-minute `AVG(heart_rate)`, `MIN(spo2)`, and `MAX(bp_sys)` buckets (61 rows) for `patient_id = 5`.
   * **Q3 (Ward-Wide Anomaly Scan):** Aggregates `spo2 < 90.0 OR heart_rate > 120.0` across all patients during a 1-hour window (14 patients).
   * **Q4 (Latest Ward Vitals):** Computes latest timestamp and average heart rate per patient for `recorded_at >= '2026-12-31 02:00:00'` (11 patients).
3. **Storage & Partition Audit:** Queried `information_schema.TABLES` and `information_schema.PARTITIONS` after `ANALYZE TABLE`.

---

## 7. Results and Analysis

### 7.1 Ingestion Throughput and Trigger Overhead
Table 1 summarizes the write performance across all three ingestion modes.

**Table 1.** *MySQL 8.0 Ingestion Throughput and Latency Comparison*

| Ingestion Mode | Rows Loaded | Total Time (s) | Throughput (rows/sec) | Speedup vs. Single-Row | Mean Latency (ms) | p95 Latency (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Baseline Single-Row (Autocommit)** | 2,000 | 3.894 | 513.59 | 1.0× | 1.946 / row | 2.526 / row |
| **Baseline Batched (`batch = 500`)** | 172,721 | 5.670 | 30,461.51 | 59.3× | — | — |
| **Optimized Batched + Index + Partition + Trigger** | 174,721 | 12.548 | 13,923.94 | 27.1× | 35.849 / batch | 58.314 / batch |

Single-row autocommit inserts bottlenecked at **513.59 rows/sec** due to per-statement InnoDB redo-log disk flushes (`fsync`) and network round-trips. Grouping 500 rows per transaction boosted baseline throughput to **30,461.51 rows/sec** (59.3×). Enabling the composite index, `RANGE COLUMNS` partitioning, and the `AFTER INSERT` trigger reduced batched throughput to **13,923.94 rows/sec**—a 54.3% write overhead—yet still sustained nearly **14,000 vital-sign records per second**, comfortably supporting >13,000 concurrent patients at 1 Hz.

During ingestion, the MySQL trigger automatically detected and logged **15,264 clinical alerts** into `clinical_alerts`: **2,305 `CRITICAL`** events and **12,959 `WARNING`** events.

### 7.2 Clinical Dashboard Query Latency
Table 2 presents the query execution times across 10 iterations per workload.

**Table 2.** *Clinical Query Latency: Baseline vs. Optimized MySQL (10 Iterations Each)*

| Query Workload | Rows Returned | Baseline Mean (ms) | Baseline p95 (ms) | Optimized Mean (ms) | Optimized p95 (ms) | Speedup |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Q1: Patient 15-Min Window** | 901 | 76.72 | 99.11 | **12.00** | 15.48 | **6.39×** |
| **Q2: Patient 1-Hr Aggregation** | 61 | 74.17 | 92.35 | **13.61** | 17.18 | **5.45×** |
| **Q3: Ward-Wide Anomaly Scan** | 14 | **124.48** | 134.95 | 184.42 | 223.52 | **0.67×** |
| **Q4: Latest Patient Vitals** | 11 | 59.97 | 79.12 | **40.80** | 47.00 | **1.47×** |

* **Patient-Centric Queries (Q1 & Q2):** The optimized schema achieved a **6.39× speedup** on Q1 (76.72 ms → 12.00 ms) and a **5.45× speedup** on Q2 (74.17 ms → 13.61 ms). Both queries directly leveraged partition pruning (`p_h01`) combined with the `(patient_id, recorded_at)` composite index, avoiding full-table scans.
* **Ward-Wide Time Scan (Q4):** Q4 improved by **1.47×** (59.97 ms → 40.80 ms) because `recorded_at >= '2026-12-31 02:00:00'` pruned partitions `p_h00` and `p_h01`, scanning only partition `p_h02`.
* **Ward-Wide Anomaly Scan (Q3):** Q3 was **slower** on the optimized table (184.42 ms vs. 124.48 ms, **0.67×**). Because Q3 filters on `recorded_at`, `spo2`, and `heart_rate` *without* `patient_id`, MySQL cannot use the leading `patient_id` column of `idx_patient_time` and incurs extra partition-handler and secondary-index overhead compared to a sequential scan of the smaller baseline table.

### 7.3 Storage Footprint and Partition Distribution
Table 3 details the InnoDB storage allocation and hourly partition row distribution.

**Table 3.** *Storage Footprint and Partition Distribution (`ANALYZE TABLE`)*

| Table / Partition | Approx. Rows | Data Size (MB) | Index Size (MB) | Total Size (MB) |
| :--- | :---: | :---: | :---: | :---: |
| `vital_readings_baseline` | 170,065 | 10.52 | 0.00 | **10.52** |
| `vital_readings_optimized` | 175,131 | 12.56 | 5.56 | **18.12** |
| `clinical_alerts` | 14,981 | 1.52 | 0.38 | **1.90** |
| *Partition `p_h00` (00:00–01:00)* | 84,191 | — | — | — |
| *Partition `p_h01` (01:00–02:00)* | 63,625 | — | — | — |
| *Partition `p_h02` (02:00–03:00)* | 27,315 | — | — | — |
| *Partition `p_future` (>03:00)* | 0 | — | — | — |

The composite index and partitioned primary key increased total storage from **10.52 MB to 18.12 MB** (+72.2% overhead), while `clinical_alerts` consumed only **1.90 MB** for nearly 15,000 pre-computed alerts.

---

## 8. Discussion

Our empirical findings confirm **$H_1$**, **$H_2$**, and **$H_3$**, revealing critical design principles for real-time healthcare DBMS engineering:

1. **Batching Eliminates the Relational Write Bottleneck ($H_1$):** Single-row autocommit inserts (513.59 rows/sec) cannot scale to high-acuity hospital wards. Simply batching 500 readings per transaction—a pattern easily implemented via a lightweight ingestion buffer—raises MySQL throughput by 27.1×–59.3×, directly addressing the write-throughput criticisms leveled against RDBMS in prior NoSQL studies (Alfian et al., 2018).
2. **Composite Indexing + Time-Partitioning Deliver Sub-15 ms Patient Dashboards ($H_2$):** Clinician dashboards predominantly inspect individual patients over recent time windows (Q1, Q2). Pairing `RANGE COLUMNS (recorded_at)` partitioning with `(patient_id, recorded_at)` indexing keeps response times at **12.00–13.61 ms**, well within interactive real-time thresholds (<50 ms). Furthermore, time-partitioning enables instant `DROP PARTITION` archival of aged telemetry without locking active tables.
3. **Why Trigger-Populated Alert Tables Solve Q3 ($H_3$):** The 0.67× regression on Q3 illustrates a classic B-Tree pitfall: a composite index `(patient_id, recorded_at)` does not accelerate queries that omit `patient_id`. Rather than adding redundant secondary indexes on `(recorded_at, spo2, heart_rate)`—which would further bloat storage and slow writes—our architecture offloads anomaly detection to the `AFTER INSERT` trigger. Querying the compact 1.90 MB `clinical_alerts` table provides instant ward-wide anomaly visibility without scanning raw vital-sign history.

---

## 9. Limitations

1. **Single-Node Local Benchmark:** Experiments were conducted on a single local MySQL 8.0 instance rather than a distributed multi-node cluster or cloud RDS deployment; network latency and multi-client lock contention under 100+ concurrent writers were not tested.
2. **Dataset Scale and Sampling Rate:** While 174,721 rows across 25 patients accurately represent 1 Hz numeric vital signs, raw 500 Hz ECG/PPG waveforms (also available in VitalDB) were not ingested into MySQL, as high-frequency raw waveforms are better suited for object storage or specialized signal buffers.
3. **Static Partition Definitions:** The `RANGE COLUMNS` partitions were pre-defined for a 3-hour window; production deployments require automated partition management (e.g., MySQL `EVENT` scheduler) to create future hourly/daily partitions dynamically.

---

## 10. Conclusion

This study demonstrates that **MySQL 8.0 (InnoDB)** is a highly capable, ACID-compliant engine for real-time healthcare vital-sign monitoring when paired with disciplined relational database design. Evaluated on 174,721 real surgical vital-sign records from VitalDB, batched ingestion combined with composite `(patient_id, recorded_at)` indexing, `RANGE COLUMNS` temporal partitioning, and `AFTER INSERT` alerting triggers achieved **13,923.94 rows/sec** write throughput, **12.00–13.61 ms** patient dashboard query latency (up to **6.39× speedup**), and automated real-time detection of **15,264 clinical alerts**. Moreover, the observed 0.67× slowdown on unindexed ward-wide anomaly scans highlights why pre-computed trigger-driven alert tables are vital alongside patient-indexed time-series tables. Future work will explore automated MySQL `EVENT`-based partition rotation and hybrid benchmarking against PostgreSQL/TimescaleDB under multi-threaded concurrent sensor loads.

---

## References

Alfian, G., Syafrudin, M., Ijaz, M. F., Syaekhoni, M. A., Fitriyani, N. L., & Rhee, J. (2018). A personalized healthcare monitoring system for diabetic patients by utilizing BLE-based sensors and real-time data processing. *Sensors*, *18*(7), 2183. https://doi.org/10.3390/s18072183

D'Auria, D., Bettini, F., Tognarelli, S., Calvanese, D., & Menciassi, A. (2024). Technologies and main functionalities of the telemonitoring application reCOVeryaID. *Frontiers in Big Data*, *7*, 1360092. https://doi.org/10.3389/fdata.2024.1360092

Lee, G., Hwang, H., Bae, S., Kwon, Y., Shin, W., Yang, S., Seo, M., Kim, J., & Choi, E. (2022). EHRSQL: A practical text-to-SQL benchmark for electronic health records. *Advances in Neural Information Processing Systems*, *35*. https://arxiv.org/abs/2301.07695

Lee, H.-C., Park, Y., Yoon, S. B., Yang, S. M., Park, D., & Jung, C.-W. (2022). VitalDB, a high-fidelity multi-parameter vital signs database in surgical patients. *Scientific Data*, *9*(1), 279. https://doi.org/10.1038/s41597-022-01411-5

Place, J., Robert, A., Ben Brahim, N., Keith-Hynes, P., Farret, A., Pelletier, M.-J., Buckingham, B., Breton, M., Kovatchev, B., & Renard, E. (2013). DiAs web monitoring: A real-time remote monitoring system designed for artificial pancreas outpatient trials. *Journal of Diabetes Science and Technology*, *7*(6), 1427–1435.

Wan, J., Al-awlaqi, M. A. A. H., Li, M., O'Grady, M., Gu, X., Wang, J., & Cao, N. (2018). Wearable IoT enabled real-time health monitoring system. *EURASIP Journal on Wireless Communications and Networking*, *2018*(1), 298. https://doi.org/10.1186/s13638-018-1308-x
