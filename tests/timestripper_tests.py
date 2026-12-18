#!/usr/bin/env python3
#
# (C) Pywikibot team, 2014-2026
#
# Distributed under the terms of the MIT license.
#
"""Tests for archivebot.py/Timestripper."""
from __future__ import annotations

import datetime
import re
import unittest
from contextlib import suppress
from types import SimpleNamespace

from pywikibot.textlib import TimeStripper
from pywikibot.time import TZoneFixedOffset
from tests.aspects import TestCase


MatchObject = type(re.search('', ''))


class TestTimeStripperCase(TestCase):

    """Basic class to test the TimeStripper class."""

    cached = True

    def setUp(self) -> None:
        """Set up test cases."""
        super().setUp()
        self.ts = TimeStripper(self.get_site())


class TestTimeStripperWithNoDigitsAsMonths(TestTimeStripperCase):

    """Test cases for TimeStripper methods."""

    family = 'wikipedia'
    code = 'fr'

    def test_last_match_and_replace(self) -> None:
        """Test that pattern matches and removes items correctly."""
        txt_with_one_match = 'this string has 3000, 1999 and 3000 in it'
        txt_with_two_match = 'this string has 1998, 1999 and 3000 in it'
        txt_with_no_match = 'this string has no match'
        pat = self.ts.patterns.year

        txt, m = self.ts._last_match_and_replace(txt_with_one_match, pat)
        self.assertEqual('this string has 3000, @@@@ and 3000 in it', txt)
        self.assertIsInstance(m, MatchObject)
        self.assertEqual(m.groupdict(), {'year': '1999'})
        self.assertEqual(m.start(), 22)

        txt, m = self.ts._last_match_and_replace(txt_with_two_match, pat)
        self.assertEqual('this string has @@@@, @@@@ and 3000 in it', txt)
        self.assertIsInstance(m, MatchObject)
        self.assertEqual(m.groupdict(), {'year': '1999'})
        self.assertEqual(m.start(), 22)

        self.assertEqual(
            self.ts._last_match_and_replace(txt_with_no_match, pat),
            (txt_with_no_match, None))

        txt_with_one_match = 'this string has XXX, YYY and février in it'
        txt_with_two_match = 'this string has XXX, mars and février in it'
        txt_with_three_match = 'this string has avr, mars and février in it'
        txt_with_no_match = 'this string has no match'
        pat = self.ts.patterns.month

        txt, m = self.ts._last_match_and_replace(txt_with_one_match, pat)
        self.assertEqual('this string has XXX, YYY and @@@@@@@ in it', txt)
        self.assertIsInstance(m, MatchObject)
        self.assertEqual(m.groupdict(), {'month': 'février'})
        self.assertEqual(m.start(), 29)

        txt, m = self.ts._last_match_and_replace(txt_with_two_match, pat)
        self.assertEqual('this string has XXX, @@@@ and @@@@@@@ in it', txt)
        self.assertIsInstance(m, MatchObject)
        self.assertEqual(m.groupdict(), {'month': 'février'})
        self.assertEqual(m.start(), 30)

        txt, m = self.ts._last_match_and_replace(txt_with_three_match, pat)
        self.assertEqual('this string has @@@, @@@@ and @@@@@@@ in it', txt)
        self.assertIsInstance(m, MatchObject)
        self.assertEqual(m.groupdict(), {'month': 'février'})
        self.assertEqual(m.start(), 30)

        self.assertEqual(
            self.ts._last_match_and_replace(txt_with_no_match, pat),
            (txt_with_no_match, None))

    def test_hour(self) -> None:
        """Test that correct hour is matched."""
        txt_hour_in_range = '7 février 2010 à 23:00 (CET)'
        txt_hour_out_of_range = '7 février 2010 à 24:00 (CET)'

        self.assertIsNotNone(self.ts.timestripper(txt_hour_in_range))
        self.assertIsNone(self.ts.timestripper(txt_hour_out_of_range))


