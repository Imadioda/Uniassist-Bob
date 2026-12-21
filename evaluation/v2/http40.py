"""Rejeu local sur la démo V2 en cours."""
from pathlib import Path
from urllib.request import urlopen,Request
import json,time,sys
out=Path(__file__).parent
base="http://127.0.0.1:"+str(int(sys.argv[1]) if len(sys.argv)>1 else 8765)+"/api/"
config=json.load(urlopen(base+"config",timeout=10))
token=config["token"]
def post(route,body):
    req=Request(base+route,data=json.dumps(body).encode(),headers={"Content-Type":"application/json","X-UniAssist":token})
    return json.load(urlopen(req,timeout=90))

with (out/("relais40.jsonl" if config.get("relay") else "direct40.jsonl" if config['online'] else "http40.jsonl")).open('w') as f:
    sid=""
    for i,q in enumerate((out.parent/'questions.txt').read_text().splitlines(),1):
        start=time.monotonic()
        r=post('chat',dict(question=q,session=sid,local=False))
        new=r.pop('session')
        assert not sid or sid==new
        sid=new
        print(json.dumps(dict(id=i,question=q,seconds=round(time.monotonic()-start,3),**r),ensure_ascii=False),file=f,flush=True)
        if not 26<=i<=29:
            post('reset',dict(session=sid))
            sid=""
