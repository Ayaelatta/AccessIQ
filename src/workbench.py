"""AccessIQ evidence workbench: local retrieval, source-grounded extraction, reviewer scoring."""
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
import os
import re
import time
import uuid
from collections import Counter
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from src.acquire_documents import ROOT, MANIFEST, RAW, record, write_manifest
from src.parse_documents import parse_appraisal
from src.quality_checks import assess_run, QUALITY_VERSION

CODEBOOK = ROOT / "docs/extraction_codebook.csv"
PROCESSED = ROOT / "data/processed"
RUNS = ROOT / "results"
STATUSES = {"reported","not_reported","redacted","ambiguous","not_applicable"}
QUERIES = {
"F01":"medicine indication technology marketing authorisation",
"F02":"population subgroup eligibility target population",
"F03":"comparators relevant comparator treatment pathway",
"F04":"clinical evidence trial efficacy effectiveness endpoint uncertainty",
"F05":"economic model structure model type Markov simulation",
"F06":"time horizon model lifetime years horizon",
"F07":"ICER QALY incremental cost effectiveness base case comparator estimates",
"F08":"clinical uncertainty evidence generalisability indirect comparison trial",
"F09":"economic uncertainty model assumptions extrapolation utility sensitivity scenario",
"F10":"recommendation recommended committee conclusion not recommended",
"F11":"recommendations eligibility restrictions service stopping treatment conditions",
"F12":"commercial arrangement discount patient access scheme confidential price"}
RETRIEVER_VERSION="bm25-section-coverage-r4"
PROMPT_VERSION="hta-extraction-0.7-postpilot"
# Secondary search phrases derived from the codebook and TA875 development audit only,
# not from results or reference answers for the three holdout appraisals.
SECONDARY_QUERIES={
"F01":"marketing authorisation licensed indication adults formulation scope",
"F02":"company original target population committee concluded appraisal scope subgroup",
"F03":"committee appropriate comparator not relevant rejected treatment pathway",
"F04":"randomised trial endpoint outcomes subgroup treatment difference clinical effectiveness glycaemia",
"F05":"economic model health states transitions risk equations structure",
"F06":"time horizon years lifetime cycle length model duration treatment scenario",
"F07":"most plausible preferred committee cost effectiveness ICER confidential range base case scenario",
"F08":"generalisability representativeness trial population excluded subgroup direct evidence missing uncertainty",
"F09":"model assumptions uncertainty scenario analysis increased decreased ICER long term outcomes uncounted benefits",
"F10":"recommendations recommended as an option only if not recommended managed access",
"F11":"recommendations only if consider stopping eligibility implementation service commercial arrangement existing treatment",
"F12":"commercial arrangement confidential discount list price access scheme"}

TOKEN_ALIASES={"uncertainties":"uncertainty","icers":"icer","qalys":"qaly","comparators":"comparator","assumptions":"assumption","scenarios":"scenario","costs":"cost","models":"model","recommendations":"recommendation"}
STOP={"main","identified","the","and","a","of","to","for","is","in","on","or","by","with","was","what","are","how","this","at","be","an","that","were","from","did","does","which"}

def load_manifest(path=MANIFEST):
    with Path(path).open(newline="",encoding="utf-8") as f:
        r=csv.DictReader(f); return r.fieldnames,list(r)

def codebook():
    with CODEBOOK.open(newline="",encoding="utf-8") as f:
        return list(csv.DictReader(f))

def tokenize(text):
    # Normalize common HEOR variants and hyphen-separated terms without aggressive stemming.
    return [TOKEN_ALIASES.get(w,w) for w in re.findall(r"[a-z][a-z0-9]+",text.lower()) if w not in STOP]

def is_navigation_page(page):
    """Exclude contents pages, their continuations and generic legal front matter from evidence retrieval."""
    lines=[line.strip() for line in page.get("text","").splitlines() if line.strip()]
    if not lines:return True
    first=lines[0].casefold()
    if first in {"contents","table of contents","your responsibility"}:
        return True
    # NICE may continue a contents page on the next sheet without its heading.
    if int(page.get("page",999))<=10:
        leaders=sum(bool(re.search(r"\.{5,}\s*\d+\s*$",line)) for line in lines[:4])
        if leaders>=2:return True
    return False