class TestTimeStripperWithDigitsAsMonths(TestTimeStripperCase):

    """Test cases for TimeStripper methods."""

    family = 'wikipedia'
    code = 'cs'

    def test_last_match_and_replace(self) -> None:
        """Test that pattern matches and removes items correctly."""
        txt_with_one_match = 'this string has XX. YY. 12. in it'
        txt_with_two_match = 'this string has XX. 1. 12. in it'
        txt_with_three_match = 'this string has 1. 1. 12. in it'
        txt_with_no_match = 'this string has no match'
        pat = self.ts.patterns.month

        txt, m = self.ts._last_match_and_replace(txt_with_one_match, pat)
        self.assertEqual('this string has XX. YY. 12. in it', txt)
        self.assertIsInstance(m, MatchObject)
        self.assertEqual(m.groupdict(), {'month': '12.'})
        self.assertEqual(m.start(), 24)

        txt, m = self.ts._last_match_and_replace(txt_with_two_match, pat)
        self.assertEqual('this string has XX. 1. 12. in it', txt)
        self.assertIsInstance(m, MatchObject)
        self.assertEqual(m.groupdict(), {'month': '12.'})
        self.assertEqual(m.start(), 23)

        txt, m = self.ts._last_match_and_replace(txt_with_three_match, pat)
        self.assertEqual('this string has @@ 1. 12. in it', txt)
        self.assertIsInstance(m, MatchObject)
        self.assertEqual(m.groupdict(), {'month': '12.'})
        self.assertEqual(m.start(), 22)

        self.assertEqual(
            self.ts._last_match_and_replace(txt_with_no_match, pat),
            (txt_with_no_match, None))


class TestTimeStripperNumberAndDate(TestTimeStripperCase):

    """Test cases for lines with (non-year) numbers and timestamps."""

    family = 'wikipedia'
    code = 'en'

    def test_four_digit_is_not_year_with_no_timestamp(self) -> None:
        """A 4-digit number should not be mistaken as year (w/o timestamp)."""
        self.assertIsNone(
            self.ts.timestripper(
                '2000 people will meet on 16 December at 22:00 (UTC).'))

    def test_four_digit_is_not_year_with_timestamp(self) -> None:
        """A 4-digit number should not be mistaken as year (w/ timestamp)."""
        self.assertEqual(
            self.ts.timestripper(
                '2000 people will attend. --12:12, 14 December 2015 (UTC)'),
            datetime.datetime(
                2015, 12, 14, 12, 12, tzinfo=TZoneFixedOffset(0, 'UTC')))


