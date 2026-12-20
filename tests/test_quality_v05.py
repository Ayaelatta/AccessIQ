"""Regression checks for v0.5. Synthetic transport; not model accuracy."""
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from src import workbench as w

PAGES=[
 {"page":1,"text":"Contents\nTrial ........ 2"},
 {"page":2,"text":"The health economic model included cardiovascular transitions."},
 {"page":3,"text":"and additional health conditions."},
 {"page":4,"text":"Recommendations\nDecision conditions and comparator."}
]
class QualityTests(unittest.TestCase):
    def test_continuation_included_navigation_excluded(self):
        with patch.object(w,"field_candidates",return_value=[PAGES[1]]):
            self.assertEqual([x["page"] for x in w.select_evidence_pages(PAGES,[{"field_id":"F05"}])],[2,3])

    def test_garbled_currency_rejected(self):
        obj={"fields":[{"field_id":"F07","status":"reported","value":"\u0093600 per QALY","evidence_note":"example","source_pages":[1]}]}
        with self.assertRaisesRegex(ValueError,"control"):
            w.validate_model_fields(obj,{1},["F07"])

    def test_gemini_transport_provenance_and_saved_reviews(self):
        fields=[{"field_id":f["field_id"],"status":"not_reported","value":"","evidence_note":"Synthetic test only","source_pages":[]} for f in w.codebook()]
        response={"choices":[{"finish_reason":"stop","message":{"content":json.dumps({"fields":fields})}}],"usage":{}}
        def fake(req,timeout):
            self.assertEqual(req.full_url,"https://generativelanguage.googleapis.com/v1beta/openai/chat/completions")
            self.assertEqual(req.get_header("Authorization"),"Bearer synthetic-gemini")
            body=json.loads(req.data)
            self.assertEqual(body["response_format"]["type"],"json_schema")
            self.assertIn("Never assume lifetime",body["messages"][0]["content"])
            return io.BytesIO(json.dumps(response).encode())
        source=[{"page":1,"text":"Synthetic health economic evidence","source_url":"https://example.test","document_sha256":"synthetic"}]
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,{"ACCESSIQ_PROVIDER":"gemini","GEMINI_API_KEY":"synthetic-gemini","OPENAI_API_KEY":"different","ACCESSIQ_MODEL":"gemini-3.5-flash-lite"},clear=True), patch.object(w,"RUNS",Path(d)),patch.object(w,"pages_for",return_value=source),patch.object(w,"urlopen",side_effect=fake):
            run=w.extract("TA875","direct",True)
            self.assertEqual(run["prompt_version"],w.PROMPT_VERSION)
            self.assertEqual(run["source_page_count"],1)
            self.assertEqual(run["provider"],"gemini")
            self.assertEqual(len(w.list_runs()),1)
            review=w.grade_run(run["run_id"],[{"field_id":f["field_id"],"correct":"correct","source_supported":"not_applicable","note":"Synthetic test"} for f in fields])
            self.assertEqual(review["review_type"],"solo_analyst_preliminary")
            self.assertEqual(w.list_reviews()[0]["run_id"],run["run_id"])
            self.assertEqual(review["correct"],12)
            self.assertEqual(review["source_graded"],0)

    def test_no_cross_provider_key_fallback(self):
        with patch.dict(os.environ,{"ACCESSIQ_PROVIDER":"gemini","OPENAI_API_KEY":"synthetic-openai","ACCESSIQ_MODEL":"gemini-3.5-flash-lite"},clear=True):
            self.assertEqual(w.api_configuration()[1],"")
            self.assertFalse(w.state()["api_configured"])
            with self.assertRaisesRegex(ValueError,"GEMINI_API_KEY"):
                w.extract("TA875","direct",True)

    def test_actual_development_continuations(self):
        pages=w.pages_for("TA875")
        if not pages:self.skipTest("Development PDF not imported")
        original={p["page"] for f in w.codebook() for p in w.rank_pages(pages,w.QUERIES[f["field_id"]],3)}
        revised={p["page"] for p in w.select_evidence_pages(pages,w.codebook())}
        self.assertTrue(original.issubset(revised))
        self.assertTrue({13,22,26,27}.issubset(revised))
        self.assertNotIn(3,revised)
        self.assertLess(len(revised),len(pages))

if __name__=="__main__":unittest.main()
