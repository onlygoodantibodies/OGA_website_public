"""Handing memory back to the system once a heavy request is over.

Cropping a figure decodes it, up to 240 MB, and closes it again. The memory is
then free, but glibc keeps it for the process rather than returning it, one pool
per thread. So the instance climbed with each figure and never came down: 402 to
529 MB of 512 MiB over two cropper saves on 22 Dec 2026, and it was killed an
hour later by an ordinary request. Reproduced locally with four threads: 405 MB
after the work had finished, 127 MB after ``malloc_trim``.

So after a request, if the process is large, ask for the free memory back. It
hangs off ``request_finished`` rather than the cropper's views because anything
heavy leaves the same residue, and a list of heavy views is a list somebody
forgets to add to. The health check is a request too, every five seconds, so a
trim skipped for being too soon after the last one is not skipped for long.

Off Linux/glibc this does nothing.
"""
import ctypes
import logging
import os
import threading
import time

logger = logging.getLogger(__name__)

#: Below this there is room to spare and nothing to gain. The app rests at
#: about 160 MB after a start.
THRESHOLD_BYTES = 250 * 1024 * 1024
#: At most this often, so a process that is legitimately large does not trim
#: after every request.
MIN_SECONDS_BETWEEN = 10

_lock = threading.Lock()
_last = float("-inf")

try:
    _malloc_trim = ctypes.CDLL("libc.so.6").malloc_trim
except (OSError, AttributeError):
    _malloc_trim = None


def resident_bytes():
    """What the process holds now, or 0 where that cannot be read."""
    try:
        with open("/proc/self/statm") as fh:
            return int(fh.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
    except (OSError, ValueError, IndexError):
        return 0


def release_if_large(**_kwargs):
    """Return freed memory to the system. True if it was asked for."""
    global _last
    if _malloc_trim is None:
        return False
    before = resident_bytes()
    if before < THRESHOLD_BYTES or not _lock.acquire(blocking=False):
        return False
    try:
        if time.monotonic() - _last < MIN_SECONDS_BETWEEN:
            return False
        _malloc_trim(0)
        _last = time.monotonic()
    finally:
        _lock.release()
    freed = before - resident_bytes()
    if freed > 20 * 1024 * 1024:
        logger.warning("memory: returned %d MB, now %d MB",
                       freed >> 20, (before - freed) >> 20)
    return True


def connect():
    from django.core.signals import request_finished
    request_finished.connect(release_if_large, dispatch_uid="oga_release_memory")
