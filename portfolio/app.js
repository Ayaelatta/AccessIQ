"use strict";
const d=window.ACCESSIQ_DATA;let selected=d.appraisals[0].id,fid="F07",mode="both";
const $=s=>document.querySelector(s),esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fieldList=d.fields.filter(x=>x.appraisal_id===selected&&x.mode==="retrieval");
$("#field").innerHTML=fieldList.map(x=>'<option value="'+esc(x.field_id)+'">'+esc(x.field_name)+'</option>').join("");$("#field").value=fid;
function render(){const a=d.appraisals.find(x=>x.id===selected);
 $("#appraisals").innerHTML=d.appraisals.map(x=>'<button type="button" class="appraisal '+(x.id===selected?'active':'')+'" data-id="'+esc(x.id)+'" aria-pressed="'+(x.id===selected)+'"><b>'+esc(x.medicine)+' · '+esc(x.id)+'</b><small>'+esc(x.indication)+'</small></button>').join("");
 $("#snapshot").innerHTML='<div class="snapshot"><strong>'+esc(a.id)+'</strong> · snapshot '+esc(a.snapshot)+' · '+a.pages+' pages · <a href="'+esc(a.url)+'" target="_blank" rel="noopener noreferrer">Official NICE source</a><details><summary>Snapshot SHA-256</summary>'+esc(a.sha256)+'</details></div>';
 const out=d.fields.filter(x=>x.appraisal_id===selected&&x.field_id===fid&&(mode==="both"||x.mode===mode)).sort((a,b)=>a.mode==="retrieval"?-1:1);
 $("#outputs").innerHTML='<div class="outputgrid '+(mode!=="both"?'single':'')+'">'+out.map(x=>{
 const pages=x.ai_source_pages.split(';').filter(s=>/^\d+$/.test(s.trim()));
 return '<article class="outputcard"><h3>'+(x.mode==="retrieval"?"Retrieval-assisted":"Full-document direct")+'</h3><div class="labelrow"><span class="badge">'+esc(x.ai_status.replaceAll("_"," "))+'</span><span class="badge '+(x.strict_correctness==="correct"?"good":"warn")+'">'+(x.strict_correctness==="correct"?"Correct":"Needs correction")+'</span><span class="badge '+(x.citation_support==="supported"?"good":x.citation_support==="unsupported"?"warn":"")+'">Citation: '+esc(x.citation_support.replaceAll("_"," "))+'</span></div><p class="value">'+esc(x.ai_value||"No value reported in this run.")+'</p><h4>Cited PDF pages</h4>'+(pages.length?pages.map(p=>'<a class="source-link" href="'+esc(a.url)+'#page='+p.trim()+'" target="_blank" rel="noopener noreferrer">p. '+p.trim()+'</a>').join(""):'<span class="small">No page cited</span>')+'<details><summary>Original evidence note</summary><p>'+esc(x.ai_evidence_note)+'</p></details><details open><summary>Preliminary audit rationale</summary><p>'+esc(x.review_justification)+'</p>'+(x.reviewer_type?'<p><strong>Second AI review:</strong> '+esc(x.reviewer_correctness)+'; citation '+esc(x.reviewer_citation_support)+'. '+(x.agrees_with_evaluator==="partly"?"Citation disagreement retained in the audit.":"")+'</p>':'')+'</details><p class="small">v0.6 · Gemini 3.5 Flash-Lite · run '+esc(x.run_id.slice(0,12))+'</p></article>'
 }).join("")+'</div>';
}
$("#appraisals").addEventListener("click",e=>{const btn=e.target.closest("[data-id]");if(btn){selected=btn.dataset.id;render();document.querySelector('[data-id="'+selected+'"]').focus()}});
$("#field").addEventListener("change",e=>{fid=e.target.value;render()});
document.querySelector(".tabs").addEventListener("click",e=>{const btn=e.target.closest("[data-mode]");if(!btn)return;mode=btn.dataset.mode;document.querySelectorAll("[data-mode]").forEach(b=>{b.classList.toggle("active",b===btn);b.setAttribute("aria-pressed",String(b===btn))});render()});
render();
