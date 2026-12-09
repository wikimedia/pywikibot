#!/usr/bin/env python3
#
# (C) Pywikibot team, 2008-2026
#
# Distributed under the terms of the MIT license.
#
"""Tests for the page module."""
from __future__ import annotations

import inspect
import pickle
import re
import time
import unittest
from contextlib import suppress
from datetime import timedelta
from unittest import mock

import pywikibot
import pywikibot.page
from pywikibot import config
from pywikibot.data import api
from pywikibot.exceptions import (
    APIError,
    ApiTimeoutError,
    Error,
    InvalidTitleError,
    IsNotRedirectPageError,
    IsRedirectPageError,
    NoPageError,
    SectionError,
    UnknownExtensionError,
)
from pywikibot.tools import suppress_warnings
from tests import WARN_SITE_CODE, unittest_print
from tests.aspects import (
    DefaultSiteTestCase,
    DeprecationTestCase,
    SiteAttributeTestCase,
    TestCase,
)
from tests.utils import skipping


EMPTY_TITLE_RE = r'Title must be specified and not empty if source is a Site\.'
INVALID_TITLE_RE = r'The link \[\[.*\]\] does not contain a page title'
NO_PAGE_RE = r"doesn't exist\."


class TestLinkObject(SiteAttributeTestCase):

    """Test cases for Link objects."""

    sites = {
        'enwiki': {
            'family': 'wikipedia',
            'code': 'en',
        },
        'frwiki': {
            'family': 'wikipedia',
            'code': 'fr',
        },
        'itwikt': {
            'family': 'wiktionary',
            'code': 'it',
        },
        'enws': {
            'family': 'wikisource',
            'code': 'en',
        },
        'itws': {
            'family': 'wikisource',
            'code': 'it',
        },
    }

    cached = True

    namespaces = {0: [''],        # en.wikipedia.org namespaces for testing
                  1: ['Talk:'],   # canonical form first, then others
                  2: ['User:'],   # must end with :
                  3: ['User talk:', 'User_talk:'],
                  4: ['Wikipedia:', 'Project:', 'WP:'],
                  5: ['Wikipedia talk:', 'Project talk:', 'Wikipedia_talk:',
                      'Project_talk:', 'WT:'],
                  6: ['File:'],
                  7: ['Image talk:', 'Image_talk:'],
                  8: ['MediaWiki:'],
                  9: ['MediaWiki talk:', 'MediaWiki_talk:'],
                  10: ['Template:'],
                  11: ['Template talk:', 'Template_talk:'],
                  12: ['Help:'],
                  13: ['Help talk:', 'Help_talk:'],
                  14: ['Category:'],
                  15: ['Category talk:', 'Category_talk:'],
                  100: ['Portal:'],
                  101: ['Portal talk:', 'Portal_talk:'],
                  }
    titles = {
        # just a bunch of randomly selected titles
        # input format                  : expected output format
        'Cities in Burkina Faso':        'Cities in Burkina Faso',
        'eastern Sayan':                 'Eastern Sayan',
        'The_Addams_Family_(pinball)':   'The Addams Family (pinball)',
        'Hispanic  (U.S.  Census)':      'Hispanic (U.S. Census)',
        'Stołpce':                       'Stołpce',
        'Nowy_Sącz':                     'Nowy Sącz',
        'battle of Węgierska  Górka':    'Battle of Węgierska Górka',
    }

    def testNamespaces(self) -> None:
        """Test that Link() normalizes namespace names."""
        for num in self.namespaces:
            for prefix in self.namespaces[num]:
                link = pywikibot.page.Link(
                    prefix + list(self.titles)[0], self.enwiki)
                self.assertEqual(link.namespace, num)
                # namespace prefixes are case-insensitive
                lowered_link = pywikibot.page.Link(
                    prefix.lower() + list(self.titles)[1], self.enwiki)
                self.assertEqual(lowered_link.namespace, num)

    def testTitles(self) -> None:
        """Test that Link() normalizes titles."""
        for title in self.titles:
            for num in (0, 1):
                link = pywikibot.page.Link(self.namespaces[num][0] + title,
                                           self.enwiki)
                self.assertEqual(link.title, self.titles[title])
                # prefixing name with ":" shouldn't change result
                prefixed_link = pywikibot.page.Link(
                    ':' + self.namespaces[num][0] + title, self.enwiki)
                self.assertEqual(prefixed_link.title, self.titles[title])

    def testHashCmp(self) -> None:
        """Test hash comparison."""
        # All links point to en:wikipedia:Test
        l1 = pywikibot.page.Link('Test', source=self.enwiki)
        l2 = pywikibot.page.Link('en:Test', source=self.frwiki)
        l3 = pywikibot.page.Link('wikipedia:en:Test', source=self.itwikt)

        def assertHashCmp(link1, link2) -> None:
            self.assertEqual(link1, link2)
            self.assertEqual(hash(link1), hash(link2))

        assertHashCmp(l1, l2)
        assertHashCmp(l1, l3)
        assertHashCmp(l2, l3)

        # fr:wikipedia:Test
        other = pywikibot.page.Link('Test', source=self.frwiki)

        self.assertNotEqual(l1, other)
        self.assertNotEqual(hash(l1), hash(other))

    def test_ns_title(self) -> None:
        """Test that title is returned with correct namespace."""
        l1 = pywikibot.page.Link('Indice:Test', source=self.itws)
        self.assertEqual(l1.ns_title(), 'Index:Test')
        self.assertEqual(l1.ns_title(onsite=self.enws), 'Index:Test')

        # wikisource:it kept Autore as canonical name
        l2 = pywikibot.page.Link('Autore:Albert Einstein', source=self.itws)
        self.assertEqual(l2.ns_title(), 'Autore:Albert Einstein')
        self.assertEqual(l2.ns_title(onsite=self.enws),
                         'Author:Albert Einstein')

        # Translation namespace does not exist on wikisource:it
        l3 = pywikibot.page.Link('Translation:Albert Einstein',
                                 source=self.enws)
        self.assertEqual(l3.ns_title(), 'Translation:Albert Einstein')
        with self.assertRaisesRegex(
                InvalidTitleError,
                'No corresponding title found for '
                'namespace Translation: on wikisource:it.'):
            l3.ns_title(onsite=self.itws)


class TestPageTitle(DefaultSiteTestCase):

    """Test Page title formatting."""

    dry = True

    def test_reuses_section(self) -> None:
        """Test that title formatting retrieves the section once."""
        page = pywikibot.Page(self.site, 'Help:Test page#Testing')

        with mock.patch.object(page, 'section', wraps=page.section) as section:
            title = page.title()

        self.assertEqual(title, 'Help:Test page#Testing')
        section.assert_called_once_with()


