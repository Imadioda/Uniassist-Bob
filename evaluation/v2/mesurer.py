"""Contrôle automatisé hors ligne. Aucune note pédagogique déduite des mots-clés."""
import argparse,json,os,re,sys
from pathlib import Path
from collections import Counter
out=Path(__file__).resolve().parent
repo=out.parents[1]
project=Path(os.environ.get('UNIASSIST_PROJET') or repo.parent/'uniassist-10').expanduser().resolve()

def evaluate(name, code=repo, faq_prefix=False):
    sys.path[:0]=[str(code),str(project/'scripts'),str(project)]
    import lancer,chat_catalogue as core
    app=lancer.Application(core,None,"","")
    cases=json.loads((out/'controle.json').read_text())
    counts=Counter()
    try:
        with (out/(name+'.jsonl')).open('w') as f:
            for i,c in enumerate(cases,1):
                q=c['question']
                try:
                    r=app.dispatch('/api/chat',dict(question=q,local=True))
                    metrics=app.chats[r.pop('session')].metrics
                    text=core.norm(r['answer'])
                    def found(w):
                        return (' '+core.norm(str(w))+' ') in (' '+text+' ')
                    if c['group']=='crédits':
                        ok=bool(re.search(r'(?<![\d.,])'+re.escape(c['required'][0]).replace(r'\.',r'[.,]')+r'(?:[.,]0)?\s*(?:crédits?|ects)\b',r['answer'],re.I))
                    elif c['group']=='FAQ' and faq_prefix:
                        # The 40-character expected prefix can end in the middle of a word.
                        ok=all(core.norm(w) in text for w in c['required']) and not any(map(found,c['avoid']))
                    else:
                        ok=all(map(found,c['required'])) and not any(map(found,c['avoid']))
                    if c['source']:
                        ok=ok and c['source'] in r['sources']
                    counts[c['group'],bool(ok)]+=1
                except Exception as exc:
                    r={'error':type(exc).__name__}
                    ok=False
                    metrics={}
                    counts['error']+=1
                print(json.dumps(dict(id=i,ok=ok,metrics=metrics,**r),ensure_ascii=False),file=f,flush=True)
    finally:
        app.search.close()
    print(counts)
    print(f"{sum(counts[group, True] for group in {c['group'] for c in cases})}/{len(cases)}")


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", help="Output filename without .jsonl")
    parser.add_argument("code", type=Path, nargs="?", default=repo)
    parser.add_argument("--faq-prefix", action="store_true", help="Allow the FAQ prefix to end inside a word")
    args=parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", args.name):
        parser.error("Use a filename without a directory or extension.")
    evaluate(args.name,args.code,args.faq_prefix)
