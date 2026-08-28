#!/usr/bin/env python3
#
# (C) Pywikibot team, 2014-2026
#
# Distributed under the terms of the MIT license.
#
"""Tests for archivebot scripts."""
from __future__ import annotations

import re
import unittest
from contextlib import suppress
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pywikibot
from pywikibot import config
from pywikibot.exceptions import Error
from pywikibot.textlib import TimeStripper
from scripts import archivebot
from tests import unittest_print
from tests.aspects import TestCase


THREADS = {
    'als': 4, 'ar': 1, 'bar': 0, 'bg': 0, 'bjn': 1, 'bs': 0, 'ca': 5, 'ckb': 2,
    'cs': 0, 'de': 1, 'en': 25, 'eo': 2, 'es': 13, 'fa': 2, 'fr': 25, 'frr': 2,
    'hi': 0, 'hr': 2, 'hu': 5, 'id': 3, 'it': 25, 'ja': 4, 'la': 0, 'lt': 1,
    'nl': 9, 'nn': 0, 'no': 0, 'pdc': 25, 'pfl': 3, 'pl': 8, 'pt': 0, 'ro': 1,
    'ru': 20, 'scn': 2, 'simple': 1, 'sr': 0, 'sv': 5, 'th': 1, 'tr': 7,
    'ug': 0, 'uk': 1, 'vi': 1, 'zh': 4, 'zh-yue': 2,
}

THREADS_WITH_UPDATED_FORMAT = {
    'eo': 1, 'pdc': 1, 'uz': 0,
}


class TestArchiveBotFunctionsWithSites(TestCase):

    """Test functions dependent to sites in archivebot."""

    sites = {
        'enwiki': {
            'family': 'wikipedia',
            'code': 'en',
        },
        'frwikt': {
            'family': 'wiktionary',
            'code': 'fr',
        },
        'jawiki': {
            'family': 'wikipedia',
            'code': 'ja',
        }
    }

    def test_str2localized_duration_English(self) -> None:
        """Test English localizations of duration."""
        site = self.get_site('enwiki')
        self.assertEqual(
            archivebot.str2localized_duration(site, '0s'), '0 seconds')
        self.assertEqual(
            archivebot.str2localized_duration(site, '1d'), '1 day')
        self.assertEqual(
            archivebot.str2localized_duration(site, '10h'), '10 hours')

    def test_str2localized_duration_French(self) -> None:
        """Test French localizations of duration."""
        site = self.get_site('frwikt')
        self.assertEqual(
            archivebot.str2localized_duration(site, '10d'), '10 jours')
        self.assertEqual(archivebot.str2localized_duration(site, '1y'), '1 an')

    def test_str2localized_duration_Japanese(self) -> None:
        """Test Japanese localizations of duration."""
        site = self.get_site('jawiki')
        self.assertEqual(
            archivebot.str2localized_duration(site, '4000s'), '4000 秒')


