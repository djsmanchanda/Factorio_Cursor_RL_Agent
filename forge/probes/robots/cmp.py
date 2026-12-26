# Path: forge/probes/robots/cmp.py | Purpose: Read-only analysis for the robot experiments; see README.md here.
# Milestones and robot figures of test games side by side: cmp.py NAME=RUN_DIR ... (thousand ticks)
import json,sys,concurrent.futures as cf
KEY=['structure','processing','military','orbit ordered','space','ship hub','ship built','vulc rides up','vulc lands','metallurgic-science-pack']
def read(a):
    n,d=a.split('=',1);m={};c={'pitched':0,'up':0,'given up':0,'packed':0};low=idle=N=last=0;silo=None;ports={};eng=0
    for l in open(d+'/script-output/forge.jsonl'):
        e=l[:0]
        try:r=json.loads(l)
        except ValueError:continue
        e,t=r['event'],r['tick'];last=max(last,t);k=None
        if t>1600000:break
        if e=='milestone':k=r['name']
        elif e=='trip' and r.get('step') in('rides up','lands'):k=r['world'][:4]+' '+r['step']
        elif e=='ship' and r.get('step') in('hub','built'):k='ship '+r['step']
        elif e=='orbit' and r.get('step')=='ordered':k='orbit ordered'
        elif e=='camp' and r['step'] in c:c[r['step']]+=1
        elif e=='report':
            if silo is None and (r.get('orbit') or {}).get('parts') is not None:silo=t
            for q in(4,12,20):
                if q not in ports and r['built'].get('port',0)>=q:ports[q]=t//1000
            if t<=1200000:
                eng=(r['hand'].get('stats') or {}).get('built',eng) if r.get('hand') else eng
                if (r.get('fleet') or [0])[0]:
                    N+=600;x=r['bots'][0]>=20 and any(len(q)>5 and q[5] for q in r['late'] or [])
                    idle+=600*x
        if k and k not in m:m[k]=t
    m['silo seen']=silo
    return n,m,c,idle//1000,N//1000,ports,eng,last//1000
def main():
    with cf.ProcessPoolExecutor(3) as ex:R=list(ex.map(read,sys.argv[1:]))
    print(f"{'':26s}"+''.join(f'{r[0]:>16s}' for r in R))
    for k in ['silo seen']+KEY:print(f'{k:26s}'+''.join(f"{r[1][k]/1000 if r[1].get(k) else float('nan'):16.1f}" for r in R))
    for t,f in(('camps up/pitched',lambda r:f"{r[2]['up']}/{r[2]['pitched']}"),('idle by open work',lambda r:f'{r[3]}/{r[4]}'),('ports 4/12/20',lambda r:'/'.join(str(r[5].get(q,'-')) for q in(4,12,20))),('engineer built 1.2M',lambda r:r[6]),('last tick',lambda r:r[7])):print(f'{t:26s}'+''.join(f'{str(f(r)):>16s}' for r in R))
if __name__=='__main__':main()
