"""Synthetic tests for post-pilot section coverage and review flags."""
import unittest
from src import workbench as w
from src.quality_checks import assess_run
def page(n,text):return {"page":n,"text":text}
class QualityV07Tests(unittest.TestCase):
    def test_section_coverage(self):
        pages=[page(1,"Contents\n1 Recommendations .... 2\n2 Information about drug .... 4"),page(2,"1 Recommendations\neligibility"),page(3,"continued access conditions"),page(4,"2 Information about drug\nprice"),page(5,"3 Committee discussion\nanalysis"),page(6,"4 Implementation\nfunding"),page(7,"interim funding arrangements"),page(8,"5 Appraisal committee members\nlist")]
        self.assertEqual([p["page"] for p in w.coverage_pages(pages,"F11")],[2,3,6,7])
        self.assertEqual([p["page"] for p in w.coverage_pages(pages,"F12")],[4])
    def test_funding_flags_use_entire_snapshot(self):
        pages=[page(1,"1 Recommendations\nEligibility is restricted."),page(2,"4 Implementation\nFunding variation applies. Funding begins within 6 months. A commercial arrangement is required.")]
        run={"source_pages_sent":[1,2],"fields":[{"field_id":"F11","status":"reported","value":"Restricted eligibility","evidence_note":"","source_pages":[1]}]}
        codes={x["code"] for x in assess_run(run,pages)["findings"]}
        self.assertTrue({"implementation_phase","implementation_timing","commercial_condition"}<=codes)
    def test_qualitative_icer_flag(self):
        run={"source_pages_sent":[1],"fields":[{"field_id":"F07","status":"reported","value":"Cost effective compared with comparator in population; committee conclusion","evidence_note":"","source_pages":[1]}]}
        self.assertIn("icer_no_reported_estimate",{x["code"] for x in assess_run(run,[page(1,"Cost effective")])["findings"]})
    def test_all_scenario_scope(self):
        run={"source_pages_sent":[1],"fields":[{"field_id":"F07","status":"reported","value":"All scenario ICERs are GBP 20,000 per QALY","evidence_note":"","source_pages":[1]}]}
        self.assertIn("icer_scenario_scope",{x["code"] for x in assess_run(run,[page(1,"£20,000 per QALY; only scenario under that level was an exception.")])["findings"]})
