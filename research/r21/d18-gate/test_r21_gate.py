"""Synthetic gate unit fixtures only. Never publish as qualification data."""
import copy,unittest,hashlib
import r21_gate as g
from pathlib import Path
import numpy as np
import scipy
from manifest_validator import validate_manifest,ARMS,BUDGET_KEYS

def make_bundle(n=500):
    ids={s:[s+"-"+str(i) for i in range(10 if s=="development" else n)] for s in ("development","validation","final")}
    unit={"units":[{"id":i,"split":s,"cluster_id":"cluster-"+i,"input_sha256":g.digest(i),"sequence_sha256":g.digest("seq-"+i)} for s,l in ids.items() for i in l]}
    sha=lambda s:g.digest(s)
    grouping=sha("group")
    arms={a:{"repository":"fixture/"+a,"commit":"a"*40,"entrypoint":"fixture","config_sha256":sha("config-"+a),
             "image_digest":"sha256:"+sha("image-"+a),"input_grouping_sha256":grouping} for a in ARMS}
    m={
        "schema_version":1,
        "protocol":{"version":"0.3","path":"synthetic-fixture-only","sha256":sha("protocol")},
        "source":{"repository":"fixture","commit":"b"*40,"tree_sha256":sha("tree")},
        "dataset":{**{s:{"ids":l} for s,l in ids.items()},"checksums":{r["id"]:r["input_sha256"] for r in unit["units"]},
                    "grouping":{"unit_definition":"synthetic test fixture, not scientific independent data","event_schema_sha256":sha("schema"),
                    "sequence_construction_sha256":grouping,"boundary_rule_sha256":sha("boundary"),"temporal_order_rule_sha256":sha("order"),
                    "dependence_cluster_rule_sha256":sha("cluster"),"split_exclusivity_evidence_sha256":g.digest(unit)},
                    "label_arbiter":{"name":"fixture","method":"synthetic-unit-test-only","isolated_from_decision_system":True,
                                     "separation_evidence_sha256":sha("separation")}},
        "splits":{"random_seeds":{"development":1,"validation":2,"final":3}},
        "execution":{"order_seed":42,"ordering_rule":"fixture order","deadline_seconds":1,"exclusion_rules":["none"],"exclusion_log_location":"fixture"},
        "competitor":{"selected_on_validation":"grouped_planner","validation_summary_sha256":sha("pending"),
                      "validation_metrics":{},"tie_breaker":"higher_correct_share_then_lexical"},
        "criteria":{"minimum_effect_pp":10,"one_sided_alpha":.01,"fpr_upper_99":.03,"fnr_upper_99":.10,"error_deterioration_pp":.01},
        "budget":{"unit":"session","per_session_caps":{k:10 for k in BUDGET_KEYS}},
        "arms":arms,
        "statistics":{"implementation":"r21_gate.py","version":scipy.__version__,"mcnemar_method":"exact_one_sided",
                      "bootstrap_method":"clustered_BCa_session_level","bootstrap_replicates":50000,"bootstrap_seed":20261217,
                      "gate_sha256":g.file_sha(Path(g.__file__)),"validator_sha256":g.file_sha(Path(g.manifest_validator.__file__))},
        "otel":{"version":"v0.167.0","image_digest":"fixture/otel@sha256:"+sha("otel"),"receiver_config_sha256":sha("receiver"),
                "processor_config_sha256":sha("processor"),"exporter_config_sha256":sha("exporter"),"decision_recipient":"fixture",
                "decision_recipient_config_sha256":sha("recipient")},
        "freeze":{"frozen_at_utc":"2026-12-17T00:00:00Z","operator":"fixture"}
    }
    emap={}
    for i in [r["id"] for r in unit["units"]]:
        for data in (i,"seq-"+i):emap[g.digest(data)]=g.canonical(data)
    emap[g.digest("separation")]=g.canonical("separation")
    artifact_hash=lambda sha:hashlib.sha256(emap[sha]).hexdigest()
    raw=b"synthetic fixture only: not actual observations";raw_sha=hashlib.sha256(raw).hexdigest();emap[raw_sha]=raw
    def add_measurement(row):
        e={"id":row["id"],"arm":row["arm"],"resources":row["resources"],"decision_seconds":row["decision_seconds"],
           "scope":"synthetic test only","raw_artifact_sha256":raw_sha}
        h=g.digest(e);emap[h]=g.canonical(e);row["measurement_evidence_sha256"]=h
    mapping={r["id"]:r for r in unit["units"]}
    def phase(s):
        pred={"split":s,"records":[]};labels={"split":s,"labels":{}}
        for i,sid in enumerate(ids[s]):
            y=i%2;labels["labels"][sid]=y
            for arm in ARMS:
                # Validation grouped wins over Collector, final candidate has
                # complete decisions; other arms abstain on known unit subsets.
                cut={"grouped_planner":n*4//5,"otel_full_path":n*7//10,"cycler_no_reinvestment":n*3//5,"r21_reinvestment":n}[arm]
                if i<cut:dec,ts=y,.5
                else:dec,ts=None,None
                row={"id":sid,"arm":arm,**{k:mapping[sid][k] for k in ("cluster_id","input_sha256","sequence_sha256")},
                     **{k:arms[arm][k] for k in ("input_grouping_sha256","config_sha256","image_digest","commit")},
                     "decision":dec,"decision_seconds":ts,"resources":{k:1 for k in BUDGET_KEYS}}
                add_measurement(row);pred["records"].append(row)
        return pred,labels
    vp,vl=phase("validation");fp,fl=phase("final")
    checked,v_ids=g.check_bundle(m,mapping,vp,vl,"validation",emap.__getitem__,artifact_hash)
    sm={a:g.summarize(checked,v_ids,a) for a in ARMS};pin=g.summary_pin(m,sm,vp,vl)
    m["competitor"]["validation_metrics"]=pin["validation_metrics"]
    m["competitor"]["validation_summary_sha256"]=g.digest(pin)
    m["freeze"]["manifest_sha256"]=g.digest(m)
    custody=b"synthetic fixture custody stub, not external evidence"
    c={"manifest_sha256":m["freeze"]["manifest_sha256"],"final_predictions_sha256":g.digest(fp),
       "final_labels_sha256":g.digest(fl),"predictions_sealed_at_utc":"2026-12-17T01:00:00Z",
       "labels_released_at_utc":"2026-12-17T02:00:00Z","custody_audit_sha256":hashlib.sha256(custody).hexdigest()}
    return [m,unit,vp,vl,fp,fl,c,custody,emap.__getitem__,artifact_hash],add_measurement

class GateTests(unittest.TestCase):
    def setUp(self):self.bundle,self.update_measurement=make_bundle()
    def test_synthetic_numerical_pass_needs_review(self):
        r=g.evaluate(*self.bundle)
        self.assertEqual(r["status"],"NUMERICAL_PASS_REQUIRES_INDEPENDENT_REVIEW")
        self.assertEqual(r["selected_competitor"],"grouped_planner");self.assertAlmostEqual(r["primary"]["difference_pp"],20)
        self.assertTrue(all(r["gates"].values()))
    def test_budget_overrun_blocks(self):
        row=next(r for r in self.bundle[4]["records"] if r["arm"]==g.CANDIDATE)
        row["resources"]["network_bytes"]=11;self.update_measurement(row);self.bundle[6]["final_predictions_sha256"]=g.digest(self.bundle[4])
        r=g.evaluate(*self.bundle);self.assertFalse(r["gates"]["candidate_budget"]);self.assertEqual(r["final"][g.CANDIDATE]["correct"],499)
    def test_grouping_conflict(self):
        self.bundle[4]["records"][0]["sequence_sha256"]="0"*64;self.bundle[6]["final_predictions_sha256"]=g.digest(self.bundle[4])
        with self.assertRaisesRegex(ValueError,"paired input"):g.evaluate(*self.bundle)
    def test_missing_arm_row(self):
        self.bundle[4]["records"].pop();self.bundle[6]["final_predictions_sha256"]=g.digest(self.bundle[4])
        with self.assertRaisesRegex(ValueError,"missing paired"):g.evaluate(*self.bundle)
    def test_disclosure_order(self):
        self.bundle[6]["labels_released_at_utc"]="2026-12-17T00:30:00Z"
        with self.assertRaisesRegex(ValueError,"chronology"):g.evaluate(*self.bundle)
    def test_no_silent_exclusion(self):
        self.bundle[5]["labels"].pop("final-499");self.bundle[6]["final_labels_sha256"]=g.digest(self.bundle[5])
        with self.assertRaisesRegex(ValueError,"labels not exactly"):g.evaluate(*self.bundle)
    def test_missing_measurement(self):
        old=self.bundle[-2];bad=self.bundle[4]["records"][0]["measurement_evidence_sha256"]
        self.bundle[-2]=lambda sha: (_ for _ in ()).throw(FileNotFoundError(sha)) if sha==bad else old(sha)
        with self.assertRaises(FileNotFoundError):g.evaluate(*self.bundle)
    def test_tampered_measurement(self):
        old=self.bundle[-2];bad=self.bundle[4]["records"][0]["measurement_evidence_sha256"]
        self.bundle[-2]=lambda sha:b"tampered" if sha==bad else old(sha)
        with self.assertRaisesRegex(ValueError,"measurement evidence hash mismatch"):g.evaluate(*self.bundle)
    def test_ceilings(self):
        self.assertGreater(g.upper_zero_or_binomial(0,400),.01)
        self.assertGreater(g.upper_zero_or_binomial(0,458),.01)
        self.assertLessEqual(g.upper_zero_or_binomial(0,459),.01)
        self.assertGreater(g.upper_zero_or_binomial(0,151),.03)
        self.assertLessEqual(g.upper_zero_or_binomial(0,152),.03)
        self.assertIsNone(g.upper_zero_or_binomial(0,0))
    def test_paired_tie(self):
        r=g.paired_stats(0,0,500,42);self.assertFalse(r["effect_pass"]);self.assertFalse(r["bca_pass"]);self.assertEqual(r["mcnemar_exact_one_sided_p"],1)
    def test_400_is_insufficient_for_conservative_deterioration(self):
        bundle,_=make_bundle(400)
        r=g.evaluate(*bundle)
        self.assertTrue(r["gates"]["effect_pass"])
        self.assertFalse(r["gates"]["error_deterioration_pass"])
        self.assertEqual(r["status"],"NUMERICAL_FAIL_OR_INCONCLUSIVE")
    def test_late_decision_counted_as_failure(self):
        row=next(r for r in self.bundle[4]["records"] if r["arm"]==g.CANDIDATE)
        row["decision_seconds"]=2;row["resources"]["wall_seconds"]=3;self.update_measurement(row)
        self.bundle[6]["final_predictions_sha256"]=g.digest(self.bundle[4])
        r=g.evaluate(*self.bundle)
        self.assertEqual(r["final"][g.CANDIDATE]["correct"],499)
        self.assertEqual(r["final"][g.CANDIDATE]["late_decisions"],1)
    def test_missing_input_artifact(self):
        bad=self.bundle[1]["units"][0]["input_sha256"];old=self.bundle[-1]
        self.bundle[-1]=lambda sha: (_ for _ in ()).throw(FileNotFoundError(sha)) if sha==bad else old(sha)
        with self.assertRaises(FileNotFoundError):g.evaluate(*self.bundle)
    def test_repeated_cluster_blocked(self):
        self.bundle[1]["units"][1]["cluster_id"]=self.bundle[1]["units"][0]["cluster_id"]
        self.bundle[0]["dataset"]["grouping"]["split_exclusivity_evidence_sha256"]=g.digest(self.bundle[1])
        self.bundle[0]["freeze"].pop("manifest_sha256");self.bundle[0]["freeze"]["manifest_sha256"]=g.digest(self.bundle[0])
        with self.assertRaisesRegex(ValueError,"cluster reuse"):g.evaluate(*self.bundle)
    def test_weaker_competitor_blocked(self):
        self.bundle[0]["competitor"]["selected_on_validation"]="otel_full_path"
        self.bundle[0]["freeze"].pop("manifest_sha256");self.bundle[0]["freeze"]["manifest_sha256"]=g.digest(self.bundle[0])
        r=g.evaluate(*self.bundle);self.assertIn("competitor_is_not_best_eligible_validation_baseline",r["blockers"])
if __name__=="__main__":unittest.main()
