import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from reportlab.pdfgen import canvas
from src.acquire_documents import checked_pdf, record
from src.parse_documents import parse_appraisal

def fixture(text="Synthetic test fixture: Semaglutide (TA875)"):
    buf=io.BytesIO()
    c=canvas.Canvas(buf)
    c.drawString(40,760,text)
    c.showPage()
    c.drawString(40,760,"Synthetic second page")
    c.save()
    return buf.getvalue()

def entry():
    return {"appraisal_id":"TA875","medicine":"Semaglutide","split":"development",
            "exact_document_url":"https://www.nice.org.uk/example","version_check":"pending_manual_verification"}

class DocumentTests(unittest.TestCase):
    def test_bad_html_rejected(self):
        with self.assertRaises(ValueError):
            checked_pdf(b"<html>not a PDF</html>","TA875","Semaglutide")
    def test_wrong_document_rejected(self):
        with self.assertRaises(ValueError):
            checked_pdf(fixture("Different document: TA999"),"TA875","Semaglutide")
    def test_import_hash_and_page_provenance(self):
        with tempfile.TemporaryDirectory() as d:
            raw=Path(d); row=entry(); payload=fixture()
            record(row,payload,raw,"imported","2026-12-16")
            self.assertEqual(row["sha256"],hashlib.sha256(payload).hexdigest())
            self.assertEqual(row["retrieval_date"],"2026-12-16")
            self.assertEqual(row["page_count"],"2")
            pages=list(parse_appraisal(row,raw))
            self.assertEqual([p["page"] for p in pages],[1,2])
            self.assertIn("Synthetic second page",pages[1]["text"])
            self.assertEqual(pages[0]["document_sha256"],row["sha256"])
    def test_no_silent_replacement(self):
        with tempfile.TemporaryDirectory() as d:
            row=entry()
            record(row,fixture(),Path(d),"imported")
            with self.assertRaises(ValueError):
                record(row,fixture("Semaglutide TA875 new version"),Path(d),"imported")
    def test_parse_rejects_modified_file(self):
        with tempfile.TemporaryDirectory() as d:
            row=entry(); raw=Path(d)
            record(row,fixture(),raw,"imported")
            (raw/"TA875.pdf").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                list(parse_appraisal(row,raw))

if __name__=="__main__":
    unittest.main()