class TestPageGet(DefaultSiteTestCase):

    """Test retrieving page text."""

    dry = True

    def _page_with_text(self, title: str, text: str) -> pywikibot.Page:
        """Return a page with cached *text*."""
        page = pywikibot.Page(self.site, title)
        page._revid = 1
        page._isredir = False
        page._revisions[1] = pywikibot.page.Revision(
            revid=1, slots={'main': {'*': text}})
        return page

    def test_latest_revision_id_loads_current_revision(self) -> None:
        """Test loading and caching the latest revision ID."""
        page = pywikibot.Page(self.site, 'Test page')
        revision = pywikibot.page.Revision(revid=123)

        def loadrevisions(loaded_page) -> None:
            loaded_page._revisions[revision.revid] = revision
            loaded_page.latest_revision_id = revision.revid

        with mock.patch.object(
                self.site, 'loadrevisions',
                side_effect=loadrevisions) as loadrevisions:
            self.assertEqual(page.latest_revision_id, revision.revid)
            self.assertEqual(page.latest_revision_id, revision.revid)

        loadrevisions.assert_called_once_with(page)
        self.assertEqual(list(page._revisions), [revision.revid])
        self.assertIs(page._revisions[revision.revid], revision)
        self.assertIsNone(revision.text)

    def test_get_does_not_validate_section(self) -> None:
        """Test that get does not inspect a title section."""
        text = '== Existing ==\nText'
        page = self._page_with_text('Test#Missing', text)

        with mock.patch.object(page, 'section') as section:
            self.assertEqual(page.get(), text)
        section.assert_not_called()

    def test_text_section_regressions(self) -> None:
        """Test parser-normalized headings do not affect page text."""
        cases = (
            (
                'T422856',
                'Test#Radio stations in India by state',
                '==== Radio stations  in India by state ====\nContent',
            ),
            (
                'T411307',
                'Test#Japanese superhero films by decade',
                '==== Japanese superhero films\u200e by decade ====\nContent',
            ),
        )

        for task, title, text in cases:
            with self.subTest(task=task):
                page = self._page_with_text(title, text)
                self.assertEqual(page.text, text)

    def test_check_section(self) -> None:
        """Test explicit section validation."""
        page = self._page_with_text('Test#Existing', '== Existing ==\nText')
        page._check_section()

        page = self._page_with_text('Test#Missing', '== Existing ==\nText')

        with self.assertRaisesRegex(SectionError,
                                    "'Missing' is not a valid section"):
            page._check_section()

    def test_check_section_ignores_lrm_in_heading(self) -> None:
        """A fragment without U+200E still matches the wikitext heading.

        T411307. The heading text kept by the page is not rewritten.
        """
        text = '==== Japanese superhero films\u200e by decade ====\nContent'
        page = self._page_with_text(
            'Test#Japanese superhero films by decade', text)
        page._check_section()
        self.assertEqual(page.text, text)

    def test_check_section_missing_page(self) -> None:
        """Test strict redirect checking preserves a missing target."""
        page = pywikibot.Page(self.site, 'Missing#Section')
        page._getexception = NoPageError(page)

        page._check_section()

    def test_redirect_target_checks_section(self) -> None:
        """Test explicit redirect section validation is preserved."""
        page = pywikibot.Page(self.site, 'Redirect')
        page._isredir = True
        data = {
            'query': {
                'redirects': [{
                    'from': 'Redirect',
                    'to': 'Target',
                    'tofragment': 'Section',
                }],
                'pages': {'1': {'title': 'Target'}},
            },
        }
        request = mock.Mock()
        request.submit.return_value = data

        with (
            mock.patch.object(
                self.site, 'simple_request', return_value=request),
            mock.patch.object(
                pywikibot.Page, '_check_section') as check_section
        ):
            target = page.getRedirectTarget(ignore_section=False)

        self.assertEqual(target.title(), 'Target#Section')
        check_section.assert_called_once_with()


class TestPageObjectEnglish(TestCase):

    """Test Page Object using English Wikipedia."""

    family = 'wikipedia'
    code = 'en'

    cached = True

    def testGeneral(self) -> None:
        """Test general features of a page."""
        site = self.get_site()
        mainpage = self.get_mainpage()
        maintalk = mainpage.toggleTalkPage()

        family_name = (site.family.name + ':'
                       if pywikibot.config.family != site.family.name
                       else '')
        self.assertEqual(str(mainpage),
                         f'[[{family_name}{site.code}:{mainpage.title()}]]')
        self.assertLess(mainpage, maintalk)

    def testHelpTitle(self) -> None:
        """Test title() method options in Help namespace."""
        site = self.get_site()
        p1 = pywikibot.Page(site, 'Help:Test page#Testing')
        ns_name = 'Help'
        if site.namespaces[12][0] != ns_name:
            ns_name = site.namespaces[12][0]  # pragma: no cover
        self.assertEqual(p1.title(), ns_name + ':Test page#Testing')
        self.assertEqual(p1.title(underscore=True),
                         ns_name + ':Test_page#Testing')
        self.assertEqual(p1.title(with_ns=False), 'Test page#Testing')
        self.assertEqual(p1.title(with_section=False), ns_name + ':Test page')
        self.assertEqual(p1.title(with_ns=False, with_section=False),
                         'Test page')
        self.assertEqual(p1.title(as_url=True),
                         ns_name + '%3ATest_page%23Testing')
        self.assertEqual(p1.title(as_link=True, insite=site),
                         '[[' + ns_name + ':Test page#Testing]]')
        self.assertEqual(
            p1.title(as_link=True, force_interwiki=True, insite=site),
            '[[en:' + ns_name + ':Test page#Testing]]')
        self.assertEqual(p1.title(as_link=True, textlink=True, insite=site),
                         p1.title(as_link=True, textlink=False, insite=site))
        self.assertEqual(p1.title(as_link=True, with_ns=False, insite=site),
                         '[[' + ns_name + ':Test page#Testing|Test page]]')
        self.assertEqual(p1.title(as_link=True, force_interwiki=True,
                                  with_ns=False, insite=site),
                         '[[en:' + ns_name + ':Test page#Testing|Test page]]')
        self.assertEqual(p1.title(as_link=True, textlink=True,
                                  with_ns=False, insite=site),
                         p1.title(as_link=True, textlink=False,
                                  with_ns=False, insite=site))

    def testFileTitle(self) -> None:
        """Test title() method options in File namespace."""
        # also test a page with non-ASCII chars and a different namespace
        site = self.get_site()
        p2 = pywikibot.Page(site, 'File:Jean-Léon Gérôme 003.jpg')
        ns_name = 'File'
        if site.namespaces[6][0] != ns_name:
            ns_name = site.namespaces[6][0]  # pragma: no cover
        self.assertEqual(p2.title(), 'File:Jean-Léon Gérôme 003.jpg')
        self.assertEqual(p2.title(underscore=True),
                         'File:Jean-Léon_Gérôme_003.jpg')
        self.assertEqual(p2.title(with_ns=False), 'Jean-Léon Gérôme 003.jpg')
        self.assertEqual(p2.title(with_section=False),
                         'File:Jean-Léon Gérôme 003.jpg')
        self.assertEqual(p2.title(with_ns=False, with_section=False),
                         'Jean-Léon Gérôme 003.jpg')
        self.assertEqual(p2.title(as_url=True),
                         'File%3AJean-L%C3%A9on_G%C3%A9r%C3%B4me_003.jpg')
        self.assertEqual(p2.title(as_link=True, insite=site),
                         '[[File:Jean-Léon Gérôme 003.jpg]]')
        self.assertEqual(
            p2.title(as_link=True, force_interwiki=True, insite=site),
            '[[en:File:Jean-Léon Gérôme 003.jpg]]')
        self.assertEqual(p2.title(as_link=True, textlink=True, insite=site),
                         '[[:File:Jean-Léon Gérôme 003.jpg]]')
        self.assertEqual(p2.title(as_filename=True),
                         'File_Jean-Léon_Gérôme_003.jpg')
        self.assertEqual(
            p2.title(as_link=True, with_ns=False, insite=site),
            '[[File:Jean-Léon Gérôme 003.jpg|Jean-Léon Gérôme 003.jpg]]')
        self.assertEqual(
            p2.title(as_link=True, force_interwiki=True,
                     with_ns=False, insite=site),
            '[[en:File:Jean-Léon Gérôme 003.jpg|Jean-Léon Gérôme 003.jpg]]')
        self.assertEqual(
            p2.title(as_link=True, textlink=True,
                     with_ns=False, insite=site),
            '[[:File:Jean-Léon Gérôme 003.jpg|Jean-Léon Gérôme 003.jpg]]')
        for title in (
            'Help:Example',  # wrong namespace
            'File:Example',  # no file extension
            'File:Example #3.jpg',  # file extension in section
        ):
            with (
                self.subTest(title=title),
                self.assertRaisesRegex(
                    ValueError,
                    r'(not.*valid.*file'
                    r'|not in the file namespace'
                    r'|does not have a valid extension)'
                )
            ):
                pywikibot.FilePage(site, title)

    def testImageAndDataRepository(self) -> None:
        """Test image_repository and data_repository page attributes."""
        site = self.get_site()
        p1 = pywikibot.Page(site, 'Help:Test page#Testing')
        self.assertIsInstance(p1.image_repository, pywikibot.site.APISite)
        self.assertEqual(p1.image_repository,
                         pywikibot.site.APISite('commons', 'commons'))

        p2 = pywikibot.Page(site, 'File:Jean-Léon Gérôme 003.jpg')
        self.assertIsInstance(p2.data_repository, pywikibot.site.APISite)
        self.assertEqual(p2.data_repository,
                         pywikibot.site.APISite('wikidata', 'wikidata'))

    def test_creation(self) -> None:
        """Test Page.oldest_revision."""
        mainpage = self.get_mainpage()
        self.assertEqual(mainpage.oldest_revision.user, 'TwoOneTwo')
        self.assertIsInstance(mainpage.oldest_revision.timestamp,
                              pywikibot.Timestamp)

    def test_get_revision_content(self) -> None:
        """Test page.get_revision() with content."""
        mainpage = self.get_mainpage()
        revid = mainpage.oldest_revision.revid
        self.assertIsNone(mainpage.oldest_revision.text)
        self.assertIsNone(mainpage._revisions[revid].text)
        text = mainpage.get_revision(revid, content=True).text
        self.assertEqual(
            text[:53], "'''[[Welcome, newcomers|Welcome]] to [[Wikipedia]]'''")
        self.assertEqual(text, mainpage._revisions[revid].text)
        with skipping(AssertionError, msg='T304786'):
            self.assertEqual(text, mainpage.oldest_revision.text)


