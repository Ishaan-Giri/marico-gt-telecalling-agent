"""Retailer wordings found in the 8 December review that no earlier test used.

Each failed before the fix: some silently changed the order's meaning, some ended
the call too early. The rule throughout: when unsure, ask, and leave the basket alone.
"""
from contextlib import closing

from tests.call_case import RetailerCall
from tradecall.data import connect
from tradecall.languages import TEXT

HI = TEXT['Hindi']


class Boxes(RetailerCall):
    def test_romanised_box_words_ask_instead_of_ordering_pieces(self):
        for words in ('10 dabbe parachute 500 ml', 'parachute 500 ml 2 peti bhej do', 'send 10 cartons of parachute 500 ml'):
            with self.subTest(words=words):
                self.call = self.desk.start('R002')
                self.identify()
                self.assertEqual(self.turn(words), HI['boxes'])
                self.basket({})

    def test_box_count_is_not_carried_through_the_which_pack_question(self):
        self.identify()
        self.turn('नहीं')  # no open offer, so "parachute" alone needs a pack choice
        self.turn('parachute 10 dabbe')
        self.assertEqual(self.call['phase'], 'disambiguate')
        self.turn('500 ml')
        self.basket({})
        self.assertEqual(self.call['pending'], ['P001'])

    def test_plain_yes_to_a_quantity_question_asks_again(self):
        self.identify()
        self.turn('10 dabbe parachute 500 ml')
        self.assertIn('कितने पैक', self.turn('हाँ'))
        self.basket({})
        self.turn('12')
        self.basket({'P001': 12})


class QuantityCorrections(RetailerCall):
    def test_wanted_number_survives_either_word_order(self):
        cases = {
            'actually make it 20 not 15': 20,     # English: wanted number first
            'make it 20, not 15': 20,
            'not 15 but 20': 20,
            '20 instead of 15': 20,
            '15 ki jagah 20 kar do': 20,          # Hindi: wanted number last
            '15 nahi, 18 kar do': 18,
            '15, no, 18': 18,                     # spoken self-correction
        }
        for words, wanted in cases.items():
            with self.subTest(words=words):
                self.call = self.desk.start('R002')
                self.identify()
                self.turn('पैराशूट 500 ml 15 पैक')
                self.turn('Review order')
                self.turn(words)
                self.readback({'P001': wanted})

    def test_repeating_the_same_quantity_is_not_called_an_update(self):
        self.identify()
        self.turn('पैराशूट 500 ml 15 पैक')
        self.turn('Review order')
        reply = self.turn('make it 15')
        self.assertNotIn(HI['added'], reply)
        self.readback({'P001': 15})


class Complaints(RetailerCall):
    def test_described_complaints_are_logged_and_the_offer_repeated(self):
        for words in ('last time you sent me the wrong product, I ordered saffola gold and got saffola active',
                      'pichli baar jo maal aaya tha usme 2 packet phate hue the',
                      'maine gold manga tha, active aaya'):
            with self.subTest(words=words):
                self.call = self.desk.start('R002')
                self.identify()
                offer = self.call['transcript'][-1]['text']
                reply = self.turn(words)
                self.assertTrue(reply.startswith(HI['complaint']), reply)
                self.assertTrue(reply.endswith(offer), reply)
                self.basket({})
                self.assertEqual([kind for kind, _ in self.tasks()], ['complaint'])

    def test_an_in_call_correction_is_not_a_complaint(self):
        self.identify()
        self.turn('parachute 500 ml 6 pack')
        self.turn('no, wrong one, I meant 200 ml')
        self.assertEqual(self.tasks(), [])


class RefusalAndCallback(RetailerCall):
    def test_refusal_then_callback_on_the_next_turn(self):
        self.identify()
        self.assertEqual(self.turn('nahi abhi kuch nahi chahiye'), HI['offer_callback'])
        self.turn('haan theek hai, kal subah call kar lena', final=True)
        self.assertEqual(self.call['outcome'], 'callback')
        self.assertEqual(self.tasks(), [('callback', 'haan theek hai, kal subah call kar lena')])
        self.assertEqual(self.orders(), [])

    def test_plain_yes_to_the_offer_records_a_callback(self):
        self.identify()
        self.turn('Not interested')
        self.turn('हाँ', final=True)
        self.assertEqual(self.call['outcome'], 'callback')
        self.assertEqual([kind for kind, _ in self.tasks()], ['callback'])

    def test_second_refusal_ends_without_a_task(self):
        self.identify()
        self.turn('nothing today')
        self.turn('nahi', final=True)
        self.assertEqual(self.call['outcome'], 'declined')
        self.assertEqual(self.tasks(), [])

    def test_opt_out_ends_at_once(self):
        self.identify()
        self.turn('phone mat karna dobara', final=True)
        self.assertEqual(self.call['outcome'], 'opt_out')
        self.assertTrue(self.rows("SELECT 1 FROM suppressed WHERE retailer='R002'"))

    def test_refusal_at_the_greeting_gets_the_offer_too(self):
        self.turn('नहीं')
        self.assertEqual(self.call['phase'], 'callback_offer')
        self.turn('kal call karna', final=True)
        self.assertEqual(self.call['outcome'], 'callback')

    def test_ordering_after_the_offer_carries_on(self):
        self.identify()
        self.turn('nothing today')
        self.turn('achha ruko, parachute 500 ml 4 pack bhej do')
        self.assertEqual(self.call['cart'], {'P001': 4})


class Volumes(RetailerCall):
    def setUp(self):
        super().setUp()
        self.identify()
        self.turn('parachute 500 ml 15 pack')
        self.assertEqual(self.call['offered']['sku'], 'P008')  # Saffola Active 1 litre

    def test_litres_of_the_offered_pack_become_packs_and_are_said(self):
        reply = self.turn('haan 5 litre bhej dena')
        self.assertIn(HI['converted'].format(volume='5 litre', qty=5, name='Saffola Active 1 litre'), reply)
        self.basket({'P001': 15, 'P008': 5})

    def test_conversion_is_said_before_a_stock_limit(self):
        available = self.initial_stock['P008']
        reply = self.turn(f'haan {available + 4} litre bhej dena')
        self.assertTrue(reply.startswith(HI['converted'].format(
            volume=f'{available + 4} litre', qty=available + 4, name='Saffola Active 1 litre')), reply)
        self.assertIn(f'{available} पैक उपलब्ध', reply)
        self.basket({'P001': 15})


class SameAsLastTime(RetailerCall):
    def test_names_the_product_and_quantity_before_adding(self):
        self.identify()
        self.turn('aap hi bata do')                        # an open suggestion: Parachute Aloe Vera 200 ml
        reply = self.turn('ok send the same as last time')
        self.assertIn('Parachute Advansed Aloe Vera 200 ml', reply)
        self.assertIn('9 पैक', reply)
        self.basket({})
        self.turn('हाँ')
        self.assertEqual(self.call['cart'], {'P005': 9})

    def test_without_an_open_product_offers_the_last_order(self):
        self.identify()
        self.turn('नहीं')  # decline the opening suggestion; no product is open now
        reply = self.turn('pichli baar jitna bhej do')
        self.assertIn('Parachute Coconut Oil 200 ml', reply)  # R002's most recent order: 3 packs, 16 days ago
        self.basket({})
        self.turn('हाँ')
        self.assertEqual(self.call['cart'], {'P002': 3})


class Wording(RetailerCall):
    def test_out_of_stock_is_said_plainly(self):
        self.identify()
        reply = self.turn('livon serum 100 ml 5 pieces chahiye')
        self.assertTrue(reply.startswith(HI['out'].format(name='Livon Serum 100 ml')), reply)
        self.assertNotIn(' 0 ', reply)
        self.basket({})

    def test_two_plain_english_sentences_switch_the_call(self):
        self.identify()
        self.turn('what do you have for me today')
        self.turn('ok send the same as last time')
        self.assertEqual(self.call['language'], 'English')

    def test_hinglish_keeps_hindi(self):
        self.identify()
        self.turn('parachute 500 ml ke 15 bhej do')
        self.turn('aur saffola gold 1 litre ke 4 bhi')
        self.assertEqual(self.call['language'], 'Hindi')


