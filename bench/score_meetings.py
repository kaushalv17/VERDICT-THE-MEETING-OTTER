"""Score human-labelled references and saved hypotheses; no automatic reference generation."""
import argparse, json, re
from datetime import datetime, timezone
from pathlib import Path

def normalize(s): return re.findall(r"[\w]+", s.casefold(), flags=re.UNICODE)
def distance(a,b):
    row=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        nxt=[i]
        for j,y in enumerate(b,1): nxt.append(min(nxt[-1]+1,row[j]+1,row[j-1]+(x!=y)))
        row=nxt
    return row[-1]

def word_edit_counts(reference,hypothesis):
    # One optimal alignment, with counts of substitutions, deletions and insertions.
    row=[(i,0,0,i) for i in range(len(hypothesis)+1)]
    for i,word in enumerate(reference,1):
        nxt=[(i,0,i,0)]
        for j,observed in enumerate(hypothesis,1):
            cost,subs,deletions,insertions=row[j-1]
            diagonal=(cost+(word!=observed),subs+(word!=observed),deletions,insertions)
            cost,subs,deletions,insertions=row[j]; deleted=(cost+1,subs,deletions+1,insertions)
            cost,subs,deletions,insertions=nxt[-1]; inserted=(cost+1,subs,deletions,insertions+1)
            nxt.append(min((diagonal,deleted,inserted),key=lambda x:x[0]))
        row=nxt
    return row[-1]
p=argparse.ArgumentParser();p.add_argument('manifest',type=Path);p.add_argument('--output',type=Path);a=p.parse_args()
data=json.loads(a.manifest.read_text(encoding='utf-8')); output=[]
for item in data['samples']:
    reference=(a.manifest.parent/item['reference']).read_text(encoding='utf-8').strip()
    hypothesis=(a.manifest.parent/item['hypothesis']).read_text(encoding='utf-8').strip()
    rw,hw=normalize(reference),normalize(hypothesis)
    if not rw: raise SystemExit('Reference must be manually labelled and non-empty')
    rc,hc=''.join(rw),''.join(hw)
    categories={}
    for category,terms in item.get('terms',{}).items():
        categories[category]={'matched':sum(' '.join(normalize(term)) in ' '.join(hw) for term in terms),'total':len(terms)}
    errors,substitutions,deletions,insertions=word_edit_counts(rw,hw)
    output.append({'id':item['id'],'word_errors':errors,'substitutions':substitutions,'deletions':deletions,'insertions':insertions,
        'adjacent_repeated_words':sum(hw[i]==hw[i-1] for i in range(1,len(hw))),
        'reference_words':len(rw),'wer':errors/len(rw),'cer':distance(rc,hc)/len(rc),'term_matches':categories,
        'boundary_errors':None,'silence_hallucinations':None})
report={'created_at':datetime.now(timezone.utc).isoformat(),'manifest':str(a.manifest),'results':output,'note':'Counts use one optimal word alignment; adjacent repeats are not necessarily errors. Boundary errors, silence hallucinations, browser timing and speakers require separately labelled evidence.'}
rendered=json.dumps(report,indent=2,ensure_ascii=False)
if a.output:
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(rendered+'\n',encoding='utf-8')
else: print(rendered)
