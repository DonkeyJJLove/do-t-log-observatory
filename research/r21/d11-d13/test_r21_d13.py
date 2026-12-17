import itertools
import unittest
from r21_d13_reinvestment import merge, encode, decoding, U
from r21_d12_semantic_receipts import cert

class ReinvestmentTests(unittest.TestCase):
    def test_roundtrip(self):
        for v in itertools.product(range(3),repeat=3):
            self.assertEqual(decoding(encode(v)),v)
            self.assertEqual(merge(U,v),v)
    def test_contradiction(self):
        self.assertIsNone(merge((0,2,2),(1,2,2)))
        self.assertIsNone(merge((2,0,2),(2,1,2)))
    def test_partition(self):
        for g,e,o in itertools.product(range(3),repeat=3):
            self.assertEqual(cert(merge((g,2,o),(2,e,2)),False),cert((g,e,o),False))