class SarvamDevanagari(RetailerCall):
    """Sarvam writes Hindi speech in Devanagari, with brands in Latin and numbers as digits."""

    def test_chahiye_accepts_the_suggestion(self):
        self.identify('जी बोलिए।')
        self.turn('आप ही बताइए')
        self.turn('जी चाहिए।')
        self.assertEqual(self.call['cart'], {'P005': 9})

    def test_single_word_chahiye_and_bhej_do_accept(self):
        for words in ('चाहिए।', 'भेज दो।', 'हाँ जी चाहिए'):
            with self.subTest(words=words):
                self.call = self.desk.start('R002')
                self.identify()
                self.turn('aap bataiye kya bhejna hai')
                self.turn(words)
                self.assertEqual(self.call['cart'], {'P005': 9})

    def test_nahi_chahiye_still_declines_the_offer(self):
        self.identify()
        self.turn('नहीं चाहिए।')
        self.basket({})

    def test_devanagari_confirm_places_the_order(self):
        self.identify()
        self.turn('Parachute 500 ml के 6 पैक भेज दो।')
        self.turn('नहीं।')
        self.confirm({'P001': 6}, 'हाँ, कन्फर्म कर दीजिए।')

    def test_devanagari_follow_ups(self):
        cases = {'मुझे किसी इंसान से बात करनी है।': 'human',
                 'अभी बिज़ी हूँ, शाम को कॉल करना।': 'callback',
                 'दोबारा फोन मत करना।': 'opt_out'}
        for words, outcome in cases.items():
            with self.subTest(words=words):
                self.call = self.desk.start('R002')
                self.identify()
                self.turn(words, final=True)
                self.assertEqual(self.call['outcome'], outcome)

    def test_rate_question_survives_the_pack_question(self):
        self.identify()
        self.turn('Saffola Gold का रेट क्या है?')
        reply = self.turn('1 litre')
        self.assertIn('₹168', reply)
        self.basket({})

    def test_name_question_is_answered(self):
        self.identify()
        self.assertIn(HI['intro'], self.turn('आपका नाम क्या है?'))


class SecondLiveSession(RetailerCall):
    """Lines from the user's live voice call on 8 December evening."""

    def test_nahi_chahiye_to_a_suggestion_moves_on_without_ending(self):
        self.identify()
        self.turn('aap hi bata do')
        self.assertEqual(self.turn('नहीं चाहिए।'), HI['need'])
        self.assertEqual(self.call['phase'], 'shopping')

    def test_what_else_do_you_have_lists_usual_products_in_stock(self):
        self.identify()
        self.turn('Parachute 500 ml के 6 पैक भेज दो।')
        reply = self.turn('नहीं चाहिए, आपके पास और क्या-क्या सामान है?')
        self.assertIn('Parachute Advansed Aloe Vera 200 ml', reply)   # R002 buys it and it is in stock
        self.assertNotIn('Saffola Active 1 litre', reply)             # the offer just declined
        self.assertTrue(reply.endswith(HI['need']), reply)
        self.basket({'P001': 6})

    def test_hang_up_ends_the_call_without_an_order(self):
        self.identify()
        self.turn('Parachute 500 ml के 6 पैक भेज दो।')
        self.turn('जाने दीजिए, फोन काट दीजिए।', final=True)
        self.assertEqual(self.call['outcome'], 'declined')
        self.assertEqual(self.orders(), [])

    def test_lets_talk_tomorrow_is_a_callback_with_the_draft(self):
        self.identify()
        self.turn('Parachute 500 ml के 6 पैक भेज दो।')
        self.turn('कल कल बात करते हैं।', final=True)
        self.assertEqual(self.call['outcome'], 'callback')
        self.assertIn('Draft: Parachute Coconut Oil 500 ml × 6', self.tasks()[0][1])


class ConfirmationAndCancellation(RetailerCall):
    """Findings from the independent review of 84d58ae."""

    def six_packs_read_back(self):
        self.identify()
        self.turn('Parachute 500 ml 6 packs')
        self.turn('no')
        self.readback({'P001': 6})

    def test_yes_after_an_unclear_correction_reads_back_instead_of_ordering(self):
        self.six_packs_read_back()
        self.assertEqual(self.turn('make that three', confidence=0.4), HI['repeat'])
        self.turn('Yes')                       # not final: it must not place the order
        self.readback({'P001': 6})             # a fresh read-back, now confirmable
        self.confirm({'P001': 6}, 'Yes')

    def test_repeated_correction_is_applied_and_read_back(self):
        self.six_packs_read_back()
        self.turn('make that three', confidence=0.4)
        self.turn('make that three')
        self.confirm({'P001': 3}, 'Yes')

    def test_a_rejected_number_without_a_replacement_changes_nothing(self):
        self.six_packs_read_back()
        self.assertIn('कितने पैक', self.turn('Not 7'))
        self.basket({'P001': 6})
        self.turn('5')
        self.readback({'P001': 5})

    def test_rejection_with_a_replacement_still_corrects(self):
        self.six_packs_read_back()
        self.turn('nahi, 8 kar do')
        self.readback({'P001': 8})

    def test_cancelling_the_entire_order_clears_the_draft(self):
        for words in ('Cancel the entire order', 'No order today', 'पूरा ऑर्डर कैंसिल कर दो'):
            with self.subTest(words=words):
                self.call = self.desk.start('R002')
                self.six_packs_read_back()
                reply = self.turn(words)
                self.assertTrue(reply.startswith(HI['cancelled']), reply)
                self.basket({})
                self.turn('हाँ', final=True)          # accepts the callback offer, which is all a yes can do now
                self.assertEqual(self.call['outcome'], 'callback')
                self.assertEqual(self.orders(), [])

    def test_nothing_more_still_finishes_the_order(self):
        self.six_packs_read_back()
        self.turn('that is all')
        self.readback({'P001': 6})


class CallbackTimes(RetailerCall):
    """Lines from the live call to R027 on 8 December: callback requests with a delay or a time."""

    def test_delays_and_times_are_callbacks(self):
        for words in ('कृपया करके 5 मिनट बाद कॉल करें।', 'अभी नहीं, 1 घंटे बाद कॉल करिए।',
                      'मुझे 9:30 बजे कॉल करिए।', 'call me after 2 hours'):
            with self.subTest(words=words):
                self.call = self.desk.start('R002')
                self.turn(words, final=True)
                self.assertEqual(self.call['outcome'], 'callback')
                self.assertEqual(self.tasks(), [('callback', words)])

    def test_a_time_answers_the_callback_offer(self):
        self.turn('नहीं')
        self.assertEqual(self.call['phase'], 'callback_offer')
        self.turn('9:45।', final=True)
        self.assertEqual(self.call['outcome'], 'callback')
        self.assertEqual(self.tasks(), [('callback', '9:45। | Accepted the offered callback.')])

    def test_dont_call_still_opts_out(self):
        self.identify()
        self.turn('दोबारा फोन मत करना।', final=True)
        self.assertEqual(self.call['outcome'], 'opt_out')


