# Path: forge/probes/robots/path.py | Purpose: Read-only analysis for the robot experiments; see README.md here.
# path.py ISLANDS.tsv: chains of port sites from the pad to a field of 3M scrap, for several link lengths and free room around a port
import sys,json
import numpy as np
def total(a,lo,hi):
    b=np.pad(a.astype(np.int64),((lo+1,hi),(lo+1,hi))).cumsum(0).cumsum(1);k=lo+hi+1
    return b[k:,k:]-b[:-k,k:]-b[k:,:-k]+b[:-k,:-k]
def dil(a,r):return total(a,r,r)>0
with open(sys.argv[1]) as h:
    head=json.loads(next(h));R=head['r'];d=np.loadtxt(h,dtype=np.int64)
dry=np.zeros((2*R,2*R),bool);ore=np.zeros((2*R,2*R),np.int64);dry[d[:,0]+R,d[:,1]+R]=1;ore[d[:,0]+R,d[:,1]+R]=d[:,2]
px,py=int(head['pad']['x'])+R,int(head['pad']['y'])+R;near=total(ore,25,25)
for room in(2,4,6):
    ok=total(dry,room,room-1)==4*room*room
    for link in(44,47,49,50):
        s=np.zeros_like(dry);s[px-20:px+21,py-20:py+21]=1;L=[s&ok]
        while not (L[-1]&(near>=3e6)).any():
            t=(dil(L[-1],link)&ok)|L[-1]
            if (t==L[-1]).all():break
            L.append(t)
        q=np.argwhere(L[-1]&(near>=3e6))
        if not len(q):print(f'room {room} link {link}: none');continue
        p=q[near[tuple(q.T)].argmax()];path=[p]
        for lay in L[-2::-1]:
            c=np.argwhere(lay);c=c[(abs(c-p)<=link).all(1)];p=c[np.hypot(c[:,0]-px,c[:,1]-py).argmin()];path.append(p)
        print(f'room {room} link {link}:',[tuple(int(v)-R for v in p) for p in path[::-1]],int(near[tuple(path[0])]))
print(head['pad'])