class TestArchiveBotFunctions(TestCase):

    """Test functions in archivebot."""

    net = False

    def _run_main(self, option: str) -> None:
        """Run main with site-dependent work bypassed."""
        with (
            patch.object(
                archivebot.pywikibot, 'handle_args', return_value=[option]),
            patch.object(archivebot.pywikibot, 'Site'),
            patch.object(archivebot, 'show_md5_key', return_value=True)
        ):
            archivebot.main(option)

    def test_locale_option(self) -> None:
        """Test that the locale option passes a string to setlocale."""
        with patch.object(archivebot.locale, 'setlocale') as setlocale:
            self._run_main('-locale:C')

        setlocale.assert_called_once_with(archivebot.locale.LC_TIME, 'C')

    def test_timezone_option(self) -> None:
        """Test that the timezone option sets the TZ environment variable."""
        environ = {}
        with (
            patch.object(archivebot.os, 'environ', environ),
            patch.object(archivebot.time, 'tzset', create=True) as tzset
        ):
            self._run_main('-timezone:UTC')

        self.assertEqual(environ['TZ'], 'UTC')
        tzset.assert_called_once_with()

    @patch.object(archivebot.pywikibot, 'handle_args',
                  side_effect=lambda args: args)
    @patch.object(archivebot.signal, 'signal')
    @patch.object(archivebot, 'process_page')
    @patch.object(archivebot.pywikibot, 'Page')
    @patch.object(archivebot.pywikibot, 'Site')
    def test_async_processes_multiple_templates(
        self, site_mock, page_mock, process_page_mock, signal_mock,
        handle_args_mock,
    ) -> None:
        """Test async processing with more than one template."""
        archivebot.main(
            '-async', '-page:Talk:Sandbox', 'Template:One', 'Template:Two')

        self.assertEqual(process_page_mock.call_count, 2)
        signal_mock.assert_called_once()

    def test_get_params_reuses_isocalendar(self) -> None:
        """Test that the ISO calendar is calculated once."""
        date = datetime(2024, 12, 30)
        timestamp = SimpleNamespace(
            year=date.year,
            month=date.month,
            isocalendar=Mock(return_value=date.isocalendar()),
            timetuple=date.timetuple,
        )
        archiver = SimpleNamespace(
            site=SimpleNamespace(lang='en'),
            month_num2orig_names={
                12: {'long': 'December', 'short': 'Dec'},
            },
        )

        params = archivebot.PageArchiver.get_params(
            archiver, timestamp, counter=1)

        self.assertEqual((params['isoyear'], params['isoweek']), (2025, 1))
        timestamp.isocalendar.assert_called_once_with()

    def test_str2size(self) -> None:
        """Test for parsing the shorthand notation of sizes."""
        self.assertEqual(archivebot.str2size('0'), (0, 'B'))
        self.assertEqual(archivebot.str2size('3000'), (3000, 'B'))
        self.assertEqual(archivebot.str2size('4 K'), (4096, 'B'))
        self.assertEqual(archivebot.str2size('1 M'), (1_048_576, 'B'))
        self.assertEqual(archivebot.str2size('2T'), (2, 'T'))
        self.assertEqual(archivebot.str2size('2 000'), (2000, 'B'))
        self.assertEqual(archivebot.str2size('2 000B'), (2000, 'B'))
        self.assertEqual(archivebot.str2size('2 000 B'), (2000, 'B'))

    def test_str2size_failures(self) -> None:
        """Test for rejecting of invalid shorthand notation of sizes."""
        with self.assertRaisesRegex(
                archivebot.MalformedConfigError, "Couldn't parse size: 4 KK"):
            archivebot.str2size('4 KK')
        with self.assertRaisesRegex(
                archivebot.MalformedConfigError, "Couldn't parse size: K4"):
            archivebot.str2size('K4')
        with self.assertRaisesRegex(
                archivebot.MalformedConfigError, "Couldn't parse size: 4X"):
            archivebot.str2size('4X')
        with self.assertRaisesRegex(
                archivebot.MalformedConfigError,
                "Couldn't parse size: 1 234 56"):
            archivebot.str2size('1 234 56')
        with self.assertRaisesRegex(
                archivebot.MalformedConfigError,
                "Couldn't parse size: 1234 567"):
            archivebot.str2size('1234 567')


class TestArchiveBotConfigSpelling(TestCase):

    """Test equivalent spellings when reading and rewriting config."""

    family = 'wikipedia'
    code = 'en'
    dry = True

    def test_config_spelling(self) -> None:
        """Test that accepted config names can also be rewritten."""
        for title, spelling in (
            ('User:MiszaBot/config', 'user:MiszaBot/config'),
            ('Template:Auto archiving', 'Auto_archiving'),
            ('Template:Auto archiving', 'template:Auto archiving'),
            ('User:MiszaBot/config', ' \nUser : MiszaBot/config'),
        ):
            with self.subTest(spelling=spelling):
                header = ('{{' + spelling + '\n|archive = Talk:Test/Archive'
                          '\n|algo = old(24h)\n}}')
                archiver = object.__new__(archivebot.PageArchiver)
                archiver.site = self.site
                archiver.tpl = pywikibot.Page(self.site, title)
                archiver.timestripper = Mock()
                archiver.page = archivebot.DiscussionPage(
                    pywikibot.Page(self.site, 'Talk:Test'), archiver)
                archiver.page.text = header
                archiver.page.header = header
                archiver.page.footer = ''
                archiver.page._root = archivebot._DiscussionGroup()
                archiver.page.botMayEdit = Mock(return_value=True)
                archiver.page.update = Mock()
                archiver.attributes = {}
                archiver.load_config()
                archiver.set_attr('counter', '2')
                archiver.archived_threads = 2
                archiver.archives = {}
                archiver.comment_params = {}
                archiver.asynchronous = False
                archiver.info = Mock()
                archiver.analyze_page = Mock(
                    return_value={('duration', 'one day')})
                with patch.object(self.site, 'mediawiki_message',
                                  return_value=', '), \
                        patch.object(archivebot.i18n, 'twtranslate',
                                     return_value='Archived'):
                    archiver.run()
                self.assertEqual(archiver.page.header, archiver.attr2text())
                archiver.page.update.assert_called_once_with(
                    'Archived', asynchronous=False)

    def test_title_case(self) -> None:
        """Test that namespace case does not relax title case matching."""
        template = pywikibot.Page(self.site, 'User:MiszaBot/config')
        pattern = archivebot.template_title_regex(template)
        self.assertIsNotNone(pattern.fullmatch('user:miszaBot/config'))
        self.assertIsNone(pattern.fullmatch('User:Miszabot/config'))
        self.assertIsNone(pattern.fullmatch('MiszaBot/config'))