class TestTimeStripperLanguage(TestCase):

    """Test cases for English language."""

    sites = {
        'cswiki': {
            'family': 'wikipedia',
            'code': 'cs',
            'match': '3. 2. 2011, 19:48 (UTC) 7. 2. 2010 19:48 (UTC)',
        },
        'enwiki': {
            'family': 'wikipedia',
            'code': 'en',
            'match': '3 February 2011 19:48 (UTC) '
                     '7 February 2010 19:48 (UTC)',
            'nomatch': '3. 2. 2011, 19:48 (UTC) 7. 2. 2010 19:48 (UTC)',
        },
        'fawiki': {
            'family': 'wikipedia',
            'code': 'fa',
            'match': '۳ فوریهٔ  ۲۰۱۱، ساعت ۱۹:۴۸ (UTC) '
                     '۷ فوریهٔ  ۲۰۱۰، ساعت ۱۹:۴۸ (UTC)',
            'nomatch': '۳ ۲ ۲۰۱۴ ۱۹:۴۸ (UTC) ۷ ۲ ۲۰۱۰ ۱۹:۴۸ (UTC)',
        },
        'frwiki': {
            'family': 'wikipedia',
            'code': 'fr',
            'match': '3 février 2011 à 19:48 (CET) '
                     '7 février 2010 à 19:48 (CET)',
            'nomatch': '3 March 2011 19:48 (CET) 7 March 2010 19:48 (CET)',
        },
        'kowiki': {
            'family': 'wikipedia',
            'code': 'ko',
            'match': '2011년 2월 3일 (수) 19:48 (KST) '
                     '2010년 2월 7일 (수) 19:48 (KST)',
        },
        'nowiki': {
            'family': 'wikipedia',
            'code': 'no',
            'match': '3. feb 2011 kl. 19:48 (CET) '
                     '7. feb 2010 kl. 19:48 (UTC)',
        },
        'ptwiki': {
            'family': 'wikipedia',
            'code': 'pt',
            'match': '19h48min de 3 de fevereiro de 2011‎ (UTC) 19h48min '
                     'de 7 de fevereiro de 2010‎ (UTC)',
        },
        'viwiki': {
            'family': 'wikipedia',
            'code': 'vi',
            'match': '19:48, ngày 3 tháng 2 năm 2011 (UTC) '
                     '19:48, ngày 7 tháng 2 năm 2010 (UTC)',
            'match2': '16:41, ngày 15 tháng 9 năm 2001 (UTC) 16:41, '
                      'ngày 12 tháng 9 năm 2008 (UTC)',
            'match3': '21:18, ngày 13 tháng 8 năm 2011 (UTC) 21:18, '
                      'ngày 14 tháng 8 năm 2014 (UTC)',
            'nomatch1': '21:18, ngày 13 March 8 năm 2011 (UTC) 21:18, '
                        'ngày 14 March 8 năm 2014 (UTC)',
        },
    }

    cached = True

    def test_timestripper_match(self, key) -> None:
        """Test that correct date is matched."""
        self.ts = TimeStripper(self.get_site(key))

        tzone = TZoneFixedOffset(self.ts.site.siteinfo['timeoffset'],
                                 self.ts.site.siteinfo['timezone'])

        txt_match = self.sites[key]['match']

        res = datetime.datetime(2010, 2, 7, 19, 48, tzinfo=tzone)

        self.assertEqual(self.ts.timestripper(txt_match), res)

        if 'match2' not in self.sites[key]:
            return

        txt_match = self.sites[key]['match2']

        res = datetime.datetime(2008, 9, 12, 16, 41, tzinfo=tzone)

        self.assertEqual(self.ts.timestripper(txt_match), res)

        if 'match3' not in self.sites[key]:
            return  # pragma: no cover

        txt_match = self.sites[key]['match3']

        res = datetime.datetime(2014, 8, 14, 21, 18, tzinfo=tzone)

        self.assertEqual(self.ts.timestripper(txt_match), res)

    def test_timestripper_nomatch(self, key) -> None:
        """Test that correct date is not matched."""
        self.ts = TimeStripper(self.get_site(key))
        txt_no_match = self.sites[key].get(
            'nomatch', '3 March 2011 19:48 (UTC) 7 March 2010 19:48 (UTC)')

        self.assertIsNone(self.ts.timestripper(txt_no_match))

        if 'nomatch1' not in self.sites[key]:
            return

        txt_no_match = self.sites[key]['nomatch1']
        self.assertIsNone(self.ts.timestripper(txt_no_match))


