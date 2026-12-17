import base64, json, struct, unittest
import numpy as np
from r21_d8_vector_ingest import Sink, VectorSink, payloads, ROW

def body(records):
    return json.dumps({"resourceLogs":[{"scopeLogs":[{"logRecords":records}]}]}).encode()

def record(i):
    return {"body":{"bytesValue":base64.b64encode(struct.pack("<I",i)+bytes(ROW-4)).decode()}}

class VectorSinkTests(unittest.TestCase):
    def test_equal_input_and_out_of_order(self):
        rng=np.random.default_rng(42)
        token=rng.integers(0,1000,(51,24),dtype=np.int16)
        times=rng.integers(0,2**40,(51,24),dtype=np.int64)
        a,b=Sink(51),VectorSink(51)
        for payload in reversed(payloads(token,times,7)):
            a.accept(payload);b.accept(payload)
        for obj in (a,b):
            self.assertTrue(obj.seen.all())
            np.testing.assert_array_equal(token,obj.token)
            np.testing.assert_array_equal(times,obj.times)
        self.assertEqual(a.requests,b.requests)
        self.assertEqual(a.bytes,b.bytes)

    def test_reject_duplicate_in_batch(self):
        for cls in (Sink,VectorSink):
            with self.assertRaises(ValueError):cls(2).accept(body([record(0),record(0)]))
    def test_reject_duplicate_across_batches(self):
        for cls in (Sink,VectorSink):
            obj=cls(2);obj.accept(body([record(0)]))
            with self.assertRaises(ValueError):obj.accept(body([record(0)]))
    def test_reject_out_of_range(self):
        for cls in (Sink,VectorSink):
            with self.assertRaises(ValueError):cls(2).accept(body([record(2)]))
    def test_reject_short_or_bad_base64(self):
        for cls in (Sink,VectorSink):
            for bad in ("@@@", "AA=="):
                with self.assertRaises(ValueError):cls(2).accept(body([{"body":{"bytesValue":bad}}]))
    def test_vector_rejects_batch_before_mutation(self):
        obj=VectorSink(2)
        with self.assertRaises(ValueError):obj.accept(body([record(0),record(2)]))
        self.assertFalse(obj.seen.any())
if __name__=="__main__":unittest.main()