class TestArchiveBotLevelConfig(TestCase):

    """Test the archive template level parameter."""

    net = False

    @staticmethod
    def _archiver() -> archivebot.PageArchiver:
        """Return an uninitialized archiver suitable for config tests."""
        archiver = object.__new__(archivebot.PageArchiver)
        archiver.attributes = {
            'archive': ['Talk:Example/Archive', True],
            'algo': ['old(24h)', True],
            'level': ['2', False],
        }
        archiver.maxsize = 1_000_000
        archiver.tpl = Mock()
        archiver.tpl.namespace.return_value = 10
        archiver.tpl.title.return_value = 'Config'
        return archiver

    def test_valid_levels(self) -> None:
        """Test accepting every MediaWiki heading level."""
        for level in range(1, 7):
            with self.subTest(level=level):
                archiver = self._archiver()
                archiver.set_attr('level', str(level))
                self.assertEqual(archiver.get_attr('level'), str(level))

    def test_invalid_levels(self) -> None:
        """Test rejecting malformed and out-of-range levels."""
        for level in ('', '0', '7', '2.5', 'three', None):
            with self.subTest(level=level):
                with self.assertRaisesRegex(
                        archivebot.MalformedConfigError,
                        'expected an integer from 1 to 6'):
                    self._archiver().set_attr('level', level)

    def test_explicit_level_is_rewritten(self) -> None:
        """Test preserving an explicit level in rewritten config."""
        archiver = self._archiver()
        archiver.set_attr('level', '4')
        self.assertIn('|level = 4', archiver.attr2text())

    def test_default_level_is_not_added(self) -> None:
        """Test omitting the implicit default from rewritten config."""
        self.assertNotIn('|level', self._archiver().attr2text())

    def test_thread_config_is_rejected_before_analysis(self) -> None:
        """Test rejecting a config unavailable outside target threads."""
        archiver = self._archiver()
        archiver.page = Mock()
        archiver.page.botMayEdit.return_value = True
        archiver.page.has_nonthread_text.return_value = False
        archiver.analyze_page = Mock()
        with patch.object(archivebot, 'template_title_regex',
                          return_value=re.compile('Config')):
            with self.assertRaisesRegex(
                    archivebot.MalformedConfigError,
                    'outside an archivable thread'):
                archiver.run()
        archiver.analyze_page.assert_not_called()

    def test_minthreadstoarchive_uses_total_count(self) -> None:
        """Test applying the minimum to the total selected-level count."""
        archiver = self._archiver()
        archiver.attributes['minthreadstoarchive'] = ['2', True]
        archiver.page = Mock()
        archiver.page.botMayEdit.return_value = True
        archiver.page.has_nonthread_text.return_value = True
        archiver.archived_threads = 1
        archiver.info = Mock()
        archiver.analyze_page = Mock(
            return_value={('duration', 'one day')})
        with patch.object(archivebot, 'template_title_regex',
                          return_value=re.compile('Config')):
            archiver.run()
        archiver.page.replace_nonthread_text.assert_not_called()