class TestPageObject(DefaultSiteTestCase):

    """Test Page object."""

    cached = True

    def testSite(self) -> None:
        """Test site() method."""
        mainpage = self.get_mainpage()
        self.assertEqual(mainpage.site, self.site)

    def testNamespace(self) -> None:
        """Test namespace() method."""
        mainpage = self.get_mainpage()
        maintalk = mainpage.toggleTalkPage()

        if ':' not in mainpage.title():
            self.assertEqual(mainpage.namespace(), 0)
        self.assertEqual(maintalk.namespace(), mainpage.namespace() + 1)

        badpage = self.get_missing_article()
        self.assertEqual(badpage.namespace(), 0)

    def testBasePageConstructor(self) -> None:
        """Test BasePage constructor."""
        site = self.get_site()

        # Should not raise an error as the constructor only requires
        # the site parameter.
        # Empty string or None as title raises error.
        page = pywikibot.page.BasePage(site)
        with self.assertRaisesRegex(InvalidTitleError, INVALID_TITLE_RE):
            page.title()

        page = pywikibot.page.BasePage(site, title='')
        with self.assertRaisesRegex(InvalidTitleError, INVALID_TITLE_RE):
            page.title()

        with self.assertRaisesRegex(ValueError, 'Title cannot be None.'):
            pywikibot.page.BasePage(site, title=None)

    def testPageConstructor(self) -> None:
        """Test Page constructor."""
        site = self.get_site()
        mainpage = self.get_mainpage()

        # Test that Page() needs a title when Site is used as source.
        with self.assertRaisesRegex(ValueError, EMPTY_TITLE_RE):
            pywikibot.Page(site)

        with self.assertRaisesRegex(ValueError, EMPTY_TITLE_RE):
            pywikibot.Page(site, '')

        # Test Page as source.
        p1 = pywikibot.Page(mainpage)
        self.assertEqual(p1, mainpage)

        # Test not valid source.
        with self.assertRaisesRegex(Error,
                                    r"Invalid argument type '<\w* '\w*'>' in "
                                    'Page initializer: dummy'):
            pywikibot.Page('dummy')

    def testTitle(self) -> None:
        """Test title() method options in article namespace."""
        # at last test article namespace
        site = self.get_site()
        p2 = pywikibot.Page(site, 'Test page')
        self.assertEqual(p2.title(), 'Test page')
        self.assertEqual(p2.title(underscore=True), 'Test_page')
        self.assertEqual(p2.title(), p2.title(with_ns=False))
        self.assertEqual(p2.title(), p2.title(with_section=False))
        self.assertEqual(p2.title(as_url=True), p2.title(underscore=True))
        self.assertEqual(p2.title(as_link=True, insite=site), '[[Test page]]')
        self.assertEqual(p2.title(as_filename=True), p2.title(underscore=True))
        self.assertEqual(p2.title(underscore=True),
                         p2.title(underscore=True, with_ns=False))
        self.assertEqual(p2.title(underscore=True),
                         p2.title(underscore=True, with_section=False))
        self.assertEqual(p2.title(underscore=True, as_url=True),
                         p2.title(underscore=True))
        self.assertEqual(p2.title(underscore=True, as_link=True, insite=site),
                         p2.title(as_link=True, insite=site))
        self.assertEqual(p2.title(underscore=True, as_filename=True),
                         p2.title(underscore=True))
        self.assertEqual(p2.title(),
                         p2.title(with_ns=False, with_section=False))
        self.assertEqual(p2.title(as_url=True),
                         p2.title(with_ns=False, as_url=True))
        self.assertEqual(p2.title(as_link=True, insite=site),
                         p2.title(with_ns=False, as_link=True, insite=site))
        self.assertEqual(p2.title(as_filename=True),
                         p2.title(with_ns=False, as_filename=True))
        self.assertEqual(p2.title(with_ns=False, as_link=True,
                                  force_interwiki=True, insite=site),
                         '[[' + site.code + ':Test page|Test page]]')

        title1 = 'Test Page (bracketed)'
        title2 = 'Test Page (bracketed) (bracketed)'

        self.assertEqual(
            pywikibot.Page(site, title1).title(without_brackets=True),
            'Test Page'
        )
        self.assertEqual(
            pywikibot.Page(site, title2).title(without_brackets=True),
            'Test Page (bracketed)'
        )

    def testSection(self) -> None:
        """Test section() method."""
        # use same pages as in previous test
        site = self.get_site()
        p1 = pywikibot.Page(site, 'Help:Test page#Testing')
        p2 = pywikibot.Page(site, 'File:Jean-Léon Gérôme 003.jpg')
        self.assertEqual(p1.section(), 'Testing')
        self.assertIsNone(p2.section())

    def testIsTalkPage(self) -> None:
        """Test isTalkPage() method."""
        site = self.get_site()
        p1 = pywikibot.Page(site, 'First page')
        p2 = pywikibot.Page(site, 'Talk:First page')
        p3 = pywikibot.Page(site, 'User:Second page')
        p4 = pywikibot.Page(site, 'User talk:Second page')
        self.assertFalse(p1.isTalkPage())
        self.assertTrue(p2.isTalkPage())
        self.assertFalse(p3.isTalkPage())
        self.assertTrue(p4.isTalkPage())

    def testIsCategory(self) -> None:
        """Test is_categorypage method."""
        site = self.get_site()
        p1 = pywikibot.Page(site, 'First page')
        p2 = pywikibot.Page(site, 'Category:Second page')
        p3 = pywikibot.Page(site, 'Category talk:Second page')
        self.assertEqual(p1.is_categorypage(), False)
        self.assertEqual(p2.is_categorypage(), True)
        self.assertEqual(p3.is_categorypage(), False)

    def testIsFile(self) -> None:
        """Test ``Page.is_filepage`` check."""
        site = self.get_site()
        p1 = pywikibot.Page(site, 'First page')
        p2 = pywikibot.Page(site, 'File:Second page')
        p3 = pywikibot.Page(site, 'Image talk:Second page')
        self.assertEqual(p1.is_filepage(), False)
        self.assertEqual(p2.is_filepage(), True)
        self.assertEqual(p3.is_filepage(), False)

    def testApiMethods(self) -> None:
        """Test various methods that rely on API."""
        mainpage = self.get_mainpage()
        # since there is no way to predict what data the wiki will return,
        # we only check that the returned objects are of correct type.
        self.assertIsInstance(mainpage.get(), str)
        self.assertIsInstance(mainpage.latest_revision_id, int)
        self.assertIsInstance(mainpage.exists(), bool)
        self.assertIsInstance(mainpage.isRedirectPage(), bool)
        self.assertIsInstance(mainpage.isDisambig(), bool)
        self.assertIsInstance(mainpage.has_permission(), bool)
        self.assertIsInstance(mainpage.botMayEdit(), bool)
        self.assertIsInstance(mainpage.permalink(), str)

    def test_talk_page(self) -> None:
        """Test various methods that rely on API: talk page."""
        mainpage = self.get_mainpage()
        maintalk = mainpage.toggleTalkPage()
        if not maintalk.exists():
            self.skipTest(f"No talk page for {self.get_site()}'s main page")
        self.assertIsInstance(maintalk.get(get_redirect=True), str)
        self.assertEqual(mainpage.toggleTalkPage(), maintalk)
        self.assertEqual(maintalk.toggleTalkPage(), mainpage)

    def test_bad_page(self) -> None:
        """Test various methods that rely on API: bad page."""
        badpage = self.get_missing_article()
        with self.assertRaisesRegex(NoPageError, NO_PAGE_RE):
            badpage.get()

    def testIsDisambig(self) -> None:
        """Test the integration with Extension:Disambiguator."""
        site = self.get_site()
        if not site.has_extension('Disambiguator'):
            self.skipTest('Disambiguator extension not loaded on test site')
        pg = pywikibot.Page(site, 'Random')
        pg._pageprops = {'disambiguation', ''}
        self.assertTrue(pg.isDisambig())
        pg._pageprops = set()
        self.assertFalse(pg.isDisambig())

    def testReferences(self) -> None:
        """Test references to a page."""
        mainpage = self.get_mainpage()
        # Ignore redirects for time considerations
        for p in mainpage.getReferences(follow_redirects=False, total=10):
            self.assertIsInstance(p, pywikibot.Page)

        for p in mainpage.backlinks(follow_redirects=False, total=10):
            self.assertIsInstance(p, pywikibot.Page)

        with skipping(ApiTimeoutError):
            for p in mainpage.embeddedin(total=10):
                self.assertIsInstance(p, pywikibot.Page)

    def testLinks(self) -> None:
        """Test the different types of links from a page."""
        mainpage = self.get_mainpage()
        for p in mainpage.linkedPages():
            self.assertIsInstance(p, pywikibot.Page)

        if mainpage.site.sitename == 'wikipedia:en':
            unittest_print('Skipping interwiki link test due to T356009')
        else:
            iw = set(mainpage.interwiki(expand=True))
            for link in iw:
                self.assertIsInstance(link, pywikibot.Link)
            for link in mainpage.interwiki(expand=False):
                self.assertIsInstance(link, pywikibot.Link)
                self.assertIn(link, iw)

        with suppress_warnings(WARN_SITE_CODE, category=UserWarning):
            for p in mainpage.langlinks():
                self.assertIsInstance(p, pywikibot.Link)

        for p in mainpage.imagelinks():
            self.assertIsInstance(p, pywikibot.FilePage)
        for p in mainpage.templates():
            self.assertIsInstance(p, pywikibot.Page)
        for t, params in mainpage.templatesWithParams():
            self.assertIsInstance(t, pywikibot.Page)
            self.assertIsInstance(params, list)
        for p in mainpage.categories():
            self.assertIsInstance(p, pywikibot.Category)
        for p in mainpage.extlinks():
            self.assertIsInstance(p, str)

    def testPickleAbility(self) -> None:
        """Test the ability to pickle the page."""
        mainpage = self.get_mainpage()
        mainpage_str = pickle.dumps(mainpage, protocol=config.pickle_protocol)
        mainpage_unpickled = pickle.loads(mainpage_str)
        self.assertEqual(mainpage, mainpage_unpickled)

    def test_redirect(self) -> None:
        """Test that the redirect option is set correctly."""
        site = self.get_site()
        for page in site.allpages(filterredir=True, total=1):
            break
        else:
            self.skipTest(f'No redirect pages on site {site!r}')
        # This page is already initialised
        self.assertHasAttr(page, '_isredir')
        # call api.update_page without prop=info
        del page._isredir
        page.isDisambig()
        self.assertTrue(page.isRedirectPage())

        page_copy = pywikibot.Page(site, page.title())
        self.assertNotHasAttr(page_copy, '_isredir')
        page_copy.isDisambig()
        self.assertTrue(page_copy.isRedirectPage())

    def test_depth(self) -> None:
        """Test page depth calculation."""
        site = self.get_site()
        page_d0 = pywikibot.Page(site, '/home/test/')
        if site.namespaces[0].subpages:
            self.assertEqual(page_d0.depth, 3)
        else:
            self.assertEqual(page_d0.depth, 0)

        page_user_d0 = pywikibot.Page(site, 'User:Sn1per')
        self.assertEqual(page_user_d0.depth, 0)

        page_d3 = pywikibot.Page(site, 'User:Sn1per/ProtectTest1/test/test')
        self.assertEqual(page_d3.depth, 3)

    def test_page_image(self) -> None:
        """Test ``Page.page_image`` function.

        Since we are not sure what the wiki will return, we mainly test
        types
        """
        site = self.get_site()
        mainpage = self.get_mainpage()
        image = pywikibot.FilePage(site, 'File:Jean-Léon Gérôme 003.jpg')

        if site.has_extension('PageImages'):
            mainpage_image = mainpage.page_image()
            if mainpage_image is not None:
                self.assertIsInstance(mainpage_image, pywikibot.FilePage)
            # for file pages, the API should return the file itself
            self.assertEqual(image.page_image(), image)
        else:
            with self.assertRaisesRegex(
                    UnknownExtensionError,
                    'Method "loadpageimage" is not implemented '
                    'without the extension PageImages'):
                mainpage.page_image()


