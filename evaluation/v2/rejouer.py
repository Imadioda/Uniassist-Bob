"""Rejeu local des 40 scénarios sans accès externe."""
import os
import json,sys,time
from pathlib import Path
out=Path(__file__).resolve().parent
repo=out.parents[1]
proj=Path(os.environ.get('UNIASSIST_PROJET') or repo.parent/'uniassist-10').expanduser().resolve()
sys.path[:0]=[str(repo),str(proj/'scripts'),str(proj)]
import lancer,chat_catalogue as core
app=lancer.Application(core,None,"","")
try:
 with (out/"nouveau40.jsonl").open('w') as f:
    for i,q in enumerate((out.parent/'questions.txt').read_text().splitlines(),1):
        start=time.monotonic()
        if not 27<=i<=30:sid=""
        try:
            r=app.dispatch('/api/chat',dict(question=q,session=sid,local=True))
            sid=r.pop('session')
            m=app.chats[sid].metrics
        except Exception as exc:
            import traceback
            traceback.print_exc()
            r={"answer":str(exc)}
            m={}
        print(json.dumps(dict(id=i,question=q,seconds=round(time.monotonic()-start,3),metrics=m,**r),ensure_ascii=False),file=f,flush=True)
finally:app.search.close()