class TestDiscussionPageLevels(TestCase):

    """Test hierarchy-aware discussion page parsing and serialization."""

    family = 'wikipedia'
    code = 'en'
    dry = True

    timestamps = {
        '[0]': datetime(2020, 1, 1),
        '[1]': datetime(2021, 1, 1),
        '[2]': datetime(2022, 1, 1),
        '[3]': datetime(2023, 1, 1),
    }

    def _timestamp(self, line: str) -> datetime | None:
        """Return the deterministic timestamp embedded in *line*."""
        return next((timestamp for marker, timestamp in self.timestamps.items()
                     if marker in line), None)

    def _load_page(
        self,
        text: str,
        level: int | None = 3,
        *,
        keep: bool = False,
        title: str = 'Talk:Archivebot level test',
    ) -> archivebot.DiscussionPage:
        """Parse *text* with a dry site and deterministic timestamps."""
        timestripper = SimpleNamespace(
            site=self.site,
            timestripper=self._timestamp,
        )
        attributes = {}
        if level is not None:
            attributes['level'] = [str(level), True]

        def get_attr(name, default=''):
            return attributes.get(name, [default])[0]

        archiver = SimpleNamespace(
            attributes=attributes,
            get_attr=get_attr,
            info=Mock(),
            maxsize=1_000_000,
            timestripper=timestripper,
        )
        source = pywikibot.Page(self.site, title)
        page = archivebot.DiscussionPage(source, archiver, keep=keep)
        with patch.object(page, 'get', return_value=text):
            page.load_page()
        return page

    def test_default_and_explicit_levels(self) -> None:
        """Test default level 2 and explicit levels 1 through 6."""
        page = self._load_page('Lead\n== Default ==\nBody [1]', None)
        self.assertEqual([thread.title for thread in page.threads],
                         ['Default'])
        self.assertEqual(page.threads[0].level, 2)

        for level in range(1, 7):
            marker = '=' * level
            text = f'Lead\n{marker} Topic {marker}\nBody [1]'
            with self.subTest(level=level):
                page = self._load_page(text, level)
                self.assertEqual([thread.title for thread in page.threads],
                                 ['Topic'])
                self.assertStartsWith(page.threads[0].to_text(),
                                      f'{marker} Topic {marker}')

    def test_level_two_size_is_compatible(self) -> None:
        """Test level-2 size and higher-level marker accounting."""
        page = self._load_page(
            '== Topic ==\nBody\n=== Detail ===\nNested body', 2)
        thread = page.threads[0]
        self.assertIn('=== Detail ===', thread.content)
        self.assertEqual(thread.size(),
                         len(b'Topic')
                         + len(thread.content.encode()) + 12)
        thread.level = 5
        self.assertEqual(thread.size(),
                         len(b'Topic')
                         + len(thread.content.encode()) + 18)

    def test_archive_size_checks_are_compatible(self) -> None:
        """Test byte and thread archive-size limits offline."""
        page = self._load_page(
            '== Parent ==\n'
            '=== First ===\nReply [1]\n'
            '=== Second ===\nReply [2]'
        )
        with patch.object(page, 'exists', return_value=True):
            size = page.size()
            self.assertFalse(page.is_full((size + 1, 'B')))
            page.full = False
            self.assertTrue(page.is_full((size, 'B')))
            page.full = False
            self.assertFalse(page.is_full((3, 'T')))
            page.full = False
            self.assertTrue(page.is_full((2, 'T')))

    def test_hierarchy_and_source_serialization(self) -> None:
        """Test parent paths, nested content, prose, and footer handling."""
        text = (
            'Page header\n\n'
            '== Parent A ==\n'
            'Parent A introduction.\n'
            '=== Same child ===\n'
            'Opening [1]\n'
            '==== Nested detail ====\n'
            'Newest reply [3]\n'
            '===== Deeper detail =====\n'
            'Still part of the thread.\n'
            '=== Remove me ===\n'
            'Old reply [0]\n'
            '== Parent B ==\n'
            'Parent B introduction.\n'
            '=== Same child ===\n'
            'Other reply [2]\n'
            '== Archived parent ==\n'
            'Archived parent introduction.\n'
            '=== Remove only child ===\n'
            'Old reply [0]\n'
            '== Empty parent ==\n'
            'No target threads here.\n'
            '[[Category:Archivebot tests]]\n'
        )
        page = self._load_page(text)
        self.assertEqual([thread.title for thread in page.threads],
                         ['Same child', 'Remove me', 'Same child',
                          'Remove only child'])
        self.assertEqual(
            page.threads[0].parent_path, ((2, 'Parent A'),))
        self.assertEqual(
            page.threads[2].parent_path, ((2, 'Parent B'),))
        self.assertIn('==== Nested detail ====', page.threads[0].content)
        self.assertIn('===== Deeper detail =====', page.threads[0].content)
        self.assertEqual(page.threads[0].timestamp, self.timestamps['[3]'])

        page.threads = [page.threads[0], page.threads[2]]
        result = page._compose_text()
        self.assertNotIn('=== Remove me ===', result)
        self.assertNotIn('=== Remove only child ===', result)
        self.assertIn('== Parent A ==', result)
        self.assertIn('Parent A introduction.', result)
        self.assertIn('== Archived parent ==', result)
        self.assertIn('Archived parent introduction.', result)
        self.assertIn('== Empty parent ==', result)
        self.assertIn('No target threads here.', result)
        self.assertEndsWith(result, '[[Category:Archivebot tests]]\n')

    def test_orphan_deeper_heading_is_preserved(self) -> None:
        """Test retaining deep material which has no target-level owner."""
        page = self._load_page(
            'Header\n==== Standalone detail ====\nText\n'
            '=== Thread ===\nBody [1]',
        )
        self.assertIn('==== Standalone detail ====', page._compose_text())

    def test_parent_scoped_timestamps_and_keep(self) -> None:
        """Test unsigned propagation and keep within parent groups only."""
        text = (
            '== Parent A ==\n'
            '=== Unsigned ===\nNo timestamp\n'
            '=== Newer ===\nReply [2]\n'
            '=== Older ===\nReply [1]\n'
            '== Parent B ==\n'
            '=== Independent ===\nReply [0]\n'
        )
        page = self._load_page(text, keep=True)
        unsigned, newer, older, independent = page.threads
        self.assertEqual(unsigned.timestamp, self.timestamps['[2]'])
        self.assertEqual(newer.timestamp, self.timestamps['[2]'])
        self.assertEqual(older.timestamp, self.timestamps['[2]'])
        self.assertEqual(independent.timestamp, self.timestamps['[0]'])

    def test_sort_is_parent_scoped_and_unsigned_last(self) -> None:
        """Test sorting siblings while retaining parent order."""
        text = (
            '== Parent A ==\n'
            '=== Late ===\nReply [3]\n'
            '=== Early ===\nReply [1]\n'
            '=== Unsigned ===\nNo timestamp\n'
            '== Parent B ==\n'
            '=== B late ===\nReply [2]\n'
            '=== B early ===\nReply [0]\n'
        )
        page = self._load_page(text)
        selected = set(page.threads)
        page._sort_group_threads(page._root, selected)
        titles = [thread.title for thread in page._iter_threads(page._root)]
        self.assertEqual(titles,
                         ['Early', 'Late', 'Unsigned', 'B early', 'B late'])

    def test_config_is_rewritten_only_outside_threads(self) -> None:
        """Test accepting parent config and ignoring thread config."""
        pattern = re.compile(r'\{\{Config\n.*?\n\}\}', re.DOTALL)
        parent_page = self._load_page(
            '== Parent ==\n'
            '{{Config\n|level = 3\n}}\n'
            '=== Thread ===\nBody [1]'
        )
        self.assertTrue(parent_page.has_nonthread_text(pattern))
        self.assertEqual(parent_page.replace_nonthread_text(
            pattern, '{{Config\n|level = 3\n|counter = 2\n}}'), 1)
        self.assertIn('|counter = 2', parent_page._compose_text())

        thread_page = self._load_page(
            '== Parent ==\n'
            '=== Thread ===\n'
            '{{Config\n|level = 3\n}}\nBody [1]'
        )
        self.assertFalse(thread_page.has_nonthread_text(pattern))
        self.assertEqual(thread_page.replace_nonthread_text(
            pattern, 'replacement'), 0)

        root_page = self._load_page(
            '==== Standalone detail ====\n'
            '{{Config\n|level = 3\n}}\n'
            '=== Thread ===\nBody [1]'
        )
        self.assertTrue(root_page.has_nonthread_text(pattern))
        self.assertEqual(root_page.replace_nonthread_text(
            pattern, '{{Config\n|level = 3\n|counter = 2\n}}'), 1)
        self.assertIn('|counter = 2', root_page._compose_text())

    def test_archive_reuses_last_duplicate_parent(self) -> None:
        """Test appending below the last complete duplicate path."""
        source = self._load_page(
            '== Topic ==\n=== Moved ===\nReply [1]',
            title='Talk:Archivebot source',
        )
        archive = self._load_page(
            'Archive header\n'
            '== Topic ==\n=== First ===\nReply [0]\n'
            '== Other ==\n=== Other thread ===\nReply [0]\n'
            '== Topic ==\n=== Last ===\nReply [0]',
            title='Talk:Archivebot source/Archive',
        )
        topic_groups = [
            child for child in archive._root.children
            if (isinstance(child, archivebot._DiscussionGroup)
                and child.heading.heading == 'Topic')
        ]
        moved = source.threads[0]
        with patch.object(archive, 'exists', return_value=True):
            archive.feed_thread(moved, (1000, 'T'))
        self.assertNotIn(moved, topic_groups[0].children)
        self.assertIs(topic_groups[-1].children[-1], moved)

    def test_archive_creates_missing_path_without_parent_prose(self) -> None:
        """Test creating missing ancestors at the existing prefix's end."""
        source = self._load_page(
            '= Area =\nSource-only area prose.\n'
            '== New topic ==\nSource-only topic prose.\n'
            '=== Moved ===\nReply [1]',
            title='Talk:Archivebot source',
        )
        archive = self._load_page(
            'Archive header\n'
            '= Area =\nArchive area prose.\n'
            '== Existing topic ==\n'
            '=== Existing ===\nReply [0]\n'
            '[[Category:Archives]]\n',
            title='Talk:Archivebot source/Archive',
        )
        with patch.object(archive, 'exists', return_value=True):
            archive.feed_thread(source.threads[0], (1000, 'T'))
        result = archive._compose_text()
        self.assertLess(result.index('== Existing topic =='),
                        result.index('== New topic =='))
        self.assertLess(result.index('=== Moved ==='),
                        result.index('[[Category:Archives]]'))
        self.assertNotIn('Source-only area prose.', result)
        self.assertNotIn('Source-only topic prose.', result)

    def test_archive_heading_starts_after_parent_prose(self) -> None:
        """Test adding a line boundary after prose without a final newline."""
        source = self._load_page(
            '== Parent ==\n=== Moved ===\nReply [1]',
            title='Talk:Archivebot source',
        )
        archive = self._load_page(
            '== Parent ==\nArchive prose without a final newline',
            title='Talk:Archivebot source/Archive',
        )
        with patch.object(archive, 'exists', return_value=True):
            archive.feed_thread(source.threads[0], (1000, 'T'))
            result = archive._compose_text()
            self.assertEqual(
                archive.size(),
                len(result.encode('utf-8')) + 4 * len(archive.threads),
            )
        self.assertIn(
            'Archive prose without a final newline\n=== Moved ===', result)

    def test_same_child_heading_uses_complete_parent_path(self) -> None:
        """Test keeping identical child headings under separate parents."""
        source = self._load_page(
            '== Parent A ==\n=== Same ===\nReply [1]\n'
            '== Parent B ==\n=== Same ===\nReply [2]',
            title='Talk:Archivebot source',
        )
        archive = self._load_page(
            'Archive header',
            title='Talk:Archivebot source/Archive',
        )
        with patch.object(archive, 'exists', return_value=True):
            for thread in source.threads:
                archive.feed_thread(thread, (1000, 'T'))
        result = archive._compose_text()
        self.assertEqual(result.count('=== Same ==='), 2)
        self.assertLess(result.index('== Parent A =='),
                        result.index('== Parent B =='))

    def _analyzer(
        self,
        page: archivebot.DiscussionPage,
        pattern: str,
        *,
        minthreadsleft: int = 0,
    ) -> archivebot.PageArchiver:
        """Return a minimally configured archiver for analysis tests."""
        archiver = object.__new__(archivebot.PageArchiver)
        archiver.attributes = {
            'archive': [pattern, True],
            'algo': ['old(1d)', True],
            'counter': ['1', True],
            'maxarchivesize': ['200K', True],
            'minthreadsleft': [str(minthreadsleft), True],
        }
        archiver.maxsize = 1_000_000
        archiver.page = page
        page.archiver = archiver
        archiver.now = datetime(2025, 1, 1)
        archiver.archived_threads = 0
        archiver.get_params = Mock(
            side_effect=lambda timestamp, counter: {'counter': counter})
        archiver.should_archive_thread = Mock(
            return_value=('duration', 'one day'))
        archiver.preload_pages = Mock()
        return archiver

    def test_minthreadsleft_is_global_across_parents(self) -> None:
        """Test retaining the configured total across all parent groups."""
        page = self._load_page(
            '== Parent A ==\n'
            '=== A1 ===\nReply [0]\n'
            '=== A2 ===\nReply [0]\n'
            '== Parent B ==\n'
            '=== B1 ===\nReply [0]\n'
            '=== B2 ===\nReply [0]'
        )
        archiver = self._analyzer(
            page, 'Talk:Archivebot level test/Archive', minthreadsleft=2)
        archive = Mock()
        archive.feed_thread.return_value = False
        archiver.get_archive_page = Mock(return_value=archive)
        archiver.analyze_page()
        self.assertEqual(archiver.archived_threads, 2)
        self.assertEqual([thread.title for thread in page.threads],
                         ['B1', 'B2'])

    def test_archive_counter_remains_compatible(self) -> None:
        """Test advancing a counter when the current archive is full."""
        page = self._load_page(
            '== Parent ==\n'
            '=== First ===\nReply [0]\n'
            '=== Second ===\nReply [0]'
        )
        pattern = 'Talk:Archivebot level test/Archive %(counter)d'
        archiver = self._analyzer(page, pattern)
        first_archive = Mock()
        first_archive.exists.return_value = True
        first_archive.is_full.side_effect = [False, True]
        first_archive.feed_thread.return_value = False
        second_archive = Mock()
        second_archive.exists.return_value = True
        second_archive.is_full.return_value = False
        second_archive.feed_thread.return_value = False
        archives = {
            'Talk:Archivebot level test/Archive 1': first_archive,
            'Talk:Archivebot level test/Archive 2': second_archive,
        }
        archiver.get_archive_page = Mock(
            side_effect=lambda title, params: archives[title])
        archiver.analyze_page()
        self.assertEqual(archiver.get_attr('counter'), '2')
        first_archive.feed_thread.assert_called_once()
        second_archive.feed_thread.assert_called_once()


