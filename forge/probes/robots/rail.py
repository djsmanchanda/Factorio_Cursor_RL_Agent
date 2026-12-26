# Path: forge/probes/robots/rail.py | Purpose: Read-only analysis for the robot experiments; see README.md here.
# rail.py RUN_DIR ...: can elevated rail reach the scrap? Supports (3x3) stand on land or shallow oil, never deep (without the late technology)
import sys,json
import numpy as np
A=sys.argv[1:]
exec(open(__file__.replace('rail','chain')).read().split('for f in sys.argv')[0])
for r in A:
    with open(r+'/script-output/islands.tsv') as h:
        head=json.loads(next(h));R=head['r'];d=np.loadtxt(h,dtype=np.int64)
    w=np.loadtxt(r+'/script-output/deep.tsv',dtype=np.int64)
    ore=np.zeros((2*R,2*R),np.int64);ore[d[:,0]+R,d[:,1]+R]=d[:,2];deep=np.zeros((2*R,2*R),bool)
    w=w[(w>=-R).all(1)&(w<R).all(1)];deep[w[:,0]+R,w[:,1]+R]=1
    ok=~dil(deep,1);px,py=int(head['pad']['x'])+R,int(head['pad']['y'])+R
    print(r.split('/')[-1],f'land {len(d)/4/R/R:.0%} shallow {1-(len(d)+deep.sum())/4/R/R:.0%} deep {deep.mean():.0%}')
    for hop in(1,10,20):
        s=np.zeros_like(ok);s[px-10:px+11,py-10:py+11]=1;s&=ok;n=0
        while 1:
            t=dil(s,hop)&ok
            if (t==s).all():break
            s=t;n+=1
        cov=dil(s,5);print(f'  gap between supports up to {hop}: reaches {ore[cov].sum()} scrap of {ore.sum()} ({ore[cov].sum()/ore.sum():.0%})')
