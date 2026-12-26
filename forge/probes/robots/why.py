# Path: forge/probes/robots/why.py | Purpose: Read-only analysis for the robot experiments; see README.md here.
# Why old open pieces wait although their part is in the network and robots rest: why.py NAME=RUN ... (uses the nets field; first robots to 1.2M)
import json,sys,collections as C
from concurrent.futures import ThreadPoolExecutor
def read(a):
    n,d=a.split('=',1);w=C.Counter();k=C.Counter();hit=C.Counter();ex=[]
    for l in open(d+'/script-output/forge.jsonl'):
        if '"event":"report"' not in l:continue
        r=json.loads(l);t=r['tick']
        if t>1200000:break
        if not (r.get('fleet') or [0])[0]:continue
        for p in r['late'] or []:
            if len(p)<6:continue
            nets=p[6] if len(p)>6 else None
            # Ordinary runs omit the networks. Only an observed empty list proves no coverage.
            if p[5] and nets is None:
                w['coverage unknown']+=1
                continue
            nets=list(nets.values()) if isinstance(nets,dict) else nets or []
            home=[x for x in nets if x[0]==1]
            c='no part' if not p[5] else 'no network reaches' if not nets else 'only another network' if not home else 'mall net, robots busy' if home[0][1]==0 else 'mall net, robots AT REST'
            w[c]+=1
            if c.endswith('REST'):
                k[p[0]+'/'+p[1]]+=1; hit[','.join(sorted(set(h.split(':')[0] if ':' not in h else 'ghost' for h in (p[4] or [])))) or 'nothing there']+=1
                if len(ex)<4 or t%60000==0:ex.append((t//1000,p[0],p[1],p[2],p[3],p[4],p[5],home[0][1:]))
    s=sum(w.values()) or 1
    return n+': '+', '.join(f'{a} {100*v/s:.0f}%' for a,v in w.most_common())+f' ({s})\n   at rest: {k.most_common(6)}\n   on the spot: {hit.most_common(6)}\n   e.g. {ex[-5:]}'
if __name__=='__main__':
    for x in map(read,sys.argv[1:]):print(x)
