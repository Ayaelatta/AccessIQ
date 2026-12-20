"""Deterministic review flags for HTA extractions.

Flags are conservative lexical/structural triage, never proof of correctness.
Numeric and horizon checks examine exact cited source pages, not outside knowledge.
They do not change model claims, field statuses, analyst scores, or references.
"""
import re
import unicodedata
from decimal import Decimal, InvalidOperation

QUALITY_VERSION="qc-citation-coverage-r2"

# Free-text note page references, including comma-separated lists/ranges.
# Limit list expansion, never interpret arbitrary standalone numbers as pages.
PAGE_LABEL=r"\b(?:pages?\s*|pp?\.\s*)"
PAGE_LIST=re.compile(PAGE_LABEL+r"(\d{1,5}(?:\s*(?:,\s*(?:and\s+)?|\band\s+|[-–—]|\bto\s+)\s*\d{1,5})*)",re.I)
PAGE_RANGE=re.compile(r"(\d{1,5})\s*(?:[-–—]|\bto\s+)\s*(\d{1,5})",re.I)

def note_pages(note):
    refs=set()
    for m in PAGE_LIST.finditer(note or ""):
        value=m.group(1)
        refs.update(int(x) for x in re.findall(r"\d+",value))
        for a,b in PAGE_RANGE.findall(value):
            a,b=int(a),int(b)
            if 0<=b-a<=300:refs.update(range(a,b+1))
    return refs

def plain(text):
    return re.sub(r"\s+"," ",unicodedata.normalize("NFKC",text or "").replace("‑","-").replace("–","-")).strip().lower()

DURATION=r"(?:life[ -]?time|\d+(?:\.\d+)?\s*-?\s*(?:years?|months?|weeks?|days?))"
HORIZON=r"(?:(?:time|model(?:ling)?|economic|evaluation|analysis|analytic(?:al)?)\s+horizon)"
# Explicit local pairing only. A treatment course or phrase like 'lifetime use' is not enough.
HORIZON_PATTERNS=[
    re.compile(rf"(?P<duration>{DURATION})\s+(?:time\s+|model\s+|economic\s+)?horizon\b",re.I),
    re.compile(rf"\b{HORIZON}\s*(?:(?:was|is|of|equalled|set to|set at|spanned|covered|extended to|was set at)\s+|[:=]\s*)?(?:an?\s+)?(?P<duration>{DURATION})\b",re.I),
    re.compile(rf"\b(?:economic\s+(?:evaluation|analysis)|(?:the\s+)?model)\s+(?:ran|was run|was evaluated|evaluated costs and outcomes|estimated costs and outcomes)\s+over\s+(?:an?\s+)?(?P<duration>{DURATION})\b",re.I),
]
def duration_key(value):
    v=plain(value)
    if re.match(r"life[ -]?time",v):return "lifetime"
    m=re.search(r"(\d+(?:\.\d+)?)\s*-?\s*(year|month|week|day)",v)
    if not m:return None
    try:return (str(Decimal(m.group(1)).normalize()),m.group(2))
    except InvalidOperation:return None

def explicit_horizons(text):
    t=plain(text)
    found=set()
    for pattern in HORIZON_PATTERNS:
        found.update(duration_key(m.group("duration")) for m in pattern.finditer(t))
    return found-{None}

MONEY=re.compile(r"(?P<cur>GBP|USD|EUR|CAD|AUD|£|€|\$)\s*(?P<num>\d+(?:,\d{3})*(?:\.\d+)?)",re.I)
CONTROL=re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ufffd]")
def money_amounts(text):
    out=set()
    for m in MONEY.finditer(text or ""):
        try:
            code=m.group("cur").upper()
            code={"£":"GBP","€":"EUR"}.get(code,code)
            out.add((code,Decimal(m.group("num").replace(",",""))))
        except InvalidOperation:pass
    return out