class TestPageCategories(TestCase):

    """Categories tests class."""

    family = 'wikipedia'
    code = 'en'

    def testCategories(self) -> None:
        """Test BasePage.categories() with sort keys."""
        mainhelp = pywikibot.Page(self.site, 'Help:Contents')
        cat_help = pywikibot.Category(self.site, 'Category:Help')

        for with_sort_key in (False, True):
            with self.subTest(with_sort_key=with_sort_key):
                cats = list(mainhelp.categories(with_sort_key=with_sort_key))
                self.assertLength(cats, 4)
                self.assertIn(cat_help, cats)
                for p in cats:
                    self.assertIsInstance(p, pywikibot.Category)
                    if with_sort_key:
                        self.assertEqual(p.sortKey, 'Contents')
                    else:
                        self.assertIsNone(p.sortKey)


class TestPageChangeCategory(TestCase):

    """Test changing categories on a page."""

    sites = {
        'de': {'family': 'wikipedia', 'code': 'de'},
        'fr': {'family': 'wikipedia', 'code': 'fr'},
    }

    dry = True

    @mock.patch.dict('pywikibot.textlib._regex_cache', clear=True)
    def test_different_default_site(self) -> None:
        """Test category replacement uses the page's localized namespace."""
        site = self.get_site('de')
        namespaces = site._build_namespaces()
        namespaces[14].custom_name = 'Kategorie'
        site._namespaces = pywikibot.site.NamespacesDict(namespaces)
        page = pywikibot.Page(site, 'Test page')
        page._text = 'Text.\n\n[[Kategorie:Alt]]\n[[Kategorie:Bleibt]]'
        old_cat = pywikibot.Category(site, 'Alt')
        new_cat = pywikibot.Category(site, 'Neu')

        with mock.patch.object(pywikibot, 'Site',
                               return_value=self.get_site('fr')), \
                mock.patch.object(page, 'has_permission', return_value=True), \
                mock.patch.object(page, 'put') as put:
            self.assertTrue(page.change_category(old_cat, new_cat,
                                                 in_place=False))

        put.assert_called_once_with(
            'Text.\n\n[[Kategorie:Neu]]\n[[Kategorie:Bleibt]]',
            None, show_diff=False)


class TestPageCoordinates(TestCase):

    """Test Page Object using German Wikipedia."""

    family = 'wikipedia'
    code = 'de'
    cached = True

    def test_coordinates(self) -> None:
        """Test ``Page.coordinates`` method."""
        page = pywikibot.Page(self.site, 'Berlin')
        with self.subTest(primary_only=False):
            coords = page.coordinates()
            self.assertIsInstance(coords, list)
            for coord in coords:
                self.assertIsInstance(coord, pywikibot.Coordinate)
                self.assertIsInstance(coord.primary, bool)

        with self.subTest(primary_only=True):
            coord = page.coordinates(primary_only=True)
            self.assertIsInstance(coord, pywikibot.Coordinate)
            self.assertTrue(coord.primary)


