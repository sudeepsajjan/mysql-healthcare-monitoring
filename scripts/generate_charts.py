import json
import os
import matplotlib.pyplot as plt
import numpy as np

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS_PATH = os.path.join(BASE_DIR, "results", "benchmark_results.json")
FIG_DIR = os.path.join(BASE_DIR, "figures")
os.makedirs(FIG_DIR, exist_ok=True)

with open(RESULTS_PATH, "r", encoding="utf-8") as f:
    data = json.load(f)

plt.rcParams.update({
    "font.family": "sans-serif",
    "font.size": 10,
    "axes.edgecolor": "#333333",
    "axes.linewidth": 0.8,
})

# 1. Ingestion Throughput Chart
ing = data["ingestion"]
labels = [
    "Baseline\nSingle-Row",
    "Optimized Batched\n(Index + Partition + Trigger)",
    "Baseline\nBatched (No Index/Trigger)",
]
values = [
    ing["baseline_single_row"]["rows_per_sec"],
    ing["optimized_batched_with_triggers"]["rows_per_sec"],
    ing["baseline_batched"]["rows_per_sec"],
]
colors = ["#d9534f", "#2b6cb0", "#718096"]

fig, ax = plt.subplots(figsize=(7.2, 4.0), dpi=300)
bars = ax.bar(labels, values, color=colors, width=0.52, edgecolor="#1a202c", linewidth=0.6)
ax.set_ylabel("Ingestion Throughput (rows / sec)", fontweight="bold")
ax.set_title("MySQL 8.0 Ingestion Throughput Across Insertion Modes (N = 174,721)", fontweight="bold", pad=12)
ax.set_ylim(0, max(values) * 1.18)
ax.grid(axis="y", linestyle="--", alpha=0.4)
ax.set_axisbelow(True)

for bar, val in zip(bars, values):
    ax.text(
        bar.get_x() + bar.get_width() / 2,
        bar.get_height() + max(values) * 0.025,
        f"{val:,.1f} rows/s",
        ha="center",
        va="bottom",
        fontweight="bold",
        fontsize=9.5,
    )

plt.tight_layout()
plt.savefig(os.path.join(FIG_DIR, "ingestion_throughput.png"), dpi=300)
plt.close()

# 2. Query Latency Chart (Baseline vs Optimized)
q = data["queries"]
q_keys = [
    "Q1_patient_15min_window",
    "Q2_patient_1hr_aggregation",
    "Q3_ward_anomaly_scan",
    "Q4_latest_patient_vitals",
]
q_labels = [
    "Q1: Patient 15-Min\nWindow",
    "Q2: Patient 1-Hr\nAggregation",
    "Q3: Ward-Wide\nAnomaly Scan",
    "Q4: Latest Ward\nVitals",
]

base_means = [q[k]["baseline"]["mean_ms"] for k in q_keys]
opt_means = [q[k]["optimized"]["mean_ms"] for k in q_keys]
speedups = [q[k]["speedup_x"] for k in q_keys]

x = np.arange(len(q_labels))
width = 0.34

fig, ax = plt.subplots(figsize=(7.6, 4.3), dpi=300)
b1 = ax.bar(x - width / 2, base_means, width, label="Baseline (Unindexed)", color="#e07a5f", edgecolor="#1a202c", linewidth=0.6)
b2 = ax.bar(x + width / 2, opt_means, width, label="Optimized (Composite Index + Partitioned)", color="#2b6cb0", edgecolor="#1a202c", linewidth=0.6)

ax.set_ylabel("Mean Query Latency (ms)", fontweight="bold")
ax.set_title("Clinical Dashboard Query Latency: Baseline vs. Optimized MySQL 8.0", fontweight="bold", pad=12)
ax.set_xticks(x)
ax.set_xticklabels(q_labels)
ax.set_ylim(0, max(base_means + opt_means) * 1.24)
ax.grid(axis="y", linestyle="--", alpha=0.4)
ax.set_axisbelow(True)
ax.legend(frameon=True, loc="upper left")

for bar, val in zip(b1, base_means):
    ax.text(bar.get_x() + bar.get_width() / 2, val + 3, f"{val:.1f}", ha="center", va="bottom", fontsize=8.5)

for bar, val, sp in zip(b2, opt_means, speedups):
    tag = f"{val:.1f}\n({sp}x)"
    color = "#1e4e8c" if sp >= 1.0 else "#b91c1c"
    ax.text(bar.get_x() + bar.get_width() / 2, val + 3, tag, ha="center", va="bottom", fontsize=8.5, fontweight="bold", color=color)

plt.tight_layout()
plt.savefig(os.path.join(FIG_DIR, "query_latency.png"), dpi=300)
plt.close()

print("Charts generated successfully in figures/.")
