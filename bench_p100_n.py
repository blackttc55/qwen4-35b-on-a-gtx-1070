import json, os, sys, urllib.request
PORT=int(os.environ.get('STRATA_PORT','8092'))
chat="Explain in plain language why a database index makes reads faster, with one concrete example."
code="Write a Python function that parses a CSV of NBA box scores and returns the top 5 scorers. Include error handling."
N=int(sys.argv[2]) if len(sys.argv)>2 else 6
def run(p,n=256):
    b=json.dumps({"model":"qwen4","messages":[{"role":"user","content":p}],"max_tokens":n,
      "temperature":0,"chat_template_kwargs":{"enable_thinking":False}}).encode()
    r=urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{PORT}/v1/chat/completions',
      data=b,headers={'Content-Type':'application/json'}),timeout=900)
    t=json.load(r).get('timings',{})
    return t.get('predicted_per_second',0), t.get('draft_n',0), t.get('draft_n_accepted',0)
label=sys.argv[1] if len(sys.argv)>1 else "run"
out=[]
for name,p in (("chat",chat),("code",code)):
    rs=[];dn=0;da=0
    for i in range(N):
        d,n,a=run(p); rs.append(d); dn+=n; da+=a
    warm=rs[1:]
    print(f"{label} | {name}: " + " ".join(f"{r:.1f}" for r in rs) +
          f" | warm avg {sum(warm)/len(warm):.1f} | acc {100*da/max(dn,1):.1f}%", flush=True)
    out.append(sum(warm)/len(warm))
print(f"{label} | WARM MEAN chat {out[0]:.2f} code {out[1]:.2f}")
