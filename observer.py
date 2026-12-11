"""Portable log observer with class-conditional cycles and a bounded majority decision."""
from itertools import islice
import numpy as np

STOPS = (4,8,24)


def histogram(index, valid, size):
    rows = np.arange(len(index), dtype=np.int64)[:,None]
    bins = (rows*size + index)[valid]
    return np.bincount(bins,minlength=len(rows)*size).reshape(len(rows),size)


def lenses(token, time):
    """Inputs contain only the available prefix; 0 codes are padding."""
    present = token>0
    code = np.maximum(0,token.astype(np.int64)-1)
    action = code//128
    width = token.shape[1]
    observed = present.sum(axis=1)
    a = np.column_stack((histogram(action,present,16),histogram(code%32,present,32)))/width
    valid = present[:,1:] & present[:,:-1]
    dt = np.diff(time,axis=1)
    gap_bin = np.searchsorted([0,1,10,100,1000,10000,60000,600000],dt,side="left")
    duration = time[np.arange(len(token)),np.maximum(0,observed-1)]-time[:,0]
    b = np.column_stack((histogram(gap_bin,valid,9)/width,observed/width,
                         np.log1p(np.clip(duration,0,86400000))/18))
    transitions = (code[:,:-1]*31 + code[:,1:])%32
    c = histogram(transitions,valid,32)/width
    return a,b,c


def ridge(source,target):
    x = np.column_stack((source,np.ones(len(source))))
    penalty = np.eye(x.shape[1])*10.
    penalty[-1,-1]=0.
    return np.linalg.solve(x.T@x + penalty, x.T@target)


def maps_for(views,y):
    result = []
    for label in (0,1):
        sel = y==label
        if not sel.any():
            raise ValueError(f"No training reference for class {label}")
        a,b,c = (x[sel] for x in views)
        result.append([ridge(a,b),ridge(b,c),ridge(c,a)])
    return result


def affine(x,weights):
    return x@weights[:-1] + weights[-1]


def design(views,maps):
    a,b,c=views
    parts=[a,b,c]
    for ab,bc,ca in maps:
        b_hat=affine(a,ab)
        direct=(b_hat-b,affine(b,bc)-c,affine(c,ca)-a)
        closure=affine(affine(b_hat,bc),ca)-a
        parts.extend(np.mean(np.abs(delta),axis=1) for delta in (*direct,closure))
    return np.column_stack(parts)


def pack_tree(model):
    t=model.tree_
    if list(model.classes_) != [0,1]:
        raise ValueError("Both classes required for training")
    values=t.value[:,0]
    return dict(feature=t.feature.tolist(),cut=t.threshold.tolist(),left=t.children_left.tolist(),
                right=t.children_right.tolist(),prob=(values[:,1]/values.sum(1)).tolist())


class Observer:
    def __init__(self,state):
        self.state=state
        self.maps=[[tuple(np.asarray(w) for w in cls) for cls in h["maps"]] for h in state["heads"]]
        self.trees=[{k:np.asarray(v) for k,v in h["tree"].items()} for h in state["heads"]]

    def probability(self,stage,token,time):
        x=design(lenses(token,time),self.maps[stage]).astype(np.float32)
        t=self.trees[stage]
        node=np.zeros(len(x),dtype=int)
        while True:
            active=np.flatnonzero(t["left"][node]!=-1)
            if not len(active):
                break
            pos=node[active]
            go_left=x[active,t["feature"][pos]]<=t["cut"][pos]
            node[active]=np.where(go_left,t["left"][pos],t["right"][pos])
        return t["prob"][node]

    def vote(self,stage,codes,times):
        return self.probability(stage,codes,times)>=self.state["threshold"]

    def stream(self, events):
        """One unit, iterator of (milliseconds, code). No request for an unused suffix."""
        source=iter(events)
        prefix=[]
        votes=[]
        for stage,stop in enumerate(STOPS):
            prefix.extend(islice(source,stop-len(prefix)))
            if not prefix:
                raise ValueError("Empty logging unit")
            times=np.zeros((1,stop),dtype=np.int64)
            codes=np.zeros((1,stop),dtype=np.int16)
            ts,values=zip(*prefix)
            times[0,:len(ts)]=ts
            codes[0,:len(ts)]=values
            votes.append(int(self.vote(stage,codes,times)[0]))
            if stage==1 and votes[0]==votes[1]:
                break
        return dict(decision=int(sum(votes)*2>len(votes)),votes=votes,read=len(prefix))