class RefusalsAndCompoundTurns(RetailerCall):
    """Findings from the independent review of 14bac72: resolve what is being refused before changing state."""

    def six_packs_read_back(self):
        self.identify()
        self.turn('Parachute 500 ml 6 packs')
        self.turn('no')
        self.readback({'P001': 6})

    def placed_on(self, words):
        # Subtests share one database, so check this call's order rather than total stock.
        self.turn(words, final=True)
        self.assertEqual(self.call['outcome'], 'ordered')
        self.assertEqual([o['lines'][0]['quantity'] for o in self.orders()], [6])

    def suppressed(self):
        return [r[0] for r in self.rows('SELECT retailer FROM suppressed')]

    def test_dont_call_me_is_an_opt_out_not_a_callback(self):
        for outlet, words in (('R003', "Don't call me."), ('R004', 'मुझे कॉल मत करो')):
            with self.subTest(words=words):
                self.call = self.desk.start(outlet)   # an opt-out blocks the outlet, so one each
                self.turn(words, final=True)
                self.assertEqual(self.call['outcome'], 'opt_out')
                self.assertEqual(self.tasks(), [])

    def test_not_now_but_tomorrow_is_a_callback_not_an_opt_out(self):
        self.identify()
        self.turn("Don't call me now, call me tomorrow", final=True)
        self.assertEqual(self.call['outcome'], 'callback')
        self.assertNotIn('R002', self.suppressed())

    def test_refusing_the_offered_callback_books_nothing(self):
        for words in ('I might be free tomorrow, please do not book a callback yet', 'no callback please'):
            with self.subTest(words=words):
                self.call = self.desk.start('R002')
                self.identify()
                self.turn('No order today')
                self.assertEqual(self.call['phase'], 'callback_offer')
                self.turn(words, final=True)
                self.assertEqual(self.call['outcome'], 'declined')
                self.assertEqual(self.tasks(), [])

    def test_a_question_with_a_trailing_yes_does_not_place_the_order(self):
        for words in ('Is Livon 50 ml in stock? Yes', 'Yes. What is the price of Livon 50 ml?',
                      'Livon 50 ml ka rate kya hai? Haan confirm'):
            with self.subTest(words=words):
                self.call = self.desk.start('R002')
                self.six_packs_read_back()
                reply = self.turn(words)
                self.assertIn('Livon Serum 50 ml', reply)
                self.readback({'P001': 6})             # read back again after the answer
                self.placed_on('Yes')                  # only a yes to that read-back places it

    def test_a_rejected_number_with_a_unit_changes_nothing(self):
        for words in ('Not 7 packs', '7 nahi chahiye', '7 नहीं', "I don't want 7"):
            with self.subTest(words=words):
                self.call = self.desk.start('R002')
                self.six_packs_read_back()
                self.assertIn('कितने पैक', self.turn(words))
                self.basket({'P001': 6})
                self.assertIsNone(self.call['outcome'])

    def test_a_rejection_followed_by_the_wanted_number_corrects(self):
        for words in ('not 7 packs, 8 packs', 'no, 8 packs', 'nahi 8 packet'):
            with self.subTest(words=words):
                self.call = self.desk.start('R002')
                self.six_packs_read_back()
                self.turn(words)
                self.readback({'P001': 8})

    def test_cancel_and_call_tomorrow_leaves_no_draft_in_the_task(self):
        self.six_packs_read_back()
        reply = self.turn('Cancel the entire order and call me tomorrow', final=True)
        self.assertTrue(reply.startswith(HI['cancelled']), reply)
        self.basket({})
        self.assertEqual(self.call['outcome'], 'callback')
        (kind, note), = self.tasks()
        self.assertEqual(kind, 'callback')
        self.assertNotIn('Draft:', note)
        self.assertNotIn('× 6', note)
        self.assertEqual(self.orders(), [])

    def test_dont_cancel_keeps_the_draft(self):
        for words in ("Don't cancel the order", 'cancel mat karo', 'ऑर्डर कैंसिल मत करो'):
            with self.subTest(words=words):
                self.call = self.desk.start('R002')
                self.six_packs_read_back()
                self.turn(words)
                self.readback({'P001': 6})
                self.placed_on('Yes')


class ModelFallback(RetailerCall):
    """The optional language model, replaced by a stand-in: it is asked only when the rules give up,
    its reading is validated by the rules, and it can never place an order."""

    def use(self, action):
        self.asked = []

        def stand_in(catalog, context):
            self.asked.append(context)
            return action
        self.desk.model = stand_in

    def test_not_asked_when_the_rules_understand(self):
        self.use(None)
        self.identify()
        self.turn('Parachute 500 ml 6 packs')
        self.assertEqual(self.asked, [])

    def test_an_unparsed_order_is_validated_by_the_rules(self):
        self.identify()
        self.use({'action': 'order', 'items': [{'sku': 'P001', 'qty': 10, 'boxes': False}]})
        self.turn('bhaiya woh nariyal tel wala 500 ka 10 bhej dena')
        self.assertEqual(len(self.asked), 1)
        self.assertIn('nariyal tel', self.asked[0])
        self.basket({'P001': 10})

    def test_the_model_cannot_exceed_stock(self):
        self.identify()
        self.use({'action': 'order', 'items': [{'sku': 'P001', 'qty': 100000, 'boxes': False}]})
        self.turn('bhaiya woh nariyal tel wala bahut saara bhej dena')
        self.basket({})

    def test_a_yes_read_by_the_model_never_places_the_order(self):
        self.identify()
        self.turn('Parachute 500 ml 6 packs')
        self.turn('no')
        self.use({'action': 'confirm', 'items': []})
        self.turn('sab sahi lag raha, aage badho')   # the rules cannot read this; the model reads a yes
        self.readback({'P001': 6})                 # a fresh read-back, not an order
        self.desk.model = None
        self.turn('Yes', final=True)
        self.assertEqual(self.call['outcome'], 'ordered')

    def test_follow_up_keeps_the_retailers_words(self):
        self.identify()
        self.use({'action': 'callback', 'items': [], 'when': 'shaam'})
        self.turn('abhi dukaan pe bheed hai, shaam ko karna', final=True)
        self.assertEqual(self.call['outcome'], 'callback')
        (kind, note), = self.tasks()
        self.assertTrue(note.startswith('abhi dukaan pe bheed hai, shaam ko karna | understood as: '), note)

    def test_no_answer_from_the_model_keeps_the_rules_reply(self):
        self.identify()
        self.use(None)
        self.assertEqual(self.turn('bhaiya woh nariyal tel wala bhej dena'), HI['repeat'])
        self.basket({})

    def test_low_confidence_speech_is_not_sent_to_the_model(self):
        self.identify()
        self.use({'action': 'order', 'items': [{'sku': 'P001', 'qty': 10, 'boxes': False}]})
        self.turn('nariyal tel 10', confidence=0.4)
        self.assertEqual(self.asked, [])
        self.basket({})