class TestPageCoordinatesRepository(TestCase):

    """Test the data repository of Page coordinates."""

    family = 'wikipedia'
    code = 'de'
    dry = True

    def test_coordinates_repository(self) -> None:
        """Test that coordinates do not use the default site (T363303)."""
        page = pywikibot.Page(self.site, 'Wien')
        repo = self.site.data_repository()
        pagedict = {
            'pageid': 1,
            'coordinates': [
                {'lat': 48.208333, 'lon': 16.373056, 'globe': 'earth',
                 'primary': ''},
                {'lat': 48.2, 'lon': 16.3, 'globe': 'earth'},
            ],
        }

        def loadcoordinfo(page) -> None:
            api.update_page(page, pagedict, ['coordinates'])

        with mock.patch.object(self.site, 'loadcoordinfo', loadcoordinfo), \
                mock.patch.object(self.site, 'data_repository',
                                  return_value=repo), \
                mock.patch.object(pywikibot, 'Site',
                                  side_effect=AssertionError(
                                      'default site was used')):
            coords = page.coordinates()

        self.assertLength(coords, 2)
        for coord in coords:
            self.assertIs(coord.site, repo)
        self.assertEqual((coords[0].lat, coords[0].lon),
                         (48.208333, 16.373056))
        self.assertTrue(coords[0].primary)
        self.assertFalse(coords[1].primary)


class TestPageGetFileHistory(DefaultSiteTestCase):

    """Test the get_file_history method of the FilePage class."""

    dry = True

    def test_get_file_history_cache(self) -> None:
        """Test the cache mechanism of get_file_history."""
        with mock.patch.object(self.site, 'loadimageinfo', autospec=True):
            page = pywikibot.FilePage(self.site, 'File:Foo.jpg')
            _file_revisions = page.get_file_history()
            # On the first call the history is loaded via API
            self.assertEqual(_file_revisions, {})
            # Fill the cache
            _file_revisions['foo'] = 'bar'
            # On the second call page._file_revisions is returned
            self.assertEqual(page.get_file_history(), {'foo': 'bar'})
            self.site.loadimageinfo.assert_called_once_with(page, history=True)


class TestPageRepr(DefaultSiteTestCase):

    """Test for Page's repr implementation."""

    dry = True

    @classmethod
    def setUpClass(cls) -> None:
        """Initialize page instance."""
        super().setUpClass()
        cls._old_encoding = config.console_encoding
        config.console_encoding = 'utf8'
        cls.page = pywikibot.Page(cls.site, 'Ō')

    @classmethod
    def tearDownClass(cls) -> None:
        """Restore the original console encoding."""
        config.console_encoding = cls._old_encoding
        super().tearDownClass()

    def test_type(self) -> None:
        """Test the return type of repr(Page(<page>)) is str."""
        mainpage = self.get_mainpage()
        self.assertIsInstance(repr(mainpage), str)
        self.assertIsInstance(repr(self.page), str)

    def test_value(self) -> None:
        """Test to capture actual Python result."""
        self.assertEqual(repr(self.page), "Page('Ō')")
        self.assertEqual(f'{self.page!r}', "Page('Ō')")


class TestSetRedirectTarget(DefaultSiteTestCase):

    """Test Page.set_redirect_target without network access."""

    dry = True

    def setUp(self) -> None:
        """Add a localized Module namespace to the dry site."""
        super().setUp()
        self._namespaces = self.site.namespaces
        namespaces = dict(self._namespaces)
        namespaces[828] = pywikibot.site.Namespace(
            828,
            custom_name='Modulo',
            canonical_name='Module',
            defaultcontentmodel='Scribunto',
            case='first-letter',
        )
        self.site._namespaces = pywikibot.site.NamespacesDict(namespaces)

    def tearDown(self) -> None:
        """Restore the dry site's namespaces."""
        self.site._namespaces = self._namespaces
        super().tearDown()

    def _redirect(self, title: str, text: str,
                  content_model: str) -> pywikibot.Page:
        """Create a cached redirect page."""
        page = pywikibot.Page(self.site, title)
        page._pageid = 1
        page._isredir = True
        page._contentmodel = content_model
        page._text = text
        page._bot_may_edit = True
        return page

    def test_scribunto_redirect(self) -> None:
        """Test setting a localized Scribunto redirect target."""
        page = self._redirect(
            'Modulo:SoundTable',
            'return require [[Modulo:Sound table]]',
            'Scribunto',
        )
        target = pywikibot.Page(
            self.site, 'Modulo:TabellaSuoni#section')

        page.set_redirect_target(target, keep_section=True, save=False)

        self.assertEqual(
            page.text, 'return require [[Modulo:TabellaSuoni]]')

    def test_module_wikitext_redirect(self) -> None:
        """Test that Module documentation keeps wikitext syntax."""
        page = self._redirect(
            'Modulo:SoundTable/doc',
            '#REDIRECT [[Modulo:Sound table/doc]]',
            'wikitext',
        )
        target = pywikibot.Page(self.site, 'Modulo:TabellaSuoni/doc')

        page.set_redirect_target(target, save=False)

        self.assertEqual(
            page.text,
            f'#{self.site.redirect()} [[Modulo:TabellaSuoni/doc]]',
        )


