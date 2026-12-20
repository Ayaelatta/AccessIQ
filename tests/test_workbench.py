import json
import unittest
from unittest.mock import patch
from src.workbench import is_navigation_page,rank_pages,validate_model_fields,extract,codebook,retrieval_candidates

PAGES=[{"appraisal_id":"TA875","page":1,"text":"Synthetic cover. Semaglutide. TA875.","source_url":"https://www.nice.org.uk/example","document_sha256":"synthetic"},
       {"appraisal_id":"TA875","page":2,"text":"Synthetic economy. ICER QALY incremental cost effectiveness comparator.","source_url":"https://www.nice.org.uk/example","document_sha256":"synthetic"}]
class WorkbenchTests(unittest.TestCase):
    def test_retrieval(self):
        self.assertEqual(rank_pages(PAGES,"ICER QALY")[0]["page"],2)
        self.assertEqual(rank_pages(PAGES,"unrelatedtoken"),[])
    def test_excludes_contents_and_disclaimer(self):
        pages=[
            {"page":3,"text":"Contents\nEconomic uncertainties ............. 23\nICER .......... 24"},
            {"page":4,"text":"Economic evaluation ........ 5\nCosts ........ 6\nModel ........ 7\nPage 4"},
            {"page":2,"text":"Your responsibility\nEconomic uncertainty ICER"},
            {"page":23,"text":"The uncertainty in the economic model concerns cost-effectiveness."}
        ]
        self.assertTrue(is_navigation_page(pages[0]))
        self.assertTrue(is_navigation_page(pages[1]))
        self.assertTrue(is_navigation_page(pages[2]))
        self.assertEqual([p["page"] for p in rank_pages(pages,"economic uncertainties")],[23])
    def test_word_variants(self):
        self.assertEqual(rank_pages([{"page":6,"text":"The uncertainty concerns cost-effectiveness."}],"uncertainties cost effectiveness")[0]["page"],6)
    def test_bad_citation(self):
        fields=[{"field_id":"F01","status":"reported","value":"Example","evidence_note":"Example","source_pages":[999]}]
        with self.assertRaises(ValueError):validate_model_fields({"fields":fields},{1},{"F01"})
    def test_duplicate_fields(self):
        fields=[{"field_id":"F01","status":"reported","value":"Example","evidence_note":"Example","source_pages":[1]}]*2
        with self.assertRaises(ValueError):validate_model_fields({"fields":fields},{1},{"F01","F02"})
    def test_consent(self):
        with self.assertRaises(ValueError):extract("TA875","direct",False,call=lambda x: {})
    def test_mock_llm(self):
        # This tests formatting and source IDs, NOT real model performance.
        def mock(request):
            response={"fields":[{"field_id":f["field_id"],"status":"not_reported","value":"","evidence_note":"Synthetic mock response only","source_pages":[]} for f in codebook()]}
            return {"choices":[{"finish_reason":"stop","message":{"content":json.dumps(response)}}],"usage":{}}
        with patch("src.workbench.pages_for",return_value=PAGES):
            result=extract("TA875","direct",True,call=mock)
            self.assertEqual(len(result["fields"]),12)
            self.assertEqual(result["source_pages_sent"],[1,2])
            self.assertEqual(result["status"],"unreviewed")
            self.assertEqual(result["document_sha256"],"synthetic")
    def test_retrieval_candidates(self):
        with patch("src.workbench.pages_for",return_value=PAGES):
            results=retrieval_candidates("TA875")
            self.assertEqual(len(results),12)
            icer=next(r for r in results if r["field_id"]=="F07")
            self.assertEqual(icer["candidates"][0]["page"],2)
if __name__=="__main__":unittest.main()
