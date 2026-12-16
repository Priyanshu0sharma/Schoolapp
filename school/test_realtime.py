"""Check Realtime capability scoping and wire compatibility."""

import json
import os
import subprocess
import unittest
from unittest.mock import Mock, patch

from school.realtime import b64url, notification_subscription, seal


class RealtimeTest(unittest.TestCase):
    def test_matches_official_sdk_fingerprint(self):
        secret = "nrt_live_1" + b64url(bytes(range(32)))
        query = "SELECT id FROM school_example.notifications WHERE id = $1::integer"
        script = """
            import { createRealtime, rawSql } from '@neon/realtime/server';
            const input = JSON.parse(await new Promise(resolve => {
                let data = '';
                process.stdin.on('data', part => { data += part; });
                process.stdin.on('end', () => resolve(data));
            }));
            const client = createRealtime({secret: input.secret, db: 'neondb'});
            console.log(JSON.stringify(await client.seal({query: rawSql(input.query, [123])})));
        """
        result = subprocess.run(["node", "--input-type=module", "-e", script],
                                input=json.dumps({"secret": secret, "query": query}),
                                capture_output=True, text=True, check=True, timeout=10)
        self.assertEqual(seal(secret, "neondb", query, [123])["queryFingerprint"],
                         json.loads(result.stdout)["queryFingerprint"])

    def test_subscription_shows_only_notification_revisions(self):
        db = Mock()
        db.execute.return_value.fetchone.return_value = {"name": "neondb"}
        settings = {"NEON_REALTIME_URL": "wss://realtime.example.com/query", "NEON_REALTIME_SECRET": "test"}
        modules = {"notifications": True, "attendance": True, "academics": False}
        with patch.dict(os.environ, settings), patch("school.realtime.seal", return_value={}) as issuer:
            result = notification_subscription(db, "elm-school", {"id": 17, "session_expiry": 1234}, "session-hash", modules)
            self.assertEqual(result["url"], settings["NEON_REALTIME_URL"])
            _, database, query, parameters, expiry = issuer.call_args.args
            self.assertEqual(database, "neondb")
            self.assertTrue(query.startswith("SELECT n.id"))
            self.assertIn('"school_elm_school".notifications', query)
            self.assertIn('"school_elm_school".sessions', query)
            self.assertEqual(parameters, [17, "session-hash", "attendance", "notifications"])
            self.assertEqual(expiry, 1234)
            self.assertIsNone(notification_subscription(db, "elm-school", {}, "", {"notifications": False}))
