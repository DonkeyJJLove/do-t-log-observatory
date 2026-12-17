"""Exact finite empirical joint-observation planning for defensive investigations.

Development only. No independence assumption and no probability approximation.
Both engines use the same compressed finite contingency table, integer losses,
hard source-read budget and canonical state. The bitset engine represents class
multiplicities in bitplanes, so popcount computes exact weighted counts.
"""
from __future__ import annotations

from collections import defaultdict
from functools import lru_cache
import numpy as np
import time

class PlanningTimeout(Exception):
    """An incomplete policy is never returned."""


def compress(x,y):
    x=np.asarray(x);y=np.asarray(y)
    if x.ndim!=2 or len(x)==0 or len(x)!=len(y) or x.shape[1]>20:
        raise ValueError("invalid calibration table")
    if not np.all(np.isin(x,[0,1,2])) or not np.all(np.isin(y,[0,1])):
        raise ValueError("only explicit 0,1,unavailable(2) and binary labels accepted")
    x=x.astype(np.int8);y=y.astype(np.int8)
    rows,inv=np.unique(x,axis=0,return_inverse=True)
    weights=np.zeros((len(rows),2),dtype=np.int64)
    np.add.at(weights,(inv,y),1)
    return rows,weights


def bitmask(values):
    values=np.asarray(values,dtype=np.uint8)
    return int.from_bytes(np.packbits(values,bitorder="little").tobytes(),"little")


class JointModel:
    def __init__(self,x,y,engine):
        self.rows,self.weights=compress(x,y)
        self.n,self.k=self.rows.shape
        self.engine=engine
        self.full=(1<<self.n)-1
        self.outcomes=tuple(tuple(bitmask(self.rows[:,j]==o) for o in range(3)) for j in range(self.k))
        if engine=="bitplane":
            planes=[]
            for col in range(2):
                counts=self.weights[:,col]
                planes.append(tuple(bitmask((counts>>b)&1) for b in range(int(counts.max()).bit_length())))
            self.planes=tuple(planes)
        elif engine=="grouped_numpy":
            self.byte_width=(self.n+7)//8
        else:raise ValueError("unknown engine")

    def counts_uncached(self,mask):
        if self.engine=="bitplane":
            return tuple(sum((mask & plane).bit_count()<<b for b,plane in enumerate(planes))
                         for planes in self.planes)
        else:
            # Strong grouped exact baseline: vectorized sums over unique rows;
            # same mask intersection transitions and memoization as candidate.
            b=mask.to_bytes(self.byte_width,"little")
            active=np.unpackbits(np.frombuffer(b,dtype=np.uint8),bitorder="little")[:self.n].astype(bool)
            return tuple(int(v) for v in self.weights[active].sum(axis=0))

    def solve(self,*,available,budget,costs,allowed_error_pct=15,probe_price=0,loss_scale=1,deadline_ns=None):
        """Return the exact plan minimizing integer weighted errors/abstentions.

        The abstention loss is allowed_error_pct / 100 of an error; probes
        contribute probe_price / 100 of an error per logical source cost unit.
        No repeated source and no source whose cost exceeds remaining budget.
        All probability mass is empirical multiplicity on training patterns.
        """
        available=int(available)
        if available<0 or available>>self.k or len(costs)!=self.k or not all(type(c)==int and c>0 for c in costs):
            raise ValueError("bad costs or availability")
        if type(budget)!=int or budget<0 or not 0<=allowed_error_pct<=100 or type(probe_price)!=int or probe_price<0 or type(loss_scale)!=int or loss_scale<=0:
            raise ValueError("bad budget or loss")
        outcomes=self.outcomes; calls=0

        @lru_cache(maxsize=None)
        def counts(mask):
            return self.counts_uncached(mask)

        @lru_cache(maxsize=None)
        def opt(mask,unused,left):
            nonlocal calls
            calls+=1
            if deadline_ns is not None and time.process_time_ns()>=deadline_ns:
                raise PlanningTimeout()
            n0,n1=counts(mask);mass=n0+n1
            # Tie order deliberately identical: abstain, negative, positive.
            terminal=min((loss_scale*allowed_error_pct*mass,0),(loss_scale*100*n1,1),(loss_scale*100*n0,2))
            best,action=terminal;choice=-1
            remaining=unused
            while remaining:
                b=remaining&-remaining;remaining^=b;j=b.bit_length()-1;c=costs[j]
                if c>left:continue
                total=mass*c*probe_price
                for out in outcomes[j]:
                    sub=mask&out
                    if sub:
                        total+=opt(sub,unused^b,left-c)[0]
                        # All future losses are nonnegative; stable tie rule
                        # keeps current best. This pruning is shared by arms.
                        if total>=best:break
                if total<best:
                    best=total;choice=j
            return best,action,choice

        value,action,probe=opt(self.full,available,budget)
        # Materialize only the winning tree; absent training support abstains.
        def tree(mask,unused,left):
            if not mask:return ("decision","abstain")
            _,action,probe=opt(mask,unused,left)
            if probe<0:return ("decision",("abstain",0,1)[action])
            return ("probe",probe,tuple(tree(mask&m,unused^(1<<probe),left-costs[probe])
                                       for m in outcomes[probe]))
        plan=tree(self.full,available,budget)
        return {"value":value,"plan":plan,"states":calls,"count_states":counts.cache_info().currsize,
                "patterns":self.n,"training_rows":int(self.weights.sum())}

