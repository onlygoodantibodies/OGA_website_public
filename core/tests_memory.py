"""The two causes of the 22 Dec 2026 out-of-memory restart stay fixed.

Both fail silently: the site works, only heavier, until it is killed.
"""
import threading
from unittest import mock

from django.core.signals import request_finished
from django.test import SimpleTestCase, override_settings

from OGA_website import media_storage, memory


@override_settings(AWS_ACCESS_KEY_ID="test", AWS_SECRET_ACCESS_KEY="test",
                   AWS_S3_ENDPOINT_URL="http://127.0.0.1:9")
class OneStorageSessionPerProcessTests(SimpleTestCase):

    def test_threads_and_storages_share_a_session_but_not_a_connection(self):
        import boto3
        stores = [media_storage.SharedSessionS3Storage(bucket_name=n) for n in "ab"]
        got, barrier = [], threading.Barrier(4)

        def work():
            barrier.wait()
            got.extend(s.connection for s in stores)

        with mock.patch.dict(media_storage._sessions, clear=True), \
                mock.patch("storages.backends.s3.boto3.Session",
                           wraps=boto3.Session) as made:
            threads = [threading.Thread(target=work) for _ in range(4)]
            [t.start() for t in threads]
            [t.join() for t in threads]
        self.assertEqual(made.call_count, 1)
        self.assertEqual(len({id(c) for c in got}), 8)

    def test_the_attachments_storage_uses_it(self):
        from pipeline.storages import attachment_storage
        with self.settings(USE_R2=True, AWS_STORAGE_BUCKET_NAME="b"):
            self.assertIsInstance(attachment_storage(),
                                  media_storage.SharedSessionS3Storage)


class MemoryIsHandedBackTests(SimpleTestCase):

    def setUp(self):
        self.trim = mock.Mock()
        for patch in (mock.patch.object(memory, "_malloc_trim", self.trim),
                      mock.patch.object(memory, "_last", float("-inf"))):
            patch.start()
            self.addCleanup(patch.stop)

    def _size(self, size):
        return mock.patch.object(memory, "resident_bytes", return_value=size)

    def test_a_large_process_trims_when_a_request_ends_and_not_twice_running(self):
        with self._size(memory.THRESHOLD_BYTES + 1):
            request_finished.send(sender=None)
            request_finished.send(sender=None)
        self.assertEqual(self.trim.call_count, 1)

    def test_a_small_process_is_left_alone(self):
        with self._size(memory.THRESHOLD_BYTES - 1):
            request_finished.send(sender=None)
        self.trim.assert_not_called()