def rank_pages(pages, query, limit=5):
    """Deterministic lexical BM25-like ranking; navigation boilerplate excluded."""
    pages=[page for page in pages if not is_navigation_page(page)]
    q=list(dict.fromkeys(tokenize(query)))
    tokens=[Counter(tokenize(p.get("text",""))) for p in pages]
    n=len(pages)
    if not n or not q:return []
    avg=max(1,sum(sum(c.values()) for c in tokens)/n)
    df={w:sum(w in c for c in tokens) for w in q}
    ranked=[]
    for p,c in zip(pages,tokens):
        l=sum(c.values())
        score=sum(math.log(1+(n-df[w]+.5)/(df[w]+.5))*c[w]*2.2/(c[w]+1.2*(.25+.75*l/avg)) for w in q if c[w])
        if score>0:ranked.append((score,p))
    return [{**p,"score":round(s,3)} for s,p in sorted(ranked,key=lambda x:-x[0])[:limit]]

def section_pages(pages, names):
    """Select full major sections by headings rather than a fixed page count.
    Recognize numbered NICE headings; ignore navigation pages.
    """
    matches=[]
    active=False
    for p in pages:
        if is_navigation_page(p): continue
        text=p.get("text","")
        headings=re.findall(r"^\s*\d+\s+(Recommendations|Information about [^\n.]+|Committee discussion|Implementation|(?:Appraisal|Evaluation) committee members[^\n.]*|Sources of evidence[^\n.]*|Evidence[^\n.]*|Update information)\s*$",text,re.M|re.I)
        if headings:
            active=any(any(n in h.lower() for n in names) for h in headings)
        elif re.search(r"^\s*(?:Update information|Appraisal committee members|Sources of evidence)\s*$",text,re.I|re.M):
            active=False
        if active: matches.append(p)
    return matches

def coverage_pages(pages, field_id):
    selected={}
    sections={"F10":("recommendations",),"F11":("recommendations","implementation"),"F12":("information about",)}
    if field_id in sections:
        for p in section_pages(pages,sections[field_id]):
            selected[p["page"]]=p
    if field_id=="F07":
        for query in ("committee cost effectiveness ICER most plausible acceptable scenario subgroup comparator",
                      "ICER confidential commercially sensitive not reported cost effectiveness dominance comparator"):
            for p in rank_pages(pages,query,4): selected[p["page"]]=p
    return list(selected.values())

def field_candidates(pages, field_id):
    """Three primary hits and two complementary hits, ordered by first retrieval."""
    matches={}
    for query,n in ((QUERIES[field_id],3),(SECONDARY_QUERIES[field_id],2)):
        for p in rank_pages(pages,query,n):
            matches.setdefault(p["page"],p)
    for p in coverage_pages(pages,field_id):
        matches.setdefault(p["page"],{**p,"score":0.0,"coverage":"section_or_economic_context"})
    return list(matches.values())

def begins_continuation(page):
    lines=[x.strip() for x in page.get("text","").splitlines() if x.strip()]
    if not lines:return False
    # A lower-case start, bullet, or continuation punctuation often follows a page break.
    return bool(re.match(r"^[a-z•–—,;:)－]",lines[0]))

def select_evidence_pages(pages, fields):
    """High-recall page selection; attach split paragraphs on neighbouring pages."""
    eligible={p["page"]:p for p in pages if not is_navigation_page(p)}
    seed={p["page"] for f in fields for p in field_candidates(pages,f["field_id"])}
    selected=set(seed)
    for n in sorted(seed):
        prev,next_page=eligible.get(n-1),eligible.get(n+1)
        if prev and begins_continuation(eligible[n]): selected.add(n-1)
        if next_page and begins_continuation(next_page): selected.add(n+1)
    return [eligible[n] for n in sorted(selected)]

def acquire_uploaded(aid,payload):
    fields,rows=load_manifest()
    row=next((r for r in rows if r["appraisal_id"]==aid),None)
    if row is None:raise ValueError("Unknown appraisal ID")
    record(row,payload,RAW,"imported")
    write_manifest(MANIFEST,fields,rows)
    pages=list(parse_appraisal(row,RAW))
    PROCESSED.mkdir(parents=True,exist_ok=True)
    file=PROCESSED/f"{aid}_pages.jsonl"
    file.write_text("".join(json.dumps(p,ensure_ascii=False)+"\n" for p in pages),encoding="utf-8")
    return {"appraisal_id":aid,"pages":len(pages),"empty_pages":sum(not p["text"] for p in pages),"sha256":row["sha256"]}

