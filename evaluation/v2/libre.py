"""Questions libres pour isoler l'interprétation et la rédaction."""
import json,time,sys
from pathlib import Path
from urllib.request import urlopen,Request
base="http://127.0.0.1:"+str(int(sys.argv[1]))+"/api/"
token=json.load(urlopen(base+'config'))['token']
def post(route,body):
    return json.load(urlopen(Request(base+route,data=json.dumps(body).encode(),headers={"Content-Type":"application/json","X-UniAssist":token}),timeout=90))
questions=["Mon compte universitaire est bloqué, à qui dois-je m'adresser ?","Que dois-je faire si mon paiement a été débité deux fois ?","J’ai interrompu mes études pendant un an. Quelles démarches prévoir pour revenir ?","Quelles solutions existent pour progresser en français à l’université ?"]
with Path(__file__).with_name('libre-'+sys.argv[1]+'.jsonl').open('w') as f:
    for q in questions:
        try:
            r=post('chat',dict(question=q))
            post('reset',dict(session=r.pop("session")))
            print(json.dumps(dict(question=q,**r),ensure_ascii=False),file=f,flush=True)
        except Exception as e:
            print(type(e).__name__)