def assess_run(run,pages=None):
    """Return flags; pages must be the exact document snapshot, or None.

    Snapshot verification occurs in the workbench before passing pages here.
    """
    available=pages is not None
    by_page={p["page"]:p.get("text","") for p in pages or []}
    sent={p for p in run.get("source_pages_sent",[]) if type(p) is int}
    count=len(by_page) if available else run.get("source_page_count")
    known=set(by_page) if available else (set(range(1,count+1)) if type(count) is int and 0<count<10000 else set())
    findings=[]
    def add(fid,code,message,severity="review"):
        key=(fid,code)
        if not any((x["field_id"],x["code"])==key for x in findings):
            findings.append({"field_id":fid,"code":code,"severity":severity,"message":message})
    for f in run.get("fields",[]):
        fid=f.get("field_id","unknown")
        value=f.get("value") or ""
        note=f.get("evidence_note") or ""
        if not isinstance(value,str) or not isinstance(note,str):
            add(fid,"malformed_text","Value or evidence note is not text.","high");continue
        refs={p for p in f.get("source_pages",[]) if type(p) is int}
        mentioned=note_pages(note)
        invalid={p for p in refs|mentioned if p<1 or (known and p not in known)}
        if invalid:
            add(fid,"invalid_page","Page reference outside the source document: "+", ".join(map(str,sorted(invalid)))+".","high")
        outside=(refs|mentioned)-sent if sent else set()
        outside-=invalid
        if outside:
            add(fid,"page_not_sent","Referenced page was not supplied to the model: "+", ".join(map(str,sorted(outside)))+".","high")
        unlisted=mentioned-refs-invalid-outside
        if unlisted:
            add(fid,"note_ref_mismatch","Evidence note cites page(s) not listed in structured references: "+", ".join(map(str,sorted(unlisted)))+". Check all claims.")
        if CONTROL.search(value+note):
            add(fid,"corrupt_characters","Malformed text character detected; check currency, symbols and units.","high")
        if f.get("status")=="reported" and not refs:
            add(fid,"missing_citation","Reported claim lacks a structured source page.","high")
        cited=" ".join(by_page.get(p,"") for p in sorted(refs))
        cv=plain(value);cn=plain(note);ct=plain(cited);combined=cv+" "+cn
        if fid=="F06" and f.get("status")=="reported":
            if not available:
                add(fid,"source_unavailable","Cannot check horizon against the exact local PDF.")
            else:
                evidence=explicit_horizons(cited)
                stated=explicit_horizons(value)
                if cv=="lifetime":stated={"lifetime"}
                if not evidence:
                    add(fid,"horizon_unanchored","No explicit economic evaluation horizon detected on cited pages. Verify the model horizon; treatment or follow-up duration is not evidence of it.","high")
                elif not stated or not stated.intersection(evidence):
                    add(fid,"horizon_mismatch","Reported horizon does not clearly match an explicit duration/horizon phrase in the cited pages.","high")
        if fid=="F07" and f.get("status")=="reported":
            # Presence/mention checks only; never grade economic accuracy automatically.
            nums=money_amounts(value)
            if CONTROL.search(value) or (re.search(r"\d",value) and re.search(r"qaly|icer|cost effectiveness|cost-effect",cv) and not nums and not re.search(r"\b(?:dominant|dominated|confidential|redacted|unavailable|not reported)\b",cv)):
                add(fid,"icer_currency","Currency or currency-linked amount is not clearly formatted; confirm the original monetary value.","high")
            if nums and not re.search(r"(?:per\s+(?:qaly|quality.adjusted life|life.year)|/\s*(?:qaly|life.year)|per\s+patient)",cv):
                add(fid,"icer_unit","No clear unit found alongside monetary estimates; verify currency per outcome.")
            if not re.search(r"\b(?:compar(?:ed|ison|ator|e|ing)|versus|vs\.?|against|over|relative to)\b",cv):
                add(fid,"icer_comparator","No explicit comparator wording detected in ICER value; verify each estimate's comparator.")
            if not re.search(r"\b(?:populations?|subgroups?|eligible|adults?|patients?|people|cohorts?|bmi|group)\b",cv):
                add(fid,"icer_population","No population or subgroup wording detected in ICER value; verify decision context.")
            if not re.search(r"\b(?:base.case|scenario|committee|preferred|plausible|company|erg|eag|assessment group|review group)\b",combined):
                add(fid,"icer_perspective","No named analytical perspective/scenario detected; distinguish company, assessment group and committee.")
            if not re.search(r"\b(?:committee|preferred|plausible)\b",combined):
                add(fid,"icer_committee_context","Committee-preferred estimate or its absence is not explicitly discussed.")
            if available and nums:
                cited_nums=money_amounts(cited)
                if nums-cited_nums:
                    missing=", ".join(code+" "+format(amount,"f") for code,amount in sorted(nums-cited_nums))
                    add(fid,"icer_amount_not_located","Currency-linked amount(s) not located literally on cited pages: "+missing+". Check currency, formatting, rounding and source.","high")
        if fid=="F11" and available and f.get("status")=="reported":
            if "consider stopping" in ct and re.search(r"\b(?:must|should)\s+(?:be\s+)?stop(?:ped)?\b",cv) and "consider stopping" not in cv:
                add(fid,"modal_strength","Output appears to strengthen a discretionary stopping consideration. Check the source wording.","high")
            if ("commercial arrangement" in ct or "commercial agreement" in ct) and not re.search(r"commercial (?:arrangement|agreement)|discount|access scheme",combined):
                add(fid,"commercial_condition","Cited recommendations mention a commercial condition that is not mentioned in this extraction.")
        if fid=="F07" and f.get("status")=="reported":
            if not nums and not re.search(r"\b(?:dominant|dominated|dominance)\b",cv):
                add(fid,"icer_no_reported_estimate","No numeric ICER or dominance statement detected; confirm reporting status.")
            if available and re.search(r"\ball (?:the )?(?:presented )?scenario(?:s| icers)",cv) and re.search(r"only scenario|exception|scenario presented that was",ct):
                add(fid,"icer_scenario_scope","Source describes a scenario exception; check whether the universal scenario claim is properly qualified.")
        if fid=="F11" and available and f.get("status")=="reported":
            # Check full source for explicit implementation clauses, not just already-cited pages.
            full=plain(" ".join(by_page.values()))
            if re.search(r"\b(?:funding variation|phased implementation|phase.in|phased rollout)\b",full) and not re.search(r"\b(?:funding variation|phase|phased|rollout|staged|interim)\b",combined):
                add(fid,"implementation_phase","Source discusses phased implementation or funding; check cohort and rollout conditions.")
            if re.search(r"(?:within|from|after|no later than)\s+(?:\d+|three|six|two|twelve)\s+months?",full) and not re.search(r"\b(?:month|months|weeks)\b",combined):
                add(fid,"implementation_timing","Source contains month-based timing; check whether relevant implementation deadlines were captured.")
            if re.search(r"commercial (?:arrangement|agreement)",full) and not re.search(r"commercial (?:arrangement|agreement)|discount|access scheme",combined):
                add(fid,"commercial_condition","Source mentions a commercial arrangement; check whether recommendation makes this a condition.")
        if fid=="F12" and available and f.get("status")=="reported":
            if re.search(r"patient access scheme|\bpas\b",combined) and not re.search(r"patient access scheme|\bpas\b",ct):
                add(fid,"arrangement_type","Specific arrangement label is not detected on cited pages; retain the source's own description.","high")
    return {"version":QUALITY_VERSION,"status":"checked" if available else "source_unavailable",
            "flagged_fields":len({x["field_id"] for x in findings}),"flag_count":len(findings),
            "findings":findings,"note":"Heuristic review flags only. An unflagged field is not verified; flags do not replace source review."}
