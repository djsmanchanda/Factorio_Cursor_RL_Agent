# Path: forge/probes/robots/wait.py | Purpose: Read-only analysis for the robot experiments; see README.md here.
# wait.py NAME=RUN ...: per 50k ticks: ports built/planned, what is short (share of reports), items made in the window
import json,sys,collections as C
I=['roboport','advanced-circuit','steel-plate','processing-unit','rocket-part','low-density-structure','rocket-fuel']
for a in sys.argv[1:]:
    n,d=a.split('=');S=C.defaultdict(C.Counter);R=C.Counter();E={}
    for l in open(d+'/script-output/forge.jsonl'):
        if '"event":"report"' not in l:continue
        r=json.loads(l);w=r['tick']//50000
        if not 10<=w<=21:continue
        R[w]+=1
        if isinstance(r['short'],dict):
            for k in r['short']:S[w][k]+=1
        E[w]=[r['made'].get(i,0) if isinstance(r['made'],dict) else 0 for i in I]+[r['built'].get('port',0),r['planned'].get('port',0)]
    print('==',n,'made to date:',I[1:],'| ports built/planned | short')
    for w in sorted(R):print(f' {w*50+50}k {E[w][1:7]} | {E[w][7]}/{E[w][8]} | '+', '.join(f'{k} {100*v//R[w]}' for k,v in S[w].most_common(5)))