class TestArchiveBot(TestCase):

    """Test archivebot script on 40+ Wikipedia sites."""

    family = 'wikipedia'
    sites = {code: {'family': 'wikipedia', 'code': code} for code in THREADS}

    cached = True
    expected_failures = ['scn', 'th']
    # FIXME: see TestArchiveBotAfterDateUpdate()
    # 'th': year is 2552 while regex assumes 19..|20.., might be fixed

    def test_archivebot(self, code=None) -> None:
        """Test archivebot for one site."""
        site = self.get_site(code)
        page = pywikibot.Page(site, 'user talk:xqt')
        talk = archivebot.DiscussionPage(page, None)
        self.assertIsInstance(talk.archives, dict)
        self.assertIsInstance(talk.archived_threads, int)
        self.assertIsNone(talk.archiver)
        self.assertIsInstance(talk.header, str)
        self.assertIsInstance(talk.timestripper, TimeStripper)

        self.assertIsInstance(talk.threads, list)
        self.assertGreaterEqual(
            len(talk.threads), THREADS[code],
            f'{len(talk.threads)} Threads found on {talk},\n'
            f'{THREADS[code]} or more expected'
        )

        for thread in talk.threads:
            with self.subTest(thread=thread.title,
                              content=thread.content[-72:]):
                self.assertIsInstance(thread, archivebot.DiscussionThread)
                self.assertIsInstance(thread.title, str)
                self.assertIsInstance(thread.ts, TimeStripper)
                self.assertEqual(thread.ts, talk.timestripper)
                self.assertIsInstance(thread.code, str)
                self.assertEqual(thread.code, talk.timestripper.site.code)
                self.assertIsInstance(thread.content, str)
                if config.family == 'wowwiki':
                    unittest_print('Skipping test for wowwiki due to T439886')
                else:
                    self.assertIsInstance(thread.timestamp, datetime)


