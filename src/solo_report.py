"""Create descriptive local pilot/holdout progress report from recorded runs and reviews.

No inference of reference values, no AI scoring, and no claim of independence.
"""
import argparse
import json
from pathlib import Path
from src.workbench import list_runs,list_reviews,RUNS,PROMPT_VERSION,RETRIEVER_VERSION
from src.quality_checks import QUALITY_VERSION

HOLDOUTS=("TA664","TA1026","TA924")
FIELDS=12

def summary(runs,reviews,model,provider="gemini",version=PROMPT_VERSION):
    reviews={r["run_id"]:r for r in reviews}
    out={"provider":provider,"model":model,"prompt_version":version,"quality_check_version":QUALITY_VERSION,"scope":"solo preliminary holdout assessment (not independent validation)",
         "selection_rule":"First recorded successful matching run per appraisal and mode, ordered by creation time; subsequent successful runs not substituted.",
         "limitation":"Missing runs are not documented failure counts. Review judgements are analyst-entered. No factual correctness or independence certified.",
         "methods":{}}
    for mode in ("retrieval","direct"):
        rows=[]
        for aid in HOLDOUTS:
            matches=[r for r in runs if r.get("appraisal_id")==aid and r.get("mode")==mode and r.get("provider")==provider and r.get("model")==model and r.get("prompt_version")==version and r.get("created_at_utc") and (mode!="retrieval" or r.get("retriever_version")==RETRIEVER_VERSION)]
            matches.sort(key=lambda x:(x["created_at_utc"],x["run_id"]))
            if not matches:
                rows.append({"appraisal_id":aid,"status":"not_recorded","planned":FIELDS,"graded":0,"correct":0,"source_graded":0,"source_supported":0})
                continue
            r=matches[0];v=reviews.get(r["run_id"],{})
            rows.append({"appraisal_id":aid,"run_id":r["run_id"],"status":v.get("status","unreviewed"),"planned":FIELDS,"graded":v.get("graded",0),"correct":v.get("correct",0),"source_graded":v.get("source_graded",0),"source_supported":v.get("source_supported",0),"reported":sum(x.get("status")=="reported" for x in r.get("fields",[])),"machine_seconds":r.get("elapsed_seconds"),"pages_sent":len(r.get("source_pages_sent",[])),"source_page_count":r.get("source_page_count"),"other_successful_runs":max(0,len(matches)-1),"quality_flagged_fields":r.get("quality_checks",{}).get("flagged_fields"),"quality_flag_count":r.get("quality_checks",{}).get("flag_count")})
        graded=sum(r["graded"] for r in rows)
        correct=sum(r["correct"] for r in rows)
        reported=sum(r.get("reported",0) for r in rows)
        source_graded=sum(r["source_graded"] for r in rows)
        source_supported=sum(r["source_supported"] for r in rows)
        completed=all(r.get("run_id") and r.get("status")=="complete" and r["graded"]==FIELDS for r in rows)
        out["methods"][mode]={"planned":len(HOLDOUTS)*FIELDS,"graded":graded,"correct":correct,"strict_accuracy":round(correct/(len(HOLDOUTS)*FIELDS),4) if completed else None,
           "reported":reported,"source_graded":source_graded,"source_supported":source_supported,"citation_support_rate":round(source_supported/reported,4) if completed and reported and source_graded==reported else None,"quality_flagged_fields":sum(r.get("quality_flagged_fields") or 0 for r in rows),"quality_flag_count":sum(r.get("quality_flag_count") or 0 for r in rows),"appraisals":rows}
    return out

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model",default="gemini-3.5-flash-lite")
    parser.add_argument("--provider",default="gemini")
    parser.add_argument("--output",type=Path,default=RUNS/"solo_evaluation_summary.json")
    args=parser.parse_args()
    report=summary(list_runs(),list_reviews(),args.model,args.provider)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
    for mode,r in report["methods"].items():
        print(f"{mode}: {r['graded']}/{r['planned']} fields graded; " + (f"strict accuracy {r['correct']}/{r['planned']} ({r['strict_accuracy']:.1%})" if r['strict_accuracy'] is not None else "accuracy not estimable until complete review"))
    print(f"Saved {args.output}")
if __name__=="__main__":main()
