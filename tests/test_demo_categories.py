import unittest
from server.finance import seed_case, build_answer
from server.fixtures import demo_file


class DemoCategoriesTest(unittest.TestCase):
    def test_every_advertised_category_has_traceable_results(self):
        case = seed_case()
        documents = {d['id'] for d in case['documents']}
        for question in ['Show gold schemes', 'Show loans and debt', 'Show stocks',
                         'Show term insurance', 'Show life insurance', 'Show tax',
                         'Show recurring transfers']:
            with self.subTest(question=question):
                answer = build_answer(case, question, use_model=False)
                ids = {i for s in answer['sections'] for i in s.get('transactionIds', [])}
                self.assertTrue(ids)
                for row in case['transactions']:
                    if row['id'] in ids:
                        self.assertIn(row['documentId'], documents)
                        content, _, _ = demo_file(row['documentId'])
                        self.assertIn(row['reference'], content.decode())

    def test_supporting_documents_open_and_totals_do_not_duplicate_receipts(self):
        case = seed_case()
        for doc in case['documents']:
            self.assertTrue(demo_file(doc['id'])[0])
        answer = build_answer(case, 'Add gold and insurance together', use_model=False)
        self.assertEqual(answer['sections'][-1]['totalPaise'], 2248000)
        for category in ['debt', 'insurance', 'tax']:
            self.assertTrue(any(t['category'] == category and t['status'] == 'documented'
                                for t in case['transactions']))
