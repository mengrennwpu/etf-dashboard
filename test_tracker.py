import unittest
from tracker import report, portfolio_series

class ReportTests(unittest.TestCase):
    def test_same_date_and_weighted_aggregate(self):
        data = {'510050': {'2025-12-31': (100, 2), '2026-01-05': (100, 2), '2026-01-06': (110, 2)},
                '510300': {'2025-12-31': (300, 3), '2026-01-05': (300, 3), '2026-01-06': (330, 3)}}
        result = report(data, '2026-01-06', ['510050', '510300'])
        self.assertEqual(result['total']['day_pct'], 10)
        self.assertEqual(result['total']['year_ratio'], 110)
        self.assertEqual(result['total']['value'], 1210)
        self.assertIsNone(result['total']['d5'])

    def test_missing_member_does_not_become_zero_or_stale(self):
        data = {'510050': {'2026-01-05': (100, 2), '2026-01-06': (110, 2)},
                '510300': {'2026-01-05': (300, 3)}}
        result = report(data, '2026-01-06', ['510050', '510300'])
        self.assertIsNone(result['rows'][1]['shares'])
        self.assertIsNone(result['total']['shares'])
        self.assertEqual(result['total']['coverage'], 1)

    def test_portfolio_flow_requires_same_members_and_same_day_prices(self):
        data = {'a': {'2026-11-23': (10, 2), '2026-11-24': (12, 3), '2026-11-25': (13, 5),
                      '2026-11-26': (15, None), '2026-11-27': (16, 5)},
                'b': {'2026-11-23': (20, 4), '2026-11-24': (19, 4),
                      '2026-11-26': (18, 4), '2026-11-27': (19, 4)}}
        points = portfolio_series(data, ['a', 'b'], '2026-11-27')
        self.assertEqual(points[1]['flow'], 2)
        self.assertIsNone(points[2]['shares'])
        self.assertIsNone(points[3]['delta'])
        self.assertEqual(points[4]['flow'], 9)

    def test_reference_flow_keeps_holiday_and_rejects_share_mismatch(self):
        before, after = '2024-02-08', '2024-02-19'
        data = {'a': {before: (10, 2), after: (12, 3)}}
        reference = {'a': {before: (10, 2, None), after: (12, 3, 5)}}
        result = portfolio_series(data, ['a'], after, reference)[-1]
        self.assertEqual(result['flow'], 5)
        self.assertEqual(result['delta'], 2)
        data['a'][before] = (11, 2)
        self.assertIsNone(portfolio_series(data, ['a'], after, reference)[-1]['flow'])

if __name__ == '__main__':
    unittest.main()
