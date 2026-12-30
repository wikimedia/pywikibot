#!/usr/bin/env python3
#
# (C) Pywikibot team, 2009-2026
#
# Distributed under the terms of the MIT license.
"""Test pagegenerators module."""
from __future__ import annotations

import calendar
import datetime
import re
import sys
import unittest
from collections import Counter
from contextlib import suppress
from unittest import mock

import pywikibot
from pywikibot import date, pagegenerators
from pywikibot.exceptions import (
    NoPageError,
    ServerError,
    UnknownExtensionError,
)
from pywikibot.pagegenerators import (
    CategorizedPageGenerator,
    PagesFromTitlesGenerator,
    PreloadingGenerator,
    WikibaseItemFilterPageGenerator,
)
from tests import join_data_path
from tests.aspects import (
    DefaultSiteTestCase,
    RecentChangesTestCase,
    TestCase,
    WikidataTestCase,
    require_modules,
)
from tests.tools_tests import GeneratorIntersectTestCase
from tests.utils import skipping


en_wp_page_titles = (
    # just a bunch of randomly selected titles for English Wikipedia tests
    'Eastern Sayan',
    'The Addams Family (pinball)',
    'Talk:Nowy Sącz',
    'Talk:Battle of Węgierska Górka',
    'Template:!',
    'Template:Template',
)

en_wp_nopage_titles = (
    'Cities in Burkina Faso',
    'Talk:Hispanic (U.S. Census)',
    'Talk:Stołpce',
    'Template:!/Doc',
    'Template:!/Meta',
    'Template:Template/Doc',
    'Template:Template/Meta',
)


class TestDryPageGenerators(TestCase):

    """Test pagegenerators methods."""

    family = 'wikipedia'
    code = 'en'

    dry = True

    titles = en_wp_page_titles + en_wp_nopage_titles

    def setUp(self) -> None:
        """Set up test."""
        super().setUp()
        self.site = self.get_site()

    def assertFunction(self, obj) -> None:
        """Assert function test."""
        self.assertHasAttr(pagegenerators, obj)
        self.assertTrue(callable(getattr(pagegenerators, obj)))

    def test_module_import(self) -> None:
        """Test module import."""
        self.assertIn('pywikibot.pagegenerators', sys.modules)

    def test_petscan_depth(self) -> None:
        """Test the PetScan category depth option."""
        gen = pagegenerators.PetScanPageGenerator(
            ['Pywikibot'], site=self.site)
        self.assertEqual(gen.opts['depth'], 0)

        gen = pagegenerators.PetScanPageGenerator(
            ['Pywikibot'], site=self.site, depth=1)
        self.assertEqual(gen.opts['depth'], 1)
        query = gen.buildQuery(
            ['Pywikibot'], True, None, None, depth=2)
        self.assertEqual(query['depth'], 2)

        gen = pagegenerators.PetScanPageGenerator(
            ['Pywikibot'], site=self.site, extra_options={'depth': 2},
            depth=1)
        self.assertEqual(gen.opts['depth'], 2)

    def test_PagesFromTitlesGenerator(self) -> None:
        """Test PagesFromTitlesGenerator."""
        self.assertFunction('PagesFromTitlesGenerator')
        gen = pagegenerators.PagesFromTitlesGenerator(self.titles, self.site)
        self.assertPageTitlesEqual(gen, self.titles)

    def test_wikidata_page_generator_reuses_dbname(self) -> None:
        """Test that the site database name is resolved once."""
        site = mock.Mock()
        site.dbName.return_value = 'enwiki'
        repo = site.data_repository.return_value
        requests = [mock.Mock(), mock.Mock()]
        requests[0].submit.return_value = {
            'entities': {
                'Q1': {'sitelinks': {'enwiki': {'title': 'First'}}},
            },
        }
        requests[1].submit.return_value = {
            'entities': {
                'Q51': {'sitelinks': {'enwiki': {'title': 'Second'}}},
            },
        }
        repo.simple_request.side_effect = requests
        items = [mock.Mock(id=f'Q{i}') for i in range(1, 52)]

        with mock.patch.object(pywikibot, 'Page',
                               side_effect=lambda _, title: title):
            pages = list(pagegenerators.WikidataPageFromItemGenerator(
                items, site))

        self.assertEqual(pages, ['First', 'Second'])
        self.assertEqual(repo.simple_request.call_count, 2)
        site.dbName.assert_called_once_with()

    def test_NamespaceFilterPageGenerator(self) -> None:
        """Test NamespaceFilterPageGenerator."""
        self.assertFunction('NamespaceFilterPageGenerator')
        site = self.site
        gen = pagegenerators.PagesFromTitlesGenerator(self.titles, site)
        gen = pagegenerators.NamespaceFilterPageGenerator(gen, 0, site)
        self.assertLength(tuple(gen), 3)
        gen = pagegenerators.PagesFromTitlesGenerator(self.titles, site)
        gen = pagegenerators.NamespaceFilterPageGenerator(gen, 1, site)
        self.assertLength(tuple(gen), 4)
        gen = pagegenerators.PagesFromTitlesGenerator(self.titles, site)
        gen = pagegenerators.NamespaceFilterPageGenerator(gen, 10, site)
        self.assertLength(tuple(gen), 6)
        gen = pagegenerators.PagesFromTitlesGenerator(self.titles, site)
        gen = pagegenerators.NamespaceFilterPageGenerator(gen, (1, 10), site)
        self.assertLength(tuple(gen), 10)
        gen = pagegenerators.PagesFromTitlesGenerator(self.titles, site)
        gen = pagegenerators.NamespaceFilterPageGenerator(
            gen, ('Talk', 'Template'), site)
        self.assertLength(tuple(gen), 10)

    def test_PageTitleFilterPageGenerator_compiles_once(self) -> None:
        """Test ignore patterns are compiled once per site."""
        patterns = ['^Talk:', '/Meta$']
        ignore_list = {'wikipedia': {'en': patterns}}
        pages = list(pagegenerators.PagesFromTitlesGenerator(
            self.titles, self.site))
        expected = [page for page in pages
                    if not page.title().startswith('Talk:')
                    and not page.title().endswith('/Meta')]

        with mock.patch(
            'pywikibot.pagegenerators._filters.re.compile', wraps=re.compile
        ) as compile_pattern:
            result = list(pagegenerators.PageTitleFilterPageGenerator(
                pages, ignore_list))

        self.assertEqual(result, expected)
        self.assertEqual(compile_pattern.call_count, len(patterns))

    def test_category_filter_enumerates_once(self) -> None:
        """Test that categories are enumerated once for multiple filters."""
        categories = [
            pywikibot.Category(self.site, f'Category:{name}')
            for name in ('First', 'Second')
        ]
        matching_page = mock.Mock()
        matching_page.categories.side_effect = lambda: iter(categories)
        missing_page = mock.Mock()
        missing_page.categories.side_effect = lambda: iter(categories[:1])

        pages = list(pagegenerators.CategoryFilterPageGenerator(
            [matching_page, missing_page], categories))

        self.assertLength(pages, 1)
        self.assertIs(pages[0], matching_page)
        matching_page.categories.assert_called_once_with()
        missing_page.categories.assert_called_once_with()

        unfiltered_page = mock.Mock()
        pages = list(pagegenerators.CategoryFilterPageGenerator(
            [unfiltered_page], []))

        self.assertLength(pages, 1)
        self.assertIs(pages[0], unfiltered_page)
        unfiltered_page.categories.assert_not_called()

    def test_user_edit_filter_normalizes_username(self) -> None:
        """Test matching a noncanonical username in both filter modes."""
        edited_page = mock.Mock()
        edited_page.contributors.return_value = Counter({'John doe': 1})
        other_page = mock.Mock()
        other_page.contributors.return_value = Counter({'Other user': 1})
        pages = [edited_page, other_page]

        self.assertEqual(list(pagegenerators.UserEditFilterGenerator(
            pages, 'john_doe')), [edited_page])
        self.assertEqual(list(pagegenerators.UserEditFilterGenerator(
            pages, 'john_doe', skip=True)), [other_page])

    def test_RegexFilterPageGenerator(self) -> None:
        """Test RegexFilterPageGenerator."""
        self.assertFunction('RegexFilterPageGenerator')
        gen = pagegenerators.PagesFromTitlesGenerator(self.titles, self.site)
        gen = pagegenerators.RegexFilterPageGenerator(gen, '/doc')
        self.assertPageTitlesEqual(gen,
                                   ('Template:!/Doc', 'Template:Template/Doc'))
        gen = pagegenerators.PagesFromTitlesGenerator(self.titles, self.site)
        gen = pagegenerators.RegexFilterPageGenerator(gen, '/doc',
                                                      quantifier='none')
        self.assertLength(tuple(gen), 11)
        gen = pagegenerators.PagesFromTitlesGenerator(self.titles, self.site)
        gen = pagegenerators.RegexFilterPageGenerator(gen, ['/doc', '/meta'])
        self.assertPageTitlesEqual(gen,
                                   ('Template:!/Doc',
                                    'Template:!/Meta',
                                    'Template:Template/Doc',
                                    'Template:Template/Meta'))
        gen = pagegenerators.PagesFromTitlesGenerator(self.titles, self.site)
        gen = pagegenerators.RegexFilterPageGenerator(gen, ['/doc', '/meta'],
                                                      quantifier='none')
        self.assertLength(tuple(gen), 9)
        gen = pagegenerators.PagesFromTitlesGenerator(self.titles, self.site)
        gen = pagegenerators.RegexFilterPageGenerator(gen, ['/doc', '/meta'],
                                                      quantifier='all')
        self.assertPageTitlesEqual(gen, [])
        gen = pagegenerators.PagesFromTitlesGenerator(self.titles, self.site)
        gen = pagegenerators.RegexFilterPageGenerator(
            gen, ['Template', '/meta'], quantifier='all')
        self.assertPageTitlesEqual(gen, ('Template:Template/Meta', ))
        gen = pagegenerators.PagesFromTitlesGenerator(self.titles, self.site)
        gen = pagegenerators.RegexFilterPageGenerator(
            gen, ['template', '/meta'], quantifier='any')
        self.assertPageTitlesEqual(gen,
                                   ('Template:Template',
                                    'Template:!/Meta',
                                    'Template:Template/Doc',
                                    'Template:Template/Meta'))
        gen = pagegenerators.PagesFromTitlesGenerator(self.titles,
                                                      site=self.site)
        gen = pagegenerators.RegexFilterPageGenerator(
            gen, ['template', '/meta'], quantifier='any',
            ignore_namespace=False)
        self.assertLength(tuple(gen), 6)
        gen = pagegenerators.PagesFromTitlesGenerator(self.titles,
                                                      site=self.site)
        gen = pagegenerators.RegexFilterPageGenerator(
            gen, ['template', '/meta'], quantifier='all',
            ignore_namespace=False)
        self.assertPageTitlesEqual(gen,
                                   ('Template:!/Meta',
                                    'Template:Template/Meta'))
        gen = pagegenerators.PagesFromTitlesGenerator(self.titles,
                                                      site=self.site)
        gen = pagegenerators.RegexFilterPageGenerator(
            gen, ['template', '/meta'], quantifier='none',
            ignore_namespace=False)
        self.assertLength(tuple(gen), 7)

    def test_RegexBodyFilterPageGenerator(self) -> None:
        """Test RegexBodyFilterPageGenerator."""
        self.assertFunction('RegexBodyFilterPageGenerator')
        gen = pagegenerators.PagesFromTitlesGenerator(self.titles,
                                                      site=self.site)
        pages = []
        for p in gen:
            p.text = f'This is the content of {p.title()} as a sample'
            pages.append(p)
        gen = pagegenerators.RegexBodyFilterPageGenerator(iter(pages), '/doc')
        self.assertPageTitlesEqual(gen,
                                   ('Template:!/Doc', 'Template:Template/Doc'))
        gen = pagegenerators.RegexBodyFilterPageGenerator(iter(pages), 'This')
        self.assertPageTitlesEqual(gen, self.titles)
        gen = pagegenerators.RegexBodyFilterPageGenerator(iter(pages), 'talk',
                                                          quantifier='none')
        self.assertLength(tuple(gen), 9)


