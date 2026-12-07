import json, sys, hashlib, urllib.request
p="Write a Python function that parses a CSV of NBA box scores and returns the top 5 scorers. Include error handling."
b=json.dumps({"model":"qwen4","messages":[{"role":"user","content":p}],"max_tokens":256,
  "temperature":0,"seed":7,"chat_template_kwargs":{"enable_thinking":False}}).encode()
r=urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8090/v1/chat/completions',
  data=b,headers={'Content-Type':'application/json'}),timeout=900)
t=json.load(r)
txt=t['choices'][0]['message']['content']
print(sys.argv[1], 'sha1', hashlib.sha1(txt.encode()).hexdigest()[:12], 'len', len(txt))
print('  head:', txt[:100].replace('\n',' | '))
