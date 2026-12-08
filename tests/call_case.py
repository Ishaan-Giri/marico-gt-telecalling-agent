"""Run retailer turns through Desk with a fresh copy of the workbook's stock."""
import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from tradecall.agent import Desk
from tradecall.data import Catalog, connect, initialize
from tradecall.languages import TEXT


class RetailerCall(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = Catalog()

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'orders.sqlite'
        initialize(self.path, self.catalog)
        self.desk = Desk(self.path, self.catalog)
        self.call = self.desk.start('R002')
        self.initial_stock = dict(self.rows("SELECT sku, units FROM stock WHERE distributor='D001'"))

    def rows(self, query, *params):
        with closing(connect(self.path)) as db:
            return list(db.execute(query, params))

    def orders(self):
        return [json.loads(row[0]) for row in self.rows(
            'SELECT data FROM orders WHERE call_id=?', self.call['id'])]

    def tasks(self):
        return [tuple(row) for row in self.rows(
            'SELECT kind, note FROM tasks WHERE call_id=? ORDER BY id', self.call['id'])]

    def turn(self, words, *, confidence=None, final=False):
        self.assertIsNone(self.call['outcome'], f'Call ended before {words!r}')
        before = dict(self.call['cart'])
        self.call = self.desk.turn(self.call['id'], words, self.call['version'],
                                   uuid4().hex, confidence)
        reply = self.call['transcript'][-1]
        # Every scenario: the agent may say the basket was updated only when it actually changed.
        if TEXT[reply['language']]['added'] in reply['text']:
            self.assertNotEqual(self.call['cart'], before, f'"Updated" claimed after {words!r} with no change')
        if not final:
            self.assertEqual(self.orders(), [], f'Premature order following {words!r}')
        return self.call['transcript'][-1]['text']

    def identify(self, words='हाँ'):
        self.assertEqual(self.call['language'], 'Hindi')
        self.turn(words)
        self.assertTrue(self.call['verified'])
        self.basket({})

    def basket(self, expected):
        self.assertEqual(self.call['cart'], expected, self.call['transcript'][-1]['text'])

    def readback(self, cart):
        self.basket(cart)
        reply = self.call['transcript'][-1]['text'].replace(',', '').casefold()
        total = 0
        for sku, qty in cart.items():
            product = self.catalog.products[sku]
            self.assertIn(product['Product_Name'].casefold(), reply)
            self.assertIn(product['Pack_Size'], reply)
            self.assertRegex(reply, rf'(?<!\d){qty}(?!\d)')
            total += int(product['Distributor_Billing_Price_INR']) * qty
        self.assertIn(str(total), reply)

    def confirm(self, cart, words='confirm'):
        self.readback(cart)
        self.turn(words, final=True)
        records = self.orders()
        self.assertEqual(len(records), 1)
        order = records[0]
        self.assertEqual(self.call['order'], order)
        self.assertEqual(order['confirmation_status'], 'confirmed')
        self.assertEqual((order['retailer_id'], order['distributor_id']), ('R002', 'D001'))
        self.assertEqual({line['sku']: line['quantity'] for line in order['lines']}, cart)
        self.assertEqual(len(order['lines']), len(cart))
        total = 0
        for line in order['lines']:
            price = int(self.catalog.products[line['sku']]['Distributor_Billing_Price_INR'])
            self.assertEqual(line['unit_price_inr'], price)
            self.assertEqual(line['line_value_inr'], price * line['quantity'])
            total += price * line['quantity']
        self.assertEqual(order['order_value_inr'], total)
        expected_stock = {sku: units - cart.get(sku, 0) for sku, units in self.initial_stock.items()}
        self.assertEqual(dict(self.rows("SELECT sku, units FROM stock WHERE distributor='D001'")),
                         expected_stock)