class BasetitleTestCase(TestCase):

    """Class providing base_title attribute."""

    family = 'wikisource'
    code = 'en'

    base_title = ('Page:06-24-1920 -The Story of the Jones County '
                  'Calf Case.pdf/{}')

    def setUp(self) -> None:
        """Set up tests."""
        super().setUp()
        self.site = self.get_site()
        self.titles = [self.base_title.format(i) for i in range(1, 11)]


class TestPagesFromPageidGenerator(BasetitleTestCase):

    """Test PagesFromPageidGenerator method."""

    def test_PagesFromPageidGenerator(self) -> None:
        """Test PagesFromPageidGenerator."""
        gen_pages = pagegenerators.PagesFromTitlesGenerator(self.titles,
                                                            self.site)
        pageids = (page.pageid for page in gen_pages)
        gen = pagegenerators.PagesFromPageidGenerator(pageids, self.site)
        self.assertPageTitlesEqual(gen, self.titles)


class TestCategoryFilterPageGenerator(BasetitleTestCase):

    """Test CategoryFilterPageGenerator method."""

    category_list = ['Category:Validated']

    def setUp(self) -> None:
        """Set up tests."""
        super().setUp()
        self.catfilter_list = [pywikibot.Category(self.site, cat)
                               for cat in self.category_list]

    def test_CategoryFilterPageGenerator(self) -> None:
        """Test CategoryFilterPageGenerator."""
        site = self.site
        gen = pagegenerators.PagesFromTitlesGenerator(self.titles, site)
        gen = pagegenerators.CategoryFilterPageGenerator(
            gen, self.catfilter_list)
        self.assertLength(tuple(gen), 10)


class TestQualityFilterPageGenerator(BasetitleTestCase):

    """Test QualityFilterPageGenerator methods."""

    cached = True

    base_title = 'Page:Popular Science Monthly Volume 1.djvu/{}'

    def test_QualityFilterPageGenerator(self) -> None:
        """Test QualityFilterPageGenerator."""
        site = self.site
        gen = pagegenerators.PagesFromTitlesGenerator(self.titles, site)
        gen = pagegenerators.QualityFilterPageGenerator(gen, [0, 3])
        self.assertLength(tuple(gen), 7)
        gen = pagegenerators.PagesFromTitlesGenerator(self.titles, site)
        gen = pagegenerators.QualityFilterPageGenerator(gen, [4])
        self.assertLength(tuple(gen), 3)
        gen = pagegenerators.PagesFromTitlesGenerator(self.titles, site)
        self.assertLength(tuple(gen), 10)


class EdittimeFilterPageGeneratorTestCase(TestCase):

    """Test EdittimeFilterPageGenerator."""

    family = 'wikipedia'
    code = 'en'

    titles = en_wp_page_titles

    def test_first_edit(self) -> None:
        """Test first edit."""
        expect = (
            'The Addams Family (pinball)',
            'Talk:Nowy Sącz',
            'Template:Template',
        )
        gen = PagesFromTitlesGenerator(self.titles, self.site)
        gen = pagegenerators.EdittimeFilterPageGenerator(
            gen, first_edit_end=datetime.datetime(2006, 1, 1))
        self.assertPageTitlesEqual(gen, titles=expect, site=self.site)

        gen = PagesFromTitlesGenerator(self.titles, self.site)
        opposite_pages = pagegenerators.EdittimeFilterPageGenerator(
            gen, first_edit_start=datetime.datetime(2006, 1, 1))

        for p in opposite_pages:
            self.assertIsInstance(p, pywikibot.Page)
            self.assertNotIn(p.title(), expect)

    def test_last_edit(self) -> None:
        """Test last edit."""
        two_days_ago = datetime.datetime.now() - datetime.timedelta(days=2)
        nine_days_ago = datetime.datetime.now() - datetime.timedelta(days=9)

        gen = PagesFromTitlesGenerator(['Wikipedia:Sandbox'], self.site)
        gen = pagegenerators.EdittimeFilterPageGenerator(
            gen, last_edit_start=two_days_ago)
        self.assertLength(list(gen), 1)

        gen = PagesFromTitlesGenerator(['Wikipedia:Sandbox'], self.site)
        gen = pagegenerators.EdittimeFilterPageGenerator(
            gen, last_edit_end=two_days_ago)
        self.assertIsEmpty(list(gen))

        gen = PagesFromTitlesGenerator(['Template:Side box'], self.site)
        gen = pagegenerators.EdittimeFilterPageGenerator(
            gen, last_edit_end=nine_days_ago)
        self.assertLength(list(gen), 1)

        gen = PagesFromTitlesGenerator(['Template:Side box'], self.site)
        gen = pagegenerators.EdittimeFilterPageGenerator(
            gen, last_edit_start=nine_days_ago)
        self.assertIsEmpty(list(gen))


class RedirectFilterPageGeneratorTestCase(TestCase):

    """Test RedirectFilterPageGenerator."""

    family = 'wikipedia'
    code = 'en'

    def test_redirect_filter(self) -> None:
        """Test RedirectFilterPageGenerator with handle_args()."""
        from pywikibot.pagegenerators import RedirectFilterPageGenerator
        gf = pagegenerators.GeneratorFactory(site=self.site)
        args = gf.handle_args(['-randomredirect:3', '-page:Main_Page'])
        self.assertIsEmpty(args)
        gen = gf.getCombinedGenerator()
        pages = list(gen)
        gen = RedirectFilterPageGenerator(pages, no_redirects=True)
        self.assertLength(list(gen), 1)
        gen = RedirectFilterPageGenerator(pages, no_redirects=False)
        self.assertLength(list(gen), 3)


class SubpageFilterGeneratorTestCase(TestCase):

    """Test SubpageFilterGenerator."""

    family = 'wikipedia'
    code = 'test'

    def test_subpage_filter(self) -> None:
        """Test SubpageFilterGenerator."""
        site = self.get_site()
        test_cat = pywikibot.Category(site, 'Subpage testing')

        gen = CategorizedPageGenerator(test_cat)
        gen = pagegenerators.SubpageFilterGenerator(gen, 0)
        expect_0 = ('/home/test',)
        self.assertPageTitlesEqual(gen, titles=expect_0, site=site)

        gen = CategorizedPageGenerator(test_cat)
        gen = pagegenerators.SubpageFilterGenerator(gen, 3)
        expect_3 = (
            '/home/test',
            'User:Sn1per/ProtectTest1/test',
            'User:Sn1per/ProtectTest1/test/test',
        )
        self.assertPageTitlesEqual(gen, titles=expect_3, site=site)


class PetScanPageGeneratorTestCase(TestCase):

    """Test PetScanPageGenerator."""

    family = 'wikipedia'
    code = 'test'

    def test_petscan(self) -> None:
        """Test PetScanPageGenerator."""
        site = self.get_site()
        gen = pagegenerators.PetScanPageGenerator(['Pywikibot Protect Test'],
                                                  True, None, site)
        with skipping(ServerError):
            self.assertPageTitlesEqual(gen, titles=(
                'User:Sn1per/ProtectTest1', 'User:Sn1per/ProtectTest2'),
                site=site)

        gen = pagegenerators.PetScanPageGenerator(['Pywikibot Protect Test'],
                                                  False, None, site)
        self.assertPageTitlesEqual(gen, titles=('User:Sn1per/ProtectTest1',
                                                'User:Sn1per/ProtectTest2'),
                                   site=site)

        gen = pagegenerators.PetScanPageGenerator(
            ['Pywikibot PetScan Test',
             'Pywikibot Category That Needs&ToBe!Encoded',
             'Test'], True, None, site)
        self.assertPageTitlesEqual(gen, titles=('User:Sn1per/PetScanTest1', ),
                                   site=site)


class PagePilePageGeneratorTestCase(TestCase):

    """Test PagePilePageGenerator."""

    family = 'wikipedia'
    code = 'ro'

    def test_PagePilePageGenerator(self) -> None:
        """Test PagePilePageGenerator."""
        gen = pagegenerators.PagePilePageGenerator(id=53158)
        self.assertLength(list(gen), 215)
        self.assertEqual(gen.site, pywikibot.Site('wikipedia:ro'))


class TestRepeatingGenerator(RecentChangesTestCase):

    """Test RepeatingGenerator."""

    def test_RepeatingGenerator(self) -> None:
        """Test RepeatingGenerator."""
        gen = pagegenerators.RepeatingGenerator(
            self.site.recentchanges,
            key_func=lambda x: x['revid'],
            sleep_duration=10,
            reverse=True,
            namespaces=[0],
            total=self.length)
        items = list(gen)
        self.assertLength(items, self.length)
        timestamps = [pywikibot.Timestamp.fromISOformat(item['timestamp'])
                      for item in items]
        self.assertEqual(sorted(timestamps), timestamps)

        itemsset = set()
        for item in items:
            self.assertEqual(item['ns'], 0)
            revid = item['revid']
            self.assertNotIn(revid, itemsset)
            itemsset.add(revid)


