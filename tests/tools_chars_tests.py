#!/usr/bin/env python3
#
# (C) Pywikibot team, 2015-2026
#
# Distributed under the terms of the MIT license.
"""Test tools.chars package."""
from __future__ import annotations

import unicodedata
import unittest
from contextlib import suppress

from pywikibot.tools import chars
from tests.aspects import TestCase


class CharsTestCase(TestCase):

    """General test case testing the module."""

    net = False

    def test_replace(self) -> None:
        """Test replace_invisible."""
        self.assertEqual(
            chars.replace_invisible('Hello world!'), 'Hello world!')
        self.assertEqual(
            chars.replace_invisible('\u200eRTL\u200f'), '<200e>RTL<200f>')

    def test_contains(self) -> None:
        """Test contains_invisible."""
        self.assertFalse(chars.contains_invisible('Hello world!'))
        self.assertTrue(chars.contains_invisible('\u200eRTL\u200f'))

    def test_category_cf(self) -> None:
        """Test that all characters in _category_cf are actually in Cf."""
        invalid = {}
        # Cn are undefined characters (and were defined later in Unicode)
        for char in chars._category_cf:
            cat = unicodedata.category(char)
            if cat not in ('Cf', 'Cn'):
                invalid[char] = cat  # pragma: no cover
        self.assertIsEmpty(invalid.items())

    def test_url2string_empty_encodings(self) -> None:
        """Test url2string raises ValueError for empty encodings."""
        with self.assertRaisesRegex(ValueError, 'encodings must not be empty'):
            chars.url2string('abc%20def', [])


if __name__ == '__main__':
    with suppress(SystemExit):
        unittest.main()
