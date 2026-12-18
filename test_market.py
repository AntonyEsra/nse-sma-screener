import unittest
import numpy as np
from market import analyse, simulate

class Tests(unittest.TestCase):
    bars = [(i,i+1,i-1,i+.5,500000) for i in range(100,145)]
    key = ('ABC','EQ','INE123')

    def test_plans(self):
        r = analyse(self.key,self.bars)
        for k in ['swing','day']:
            p = r[k]
            self.assertLess(p['stop'],p['entry'])
            self.assertLess(p['entry'],p['target'])
            cost = .002*p['entry']
            self.assertAlmostEqual(p['rr'],(p['target']-p['entry']-cost)/(p['entry']-p['stop']+cost),2)
            self.assertAlmostEqual(sum(p['mc']),100,delta=.11)
        self.assertEqual(r,analyse(self.key,self.bars))

    def test_filters(self):
        for series in ['BE','SM','ST','SZ','BZ']:
            self.assertNotIn('day',analyse(('ABC',series,'INE'),self.bars))
        self.assertNotIn('swing',analyse(self.key,self.bars[:-1]+[None]))
        self.assertNotIn('day',analyse(self.key,self.bars[:-1]+[(10,11,9,10,500000)]))

    def test_tie(self):
        self.assertEqual(simulate(np.array([[100,110,90,100,1]]*45),1,1,100,95,105),[0,100,0])
