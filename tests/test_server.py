import json
import re
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

import server


class HostedServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = server.HOSTED, server.EXTERNAL_HOST, server.WORK
        cls.workspace = Path(tempfile.mkdtemp(prefix='converter-test-'))
        server.HOSTED = True
        server.WORK = cls.workspace
        cls.httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        cls.port = cls.httpd.server_address[1]
        server.EXTERNAL_HOST = f'127.0.0.1:{cls.port}'
        cls.base = f'http://127.0.0.1:{cls.port}'
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        shutil.rmtree(cls.workspace, ignore_errors=True)
        server.HOSTED, server.EXTERNAL_HOST, server.WORK = cls.original

    def setUp(self):
        with server.LOCK:
            server.JOBS.clear()
            server.REQUESTS.clear()

    def request(self, path, data=None, origin=None, token=None):
        headers = {}
        if data is not None:
            headers = {'Content-Type': 'application/json', 'Origin': origin or f'https://127.0.0.1:{self.port}',
                       'X-Luma-Token': server.TOKEN if token is None else token}
            data = json.dumps(data).encode()
        request = urllib.request.Request(self.base + path, data=data, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, response.read(), response.headers
        except urllib.error.HTTPError as response:
            return response.code, response.read(), response.headers

    def test_url_validation_and_origin_check(self):
        self.assertEqual(server.video_id('https://youtube.com/shorts/jNQXAC9IVRw?feature=share'), 'jNQXAC9IVRw')
        self.assertIsNone(server.video_id('https://youtube.com.evil.example/watch?v=jNQXAC9IVRw'))
        payload = {'url': 'https://youtu.be/jNQXAC9IVRw', 'format': 'mp3'}
        self.assertEqual(self.request('/api/jobs', payload, origin='https://elsewhere.example')[0], 403)
        self.assertEqual(self.request('/api/jobs', payload, token='bad')[0], 403)
        self.assertEqual(self.request('/api/jobs', {'url': 'https://example.com', 'format': 'mp3'})[0], 400)

    def test_concurrency_cap(self):
        payload = {'url': 'https://youtu.be/jNQXAC9IVRw', 'format': 'mp3'}
        with patch.object(server, 'run_job', return_value=None):
            self.assertEqual(self.request('/api/jobs', payload)[0], 202)
            self.assertEqual(self.request('/api/jobs', payload)[0], 202)
            status, body, _ = self.request('/api/jobs', payload)
        self.assertEqual(status, 429)
        self.assertIn('busy', json.loads(body)['error'])

    def test_rate_limit(self):
        import time
        with server.LOCK:
            server.REQUESTS.extend([time.time()] * server.RATE_LIMIT)
        payload = {'url': 'https://youtu.be/jNQXAC9IVRw', 'format': 'mp3'}
        status, body, headers = self.request('/api/jobs', payload)
        self.assertEqual(status, 429)
        self.assertIn('Too many', json.loads(body)['error'])
        self.assertEqual(headers['Retry-After'], '600')

    def test_expiry_and_active_download_protection(self):
        with server.LOCK:
            server.JOBS['a' * 32] = {'state': 'done', 'message': 'ok', 'finished': 100, 'downloads': 1}
            server.JOBS['b' * 32] = {'state': 'done', 'message': 'ok', 'finished': 100}
        server.cleanup_jobs(now=100 + server.JOB_TTL)
        self.assertIn('a' * 32, server.JOBS)
        self.assertNotIn('b' * 32, server.JOBS)

    def test_not_found_responses(self):
        status, body, headers = self.request('/missing')
        self.assertEqual(status, 404)
        self.assertIn(b'<h1>Page not found</h1>', body)
        self.assertTrue(headers['Content-Type'].startswith('text/html'))
        self.assertTrue(self.request('/api/missing')[2]['Content-Type'].startswith('application/json'))


if __name__ == '__main__':
    unittest.main()
