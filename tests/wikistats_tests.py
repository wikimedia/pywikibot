#!/usr/bin/env python3
#
# (C) Pywikibot team, 2014-2026
#
# Distributed under the terms of the MIT license.
#
"""Test cases for the WikiStats dataset."""
from __future__ import annotations

import sys
import unittest
from contextlib import suppress
from types import NoneType
from unittest.mock import patch

from pywikibot.data.wikistats import WikiStats
from tests.aspects import TestCase


class WikiStatsTestCase(TestCase):

    """Test WikiStats dump."""

    net = True

    def test_sort_numeric(self) -> None:
        """Test sorted results."""
        keys = ('good', 'prefix', 'total')

        ws = WikiStats()
        data = ws.sorted('wikipedia', 'total')
        top = data[0]
        bottom = data[-1]

        for key in keys:
            with self.subTest(key=key):
                self.assertIn(key, top)
                self.assertIn(key, bottom)

        for key in top:
            self.assertIsInstance(key, (str, NoneType))

        self.assertIsInstance(top['good'], str)
        self.assertIsInstance(top['total'], str)
        self.assertIsInstance(bottom['good'], str)
        self.assertIsInstance(bottom['total'], str)

        self.assertGreater(int(top['total']), int(bottom['good']))
        self.assertGreater(int(top['good']), int(bottom['good']))
        self.assertGreater(int(top['total']), int(bottom['total']))

    def test_sort_alphabetic(self) -> None:
        """Test alphabetic sorted results."""
        ws = WikiStats()
        for reverse in (True, False):
            last = ' ~'[reverse]  # first and last printable ASCII
            data = ws.sorted('wikisource', 'prefix', reverse=reverse)
            with self.subTest(reverse=reverse):
                for entry in data:
                    code = entry['prefix']
                    if reverse:
                        self.assertGreater(last, code)
                    else:
                        self.assertLess(last, code)
                    last = code

    def test_sorting_order(self) -> None:
        """Test sorting order of languages_by_size."""
        family = 'wikipedia'
        ws = WikiStats()
        data = ws.get_dict(family)
        last = sys.maxsize
        last_code = ''
        for code in ws.languages_by_size(family):
            curr = int(data[code]['good'])
            self.assertGreaterEqual(
                last, curr,
                f'{code} ({curr}) is greater than {last_code} ({last}).')
            last = curr
            last_code = code

    def test_wikipedia(self) -> None:
        """Test WikiStats wikipedia data content."""
        ws = WikiStats()
        data = ws.get_dict('wikipedia')
        self.assertIsInstance(data, dict)
        self.assertIn('en', data)
        self.assertIn('ht', data)
        self.assertGreater(int(data['en']['total']), int(data['en']['good']))
        data = data['en']
        self.assertTrue(all(isinstance(key, str)
                            for key in data if key is not None))
        self.assertIsInstance(data['total'], str)
        self.assertIn('prefix', data)
        self.assertIn('total', data)

    def test_wikisource(self) -> None:
        """Test WikiStats wikisource data content."""
        ws = WikiStats()
        data = ws.get_dict('wikisource')
        self.assertIsInstance(data, dict)
        self.assertIn('en', data)
        self.assertIn('id', data)
        self.assertGreater(int(data['fr']['total']), int(data['fr']['good']))
        data = data['fr']
        self.assertTrue(all(isinstance(key, str)
                            for key in data if key is not None))
        self.assertIsInstance(data['total'], str)
        self.assertIn('prefix', data)
        self.assertIn('total', data)


class WikiStatsOfflineTestCase(TestCase):

    """Offline tests for WikiStats."""

    net = False

    def test_sorted_empty(self) -> None:
        """Test sorted() returns an empty list when table data is empty."""
        ws = WikiStats()
        with patch.object(ws, 'get', return_value=[]):
            self.assertEqual(ws.sorted('wikipedia', 'total'), [])


if __name__ == '__main__':
    with suppress(SystemExit):
        unittest.main()