class ModelFirst(RetailerCall):
    """Model-first understanding (behind a switch), with a stand-in planner. The planner proposes;
    the application still resolves SKUs and quantities against the retailer's words, checks stock,
    and alone accepts an explicit confirmation."""

    def plan(self, *actions):
        self.asked = []

        def stand_in(catalog, context):
            self.asked.append(context)
            return list(actions) or None
        self.desk.planner = stand_in

    def order(self, sku, qty):
        return {'action': 'order', 'items': [{'sku': sku, 'qty': qty, 'boxes': False}]}

    def test_one_turn_with_shelf_stock_an_order_and_a_question(self):
        self.identify()
        self.turn('Parachute 500 ml')                      # agent asks how many packs
        self.plan({'action': 'observation', 'items': [{'sku': 'P001', 'qty': 4, 'boxes': False}]},
                  self.order('P001', 6),
                  {'action': 'question', 'kind': 'price', 'items': [{'sku': 'P002', 'qty': None, 'boxes': False}]})
        reply = self.turn("I've got four left; send six, and what's the price of the smaller one?")
        self.basket({'P001': 6})
        self.assertEqual(self.call['shelf_stock'], {'P001': 4})
        self.assertIn('₹84', reply)                        # Parachute 200 ml billing price
        self.assertIn('Outlet usually buys', self.asked[0])

    def test_identity_stays_with_the_rules(self):
        # 10 Dec simulation: model-first read every "haan" itself, so each yes counted as doubtful and calls ended.
        self.plan({'action': 'yes', 'items': []})
        self.identify('haan boliye, time hai thoda. kya chahiye?')
        self.assertEqual(self.asked, [])
        self.assertNotEqual(self.call['transcript'][-1]['text'], HI['who_check'].format(shop='x').split(':')[0])

    def test_a_pack_the_words_do_not_support_is_asked_not_guessed(self):
        self.identify()
        self.plan(self.order('P003', 5))                   # 1 litre: never said, never bought
        self.turn('parachute 5 bhejo')
        self.assertEqual(self.call['phase'], 'disambiguate')
        self.assertEqual(set(self.call['pending']), {'P001', 'P002', 'P003'})
        self.basket({})

    def test_a_quantity_the_retailer_did_not_say_is_asked(self):
        self.identify()
        self.plan(self.order('P001', 12))
        self.turn('Parachute 500 ml wala bhej do')
        self.basket({})
        self.assertEqual(self.call['phase'], 'quantity')

    def test_volumes_count_as_said(self):
        self.identify()
        self.plan(self.order('P006', 10))
        self.turn('Saffola Gold das litre wala, 10 litre')
        self.assertIn('P006', self.call['cart'])

    def test_stock_is_still_checked(self):
        self.identify()
        self.plan(self.order('P001', 5000))
        self.turn('Parachute 500 ml 5000 packs bhejo')
        self.basket({})

    def test_explicit_confirmation_bypasses_the_model_and_places_the_order(self):
        self.identify()
        self.turn('Parachute 500 ml 6 packs')
        self.turn('no')
        self.plan(self.order('P001', 1))
        self.turn('Yes', final=True)
        self.assertEqual(self.asked, [])
        self.assertEqual(self.call['outcome'], 'ordered')

    def test_a_confirmation_read_by_the_model_only_earns_a_read_back(self):
        self.identify()
        self.turn('Parachute 500 ml 6 packs')
        self.turn('no')
        self.plan({'action': 'confirm', 'items': []})
        self.turn('haan sahi hai, lekin jaldi bhejna')
        self.readback({'P001': 6})

    def test_an_explicit_confirmation_with_more_words_stays_with_the_rules(self):
        self.identify()
        self.turn('Parachute 500 ml 6 packs')
        self.turn('no')
        self.plan({'action': 'confirm', 'items': []})
        self.turn('haan sahi hai, laga do order', final=True)
        self.assertEqual(self.asked, [])
        self.assertEqual(self.call['outcome'], 'ordered')

    def test_opt_out_and_unclear_audio_never_reach_the_model(self):
        self.identify()
        self.plan(self.order('P001', 6))
        self.turn('Parachute 500 ml 6 packs', confidence=0.3)
        self.turn('दोबारा फोन मत करना।', final=True)
        self.assertEqual(self.asked, [])
        self.assertEqual(self.call['outcome'], 'opt_out')

    def test_no_plan_leaves_the_turn_to_the_rules(self):
        self.identify()
        self.plan()
        self.turn('Parachute 500 ml 6 packs')
        self.assertEqual(len(self.asked), 1)
        self.basket({'P001': 6})


class ExplicitConfirmation(RetailerCall):
    """The brief and workbook require explicit confirmation after the read-back, not a single word:
    the brief's own sample confirms with "Haan, confirm kar dijiye". Decided 8 December."""

    def six_packs_read_back(self):
        self.identify()
        self.turn('Parachute 500 ml 6 packs')
        self.turn('no')
        self.readback({'P001': 6})

    def test_a_go_ahead_with_more_words_places_the_order(self):
        for words in ('haan sahi hai, laga do order', 'theek hai, order laga do', 'हाँ सही है, ऑर्डर लगा दो',
                      'ji haan, pakka kar dijiye order', 'yes that is correct, please place it', 'haan, place my order'):
            with self.subTest(words=words):
                self.call = self.desk.start('R002')
                self.six_packs_read_back()
                self.turn(words, final=True)
                self.assertEqual(self.call['outcome'], 'ordered')
                self.assertEqual(self.call['order']['confirmation_text'], words)
                self.assertEqual(self.call['order']['lines'][0]['quantity'], 6)

    def test_anything_that_changes_questions_or_delays_the_order_does_not(self):
        for words in ('haan, Livon bhi add karo', 'haan, kitna hua total', 'haan ruko ek minute',
                      'haan kal bhej dena', 'haan lekin jaldi bhejna', 'nahi, abhi mat lagao', 'हाँ, पैराशूट भी डाल दो'):
            with self.subTest(words=words):
                self.call = self.desk.start('R002')
                self.six_packs_read_back()
                self.turn(words)
                self.assertIsNone(self.call['outcome'])

    def test_only_a_reply_to_the_latest_read_back_counts(self):
        self.six_packs_read_back()
        self.turn('make that three', confidence=0.4)          # unclear: the read-back is void
        self.turn('haan sahi hai, laga do order')
        self.readback({'P001': 6})                            # read back again, not placed
        self.turn('haan sahi hai, laga do order', final=True)
        self.assertEqual(self.call['outcome'], 'ordered')

    def test_low_confidence_audio_never_confirms(self):
        self.six_packs_read_back()
        self.turn('haan sahi hai, laga do order', confidence=0.4)
        self.assertIsNone(self.call['outcome'])


class DeferredConfirmation(RetailerCall):
    """9 December review and live calls 46-47: a reply that puts the decision off never places the order.
    The confirmation check is an allowlist: every word must be approval vocabulary."""

    def six_packs_read_back(self):
        self.identify()
        self.turn('Parachute 500 ml 6 packs')
        self.turn('no')
        self.readback({'P001': 6})

    def test_putting_the_decision_off_keeps_the_draft_open(self):
        for words in ('I will confirm once the owner approves', 'Okay, let me check with my partner first',
                      'ज़रा रुको, मैं अपने मालिक से पूछता हूँ।', 'ठीक है, लेकिन मुझे अपने पार्टनर से पूछना पड़ेगा।',
                      'haan ruko ek minute', 'theek hai, sochke batata hoon'):
            with self.subTest(words=words):
                self.call = self.desk.start('R003')
                self.six_packs_read_back()
                self.assertEqual(self.turn(words), HI['held'])
                self.assertIsNone(self.call['outcome'])
                self.basket({'P001': 6})
                # Coming back with a yes earns a fresh read-back; only a yes to that places the order.
                self.turn('haan sahi hai, laga do order')
                self.readback({'P001': 6})
                self.turn('haan', final=True)
                self.assertEqual(self.call['outcome'], 'ordered')

    def test_a_yes_that_opens_a_complaint_logs_it_and_places_nothing(self):
        self.six_packs_read_back()
        self.turn('Yes, I have a complaint')
        self.assertIsNone(self.call['outcome'])
        self.assertEqual([k for k, _ in self.tasks()], ['complaint'])
        self.readback({'P001': 6})

    def test_deferring_to_a_time_books_a_callback_that_carries_the_draft(self):
        self.six_packs_read_back()
        self.turn('malik se puchh ke kal batata hoon', final=True)
        self.assertEqual(self.call['outcome'], 'callback')
        self.assertEqual(self.orders(), [])
        (kind, note), = self.tasks()
        self.assertIn('draft not placed: Parachute Coconut Oil 500 ml × 6', note)

    def test_words_outside_approval_vocabulary_never_confirm(self):
        from tradecall.agent import confirms_read_back
        for words in ('I will confirm once the owner approves', 'okay let me check with my partner first',
                      'yes I have a complaint', 'haan theek hai par owner se puchna', 'ok confirm tomorrow'):
            with self.subTest(words=words):
                self.assertFalse(confirms_read_back(words))


