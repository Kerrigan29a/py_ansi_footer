# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Run examples from the package and the modules behind its public exports."""

import doctest
import unittest
from typing import Optional

import ansi_footer
from ansi_footer import estimators


def load_tests(
    loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: Optional[str]
) -> unittest.TestSuite:
    modules = {getattr(ansi_footer, name).__module__ for name in ansi_footer.__all__}
    for module in sorted(modules | {ansi_footer.__name__, estimators.__name__}):
        tests.addTests(doctest.DocTestSuite(module))
    return tests