class TestTextIOPageGenerator(DefaultSiteTestCase):

    """Test loading pages from a textfile."""

    dry = True

    title_columns = {
        'case-sensitive': 0,
        'first-letter': 1,
    }

    expected_titles = (
        ('file', 'File'),
        ('bracket', 'Bracket'),
        ('MediaWiki:Test', 'MediaWiki:Test'),
        ('under score', 'Under score'),
        ('Upper case', 'Upper case'),
    )

    def test_brackets(self) -> None:
        """Test TextIOPageGenerator with brackets."""
        filename = join_data_path('pagelist-brackets.txt')
        site = self.get_site()
        titles = list(pagegenerators.TextIOPageGenerator(filename, site))
        self.assertLength(titles, self.expected_titles)
        expected_titles = [
            expected_title[self.title_columns[site.namespaces[page.namespace()]
                                              .case]]
            for expected_title, page in zip(self.expected_titles, titles)]
        self.assertPageTitlesEqual(titles, expected_titles)

    def test_lines(self) -> None:
        """Test TextIOPageGenerator with newlines."""
        filename = join_data_path('pagelist-lines.txt')
        site = self.get_site()
        titles = list(pagegenerators.TextIOPageGenerator(filename, site))
        self.assertLength(titles, self.expected_titles)
        expected_titles = [
            expected_title[self.title_columns[site.namespaces[page.namespace()]
                                              .case]]
            for expected_title, page in zip(self.expected_titles, titles)]
        self.assertPageTitlesEqual(titles, expected_titles)

    @unittest.mock.patch('pywikibot.comms.http.fetch', autospec=True)
    def test_url(self, mock_fetch) -> None:
        """Test TextIOPageGenerator with URL."""
        # Mock return value of fetch()
        fetch_return = unittest.mock.Mock()
        fetch_return.text = '\n'.join(
            [title[0] for title in self.expected_titles])
        mock_fetch.return_value = fetch_return
        site = self.get_site()
        titles = list(
            pagegenerators.TextIOPageGenerator('http://www.someurl.org', site))
        self.assertLength(titles, self.expected_titles)


class TestYearPageGenerator(DefaultSiteTestCase):

    """Test the year page generator."""

    def test_basic(self) -> None:
        """Test YearPageGenerator."""
        site = self.get_site()
        # Some languages are missing (T85681)
        if site.lang not in date.formats['YearBC']:
            self.skipTest(f'Date formats for {site.lang!r} language are'
                          ' missing from date.py')
        start = -20
        end = 2026

        i = 0
        for page in pagegenerators.YearPageGenerator(start, end, site):
            self.assertIsInstance(page, pywikibot.Page)
            self.assertEqual(date.formatYear(site.lang, start + i),
                             page.title())
            self.assertNotEqual(page.title(), '0')
            i += 1
            if start + i == 0:
                i += 1
        self.assertEqual(start + i - 1, end)


class TestDayPageGenerator(DefaultSiteTestCase):

    """Test the day page generator."""

    def _run_test(self, start_month=1, end_month=12, year=2000) -> None:
        """Test method for DayPageGenerator."""
        params = {
            'start_month': start_month,
            'end_month': end_month,
            'site': self.site,
        }
        if year != 2000:
            params['year'] = year
        # use positional parameter
        gen1 = pagegenerators.DayPageGenerator(
            start_month, end_month, self.site, year)
        # use keyworded parameter and default for year
        gen2 = pagegenerators.DayPageGenerator(**params)

        for page in gen1:
            self.assertIsInstance(page, pywikibot.Page)
            self.assertTrue(page.isAutoTitle)

        expected = []
        for month in range(start_month, end_month + 1):
            expected += [
                date.format_date(month, day, self.site)
                for day in range(1, calendar.monthrange(year, month)[1] + 1)
            ]

        self.assertPageTitlesEqual(gen2, expected)

    def test_basic(self) -> None:
        """General test for day page generator."""
        self._run_test()

    def test_year_2001(self) -> None:
        """Test for day page generator of year 2001."""
        self._run_test(2, year=2001)

    def test_year_2100(self) -> None:
        """Test for day page generator of year 2100."""
        self._run_test(end_month=2, year=2100)

    def test_start_0(self) -> None:
        """Test for day page generator with startMonth 0."""
        with self.assertRaisesRegex(
                calendar.IllegalMonthError,
                'bad month number 0; must be 1-12'):
            self._run_test(0)

    def test_end_13(self) -> None:
        """Test for day page generator with endMonth 13."""
        with self.assertRaisesRegex(
                calendar.IllegalMonthError,
                'bad month number 13; must be 1-12'):
            self._run_test(12, 13)


class TestDryPreloadingGenerator(TestCase):

    """Dry tests for PreloadingGenerator."""

    net = False

    def test_groupsize_per_site(self) -> None:
        """Test that each site keeps its own preload group size."""
        low_site = mock.Mock(maxlimit=2)
        high_site = mock.Mock(maxlimit=5)
        low_site.preloadpages.side_effect = (
            lambda pages, **kwargs: iter(pages))
        high_site.preloadpages.side_effect = (
            lambda pages, **kwargs: iter(pages))

        low_pages = [mock.Mock(site=low_site) for _ in range(2)]
        high_pages = [mock.Mock(site=high_site) for _ in range(3)]
        pages = [low_pages[0], high_pages[0], low_pages[1],
                 *high_pages[1:]]

        list(PreloadingGenerator(pages, groupsize=5))

        low_site.preloadpages.assert_called_once_with(
            low_pages, groupsize=2, quiet=False)
        high_site.preloadpages.assert_called_once_with(
            high_pages, groupsize=5, quiet=False)

    def test_preload_options(self) -> None:
        """Test that preload options are passed to the site."""
        site = mock.Mock(maxlimit=5)
        site.preloadpages.side_effect = lambda pages, **kwargs: iter(pages)
        page = mock.Mock(site=site)

        pages = list(PreloadingGenerator(
            [page], content=False, coordinates=True, pageprops=True))

        self.assertEqual(pages, [page])
        site.preloadpages.assert_called_once_with(
            [page], groupsize=5, quiet=False, pageprops=True,
            content=False, coordinates=True)


class TestPreloadingGenerator(DefaultSiteTestCase):

    """Test preloading generator on lists."""

    def test_basic(self) -> None:
        """Test PreloadingGenerator with a list of pages."""
        mainpage = self.get_mainpage()
        links = [page for page in self.site.pagelinks(mainpage, total=20)
                 if page.exists()]
        count = 0
        for count, page in enumerate(
                PreloadingGenerator(links, groupsize=20), start=1):
            self.assertIsInstance(page, pywikibot.Page)
            self.assertIsInstance(page.exists(), bool)
            self.assertLength(page._revisions, 1)
            self.assertIsNotNone(page._revisions[page._revid].text)
            self.assertNotHasAttr(page, '_pageprops')
        self.assertLength(links, count)

    def test_low_step(self) -> None:
        """Test PreloadingGenerator with a list of pages."""
        mainpage = self.get_mainpage()
        links = [page for page in self.site.pagelinks(mainpage, total=20)
                 if page.exists()]
        count = 0
        for count, page in enumerate(
                PreloadingGenerator(links, groupsize=10), start=1):
            self.assertIsInstance(page, pywikibot.Page)
            self.assertIsInstance(page.exists(), bool)
            self.assertLength(page._revisions, 1)
            self.assertIsNotNone(page._revisions[page._revid].text)
            self.assertNotHasAttr(page, '_pageprops')
        self.assertLength(links, count)

    def test_order(self) -> None:
        """Test outcome is following same order of input."""
        mainpage = self.get_mainpage()
        links = [page for page in self.site.pagelinks(mainpage, total=20)
                 if page.exists()]
        count = -1
        for count, page in enumerate(PreloadingGenerator(links, groupsize=10)):
            self.assertIsInstance(page, pywikibot.Page)
            self.assertIsInstance(page.exists(), bool)
            self.assertLength(page._revisions, 1)
            self.assertIsNotNone(page._revisions[page._revid].text)
            self.assertNotHasAttr(page, '_pageprops')
            self.assertEqual(page, links[count])
        self.assertLength(links, count + 1)


class TestDequePreloadingGenerator(DefaultSiteTestCase):

    """Test preloading generator on lists."""

    def test_deque_preloading(self) -> None:
        """Test pages being added to a DequePreloadingGenerator."""
        mainpage = self.get_mainpage()

        pages = pywikibot.tools.collections.DequeGenerator([mainpage])
        gen = pagegenerators.DequePreloadingGenerator(pages)
        pages_out = []
        for page in gen:
            pages_out.append(page)
            # Add a page to the generator
            if not page.isTalkPage():
                pages.extend([page.toggleTalkPage()])

        self.assertIn(mainpage, pages_out)
        self.assertIn(mainpage.toggleTalkPage(), pages_out)
        self.assertLength(pages_out, 2)
        self.assertTrue(pages_out[1].isTalkPage())
        for page in pages_out:
            self.assertIsInstance(page, pywikibot.Page)


class TestPreloadingEntityGenerator(WikidataTestCase):

    """Test preloading item generator."""

    def test_non_item_gen(self) -> None:
        """Test TestPreloadingEntityGenerator with getReferences."""
        site = self.get_site()
        page = pywikibot.Page(site, 'Property:P31')
        ref_gen = page.getReferences(follow_redirects=False, total=5)
        gen = pagegenerators.PreloadingEntityGenerator(ref_gen)
        for ipage in gen:
            self.assertIsInstance(ipage, pywikibot.ItemPage)


class WikibaseItemFilterPageGeneratorTestCase(TestCase):

    """Test WikibaseItemFilterPageGenerator."""

    family = 'wikipedia'
    code = 'en'

    def test_filter_pages_with_item(self) -> None:
        """Test WikibaseItemFilterPageGenerator on pages with item."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        gf.handle_arg('-page:Main_Page')
        gen = gf.getCombinedGenerator()
        pages = list(gen)
        gen = WikibaseItemFilterPageGenerator(pages, has_item=True)
        self.assertLength(list(gen), 1)
        gen = WikibaseItemFilterPageGenerator(pages, has_item=False)
        self.assertLength(list(gen), 0)

    def test_filter_pages_without_item(self) -> None:
        """Test WikibaseItemFilterPageGenerator on pages without item."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        gf.handle_arg('-page:Talk:Main_Page')
        gen = gf.getCombinedGenerator()
        pages = list(gen)
        gen = WikibaseItemFilterPageGenerator(pages, has_item=True)
        self.assertLength(list(gen), 0)
        gen = WikibaseItemFilterPageGenerator(pages, has_item=False)
        self.assertLength(list(gen), 1)


