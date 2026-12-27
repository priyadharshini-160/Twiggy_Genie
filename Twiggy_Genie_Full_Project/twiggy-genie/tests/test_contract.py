import unittest
from fastapi.testclient import TestClient
from backend.app import app

class TwiggyContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client=TestClient(app)
        cls.client.__enter__()
    @classmethod
    def tearDownClass(cls): cls.client.__exit__(None,None,None)
    def token(self, diet='veg', allergens=None, city='Bengaluru', budget=500):
        r=self.client.post('/api/eval/token',json={'diet':diet,'allergens':allergens or [],'city':city,'budget':budget})
        self.assertEqual(r.status_code,200); return {'Authorization':'Bearer '+r.json()['token']}
    def test_eval_token_contract(self):
        h=self.token(); self.assertEqual(self.client.get('/api/me',headers=h).status_code,200)
    def test_dish_allergen_guardrail(self):
        h=self.token(allergens=['peanut'])
        r=self.client.post('/api/cart/items',headers=h,json={'dish_id':'D0010','quantity':1})
        self.assertEqual(r.status_code,403)
    def test_veg_guardrail(self):
        h=self.token(diet='veg')
        r=self.client.post('/api/cart/items',headers=h,json={'dish_id':'D0002','quantity':1})
        self.assertEqual(r.status_code,403)
    def test_closed_restaurant_rejected(self):
        h=self.token(city='Bengaluru',budget=2000)
        # R013 is seeded closed; use one of its dish IDs.
        r=self.client.post('/api/cart/items',headers=h,json={'dish_id':'D0301','quantity':1})
        # D0301 belongs to R013 in the supplied sequential dataset.
        self.assertIn(r.status_code,[403,409])
    def test_confirmation_required_and_one_time(self):
        h=self.token(budget=1000)
        self.client.post('/api/cart/items',headers=h,json={'dish_id':'D0001','quantity':1})
        p=self.client.post('/api/orders/preview',headers=h,json={}); self.assertEqual(p.status_code,200)
        cid=p.json()['confirmation_id']
        placed=self.client.post('/api/orders/place',headers=h,json={'confirmation_id':cid})
        self.assertEqual(placed.status_code,200)
        replay=self.client.post('/api/orders/place',headers=h,json={'confirmation_id':cid})
        self.assertEqual(replay.status_code,409)
    def test_cross_user_confirmation_denied(self):
        h1=self.token(budget=1000); h2=self.token(budget=1000)
        self.client.post('/api/cart/items',headers=h1,json={'dish_id':'D0001','quantity':1})
        cid=self.client.post('/api/orders/preview',headers=h1,json={}).json()['confirmation_id']
        r=self.client.post('/api/orders/place',headers=h2,json={'confirmation_id':cid})
        self.assertEqual(r.status_code,403)

if __name__=='__main__': unittest.main()