class TestPageBotMayEdit(TestCase):

    """Test Page.botMayEdit() method."""

    family = 'wikipedia'
    code = 'test'
    cached = True
    login = True

    def setUp(self) -> None:
        """Set up test."""
        super().setUp()
        self.page = pywikibot.Page(self.site,
                                   'not_existent_page_for_pywikibot_tests')
        if self.page.exists():
            self.skipTest(f'Page {self.page.title()} exists! Change page name'
                          ' in tests/page_tests.py')

    def tearDown(self) -> None:
        """Cleanup cache."""
        if hasattr(self.page, '_bot_may_edit'):
            del self.page._bot_may_edit
        super().tearDown()

    def _run_test(self, template, user, expected_result) -> None:
        """Run a single template test."""
        del self.page.text
        self.page._text = template % {'user': user}
        with self.subTest(template=template, user=user):
            self.assertEqual(self.page.botMayEdit(), expected_result)
        if hasattr(self.page, '_bot_may_edit'):
            del self.page._bot_may_edit

    @mock.patch.object(config, 'ignore_bot_templates', False)
    def test_bot_may_edit_nobots_ok(self) -> None:
        """Test with {{nobots}} that bot is allowed to edit."""
        templates = (
            # Ban all compliant bots not in the list, syntax for de wp.
            '{{nobots|HagermanBot,Werdnabot}}',
            # Ignore second parameter
            '{{nobots|MyBot|%(user)s}}',
        )

        self.page._templates = [pywikibot.Page(self.site, 'Template:Nobots')]
        user = self.site.user()
        for template in templates:
            self._run_test(template, user, True)

    @mock.patch.object(config, 'ignore_bot_templates', False)
    def test_bot_may_edit_nobots_nok(self) -> None:
        """Test with {{nobots}} that bot is not allowed to edit."""
        templates = (
            # Ban all compliant bots (shortcut)
            '{{nobots}}',
            # Ban all compliant bots not in the list, syntax for de wp
            '{{nobots|%(user)s, HagermanBot,Werdnabot}}',
            # Ban all bots, syntax for de wp
            '{{nobots|all}}',
            # Decline wrong nobots parameter
            '{{nobots|allow=%(user)s}}',
            '{{nobots|deny=%(user)s}}',
            '{{nobots|decline=%(user)s}}',
            # Decline empty keyword parameter with nobots
            '{{nobots|with_empty_parameter=}}',
            # Ignore second parameter
            '{{nobots|%(user)s|MyBot}}',
        )

        self.page._templates = [pywikibot.Page(self.site, 'Template:Nobots')]
        user = self.site.user()
        for template in templates:
            self._run_test(template, user, False)

    @mock.patch.object(config, 'ignore_bot_templates', False)
    def test_bot_may_edit_bots_ok(self) -> None:
        """Test with {{bots}} that bot is allowed to edit."""
        templates = (
            '{{bots}}',  # Allow all bots (shortcut)
            # Ban all compliant bots in the list
            '{{bots|deny=HagermanBot,Werdnabot}}',
            # Ban all compliant bots not in the list
            '{{bots|allow=%(user)s, HagermanBot}}',
            # Allow all bots
            '{{bots|allow=all}}',
            '{{bots|deny=none}}',
            # Ignore missing named parameter
            '{{bots|%(user)s}}',  # Ignore missing named parameter
            # Ignore unknown keyword parameter with bots
            '{{bots|with=unknown_parameter}}',
            # Ignore unknown empty parameter keyword with bots
            '{{bots|with_empty_parameter=}}',
        )

        self.page._templates = [pywikibot.Page(self.site, 'Template:Bots')]
        user = self.site.user()
        for template in templates:
            self._run_test(template, user, True)

        # Ignore empty keyword parameter with bots
        for param in ('allow', 'deny', 'empty_parameter'):
            del self.page.text
            self.page._text = '{{bots|%s=}}' % param
            with self.subTest(template=self.page.text, user=user, param=param):
                self.assertTrue(self.page.botMayEdit())
            if hasattr(self.page, '_bot_may_edit'):
                del self.page._bot_may_edit

    @mock.patch.object(config, 'ignore_bot_templates', False)
    def test_bot_may_edit_bots_nok(self) -> None:
        """Test with {{bots}} that bot is not allowed to edit."""
        templates = (
            # Ban all compliant bots not in the list
            '{{bots|allow=HagermanBot,Werdnabot}}',
            # Ban all compliant bots in the list
            '{{bots|deny=%(user)s, HagermanBot}}',
            # Ban all compliant bots
            '{{bots|allow=none}}',
            '{{bots|deny=all}}',
        )
        self.page._templates = [pywikibot.Page(self.site, 'Template:Bots')]
        user = self.site.user()
        for template in templates:
            self._run_test(template, user, False)

    @mock.patch.object(config, 'ignore_bot_templates', False)
    def test_bot_may_edit_inuse(self) -> None:
        """Test with {{in use}} that bot is allowed to edit."""
        self.page._templates = [pywikibot.Page(self.site, 'Template:In use')]

        # Ban all users including bots.
        self.page._text = '{{in use}}'
        self.assertFalse(self.page.botMayEdit())

    def test_bot_may_edit_missing_page(self) -> None:
        """Test botMayEdit for not existent page."""
        self.assertTrue(self.page.botMayEdit())
        self.page.text = '{{nobots}}'
        self.assertTrue(self.page.botMayEdit())

    def test_bot_may_edit_page_nobots(self) -> None:
        """Test botMayEdit for existing page with nobots template."""
        page = pywikibot.Page(self.site, 'Pywikibot nobots test')
        self.assertFalse(page.botMayEdit())
        page.text = ''
        self.assertFalse(page.botMayEdit())

    def test_bot_may_edit_page_set_text(self) -> None:
        """Test botMayEdit for existing page when assigning text first."""
        contents = (
            'Does page may be changed if content is not read first?',
            'Does page may be changed if {{bots}} template is found?',
            'Does page may be changed if {{nobots}} template is found?'
        )
        # test the page with assigning text first
        for content in contents:
            with self.subTest(content=content):
                page = pywikibot.Page(self.site, 'Pywikibot nobots test')
                page.text = content
                self.assertFalse(page.botMayEdit())

    def test_real_page(self) -> None:
        """Test botMayEdit for real example due to T377651."""
        site = pywikibot.Site('wikipedia:en')
        page = pywikibot.Page(site, 'Talk:Alan Turing')
        self.assertTrue(page.botMayEdit())


class TestPageHistory(DefaultSiteTestCase):

    """Test history related functionality."""

    cached = True

    def test_revisions(self) -> None:
        """Test Page.revisions()."""
        mp = self.get_mainpage()
        revs = mp.revisions()
        revs = iter(revs)  # implicit assertion
        revs = list(revs)
        self.assertGreater(len(revs), 1)

    def test_contributors(self) -> None:
        """Test Page.contributors()."""
        mp = self.get_mainpage()
        cnt = mp.contributors()
        self.assertIsInstance(cnt, dict)
        self.assertGreater(len(cnt), 1)

    def test_revision_count(self) -> None:
        """Test Page.edit_count()."""
        mp = self.get_mainpage()
        rev_count = len(list(mp.revisions()))
        self.assertEqual(rev_count, mp.revision_count())
        cnt = mp.contributors()
        self.assertEqual(rev_count, sum(cnt.values()))

        user, count = cnt.most_common(1)[0]
        self.assertEqual(mp.revision_count([user]), count)
        self.assertEqual(mp.revision_count(user), count)
        self.assertEqual(mp.revision_count(pywikibot.User(self.site, user)),
                         count)

        top_two = cnt.most_common(2)
        self.assertIsInstance(top_two, list)
        self.assertLength(top_two, 2)
        self.assertIsInstance(top_two[0], tuple)
        self.assertIsInstance(top_two[0][0], str)
        self.assertIsInstance(top_two[0][1], int)
        top_two_usernames = {top_two[0][0], top_two[1][0]}
        self.assertLength(top_two_usernames, 2)
        top_two_counts = ([top_two[0][1], top_two[1][1]])
        top_two_edit_count = mp.revision_count(top_two_usernames)
        self.assertIsInstance(top_two_edit_count, int)
        self.assertEqual(top_two_edit_count, sum(top_two_counts))

    def test_revisions_time_interval_false(self) -> None:
        """Test Page.revisions() with reverse=False."""
        mp = self.get_mainpage()

        latest_rev = mp.latest_revision
        oldest_rev = mp.oldest_revision
        oldest_ts = oldest_rev.timestamp

        [rev] = list(mp.revisions(total=1))
        self.assertEqual(rev.revid, latest_rev.revid)

        ts = oldest_ts + timedelta(seconds=1)
        [rev] = list(mp.revisions(total=1, starttime=ts.isoformat()))
        self.assertEqual(rev.revid, oldest_rev.revid)

    def test_revisions_time_interval_true(self) -> None:
        """Test Page.revisions() with reverse=True."""
        mp = self.get_mainpage()

        latest_rev = mp.latest_revision
        latest_ts = latest_rev.timestamp
        oldest_rev = mp.oldest_revision

        [rev] = list(mp.revisions(total=1, reverse=True))
        self.assertEqual(rev.revid, oldest_rev.revid)

        ts = latest_ts - timedelta(seconds=1)
        [rev] = list(mp.revisions(total=1,
                                  starttime=ts.isoformat(),
                                  reverse=True))
        self.assertEqual(rev.revid, latest_rev.revid)


