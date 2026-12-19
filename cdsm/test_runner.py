"""Test runner that isolates Django's cache between individual tests.

Cached gallery/marketplace pages would otherwise survive a TestCase rollback
(locmem is not part of the database transaction), letting one test observe a
previous test's cached page. Clearing before every test keeps caching enabled
during the suite without cross-test bleed.
"""

from unittest.runner import TextTestResult

from django.core.cache import cache
from django.test.runner import DiscoverRunner


class CacheClearingResultMixin:
    def startTest(self, test):
        cache.clear()
        return super().startTest(test)


class CDSMTestRunner(DiscoverRunner):
    def get_test_runner_kwargs(self):
        kwargs = super().get_test_runner_kwargs()
        result_class = kwargs.get("resultclass") or TextTestResult
        kwargs["resultclass"] = type(
            "CacheClearingTextTestResult",
            (CacheClearingResultMixin, result_class),
            {},
        )
        return kwargs
