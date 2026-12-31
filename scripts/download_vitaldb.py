import os
import datetime
import pandas as pd
import vitaldb

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
os.makedirs(DATA_DIR, exist_ok=True)

TRACKS = [
    "Solar8000/HR",
    "Solar8000/PLETH_SPO2",
    "Solar8000/ART_SBP",
    "Solar8000/ART_DBP",
    "Solar8000/BT",
]

TARGET_CASES = 25
MAX_ROWS_PER_CASE = 10000  # ~2.7 hours at 1 Hz per patient -> up to ~250k rows total


def main():
    print("Searching VitalDB for cases with HR, SpO2, ART_SBP, ART_DBP, and BT...")
    case_ids = vitaldb.find_cases(TRACKS)
    print(f"Found {len(case_ids)} matching cases. Downloading first {TARGET_CASES}...")

    selected_ids = case_ids[:TARGET_CASES]
    all_frames = []
    base_time = datetime.datetime(2026, 12, 31, 0, 0, 0)

    for idx, cid in enumerate(selected_ids, start=1):
        try:
            vals = vitaldb.load_case(cid, TRACKS, interval=1)
            df = pd.DataFrame(vals, columns=["heart_rate", "spo2", "bp_sys", "bp_dia", "temp_c"])
            df = df.dropna(subset=["heart_rate", "spo2"], how="all").head(MAX_ROWS_PER_CASE)
            if df.empty:
                continue

            # Map each 1-second sample to a realistic timestamp
            df.insert(0, "patient_id", idx)
            df.insert(1, "case_id", int(cid))
            timestamps = [
                (base_time + datetime.timedelta(seconds=int(s))).strftime("%Y-%m-%d %H:%M:%S")
                for s in range(len(df))
            ]
            df.insert(2, "recorded_at", timestamps)

            # Round clinical values cleanly
            for col in ["heart_rate", "spo2", "bp_sys", "bp_dia"]:
                df[col] = df[col].round(1)
            df["temp_c"] = df["temp_c"].round(2)

            all_frames.append(df)
            print(f"  [{idx}/{len(selected_ids)}] Case {cid}: {len(df)} rows")
        except Exception as exc:
            print(f"  [WARN] Skipped case {cid}: {exc}")

    if not all_frames:
        raise RuntimeError("No VitalDB cases could be downloaded.")

    combined = pd.concat(all_frames, ignore_index=True)
    out_path = os.path.join(DATA_DIR, "vitaldb_subset.csv")
    combined.to_csv(out_path, index=False)
    print(f"\nSaved {len(combined):,} rows across {combined['patient_id'].nunique()} patients to {out_path}")


if __name__ == "__main__":
    main()