class TestPageRedirects(TestCase):

    """Test redirects.

    This is using the pages 'User:Legoktm/R1', 'User:Legoktm/R2' and
    'User:Legoktm/R3' on the English Wikipedia. 'R1' is redirecting to
    'R2', 'R2' is a normal page and 'R3' does not exist.
    """

    sites = {
        'en': {
            'family': 'wikipedia',
            'code': 'en',
        },
        'test': {
            'family': 'wikipedia',
            'code': 'test',
        },
    }

    cached = True

    def testIsRedirect(self) -> None:
        """Test ``Page.isRedirectPage()`` and ``Page.getRedirectTarget``."""
        site = self.get_site('en')
        p1 = pywikibot.Page(site, 'User:Legoktm/R1')
        p2 = pywikibot.Page(site, 'User:Legoktm/R2')
        self.assertTrue(p1.isRedirectPage())
        p3 = p1.getRedirectTarget()
        self.assertEqual(p3, p2)
        self.assertIsInstance(p3, pywikibot.User)

    def testIsStaticRedirect(self) -> None:
        """Test ``Page.isStaticRedirect()``."""
        site = self.get_site('test')
        page = pywikibot.Page(site, 'Static Redirect')
        self.assertTrue(page.isRedirectPage())
        self.assertTrue(page.isStaticRedirect())
        self.assertIn('staticredirect', page.properties())
        self.assertIn('__STATICREDIRECT__', page.text)

    def testPageGet(self) -> None:
        """Test ``Page.get()`` on different types of pages."""
        fail_msg = '{page!r}.get() raised {error!r} unexpectedly!'
        unexpected_exceptions = IsRedirectPageError, NoPageError, SectionError
        site = self.get_site('en')
        p1 = pywikibot.Page(site, 'User:Legoktm/R2')
        p2 = pywikibot.Page(site, 'User:Legoktm/R1')
        p3 = pywikibot.Page(site, 'User:Legoktm/R3')

        text = ('This page is used in the [[mw:Manual:Pywikipediabot]] '
                'testing suite.')
        self.assertEqual(p1.get(), text)
        with self.assertRaisesRegex(IsRedirectPageError,
                                    rf'{re.escape(str(p2))} is a redirect '
                                    rf'page\.'):
            p2.get()

        try:
            p2.get(get_redirect=True)
        except unexpected_exceptions as e:  # pragma: no cover
            self.fail(fail_msg.format(page=p2, error=e))

        with self.assertRaisesRegex(NoPageError, NO_PAGE_RE):
            p3.get()

        page = pywikibot.Page(site, 'User:Legoktm/R2#Section')
        self.assertEqual(page.get(), text)

        site = pywikibot.Site('mediawiki')
        page = pywikibot.Page(site, 'Manual:Pywikibot/2.0 #See_also')
        try:
            page.get()
        except unexpected_exceptions as e:  # pragma: no cover
            self.fail(fail_msg.format(page=page, error=e))

    def test_set_redirect_target(self) -> None:
        """Test set_redirect_target method."""
        # R1 redirects to R2 and R3 doesn't exist.
        site = self.get_site('en')
        p1 = pywikibot.Page(site, 'User:Legoktm/R2')
        p2 = pywikibot.Page(site, 'User:Legoktm/R1')
        p3 = pywikibot.Page(site, 'User:Legoktm/R3')

        text = p2.get(get_redirect=True)
        with self.assertRaisesRegex(IsNotRedirectPageError,
                                    rf'{re.escape(str(p1))} is not a redirect '
                                    rf'page\.'):
            p1.set_redirect_target(p2)
        with self.assertRaisesRegex(NoPageError, NO_PAGE_RE):
            p3.set_redirect_target(p2)
        p2.set_redirect_target(p1, save=False)
        self.assertEqual(text, p2.get(get_redirect=True))


class TestActionSummaryParameters(DeprecationTestCase):

    """Test action summary parameters in Page methods."""

    net = False

    def test_signatures(self) -> None:
        """Public signatures expose the new name and deprecated alias."""
        methods = (
            pywikibot.page.BasePage.move,
            pywikibot.page.BasePage.delete,
            pywikibot.page.BasePage.undelete,
            pywikibot.page.BasePage.protect,
        )
        for method in methods:
            with self.subTest(method=method.__name__):
                parameters = inspect.signature(method).parameters
                self.assertIn('summary', parameters)
                self.assertIn('reason', parameters)

    def test_reason_alias(self) -> None:
        """The reason alias forwards its value to the summary position."""
        page = mock.MagicMock()
        result = pywikibot.page.BasePage.move(
            page, 'New title', reason='Legacy summary')

        self.assertEqual(result, page.site.movepage.return_value)
        page.site.movepage.assert_called_once_with(
            page,
            'New title',
            summary='Legacy summary',
            movetalk=True,
            noredirect=False,
            movesubpages=True,
        )
        self.assertOneDeprecationParts(
            'reason argument of pywikibot.page._basepage.BasePage.move',
            'summary',
        )


class TestRefreshParameters(DeprecationTestCase):

    """Test cache refresh parameters in Page methods."""

    net = False

    def test_signatures(self) -> None:
        """Public signatures expose the new name and deprecated alias."""
        methods = (
            pywikibot.page.BasePage.get,
            pywikibot.page.BasePage.get_revision,
            pywikibot.page.BasePage.get_parsed_page,
            pywikibot.page.BasePage.properties,
            pywikibot.page.BasePage.defaultsort,
            pywikibot.page.BasePage.expand_text,
            pywikibot.page.BasePage.isStaticRedirect,
        )
        for method in methods:
            with self.subTest(method=method.__name__):
                parameters = inspect.signature(method).parameters
                self.assertIn('refresh', parameters)
                self.assertIn('force', parameters)

    def test_refresh(self) -> None:
        """The public refresh is forwarded without a deprecation."""
        page = mock.MagicMock()
        pywikibot.page.BasePage.defaultsort(page, refresh=True)

        page.properties.assert_called_once_with(refresh=True)
        self.assertNoDeprecation()

    def test_force_alias(self) -> None:
        """The deprecated force alias maps to the new public parameter."""
        page = mock.MagicMock()
        pywikibot.page.BasePage.defaultsort(page, force=True)

        page.properties.assert_called_once_with(refresh=True)
        self.assertOneDeprecationParts(
            'force argument of pywikibot.page._basepage.BasePage.defaultsort',
            'refresh',
        )


class TestPageUserAction(DefaultSiteTestCase):

    """Test page user actions."""

    login = True

    def test_purge(self) -> None:
        """Test purging the mainpage."""
        mainpage = self.get_mainpage()
        result = mainpage.purge()
        self.assertIsInstance(result, bool)
        self.assertEqual(result,
                         mainpage.purge(forcelinkupdate=None))

    def test_watch(self) -> None:
        """Test Page.watch, with and without unwatch enabled."""
        if not self.site.has_right('editmywatchlist'):
            self.skipTest(
                f'user {self.site.user()} cannot edit its watch list')

        # Note: this test uses the userpage, so that it is unwatched and
        # therefore is not listed by script_tests test_watchlist_simulate.

        userpage = self.get_userpage()
        # watched_pages parameters
        wp_params = {'force': True, 'with_talkpage': False}
        rv = userpage.watch()

        self.assertEqual(userpage.exists(), rv)
        if rv:
            self.assertIn(userpage, userpage.site.watched_pages(**wp_params))

        with self.assertWarnsRegex(UserWarning,
                                   r"expiry parameter \('.+'\) is ignored"):
            rv = userpage.watch(unwatch=True, expiry='indefinite')

        self.assertTrue(rv)
        rv = userpage.watch(expiry='5 seconds')
        self.assertTrue(rv)
        self.assertIn(userpage, userpage.site.watched_pages(**wp_params))
        # Retry check for unwatch to propagate for up to 30 seconds
        for _ in range(6):
            time.sleep(5)  # Wait for the expiry to pass
            if userpage not in userpage.site.watched_pages(**wp_params):
                break
        else:
            self.fail('unwatch failed')


class TestPageDelete(TestCase):

    """Test page delete / undelete actions."""

    family = 'wikipedia'
    code = 'test'
    write = True
    rights = 'delete'

    def test_delete(self) -> None:
        """Test the site.delete and site.undelete method."""
        site = self.get_site()
        p = pywikibot.Page(site, 'User:Unicodesnowman/DeleteTest')
        # Ensure the page exists
        p.text = 'pywikibot unit test page'
        p.save('Pywikibot unit test')

        # Test deletion
        res = p.delete(summary='Pywikibot unit test', prompt=False, mark=False)
        self.assertEqual(p.pageid, 0)
        self.assertEqual(res, 1)
        with self.assertRaisesRegex(NoPageError, NO_PAGE_RE):
            p.get(refresh=True)

        # Test undeleting last two revisions
        del_revs = list(p.loadDeletedRevisions())
        revid = p.getDeletedRevision(del_revs[-1])['revid']
        p.markDeletedRevision(del_revs[-1])
        p.markDeletedRevision(del_revs[-2])
        with self.assertRaisesRegex(ValueError, 'is not a deleted revision'):
            p.markDeletedRevision(123)
        p.undelete(summary='Pywikibot unit test')
        revs = list(p.revisions())
        self.assertLength(revs, 2)
        self.assertEqual(revs[1].revid, revid)