class DryFactoryGeneratorTest(TestCase):

    """Dry tests for pagegenerators.GeneratorFactory."""

    family = 'wikipedia'
    code = 'en'

    dry = True

    def test_logevents_with_total(self) -> None:
        """Reject the removed total argument without querying the wiki."""
        with mock.patch('pywikibot.error') as error:
            result = pagegenerators.GeneratorFactory._parse_log_events(
                'newusers', start='1')
        self.assertIsNone(result)
        error.assert_called_once()
        self.assertIn('Start parameter has wrong format',
                      error.call_args[0][0])

    def test_ref_includes_redirects(self) -> None:
        """Test -ref generator includes redirects before filtering."""
        gf = pagegenerators.GeneratorFactory(site=self.get_site())
        with mock.patch.object(
                pywikibot.Page, 'getReferences', autospec=True,
                return_value=iter(())
        ) as get_references:
            self.assertTrue(gf.handle_arg('-ref:Main Page'))

        get_references.assert_called_once_with(
            mock.ANY, filter_redirects=None)

    def test_title_filters_run_before_redirect_filter(self) -> None:
        """Test title filters discard pages before redirect checks."""
        site = self.get_site()
        keep = pywikibot.Page(site, 'Keep this')
        pages = [
            pywikibot.Page(site, 'Drop this'),
            pywikibot.Page(site, 'Keep excluded'),
            keep,
        ]
        gf = pagegenerators.GeneratorFactory(site=site)
        gf.gens = [pages]
        gf.titlefilter_list = ['^Keep']
        gf.titlenotfilter_list = ['excluded']
        gf.redirectfilter = False

        with mock.patch.object(
                pywikibot.Page, 'isRedirectPage', return_value=False
        ) as is_redirect:
            result = list(gf.getCombinedGenerator())

        self.assertEqual(result, [keep])
        is_redirect.assert_called_once_with()

    def test_one_namespace(self) -> None:
        """Test one namespace."""
        gf = pagegenerators.GeneratorFactory(site=self.get_site())
        gf.handle_arg('-ns:2')
        self.assertEqual(gf.namespaces, {2})

    def test_two_namespaces(self) -> None:
        """Test two namespaces."""
        gf = pagegenerators.GeneratorFactory(site=self.get_site())
        gf.handle_arg('-ns:2')
        gf.handle_arg('-ns:Talk')
        self.assertEqual(gf.namespaces, {2, 1})

    def test_two_named_namespaces(self) -> None:
        """Test two named namespaces."""
        gf = pagegenerators.GeneratorFactory(site=self.get_site())
        gf.handle_arg('-ns:Talk,File')
        self.assertEqual(gf.namespaces, {1, 6})

    def test_two_numeric_namespaces(self) -> None:
        """Test two namespaces delimited by colon."""
        gf = pagegenerators.GeneratorFactory(site=self.get_site())
        gf.handle_arg('-ns:1,6')
        self.assertEqual(gf.namespaces, {1, 6})

    def test_immutable_namespaces_on_read(self) -> None:
        """Test immutable namespaces on read."""
        gf = pagegenerators.GeneratorFactory(site=self.get_site())
        gf.handle_arg('-ns:1,6')
        self.assertEqual(gf.namespaces, {1, 6})
        self.assertIsInstance(gf.namespaces, frozenset)
        msg = (
            '-namespace/ns option must be provided before'
            ' -newpages/-random/-randomredirect/-linter'
        )
        with self.assertRaisesRegex(RuntimeError, msg):
            gf.handle_arg('-ns:0')
        self.assertEqual(gf.namespaces, {1, 6})

    def test_unsupported_quality_level_filter(self) -> None:
        """Test unsupported option."""
        gf = pagegenerators.GeneratorFactory(site=self.get_site())
        msg = r'^Ql filtering needs a site with ProofreadPage extension\.$'
        with self.assertRaisesRegex(UnknownExtensionError, msg):
            gf.handle_arg('-ql:2')

    def test_one_excluded_namespaces(self) -> None:
        """Test one excluded namespaces."""
        gf = pagegenerators.GeneratorFactory(site=self.get_site())
        gf.handle_arg('-ns:not:2')
        ns = set(range(16))
        ns.remove(2)
        self.assertTrue(ns.issubset(gf.namespaces))
        self.assertNotIn(2, gf.namespaces)
        self.assertNotIn(-1, gf.namespaces)
        self.assertNotIn(-2, gf.namespaces)

    def test_two_excluded_namespaces(self) -> None:
        """Test two excluded namespaces."""
        gf = pagegenerators.GeneratorFactory(site=self.get_site())
        gf.handle_arg('-ns:not:2')
        gf.handle_arg('-ns:not:Talk')
        ns = set(range(16))
        ns.remove(2)
        ns.remove(1)
        self.assertTrue(ns.issubset(gf.namespaces))
        self.assertNotIn(2, gf.namespaces)
        self.assertNotIn(1, gf.namespaces)
        self.assertNotIn(-1, gf.namespaces)
        self.assertNotIn(-2, gf.namespaces)

    def test_two_excluded_named_namespaces(self) -> None:
        """Test two excluded named namespaces."""
        gf = pagegenerators.GeneratorFactory(site=self.get_site())
        gf.handle_arg('-ns:not:Talk,File')
        ns = set(range(16))
        ns.remove(1)
        ns.remove(6)
        self.assertTrue(ns.issubset(gf.namespaces))

    def test_two_excluded_numeric_namespaces(self) -> None:
        """Test two excluded namespaces delimited by colon."""
        gf = pagegenerators.GeneratorFactory(site=self.get_site())
        gf.handle_arg('-ns:not:1,6')
        ns = set(range(16))
        ns.remove(1)
        ns.remove(6)
        self.assertTrue(ns.issubset(gf.namespaces))

    def test_mixed_namespaces_with_exclusion(self) -> None:
        """Test mixed namespaces with exclusion."""
        gf = pagegenerators.GeneratorFactory(site=self.get_site())
        gf.handle_arg('-ns:not:2,File')
        gf.handle_arg('-ns:not:3,4,5')
        gf.handle_arg('-ns:6,7')
        ns = set(range(16))
        for i in range(2, 6):
            ns.remove(i)
        self.assertTrue(ns.issubset(gf.namespaces))

    def test_given_namespaces_with_exclusion(self) -> None:
        """Test mixed namespaces with exclusion."""
        gf = pagegenerators.GeneratorFactory(site=self.get_site())
        gf.handle_arg('-ns:1,2,3,4,5')
        gf.handle_arg('-ns:not:User')
        self.assertEqual(gf.namespaces, {1, 3, 4, 5})

    def test_invalid_arg(self) -> None:
        """Test invalid / non-generator arguments."""
        gf = pagegenerators.GeneratorFactory(site=self.get_site())
        self.assertFalse(gf.handle_arg('-foobar'))
        self.assertFalse(gf.handle_arg('barbaz'))
        self.assertFalse(gf.handle_arg('-ì'))
        self.assertFalse(gf.handle_arg('ì'))

    def test_titleregex_filter(self) -> None:
        """Test -titleregex, -titleregex:not, and -titleregexnot arguments."""
        gf = pagegenerators.GeneratorFactory(site=self.get_site())
        self.assertTrue(gf.handle_arg('-titleregex:foo'))
        self.assertEqual(gf.titlefilter_list, ['foo'])
        self.assertTrue(gf.handle_arg('-titleregex:not:bar'))
        self.assertEqual(gf.titlenotfilter_list, ['bar'])
        self.assertTrue(gf.handle_arg('-titleregexnot:baz'))
        self.assertEqual(gf.titlenotfilter_list, ['bar', 'baz'])
        # Positive filter with pattern starting with literal 'not:'
        self.assertTrue(gf._handle_titleregex('not:foo'))
        self.assertEqual(gf.titlefilter_list, ['foo', 'not:foo'])
        with mock.patch('pywikibot.input', return_value='not:prompted'):
            self.assertTrue(gf.handle_arg('-titleregex'))
        self.assertEqual(gf.titlefilter_list,
                         ['foo', 'not:foo', 'not:prompted'])
        # Interactive -titleregex:not
        with mock.patch('pywikibot.input', return_value='qux'):
            self.assertTrue(gf.handle_arg('-titleregex:not'))
        self.assertEqual(gf.titlenotfilter_list, ['bar', 'baz', 'qux'])

    def test_grep_filter(self) -> None:
        """Test -grep, -grep:not, and -grepnot arguments."""
        gf = pagegenerators.GeneratorFactory(site=self.get_site())
        self.assertTrue(gf.handle_arg('-grep:foo'))
        self.assertEqual(gf.articlefilter_list, ['foo'])
        self.assertTrue(gf.handle_arg('-grep:not:bar'))
        self.assertEqual(gf.articlenotfilter_list, ['bar'])
        self.assertTrue(gf.handle_arg('-grepnot:baz'))
        self.assertEqual(gf.articlenotfilter_list, ['bar', 'baz'])
        # Positive filter with pattern starting with literal 'not:'
        self.assertTrue(gf._handle_grep('not:foo'))
        self.assertEqual(gf.articlefilter_list, ['foo', 'not:foo'])
        with mock.patch('pywikibot.input', return_value='not:prompted'):
            self.assertTrue(gf.handle_arg('-grep'))
        self.assertEqual(gf.articlefilter_list,
                         ['foo', 'not:foo', 'not:prompted'])
        # Interactive -grep:not
        with mock.patch('pywikibot.input', return_value='qux'):
            self.assertTrue(gf.handle_arg('-grep:not'))
        self.assertEqual(gf.articlenotfilter_list, ['bar', 'baz', 'qux'])

    def test_onlyif_filter(self) -> None:
        """Test -onlyif, -onlyif:not, and -onlyifnot arguments."""
        gf = pagegenerators.GeneratorFactory(site=self.get_site())
        self.assertTrue(gf.handle_arg('-onlyif:P1=Q2'))
        self.assertEqual(gf.claimfilter_list, [('P1', 'Q2', {}, False)])
        self.assertTrue(gf.handle_arg('-onlyif:not:P3=Q4'))
        self.assertEqual(gf.claimfilter_list, [
            ('P1', 'Q2', {}, False),
            ('P3', 'Q4', {}, True),
        ])
        self.assertTrue(gf.handle_arg('-onlyifnot:P5=Q6'))
        self.assertEqual(gf.claimfilter_list, [
            ('P1', 'Q2', {}, False),
            ('P3', 'Q4', {}, True),
            ('P5', 'Q6', {}, True),
        ])
        # Positive filter with claim starting with literal 'not:'
        self.assertTrue(gf._handle_onlyif('not:P7=Q8'))
        self.assertEqual(gf.claimfilter_list, [
            ('P1', 'Q2', {}, False),
            ('P3', 'Q4', {}, True),
            ('P5', 'Q6', {}, True),
            ('not:P7', 'Q8', {}, False),
        ])
        # Interactive -onlyif:not
        with mock.patch('pywikibot.input', return_value='P9=Q10'):
            self.assertTrue(gf.handle_arg('-onlyif:not'))
        self.assertEqual(gf.claimfilter_list, [
            ('P1', 'Q2', {}, False),
            ('P3', 'Q4', {}, True),
            ('P5', 'Q6', {}, True),
            ('not:P7', 'Q8', {}, False),
            ('P9', 'Q10', {}, True),
        ])

    def test_grep_filter_generator(self) -> None:
        """Test -grep, -grep:not, and -grepnot content filtering."""
        page1 = mock.MagicMock()
        page2 = mock.MagicMock()
        page1.text = 'The quick brown fox'
        page2.text = 'jumps over the lazy dog'

        gf = pagegenerators.GeneratorFactory(site=self.get_site())
        gf.gens = [[page1, page2]]
        gf.nopreload = True
        self.assertTrue(gf.handle_arg('-grep:fox'))
        self.assertEqual(list(gf.getCombinedGenerator()), [page1])

        gf = pagegenerators.GeneratorFactory(site=self.get_site())
        gf.gens = [[page1, page2]]
        gf.nopreload = True
        self.assertTrue(gf.handle_arg('-grep:not:fox'))
        self.assertEqual(list(gf.getCombinedGenerator()), [page2])

        gf = pagegenerators.GeneratorFactory(site=self.get_site())
        gf.gens = [[page1, page2]]
        gf.nopreload = True
        self.assertTrue(gf.handle_arg('-grepnot:fox'))
        self.assertEqual(list(gf.getCombinedGenerator()), [page2])

        # Positive filter with pattern starting with literal 'not:'
        page3 = mock.MagicMock()
        page3.text = 'This has not:fox in it'
        gf = pagegenerators.GeneratorFactory(site=self.get_site())
        gf.gens = [[page1, page2, page3]]
        gf.nopreload = True
        self.assertTrue(gf._handle_grep('not:fox'))
        self.assertEqual(list(gf.getCombinedGenerator()), [page3])

    def test_titleregex_filter_generator(self) -> None:
        """Test -titleregex and -titleregex:not content filtering."""
        page1 = mock.MagicMock()
        page2 = mock.MagicMock()
        page3 = mock.MagicMock()
        page1.title.return_value = 'The quick brown Fox'
        page2.title.return_value = 'jumps over the lazy dog'
        page3.title.return_value = 'not:fox'

        gf = pagegenerators.GeneratorFactory(site=self.get_site())
        gf.gens = [[page1, page2]]
        gf.nopreload = True
        self.assertTrue(gf.handle_arg('-titleregex:Fox'))
        self.assertEqual(list(gf.getCombinedGenerator()), [page1])

        gf = pagegenerators.GeneratorFactory(site=self.get_site())
        gf.gens = [[page1, page2]]
        gf.nopreload = True
        self.assertTrue(gf.handle_arg('-titleregex:not:Fox'))
        self.assertEqual(list(gf.getCombinedGenerator()), [page2])

        # Positive filter with pattern starting with literal 'not:'
        gf = pagegenerators.GeneratorFactory(site=self.get_site())
        gf.gens = [[page1, page2, page3]]
        gf.nopreload = True
        self.assertTrue(gf._handle_titleregex('not:fox'))
        self.assertEqual(list(gf.getCombinedGenerator()), [page3])


