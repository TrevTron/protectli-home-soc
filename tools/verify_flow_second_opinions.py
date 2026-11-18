"""Recompute the Blog 2 alert counts and compare attack IDs from the two saved studies."""

import csv
import hashlib
import io
import re
import sys
from collections import Counter
from pathlib import Path

EVIDENCE = Path(__file__).resolve().parents[1] / "flow-study-evidence"
# Byte hashes identify the two reviewed exports. Column values drive the scoring.
RECORDINGS = {
    "Muhstik": ("muhstik.csv", "655db920beea6762541c2f4a3bfd1d9b8e7d5dcd4099157a3aa043e877509f13"),
    "Mirai 35-1": ("mirai35.csv", "e93c0f49ff1a777e60fbf5e04a728ce7846188368fec36d82411db0d2f2d18bb"),
}
COLUMNS = "case_id source_offset source_row_sha256 publisher_label protocol destination_port connection_state parent second after_review".split()
VERDICTS = {"benign", "malicious", "uncertain"}
EXPECTED_COUNTS = {"Muhstik": (64, 57, 52, 121), "Mirai 35-1": (79, 80, 80, 159)}


def load_rows(path, expected_hash):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected_hash:
        raise ValueError(f"{path.name}: file differs from the reviewed export")
    reader = csv.DictReader(io.StringIO(data.decode("utf-8"), newline=""), strict=True)
    if reader.fieldnames != COLUMNS:
        raise ValueError(f"{path.name}: unexpected columns")
    return list(reader)


def score(rows):
    counts = Counter()
    seen_ids = set()
    seen_offsets = set()
    before = {"benign": set(), "malicious": set()}
    after = {"benign": set(), "malicious": set()}
    reviewed = []
    second_opinions = 0
    for row in rows:
        if set(row) != set(COLUMNS) or any(not value for value in row.values()):
            raise ValueError("Incomplete or extra fields")
        key = row["case_id"]
        if not re.fullmatch(r"triage-[0-9a-f]{24}", key) or key in seen_ids:
            raise ValueError(f"Invalid or duplicate case ID: {key}")
        seen_ids.add(key)
        offset = int(row["source_offset"])
        if offset < 0 or offset in seen_offsets or not re.fullmatch(r"[0-9a-f]{64}", row["source_row_sha256"]):
            raise ValueError(f"{key}: invalid or duplicate source location or invalid row hash")
        seen_offsets.add(offset)
        label, parent, second = row["publisher_label"], row["parent"], row["second"]
        if label not in before or parent not in VERDICTS:
            raise ValueError(f"{key}: unknown label or parent verdict")
        counts[label] += 1
        final = parent
        if parent == "malicious":
            before[label].add(key)
            if second not in VERDICTS:
                raise ValueError(f"{key}: expected a delivered second opinion")
            second_opinions += 1
            if second == "benign":
                final = "uncertain"
                reviewed.append(key)
        elif second != "not_requested":
            raise ValueError(f"{key}: unexpected second opinion")
        if row["after_review"] != final:
            raise ValueError(f"{key}: exported decision disagrees with the rule")
        if final == "malicious":
            after[label].add(key)
    if counts != {"benign": 80, "malicious": 80}:
        raise ValueError(f"Expected 80 benign and 80 malicious flows, found {dict(counts)}")
    return before, after, reviewed, second_opinions


def main():
    results = []
    for name, (filename, expected_hash) in RECORDINGS.items():
        rows = load_rows(EVIDENCE / filename, expected_hash)
        scored = score(rows)
        before, after, _, calls = scored
        counts = (len(before["malicious"]), len(before["benign"]), len(after["benign"]), calls)
        if counts != EXPECTED_COUNTS[name] or before["malicious"] != after["malicious"]:
            raise ValueError(f"{name}: recomputed totals or attack IDs disagree with the published comparison")
        results.append((name, scored))
    for name, (before, after, reviewed, calls) in results:
        same_ids = before["malicious"] == after["malicious"]
        print(f"{name} | attack flows flagged {len(before['malicious'])} -> {len(after['malicious'])} / 80"
              f" | false alarms {len(before['benign'])} -> {len(after['benign'])} / 80"
              f" | identical attack IDs: {'yes' if same_ids else 'no'}")
        print(f"  {calls} second opinions, {len(reviewed)} flags moved to review.")
        if reviewed:
            print("  Reviewed IDs: " + ", ".join(reviewed))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, csv.Error) as error:
        sys.exit(f"Verification failed: {error}")
