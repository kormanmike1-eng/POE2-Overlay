import unittest
from fractions import Fraction
from currency_engine import BASE,graph,scan,trade
class EngineTests(unittest.TestCase):
    def test_example(self):
        d,e,c=BASE;i='Chance'
        edges={(d,i):(Fraction(16),10,160),(i,e):(Fraction(900,16),160,9000),(d,e):(Fraction(450),10,4500)}
        r=scan(edges,1,50,(d,))[0]
        self.assertEqual(r['roi'],100)
        self.assertEqual(r['profit'],450)
    def test_rounding(self):
        self.assertEqual(trade((Fraction(3,2),100,100),3),(3,4))
    def test_league(self):
        d,e,c=BASE
        m={'league':'A','market_pair':[d,e],'volume_traded':{d:2,e:900}}
        self.assertFalse(graph([m],'B'))
        self.assertEqual(graph([m],'A')[d,e][0],450)
        self.assertEqual(graph([m],'A')[e,d][0],Fraction(1,450))
if __name__=='__main__':unittest.main()