class TestItemClaimFilterPageGenerator(WikidataTestCase):

    """Test item claim filter page generator."""

    def _simple_claim_test(self, prop, claim, qualifiers, valid,
                           negate: bool = False) -> None:
        """Test given claim on sample (India) page.

        :param prop: the property to check
        :param claim: the claim the property should contain
        :param qualifiers: qualifiers to check or None
        :param valid: true if the page should be yielded by the
            generator, false otherwise
        :param negate: true to swap the filters' behavior
        """
        item = pywikibot.ItemPage(self.get_repo(), 'Q668')
        gen = pagegenerators.ItemClaimFilterPageGenerator([item], prop, claim,
                                                          qualifiers, negate)
        pages = set(gen)
        if valid:
            self.assertLength(pages, 1)
        else:
            self.assertIsEmpty(pages)

    def _get_council_page(self):
        """Return United Nations Security Council Wikidata page."""
        site = self.get_site()
        return pywikibot.Page(site, 'Q37470')

    def test_valid_qualifiers(self) -> None:
        """Test ItemClaimFilterPageGenerator using valid qualifiers."""
        qualifiers = {
            'P580': pywikibot.WbTime(1950, 1, 1, precision=9,
                                     site=self.get_site()),
            'P582': '1951',
        }
        self._simple_claim_test('P463', self._get_council_page(), qualifiers,
                                True)

    def test_invalid_qualifiers(self) -> None:
        """Test ItemClaimFilterPageGenerator with invalid qualifiers."""
        qualifiers = {
            'P580': 1950,
            'P582': pywikibot.WbTime(1960, 1, 1, precision=9,
                                     site=self.site),
        }
        self._simple_claim_test('P463', self._get_council_page(), qualifiers,
                                False)

    def test_nonexisting_qualifiers(self) -> None:
        """Test ItemClaimFilterPageGenerator on sample page.

        The item does not have the searched qualifiers.
        """
        qualifiers = {
            'P370': pywikibot.WbTime(1950, 1, 1, precision=9,
                                     site=self.get_site()),
            'P232': pywikibot.WbTime(1960, 1, 1, precision=9,
                                     site=self.get_site()),
        }
        self._simple_claim_test('P463', self._get_council_page(), qualifiers,
                                False)

    def test_no_qualifiers(self) -> None:
        """Test ItemClaimFilterPageGenerator without qualifiers."""
        self._simple_claim_test('P474', '+91', None, True)
        self._simple_claim_test('P463', 'Q37470', None, True)
        self._simple_claim_test('P1334', '28,97.4,0.1', None, True)
        self._simple_claim_test('P1334', '28,96,0.01', None, False)

    def test_negative_filter(self) -> None:
        """Test negative ItemClaimFilterPageGenerator."""
        self._simple_claim_test('P463', 'Q37470', None, False, True)
        self._simple_claim_test('P463', 'Q37471', None, True, True)

    def test_item_from_page(self) -> None:
        """Test ItemPage can be obtained form Page."""
        site = pywikibot.Site('en', 'wikipedia')
        page = pywikibot.Page(site, 'India')
        gen = pagegenerators.ItemClaimFilterPageGenerator(
            [page], 'P463', self._get_council_page())
        pages = set(gen)
        self.assertEqual(pages.pop(), page)