class LiveCallsNinthDecember(RetailerCall):
    """Calls 46 and 47, replayed without the language model."""

    def test_haan_kar_do_accepts_a_suggestion_with_or_without_a_comma(self):
        for words in ('हाँ, कर दो।', 'हाँ कर दो', 'haan, kar do', 'ठीक है, कर दो'):
            with self.subTest(words=words):
                self.call = self.desk.start('R042')
                self.identify('हाँ बोलो')
                self.turn('aap hi bata do')
                offered = self.call['offered']
                self.turn(words)
                self.basket({offered['sku']: offered['qty']})

    def test_an_unclear_turn_with_two_lines_is_not_a_pack_question(self):
        self.identify()
        self.turn('Parachute 500 ml 6 packs')
        self.turn('Livon 50 ml 4 packs')
        self.turn('bas itna hi')
        self.assertEqual(self.call['phase'], 'review')
        reply = self.turn('कुछ समझ नहीं आया भाई')
        self.assertNotIn('कौन सा पैक', reply)
        self.basket({'P001': 6, 'P013': 4})

    def test_what_is_my_order_reads_the_draft_back(self):
        self.identify()
        self.turn('Parachute 500 ml 6 packs')
        for words in ('मेरा ऑर्डर क्या था?', "what's my order", 'mera order kya hai'):
            with self.subTest(words=words):
                self.turn(words)
                self.readback({'P001': 6})

    def test_hindi_product_words_are_understood(self):
        self.identify()
        self.turn('नहीं')
        self.turn('कोकोनट ऑयल')
        self.assertEqual(self.call['phase'], 'disambiguate')
        self.assertTrue(all('Coconut Oil' in self.catalog.products[k]['Product_Name'] for k in self.call['pending']))


class PlannerCannotOverrideNamedProduct(RetailerCall):
    def test_a_planner_product_the_retailer_did_not_name_is_dropped(self):
        self.identify()
        self.turn('नहीं')
        self.desk.planner = lambda catalog, context: [
            {'action': 'order', 'items': [{'sku': 'P020', 'qty': 2, 'boxes': False}]}]  # peanut butter
        self.turn('two bottles of Livon 50 ml')
        self.assertNotIn('P020', self.call['cart'])

    def test_model_first_leaves_a_deferral_to_the_rules(self):
        self.identify()
        self.turn('Parachute 500 ml 6 packs')
        self.turn('no')
        asked = []
        self.desk.planner = lambda catalog, context: asked.append(context) or [{'action': 'yes', 'items': []}]
        self.assertEqual(self.turn('Okay, let me check with my partner first'), HI['held'])
        self.assertEqual(asked, [])
        self.assertIsNone(self.call['outcome'])


class SpokenReadBack(RetailerCall):
    """User, 9 December: "500 ml × 20" was spoken as "500 ml times 20", run into its price.
    Each line is now a sentence of its own in the call's language."""

    def test_read_back_says_packs_not_times_and_pauses_between_lines(self):
        self.identify()
        self.turn('Parachute 500 ml 20 packs')
        self.turn('Livon 50 ml 7 packs')
        reply = self.turn('bas itna hi')
        self.assertNotIn('×', reply)
        self.assertIn('Parachute Coconut Oil 500 ml के 20 पैक, कीमत ₹3,520। Livon Serum 50 ml के 7 पैक, कीमत ₹588।', reply)

    def test_one_line_states_its_price_once_as_the_total(self):
        self.identify()
        self.turn('Parachute 500 ml 6 packs')
        reply = self.turn('no')
        self.assertIn('आपका ऑर्डर है Parachute Coconut Oil 500 ml के 6 पैक। वितरक के भाव पर कुल ₹1,056 हैं।', reply)

    def test_english_and_the_last_order_on_record(self):
        self.call = self.desk.start('R003')
        self.identify()
        self.turn('in English please')
        self.turn('Parachute 500 ml 6 packs')
        reply = self.turn('I have a complaint, the last delivery was damaged')
        self.assertNotIn('×', reply)
        self.assertRegex(reply, r'\d+ packs? of ')


class NinthDecemberAudit(RetailerCall):
    """Independent audit, 9 December: each failed before the fix."""

    def six_packs_read_back(self):
        self.identify()
        self.turn('Parachute 500 ml 6 packs')
        self.turn('no')
        self.readback({'P001': 6})

    def test_a_question_about_confirming_is_not_a_confirmation(self):
        for words in ('Can you confirm', 'Can I confirm', 'Confirm?', 'can you confirm it', 'kya confirm kar doon'):
            with self.subTest(words=words):
                self.call = self.desk.start('R003')
                self.six_packs_read_back()
                self.assertEqual(self.turn(words), HI['place_now'])  # "Shall I place this order now?"
                self.assertIsNone(self.call['outcome'])
                self.turn('haan', final=True)
                self.assertEqual(self.call['outcome'], 'ordered')

    def test_hearing_the_agent_does_not_override_denying_the_shop(self):
        for words in ('Yes, I can hear you, but this is not Modern Kirana Store',
                      'haan ji, lekin ye Modern Kirana nahi hai', 'जी नहीं, मैं दूसरा ट्रेडर हूँ।'):
            with self.subTest(words=words):
                self.call = self.desk.start('R002')
                reply = self.turn(words, final=True)
                self.assertEqual(self.call['outcome'], 'wrong_contact')
                self.assertFalse(self.call['verified'])
                self.assertNotIn('पैक', reply)  # nothing about the outlet's purchases is disclosed

    def test_a_shelf_count_is_recorded_not_ordered(self):
        self.six_packs_read_back()
        reply = self.turn('I only have 4 packs of Parachute 500 ml left')
        self.basket({'P001': 6})
        self.assertEqual(self.call['shelf_stock'], {'P001': 4})
        self.assertIn('Parachute Coconut Oil 500 ml के कितने पैक', reply)
        self.turn('8')
        self.readback({'P001': 8})

    def test_a_shelf_count_and_an_order_in_one_breath(self):
        self.six_packs_read_back()
        self.turn('मेरे पास पैराशूट 500 ml के 4 पैक बचे हैं, 10 भेज दो')
        self.assertEqual(self.call['shelf_stock'], {'P001': 4})
        self.readback({'P001': 10})

    def test_not_seven_packs_with_the_product_named_changes_nothing(self):
        self.six_packs_read_back()
        self.turn('Not 7 packs of Parachute 500 ml')
        self.basket({'P001': 6})
        self.assertEqual(self.call['phase'], 'quantity')

    def test_same_as_last_time_is_offered_within_stock(self):
        self.call = self.desk.start('R004')   # bought 12 Saffola Active; the distributor holds 6
        self.identify()
        self.turn('no')
        reply = self.turn('saffola active same as last time')
        self.assertEqual(self.call['offered']['qty'], 6)
        self.assertIn('6 पैक', reply)

    def test_no_trade_up_that_shrinks_the_order(self):
        self.call = self.desk.start('R022')   # 35 × 200 ml = 7 L needs 14 × 500 ml; 11 in stock
        self.identify()
        self.turn('no')
        self.turn('P002 35 packs')
        self.assertFalse((self.call['offered'] or {}).get('trade_up'))

    def test_the_fallback_cannot_add_a_product_nobody_mentioned(self):
        self.identify()
        self.turn('no')
        self.desk.model = lambda catalog, context: {'action': 'order', 'items': [{'sku': 'P020', 'qty': 3, 'boxes': False}]}
        self.turn('Can you sort out something for my shelves')
        self.basket({})

    def test_product_requests_in_assamese_malayalam_and_odia(self):
        for words in ('পেৰাচুট 500 ml ৰ 3 টা পেক দিয়ক', 'പാരച്ചൂട്ട് 500 എം‌എൽ 3 പായ്ക്ക്', 'ପାରାଚୁଟ ୫୦୦ ମିଲି ୩ଟି ପ୍ୟାକ୍'):
            with self.subTest(words=words):
                self.call = self.desk.start('R002')
                self.identify()
                self.turn('नहीं')
                self.turn(words)
                self.basket({'P001': 3})


