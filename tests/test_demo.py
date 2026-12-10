"""Cases improvised in the demo review plus distributor transaction checks."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from tests.call_case import RetailerCall
from tradecall.agent import Problem
from tradecall.languages import TEXT


class DemoReplays(RetailerCall):
    def test_simple_hindi_order(self):
        self.identify()
        self.turn('पैराशूट ५०० मिली के छह पैक')
        self.basket({'P001': 6})
        self.turn('नहीं')
        self.confirm({'P001': 6}, 'पक्का')

    def test_brief_dialogue_adapted_to_callable_outlet(self):
        # R001 in the illustration is suppressed. R002 has enough D001
        # inventory for the illustration's two oil sizes and ten litres.
        self.turn('haan bataiye, parachute ka stock thoda kam hai')
        self.assertTrue(self.call['verified'], 'Affirmative answer and stock need share one turn')
        self.basket({})
        self.turn('Parachute coconut oil 500 ml ke 15 aur 200 ml ke 10 de dijiye')
        self.basket({'P001': 15, 'P002': 10})
        self.turn('Saffola Gold 10 litre bhi bhej dena')
        self.basket({'P001': 15, 'P002': 10, 'P006': 10})
        self.turn('order ka total batao')
        self.confirm({'P001': 15, 'P002': 10, 'P006': 10}, 'haan confirm kar dijiye')

    def test_brief_dialogue_sizes_only_after_brand_mention(self):
        # As in the brief: the retailer names the brand once, then gives only pack sizes.
        self.turn('haan bataiye, parachute ka stock thoda kam hai')
        self.assertTrue(self.call['verified'])
        self.turn('500 ml ke 15 aur 200 ml ke 10 de dijiye')
        self.basket({'P001': 15, 'P002': 10})
        self.turn('nahi')
        self.confirm({'P001': 15, 'P002': 10}, 'haan')

    def test_callback_keeps_the_draft_for_follow_up(self):
        self.identify()
        self.turn('Parachute 500 ml ke 6 pack')
        self.turn('abhi busy hoon, shaam ko phone karna', final=True)
        self.assertEqual(self.call['outcome'], 'callback')
        [(kind, note)] = self.tasks()
        self.assertEqual(kind, 'callback')
        self.assertIn('shaam ko phone karna', note)
        self.assertIn('Parachute Coconut Oil 500 ml × 6', note)
        self.assertEqual(self.orders(), [])

    def test_small_bottle_clarification_is_relevant(self):
        self.identify()
        reply = self.turn('Parachute small bottle')
        self.basket({})
        self.assertNotRegex(reply.lower(), r'1 litre|hair cream',
                            'Clarify the small oil bottle without unrelated forms or large sizes')

    def test_price_question_survives_pack_clarification(self):
        self.identify()
        self.turn('what is the price of Livon')
        self.basket({})
        reply = self.turn('50 ml')
        self.assertIn('84', reply, 'Livon 50 ml should be quoted at its billing price')
        self.basket({})

    def test_one_english_question_keeps_hindi_preference(self):
        self.identify()
        self.turn('what is the price of Livon')
        self.assertEqual(self.call['language'], 'Hindi')
        self.basket({})

    def test_discount_request_is_logged_and_keeps_the_open_quantity(self):
        self.identify()
        self.turn('Parachute coconut oil 500 ml')
        self.basket({})
        reply = self.turn('koi discount milega?')
        self.assertIn('Parachute Coconut Oil 500 ml', reply, 'The open quantity question must be asked again')
        self.assertEqual(self.tasks(), [('discount', 'koi discount milega?')])
        self.turn('8')
        self.basket({'P001': 8})

    def test_complaint_during_cross_sell_repeats_the_offer(self):
        self.identify()
        self.turn('Parachute coconut oil 500 ml ke 8')
        offered = self.call['offered']
        self.assertIsNotNone(offered)
        reply = self.turn('pichhle order mein maal kam aaya tha')
        self.assertIn(offered['name'], reply, 'The pending offer must be repeated, not dropped')
        self.turn('nahi')
        self.confirm({'P001': 8}, 'haan')

    def test_brand_name_accepts_the_offered_pack(self):
        self.identify()
        self.turn('Parachute coconut oil 500 ml ke 8')
        offered = self.call['offered']
        self.turn(f"haan, {offered['name'].split()[0].lower()} {offered['qty']} pack bhej do")
        self.basket({'P001': 8, offered['sku']: offered['qty']})
        self.confirm({'P001': 8, offered['sku']: offered['qty']}, 'haan confirm kar dijiye')

    def test_yes_comma_confirm_places_the_order(self):
        self.identify()
        self.turn('Parachute 500 ml ke 6 pack')
        self.turn('Can we talk in English please?')
        self.turn('No')
        self.confirm({'P001': 6}, 'Yes, confirm')

    def test_price_question_keeps_the_cross_sell_open(self):
        self.identify()
        self.turn('Parachute 500 ml ke 6 pack')
        offered = self.call['offered']
        reply = self.turn('Saffola Gold 1 litre ka rate kya hai?')
        self.assertIn('168', reply)
        self.assertIn(offered['name'], reply)
        self.turn('nahi')
        self.confirm({'P001': 6}, 'haan')

    def test_negated_number_corrects_the_line(self):
        for words in ('Not 10, make it 12', 'दस नहीं, बारह कर दो', 'nahi 10 nahi, 12 kar do'):
            with self.subTest(words=words):
                self.setUp()
                self.identify()
                self.turn('Parachute 500 ml ke 10 pack')
                self.turn('nahi')
                self.turn(words)
                self.confirm({'P001': 12}, 'haan')

    def test_who_are_you_is_answered_before_verification_continues(self):
        reply = self.turn('app kon h?')
        self.assertIn('मारिको', reply)
        self.assertIn('Modern Kirana Store', reply, 'The identity question must be asked again')
        self.assertFalse(self.call['verified'])
        self.identify('haan')
        reply = self.turn('aap kaun bol rahe ho?')
        self.assertIn('मारिको', reply)
        self.assertIn(TEXT['Hindi']['need'], reply, 'The open question must be asked again')

    def test_quantity_survives_the_which_pack_question(self):
        self.identify()
        self.turn('Parachute 500 ml ke 6 pack')
        self.turn('haan')
        self.basket({'P001': 6, 'P008': 3})
        self.turn('Make it 5')
        self.assertEqual(self.call['phase'], 'disambiguate')
        self.turn('P008')
        self.confirm({'P001': 6, 'P008': 5}, 'haan')


class TradeUp(RetailerCall):
    def setUp(self):
        super().setUp()
        self.call = self.desk.start('R011')  # Tagged for a Parachute 200 ml to 500 ml trade-up.

    def test_trade_up_keeps_at_least_the_ordered_volume(self):
        self.turn('yes')
        self.turn('Parachute coconut oil 200 ml, 10 packs')
        self.assertTrue(self.call['offered']['trade_up'])
        self.turn('yes')
        self.assertEqual(self.call['cart'], {'P001': 4}, '10 x 200 ml is 2 litres, so 4 x 500 ml')


class OrderControls(RetailerCall):
    def test_suppressed_and_outside_window(self):
        for rid, clock in [('R001', None), ('R002', '16:59'), ('R002', '19:00')]:
            with self.subTest(retailer=rid, clock=clock), self.assertRaises(Problem) as error:
                self.desk.start(rid, clock)
            self.assertEqual(error.exception.status, 409)

    def test_retried_confirmation_debits_stock_once(self):
        self.identify()
        self.turn('Parachute 500 ml, six packs')
        self.turn('Review order')
        self.readback({'P001': 6})
        args = (self.call['id'], 'confirm', self.call['version'], 'same-confirmation')
        first = self.desk.turn(*args)
        retry = self.desk.turn(*args)
        self.assertEqual(first, retry)
        self.assertEqual(len(self.orders()), 1)
        self.assertEqual(first['order']['order_value_inr'], 1056)
        stock = self.rows("SELECT units FROM stock WHERE distributor='D001' AND sku='P001'")[0][0]
        self.assertEqual(stock, self.initial_stock['P001'] - 6)

    def test_competing_calls_for_last_stock(self):
        available = self.initial_stock['P001']
        ready = []
        for _ in range(2):
            self.identify()
            self.turn(f'Parachute 500 ml, {available} packs')
            self.turn('Review order')
            self.readback({'P001': available})
            ready.append(self.call)
            if len(ready)==1:
                self.call = self.desk.start('R002')
        start = Barrier(2)
        def place(call):
            start.wait(timeout=5)
            return self.desk.turn(call['id'], 'confirm', call['version'], 'last-stock')

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(place, ready))
        self.assertEqual(sum(bool(result['order']) for result in results), 1)
        self.assertEqual(len(self.rows('SELECT id FROM orders')), 1)
        self.assertEqual(self.rows("SELECT units FROM stock WHERE distributor='D001' AND sku='P001'")[0][0], 0)