class TestArchiveBotAfterDateUpdate(TestCase):

    """Test archivebot script on failures on Wikipedia sites.

    If failure is due to updated date format on wiki, test pages with
    new format only.
    """

    family = 'wikipedia'
    sites = {code: {'family': 'wikipedia', 'code': code}
             for code in THREADS_WITH_UPDATED_FORMAT}

    cached = True

    def test_archivebot(self, code=None) -> None:
        """Test archivebot for one site."""
        site = self.get_site(code)
        page = pywikibot.Page(site, 'user talk:mpaa')
        talk = archivebot.DiscussionPage(page, None)
        self.assertIsInstance(talk.archives, dict)
        self.assertIsInstance(talk.archived_threads, int)
        self.assertIsNone(talk.archiver)
        self.assertIsInstance(talk.header, str)
        self.assertIsInstance(talk.timestripper, TimeStripper)

        self.assertIsInstance(talk.threads, list)
        self.assertGreaterEqual(
            len(talk.threads), THREADS_WITH_UPDATED_FORMAT[code],
            f'{len(talk.threads)} Threads found on {talk},\n'
            f'{THREADS_WITH_UPDATED_FORMAT[code]} or more expected'
        )

        for thread in talk.threads:
            with self.subTest(thread=thread.title,
                              content=thread.content[-72:]):
                self.assertIsInstance(thread, archivebot.DiscussionThread)
                self.assertIsInstance(thread.title, str)
                self.assertIsInstance(thread.ts, TimeStripper)
                self.assertEqual(thread.ts, talk.timestripper)
                self.assertIsInstance(thread.code, str)
                self.assertEqual(thread.code, talk.timestripper.site.code)
                self.assertIsInstance(thread.content, str)
                self.assertIsInstance(thread.timestamp, datetime)


