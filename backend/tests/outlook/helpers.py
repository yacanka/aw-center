"""Scheduling helpers for real file-cache capability concurrency tests."""

from contextlib import contextmanager
from unittest.mock import patch


@contextmanager
def synchronized_file_cache_consumers(key, lock_barrier, add_barrier):
    from django.core.cache.backends.filebased import FileBasedCache

    from awcenter.cache_locks import cache_entry_lock

    original_has_key = FileBasedCache.has_key

    def synchronized_lock(requested_key):
        if requested_key == key:
            lock_barrier.wait(timeout=10)
        return cache_entry_lock(requested_key)

    def synchronized_has_key(backend, requested_key, *args, **kwargs):
        present = original_has_key(backend, requested_key, *args, **kwargs)
        if requested_key == f"{key}:consumed":
            add_barrier.wait(timeout=10)
        return present

    # Both consumers must reach the lock before either begins file I/O.
    # Keep the barrier for regressions to the former non-atomic add fence.
    with (
        patch("outlook.views.cache_entry_lock", synchronized_lock),
        patch.object(FileBasedCache, "has_key", synchronized_has_key),
    ):
        yield


def consume_file_cache_in_process(directory, capability, owner_id, lock_barrier, add_barrier, results):
    import django

    django.setup()
    from django.test import override_settings
    from outlook.views import cache_key, consume_attachment_capability

    with (
        override_settings(CACHES={
            "default": {
                "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
                "LOCATION": directory,
            },
        }),
        synchronized_file_cache_consumers(cache_key(capability), lock_barrier, add_barrier),
    ):
        results.put(consume_attachment_capability(capability, owner_id) is not None)
