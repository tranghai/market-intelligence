"""A refusal is written down with the rights of mi_app, which may add events but not read them."""
import unittest

import psycopg

from integration import DB_READY, gateway_connection
from mi.harness.infrastructure.postgres.security_events import record_security_event


@unittest.skipUnless(DB_READY, "needs PGDATABASE (a built database)")
class SecurityEventsTest(unittest.TestCase):
    def test_a_refused_tool_is_kept_with_its_agent(self):
        conn = gateway_connection()
        self.addCleanup(conn.close)
        record_security_event(conn, "allowlist_block", {"agent": "origin_rules", "tool": "search_web"})
        with psycopg.connect(autocommit=True) as admin:
            kept = admin.execute("SELECT event_type, severity, detail FROM ops.security_events "
                                 "ORDER BY security_event_id DESC LIMIT 1").fetchone()
        self.assertEqual(kept, ("allowlist_block", "high", {"agent": "origin_rules", "tool": "search_web"}))
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            conn.execute("SELECT * FROM ops.security_events")


if __name__ == "__main__":
    unittest.main()
