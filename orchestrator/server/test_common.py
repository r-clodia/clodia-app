"""The tests of `clodia_common` (clodia-platform#749), run with this suite.

`common/` has no CI job of its own: it is installed into both backends, and
the orchestrator suite is where its tests are loaded.
"""
from __future__ import annotations

import unittest


def load_tests(loader: unittest.TestLoader, tests, pattern):
    import clodia_common.test_oslayer as oslayer_tests
    import clodia_common.test_paths as paths_tests
    tests.addTests(loader.loadTestsFromModule(oslayer_tests))
    tests.addTests(loader.loadTestsFromModule(paths_tests))
    return tests