class LiveCallR019(RetailerCall):
    """Call 8dd5bd6a, 9 December 01:06, replayed without the model. Structural fixes, not phrases."""

    def test_a_yes_in_the_retailers_own_words_gets_one_short_question(self):
        for words in ('हाँ कर दो, जल्दी भेजना।', 'haan sahi hai, lekin jaldi bhejna', 'ठीक है, मेरा ऑर्डर कन्फर्म कर दो'):
            with self.subTest(words=words):
                self.call = self.desk.start('R003')
                self.identify()
                self.turn('Parachute 500 ml 6 packs')
                self.turn('no')
                self.assertEqual(self.turn(words), HI['place_now'])
                self.turn('हाँ', final=True)
                self.assertEqual(self.call['outcome'], 'ordered')

    def test_confirm_away_from_the_read_back_reads_the_order_back(self):
        self.identify()
        self.turn('Parachute 500 ml 6 packs')
        self.turn('no')
        self.turn('और क्या-क्या है?')                       # browsing leaves the read-back
        self.turn('ठीक है, छोड़ो, मेरा ऑर्डर ऑर्डर कन्फर्म कर दो मेरा।')
        self.readback({'P001': 6})

    def test_a_size_alone_answers_which_pack(self):
        for words, qty in (('50 लीटर।', 10), ('50', 10), ('50 के 12 कर दो।', 12)):
            with self.subTest(words=words):
                self.call = self.desk.start('R002')
                self.identify()
                self.turn('नहीं')
                self.turn('livon 10 packs')
                self.assertEqual(self.call['phase'], 'disambiguate')
                self.turn(words)
                self.basket({'P013': qty})

    def test_a_misheard_brand_still_picks_the_one_option_that_fits(self):
        self.call = self.desk.start('R019')
        self.identify('जी')
        self.turn('नहीं')
        self.turn('मुझे सफोला ऑइल चाहिए 1 लीटर।')
        self.assertEqual(set(self.call['pending']), {'P006', 'P008'})
        self.turn('So Parachute Gold, 1 litre.')
        self.assertEqual(self.call['pending'], ['P006'])

    def test_naming_a_product_already_in_the_basket_edits_that_line(self):
        self.identify()
        self.turn('नहीं')
        self.turn('livon 50 ml 5 packs')
        self.turn('लिवॉन सीरम के 10 कर दो।')
        self.basket({'P013': 10})

    def test_an_order_given_at_the_identity_check_is_taken(self):
        self.call = self.desk.start('R019')
        self.turn('जी है, पैराशूट 1 लीटर के 10 पैकेट कर दो।')
        self.assertTrue(self.call['verified'])
        self.basket({'P003': 10})

    def test_place_the_order_is_never_read_as_cancel(self):
        # Word similarity put "yes place the order" next to "cancel the order"; it cancelled a read-back.
        for words in ('yes place the order', 'please place my order', 'go ahead with the order'):
            with self.subTest(words=words):
                self.call = self.desk.start('R003')
                self.identify()
                self.turn('Parachute 500 ml 6 packs')
                self.turn('no')
                self.turn(words, final=True)
                if self.call['outcome'] is None:      # a short yes/no question is fine; a cancel is not
                    self.assertEqual(self.call['transcript'][-1]['text'], HI['place_now'])
                    self.turn('haan', final=True)
                self.assertEqual(self.call['outcome'], 'ordered')


class GateRehearsalNinthDecember(RetailerCall):
    """Findings from the 12-call gate rehearsal on 9 December (typed, not spoken)."""

    def test_a_boxes_question_keeps_the_rest_of_the_sentence(self):
        # "Livon ke 2 carton aur Set Wet ke 10": Set Wet was lost while the boxes were asked about.
        self.call = self.desk.start('R063')
        self.identify()
        self.turn('livon serum 50 ml ke 2 carton aur set wet deodorant ke 10 piece')
        self.assertEqual(self.call['transcript'][-1]['text'], HI['boxes'])
        self.turn('11 packet')
        self.assertEqual(self.call['cart'], {'P013': 11, 'P015': 10})

    def test_a_stock_limit_keeps_the_lines_already_understood(self):
        with closing(connect(self.path)) as db, db:
            db.execute("UPDATE stock SET units=1 WHERE distributor='D001' AND sku='P006'")
        self.identify()
        self.turn('livon 50 ml ke 13, aur saffola gold 1 litre ke 5')
        self.assertEqual(self.call['cart'], {'P013': 13})
        self.assertEqual(self.call['pending'], ['P006'])
        self.turn('chalo saffola 1 hi de do')  # the pack just discussed, not "which Saffola?"
        self.assertEqual(self.call['cart'], {'P013': 13, 'P006': 1})

    def test_declining_the_offer_and_ordering_another_product_in_one_turn(self):
        for words in ('No, not Saffola. Actually let me speak in English. Add 5 packs of the aloe vera one also.',
                      'nahi saffola nahi, aloe vera ke 5 daal do'):
            with self.subTest(words=words):
                self.call = self.desk.start('R002')
                self.identify()
                self.turn('parachute 500 ml ke 10 packet bhej do')
                self.assertEqual(self.call['phase'], 'cross')
                self.turn(words)
                self.assertEqual(self.call['cart'], {'P001': 10, 'P005': 5})

    def test_a_delivery_problem_without_the_word_complaint_is_logged(self):
        self.call = self.desk.start('R007')
        self.identify()
        self.turn('pichhle hafte jo saffola gold 5 litre bheja tha, uske do can ka seal khula hua tha, customer wapas de gaye')
        self.assertEqual([kind for kind, _ in self.tasks()], ['complaint'])
        self.assertEqual(self.call['cart'], {})

    def test_refusing_to_order_today_offers_a_callback(self):
        self.call = self.desk.start('R083')
        self.identify()
        self.turn('nahi ji abhi order nahi dena')
        self.assertEqual(self.call['phase'], 'callback_offer')

    def test_identity_denials_in_devanagari_or_naming_another_shop_end_the_call(self):
        for words in ('हाँ बोलिए लेकिन यह मॉडर्न किराना नहीं है', 'No, this is Sharma Medical'):
            with self.subTest(words=words):
                self.call = self.desk.start('R002')
                self.turn(words)
                self.assertEqual(self.call['outcome'], 'wrong_contact')
                self.assertNotIn('Parachute', self.call['transcript'][-1]['text'])

    def test_a_problem_said_after_confirming_the_shop_is_not_a_denial(self):
        self.call = self.desk.start('R063')
        for words in ('haan mahalaxmi mart, store pe koi nahi hai abhi', 'haan mahalaxmi mart, pichla maal nahi aaya'):
            with self.subTest(words=words):
                self.call = self.desk.start('R063')
                self.turn(words)
                self.assertNotEqual(self.call['outcome'], 'wrong_contact')


