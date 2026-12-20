"""Acquire public NICE guidance and track provenance. Never overwrite different bytes."""
import argparse
import csv
import hashlib
import io
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "data/document_manifest/appraisals.csv"
RAW = ROOT / "data/raw"
MAX_BYTES = 30_000_000

def checked_pdf(payload, appraisal_id, medicine):
    if not payload.startswith(b"%PDF-"):
        raise ValueError("Not a PDF")
    reader = PdfReader(io.BytesIO(payload))
    if reader.is_encrypted or not reader.pages:
        raise ValueError("Encrypted or empty PDF")
    cover = " ".join(page.extract_text() or "" for page in reader.pages[:3])
    cover_joined = re.sub(r"\s+", "", cover).casefold()
    if appraisal_id.casefold() not in cover_joined or medicine.casefold() not in cover.casefold():
        raise ValueError("Expected appraisal ID and medicine not found in first three pages; manually inspect document")
    return len(reader.pages)

def write_manifest(path, fields, rows):
    temp = path.with_suffix(".tmp")
    with temp.open("w", newline="", encoding="utf-8") as target:
        writer = csv.DictWriter(target, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    temp.replace(path)

def download(url):
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != "www.nice.org.uk":
        raise ValueError("Only official HTTPS NICE document URLs are permitted")
    req = Request(url, headers={"User-Agent":"AccessIQ research document acquisition (public guidance)"})
    with urlopen(req, timeout=20) as response:
        if urlparse(response.geturl()).hostname != "www.nice.org.uk":
            raise ValueError("Unexpected download destination")
        content = response.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise ValueError("Document exceeded size limit")
    return content

def record(row, payload, raw_dir, method, retrieved_on=None):
    if len(payload) > MAX_BYTES:
        raise ValueError("Document exceeded size limit")
    page_count = checked_pdf(payload, row["appraisal_id"], row["medicine"])
    checksum = hashlib.sha256(payload).hexdigest()
    destination = raw_dir / (row["appraisal_id"]+".pdf")
    if row.get("sha256") and row["sha256"] != checksum:
        raise ValueError("Different bytes from recorded snapshot; create a separately versioned manifest before replacing")
    if destination.exists() and hashlib.sha256(destination.read_bytes()).hexdigest() != checksum:
        raise ValueError("Different bytes already exist; do not silently overwrite")
    if not destination.exists():
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("xb") as target:
            target.write(payload)
    row.update(
        local_filename=destination.name, sha256=checksum, page_count=str(page_count),
        identity_check="appraisal_id_and_medicine_detected_on_cover",
        version_check=row.get("version_check") or "pending_manual_verification",
        acquisition_status=method,
        acquisition_note="Byte snapshot stored; verify title, version/update date and final-guidance status against official landing page.",
    )
    if method == "downloaded":
        row["retrieval_date"] = retrieved_on or date.today().isoformat()
    else:
        row["import_date"] = date.today().isoformat()
        if retrieved_on:
            row["retrieval_date"] = retrieved_on

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--download", action="store_true", help="Download registered URLs directly from NICE.")
    modes.add_argument("--import-dir", type=Path, help="Folder containing PDFs named TA875.pdf etc.")
    modes.add_argument("--list", action="store_true", help="Print official document URLs and current status.")
    parser.add_argument("--appraisal", action="append", help="Restrict to one or more appraisal IDs.")
    parser.add_argument("--retrieved-on", type=date.fromisoformat, help="Optional actual original retrieval date for imported files (YYYY-MM-DD).")
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--raw-dir", type=Path, default=RAW)
    args = parser.parse_args()
    with args.manifest.open(newline="", encoding="utf-8") as source:
        reader = csv.DictReader(source)
        fields, rows = reader.fieldnames, list(reader)
    known = {row["appraisal_id"] for row in rows}
    if set(args.appraisal or []) - known:
        parser.error("Unknown appraisal ID")
    failures = 0
    for row in rows:
        aid = row["appraisal_id"]
        if args.appraisal and aid not in args.appraisal:
            continue
        if args.list:
            print(aid, row["acquisition_status"], row["exact_document_url"])
            continue
        try:
            if args.download:
                payload = download(row["exact_document_url"])
                method = "downloaded"
            else:
                payload = (args.import_dir / f"{aid}.pdf").read_bytes()
                method = "imported"
            record(row, payload, args.raw_dir, method, args.retrieved_on.isoformat() if args.retrieved_on else None)
            write_manifest(args.manifest, fields, rows)
            print(f"{aid}: {method}; {row['page_count']} pages; SHA-256 {row['sha256']}")
        except Exception as error:
            failures += 1
            print(f"{aid}: NOT acquired — {error}")
    return int(bool(failures))

if __name__ == "__main__":
    raise SystemExit(main())