class TestFactoryState(TestCase):

    """Test GeneratorFactory configuration state."""

    family = 'wikipedia'
    code = 'en'

    dry = True

    def setUp(self) -> None:
        """Set up test site."""
        super().setUp()
        self.site = self.get_site()

    def test_combined_generator(self) -> None:
        """Test that an external generator does not change the state."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        self.assertFalse(gf.generator_specified)
        gen = gf.getCombinedGenerator(gen='ABC')
        self.assertEqual(tuple(gen), ('A', 'B', 'C'))
        self.assertFalse(gf.generator_specified)

    def test_generator_specified(self) -> None:
        """Test whether a source generator option was specified."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        self.assertFalse(gf.generator_specified)

        for arg in ('-ns:0', '-limit:10', '-titleregex:Main',
                    '-redirect:true', '-intersect'):
            with self.subTest(arg=arg):
                self.assertTrue(gf.handle_arg(arg))
                self.assertFalse(gf.generator_specified)

        self.assertFalse(gf.handle_arg('-unknown'))
        self.assertFalse(gf.generator_specified)
        self.assertTrue(gf.handle_arg('-page:Main Page'))
        self.assertTrue(gf.generator_specified)

    def test_generator_specified_with_disabled_option(self) -> None:
        """Test that a disabled source option is not specified."""
        gf = pagegenerators.GeneratorFactory(
            site=self.site, disabled_options=['page'])
        self.assertFalse(gf.handle_arg('-page:Main Page'))
        self.assertFalse(gf.generator_specified)

    def test_generator_specified_with_positional_arg(self) -> None:
        """Test that a positional source argument is specified."""
        gf = pagegenerators.GeneratorFactory(
            site=self.site, positional_arg_name='page')
        self.assertTrue(gf.handle_arg('Main Page'))
        self.assertTrue(gf.generator_specified)

    def test_deferred_generator_specified(self) -> None:
        """Test that each deferred allpages option is a source."""
        for arg in ('-start:!', '-until:!'):
            with self.subTest(arg=arg):
                gf = pagegenerators.GeneratorFactory(site=self.site)
                self.assertTrue(gf.handle_arg(arg))
                self.assertTrue(gf.generator_specified)
                self.assertEqual(gf.gens, [None])

    def test_allpages_with_generator(self) -> None:
        """Test deferred allpages with an additional generator."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        external_page = pywikibot.Page(self.site, 'External')
        allpages_page = pywikibot.Page(self.site, 'Allpages')
        external = [external_page]
        allpages = [allpages_page]

        self.assertTrue(gf.handle_arg('-start:!'))
        with mock.patch.object(
                self.site, 'allpages', return_value=allpages, create=True):
            gen = gf.getCombinedGenerator(gen=external)

        self.assertTrue(gf.generator_specified)
        self.assertNotIn(None, gf.gens)
        self.assertEqual(gf.gens, [external, allpages])
        self.assertEqual(list(gen), [external_page, allpages_page])


class TestFactoryGenerator(DefaultSiteTestCase):

    """Test pagegenerators.GeneratorFactory."""

    def test_combined_generator(self) -> None:
        """Test getCombinedGenerator with generator parameter."""
        gf = pagegenerators.GeneratorFactory()
        gen = gf.getCombinedGenerator(gen='ABC')
        self.assertEqual(tuple(gen), ('A', 'B', 'C'))

    def test_intersect_generator(self) -> None:
        """Test getCombinedGenerator with -intersect option."""
        gf = pagegenerators.GeneratorFactory()
        gf.handle_arg('-intersect')

        # check whether the generator works for both directions
        patterns = ['Python 3.7-dev', 'Pywikibot 7.0.dev']
        for index in range(2):
            with self.subTest(index=index):
                gf.gens = [patterns[index]]
                gen = gf.getCombinedGenerator(gen=patterns[index - 1])
                self.assertEqual(''.join(gen), 'Pyot 7.dev')

        # check whether the generator works for a very long text
        patterns.append('PWB 7+ unittest developed with a very long text.')
        with self.subTest(patterns=patterns):
            gf.gens = patterns
            gen = gf.getCombinedGenerator()
            self.assertEqual(''.join(gen), 'P 7tedvoy.')

        # check whether an early stop fits
        with self.subTest(comment='Early stop'):
            gf.gens = 'ABC', 'A Big City'
            gen = gf.getCombinedGenerator()
            self.assertEqual(''.join(gen), 'ABC')

        with self.subTest(comment='Commutative'):
            gf.gens = 'ABB', 'BB'
            gen1 = gf.getCombinedGenerator()
            gf2 = pagegenerators.GeneratorFactory()
            gf2.handle_arg('-intersect')
            gf2.gens = 'BB', 'ABB'
            gen2 = gf2.getCombinedGenerator()
            self.assertEqual(list(gen1), list(gen2))

    def test_ns(self) -> None:
        """Test namespace option."""
        gf = pagegenerators.GeneratorFactory()
        gf.handle_arg('-ns:1')
        gen = gf.getCombinedGenerator()
        self.assertIsNone(gen)

    def test_allpages_default(self) -> None:
        """Test allpages generator."""
        gf = pagegenerators.GeneratorFactory()
        self.assertFalse(gf.generator_specified)
        self.assertTrue(gf.handle_arg('-start:!'))
        self.assertTrue(gf.generator_specified)
        self.assertIsNotEmpty(gf.gens)
        self.assertIsNone(gf.gens[0])
        gf.handle_arg('-limit:10')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        self.assertIsNotNone(gf.gens[0])
        pages = set(gen)
        self.assertLessEqual(len(pages), 10)
        for page in pages:
            self.assertIsInstance(page, pywikibot.Page)
            self.assertEqual(page.namespace(), 0)

    def test_allpages_until(self) -> None:
        """Test allpages generator."""
        gf = pagegenerators.GeneratorFactory()
        self.assertTrue(gf.handle_arg('-start:Python'))
        self.assertTrue(gf.handle_arg('-until:Pywikibot'))
        self.assertTrue(gf.generator_specified)
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        for page in gen:
            self.assertIsInstance(page, pywikibot.Page)
            self.assertEqual(page.namespace(), 0)
            self.assertLessEqual(page.title(), 'Pywikibot')

    def test_allpages_ns(self) -> None:
        """Test allpages generator with namespace argument."""
        gf = pagegenerators.GeneratorFactory()
        self.assertTrue(gf.handle_arg('-start:!'))
        gf.handle_arg('-limit:10')
        gf.handle_arg('-ns:1')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        pages = set(gen)
        self.assertLessEqual(len(pages), 10)
        self.assertPagesInNamespaces(gen, 1)

    def test_regexfilter_default(self) -> None:
        """Test allpages generator with titleregex filter."""
        gf = pagegenerators.GeneratorFactory()
        # Matches titles with the same two or more continuous characters
        self.assertTrue(gf.handle_arg('-start'))
        self.assertTrue(gf.handle_arg('-titleregex:(.)\\1+'))
        gf.handle_arg('-limit:10')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        pages = list(gen)
        self.assertLessEqual(len(pages), 10)
        for page in pages:
            self.assertIsInstance(page, pywikibot.Page)
            self.assertRegex(page.title().lower(), '(.)\\1+')

    def test_regexfilter_ns_after(self) -> None:
        """Test allpages generator with titleregex and namespace filter."""
        gf = pagegenerators.GeneratorFactory()
        self.assertTrue(gf.handle_arg('-start'))
        self.assertTrue(gf.handle_arg('-titleregex:.*'))
        gf.handle_arg('-ns:1')
        gf.handle_arg('-limit:10')
        gen = gf.getCombinedGenerator()
        pages = list(gen)
        self.assertLessEqual(len(pages), 10)
        self.assertPagesInNamespaces(pages, 1)

    def test_regexfilter_ns_before(self) -> None:
        """Test allpages generator with namespace and titleregex filter."""
        gf = pagegenerators.GeneratorFactory()
        self.assertTrue(gf.handle_arg('-start'))
        gf.handle_arg('-ns:1')
        self.assertTrue(gf.handle_arg('-titleregex:.*'))
        gf.handle_arg('-limit:10')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        pages = list(gen)
        self.assertLessEqual(len(pages), 10)
        self.assertPagesInNamespaces(pages, 1)

    def test_regexfilternot_default(self) -> None:
        """Test allpages generator with titleregexnot filter."""
        gf = pagegenerators.GeneratorFactory()
        self.assertTrue(gf.handle_arg('-start'))
        # matches titles with less than 11 characters
        self.assertTrue(gf.handle_arg('-titleregexnot:.{11,}'))
        gf.handle_arg('-limit:10')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        pages = list(gen)
        self.assertLessEqual(len(pages), 10)
        for page in pages:
            self.assertIsInstance(page, pywikibot.Page)
            self.assertNotRegex(page.title().lower(), '.{11,}')

    def test_regexfilternot_ns_after(self) -> None:
        """Test allpages generator with titleregexnot and namespace filter."""
        gf = pagegenerators.GeneratorFactory()
        self.assertTrue(gf.handle_arg('-start'))
        self.assertTrue(gf.handle_arg('-titleregexnot:zzzz'))
        gf.handle_arg('-ns:1')
        gf.handle_arg('-limit:10')
        gen = gf.getCombinedGenerator()
        pages = list(gen)
        self.assertLessEqual(len(pages), 10)
        self.assertPagesInNamespaces(pages, 1)

    def test_regexfilternot_ns_before(self) -> None:
        """Test allpages generator with namespace and titleregexnot filter."""
        gf = pagegenerators.GeneratorFactory()
        self.assertTrue(gf.handle_arg('-start'))
        gf.handle_arg('-ns:1')
        self.assertTrue(gf.handle_arg('-titleregexnot:zzzz'))
        gf.handle_arg('-limit:10')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        pages = list(gen)
        self.assertLessEqual(len(pages), 10)
        self.assertPagesInNamespaces(pages, 1)

    def test_titleregex_not_default(self) -> None:
        """Test allpages generator with titleregex:not filter."""
        gf = pagegenerators.GeneratorFactory()
        self.assertTrue(gf.handle_arg('-start'))
        # matches titles with less than 11 characters
        self.assertTrue(gf.handle_arg('-titleregex:not:.{11,}'))
        gf.handle_arg('-limit:10')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        pages = list(gen)
        self.assertLessEqual(len(pages), 10)
        for page in pages:
            self.assertIsInstance(page, pywikibot.Page)
            self.assertNotRegex(page.title().lower(), '.{11,}')

    def test_titleregex_not_ns_after(self) -> None:
        """Test allpages generator with titleregex:not and namespace filter."""
        gf = pagegenerators.GeneratorFactory()
        self.assertTrue(gf.handle_arg('-start'))
        self.assertTrue(gf.handle_arg('-titleregex:not:zzzz'))
        gf.handle_arg('-ns:1')
        gf.handle_arg('-limit:10')
        gen = gf.getCombinedGenerator()
        pages = list(gen)
        self.assertLessEqual(len(pages), 10)
        self.assertPagesInNamespaces(pages, 1)

    def test_titleregex_not_ns_before(self) -> None:
        """Test allpages generator with namespace and titleregex:not filter."""
        gf = pagegenerators.GeneratorFactory()
        self.assertTrue(gf.handle_arg('-start'))
        gf.handle_arg('-ns:1')
        self.assertTrue(gf.handle_arg('-titleregex:not:zzzz'))
        gf.handle_arg('-limit:10')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        pages = list(gen)
        self.assertLessEqual(len(pages), 10)
        self.assertPagesInNamespaces(pages, 1)

    def test_allpages_with_two_ns(self) -> None:
        """Test that allpages fails with two ns as parameter."""
        gf = pagegenerators.GeneratorFactory()
        self.assertTrue(gf.handle_arg('-start'))
        gf.handle_arg('-ns:3,1')
        # allpages only accepts a single namespace, and will raise a
        # TypeError if self.namespaces contains more than one namespace.
        with self.assertRaisesRegex(
            TypeError,
                'allpages module does not support multiple namespaces'):
            gf.getCombinedGenerator()

    def test_prefixing_default(self) -> None:
        """Test prefixindex generator."""
        gf = pagegenerators.GeneratorFactory()
        self.assertTrue(gf.handle_arg('-prefixindex:a'))
        gf.handle_arg('-limit:10')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        pages = set(gen)
        self.assertLessEqual(len(pages), 10)
        for page in pages:
            self.assertIsInstance(page, pywikibot.Page)
            self.assertStartsWith(page.title().lower(), 'a')

    def test_prefixing_ns(self) -> None:
        """Test prefixindex generator with namespace filter."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        gf.handle_arg('-ns:1')
        gf.handle_arg('-prefixindex:a')
        gf.handle_arg('-limit:10')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        self.assertPagesInNamespaces(gen, 1)

    def test_recentchanges_timespan(self) -> None:
        """Test recentchanges generator with offset and duration params."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        gf.handle_arg('-recentchanges:120,70')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        with self.assertRaisesRegex(ValueError,
                                    r'^More than two parameters passed\.$'):
            gf.handle_arg('-recentchanges:3,2,1')
        with self.assertRaisesRegex(ValueError,
                                    r'^Negative valued parameters passed\.$'):
            gf.handle_arg('-recentchanges:12,-12')
        with self.assertRaisesRegex(ValueError,
                                    r'^More than two parameters passed\.$'):
            gf.handle_arg('-recentchanges:visualeditor,3,2,1')
        with self.assertRaisesRegex(ValueError,
                                    r'could not convert string to float:'):
            gf.handle_arg('-recentchanges:"mobile edit,-10,20"')

    def test_recentchanges_rctag(self) -> None:
        """Test recentchanges generator with recent changes tag."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        gf.handle_arg('-ns:0,2,4')
        gf.handle_arg('-recentchanges:visualeditor,500')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        self.assertPagesInNamespacesAll(gen, {0, 2, 4}, skip=True)

    def test_recentchanges_default(self) -> None:
        """Test recentchanges generator with default namespace setting."""
        if self.site.family.name.startswith('beta'):
            self.skipTest(
                f'Skipping {self.site} due to too many autoblocked users')
        gf = pagegenerators.GeneratorFactory(site=self.site)
        gf.handle_arg('-ns:0,1,2')
        gf.handle_arg('-recentchanges:50')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        self.assertPagesInNamespacesAll(gen, {0, 1, 2}, skip=True)

    def test_recentchanges_ns(self) -> None:
        """Test recentchanges generator with namespace."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        gf.handle_arg('-ns:1')
        gf.handle_arg('-recentchanges:10')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        self.assertPagesInNamespaces(gen, 1)

    def test_recentchanges_ns_multi(self) -> None:
        """Test recentchanges generator with multiple namespaces."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        gf.handle_arg('-ns:1')
        gf.handle_arg('-ns:3')
        gf.handle_arg('-recentchanges:10')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        self.assertPagesInNamespaces(gen, {1, 3})

    def test_pageid(self) -> None:
        """Test pageid parameter."""
        # Get reference pages and their pageids.
        gf = pagegenerators.GeneratorFactory(site=self.get_site())
        self.assertTrue(gf.handle_arg('-random'))
        gf.handle_arg('-limit:10')
        gen = gf.getCombinedGenerator()
        pages = list(gen)
        self.assertLength(pages, 10)
        # pipe-separated used as test reference.
        pageids = '|'.join(str(page.pageid) for page in pages)

        # Get by pageids.
        gf = pagegenerators.GeneratorFactory(site=self.get_site())
        gf.handle_arg(f'-pageid:{pageids}')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        pages_from_pageid = list(gen)
        self.assertLength(pages_from_pageid, 10)
        for page_a, page_b in zip(pages, pages_from_pageid):
            self.assertIsInstance(page_a, pywikibot.Page)
            self.assertIsInstance(page_b, pywikibot.Page)
            self.assertTrue(page_a, page_b)

    def test_pagegenerator(self) -> None:
        """Test page generator."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        gf.handle_arg('-page:Main Page')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)

    def test_random_generator_default(self) -> None:
        """Test random generator."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        gf.handle_arg('-random:1')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        pages = set(gen)
        self.assertLength(pages, 1)

    def test_random_generator_ns(self) -> None:
        """Test random generator with namespace."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        gf.handle_arg('-ns:1')
        gf.handle_arg('-random:1')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        self.assertPagesInNamespaces(gen, 1)

    def test_random_generator_ns_multi(self) -> None:
        """Test random generator with multiple namespaces."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        gf.handle_arg('-ns:1')
        gf.handle_arg('-ns:3')
        gf.handle_arg('-random:10')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        self.assertPagesInNamespaces(gen, {1, 3})

    def test_randomredirect_generator_default(self) -> None:
        """Test random generator."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        gf.handle_arg('-randomredirect:1')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        pages = list(gen)
        self.assertLength(pages, 1)

    def test_randomredirect_generator_ns(self) -> None:
        """Test random generator with namespace."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        gf.handle_arg('-ns:1')
        gf.handle_arg('-randomredirect:1')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        self.assertPagesInNamespaces(gen, 1)

    def test_randomredirect_generator_ns_multi(self) -> None:
        """Test random generator with multiple namespaces."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        gf.handle_arg('-ns:1')
        gf.handle_arg('-ns:3')
        gf.handle_arg('-randomredirect:10')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        self.assertPagesInNamespaces(gen, {1, 3})

    def test_pages_with_property_generator(self) -> None:
        """Test the pages_with_property_generator method."""
        mysite = self.get_site()
        for item in ('defaultsort', 'disambiguation', 'displaytitle',
                     'hiddencat', 'invalid_property'):
            if item in mysite.get_property_names():
                gf = pagegenerators.GeneratorFactory()
                gf.handle_arg(f'-property:{item}')
                gf.handle_arg('-limit:10')
                gen = gf.getCombinedGenerator()
                self.assertIsNotNone(gen)
                pages = list(gen)
                self.assertLessEqual(len(pages), 10)
                for page in pages:
                    self.assertIsInstance(page, pywikibot.Page)
                    if item == 'disambiguation':
                        self.assertTrue(page.isDisambig())
            else:
                with self.assertRaises(NotImplementedError):
                    mysite.pages_with_property(item)
                    self.fail(
                        f'NotImplementedError not raised for {item}')

    def test_empty_generator(self) -> None:
        """Test empty generator."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        gen = gf.getCombinedGenerator()
        self.assertIsNone(gen)

    def test_positionalargument(self) -> None:
        """Test page generator with positional argument."""
        gf1 = pagegenerators.GeneratorFactory(site=self.site,
                                              positional_arg_name='page')
        gf1.handle_arg('Main Page')
        gen1 = gf1.getCombinedGenerator()
        self.assertIsNotNone(gen1)
        gf2 = pagegenerators.GeneratorFactory(site=self.site)
        gf2.handle_arg('-page:Main Page')
        gen2 = gf2.getCombinedGenerator()
        self.assertIsNotNone(gen2)
        self.assertEqual(list(gen1), list(gen2))

    def test_positionalargument_with_colon(self) -> None:
        """Test page generator with positional argument with colon."""
        gf1 = pagegenerators.GeneratorFactory(site=self.site,
                                              positional_arg_name='page')
        gf1.handle_arg('Project:Main Page')
        gen1 = gf1.getCombinedGenerator()
        self.assertIsNotNone(gen1)
        gf2 = pagegenerators.GeneratorFactory(site=self.site)
        gf2.handle_arg('-page:Project:Main Page')
        gen2 = gf2.getCombinedGenerator()
        self.assertIsNotNone(gen2)
        self.assertEqual(list(gen1), list(gen2))

    def test_linter_generator_ns_valid_cat(self) -> None:
        """Test generator of pages with lint errors."""
        if not self.site.has_extension('Linter'):
            self.skipTest(
                f'The site {self.site} does not use Linter extension')
        gf = pagegenerators.GeneratorFactory(site=self.site)
        gf.handle_arg('-ns:1')
        gf.handle_arg('-limit:3')
        gf.handle_arg('-linter:obsolete-tag')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        pages = list(gen)
        self.assertLessEqual(len(pages), 5)
        for page in pages:
            self.assertIsInstance(page, pywikibot.Page)
            self.assertEqual(page._lintinfo['category'], 'obsolete-tag')
        self.assertPagesInNamespaces(pages, {1})

    def test_linter_generator_invalid_cat(self) -> None:
        """Test generator of pages with lint errors."""
        if not self.site.has_extension('Linter'):
            self.skipTest(
                f'The site {self.site} does not use Linter extension')
        gf = pagegenerators.GeneratorFactory(site=self.site)
        with self.assertRaises(AssertionError):
            gf.handle_arg('-linter:dummy')

    def test_linter_generator_show(self) -> None:
        """Test generator of pages with lint errors."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        if self.site.has_extension('Linter'):
            with self.assertRaises(SystemExit) as cm:
                gf.handle_arg('-linter:show')
            self.assertEqual(cm.exception.code, 0)
        else:
            with self.assertRaisesRegex(
                UnknownExtensionError,
                r'-linter needs a site with Linter extension\.',
            ):
                gf.handle_arg('-linter:show')

    def test_querypage_generator_with_valid_page(self) -> None:
        """Test generator of pages with lint errors."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        gf.handle_arg('-querypage:Ancientpages')
        gf.handle_arg('-limit:5')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        pages = list(gen)
        self.assertLessEqual(len(pages), 5)
        for page in pages:
            self.assertIsInstance(page, pywikibot.Page)

    def test_querypage_generator_with_invalid_page(self) -> None:
        """Test generator of pages with lint errors."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        with self.assertRaisesRegex(ValueError, 'dummy not in'):
            gf.handle_arg('-querypage:dummy')

    def test_querypage_generator_with_no_page(self) -> None:
        """Test generator of pages with lint errors."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        with self.assertRaises(SystemExit) as cm:
            gf.handle_arg('-querypage')
        self.assertEqual(cm.exception.code, 0)


