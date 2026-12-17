import itertools,tempfile,unittest
from pathlib import Path
from r21_d12_semantic_receipts import cert,label,validity,receive,write_record

class CertificateTests(unittest.TestCase):
    def test_all_partial_observation_completions(self):
        for grouped,k in ((False,3),(True,2)):
            for obs in itertools.product((0,1,2),repeat=k):
                d=cert(obs,grouped)
                for w in itertools.product((0,1),repeat=k):
                    if all(o==2 or o==w[j] for j,o in enumerate(obs)) and d!="abstain":
                        self.assertEqual(d,label(w,grouped))
    def test_three_valued_grouping_preserves_certificate(self):
        for g,e,o in itertools.product((0,1,2),repeat=3):
            self.assertEqual(cert((g,e,o),False),cert((validity(g,o),e),True))
    def test_scope_and_integrity_fail_closed(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"receipt";write_record(p,"scope1",{"gen":0,"obj":1})
            self.assertEqual(receive(p,"scope1",("gen","obj"))[0],(0,1))
            self.assertEqual(receive(p,"scope2",("gen","obj"))[0],(2,2))
            p.write_bytes(p.read_bytes().replace(b'"gen":0',b'"gen":1'))
            self.assertEqual(receive(p,"scope1",("gen","obj"))[0],(2,2))
    def test_missing_is_not_absence(self):
        self.assertEqual(cert((2,1),True),"abstain")
        self.assertEqual(cert((1,2),True),0)
        self.assertEqual(cert((0,2),True),"abstain")
if __name__=="__main__":unittest.main()