def source_pdf(aid, expected_hash=None):
    """Return the exact local PDF snapshot; reject mismatched run versions."""
    _,rows=load_manifest()
    row=next((r for r in rows if r["appraisal_id"]==aid),None)
    if row is None or not row.get("sha256"):
        raise ValueError("No acquired source for this appraisal")
    if expected_hash and expected_hash!=row["sha256"]:
        raise ValueError("Citation refers to a different document snapshot")
    path=RAW/(aid+".pdf")
    if not path.is_file():raise ValueError("Source PDF is missing")
    payload=path.read_bytes()
    if hashlib.sha256(payload).hexdigest()!=row["sha256"]:
        raise ValueError("Source PDF does not match the registered hash")
    return payload

def pages_for(aid):
    _,rows=load_manifest()
    row=next((r for r in rows if r["appraisal_id"]==aid),None)
    if not row:raise ValueError("Unknown appraisal ID")
    if not row["sha256"]:return []
    raw=RAW/row["local_filename"]
    path=PROCESSED/f"{aid}_pages.jsonl"
    if not raw.is_file() or hashlib.sha256(raw.read_bytes()).hexdigest()!=row["sha256"]:
        raise ValueError("Source bytes missing or changed; re-import the exact document.")
    if not path.is_file():return list(parse_appraisal(row,RAW))
    result=[json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not all(p["document_sha256"]==row["sha256"] for p in result):
        raise ValueError("Processed document version mismatch")
    return result

def api_configuration():
    """Select a fixed provider endpoint and its own credential; never reuse another provider's key."""
    provider=os.environ.get("ACCESSIQ_PROVIDER","openai").strip().lower()
    providers={
        "openai":("OPENAI_API_KEY","https://api.openai.com/v1/chat/completions"),
        "gemini":("GEMINI_API_KEY","https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"),
    }
    if provider not in providers:
        raise ValueError("ACCESSIQ_PROVIDER must be openai or gemini.")
    key_name,endpoint=providers[provider]
    return provider,os.environ.get(key_name,"").strip(),os.environ.get("ACCESSIQ_MODEL","").strip(),endpoint,key_name

def state():
    _,rows=load_manifest()
    for r in rows:
        r["has_pdf"]=bool(r["sha256"] and (RAW/r["local_filename"]).is_file())
    provider,key,model,_,_=api_configuration()
    return {"appraisals":rows,"codebook":codebook(),"api_configured":bool(key and model),"model":model,"provider":provider,"quality_version":QUALITY_VERSION,"application_version":"0.7"}

def run_search(aid,query,limit=5):
    pages=pages_for(aid)
    if not pages: raise ValueError("Import this appraisal's final guidance PDF first.")
    return rank_pages(pages,query,min(10,max(1,int(limit))))

def retrieval_candidates(aid):
    pages=pages_for(aid)
    if not pages:raise ValueError("Import the PDF first.")
    return [{"field_id":f["field_id"],"field_name":f["field_name"],
             "candidates":field_candidates(pages,f["field_id"])}
            for f in codebook()]

def compare_sources(field_id):
    if field_id not in QUERIES:
        raise ValueError("Unknown extraction field")
    _,rows=load_manifest()
    results=[]
    for r in rows:
        pages=pages_for(r["appraisal_id"])
        hits=rank_pages(pages,QUERIES[field_id],2) if pages else []
        results.append({"appraisal_id":r["appraisal_id"],"medicine":r["medicine"],"indication":r["indication"],
                        "has_pdf":bool(pages),"candidates":hits})
    return results

def validate_model_fields(obj, allowed_pages, expected_ids):
    if not isinstance(obj,dict) or not isinstance(obj.get("fields"),list):
        raise ValueError("Model output must contain a fields array")
    values=obj["fields"]
    if any(not isinstance(f,dict) for f in values):raise ValueError("Each field must be an object")
    if len(values)!=len(expected_ids) or {f.get("field_id") for f in values}!=set(expected_ids):
        raise ValueError("Model output omitted or duplicated fields")
    for f in values:
        fid=f["field_id"]; status=f.get("status")
        if status not in STATUSES:raise ValueError(f"Invalid status: {fid}")
        if not all(isinstance(f.get(k),str) for k in ("value","evidence_note")):
            raise ValueError(f"Missing value or evidence note: {fid}")
        if any(re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ufffd]",f[k]) for k in ("value","evidence_note")):
            raise ValueError(f"Invalid control or replacement character in {fid}; retry and use plain ISO currency codes.")
        refs=f.get("source_pages")
        if not isinstance(refs,list) or any(type(p) is not int or p not in allowed_pages for p in refs):
            raise ValueError(f"Invalid source page for {fid}")
        if status=="reported" and (not f["value"].strip() or not refs):
            raise ValueError(f"Reported value lacks source support: {fid}")
        if status=="not_reported" and f["value"].strip():
            raise ValueError(f"Not-reported field has value: {fid}")
    return values

def extract(aid, mode, consent, call=None):
    if consent is not True:raise ValueError("Confirm external processing of these public source excerpts before sending.")
    if mode not in ("direct","retrieval"):raise ValueError("Invalid extraction mode")
    provider,api_key,model,endpoint,key_name=api_configuration()
    if call is None and not(api_key and model):raise ValueError(f"Configure {key_name} and ACCESSIQ_MODEL in your local terminal.")
    pages=pages_for(aid)
    if not pages:raise ValueError("Import final guidance before running AI extraction.")
    fields=codebook()
    if mode=="retrieval":
        sent=select_evidence_pages(pages,fields)
    else:sent=pages
    if not sent:raise ValueError("No readable text to send")
    sources=[{"page":p["page"],"text":p["text"]} for p in sent]
    system=(ROOT/"prompts/extraction_v07.txt").read_text(encoding="utf-8")
    user=json.dumps({"codebook":fields,"appraisal_id":aid,"source_pages":sources},ensure_ascii=False)
    if len(user)>220000:raise ValueError("Document exceeds prototype context limit. Select retrieval mode or refine chunking before running.")
    request={"model":model or "mock-test","messages":[{"role":"system","content":system},{"role":"user","content":user}],"response_format":{"type":"json_object"}}
    if provider=="gemini":
        # OpenAI-compatible structured-output schema on Google's documented endpoint.
        props={
            "field_id":{"type":"string","enum":[f["field_id"] for f in fields]},
            "status":{"type":"string","enum":sorted(STATUSES)},
            "value":{"type":"string"},
            "evidence_note":{"type":"string"},
            "source_pages":{"type":"array","items":{"type":"integer"}},
        }
        schema={"type":"object","properties":{"fields":{"type":"array","items":{
            "type":"object","properties":props,"required":list(props),"additionalProperties":False
        }}},"required":["fields"],"additionalProperties":False}
        request["response_format"]={"type":"json_schema","json_schema":{
            "name":"accessiq_extraction","strict":True,"schema":schema}}
    started=time.monotonic()
    if call is None:
        req=Request(endpoint,data=json.dumps(request).encode(),headers={"Authorization":f"Bearer {api_key}","Content-Type":"application/json"},method="POST")
        try:
            with urlopen(req,timeout=120) as res:result=json.load(res)
        except HTTPError as e:
            # Expose only a short error identifier, never a provider response body or credentials.
            detail=""
            try:
                err=json.loads(e.read(65536)).get("error",{})
                code=err.get("status") or err.get("code") or err.get("type")
                if isinstance(code,str) and re.fullmatch(r"[a-zA-Z0-9_]{1,80}",code):
                    detail=f" / {code}"
            except (ValueError,OSError,AttributeError,TypeError):pass
            hint="Check model, credentials and account quotas."
            if e.code==429:hint="Check your free-tier quota, spending or rate limits before retrying."
            raise ValueError(f"{provider} API request failed (HTTP {e.code}{detail}); {hint}") from None
    else:result=call(request)
    choice=result["choices"][0]
    if choice.get("finish_reason")!="stop":raise ValueError("LLM output did not complete successfully.")
    content=choice["message"].get("content")
    output=validate_model_fields(json.loads(content),{p["page"] for p in sent},[f["field_id"] for f in fields])
    run={"run_id":uuid.uuid4().hex,"appraisal_id":aid,"mode":mode,"provider":provider,"model":model or "mock-test","document_sha256":pages[0]["document_sha256"],
         "source_url":pages[0]["source_url"],"prompt_version":PROMPT_VERSION,"application_version":"0.7",
         "created_at_utc":datetime.now(timezone.utc).isoformat(),"source_page_count":len(pages),
         "prompt_sha256":hashlib.sha256(system.encode()).hexdigest(),
         "request_sha256":hashlib.sha256(user.encode()).hexdigest(),
         "request_payload_sha256":hashlib.sha256(json.dumps(request,sort_keys=True,ensure_ascii=False).encode()).hexdigest(),"source_pages_sent":[p["page"] for p in sent],"retriever_version":RETRIEVER_VERSION if mode=="retrieval" else "not_applicable",
         "elapsed_seconds":round(time.monotonic()-started,2),"usage":result.get("usage",{}),"status":"unreviewed",
         "fields":output}
    run["quality_checks"]=assess_run(run,pages)
    if call is None:
        RUNS.mkdir(parents=True,exist_ok=True)
        (RUNS/f"run_{run['run_id']}.json").write_text(json.dumps(run,indent=2,ensure_ascii=False),encoding="utf-8")
    return run

def list_runs():
    # Re-check saved legacy runs in memory. Never rewrite their original model output.
    result=[]
    cache={}
    for p in sorted(RUNS.glob("run_*.json"),key=lambda f:f.stat().st_mtime,reverse=True):
        try:r=json.loads(p.read_text(encoding="utf-8"))
        except (OSError,ValueError):continue
        key=(r.get("appraisal_id"),r.get("document_sha256"))
        if key not in cache:
            try:
                source=pages_for(key[0])
                cache[key]=source if source and key[1] and all(x.get("document_sha256")==key[1] for x in source) else None
            except (OSError,ValueError,KeyError,TypeError):
                cache[key]=None
        r["quality_checks"]=assess_run(r,cache[key])
        result.append(r)
    return result

def list_reviews():
    result=[]
    for p in sorted(RUNS.glob("review_*.json"),key=lambda f:f.stat().st_mtime,reverse=True):
        try:result.append(json.loads(p.read_text(encoding="utf-8")))
        except (OSError,ValueError):continue
    return result

def grade_run(run_id, judgments):
    run=next((r for r in list_runs() if r["run_id"]==run_id),None)
    if not run:raise ValueError("Extraction run not found")
    ids={f["field_id"] for f in run["fields"]}
    if not isinstance(judgments,list) or len(judgments)!=len(ids) or {j.get("field_id") for j in judgments}!=ids:
        raise ValueError("Grade each field once.")
    for j in judgments:
        if j.get("correct") not in ("correct","incorrect","unreviewed") or j.get("source_supported") not in ("supported","unsupported","not_applicable","unreviewed"):
            raise ValueError("Invalid reviewer judgement")
        if (j["correct"]!="unreviewed" or j["source_supported"]!="unreviewed") and not str(j.get("note","")).strip():
            raise ValueError("Enter a justification for each graded field.")
    scored=[j for j in judgments if j["correct"]!="unreviewed"]
    reported_ids={f["field_id"] for f in run["fields"] if f["status"]=="reported"}
    citation=[j for j in judgments if j["field_id"] in reported_ids and j["source_supported"] in ("supported","unsupported")]
    review={"run_id":run_id,"status":"complete" if len(scored)==len(ids) and len(citation)==len(reported_ids) else "partial",
            "graded":len(scored),"planned":len(ids),"correct":sum(j["correct"]=="correct" for j in scored),
            "reported":len(reported_ids),"source_graded":len(citation),"source_supported":sum(j["source_supported"]=="supported" for j in citation),
            "judgments":judgments,"reviewed_at_utc":datetime.now(timezone.utc).isoformat(),"review_type":"solo_analyst_preliminary",
            "note":"Analyst-entered preliminary scoring, not independent validation."}
    (RUNS/f"review_{run_id}.json").write_text(json.dumps(review,indent=2),encoding="utf-8")
    return review