class TestFactoryGeneratorNewpages(TestCase):

    """Test pagegenerators.GeneratorFactory for newpages."""

    # Detached from TestFactoryGenerator due to T159029

    sites = {
        'eswiki': {
            'family': 'wikipedia',
            'code': 'es',
        },
        'commons': {
            'family': 'commons',
            'code': 'commons',
        },
        'ruwikt': {
            'family': 'wiktionary',
            'code': 'ru',
        },
        'meta': {
            'family': 'meta',
            'code': 'meta',
        },
        'frsource': {
            'family': 'wikisource',
            'code': 'fr',
        },
        'devoy': {
            'family': 'wikivoyage',
            'code': 'de',
        },
    }

    def test_newpages_default(self, key) -> None:
        """Test newpages generator."""
        site = self.get_site(key)
        gf = pagegenerators.GeneratorFactory(site=site)
        gf.handle_arg('-newpages:60')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        pages = set(gen)
        self.assertLessEqual(len(pages), 60)

        newpages_url = self.site.base_url(
            self.site.path() + '?title=Special:NewPages&uselang=en')
        failure_message = 'No new pages returned by -newpages. If this is ' \
            f'the only failure, check whether {newpages_url} contains any ' \
            'pages. If not, create a new page on the site to make the test ' \
            'pass again.'

        self.assertIsNotEmpty(pages, msg=failure_message)

    def test_newpages_ns_default(self, key) -> None:
        """Test newpages generator with limit argument."""
        site = self.get_site(key)
        gf = pagegenerators.GeneratorFactory(site=site)
        gf.handle_arg('-newpages:10')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        self.assertPagesInNamespaces(gen, 0)

    def test_newpages_ns(self, key) -> None:
        """Test newpages generator with limit argument and namespace filter."""
        site = self.get_site(key)
        gf = pagegenerators.GeneratorFactory(site=site)
        gf.handle_arg('-ns:1')
        gf.handle_arg('-newpages:10')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        self.assertPagesInNamespaces(gen, 1)


class TestWantedFactoryGenerator(DefaultSiteTestCase):

    """Test pagegenerators.GeneratorFactory for wanted pages."""

    def setUp(self) -> None:
        """Set up tests."""
        super().setUp()
        self.gf = pagegenerators.GeneratorFactory(site=self.site)

    def _generator_with_tests(self):
        """Test generator."""
        gen = self.gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        pages = list(gen)
        self.assertLessEqual(len(pages), 5)
        yield from pages

    def test_wanted_pages(self) -> None:
        """Test wantedpages generator."""
        self.gf.handle_arg('-wantedpages:5')
        for page in self._generator_with_tests():
            self.assertIsInstance(page, pywikibot.Page)

    def test_wanted_files(self) -> None:
        """Test wantedfiles generator."""
        if self.site.sitename == 'wowwiki:uk':
            self.skipTest(f'Skipping {self.site} due to T362384')

        self.gf.handle_arg('-wantedfiles:5')
        for page in self._generator_with_tests():
            self.assertIsInstance(page, pywikibot.Page)
            if not isinstance(page, pywikibot.FilePage):
                with self.assertRaisesRegex(ValueError,  # pragma: no cover
                                            'does not have a valid extension'):
                    pywikibot.FilePage(page)
            else:
                self.assertIsInstance(page.latest_file_info.mime, str)

    def test_wanted_templates(self) -> None:
        """Test wantedtemplates generator."""
        self.gf.handle_arg('-wantedtemplates:5')
        for page in self._generator_with_tests():
            self.assertIsInstance(page, pywikibot.Page)
            self.assertEqual(page.namespace(), 10)

    def test_wanted_categories(self) -> None:
        """Test wantedcategories generator."""
        self.gf.handle_arg('-wantedcategories:5')
        for page in self._generator_with_tests():
            self.assertIsInstance(page, pywikibot.Category)


