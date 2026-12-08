"""The ten interruption scenarios in the plan, each spoken three ways."""
from tests.call_case import RetailerCall


class InterruptionScenarios:
    # Each triple represents equivalent retailer intentions. Hinglish retains
    # the outlet's Hindi preference until the retailer requests a switch.
    def words(self, english, hindi, hinglish):
        return (english, hindi, hinglish)[self.variant]

    def begin(self):
        self.identify(self.words('Yes', 'हाँ', 'haan'))
        if self.variant == 0:
            self.turn('Speak English')

    def six_oils(self):
        self.turn(self.words('Six packs of Parachute 500 ml', 'पैराशूट ५०० मिली के छह पैक',
                             'Parachute 500 ml ke chhe pack dena'))
        self.basket({'P001': 6})

    def review(self):
        self.turn(self.words('Review order', 'ऑर्डर सुनाओ', 'order ka total batao'))

    def test_I01_interrupt_quantity_with_price(self):
        self.begin()
        self.turn(self.words('I need Parachute 500 ml', 'पैराशूट ५०० मिली चाहिए',
                             'Parachute 500 ml chahiye'))
        self.basket({})
        reply = self.turn(self.words('First, what is the price of Livon 50 ml?',
                                     'पहले लिवॉन ५० मिली का भाव बताइए',
                                     'Pehle Livon 50 ml ka daam batao'))
        self.assertIn('84', reply)
        self.basket({})
        self.turn(self.words('Six packs of the oil', 'तेल के छह पैक', 'tel ke chhe pack'))
        self.basket({'P001': 6})

    def test_I02_two_items_and_a_question(self):
        self.begin()
        reply = self.turn(self.words(
            'Send six packs of Parachute 500 ml and two packs of Saffola Gold 1 litre. What is the price of Livon 50 ml?',
            'पैराशूट ५०० मिली के छह पैक और सफोला गोल्ड एक लीटर के दो पैक भेजो। लिवॉन ५० मिली का भाव क्या है?',
            'Parachute 500 ml ke chhe pack aur Saffola Gold 1 litre ke do pack bhejna. Livon 50 ml ka rate kya hai?'))
        self.basket({'P001': 6, 'P006': 2})
        self.assertIn('84', reply)

    def test_I03_correct_only_one_of_two_lines(self):
        self.begin()
        self.six_oils()
        self.turn(self.words('Saffola Gold 1 litre, 2 packs', 'सफोला गोल्ड १ लीटर के दो पैक',
                             'Saffola Gold 1 litre ke do pack'))
        self.basket({'P001': 6, 'P006': 2})
        self.review()
        self.readback({'P001': 6, 'P006': 2})
        self.turn(self.words('Make the 500 ml fifteen', '५०० मिली वाले पंद्रह कर दें',
                             '500 ml wale pandrah kar do'))
        self.confirm({'P001': 15, 'P006': 2}, self.words('confirm', 'पक्का', 'haan confirm kar dijiye'))

    def test_I04_confirm_during_optional_offer(self):
        self.begin()
        self.six_oils()
        self.assertIsNotNone(self.call['offered'], 'Expected an optional product offer')
        self.turn(self.words('confirm', 'पक्का', 'haan confirm kar dijiye'))
        self.basket({'P001': 6})

    def test_I05_decline_and_request_callback(self):
        self.begin()
        request = self.words('No order today, but call me next week',
                             'आज ऑर्डर नहीं चाहिए, अगले हफ्ते फोन करना',
                             'nahi chahiye abhi, agle hafte phone karna')
        self.turn(request)
        self.basket({})
        tasks = self.tasks()
        self.assertEqual([t[0] for t in tasks], ['callback'])
        self.assertIn(self.words('next week', 'अगले हफ्ते', 'agle hafte'), tasks[0][1])
        self.assertIsNotNone(self.call['outcome'])

    def test_I06_complaint_during_order(self):
        self.begin()
        self.six_oils()
        request = self.words('The last order arrived with the wrong quantity.',
                             'शिकायत है, पिछली बार सामान कम आया था।',
                             'Pichhle order ki complaint hai, maal kam aaya tha.')
        self.turn(request)
        self.basket({'P001': 6})
        [(kind, note)] = self.tasks()
        self.assertEqual(kind, 'complaint')
        self.assertTrue(note.startswith(request + ' | Last order on record: '), note)
        self.assertIsNone(self.call['outcome'], 'Retailer must be able to continue this draft')
        self.review()
        self.confirm({'P001': 6}, self.words('confirm', 'पक्का', 'haan confirm kar dijiye'))

    def test_I07_switch_language_with_open_quantity(self):
        # Same Hindi-speaking outlet; switch request may be made in any script.
        self.identify()
        self.six_oils()
        self.turn(self.words('Saffola Gold 1 litre', 'सफोला गोल्ड १ लीटर', 'Saffola Gold 1 litre'))
        self.basket({'P001': 6})
        self.turn(self.words('Speak English', 'अंग्रेजी में बात करें', 'English mein baat karein'))
        self.assertEqual(self.call['language'], 'English')
        self.basket({'P001': 6})
        self.turn('Two packs')
        self.basket({'P001': 6, 'P006': 2})

    def test_I08_accept_only_available_alternative(self):
        self.begin()
        reply = self.turn(self.words('Livon 100 ml, three packs', 'लिवॉन १०० मिली के तीन पैक',
                                     'Livon 100 ml ke teen pack'))
        self.assertIn('50 ml', reply)
        self.basket({})
        self.turn(self.words('Yes, three packs of the 50 ml', 'हाँ, ५० मिली के तीन पैक',
                             'Haan, 50 ml ke teen pack'))
        self.basket({'P013': 3})

    def test_I09_unclear_correction_needs_repetition(self):
        self.begin()
        self.six_oils()
        self.review()
        words = self.words('Make it ten', 'दस कर दीजिए', 'das kar do')
        reply = self.turn(words, confidence=0.23)
        self.basket({'P001': 6})
        self.assertRegex(reply.lower(), 'again|repeat|फिर')
        self.turn(words, confidence=0.98)
        self.readback({'P001': 10})

    def test_I10_remove_and_restore_with_new_quantity(self):
        self.begin()
        self.six_oils()
        self.turn(self.words('Remove Parachute 500 ml', 'पैराशूट ५०० मिली हटा दो',
                             'Parachute 500 ml hata do'))
        self.basket({})
        self.turn(self.words('Actually send two packs of Parachute 500 ml',
                             'पैराशूट ५०० मिली के दो पैक भेज दो', 'Parachute 500 ml ke do pack dena'))
        self.review()
        self.confirm({'P001': 2}, self.words('confirm', 'पक्का', 'haan confirm kar dijiye'))


class English(InterruptionScenarios, RetailerCall):
    variant = 0


class Hindi(InterruptionScenarios, RetailerCall):
    variant = 1


class Hinglish(InterruptionScenarios, RetailerCall):
    variant = 2