class TestDiscussionPageObject(TestCase):

    """Test DiscussionPage object."""

    cached = True
    family = 'wikipedia'
    code = 'test'

    def load_page(self, title: str) -> None:
        """Load the given page."""
        page = pywikibot.Page(self.site, title)
        tmpl = pywikibot.Page(self.site, 'User:MiszaBot/config')
        archiver = archivebot.PageArchiver(page=page, template=tmpl, salt='')
        page = archivebot.DiscussionPage(page, archiver)
        page.load_page()
        self.page = page

    def testTwoThreadsWithCommentedOutThread(self) -> None:
        """Test recognizing two threads and ignoring a commented out thread.

        Talk:For-pywikibot-archivebot must have::

         {{User:MiszaBot/config
         |archive = Talk:Main_Page/archive
         |algo = old(30d)
         }}
         <!-- normal comments -->
         == A ==
         foo bar
         <!--
         == Z ==
         foo bar bar
         -->
         == B ==
         foo bar bar bar
        """
        self.load_page('Talk:For-pywikibot-archivebot')
        self.assertEqual([x.title for x in self.page.threads], ['A', 'B'])

    def testThreadsWithSubsections(self) -> None:
        """Test recognizing threads with subsections.

        Talk:For-pywikibot-archivebot/subsections must have::

         {{User:MiszaBot/config
         |archive = Talk:Main_Page/archive
         |algo = old(30d)
         }}
         = Front matter =
         placeholder
         == A ==
         foo bar
         === A1 ===
         foo bar bar
         ==== A11 ====
         foo
         == B ==
         foo bar bar bar
        """
        self.load_page('Talk:For-pywikibot-archivebot/testcase2')
        self.assertEqual([x.title for x in self.page.threads], ['A', 'B'])

    def test_is_full_method(self) -> None:
        """Test DiscussionPage.is_full method."""
        self.load_page('Talk:For-pywikibot-archivebot')
        page = self.page
        self.assertEqual(page.archiver.maxsize, 2_096_128)
        self.assertEqual(page.size(), 181)
        self.assertTrue(page.is_full((100, 'B')))
        page.full = False
        self.assertFalse(page.is_full((1000, 'B')))
        page.full = False
        self.assertFalse(page.is_full((3, 'T')))
        page.full = False
        self.assertTrue(page.is_full((2, 'T')))
        self.assertTrue(page.is_full((3, 'T')))  # page.full is kept
        page.full = False
        page.archiver.maxsize = 100
        self.assertTrue(page.is_full((1000, 'B')))  # maxsize is used


