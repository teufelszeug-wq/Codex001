import unittest
from course_record_grid_v070 import as_record,card_records,proportions
class TestRecordGrid(unittest.TestCase):
    def test_states(self):
        self.assertEqual(as_record([0,0,0,0],True),{'status':'ZERO','counts':[0,0,0,0],'total':0})
        self.assertIsNone(as_record([0,0,0,0],False)['total'])
        self.assertIsNone(as_record(None,True)['total'])
        self.assertEqual(as_record([1,0,1,3],True)['total'],5)
        for x in ([-1,0,0,0],[True,0,0,0],[1,2,3],['1',0,0,0]):
            with self.assertRaises(ValueError):as_record(x,True)
        self.assertEqual(proportions([1,0,1,3],500),[0,100,100,200,500])
    def test_field_and_record_basis(self):
        h=lambda n,b:{'number':n,'frame':min(n,8),'name':f'試験馬{n}','course_record_basis':b,'course':[1,0,1,3],'distance_record':[0,0,1,0],'official_current_pair_record':[0,0,0,0]}
        c={'horses':[h(i,'OFFICIAL_CURRENT_CARD' if i%2 else 'PARTIAL') for i in range(18,0,-1)],'expected_count':18,'stage':'NUMBERED_CONFIRMED','result_fields_excluded':True}
        rec=card_records(c);self.assertEqual([r['number'] for r in rec],list(range(1,19)))
        self.assertEqual(rec[0]['records']['course']['counts'],[1,0,1,3]);self.assertEqual(rec[1]['records']['course']['status'],'UNKNOWN')
        c['horses'][-1]['distance_record']=[2,0,0,0]
        with self.assertRaises(ValueError):card_records(c)
if __name__=='__main__':unittest.main()
