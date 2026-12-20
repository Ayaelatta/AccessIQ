"""Quality flags are deterministic triage rather than factual validation."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from src.quality_checks import assess_run,note_pages,explicit_horizons,QUALITY_VERSION
from src import workbench as w

def field(fid,val,refs,note="",status="reported"):
    return dict(field_id=fid,status=status,value=val,source_pages=refs,evidence_note=note)
def run(fields):
    return dict(run_id="test",appraisal_id="TA875",document_sha256="testhash",source_page_count=2,source_pages_sent=[1,2],fields=fields)
def pages(first,second=""):
    return [{"page":1,"text":first,"document_sha256":"testhash"},{"page":2,"text":second,"document_sha256":"testhash"}]
def codes(q):
    return {x["code"] for x in q["findings"]}
class QualityV06Tests(unittest.TestCase):
    def test_note_page_numbers_and_ranges(self):
        self.assertEqual(note_pages("Pages 13, 14, 16, and 22; pp. 6–8; p.35. Section 3.2; GBP 12,000"),{13,14,16,22,6,7,8,35})
    def test_nonexistent_and_note_mismatch(self):
        q=assess_run(run([field("F03","Comparator",[1],"pages 2, 35")]),pages("description"))
        self.assertTrue({"invalid_page","note_ref_mismatch"}<=codes(q))
    def test_page_outside_model_context(self):
        r=run([field("F02","Population",[1],"page 2")]);r["source_pages_sent"]=[1]
        self.assertIn("page_not_sent",codes(assess_run(r,pages("text","other"))))
    def test_horizon_treatment_is_not_horizon(self):
        r=run([field("F06","Lifetime model horizon",[1])])
        p=pages("The model only allowed up to 3 years treatment. Lifetime use may be cost effective. No retreatment throughout the full time horizon of the model.")
        self.assertIn("horizon_unanchored",codes(assess_run(r,p)))
    def test_horizon_explicit_match_and_mismatch(self):
        p=pages("The economic time horizon was 30 years.")
        self.assertNotIn("horizon_unanchored",codes(assess_run(run([field("F06","30-year time horizon",[1])]),p)))
        self.assertIn("horizon_mismatch",codes(assess_run(run([field("F06","Lifetime horizon",[1])]),p)))
        self.assertNotIn("horizon_mismatch",codes(assess_run(run([field("F06","30-year time horizon",[1])]),p)))
    def test_icer_currency_amount_and_context(self):
        r=run([field("F07","GBP 100 per QALY gained",[1])]);q=assess_run(r,pages("ERG base case was £200 per QALY gained."))
        self.assertTrue({"icer_amount_not_located","icer_comparator","icer_population","icer_committee_context"}<=codes(q))
        r=run([field("F07","ERG base case GBP 200 per QALY gained compared with placebo in adult population; committee preferred estimate not reported",[1])])
        self.assertFalse(codes(assess_run(r,pages("ERG base case was £200 per QALY gained."))))
    def test_currency_mismatch(self):
        r=run([field("F07","USD 200 per QALY gained versus placebo in adult population, ERG base case; committee preferred estimate unavailable",[1])])
        self.assertIn("icer_amount_not_located",codes(assess_run(r,pages("ERG base case was £200 per QALY gained."))))
    def test_modal_and_commercial_condition(self):
        r=run([field("F11","Treatment should be stopped",[1])])
        q=assess_run(r,pages("Consider stopping. The company must provide treatment according to the commercial arrangement."))
        self.assertTrue({"modal_strength","commercial_condition"}<=codes(q))
    def test_specific_arrangement_label(self):
        r=run([field("F12","Patient Access Scheme discount",[1])])
        self.assertIn("arrangement_type",codes(assess_run(r,pages("A commercial arrangement provides a discount."))))
    def test_source_unavailable_is_explicit(self):
        r=run([field("F06","Lifetime horizon",[1])]);q=assess_run(r,None)
        self.assertEqual(q["status"],"source_unavailable")
        self.assertIn("source_unavailable",codes(q))
    def test_no_mutation(self):
        r=run([field("F06","Lifetime horizon",[1])]);raw=copy.deepcopy(r)
        assess_run(r,pages("Treatment duration 2 years."))
        self.assertEqual(r,raw)
    def test_legacy_runs_rechecked_without_rewriting(self):
        r=run([field("F06","Lifetime horizon",[1])])
        with tempfile.TemporaryDirectory() as d,patch.object(w,"RUNS",Path(d)), patch.object(w,"pages_for",return_value=pages("Treatment duration 2 years.")):
            target=Path(d)/"run_test.json"
            raw=json.dumps(r).encode();target.write_bytes(raw)
            checked=w.list_runs()[0]
            self.assertEqual(checked["quality_checks"]["version"],QUALITY_VERSION)
            self.assertIn("horizon_unanchored",codes(checked["quality_checks"]))
            self.assertEqual(target.read_bytes(),raw)
            with patch.object(w,"pages_for",return_value=[{"page":1,"text":"30-year horizon","document_sha256":"different"}]):
                self.assertEqual(w.list_runs()[0]["quality_checks"]["status"],"source_unavailable")
if __name__=="__main__":unittest.main()