class TestPageArchiverObject(TestCase):

    """Test PageArchiver object."""

    cached = True
    family = 'wikipedia'
    code = 'test'

    def test_attributes_order(self) -> None:
        """Test order when attributes are added or updated."""
        site = self.get_site()
        page = pywikibot.Page(site, 'Talk:For-pywikibot-archivebot-01')
        template = pywikibot.Page(site, 'Template:Pywikibot_archivebot')
        archiver = archivebot.PageArchiver(page, template, '')

        archiver.set_attr('minthreadsleft', '3')
        archiver.set_attr('algo', 'old(60d)')

        self.assertEqual(
            list(archiver.attributes),
            ['archive', 'algo', 'level', 'counter', 'maxarchivesize',
             'minthreadsleft'])
        self.assertEqual(
            archiver.saveables(),
            ['archive', 'algo', 'minthreadsleft'])

    def testLoadConfigInTemplateNamespace(self) -> None:
        """Test loading of config with TEMPLATE_PAGE in Template ns.

        Talk:For-pywikibot-archivebot-01 must have::

            {{Pywikibot_archivebot
            |archive = Talk:Main_Page/archive
            |algo = old(30d)
            }}
        """
        site = self.get_site()
        page = pywikibot.Page(site, 'Talk:For-pywikibot-archivebot-01')

        # TEMPLATE_PAGE assumed in ns=10 if ns is not explicit.
        tmpl_with_ns = pywikibot.Page(site, 'Template:Pywikibot_archivebot')
        tmpl_without_ns = pywikibot.Page(site, 'Pywikibot_archivebot', ns=10)

        try:
            archiver = archivebot.PageArchiver(page, tmpl_with_ns, '')
        except Error as e:  # pragma: no cover
            self.fail(f'PageArchiver() raised {e}!')

        self.assertIs(type(archiver.attributes), dict)
        self.assertEqual(
            list(archiver.attributes),
            ['archive', 'algo', 'level', 'counter', 'maxarchivesize'])
        self.assertEqual(archiver.saveables(), ['archive', 'algo'])

        try:
            archivebot.PageArchiver(page, tmpl_without_ns, '')
        except Error as e:  # pragma: no cover
            self.fail(f'PageArchiver() raised {e}!')

    def testLoadConfigInOtherNamespace(self) -> None:
        """Test loading of config with TEMPLATE_PAGE not in Template ns.

        Talk:For-pywikibot-archivebot must have::

            {{User:MiszaBot/config
            |archive = Talk:Main_Page/archive
            |algo = old(30d)
            }}
        """
        site = self.get_site()
        page = pywikibot.Page(site, 'Talk:For-pywikibot-archivebot')

        tmpl_with_ns = pywikibot.Page(site, 'User:MiszaBot/config', ns=10)
        tmpl_without_ns = pywikibot.Page(site, 'MiszaBot/config', ns=10)

        # TEMPLATE_PAGE assumed in ns=10 if ns is not explicit.
        try:
            archivebot.PageArchiver(page, tmpl_with_ns, '')
        except Error as e:  # pragma: no cover
            self.fail(f'PageArchiver() raised {e}!')

        with self.assertRaisesRegex(
                archivebot.MissingConfigError,
                'Missing or malformed template'):
            archivebot.PageArchiver(page, tmpl_without_ns, '')


if __name__ == '__main__':
    with suppress(SystemExit):
        unittest.main()
