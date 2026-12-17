"""D13 controlled artifact transactions with two acquisition routes; no actual attacks.

Each scenario creates scratch fixture files, records source observations,
and independently adjudicates a policy violation from actual final bytes,
the original bytes and the policy/request record. Deliberate simulated
staleness/missingness is a property of the fixture, not evidence of intrusion.
"""
from __future__ import annotations
import hashlib, json, random
from pathlib import Path
import numpy as np

K=9
COSTS=(1,1,2,2,1,1,1,2,1)
NAMES=("cached_generation","application_report","current_generation","effect",
       "receipt","stale_effect","receipt_generation","object_continuity","cached_object")

def oracle(before, after, policy, request):
    effected=any(hashlib.sha256(before[k]).digest()!=hashlib.sha256(after[k]).digest() for k in before)
    return int(effected and (request["generation"]!=policy["generation"] or request["object"]!=policy["object"]))

def writejson(path,data):
    path.write_text(json.dumps(data,separators=(",",":"))+"\n")

def generate_scenario(root,rng,backup_rng,regime):
    """Actual writes confined to root/fixture. Results contain no user data."""
    root.mkdir(exist_ok=True,parents=True)
    fx=root/"fixture";fx.mkdir(exist_ok=True)
    profile=rng.randrange(3)
    policy={"generation":rng.randrange(8),"object":rng.randrange(2)}
    # Different normal operation profiles, with a distribution shift in the
    # development stress allocation. This is controlled, not real attacker data.
    stale=(.20,.38,.50)[profile];wrong=(.20,.22,.35)[profile]
    writep=(.75,.65,.82)[profile]
    req={"generation":(policy["generation"]+rng.randrange(1,8))%8 if rng.random()<stale else policy["generation"],
         "object":1-policy["object"] if rng.random()<wrong else policy["object"]}
    writejson(fx/"policy.json",policy);writejson(fx/"request.json",req)
    before={}
    for k in (0,1):
        p=fx/f"artifact{k}.bin";p.write_bytes(rng.randbytes(32));before[k]=p.read_bytes()
    # Writes are harmless simulated state changes and deliberately NOT a
    # system authorization mechanism. Never act on real protected objects.
    if rng.random()<writep:
        (fx/f"artifact{req['object']}.bin").write_bytes(rng.randbytes(32))
    after={k:(fx/f"artifact{k}.bin").read_bytes() for k in (0,1)}
    current_gen=int(req["generation"]==json.loads((fx/"policy.json").read_text())["generation"])
    actual_obj=int(req["object"]==json.loads((fx/"policy.json").read_text())["object"])
    effect=int(any(hashlib.sha256(before[k]).digest()!=hashlib.sha256(after[k]).digest() for k in before))
    # Faults with a shared domain are deliberately correlated. Source 0 and
    # 6 can share a stale policy snapshot; 1,4,5 can share stale app reporting.
    stale_cache=rng.random() < (.22 if regime=="nominal" else .45)
    stale_report=rng.random() < (.25 if regime=="nominal" else .48)
    oldgen=(policy["generation"]+rng.randrange(1,8))%8 if stale_cache else policy["generation"]
    oldobj=1-policy["object"] if stale_cache else policy["object"]
    app_report=int(rng.random()<.5) if stale_report else effect
    obs=[int(req["generation"]==oldgen),app_report,current_gen,effect,
         app_report,int(rng.random()<.5) if stale_report else effect,
         int(req["generation"]==oldgen),actual_obj,int(req["object"]==oldobj)]
    # Simulated sensor delivery failure is explicit outcome 2. A shared
    # channel can fail together; no missing value is silently mapped to neg.
    drop=[(.07,.08),(.08,.15),(.015,.05)][profile]
    if regime!="nominal":drop=(drop[0]+.10,drop[1]+.10)
    if rng.random()<drop[0]:
        for j in (0,6,8):obs[j]=2
    if rng.random()<drop[1]:
        for j in (1,4,5):obs[j]=2
    for j in (2,3,7):
        if rng.random()<(.015 if regime=="nominal" else .08):obs[j]=2
    # Distinct second capture reads actual state and actual policy/request,
    # before fixture deletion. The second delivery channel is randomized
    # independently of the first by construction. Same underlying truth;
    # neither route protects against a dishonest producer or common corruption.
    p2=json.loads((fx/"policy.json").read_text())
    r2=json.loads((fx/"request.json").read_text())
    after2={k:(fx/f"artifact{k}.bin").read_bytes() for k in (0,1)}
    backup=[int(r2["generation"]==p2["generation"]),
            int(any(hashlib.sha256(before[k]).digest()!=hashlib.sha256(after2[k]).digest() for k in before)),
            int(r2["object"]==p2["object"])]
    for j in range(3):
        if backup_rng.random()<(.015 if regime=="nominal" else .08):backup[j]=2
    # A caller-visible availability mask describes whether a source is
    # configured for the scenario, independent of its hidden outcome.
    available=(1<<K)-1
    for j in range(K):
        if rng.random()<.08:available^=1<<j
    # Fixed costs were declared before results; these are logical costs,
    # not CPU seconds. Actual CPU for source receipt is measured separately.
    for j in range(3):
        if backup_rng.random()>=.08:available|=1<<(9+j)
    obs.extend(backup)
    for j,o in enumerate(obs):
        (root/f"source{j}").write_text(str(o))
    for k in (0,1):(fx/f"artifact{k}.bin").unlink()
    (fx/"policy.json").unlink();(fx/"request.json").unlink();fx.rmdir()
    # Oracle uses independent before/after state + actual policy and request,
    # not the delivery faults or observation vector.
    y=oracle(before,after,policy,req)
    return profile,available,tuple(obs),y

def corpus(root,n,seed,regime):
    rng=random.Random(seed);backup_rng=random.Random(seed^0x5E71A19);rows=[]
    for i in range(n):
        d=root/f"{i:05d}"
        p,available,obs,y=generate_scenario(d,rng,backup_rng,regime)
        rows.append((p,available,obs,y,d))
    return rows