class TestTimeStripperTreatSpecialText(TestTimeStripperCase):

    """Test special text behaviour (comments, hyperlinks, wikilinks)."""

    family = 'wikisource'
    code = 'en'

    date = '06:57 06 June 2015 (UTC)'
    fake_date = '05:57 06 June 2015 (UTC)'
    tzone = TZoneFixedOffset(0, 'UTC')
    expected_date = datetime.datetime(2015, 6, 6, 6, 57, tzinfo=tzone)

    def test_timestripper_match_comment(self) -> None:
        """Test that comments are correctly matched."""
        ts = self.ts

        txt_match = self.date + '<!--a test comment-->'
        exp_match = 'a test comment'
        self.assertEqual(ts._comment_pat.search(txt_match)[1], exp_match)

    def test_timestripper_match_hyperlink(self) -> None:
        """Test that hyperlinks are correctly matched."""
        ts = self.ts

        txt_match = '[http://test.org | a link]'
        exp_match = '[http://test.org | a link]'
        self.assertEqual(ts._hyperlink_pat.search(txt_match).group(),
                         exp_match)

    def test_timestripper_match_wikilink(self) -> None:
        """Test that wikilinks are correctly matched."""
        ts = self.ts

        txt_match = '[[wikilink|a wikilink with no date]]'
        exp_match_link = 'wikilink'
        exp_match_anchor = '|a wikilink with no date'
        self.assertEqual(ts._wikilink_pat.search(txt_match)['link'],
                         exp_match_link)
        self.assertEqual(ts._wikilink_pat.search(txt_match)['anchor'],
                         exp_match_anchor)

    def test_timestripper_match_comment_with_date(self) -> None:
        """Test that dates in comments are correctly matched."""
        ts = self.ts.timestripper

        txt_match = self.date + '<!--' + self.fake_date + '-->'
        self.assertEqual(ts(txt_match), self.expected_date)

        txt_match = '<!--' + self.fake_date + '-->' + self.date
        self.assertEqual(ts(txt_match), self.expected_date)

        txt_match = '<!--' + self.date + '-->' + self.fake_date
        self.assertEqual(ts(txt_match), self.expected_date)

        txt_match = '<!--comment|' + self.date + '-->' + self.fake_date
        self.assertEqual(ts(txt_match), self.expected_date)

    def test_timestripper_skip_hyperlink(self) -> None:
        """Test that dates in hyperlinks are correctly skipped."""
        ts = self.ts.timestripper

        txt_match = self.date + '[http://' + self.fake_date + ']'
        self.assertEqual(ts(txt_match), self.expected_date)

        txt_match = '[http://' + self.fake_date + ']' + self.date
        self.assertEqual(ts(txt_match), self.expected_date)

        txt_match = (f'{self.date} [http://www.org | link with date '
                     f'{self.fake_date}]')
        self.assertEqual(ts(txt_match), self.expected_date)

        txt_match = '[http://' + self.fake_date + ']' + self.date
        self.assertEqual(ts(txt_match), self.expected_date)

    def test_timestripper_skip_hyperlink_and_do_not_connect(self) -> None:
        """Test that skipping hyperlinks will not make gaps shorter."""
        ts = self.ts.timestripper

        txt_match = (
            f'{self.date[:9]}[http://example.com Here is long enough text]'
            f'{self.date[9:]}'
        )
        self.assertIsNone(ts(txt_match))

    def test_timestripper_match_wikilink_with_date(self) -> None:
        """Test that dates in wikilinks are correctly matched."""
        ts = self.ts.timestripper

        txt_match = self.date + '[[' + self.fake_date + ']]'
        self.assertEqual(ts(txt_match), self.expected_date)

        txt_match = '[[' + self.fake_date + ']]' + self.date
        self.assertEqual(ts(txt_match), self.expected_date)

        txt_match = '[[' + self.date + ']]' + self.fake_date
        self.assertEqual(ts(txt_match), self.expected_date)

        txt_match = '[[wikilink|' + self.date + ']]' + self.fake_date
        self.assertEqual(ts(txt_match), self.expected_date)

    def test_timestripper_skip_wikilink_and_do_not_connect(self) -> None:
        """Test that skipping wikilinks will not make gaps shorter."""
        ts = self.ts.timestripper

        txt_match = (f'{self.date[:9]}[[Here is long enough text]]'
                     f'{self.date[9:]}')
        self.assertIsNone(ts(txt_match))

        txt_match = self.date[:9] + '[[foo]]' + self.date[9:]
        self.assertEqual(ts(txt_match), self.expected_date)

    def test_timestripper_skip_html(self) -> None:
        """Test dates in html are correctly skipped."""
        ts = self.ts.timestripper

        txt_match = '<div ' + self.fake_date + '>'
        self.assertIsNone(ts(txt_match))

        txt_match = self.date + '<div ' + self.fake_date + '>'
        self.assertEqual(ts(txt_match), self.expected_date)


