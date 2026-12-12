import os
import unittest
from unittest.mock import patch

from tools import live_demo as demo


class LiveDemo(unittest.TestCase):
    @patch.dict(os.environ, {"DEMO_ORIGIN": "https://example.org"})
    @patch.object(demo, "next_start", 0)
    @patch.object(demo, "perform", return_value={"checks": [], "frames": []})
    def test_fixed_request_and_capacity(self, run):
        def request(**changes):
            env = dict(PATH_INFO="/mix", HTTP_ORIGIN="https://example.org",
                       REQUEST_METHOD="POST", HTTP_X_REAPER_DEMO="1")
            status = []
            demo.application(dict(env, **changes), lambda s, h: status.append(s[:3]))
            return int(status[0])
        self.assertEqual(request(REQUEST_METHOD="OPTIONS"), 204)
        self.assertEqual(request(HTTP_ORIGIN=""), 403)
        self.assertEqual(request(QUERY_STRING="script=test"), 404)
        self.assertEqual(request(CONTENT_LENGTH="5"), 400)
        self.assertEqual(request(HTTP_X_REAPER_DEMO=""), 400)
        with demo.lock:
            self.assertEqual(request(), 409)
        run.assert_not_called()
        self.assertEqual(request(), 200)
        self.assertEqual(request(), 429)
        run.assert_called_once_with()