class TestApplicablePageProtections(TestCase):

    """Test applicable restriction types."""

    family = 'wikipedia'
    code = 'test'

    def test_applicable_protections(self) -> None:
        """Test Page.applicable_protections."""
        site = self.get_site()
        p1 = pywikibot.Page(site, 'User:Unicodesnowman/NonexistentPage')
        p2 = pywikibot.Page(site, 'User:Unicodesnowman/ProtectTest')
        p3 = pywikibot.Page(site, 'File:Wiki.png')

        pp1 = p1.applicable_protections()
        pp2 = p2.applicable_protections()
        pp3 = p3.applicable_protections()

        self.assertEqual(pp1, {'create'})
        self.assertIn('edit', pp2)
        self.assertNotIn('create', pp2)
        self.assertNotIn('upload', pp2)
        self.assertIn('upload', pp3)


class TestPageProtect(TestCase):

    """Test page protect / unprotect actions."""

    family = 'wikipedia'
    code = 'test'

    write = True
    rights = 'protect'

    def test_protect(self) -> None:
        """Test Page.protect."""
        site = self.get_site()
        p1 = pywikibot.Page(site, 'User:Unicodesnowman/ProtectTest')

        p1.protect(protections={'edit': 'sysop', 'move': 'autoconfirmed'},
                   summary='Pywikibot unit test')
        self.assertEqual(p1.protection(),
                         {'edit': ('sysop', 'infinite'),
                          'move': ('autoconfirmed', 'infinite')})

        p1.protect(protections={'edit': '', 'move': ''},
                   summary='Pywikibot unit test')
        self.assertEqual(p1.protection(), {})

    def test_protect_with_empty_parameters(self) -> None:
        """Test Page.protect."""
        site = self.get_site()
        p1 = pywikibot.Page(site, 'User:Unicodesnowman/ProtectTest')

        p1.protect(protections={'edit': 'sysop', 'move': 'autoconfirmed'},
                   summary='Pywikibot unit test')
        self.assertEqual(p1.protection(),
                         {'edit': ('sysop', 'infinite'),
                          'move': ('autoconfirmed', 'infinite')})

        p1.protect(summary='Pywikibot unit test')
        self.assertEqual(p1.protection(), {})

    def test_protect_alt(self) -> None:
        """Test of Page.protect that works around T78522."""
        site = self.get_site()
        p1 = pywikibot.Page(site, 'User:Unicodesnowman/ProtectTest')

        p1.protect(protections={'edit': 'sysop', 'move': 'autoconfirmed'},
                   summary='Pywikibot unit test')
        self.assertEqual(p1.protection(),
                         {'edit': ('sysop', 'infinite'),
                          'move': ('autoconfirmed', 'infinite')})
        # workaround
        p1 = pywikibot.Page(site, 'User:Unicodesnowman/ProtectTest')
        p1.protect(protections={'edit': '', 'move': ''},
                   summary='Pywikibot unit test')
        self.assertEqual(p1.protection(), {})


class HtmlEntity(TestCase):

    """Test that HTML entities are correctly decoded."""

    net = False

    def test_no_entities(self) -> None:
        """Test that text is left unchanged."""
        self.assertEqual(pywikibot.page.html2unicode('foobar'), 'foobar')
        self.assertEqual(pywikibot.page.html2unicode(' '), ' ')

    def test_valid_entities(self) -> None:
        """Test valid entities."""
        self.assertEqual(pywikibot.page.html2unicode('A&amp;O'), 'A&O')
        self.assertEqual(pywikibot.page.html2unicode('&#x70;&#x79;'), 'py')
        self.assertEqual(pywikibot.page.html2unicode('&#x10000;'),
                         '\U00010000')
        self.assertEqual(pywikibot.page.html2unicode('&#x70;&amp;&#x79;'),
                         'p&y')
        self.assertEqual(pywikibot.page.html2unicode('&#128;'), '€')

    def test_ignore_entities(self) -> None:
        """Test ignore entities."""
        self.assertEqual(pywikibot.page.html2unicode('A&amp;O', [38]),
                         'A&amp;O')
        self.assertEqual(pywikibot.page.html2unicode('A&#38;O', [38]),
                         'A&#38;O')
        self.assertEqual(pywikibot.page.html2unicode('A&#x26;O', [38]),
                         'A&#x26;O')
        self.assertEqual(pywikibot.page.html2unicode('A&amp;O', [37]), 'A&O')
        self.assertEqual(pywikibot.page.html2unicode('&#128;', [128]),
                         '&#128;')
        self.assertEqual(pywikibot.page.html2unicode('&#128;', [8364]),
                         '&#128;')
        self.assertEqual(pywikibot.page.html2unicode('&#129;&#141;&#157'),
                         '&#129;&#141;&#157')

    def test_recursive_entities(self) -> None:
        """Test recursive entities."""
        self.assertEqual(pywikibot.page.html2unicode('A&amp;amp;O'), 'A&amp;O')

    def test_invalid_entities(self) -> None:
        """Test texts with invalid entities."""
        self.assertEqual(pywikibot.page.html2unicode('A&invalidname;O'),
                         'A&invalidname;O')
        self.assertEqual(pywikibot.page.html2unicode('A&#7f;O'), 'A&#7f;O')
        self.assertEqual(pywikibot.page.html2unicode('&#7f'), '&#7f')
        self.assertEqual(pywikibot.page.html2unicode('&#x70&#x79;'), '&#x70y')


class TestPermalink(TestCase):

    """Test that permalink links are correct."""

    family = 'wikipedia'
    code = 'test'

    def test_permalink(self) -> None:
        """Test permalink function."""
        site = self.get_site()
        p1 = pywikibot.Page(site, 'User:Framawiki/pwb_tests/permalink')
        self.assertEqual(p1.permalink(),
                         '//test.wikipedia.org/w/index.php?title=User%3A'
                         'Framawiki%2Fpwb_tests%2Fpermalink&oldid=340685')
        self.assertEqual(p1.permalink(oldid='340684'),
                         '//test.wikipedia.org/w/index.php?title=User%3A'
                         'Framawiki%2Fpwb_tests%2Fpermalink&oldid=340684')
        self.assertEqual(p1.permalink(percent_encoded=False),
                         '//test.wikipedia.org/w/index.php?title=User:'
                         'Framawiki/pwb_tests/permalink&oldid=340685')
        self.assertEqual(p1.permalink(with_protocol=True),
                         'https://test.wikipedia.org/w/index.php?title=User%3A'
                         'Framawiki%2Fpwb_tests%2Fpermalink&oldid=340685')


class TestShortLink(TestCase):

    """Test that short link management is correct."""

    login = True

    family = 'wikipedia'
    code = 'test'

    def test_create_short_link(self) -> None:
        """Test create_short_link function."""
        # Make sure test user is logged in on meta:meta (T244062)
        meta = pywikibot.Site('meta')
        if not meta.logged_in():
            meta.login()
        if not meta.user():
            self.skipTest(
                f'{type(self).__name__}: Not able to login to {meta}')

        site = self.get_site()
        p1 = pywikibot.Page(site, 'User:Framawiki/pwb_tests/shortlink')

        with (
            self.subTest(parameters='defaulted'),
            skipping(APIError, code='urlshortener-ratelimit')
        ):
            self.assertEqual(p1.create_short_link(), 'https://w.wiki/3Cy')
        with (
            self.subTest(with_protocol=True),
            skipping(APIError, code='urlshortener-ratelimit')
        ):
            self.assertEqual(p1.create_short_link(with_protocol=True),
                             'https://w.wiki/3Cy')
        with (
            self.subTest(permalink=True),
            skipping(APIError, code='urlshortener-ratelimit')
        ):
            self.assertEqual(p1.create_short_link(permalink=True,
                                                  with_protocol=False),
                             'w.wiki/3Cz')


if __name__ == '__main__':
    with suppress(SystemExit):
        unittest.main()
