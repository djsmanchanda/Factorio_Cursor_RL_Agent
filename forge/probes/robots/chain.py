# Path: forge/probes/robots/chain.py | Purpose: Read-only analysis for the robot experiments; see README.md here.
# Can roboports be chained over land from the colony's pad to the scrap? chain.py ISLANDS.tsv ...  A port is 4x4 on dry land; networks join at 50 tiles centre to centre (square), robots build 55 out.
import sys,json
import numpy as np
def dil(a,r):
    # square dilation by r with running sums
    b=np.pad(a.astype(np.int32),((r+1,r),(r+1,r))).cumsum(0).cumsum(1);k=2*r+1
    return (b[k:,k:]-b[:-k,k:]-b[k:,:-k]+b[:-k,:-k])>0
def survey(f):
    with open(f) as h:
        head=json.loads(next(h));R=head['r'];d=np.loadtxt(h,dtype=np.int64)
    ore=np.zeros((2*R,2*R),np.int64);dry=np.zeros((2*R,2*R),bool)
    dry[d[:,0]+R,d[:,1]+R]=True;ore[d[:,0]+R,d[:,1]+R]=d[:,2]
    c=np.pad(dry.astype(np.int32),((1,0),(1,0))).cumsum(0).cumsum(1);ok=np.zeros_like(dry)
    ok[2:2*R-1,2:2*R-1]=(c[4:,4:]-c[:-4,4:]-c[4:,:-4]+c[:-4,:-4])[:2*R-3,:2*R-3]==16   # centre of a 4x4 at its third tile
    px,py=int(head['pad']['x'])+R,int(head['pad']['y'])+R
    seed=np.zeros_like(dry);seed[px-20:px+21,py-20:py+21]=True;seed&=ok
    def grow(link):
        s=seed.copy();n=0
        while True:
            t=dil(s,link)&ok
            if (t==s).all():return s,n
            s=t;n+=1
    print(f.split('/')[-3],'scrap in the window',ore.sum(),'land',dry.sum())
    for link in(50,55,60,70,80):
        s,n=grow(link);cov=dil(s,55)
        print(f'  link {link}: {n:2d} rounds, land for ports {s.sum()}, scrap within a port\'s building range {ore[cov].sum()} ({100*ore[cov].sum()//max(1,ore.sum())}%)')

if __name__ == "__main__":
    for f in sys.argv[1:]:
        survey(f)
