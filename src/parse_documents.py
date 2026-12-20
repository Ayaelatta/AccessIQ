"""Create local page-level evidence records from the exact acquired PDF bytes."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
from pypdf import PdfReader
from src.acquire_documents import MANIFEST, RAW, ROOT

def parse_appraisal(row, raw_dir):
    path = raw_dir / row["local_filename"]
    if not row.get("sha256"):
        raise ValueError("Acquire and hash document first")
    if hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
        raise ValueError("File hash differs from manifest")
    document = PdfReader(path)
    for i, page in enumerate(document.pages, 1):
        text = (page.extract_text() or "").strip()
        yield {
            "appraisal_id":row["appraisal_id"], "split":row["split"],
            "document_sha256":row["sha256"], "source_url":row["exact_document_url"],
            "page":i, "chunk_id":f"{row['appraisal_id']}:p{i:03d}",
            "text":text, "text_status":"extracted" if text else "empty_needs_review",
        }

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--appraisal", action="append")
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--raw-dir", type=Path, default=RAW)
    parser.add_argument("--out-dir", type=Path, default=ROOT/"data/processed")
    args = parser.parse_args()
    with args.manifest.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    args.out_dir.mkdir(parents=True, exist_ok=True)
    failures = 0
    for row in rows:
        aid = row["appraisal_id"]
        if args.appraisal and aid not in args.appraisal:
            continue
        try:
            records = list(parse_appraisal(row, args.raw_dir))
            output = args.out_dir/f"{aid}_pages.jsonl"
            output.write_text("".join(json.dumps(r, ensure_ascii=False)+"\n" for r in records),encoding="utf-8")
            print(f"{aid}: {len(records)} page records, {sum(not r['text'] for r in records)} empty.")
        except Exception as error:
            failures += 1
            print(f"{aid}: SKIPPED — {error}")
    return int(bool(failures))

if __name__ == "__main__":
    raise SystemExit(main())
