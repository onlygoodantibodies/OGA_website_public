"""The object-storage backend, with one botocore session for the whole process.

``S3Storage`` keeps its connection per thread *and* per storage instance, and
each one built its own ``boto3.Session``, which loads botocore's whole S3 service
model. The site has four threads and several storages (the media bucket, and one
attachments storage per file field), so it could hold sixteen copies of the same
model. Measured 22 Dec 2026, four threads by four storages: 228 MB, against
64 MB with the session shared. The instance has 512 MB.

Only the *session* is shared. A boto3 resource is not thread-safe, so each
thread still gets its own, as django-storages intends; creating one from a
shared session is not safe either, which is what the lock is for.
"""
import threading

from storages.backends.s3 import S3Storage

_lock = threading.RLock()
_sessions = {}


class SharedSessionS3Storage(S3Storage):

    def _create_session(self):
        key = (self.session_profile, self.access_key, self.secret_key,
               self.security_token)
        with _lock:
            if key not in _sessions:
                _sessions[key] = super()._create_session()
            return _sessions[key]

    @property
    def connection(self):
        if getattr(self._connections, "connection", None) is not None:
            return self._connections.connection
        with _lock:
            return super().connection

    @property
    def unsigned_connection(self):
        if getattr(self._unsigned_connections, "connection", None) is not None:
            return self._unsigned_connections.connection
        with _lock:
            return super().unsigned_connection
