"""Validate the starter human reference CSV; does not determine factual accuracy."""
import argparse
import csv
from pathlib import Path

IDS = {f"F{i:02}" for i in range(1, 13)}
SPLITS = {"TA875": "development", "TA664": "holdout", "TA1026": "holdout", "TA924": "holdout"}
STATUSES = {"pending", "reported", "not_reported", "redacted", "ambiguous", "not_applicable"}
FLAGS = {"unreviewed", "reviewed", "adjudicated"}
REQUIRED = {"appraisal_id", "split", "reviewer_id", "field_id", "field_name", "status", "value", "source_locator", "evidence_note", "review_flag"}

def validate(path: Path, require_complete: bool = False):
    errors = []
    pending = 0
    keys = set()
    with Path(path).open(encoding="utf-8-sig", newline="") as src:
        reader = csv.DictReader(src)
        if not REQUIRED.issubset(reader.fieldnames or []):
            return ["Missing required columns"], 0, 0
        for line, raw in enumerate(reader, 2):
            row = {k: (raw.get(k) or "").strip() for k in REQUIRED}
            aid, fid, status = row["appraisal_id"], row["field_id"], row["status"]
            key = (aid, fid)
            if key in keys:
                errors.append(f"Line {line}: duplicate appraisal-field {key}")
            keys.add(key)
            if SPLITS.get(aid) != row["split"] or aid not in SPLITS or fid not in IDS:
                errors.append(f"Line {line}: invalid appraisal, split or field")
            if status not in STATUSES or row["review_flag"] not in FLAGS:
                errors.append(f"Line {line}: invalid status or review flag")
            if status == "pending":
                pending += 1
                if row["review_flag"] != "unreviewed":
                    errors.append(f"Line {line}: pending row must be unreviewed")
            else:
                if not row["reviewer_id"] or row["review_flag"] == "unreviewed":
                    errors.append(f"Line {line}: completed row needs reviewer ID and review flag")
                if not row["evidence_note"]:
                    errors.append(f"Line {line}: completed row needs evidence note")
                if status == "reported" and not (row["value"] and row["source_locator"]):
                    errors.append(f"Line {line}: reported field requires value and source locator")
                if status == "not_reported" and row["value"]:
                    errors.append(f"Line {line}: not_reported field cannot have an extracted value")
    expected = {(a, f) for a in SPLITS for f in IDS}
    if keys != expected:
        errors.append(f"Unexpected or missing appraisal-field slots: {sorted(keys ^ expected)}")
    if require_complete and pending:
        errors.append(f"{pending} field slots remain pending")
    return errors, pending, len(keys)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_file", type=Path)
    parser.add_argument("--complete", action="store_true")
    args = parser.parse_args()
    errors, pending, count = validate(args.csv_file, args.complete)
    print(f"{count} appraisal-field slots; {pending} pending.")
    for error in errors:
        print("ERROR:", error)
    print("Schema and coverage valid." if not errors else "Validation failed.")
    return int(bool(errors))

if __name__ == "__main__":
    raise SystemExit(main())