class TestFactoryGeneratorWikibase(WikidataTestCase):

    """Test pagegenerators.GeneratorFactory on Wikibase site."""

    def test_onlyif(self) -> None:
        """Test -onlyif without qualifiers."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        gf.handle_arg('-page:Q15745378')
        self.assertTrue(gf.handle_arg(
            '-onlyif:P1476=International Journal of Minerals\\, '
            'Metallurgy\\, and Materials'))
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        self.assertLength(set(gen), 1)

    def test_onlyifnot(self) -> None:
        """Test -onlyifnot without qualifiers."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        gf.handle_arg('-page:Q15745378')
        gf.handle_arg('-onlyifnot:P1476=International Journal of Minerals\\, '
                      'Metallurgy\\, and Materials')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        self.assertIsEmpty(set(gen))

    def test_onlyif_not(self) -> None:
        """Test -onlyif:not without qualifiers."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        gf.handle_arg('-page:Q15745378')
        gf.handle_arg('-onlyif:not:P1476=International Journal of Minerals\\, '
                      'Metallurgy\\, and Materials')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        self.assertIsEmpty(set(gen))

    def test_onlyif_qualifiers(self) -> None:
        """Test -onlyif with qualifiers."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        gf.handle_arg('-page:Q668')
        gf.handle_arg('-onlyif:P47=Q837,P805=Q3088768')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        self.assertLength(set(gen), 1)

    def test_searchitem(self) -> None:
        """Test -searchitem."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        gf.handle_arg('-searchitem:abc')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        self.assertIsNotNone(next(gen))

    def test_searchitem_language(self) -> None:
        """Test -searchitem with custom language specified."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        gf.handle_arg('-searchitem:en:abc')
        gf.handle_arg('-limit:7')
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        result = {page.title() for page in gen}
        self.assertIn('Q169889', result)  # American Broadcasting Company
        self.assertIn('Q9779', result)  # alphabet, also known as ABC
        self.assertIn('Q1057802', result)  # ABC programming language

    def test_get_category_site(self) -> None:
        """Test the getCategory method."""
        # With default site
        gf = pagegenerators.GeneratorFactory()
        cat = gf.getCategory('foo')[0]
        self.assertEqual(cat.site, pywikibot.Site())
        # With a user-specified site
        fa_wikisource = pywikibot.Site('fa', 'wikisource')
        gf = pagegenerators.GeneratorFactory(fa_wikisource)
        cat = gf.getCategory('foo')[0]
        self.assertEqual(cat.site, fa_wikisource)


class TestLogeventsFactoryGenerator(DefaultSiteTestCase):

    """Test GeneratorFactory with pagegenerators.LogeventsPageGenerator."""

    @classmethod
    def setUpClass(cls) -> None:
        """Set up test class."""
        super().setUpClass()
        site = pywikibot.Site()
        newuser_logevents = list(site.logevents(logtype='newusers', total=1))
        if not newuser_logevents:
            raise unittest.SkipTest('No newuser logs found to test with.')

    login = True

    def test_logevents_parse(self) -> None:
        """Test wrong logevents option."""
        factory = pagegenerators.GeneratorFactory
        gf = factory()
        self.assertFalse(gf.handle_arg('-log'))
        self.assertFalse(gf.handle_arg('-log:text_here'))
        msg = r'^Invalid -logevents parameter "anyevent"$'
        with self.assertRaisesRegex(NotImplementedError, msg):
            gf.handle_arg('-logevents:anyevent')
        # test that old format log option is not handled by any handler method.
        gf_mock = mock.create_autospec(gf)
        self.assertFalse(factory.handle_arg(gf_mock, '-anotherlog'))
        self.assertFalse(gf_mock.method_calls)

    def test_logevents_with_start_timestamp(self) -> None:
        """Test -logevents which uses timestamp for start."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        # We limit the results to 1 as running this on large websites like
        # Wikipedia will give an insane number of results as it asks for all
        # logevents since beginning till now.
        self.assertTrue(gf.handle_arg('-limit:1'))
        self.assertTrue(gf.handle_arg('-logevents:newusers,,21000101'))
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        pages = set(gen)
        self.assertIsNotEmpty(pages)
        for item in pages:
            self.assertIsInstance(item, pywikibot.User)

    def test_logevents_with_start_and_end_timestamp(self) -> None:
        """Test -logevents which uses timestamps for start and end."""
        gf = pagegenerators.GeneratorFactory(site=self.site)
        self.assertTrue(
            gf.handle_arg('-logevents:newusers,,21000101,20990101'))
        gen = gf.getCombinedGenerator()
        self.assertIsNotNone(gen)
        pages = set(gen)
        self.assertIsEmpty(pages)


class PageGeneratorIntersectTestCase(GeneratorIntersectTestCase,
                                     RecentChangesTestCase):

    """Page intersect_generators test cases."""

    def test_intersect_newpages_twice(self) -> None:
        """Test newpages intersection."""
        site = self.get_site()
        self.assertEqualItertools(
            [pagegenerators.NewpagesPageGenerator(site=site, total=10),
             pagegenerators.NewpagesPageGenerator(site=site, total=10)])

    def test_intersect_newpages_and_recentchanges(self) -> None:
        """Test intersection between newpages and recentchanges."""
        site = self.get_site()
        self.assertEqualItertools(
            [pagegenerators.NewpagesPageGenerator(site=site, total=50),
             pagegenerators.RecentChangesPageGenerator(site=site, total=200)])


class EnWikipediaPageGeneratorIntersectTestCase(GeneratorIntersectTestCase,
                                                RecentChangesTestCase):

    """Page intersect_generators test cases."""

    family = 'wikipedia'
    code = 'en'

    def test_intersect_newpages_csd(self) -> None:
        """Test intersection between newpages and sd candidates."""
        site = self.get_site()
        self.assertEqualItertools([
            pagegenerators.NewpagesPageGenerator(site=site, total=10),
            pagegenerators.CategorizedPageGenerator(
                pywikibot.Category(
                    site, 'Category:Candidates_for_speedy_deletion'))]
        )


@require_modules('requests_sse')
class EventStreamsPageGeneratorTestCase(RecentChangesTestCase):

    """Test case for Live Recent Changes pagegenerator."""

    def test_RC_pagegenerator_result(self) -> None:
        """Test RC pagegenerator."""
        site = self.get_site()
        pagegenerator = pagegenerators.LiveRCPageGenerator(site,
                                                           total=self.length)
        entries = list(pagegenerator)
        self.assertLength(entries, self.length)

        testentry = entries[0]
        self.assertEqual(testentry.site, site)
        self.assertHasAttr(testentry, '_rcinfo')

        rcinfo = testentry._rcinfo
        self.assertEqual(rcinfo['server_name'], site.hostname())
        self.assertEqual(rcinfo['wiki'], site.dbName())

        for key in ['type', 'namespace', 'title', 'comment',
                    'timestamp', 'user', 'bot']:
            self.assertIn(key, rcinfo)


class TestUnconnectedPageGenerator(DefaultSiteTestCase):

    """Test UnconnectedPageGenerator."""

    def test_unconnected_with_repo(self) -> None:
        """Test UnconnectedPageGenerator."""
        site = self.site.data_repository()
        if not site:
            self.skipTest('Site is not using a Wikibase repository')

        pages = list(
            pagegenerators.UnconnectedPageGenerator(self.site, 3, strict=True))
        self.assertLessEqual(len(pages), 3)

        pattern = (fr'Page \[\[({site.sitename}:|{site.code}:)-1\]\]'
                   r" doesn't exist\.")
        for page in pages:
            with self.subTest(page=page), self.assertRaisesRegex(NoPageError,
                                                                 pattern):
                page.data_item()

    def test_unconnected_without_repo(self) -> None:
        """Test that it raises a ValueError on sites without repository."""
        if self.site.data_repository():
            self.skipTest('Site is using a Wikibase repository')
        with self.assertRaises(ValueError):
            for _ in pagegenerators.UnconnectedPageGenerator(self.site,
                                                             total=5):
                raise AssertionError(
                    "this shouldn't be reached")  # pragma: no cover


class TestLinksearchPageGenerator(TestCase):

    """Tests for pagegenerators.LinksearchPageGenerator."""

    family = 'wikipedia'
    code = 'de'

    def test_weblink(self) -> None:
        """Test -weblink."""
        cases = (
            ('wikipedia.org', 'wikipedia.org'),
            ('en.wikipedia.org', 'http://en.wikipedia.org'),
            ('https://fr.wikipedia.org', 'https://fr.wikipedia.org'),
            ('ftp://*', 'ftp://')
        )

        for search, expected in cases:
            with self.subTest(search=search, expected=expected):
                gf = pagegenerators.GeneratorFactory(site=self.site)
                gf.handle_arg(f'-weblink:{search}')
                gf.handle_arg('-ns:2')
                gf.handle_arg('-limit:1')
                gen = gf.getCombinedGenerator()
                genlist = list(gen)
                self.assertLength(genlist, 1)

                page = genlist[0]
                self.assertIsInstance(page, pywikibot.Page)
                self.assertTrue(page.exists())
                self.assertEqual(page.namespace(), 2)
                self.assertIn(expected, page.text)

    def test_double_opposite_protocols(self) -> None:
        """Test LinksearchPageGenerator with two opposite protocols."""
        msg = (
            r"^Protocol 'https' was specified, but 'http' was found in"
            r' searched url$'
        )
        with self.assertRaisesRegex(ValueError, msg):
            pagegenerators.LinksearchPageGenerator('http://w.wiki',
                                                   protocol='https',
                                                   site=self.site)

    def test_double_same_protocols(self) -> None:
        """Test LinksearchPageGenerator with two same protocols."""
        gen = pagegenerators.LinksearchPageGenerator('https://w.wiki',
                                                     protocol='https',
                                                     site=self.site,
                                                     total=1)
        self.assertIsInstance(gen, pywikibot.data.api.PageGenerator)
        self.assertLength(list(gen), 1)


if __name__ == '__main__':
    with suppress(SystemExit):
        unittest.main()