class TestTimeStripperDoNotArchiveUntil(TestTimeStripperCase):

    """Test cases for Do Not Archive Until templates.

    See https://commons.wikimedia.org/wiki/Template:DNAU and
    https://en.wikipedia.org/wiki/Template:Do_not_archive_until.
    """

    family = 'wikisource'
    code = 'en'

    username = '[[User:DoNotArchiveUntil]]'
    date = '06:57 06 June 2015 (UTC)'
    user_and_date = username + ' ' + date
    tzone = TZoneFixedOffset(0, 'UTC')

    def test_timestripper_match(self) -> None:
        """Test that dates in comments are correctly recognised."""
        ts = self.ts

        txt_match = '<!-- [[User:Do___ArchiveUntil]] ' + self.date + ' -->'
        res = datetime.datetime(2015, 6, 6, 6, 57, tzinfo=self.tzone)
        self.assertEqual(ts.timestripper(txt_match), res)

        txt_match = '<!-- --> <!-- ' + self.user_and_date + ' <!-- -->'
        res = datetime.datetime(2015, 6, 6, 6, 57, tzinfo=self.tzone)
        self.assertEqual(ts.timestripper(txt_match), res)

        txt_match = '<!-- ' + self.user_and_date + ' -->'
        res = datetime.datetime(2015, 6, 6, 6, 57, tzinfo=self.tzone)
        self.assertEqual(ts.timestripper(txt_match), res)

    def test_timestripper_match_only(self) -> None:
        """Test that latest date is used instead of other dates."""
        ts = self.ts

        later_date = '10:57 06 June 2015 (UTC)'
        txt_match = '<!-- --> ' + self.user_and_date + ' <!-- -->' + later_date
        res = datetime.datetime(2015, 6, 6, 10, 57, tzinfo=self.tzone)
        self.assertEqual(ts.timestripper(txt_match), res)

        earlier_date = '02:57 06 June 2015 (UTC)'
        txt_match = '<!-- ' + self.user_and_date + ' --> ' + earlier_date
        res = datetime.datetime(2015, 6, 6, 6, 57, tzinfo=self.tzone)
        self.assertEqual(ts.timestripper(txt_match), res)


