#!/usr/bin/env python3
"""Synthetic APM event/metric counterexamples; does not execute NRQL."""
import sqlite3
import unittest


class AgentSemantics(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript("""
            CREATE TABLE transactions(id, app, seconds, error);
            INSERT INTO transactions VALUES ('a','prod',0.2,0), ('b','prod',0.8,1), ('c','staging',2.0,1);
            CREATE TABLE metric_points(observations, seconds_sum, errors);
            INSERT INTO metric_points VALUES (90,18.0,0), (10,8.0,10);
            CREATE TABLE error_events(transaction_id);
            INSERT INTO error_events VALUES ('b'), ('b');
        """)

    def test_events_and_metrics_are_different_populations(self):
        events = self.db.execute("SELECT COUNT(*),AVG(seconds) FROM transactions WHERE app='prod'").fetchone()
        metrics = self.db.execute('SELECT SUM(observations),SUM(seconds_sum)/SUM(observations) FROM metric_points').fetchone()
        self.assertEqual(events, (2,0.5))
        self.assertEqual(metrics, (100,0.26))

    def test_error_events_are_not_unique_error_transactions(self):
        records = self.db.execute('SELECT COUNT(*) FROM error_events').fetchone()[0]
        requests = self.db.execute("SELECT COUNT(*) FROM transactions WHERE app='prod' AND error=1").fetchone()[0]
        self.assertEqual((records,requests), (2,1))

    def test_metric_point_count_is_not_request_count(self):
        self.assertEqual(self.db.execute('SELECT COUNT(*),SUM(observations),SUM(errors)*100.0/SUM(observations) FROM metric_points').fetchone(), (2,100,10.0))

    def test_common_app_filter_preserves_scoped_aggregates(self):
        repeated_filter = self.db.execute("""
            SELECT COUNT(*) FILTER (WHERE app = 'prod'),
                   AVG(seconds) FILTER (WHERE app = 'prod' AND error = 1)
            FROM transactions
        """).fetchone()
        outer_filter = self.db.execute("""
            SELECT COUNT(*), AVG(seconds) FILTER (WHERE error = 1)
            FROM transactions
            WHERE app = 'prod'
        """).fetchone()
        self.assertEqual(repeated_filter, outer_filter)
        self.assertEqual(outer_filter, (2, 0.8))

    def test_in_preserves_exact_string_disjunction(self):
        self.db.execute("INSERT INTO transactions VALUES ('d', 'Prod', 0.3, 0), ('e', NULL, 0.4, 0)")
        disjunction = self.db.execute("""
            SELECT id FROM transactions WHERE app = 'prod' OR app = 'staging' ORDER BY id
        """).fetchall()
        membership = self.db.execute("""
            SELECT id FROM transactions WHERE app IN ('prod', 'staging') ORDER BY id
        """).fetchall()
        self.assertEqual(disjunction, membership)
        self.assertEqual(membership, [('a',), ('b',), ('c',)])

    def test_membership_matches_join_with_unique_keys(self):
        unique_join_count = self.db.execute("""
            SELECT COUNT(*) FROM transactions
            JOIN (SELECT DISTINCT transaction_id FROM error_events) AS errors
            ON transactions.id = errors.transaction_id
        """).fetchone()[0]
        membership_count = self.db.execute("""
            SELECT COUNT(*) FROM transactions
            WHERE id IN (SELECT transaction_id FROM error_events)
        """).fetchone()[0]
        duplicate_join_count = self.db.execute("""
            SELECT COUNT(*) FROM transactions JOIN error_events
            ON transactions.id = error_events.transaction_id
        """).fetchone()[0]
        self.assertEqual((unique_join_count, membership_count, duplicate_join_count), (1, 1, 2))


if __name__ == '__main__':
    unittest.main(verbosity=2)