class CompoundTurns(RetailerCall):
    """Default mode with a key: a turn that says several things at once is read whole by the model
    (stand-in here), with the last question and the basket; the application still checks every action."""

    SAID = 'Chaar bottle bachi hain, chhe aur bhej do, aur pichhli baar Gold ki jagah Active aaya tha.'

    def read(self, *actions):
        self.asked = []

        def stand_in(catalog, context):
            self.asked.append(context)
            return list(actions) or None
        self.desk.splitter = stand_in

    def start_r007(self):
        self.call = self.desk.start('R007')
        self.identify()
        self.turn('aap hi bata do')                        # asked, the agent suggests the most due product
        self.assertEqual(self.call['pending'], ['P018'])   # suggested: Nihar Naturals 500 ml

    def complaint(self):
        return {'action': 'complaint', 'items': []}

    def test_shelf_count_order_and_complaint_in_one_turn(self):
        self.start_r007()
        self.read({'action': 'observation', 'items': [{'sku': 'P018', 'qty': 4, 'boxes': False}]},
                  {'action': 'order', 'items': [{'sku': 'P018', 'qty': 6, 'boxes': False}]}, self.complaint())
        reply = self.turn(self.SAID)
        self.basket({'P018': 6})
        self.assertEqual(self.call['shelf_stock'], {'P018': 4})
        self.assertEqual([kind for kind, _ in self.tasks()], ['complaint'])
        self.assertIn(HI['complaint'], reply)
        self.assertIn('Agent is waiting for', self.asked[0])
        self.assertIn('Basket: empty', self.asked[0])
        self.assertEqual(self.orders(), [])               # still needs the read-back and a yes

    def test_a_size_number_is_not_a_quantity(self):
        # sarvam-105b, live, 9 Dec, as the fallback: "saffola gold 1 litre 5" read as 5 of the 5-litre pack and
        # 1 of the 1-litre. The said size names the 1-litre pack and "1" is its size, so the reading is refused
        # and the rules keep the turn; a correct reading (5 of the 1-litre pack) is kept.
        said = 'tel rees raha tha poora carton chipchipa ho gaya, aur saffola gold 1 litre 5 bhej do'
        self.identify()

        def fallback(*reading):
            self.desk.model = lambda catalog, context: {'action': 'order', 'items': list(reading),
                                                        'kind': '', 'when': '', 'language': ''}
        fallback({'sku': 'P007', 'qty': 5, 'boxes': False}, {'sku': 'P006', 'qty': 1, 'boxes': False})
        self.turn(said)
        self.basket({})
        fallback({'sku': 'P006', 'qty': 5, 'boxes': False})
        self.turn(said)
        self.basket({'P006': 5})

    def test_a_product_named_only_in_the_complaint_is_not_ordered(self):
        self.start_r007()
        self.turn('nahi')                                  # nothing is being discussed now
        # The model guesses Saffola Active from "Gold ki jagah Active": the application refuses the guess,
        # keeps the 6 and asks which product.
        self.read({'action': 'order', 'items': [{'sku': 'P008', 'qty': 6, 'boxes': False}]}, self.complaint())
        reply = self.turn(self.SAID)
        self.basket({})
        self.assertEqual([kind for kind, _ in self.tasks()], ['complaint'])
        self.assertTrue(reply.startswith(HI['complaint']))
        self.assertTrue(reply.endswith(HI['which'].format(qty=6)))
        self.turn('nihar 500 ml')
        self.basket({'P018': 6})

    def test_the_model_may_itself_ask_which_product(self):
        self.start_r007()
        self.turn('nahi')
        self.read(self.complaint(), {'action': 'clarify', 'kind': 'product', 'qty': 6, 'items': []})
        self.assertTrue(self.turn(self.SAID).endswith(HI['which'].format(qty=6)))

    def test_stock_is_still_checked(self):
        with closing(connect(self.path)) as db, db:
            db.execute("UPDATE stock SET units=3 WHERE distributor='D001' AND sku='P018'")
        self.start_r007()
        self.read({'action': 'order', 'items': [{'sku': 'P018', 'qty': 6, 'boxes': False}]}, self.complaint())
        reply = self.turn(self.SAID)
        self.basket({})
        self.assertIn('3', reply)

    def test_a_simple_turn_stays_with_the_rules(self):
        self.read({'action': 'order', 'items': [{'sku': 'P020', 'qty': 3, 'boxes': False}]})
        self.identify()
        self.turn('parachute 500 ml ke 10')
        self.basket({'P001': 10})
        self.assertEqual(self.asked, [])

    def test_identity_is_checked_before_any_reading(self):
        self.call = self.desk.start('R007')
        self.read({'action': 'order', 'items': [{'sku': 'P018', 'qty': 6, 'boxes': False}]}, self.complaint())
        self.turn('Nahi, ye Sharma Medical hai. 4 bachi hain, 6 bhej do')
        self.assertEqual(self.call['outcome'], 'wrong_contact')
        self.assertEqual(self.asked, [])

    def test_a_basket_line_the_words_do_not_name_is_not_assumed(self):
        # The agent has just offered Nihar; the model puts the 4 and the 6 on the Saffola Gold line instead.
        self.start_r007()
        self.turn('saffola gold 1 litre ke 5')
        self.assertEqual(self.call['phase'], 'cross')
        self.read({'action': 'observation', 'items': [{'sku': 'P006', 'qty': 4, 'boxes': False}]},
                  {'action': 'order', 'items': [{'sku': 'P006', 'qty': 6, 'boxes': False}]}, self.complaint())
        reply = self.turn(self.SAID)
        self.basket({'P006': 5})
        self.assertNotIn('shelf_stock', self.call)
        self.assertTrue(reply.endswith(HI['which'].format(qty=6)))

    def test_a_complaint_still_asks_the_open_question_when_the_rest_is_set_aside(self):
        self.start_r007()
        # An order with a number nobody said is set aside; the complaint must not leave the retailer hanging.
        self.read(self.complaint(), {'action': 'order', 'items': [{'sku': 'P018', 'qty': 9, 'boxes': False}]})
        reply = self.turn(self.SAID)
        self.assertTrue(reply.rstrip().endswith('?'), reply)


class UnclearListener(RetailerCall):
    """Reported on the current build, 10 Dec: "Yes, I work next door. You've reached the shop opposite Modern
    Kirana Store." was taken as the outlet's yes, and the agent read out what the shop bought last time.
    When who is listening is unclear, the agent asks one direct question before saying anything about the outlet."""

    SHOP = 'Modern Kirana Store'   # R002, the call every test here starts with

    def assert_nothing_disclosed(self, reply):
        self.assertFalse(self.call['verified'])
        self.assertEqual((self.call['cart'], self.call['pending'], self.call.get('offered')), ({}, [], None))
        # What the retailer hears: no product, no pack count, no "days ago", no past order.
        for product in self.catalog.products.values():
            self.assertNotIn(product['Product_Name'], reply)
        self.assertNotRegex(reply, r'\d')
        language = TEXT[self.call['language']]
        for key in ('history', 'previous', 'need'):
            self.assertNotIn(language[key].split('{')[0].strip(), reply)

    def direct_question(self):
        return TEXT[self.call['language']]['who_check'].format(shop=self.SHOP)

    def test_works_next_door_is_asked_directly_then_a_plain_yes_verifies(self):
        reply = self.turn("Yes, I work next door. You've reached the shop opposite Modern Kirana Store.")
        self.assert_nothing_disclosed(reply)
        self.assertEqual(reply, self.direct_question())
        reply = self.turn('Yes, this is Modern Kirana Store.')
        self.assertTrue(self.call['verified'])
        self.assertNotEqual(reply, self.direct_question())

    def test_no_to_the_direct_question_ends_the_call_without_disclosure(self):
        self.turn("Yes, I work next door. You've reached the shop opposite Modern Kirana Store.")
        reply = self.turn('No.')
        self.assert_nothing_disclosed(reply)
        self.assertEqual(self.call['outcome'], 'wrong_contact')
        self.assertEqual([kind for kind, _ in self.tasks()], ['wrong_contact'])

    def test_still_unclear_after_the_direct_question_offers_a_callback_only(self):
        self.turn('haan ji, main bagal wali dukaan se bol raha hoon')
        self.assertEqual(self.call['transcript'][-1]['text'], self.direct_question())
        reply = self.turn('main bas padosi hoon, malik bahar gaye hain')
        self.assert_nothing_disclosed(reply)
        self.assertEqual(self.call['phase'], 'callback_offer')

    def test_unsure_in_hindi_is_asked_directly(self):
        reply = self.turn('हाँ, शायद, मैं सामने वाली दुकान से हूँ')
        self.assert_nothing_disclosed(reply)
        self.assertEqual(reply, self.direct_question())

    def test_a_yes_heard_only_by_the_model_never_verifies(self):
        # An identity answer the rules cannot place goes to the model; its "yes" is not the retailer's own.
        self.desk.model = lambda catalog, context: {'action': 'yes', 'items': [], 'kind': '', 'when': '', 'language': ''}
        reply = self.turn('dukaan pe aaj bheed hai')
        self.assert_nothing_disclosed(reply)
        self.assertEqual(reply, self.direct_question())
        self.turn('हाँ जी, यही दुकान है')
        self.assertTrue(self.call['verified'])

    def test_a_plain_yes_still_verifies_at_once(self):
        reply = self.turn('हाँ जी, बताइए')
        self.assertTrue(self.call['verified'])
        self.assertNotEqual(reply, self.direct_question())