class TestTimeStripperSpanishMonths(TestCase):

    """Offline tests for Spanish month normalization and isolation."""

    net = False
    tzone = TZoneFixedOffset(0, 'UTC')

    _STANDARD_ES_MONTHS = (
        ('enero', 'ene'), ('febrero', 'feb'), ('marzo', 'mar'),
        ('abril', 'abr'), ('mayo', 'may'), ('junio', 'jun'),
        ('julio', 'jul'), ('agosto', 'ago'), ('septiembre', 'sep'),
        ('octubre', 'oct'), ('noviembre', 'nov'), ('diciembre', 'dic'),
    )
    # MediaWiki commit 7d4c067ff6 (2026-12-04): title-case + full sep/may.
    _DEC2026_OVERRIDES = {
        'febrero': 'Feb', 'marzo': 'Mar', 'abril': 'Abr', 'mayo': 'mayo',
        'junio': 'Jun', 'julio': 'Jul', 'septiembre': 'Septiembre',
        'octubre': 'Oct', 'noviembre': 'Nov', 'diciembre': 'Dic',
    }
    # MediaWiki commit 261ae4fc3d (2025-08-25): full-word short names.
    _AUG2025_OVERRIDES = {
        'febrero': 'febrero', 'marzo': 'marzo', 'abril': 'abril',
        'mayo': 'mayo', 'octubre': 'octubre', 'noviembre': 'noviembre',
    }

    def _es_months(
        self,
        overrides: dict[str, str] | None = None,
    ) -> list[tuple[str, str]]:
        """Return Spanish month pairs with optional short-name overrides."""
        overrides = overrides or {}
        return [
            (long_name, overrides.get(long_name, short_name))
            for long_name, short_name in self._STANDARD_ES_MONTHS
        ]

    def _make_ts(
        self,
        lang: str,
        months_names: list[tuple[str, str]] | tuple[tuple[str, str], ...],
    ) -> TimeStripper:
        """Create a TimeStripper instance from offline site metadata."""
        site = SimpleNamespace(
            lang=lang,
            months_names=list(months_names),
            siteinfo={'timeoffset': 0, 'timezone': 'UTC'},
        )
        return TimeStripper(site)

    def _dt(
        self, year: int, month: int, day: int, hour: int, minute: int,
    ) -> datetime.datetime:
        """Return a UTC-offset aware datetime matching TimeStripper output."""
        return datetime.datetime(
            year, month, day, hour, minute, tzinfo=self.tzone)

    def _assert_all_es_mappings(self, ts: TimeStripper) -> None:
        """Assert all 12 Spanish abbreviations and full names map 1..12."""
        for num, (long_name, abbrev) in enumerate(
                self._STANDARD_ES_MONTHS, start=1):
            for key in (
                abbrev, abbrev.capitalize(), long_name, long_name.capitalize()
            ):
                with self.subTest(key=key, month=num):
                    self.assertEqual(ts.origNames2monthNum[key], num)

    def test_dec2026_localization_regression(self) -> None:
        """Test historical signatures against Dec 2026 es.json changes."""
        ts = self._make_ts('es', self._es_months(self._DEC2026_OVERRIDES))
        sep_dt = self._dt(2017, 9, 19, 20, 26)
        cases = (
            ('20:26 19 sep 2017 (UTC)', sep_dt),
            ('08:04 10 feb 2010 (UTC)', self._dt(2010, 2, 10, 8, 4)),
            ('14:33 3 may 2014 (UTC)', self._dt(2014, 5, 3, 14, 33)),
            ('10:17 30 dic 2008 (UTC)', self._dt(2008, 12, 30, 10, 17)),
            (
                'Hola, podría corregir esos traslados de tal modo que en la '
                'ficha si aparezca enlazado a Wikidata. Gracias. '
                '[[Usuario:Barú11|Barú]] '
                '[[File:GreenButton RightArrow.svg|20px]] '
                '[[Usuario discusión:Barú11|saki kanpak mensaje]] '
                '20:26 19 sep 2017 (UTC)',
                sep_dt,
            ),
            (
                '[Usuario discusión:Barú11|saki kanpak mensaje]] '
                '20:26 19 sep 2017 (UTC)\n',
                sep_dt,
            ),
        )
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(ts.timestripper(text), expected)
        self._assert_all_es_mappings(ts)

    def test_full_word_short_month_names(self) -> None:
        """Test parsing sep/oct when short names are full Spanish words."""
        title_full_overrides = {
            **self._AUG2025_OVERRIDES,
            'septiembre': 'Septiembre',
            'octubre': 'Octubre',
        }
        cases = (
            ('20:26 19 sep 2017 (UTC)', self._dt(2017, 9, 19, 20, 26)),
            ('15:37 10 oct 2010 (UTC)', self._dt(2010, 10, 10, 15, 37)),
            ('08:04 10 feb 2010 (UTC)', self._dt(2010, 2, 10, 8, 4)),
            ('14:33 3 may 2014 (UTC)', self._dt(2014, 5, 3, 14, 33)),
        )
        for variant, overrides in (
            ('261ae4fc3d', self._AUG2025_OVERRIDES),
            ('title_full', title_full_overrides),
        ):
            ts = self._make_ts('es', self._es_months(overrides))
            self._assert_all_es_mappings(ts)
            for text, expected in cases:
                with self.subTest(variant=variant, text=text):
                    self.assertEqual(ts.timestripper(text), expected)

    def test_spanish_month_case_variants(self) -> None:
        """Test Spanish month casing and invalid month rejection."""
        jan_dt = self._dt(2009, 1, 25, 0, 5)
        sep_dt = self._dt(2017, 9, 19, 20, 26)
        cases = (
            *((f'00:05 25 {m} 2009 (UTC)', jan_dt)
              for m in ('ene', 'Ene', 'enero', 'Enero')),
            *((f'20:26 19 {m} 2017 (UTC)', sep_dt)
              for m in ('sep', 'Sep', 'septiembre', 'Septiembre')),
        )
        for variant, overrides in (
            ('standard', None),
            ('dec2026', self._DEC2026_OVERRIDES),
        ):
            ts = self._make_ts('es', self._es_months(overrides))
            self._assert_all_es_mappings(ts)
            for text, expected in cases:
                with self.subTest(variant=variant, text=text):
                    self.assertEqual(ts.timestripper(text), expected)
            self.assertIsNone(ts.timestripper('20:26 19 Foo 2017 (UTC)'))

    def test_non_spanish_isolation(self) -> None:
        """Test that Spanish normalization does not alter other languages."""
        en_months = (
            ('January', 'Jan'), ('February', 'Feb'), ('March', 'Mar'),
            ('April', 'Apr'), ('May', 'May'), ('June', 'Jun'),
            ('July', 'Jul'), ('August', 'Aug'), ('September', 'September'),
            ('October', 'Oct'), ('November', 'Nov'), ('December', 'Dec'),
        )
        ts_en = self._make_ts('en', en_months)
        self.assertEqual(
            ts_en.timestripper('20:26 19 Jan 2017 (UTC)'),
            self._dt(2017, 1, 19, 20, 26),
        )
        self.assertIsNone(ts_en.timestripper('20:26 19 jan 2017 (UTC)'))
        self.assertIsNone(ts_en.timestripper('20:26 19 Sep 2017 (UTC)'))

        it_override = tuple(
            ('settembre', 'Settembre') if i == 9 else (f'mese{i}', f'm{i}')
            for i in range(1, 13)
        )
        ts_it = self._make_ts('it', it_override)
        for month_str in ('settembre', 'Settembre'):
            self.assertEqual(
                ts_it.timestripper(f'20:32 13 {month_str} 2009 (UTC)'),
                self._dt(2009, 9, 13, 20, 32),
            )
        self.assertIsNone(ts_it.timestripper('20:32 13 set 2009 (UTC)'))

        ts_it_std = self._make_ts('it', (
            ('settembre', 'set') if i == 9 else (f'mese{i}', f'm{i}')
            for i in range(1, 13)
        ))
        self.assertEqual(
            ts_it_std.timestripper('20:32 13 Set 2009 (UTC)'),
            self._dt(2009, 9, 13, 20, 32),
        )

        ts_vi = self._make_ts(
            'vi', ((f'tháng {i}', f'tháng {i}') for i in range(1, 13)))
        self.assertEqual(
            ts_vi.timestripper('19:48 7 Tháng 2 2010 (UTC)'),
            self._dt(2010, 2, 7, 19, 48),
        )
        self.assertIsNone(ts_vi.timestripper('19:48 7 thá 2010 (UTC)'))

        ts_hy = self._make_ts('hy', (
            ('Սեպտեմբեր', 'սեպտ.') if i == 9 else (f'ամիս{i}', f'ա{i}')
            for i in range(1, 13)
        ))
        self.assertEqual(
            ts_hy.timestripper('19:48 7 Սեպտ 2010 (UTC)'),
            self._dt(2010, 9, 7, 19, 48),
        )
        self.assertIsNone(ts_hy.timestripper('19:48 7 սեպ 2010 (UTC)'))


if __name__ == '__main__':
    with suppress(SystemExit):
        unittest.main()