class ReusablePlanner:
    """Identical exact DP, retaining only completed subproblems across requests.

    Cache is scoped to one immutable joint model and frozen costs/loss. A new
    model revision must create a new planner: no stale posterior reuse.
    """
    def __init__(self,model,*,costs,allowed_error_pct=10,probe_price=0,loss_scale=1):
        self.model=model;self.costs=tuple(costs);self.err=allowed_error_pct;self.price=probe_price;self.scale=loss_scale
        if len(costs)!=model.k or not all(type(c)==int and c>0 for c in costs):
            raise ValueError("invalid cost vector")
        if type(allowed_error_pct)!=int or not 0<=allowed_error_pct<=100 or type(probe_price)!=int or probe_price<0 or type(loss_scale)!=int or loss_scale<=0:
            raise ValueError("invalid loss")
        self.count_cache={};self.opt_cache={};self.deadline=None
    def _check(self):
        if self.deadline is not None and time.process_time_ns()>=self.deadline:raise PlanningTimeout()
    def counts(self,mask):
        v=self.count_cache.get(mask)
        if v is None:
            v=self.model.counts_uncached(mask);self.count_cache[mask]=v
        return v
    def opt(self,mask,unused,left):
        key=(mask,unused,left)
        cached=self.opt_cache.get(key)
        if cached is not None:return cached
        self._check()
        n0,n1=self.counts(mask);mass=n0+n1
        best,action=min((self.scale*self.err*mass,0),(self.scale*100*n1,1),(self.scale*100*n0,2));choice=-1
        remaining=unused
        while remaining:
            b=remaining&-remaining;remaining^=b;j=b.bit_length()-1;c=self.costs[j]
            if c>left:continue
            total=mass*c*self.price
            for out in self.model.outcomes[j]:
                sub=mask&out
                if sub:
                    total+=self.opt(sub,unused^b,left-c)[0]
                    if total>=best:break
            if total<best:best=total;choice=j
        value=(best,action,choice)
        self.opt_cache[key]=value
        return value
    def solve(self,available,budget,deadline_ns=None):
        if type(available)!=int or available<0 or available>>self.model.k or type(budget)!=int or budget<0:
            raise ValueError("bad availability/budget")
        self.deadline=deadline_ns
        try:
            self._check()
            v=self.opt(self.model.full,available,budget)
            def tree(mask,unused,left):
                self._check()
                if not mask:return ("decision","abstain")
                _,action,j=self.opt(mask,unused,left)
                if j<0:return ("decision",("abstain",0,1)[action])
                return ("probe",j,tuple(tree(mask&m,unused^(1<<j),left-self.costs[j]) for m in self.model.outcomes[j]))
            plan=tree(self.model.full,available,budget)
            return {"value":v[0],"plan":plan}
        finally:self.deadline=None

class QuotientPlanner(ReusablePlanner):
    """Exact quotient by conditional probe partitions, scoped to current support.

    Drops deterministic and unaffordable probes, plus a later probe if an
    earlier probe of no greater cost partitions the current empirical support
    into the same nonempty cells. Restricting support preserves equivalence.
    The stable original tie rule is preserved (only earlier probes dominate).
    """
    def __init__(self,model,**kwargs):
        super().__init__(model,**kwargs)
        if self.price<=0:raise ValueError("quotient requires positive source-cost tie-break")
        self.partition_cache={};self.normal_cache={}
    def _partitions(self,mask):
        q=self.partition_cache.get(mask)
        if q is None:
            q=tuple(tuple(sorted(c for o in obs if (c:=mask&o))) for obs in self.model.outcomes)
            self.partition_cache[mask]=q
        return q
    def normalize(self,mask,unused,left):
        key=(mask,unused,left)
        cached=self.normal_cache.get(key)
        if cached is not None:return cached
        self._check()
        q=self._partitions(mask);keep=0;cheapest={};remaining=unused
        while remaining:
            b=remaining&-remaining;remaining^=b;j=b.bit_length()-1;c=self.costs[j]
            part=q[j]
            if c>left or len(part)<=1:continue
            if part in cheapest and cheapest[part]<=c:continue
            cheapest[part]=c
            keep|=b
        self.normal_cache[key]=keep
        return keep
    def opt(self,mask,unused,left):
        return super().opt(mask,self.normalize(mask,unused,left),left)