class SimulatedRetailerGaps(RetailerCall):
    """Two wordings the simulated retailers (tools/simulate_retailers.py) used on 10 December."""

    def drafted(self):
        self.identify()
        self.turn('पैराशूट 500 ml 15 पैक')
        self.turn('Review order')
        self.assertEqual(self.call['phase'], 'review')

    def test_a_go_ahead_that_repeats_the_read_back_places_the_order(self):
        for words in ('Haan, yahi order hai. 15 pack Parachute 500 ml. Confirm kar dijiye.',
                      'हाँ, यही ऑर्डर है। 15 पैक पैराशूट 500 ml. कन्फर्म कर दीजिए।'):
            with self.subTest(words=words):
                self.call = self.desk.start('R002')
                self.drafted()
                self.turn(words, final=True)
                self.assertEqual(len(self.orders()), 1)

    def test_a_repeat_with_anything_different_does_not_place_it(self):
        for words in ('Haan, 20 pack Parachute 500 ml, confirm kar dijiye',
                      '15 pack Parachute 500 ml aur 2 Saffola Gold, confirm',
                      'Nahi ruko, 15 pack Parachute 500 ml',
                      '15 pack Parachute 500 ml confirm kar doge?'):
            with self.subTest(words=words):
                self.call = self.desk.start('R002')
                self.drafted()
                self.turn(words)
                self.assertEqual(self.orders(), [])

    def test_a_count_turned_down_then_the_wanted_count(self):
        for words in ('parachute 500 ml 8 pack nahi chahiye, 20 pack rakhiye',
                      'पैराशूट 500 ml नहीं, 8 पैक नहीं चाहिए। 20 पैक रखिए।'):
            with self.subTest(words=words):
                self.call = self.desk.start('R002')
                self.identify()
                self.turn(words)
                self.basket({'P001': 20})


class CorrectionDuringAnOffer(RetailerCall):
    """10 Dec smoke test: "15 ki jagah 20" after the agent offered another product went to the offered product."""

    def test_the_old_number_names_the_basket_line(self):
        for words in ('15 ki jagah 20 kar do', '20 instead of 15', 'make it 20, not 15', '15 nahi, 20 kar do'):
            with self.subTest(words=words):
                self.call = self.desk.start('R002')
                self.identify()
                self.turn('पैराशूट 500 ml 15 पैक')
                self.assertTrue(self.call['offered'])          # the agent has moved on to suggest another product
                self.turn(words)
                self.basket({'P001': 20})

    def test_a_number_that_is_no_basket_line_is_not_a_swap(self):
        self.identify()
        self.turn('पैराशूट 500 ml 15 पैक')
        offered = self.call['offered']
        self.turn('5 ki jagah 2 kar do')
        self.assertEqual(self.call['cart'].get('P001'), 15)
        self.assertNotIn(offered.get('sku', 'none'), [k for k, q in self.call['cart'].items() if q == 5])


class NeedFirstOpening(RetailerCall):
    """10 Dec review: every call opened with "you took 9 last time, want 9?" and ended at two items. As in the
    brief's sample dialogue, the agent now asks what is needed, gives history as context when a product comes
    up, and suggests a count only when asked."""

    def test_opens_by_asking_what_is_needed(self):
        self.identify()
        self.assertEqual(self.call['transcript'][-1]['text'], HI['need'])
        self.assertIsNone(self.call['offered'])

    def test_a_named_product_gets_its_history_and_an_open_count_question(self):
        self.identify()
        reply = self.turn('parachute aloe vera kam hai')
        self.assertIn('9 पैक लिए थे', reply)              # R002's last purchase, as context
        self.assertTrue(reply.endswith('इस बार कितने पैक चाहिए?'), reply)
        self.basket({})
        self.turn('12')
        self.basket({'P005': 12})

    def test_asked_to_suggest_the_agent_recommends_a_count(self):
        self.identify()
        reply = self.turn('aap hi bata do kya bhejna hai')
        self.assertEqual(self.call['offered']['sku'], 'P005')
        self.assertIn('क्या इस बार', reply)

    def test_nahi_bas_to_the_cross_sell_reads_back(self):
        self.identify()
        self.turn('पैराशूट 500 ml 6 पैक और Saffola Active 1 litre 2')
        self.assertEqual(self.call['phase'], 'cross')
        self.turn('nahi bas')
        self.assertEqual(self.call['phase'], 'review')
        self.basket({'P001': 6, 'P008': 2})


class CallbackOfferWordings(RetailerCall):
    """30-retailer simulation, 10 Dec: three ways the callback offer went wrong."""

    def test_yes_go_ahead_but_busy_verifies(self):
        self.turn('हाँ, बात हो रही है। बोलो, क्या चाहिए? मेरे पास ज्यादा टाइम नहीं है।')
        self.assertTrue(self.call['verified'])
        self.assertEqual(self.call['transcript'][-1]['text'], HI['need'])

    def test_no_callback_talk_now_carries_on(self):
        self.turn('nahi abhi time nahi hai')
        self.assertEqual(self.call['phase'], 'callback_offer')
        self.turn('अरे नहीं, अभी बात कर लो। जल्दी बताओ क्या ऑर्डर देना है।')
        self.assertIsNone(self.call['outcome'])
        self.assertEqual(self.tasks(), [])
        self.identify('haan')

    def test_callback_ki_koi_zaroorat_nahi_books_nothing(self):
        self.identify()
        self.turn('नहीं आज कुछ नहीं चाहिए')
        self.assertEqual(self.call['phase'], 'callback_offer')
        self.turn('नहीं नहीं, callback की कोई ज़रूरत नहीं है। आज मैं कुछ भी order नहीं कर रहा।', final=True)
        self.assertEqual(self.call['outcome'], 'declined')
        self.assertEqual(self.tasks(), [])


class SpokenGateTenthDecember(RetailerCall):
    """The reduced spoken gate (10 Dec) and a review of the same build."""

    def test_an_order_and_bas_itna_hi_in_one_breath_reads_back(self):
        self.identify()
        reply = self.turn('Parachute 500 ml 6 packs, bas itna hi')
        self.basket({'P001': 6})
        self.assertEqual(self.call['phase'], 'review')
        self.assertIn('₹1,056', reply)

    def test_a_different_count_for_the_offered_product_is_the_retailers(self):
        self.identify()
        self.turn('पैराशूट कोकोनट ऑयल 500 मिलीलीटर का 100 लगा दो।')
        offered = self.call['offered']
        self.turn('I would like 5 packs.')
        self.assertEqual(self.call['cart'][offered['sku']], 5)

    def test_two_sizes_answer_which_pack(self):
        self.call = self.desk.start('R061')
        self.identify('हाँ, बोलिए।')
        self.turn('सफोला गोल्ड के 6 पैक बेच दो।')
        self.assertEqual(self.call['phase'], 'disambiguate')
        self.turn('1 लीटर के 3 पैकेट भेज दो और 5 लीटर के 2 पैकेट।')
        self.basket({'P006': 3, 'P007': 2})

    def test_bech_do_is_not_the_number_two(self):
        self.identify()
        self.turn('पैराशूट 500 ml के 3 बेच दो')
        self.basket({'P001': 3})

    def test_damage_in_devanagari_is_a_complaint(self):
        self.identify()
        self.turn('पिछली बार आप लोगों ने हेयर क्रीम डैमेज भेजी थी।')
        self.assertEqual([kind for kind, _ in self.tasks()], ['complaint'])
        self.basket({})

    def test_name_and_size_answer_which_pack(self):
        self.call = self.desk.start('R061')
        self.identify('हाँ, कहो।')
        self.turn('सफोला के डब्बे खत्म हो गए हैं, 5 भेज दो।')
        self.assertEqual(self.call['phase'], 'disambiguate')
        self.turn('सफोला ओट्स 500 ग्राम के 5 पैकेट भेज दो।')
        self.basket({'P009': 5})

    def test_grams_never_pick_a_bottle(self):
        self.call = self.desk.start('R061')
        self.identify('हाँ, कहो।')
        self.turn('parachute')
        self.assertEqual(self.call['phase'], 'disambiguate')
        self.turn('500 ग्राम')                            # the only gram pack is hair cream: said aloud as 5 × 100 g
        self.assertNotIn('P001', self.call['pending'])
        self.assertNotIn('P001', self.call['cart'])
