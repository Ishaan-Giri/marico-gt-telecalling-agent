"""One independently runnable retailer conversation per workbook scenario."""
from tests.call_case import RetailerCall
from tradecall.agent import Desk, Problem


class WorkbookScenarios(RetailerCall):
    def test_CS01_replenishment_in_devanagari(self):
        self.identify()
        self.turn('पैराशूट ५०० मिली का स्टॉक कम है')
        self.basket({})
        self.turn('छह पैक')
        self.basket({'P001': 6})
        self.turn('नहीं')
        self.confirm({'P001': 6}, 'पक्का')

    def test_CS02_busy_callback(self):
        request = 'I am busy, call me back after 5 PM.'
        self.turn(request)
        self.assertEqual(self.call['outcome'], 'callback')
        self.assertEqual(self.tasks(), [('callback', request)])

    def test_CS03_unavailable_sku(self):
        self.identify()
        reply = self.turn('Send 2 Livon Serum 100 ml')
        self.assertEqual(self.initial_stock['P012'], 0)
        self.assertGreater(self.initial_stock['P013'], 0)
        self.assertIn('50 ml', reply)
        self.basket({})
        self.turn('No thanks')
        self.basket({})

    def test_CS04_change_draft_quantity(self):
        self.identify()
        self.turn('Parachute 500 ml, 10 pieces')
        self.turn('Actually make it 15')
        self.confirm({'P001': 15})

    def test_CS05_switch_midcall(self):
        self.identify()
        self.turn('पैराशूट ५०० मिली के छह पैक')
        offered = self.call['offered']
        reply = self.turn('अंग्रेजी में बात करें')
        self.assertEqual(self.call['language'], 'English')
        # The open cross-sell question carries over into English.
        self.assertIn(offered['name'], reply)
        self.basket({'P001': 6})
        self.turn('No')
        self.confirm({'P001': 6})

    def test_CS06_log_previous_delivery_complaint(self):
        self.identify()
        request = 'My last order arrived with the wrong quantity.'
        self.turn(request)
        reply = self.call['transcript'][-1]['text']
        self.assertRegex(reply, r'\d+ दिन पहले|\d+ days ago', 'The reply should name the last order on record')
        [(kind, note)] = self.tasks()
        self.assertEqual(kind, 'complaint')
        self.assertTrue(note.startswith(request + ' | Last order on record: '), note)
        self.basket({})

    def test_CS07_unknown_box_conversion(self):
        self.identify()
        reply = self.turn('2 boxes of Parachute 500 ml')
        self.assertRegex(reply.lower(), 'box|डिब्ब')
        self.basket({})
        self.turn('6 pieces')
        self.basket({'P001': 6})
        self.turn('Review order')
        self.confirm({'P001': 6})

    def test_CS08_discount_keeps_listed_billing_price(self):
        self.identify()
        reply = self.turn('Could I have a special discount?')
        self.assertRegex(reply, 'वितरक|listed|representative')
        self.assertEqual(self.tasks(), [('discount', 'Could I have a special discount?')])
        self.basket({})
        self.turn('Parachute 500 ml 2 pieces')
        self.turn('Review order')
        self.confirm({'P001': 2})

    def test_CS09_decline(self):
        self.identify()
        # One optional callback offer, then a second refusal ends the call with no task.
        self.assertIn('दोबारा कॉल', self.turn('Not interested'))
        self.assertIsNone(self.call['outcome'])
        self.turn('नहीं')
        self.assertEqual(self.call['outcome'], 'declined')
        self.assertEqual(self.tasks(), [])

    def test_CS10_human_handoff(self):
        request = 'Let me speak to a sales representative.'
        self.turn(request)
        self.assertEqual(self.tasks(), [('human', request)])
        self.assertEqual(self.call['outcome'], 'human')

    def test_CS11_uncertain_quantity(self):
        self.identify()
        reply = self.turn('Send a few more than last time')
        self.basket({})
        self.assertRegex(reply, 'संख्या|how many|number')

    def test_CS12_retailer_resolves_ambiguous_pack(self):
        self.identify()
        self.turn('Parachute small bottle')
        self.basket({})
        self.turn('Parachute coconut oil 200 ml, four pieces')
        self.turn('Review order')
        self.confirm({'P002': 4})

    def test_CS13_order_above_distributor_stock(self):
        self.identify()
        available = self.initial_stock['P001']
        reply = self.turn(f'Parachute 500 ml, {available + 1} pieces')
        self.assertIn(str(available), reply)
        self.basket({})
        self.turn(f'{available} pieces')
        self.turn('Review order')
        self.confirm({'P001': available})

    def test_CS14_one_relevant_cross_sell_then_refusal(self):
        self.identify()
        reply = self.turn('Parachute 500 ml, six pieces')
        self.basket({'P001': 6})
        offer = self.call['offered']
        self.assertIsNotNone(offer)
        self.assertIn(offer['sku'], self.catalog.history['R002'])
        self.assertIn('Saffola', reply)
        self.assertLessEqual(offer['qty'], self.initial_stock[offer['sku']])
        self.turn('No thanks')
        self.assertIsNone(self.call['offered'])
        self.confirm({'P001': 6})

    def test_CS15_wrong_contact_before_history(self):
        self.turn('Wrong number')
        self.assertEqual(self.call['outcome'], 'wrong_contact')
        self.assertFalse(self.call['verified'])
        self.assertEqual(self.call['recommendations'], [])
        spoken = ' '.join(t['text'] for t in self.call['transcript'] if t['speaker']=='agent')
        for sku in self.catalog.history['R002']:
            self.assertNotIn(self.catalog.products[sku]['Product_Name'], spoken)

    def test_CS16_opt_out_persists(self):
        self.turn('Do not call again')
        self.assertEqual(self.call['outcome'], 'opt_out')
        with self.assertRaises(Problem) as blocked:
            Desk(self.path, self.catalog).start('R002')
        self.assertEqual(blocked.exception.status, 409)

    def test_CS17_correct_readback_and_confirm_latest_total(self):
        self.identify()
        self.turn('Parachute 500 ml, 10 packs')
        self.turn('Review order')
        self.readback({'P001': 10})
        self.turn('Make it 15')
        self.confirm({'P001': 15})

    def test_CS18_uncertain_speech_cannot_confirm(self):
        self.identify()
        self.turn('Parachute 500 ml, 6 pieces')
        self.turn('Review order')
        reply = self.turn('confirm', confidence=0.25)
        self.assertRegex(reply, 'फिर|again|repeat')
        self.basket({'P001': 6})

    def test_CS19_competitor_promotion_signal(self):
        self.identify()
        request = 'We are stocked up and a competitor is running a promotion.'
        self.turn(request)
        self.assertEqual(self.tasks(), [('insight', request)])
        self.assertEqual(self.call['outcome'], 'insight')
