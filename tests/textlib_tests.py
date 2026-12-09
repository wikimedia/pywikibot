#!/usr/bin/env python3
#
# (C) Pywikibot team, 2011-2026
#
# Distributed under the terms of the MIT license.
#
"""Test textlib module."""
from __future__ import annotations

import functools
import re
import unittest
from contextlib import nullcontext, suppress
from pathlib import Path
from unittest import mock

import pywikibot
from pywikibot import textlib
from pywikibot.exceptions import UnknownSiteError
from pywikibot.site._interwikimap import _IWEntry
from pywikibot.textlib import MultiTemplateMatchBuilder, extract_sections
from pywikibot.tools import has_module
from tests.aspects import (
    DefaultSiteTestCase,
    SiteAttributeTestCase,
    TestCase,
    require_modules,
)


class TestSectionFunctions(TestCase):

    """Test wikitext section handling function."""

    net = False

    @classmethod
    def setUpClass(cls) -> None:
        """Read test content."""
        dirname = Path(__file__).parent / 'pages'
        file = dirname / 'enwiki_help_editing.page'
        cls.content = file.read_text(encoding='utf-8')

    def setUp(self) -> None:
        """Set up tests."""
        self.catresult1 = '[[Category:Cat1]]\n[[Category:Cat2]]\n'
        super().setUp()

    def assertContains(self, sn, msg=None) -> None:
        """Test that file content contains sn."""
        self.assertTrue(textlib.does_text_contain_section(self.content, sn),
                        msg)

    def assertNotContains(self, sn, msg=None) -> None:
        """Test that file content does not contain sn."""
        self.assertFalse(textlib.does_text_contain_section(self.content, sn),
                         msg)

    def testCurrentBehaviour(self) -> None:
        """Test that 'Editing' is found."""
        self.assertContains('Editing')

    def testSpacesInSection(self) -> None:
        """Test with spaces in section."""
        self.assertContains('Minor_edits')
        self.assertNotContains('#Minor edits',
                               "Incorrect, '#Minor edits' does not work")
        self.assertNotContains('Minor Edits',
                               'section hashes are case-sensitive')
        self.assertNotContains('Minor_Edits',
                               'section hashes are case-sensitive')

    def test_encoded_chars_in_section(self) -> None:
        """Test encoded chars in section."""
        self.assertContains('Talk_.28discussion.29_pages',
                            'As used in the TOC')
        self.assertContains('.5B.5BWiki_markup.5D.5D')
        self.assertTrue(textlib.does_text_contain_section(
            '== آزمون ==', '.D8.A2.D8.B2.D9.85.D9.88.D9.86'))
        self.assertTrue(textlib.does_text_contain_section(
            '== Literal .28 title ==', 'Literal_.28_title'))
        self.assertTrue(textlib.does_text_contain_section(
            '== Version .28 (notes) ==', 'Version_.28_.28notes.29'))
        self.assertTrue(textlib.does_text_contain_section(
            '== Invalid .FF title ==', 'Invalid_.FF_title'))
        self.assertFalse(textlib.does_text_contain_section(
            '== .27Version (notes) ==', 'Version_.28notes.29'))
        self.assertFalse(textlib.does_text_contain_section(
            '== .5B.5B:Help (notes) ==', '.5B.5BHelp_.28notes.29'))
        self.assertTrue(textlib.does_text_contain_section(
            '===Version (notes)====', 'Version_.28notes.29.3D'))
        self.assertNotContains('Talk_%28discussion%29_pages')

    def test_underline_characters_in_section(self) -> None:
        """Test with underline chars in section."""
        self.assertContains('Talk_(discussion)_pages',
                            'Understood by mediawiki')

    def test_spaces_outside_section(self) -> None:
        """Test with spaces around section."""
        self.assertContains('Naming and_moving')
        self.assertContains(' Naming and_moving ')
        self.assertContains(' Naming and_moving_')

    def test_link_in_section(self) -> None:
        """Test with link inside section."""
        # section is ==[[Wiki markup]]==
        self.assertContains('[[Wiki markup]]', 'Link as section header')
        self.assertContains('[[:Wiki markup]]',
                            'section header link with preleading colon')
        self.assertNotContains('Wiki markup', 'section header must be a link')
        # section is ===[[:Help]]ful tips===
        self.assertContains('[[Help]]ful tips', 'Containing link')
        self.assertContains('[[:Help]]ful tips',
                            'Containing link with preleading colon')
        self.assertNotContains('Helpful tips',
                               'section header must contain a link')

    def test_disabled_parts_in_section(self) -> None:
        """Test that disabled parts like comments and nowiki are ignored."""
        self.assertFalse(textlib.does_text_contain_section(
            '<!-- == Hidden == -->', 'Hidden'))
        self.assertFalse(textlib.does_text_contain_section(
            '<nowiki>== Code Example ==</nowiki>', 'Code Example'))
        self.assertFalse(textlib.does_text_contain_section(
            '<pre>== Pre Example ==</pre>', 'Pre Example'))
        self.assertTrue(textlib.does_text_contain_section(
            '== Section <!-- comment --> ==', 'Section'))

    def test_midline_and_inline_section(self) -> None:
        """Test that mid-line text and inline text are not matched."""
        self.assertFalse(textlib.does_text_contain_section(
            'Some text on the same line == Section ==', 'Section'))
        self.assertFalse(textlib.does_text_contain_section(
            'Formula a=1 and b=Target=c in text', 'Target'))
        self.assertFalse(textlib.does_text_contain_section(
            '=== Foo = Bar ===', 'Foo'))
        self.assertTrue(textlib.does_text_contain_section(
            '=== Foo = Bar ===', 'Foo = Bar'))


class TestFormatInterwiki(TestCase):

    """Test format functions."""

    family = 'wikipedia'
    code = 'en'

    cached = True

    def test_interwiki_format_Page(self) -> None:
        """Test formatting interwiki links using Page instances."""
        interwikis = {
            'de': pywikibot.Page(pywikibot.Link('de:German', self.site)),
            'fr': pywikibot.Page(pywikibot.Link('fr:French', self.site))
        }
        self.assertEqual('[[de:German]]\n[[fr:French]]\n',
                         textlib.interwikiFormat(interwikis, self.site))

    def test_interwiki_format_Link(self) -> None:
        """Test formatting interwiki links using Page instances."""
        interwikis = {
            'de': pywikibot.Link('de:German', self.site),
            'fr': pywikibot.Link('fr:French', self.site),
        }
        self.assertEqual('[[de:German]]\n[[fr:French]]\n',
                         textlib.interwikiFormat(interwikis, self.site))


class TestFormatCategory(DefaultSiteTestCase):

    """Test category formatting."""

    dry = True

    catresult = '[[Category:Cat1]]\n[[Category:Cat2]]\n'

    def test_category_format_raw(self) -> None:
        """Test formatting categories as strings formatted as links."""
        self.assertEqual(self.catresult,
                         textlib.categoryFormat(['[[Category:Cat1]]',
                                                 '[[Category:Cat2]]'],
                                                self.site))

    def test_category_format_bare(self) -> None:
        """Test formatting categories as strings."""
        self.assertEqual(self.catresult,
                         textlib.categoryFormat(['Cat1', 'Cat2'], self.site))

    def test_category_format_Category(self) -> None:
        """Test formatting categories as Category instances."""
        data = [pywikibot.Category(self.site, 'Cat1'),
                pywikibot.Category(self.site, 'Cat2')]
        self.assertEqual(self.catresult,
                         textlib.categoryFormat(data, self.site))

    def test_category_format_Page(self) -> None:
        """Test formatting categories as Page instances."""
        data = [pywikibot.Page(self.site, 'Category:Cat1'),
                pywikibot.Page(self.site, 'Category:Cat2')]
        self.assertEqual(self.catresult,
                         textlib.categoryFormat(data, self.site))


class TestAddText(DefaultSiteTestCase):

    """Test add_text function."""

    dry = True

    def test_add_text(self) -> None:
        """Test adding text."""
        self.assertEqual(
            textlib.add_text('foo\n[[Category:Foo]]', 'bar', site=self.site),
            'foo\nbar\n\n[[Category:Foo]]'
        )


class TestCategoryRearrangement(DefaultSiteTestCase):

    """Ensure that sorting keys are not being lost.

    Tests .getCategoryLinks() and .replaceCategoryLinks(), with both a
    newline and an empty string as separators.
    """

    dry = True

    old = '[[Category:Cat1]]\n[[Category:Cat2|]]\n' \
          '[[Category:Cat1| ]]\n[[Category:Cat2|key]]'

    def test_standard_links(self) -> None:
        """Test getting and replacing categories."""
        cats = textlib.getCategoryLinks(self.old, site=self.site)
        new = textlib.replaceCategoryLinks(self.old, cats, site=self.site)
        self.assertEqual(self.old, new)

    def test_indentation(self) -> None:
        """Test indentation from previous block."""
        # Block of text
        old = 'Some text\n\n' + self.old
        cats = textlib.getCategoryLinks(old, site=self.site)
        new = textlib.replaceCategoryLinks(old, cats, site=self.site)
        self.assertEqual(old, new)

        # DEFAULTSORT
        old_ds = '{{DEFAULTSORT:key}}\n' + self.old
        cats_ds = textlib.getCategoryLinks(old_ds, site=self.site)
        new_ds = textlib.replaceCategoryLinks(old_ds, cats_ds, site=self.site)
        self.assertEqual(old_ds, new_ds)

    def test_in_place_replace(self) -> None:
        """Test in-place category change is reversible."""
        dummy = pywikibot.Category(self.site, 'foo')
        dummy.sortKey = 'bah'

        cats = textlib.getCategoryLinks(self.old, site=self.site)

        for count, cat in enumerate(textlib.getCategoryLinks(self.old,
                                                             site=self.site)):
            with self.subTest(category=cat):
                # Sanity checking
                temp = textlib.replaceCategoryInPlace(self.old, cat, dummy,
                                                      site=self.site)
                self.assertNotEqual(temp, self.old)
                new = textlib.replaceCategoryInPlace(temp, dummy, cat,
                                                     site=self.site)
                self.assertEqual(self.old, new)

        self.assertEqual(count, 3)

        # Testing removing categories
        temp = textlib.replaceCategoryInPlace(self.old, cats[0],
                                              None, site=self.site)
        self.assertNotEqual(temp, self.old)
        temp_cats = textlib.getCategoryLinks(temp, site=self.site)
        self.assertNotIn(cats[0], temp_cats)
        # First and third categories are the same
        self.assertEqual([cats[1], cats[3]], temp_cats)

        # Testing adding categories
        temp = textlib.replaceCategoryInPlace(
            self.old, cats[0], cats[1], site=self.site,
            add_only=True)
        self.assertNotEqual(temp, self.old)
        temp_cats = textlib.getCategoryLinks(temp, site=self.site)
        self.assertEqual([cats[0], cats[1], cats[1],
                          cats[2], cats[1], cats[3]], temp_cats)

        new_cats = textlib.getCategoryLinks(new, site=self.site)
        self.assertEqual(cats, new_cats)

    def test_in_place_retain_sort(self) -> None:
        """Test in-place category change does not alter the sortkey."""
        # sort key should be retained when the new cat sortKey is None
        dummy = pywikibot.Category(self.site, 'foo')
        self.assertIsNone(dummy.sortKey)

        cats = textlib.getCategoryLinks(self.old, site=self.site)

        self.assertEqual(cats[3].sortKey, 'key')
        orig_sortkey = cats[3].sortKey
        temp = textlib.replaceCategoryInPlace(self.old, cats[3],
                                              dummy, site=self.site)
        self.assertNotEqual(self.old, temp)
        new_dummy = textlib.getCategoryLinks(temp, site=self.site)[3]
        self.assertIsNotNone(new_dummy.sortKey)
        self.assertEqual(orig_sortkey, new_dummy.sortKey)

    def test_in_place_empty_sortkey(self) -> None:
        """Test in-place category replacement with an empty sort key pipe."""
        old = '[[Category:Cat2|]]'
        cat = pywikibot.Category(self.site, 'Cat2')
        new_cat = pywikibot.Category(self.site, 'NewCat')
        res = textlib.replaceCategoryInPlace(old, cat, new_cat, site=self.site)
        self.assertEqual(res, '[[Category:NewCat|]]')

        # Test removal of category with empty sort key
        removed = textlib.replaceCategoryInPlace(
            old, cat, None, site=self.site)
        self.assertEqual(removed, '')


class TestReplaceCategoryLinks(TestCase):

    """Test replacing category links."""

    family = 'wikipedia'
    code = 'en'

    dry = True

    def test_remove_last_category(self) -> None:
        """Test removing the last category leaves the stub template intact."""
        self.assertEqual(
            textlib.replaceCategoryLinks(
                'foo\n[[Category:Foo]]\n{{foo-stub}}', [], site=self.site),
            'foo\n{{foo-stub}}')

    def test_stub_before_categories(self) -> None:
        """Test moving a stub preserves the following interwiki links."""
        stub = '{{US-bio-stub}}'
        categories = '[[Category:Alpha]]\n[[Category:Beta]]'
        interwiki = '[[de:Artikel]]\n[[fr:Article]]'
        old = f'foo\n\n{stub}\n\n{categories}\n\n{interwiki}'
        self.assertEqual(
            textlib.replaceCategoryLinks(
                old, [], site=self.site, add_only=True),
            f'foo\n\n{categories}\n\n{stub}\n\n{interwiki}')


class TestMarker(TestCase):

    """Test findmarker and expandmarker functions."""

    net = False

    def test_findmarker(self) -> None:
        """Test findmarker."""
        text = 'Hello @ world'
        marker = textlib.findmarker(text)
        self.assertNotIn(marker, text)

    def test_expandmarker_empty_separator(self) -> None:
        """Test expandmarker with empty separator."""
        self.assertEqual(textlib.expandmarker('Hello @C@', '@C@', ''), '@C@')

    def test_expandmarker_not_in_text(self) -> None:
        """Test expandmarker when marker is not in text."""
        self.assertEqual(textlib.expandmarker('Hello', '@C@', '--'), '@C@')

    def test_expandmarker_whitespace_and_separator(self) -> None:
        """Test expandmarker with spaces, newlines, and unicode spaces."""
        # Standard newline and separator
        self.assertEqual(
            textlib.expandmarker('Hello\n----\n@C@', '@C@', '----'),
            '\n----\n@C@'
        )
        # Space directly before marker (T446371)
        self.assertEqual(
            textlib.expandmarker('Hello -- @C@', '@C@', '--'),
            ' -- @C@'
        )
        # Spaces around separator (T446371)
        self.assertEqual(
            textlib.expandmarker('Hello\n -- \n@C@', '@C@', '--'),
            '\n -- \n@C@'
        )
        # Spaces between multiple separators (T446371)
        self.assertEqual(
            textlib.expandmarker('Hello\n-- --\n@C@', '@C@', '--'),
            '\n-- --\n@C@'
        )
        # Unicode whitespace before separator (T446371)
        self.assertEqual(
            textlib.expandmarker('Hello\u00a0--\u00a0@C@', '@C@', '--'),
            '\u00a0--\u00a0@C@'
        )

    def test_remove_category_links_and_separator_spaces(self) -> None:
        """Test category link separator removal with surrounding spaces."""
        site = pywikibot.site.BaseSite('en', 'wikipedia')
        text = 'Article text\n -- \n[[Category:Test]]'
        res = textlib.removeCategoryLinksAndSeparator(
            text, site=site, separator='--')
        self.assertEqual(res, 'Article text')


class TestTemplatesInCategory(TestCase):

    """Tests to verify that templates in category links are handled."""

    family = 'wikipedia'
    code = 'en'

    cached = True

    def test_templates(self) -> None:
        """Test normal templates inside category links."""
        self.site = self.get_site()
        self.assertEqual(textlib.getCategoryLinks(
            '[[Category:{{P1|Foo}}]]', self.site, expand_text=True),
            [pywikibot.page.Category(self.site, 'Foo')])
        self.assertEqual(textlib.getCategoryLinks(
            '[[Category:Foo{{!}}bar]][[Category:Wiki{{P2||pedia}}]]',
            self.site, expand_text=True),
            [pywikibot.page.Category(self.site, 'Foo', sort_key='bar'),
             pywikibot.page.Category(self.site, 'Wikipedia')])
        self.assertEqual(textlib.getCategoryLinks(
            '[[Category:Foo{{!}}and{{!}}bar]]', self.site, expand_text=True),
            [pywikibot.page.Category(self.site, 'Foo', sort_key='and|bar')])

        for pattern in ('[[Category:{{P1|Foo}}|bar]]',
                        '[[Category:{{P1|{{P2|L33t|Foo}}}}|bar]]',
                        '[[Category:Foo{{!}}bar]]'):
            with self.subTest(pattern=pattern):
                self.assertEqual(textlib.getCategoryLinks(
                    pattern, self.site, expand_text=True),
                    [pywikibot.page.Category(self.site, 'Foo',
                                             sort_key='bar')])

        with mock.patch.object(pywikibot, 'warning', autospec=True) as warn:
            textlib.getCategoryLinks('[[Category:nasty{{{!}}]]', self.site)
            warn.assert_called_once_with(
                'Invalid category title extracted: %s', 'nasty{{{!}}')


class TestTemplateParams(TestCase):

    """Test to verify that template params extraction works."""

    net = False

    def assertParamsEqual(self, actual, expected, *, ordered=True) -> None:
        """Compare template results including the order of their parameters."""
        actual = [(name, list(params.items())) for name, params in actual]
        expected = [(name, list(params.items())) for name, params in expected]
        if ordered:
            self.assertEqual(actual, expected)
        else:
            self.assertCountEqual(actual, expected)

    def _common_results(self, func) -> None:
        """Common cases."""
        self.assertParamsEqual(func('{{a}}'), [('a', {})])
        self.assertParamsEqual(func('{{ a}}'), [('a', {})])
        self.assertParamsEqual(func('{{a }}'), [('a', {})])
        self.assertParamsEqual(func('{{ a }}'), [('a', {})])
        self.assertParamsEqual(func('{{a|b=c}}'),
                               [('a', {'b': 'c'})])
        self.assertParamsEqual(func('{{a|b|c=d}}'),
                               [('a', {'1': 'b', 'c': 'd'})])
        self.assertParamsEqual(func('{{a|b=c|f=g|d=e|1=}}'),
                               [('a', {'b': 'c', 'f': 'g', 'd': 'e',
                                       '1': ''})])
        self.assertParamsEqual(func('{{a|1=2|c=d}}'),
                               [('a', {'1': '2', 'c': 'd'})])
        self.assertParamsEqual(func('{{a|c=d|1=2}}'),
                               [('a', {'c': 'd', '1': '2'})])
        self.assertParamsEqual(func('{{a|5=d|a=b}}'),
                               [('a', {'5': 'd', 'a': 'b'})])
        self.assertParamsEqual(func('{{a|=2}}'),
                               [('a', {'': '2'})])
        self.assertParamsEqual(func('{{a|}}'),
                               [('a', {'1': ''})])
        self.assertParamsEqual(func('{{a|=|}}'),
                               [('a', {'': '', '1': ''})])
        self.assertParamsEqual(func('{{a||}}'),
                               [('a', {'1': '', '2': ''})])
        self.assertParamsEqual(func('{{a|b={{{1}}}}}'),
                               [('a', {'b': '{{{1}}}'})])
        self.assertParamsEqual(func('{{a|b=<noinclude>{{{1}}}</noinclude>}}'),
                               [('a',
                                 {'b': '<noinclude>{{{1}}}</noinclude>'})])
        self.assertParamsEqual(func('{{Template:a|b=c}}'),
                               [('Template:a', {'b': 'c'})])
        self.assertParamsEqual(func('{{template:a|b=c}}'),
                               [('template:a', {'b': 'c'})])
        self.assertParamsEqual(func('{{:a|b=c}}'),
                               [(':a', {'b': 'c'})])
        self.assertParamsEqual(func('{{a|b={{{1}}}|c={{{2}}}}}'),
                               [('a', {'b': '{{{1}}}', 'c': '{{{2}}}'})])
        self.assertParamsEqual(func('{{a|b=c}}{{d|e=f}}'),
                               [('a', {'b': 'c'}),
                                ('d', {'e': 'f'})])

        # initial '{' and '}' should be ignored as outer wikitext
        self.assertParamsEqual(func('{{{a|b}}X}'),
                               [('a', {'1': 'b'})])

        # sf.net bug 1575: unclosed template
        self.assertParamsEqual(func('{{a'), [])
        self.assertParamsEqual(func('{{a}}{{foo|'), [('a', {})])

    def _unstripped(self, func) -> None:
        """Common cases of unstripped results."""
        self.assertParamsEqual(func('{{a|b=<!--{{{1}}}-->}}'),
                               [('a', {'b': '<!--{{{1}}}-->'})])

        self.assertParamsEqual(func('{{a|  }}'),
                               [('a', {'1': '  '})])
        self.assertParamsEqual(func('{{a| | }}'),
                               [('a', {'1': ' ', '2': ' '})])
        self.assertParamsEqual(func('{{a| =|}}'),
                               [('a', {' ': '', '1': ''})])

        self.assertParamsEqual(func('{{a| b=c}}'),
                               [('a', {' b': 'c'})])
        self.assertParamsEqual(func('{{a|b =c}}'),
                               [('a', {'b ': 'c'})])
        self.assertParamsEqual(func('{{a|b= c}}'),
                               [('a', {'b': ' c'})])
        self.assertParamsEqual(func('{{a|b=c }}'),
                               [('a', {'b': 'c '})])

        self.assertParamsEqual(func('{{a| foo |2= bar }}'),
                               [('a', {'1': ' foo ', '2': ' bar '})])

        # The correct entry 'bar' is removed
        self.assertParamsEqual(func('{{a| foo |2= bar | baz }}'),
                               [('a', {'1': ' foo ', '2': ' baz '})])
        # However whitespace prevents the correct item from being removed
        self.assertParamsEqual(func('{{a| foo | 2 = bar | baz }}'),
                               [('a', {'1': ' foo ', ' 2 ': ' bar ',
                                       '2': ' baz '})])

    def _stripped(self, func) -> None:
        """Common cases of stripped results."""
        self.assertParamsEqual(func('{{a|  }}'),
                               [('a', {'1': '  '})])
        self.assertParamsEqual(func('{{a| | }}'),
                               [('a', {'1': ' ', '2': ' '})])
        self.assertParamsEqual(func('{{a| =|}}'),
                               [('a', {'': '', '1': ''})])

        self.assertParamsEqual(func('{{a| b=c}}'),
                               [('a', {'b': 'c'})])
        self.assertParamsEqual(func('{{a|b =c}}'),
                               [('a', {'b': 'c'})])
        self.assertParamsEqual(func('{{a|b= c}}'),
                               [('a', {'b': 'c'})])
        self.assertParamsEqual(func('{{a|b=c }}'),
                               [('a', {'b': 'c'})])

        self.assertParamsEqual(func('{{a| foo |2= bar }}'),
                               [('a', {'1': ' foo ', '2': 'bar'})])

        # 'bar' is always removed
        self.assertParamsEqual(func('{{a| foo |2= bar | baz }}'),
                               [('a', {'1': ' foo ', '2': ' baz '})])
        self.assertParamsEqual(func('{{a| foo | 2 = bar | baz }}'),
                               [('a', {'1': ' foo ', '2': ' baz '})])

    def _etp_regex_differs(self, func) -> None:
        """Common cases not handled the same by ETP_REGEX."""
        # inner {} should be treated as part of the value
        self.assertParamsEqual(func('{{a|b={} }}'),
                               [('a', {'b': '{} '})])

    def _order_differs(self, func) -> None:
        """Common cases where the order of templates differs."""
        self.assertParamsEqual(func('{{a|b={{c}}}}'),
                               [('a', {'b': '{{c}}'}),
                                ('c', {})], ordered=False)

        self.assertParamsEqual(func('{{a|{{c|d}}}}'),
                               [('c', {'1': 'd'}),
                                ('a', {'1': '{{c|d}}'})], ordered=False)

        # inner '}' after {{b|c}} should be treated as wikitext
        self.assertParamsEqual(func('{{a|{{b|c}}}|d}}'),
                               [('a', {'1': '{{b|c}}}', '2': 'd'}),
                                ('b', {'1': 'c'})], ordered=False)

    def _mwpfh_passes(self, func) -> None:
        """Common cases failing with wikitextparser but passes with mwpfh.

        Probably the behaviour of regex or mwpfh is wrong.
        """
        failing = has_module('wikitextparser')
        patterns = [
            '{{subst:a|b=c}}',
            '{{safesubst:a|b=c}}',
            '{{msgnw:a|b=c}}',
            '{{subst::a|b=c}}'
        ]
        context = self.assertRaises(AssertionError) \
            if failing else nullcontext()

        for template in patterns:
            with self.subTest(template=template, failing=failing):
                name = template.strip('{}').split('|')[0]
                with context:
                    self.assertParamsEqual(func(template),
                                           [(name, {'b': 'c'})])

    def test_extract_templates_params_mwpfh(self) -> None:
        """Test using mwparserfromhell."""
        func = textlib.extract_templates_and_params
        self._common_results(func)
        self._order_differs(func)
        self._unstripped(func)
        self._etp_regex_differs(func)
        self._mwpfh_passes(func)

        self.assertParamsEqual(func('{{a|{{c|{{d}}}}}}'),
                               [('c', {'1': '{{d}}'}),
                                ('a', {'1': '{{c|{{d}}}}'}),
                                ('d', {})], ordered=False)

        self.assertParamsEqual(func('{{a|{{c|{{d|}}}}}}'),
                               [('c', {'1': '{{d|}}'}),
                                ('a', {'1': '{{c|{{d|}}}}'}),
                                ('d', {'1': ''})], ordered=False)

    def test_extract_templates_params_parser_stripped(self) -> None:
        """Test using mwparserfromhell with stripping."""
        func = functools.partial(textlib.extract_templates_and_params,
                                 strip=True)

        self._common_results(func)
        self._order_differs(func)
        self._stripped(func)

    @require_modules('wikitextparser')
    def test_extract_templates_params_parser(self) -> None:
        """Test using wikitextparser."""
        func = textlib.extract_templates_and_params
        self._common_results(func)
        self._order_differs(func)
        self._unstripped(func)
        self._etp_regex_differs(func)
        self._mwpfh_passes(func)

        self.assertParamsEqual(func('{{a|{{c|{{d}}}}}}'),
                               [('c', {'1': '{{d}}'}),
                                ('a', {'1': '{{c|{{d}}}}'}),
                                ('d', {})], ordered=False)

        self.assertParamsEqual(func('{{a|{{c|{{d|}}}}}}'),
                               [('c', {'1': '{{d|}}'}),
                                ('a', {'1': '{{c|{{d|}}}}'}),
                                ('d', {'1': ''})], ordered=False)

    def test_extract_templates_params(self) -> None:
        """Test that the normal entry point works."""
        func = functools.partial(textlib.extract_templates_and_params,
                                 remove_disabled_parts=False, strip=False)

        self._common_results(func)
        self._unstripped(func)

        func = functools.partial(textlib.extract_templates_and_params,
                                 remove_disabled_parts=False, strip=True)
        self._common_results(func)
        self._stripped(func)

    def test_template_simple_regex(self) -> None:
        """Test using simple regex."""
        func = textlib.extract_templates_and_params_regex_simple
        self._common_results(func)
        self._etp_regex_differs(func)

        # The simple regex copies the whitespace of mwpfh, but does
        # not have additional entries for nested templates.
        self.assertParamsEqual(func('{{a| b={{c}}}}'),
                               [('a', {' b': '{{c}}'})])
        self.assertParamsEqual(func('{{a|b={{c}}}}'),
                               [('a', {'b': '{{c}}'})])
        self.assertParamsEqual(func('{{a|b= {{c}}}}'),
                               [('a', {'b': ' {{c}}'})])
        self.assertParamsEqual(func('{{a|b={{c}} }}'),
                               [('a', {'b': '{{c}} '})])

        # These three are from _order_differs, and while the first works
        self.assertParamsEqual(func('{{a|{{c}} }}'),
                               [('a', {'1': '{{c}} '})])

        # an inner '|' causes extract_template_and_params_regex_simple to
        # split arguments incorrectly in the next two cases.
        self.assertParamsEqual(func('{{a|{{c|d}} }}'),
                               [('a', {'1': '{{c', '2': 'd}} '})])

        self.assertParamsEqual(func('{{a|{{b|c}}}|d}}'),
                               [('a', {'1': '{{b', '2': 'c}}}', '3': 'd'})])

        # Safe fallback to handle arbitrary template levels
        # by merging top level templates together.
        # i.e. 'b' is not recognised as a template, and 'foo' is also
        # consumed as part of 'a'.
        self.assertParamsEqual(func('{{a|{{c|{{d|{{e|}}}} }} }} foo {{b}}'),
                               [(None, {})])

    def test_nested_template_regex_search(self) -> None:
        """Test NESTED_TEMPLATE_REGEX search."""
        func = textlib.NESTED_TEMPLATE_REGEX.search

        # Numerically named templates are rejected
        self.assertIsNone(func('{{1}}'))

        self.assertIsNone(func('{{#if:foo}}'))
        self.assertIsNone(func('{{{1}}}'))
        self.assertIsNone(func('{{{1|}}}'))
        self.assertIsNone(func('{{{15|a}}}'))
        self.assertIsNone(func('{{{1|{{{2|a}}} }}}'))

        self.assertIsNone(func('{{{1|{{2|a}} }}}'))

    def test_nested_template_regex_match(self) -> None:
        """Test NESTED_TEMPLATE_REGEX match."""
        func = textlib.NESTED_TEMPLATE_REGEX.match

        self.assertIsNotNone(func('{{CURRENTYEAR}}'))
        self.assertIsNotNone(func('{{foo:bar}}'))
        self.assertIsNone(func('{{1}}'))

        self.assertIsNotNone(func('{{a|b={{CURRENTYEAR}} }}'))
        self.assertIsNotNone(func('{{a|b={{{1}}} }}'))
        self.assertIsNotNone(func('{{a|b={{c}} }}'))
        self.assertIsNotNone(func('{{a|b={{c|d=1}} }}'))
        self.assertIsNotNone(func('{{a|b={} }}'))
        self.assertIsNotNone(func('{{:a|b={{c|d=1}} }}'))

        self.assertIsNotNone(func('{{a|{{c}} }}'))
        self.assertIsNotNone(func('{{a|{{c|d}} }}'))

        # All templates are captured when template depth is greater than 2
        patterns = '{{a|{{c|{{d|}} }} | foo  = bar }} foo {{bar}} baz', \
                   '{{a|\n{{c|{{d|}} }}\n| foo  = bar }} foo {{bar}} baz'
        for pattern in patterns:
            m = func(pattern)
            self.assertIsNotNone(m)
            self.assertIsNotNone(m[0])
            self.assertIsNone(m['name'])
            self.assertIsNone(m[1])
            self.assertIsNone(m['params'])
            self.assertIsNone(m[2])
            self.assertIsNotNone(m['unhandled_depth'])
            self.assertEndsWith(m[0], 'foo {{bar}}')


class TestGetDataHTML(TestCase):

    """Test the GetDataHTML parser."""

    net = False

    def test_incremental_textdata(self) -> None:
        """Test textdata while feeding HTML in multiple fragments."""
        parser = textlib.GetDataHTML(keeptags=['b'])

        parser.feed('<div>one <b class="important">')
        self.assertEqual(parser.textdata,
                         'one <b class="important">')

        parser.feed('two</b><!-- hidden --></div>')
        self.assertEqual(parser.textdata,
                         'one <b class="important">two</b>')

        parser.close()
        self.assertEqual(parser.textdata, '')

    def test_textdata_assignment(self) -> None:
        """Test assigning textdata before feeding additional HTML."""
        parser = textlib.GetDataHTML()
        parser.textdata = 'prefix: '

        parser.feed('<i>value</i>')

        self.assertEqual(parser.textdata, 'prefix: value')

    def test_callable_clears_textdata(self) -> None:
        """Test callable output remains available after automatic close."""
        parser = textlib.GetDataHTML(keeptags=['b'])

        result = parser('<div>one <b>two</b></div>')

        self.assertEqual(result, 'one <b>two</b>')
        self.assertEqual(parser.textdata, '')

    def test_keeptags_inside_removetags(self) -> None:
        """Test kept tags inside a removed block are suppressed (T446941)."""
        res = textlib.removeHTMLParts(
            'before<div><tt>hi</tt></div>after', removetags=['div'])
        self.assertEqual(res, 'beforeafter')

    def test_nested_removetags(self) -> None:
        """Test nested and unclosed removed tags (T446941)."""
        self.assertEqual(
            textlib.removeHTMLParts(
                'a<div><div>inner</div>outer</div>b', removetags=['div']),
            'ab',
        )
        self.assertEqual(
            textlib.removeHTMLParts(
                'a<div><span>inner</span>outer</div>b',
                removetags=['div', 'span']),
            'ab',
        )
        self.assertEqual(
            textlib.removeHTMLParts(
                'a<div><span>inner</div>outer',
                removetags=['div', 'span']),
            'aouter',
        )

    def test_kept_and_removed_nested_tag(self) -> None:
        """Test a tag listed in both keeptags and removetags when nested."""
        res = textlib.removeHTMLParts(
            '<div><div>inner</div>outer</div>',
            keeptags=['div'],
            removetags=['div'],
        )
        self.assertEqual(res, '<div></div>')


class TestDisabledParts(DefaultSiteTestCase):

    """Test the removeDisabledParts function in textlib."""

    dry = True

    def test_remove_disabled_parts(self) -> None:
        """Test removeDisabledParts function."""
        tests = {
            'comment': '<!-- No comment yet -->',
            'link': '[[Target link]]',
            'source': '<source>foo := bar</source>',
            'template': '{{Infobox\n|foo = bar}}',
            'unknown': '<Unknown>This is an unknown pattern</unKnown>',
        }
        for test, pattern in tests.items():
            with self.subTest(test=test):
                self.assertEqual(
                    textlib.removeDisabledParts(pattern, tags=[test]), '')

    def test_remove_disabled_parts_include(self) -> None:
        """Test removeDisabledParts function with the include argument."""
        text = 'text <nowiki>tag</nowiki> text'
        self.assertEqual(
            textlib.removeDisabledParts(text, include=['nowiki']), text)

    def test_remove_disabled_parts_order(self) -> None:
        """Test the order of the replacements in removeDisabledParts."""
        text = 'text <ref>This is a reference.</ref> text'
        regex = re.compile('</?ref>')
        self.assertEqual(
            textlib.removeDisabledParts(text, tags=['ref', regex]),
            'text  text')
        self.assertEqual(
            textlib.removeDisabledParts(text, tags=[regex, 'ref']),
            'text This is a reference. text')


class TestReplaceLinks(TestCase):

    """Test the replace_links function in textlib."""

    sites = {
        'wt': {
            'family': 'wiktionary',
            'code': 'en',
        },
        'wp': {
            'family': 'wikipedia',
            'code': 'en',
        }
    }

    dry = True

    text = ('Hello [[World]], [[how|are]] [[you#section|you]]? Are [[you]] a '
            '[[bug:1337]]?')

    @classmethod
    def setUpClass(cls) -> None:
        """Create a fake interwiki cache."""
        super().setUpClass()
        # make APISite.interwiki work and prevent it from doing requests
        for site in cls.sites.values():
            mapping = {}
            for iw in cls.sites.values():
                mapping[iw['family']] = _IWEntry(True, 'invalid')
                mapping[iw['family']]._site = iw['site']
            mapping['bug'] = _IWEntry(False, 'invalid')
            mapping['bug']._site = UnknownSiteError('Not a wiki')
            mapping['en'] = _IWEntry(True, 'invalid')
            mapping['en']._site = site['site']
            site['site']._interwikimap._map = mapping
            site['site']._interwikimap._site = None  # prevent it from loading
        cls.wp_site = cls.get_site('wp')

    def test_replacements_function(self) -> None:
        """Test a dynamic function as the replacements."""
        def callback(link, text, groups, rng):
            self.assertEqual(link.site, self.wp_site)
            if link.title == 'World':
                return pywikibot.Link('Homeworld', link.site)
            if link.title.lower() == 'you':
                return False

            return None

        self.assertEqual(
            textlib.replace_links(self.text, callback, self.wp_site),
            'Hello [[Homeworld]], [[how|are]] you? Are you a [[bug:1337]]?')

    def test_callback_context(self) -> None:
        """Test callback data and ranges after changing the text."""
        calls = []

        def callback(link, text, groups, rng):
            calls.append((link.title, text, groups, rng))
            return 'expanded replacement' if link.title == 'A' else None

        source = 'Start [[A|label]]s [[B]] end'
        result = textlib.replace_links(source, callback, self.wp_site)
        changed = 'Start expanded replacement [[B]] end'

        self.assertEqual(result, changed)
        self.assertEqual(calls, [
            ('A', source, {
                'title': 'A',
                'section': None,
                'label': 'label',
                'linktrail': 's',
            }, (6, 18)),
            ('B', changed, {
                'title': 'B',
                'section': None,
                'label': None,
                'linktrail': '',
            }, (27, 32)),
        ])

    def test_skipped_links(self) -> None:
        """Test that same-page sections and interwiki links are skipped."""
        links = []

        def callback(link, text, groups, rng):
            links.append(link.title)
            return False

        source = '[[#Section]] [[fr:Page]] [[Valid]]'
        result = textlib.replace_links(source, callback, self.wp_site)

        self.assertEqual(result, '[[#Section]] [[fr:Page]] Valid')
        self.assertEqual(links, ['Valid'])

    def test_invalid_arguments(self) -> None:
        """Test invalid site and sequence replacement arguments."""
        with self.assertRaisesRegex(
                ValueError, 'must be a BaseSite not object'):
            textlib.replace_links('', lambda *_: None, object())

        with self.assertRaisesRegex(ValueError, 'exactly 2 items'):
            textlib.replace_links('', ('A',), self.wp_site)

        with self.assertRaisesRegex(ValueError, 'must be either str'):
            textlib.replace_links('', (object(), False), self.wp_site)

    def test_replacements_once(self) -> None:
        """Test dynamic replacement."""
        def callback(link, text, groups, rng):
            if link.title.lower() == 'you':
                self._count += 1
                if link.section:
                    return pywikibot.Link(
                        f'{self._count}#{link.section}', link.site)
                return pywikibot.Link(f'{self._count}', link.site)

            return None

        self._count = 0  # buffer number of found instances
        self.assertEqual(
            textlib.replace_links(self.text, callback, self.wp_site),
            'Hello [[World]], [[how|are]] [[1#section]]? Are [[2]] a '
            '[[bug:1337]]?')
        del self._count

    def test_unlink_all(self) -> None:
        """Test unlinking."""
        def callback(link, text, groups, rng) -> bool:
            self.assertEqual(link.site, self.wp_site)
            return False
        self.assertEqual(
            textlib.replace_links(self.text, callback, self.wp_site),
            'Hello World, are you? Are you a [[bug:1337]]?')

    def test_unlink_some(self) -> None:
        """Test unlinking only some links."""
        self.assertEqual(
            textlib.replace_links(self.text, ('World', False), self.wp_site),
            'Hello World, [[how|are]] [[you#section|you]]? Are [[you]] a '
            '[[bug:1337]]?')
        self.assertEqual(
            textlib.replace_links('[[User:Namespace|Label]]\n'
                                  '[[User:Namespace#Section|Labelz]]\n'
                                  '[[Nothing]]',
                                  ('User:Namespace', False),
                                  self.wp_site),
            'Label\nLabelz\n[[Nothing]]')

    def test_replace_neighbour(self) -> None:
        """Test that it replaces two neighbouring links."""
        self.assertEqual(
            textlib.replace_links('[[A]][[A]][[C]]',
                                  ('A', 'B'),
                                  self.wp_site),
            '[[B|A]][[B|A]][[C]]')

    def test_replacements_simplify(self) -> None:
        """Test a tuple as replacement removing the need for a piped link."""
        self.assertEqual(
            textlib.replace_links(self.text,
                                  ('how', 'are'),
                                  self.wp_site),
            'Hello [[World]], [[are]] [[you#section|you]]? Are [[you]] a '
            '[[bug:1337]]?')

    def test_replace_file(self) -> None:
        """Test that it respects the namespace."""
        self.assertEqual(
            textlib.replace_links(
                '[[File:Meh.png|thumb|Description of [[fancy]]]] '
                '[[Fancy]]...', ('File:Meh.png', 'File:Fancy.png'),
                self.wp_site),
            '[[File:Fancy.png|thumb|Description of [[fancy]]]] [[Fancy]]...')

    def test_replace_strings(self) -> None:
        """Test if strings can be used."""
        self.assertEqual(
            textlib.replace_links(self.text, ('how', 'are'), self.wp_site),
            'Hello [[World]], [[are]] [[you#section|you]]? Are [[you]] a '
            '[[bug:1337]]?')

    def test_replace_invalid_link_text(self) -> None:
        """Test that it doesn't pipe a link when it's an invalid link."""
        self.assertEqual(
            textlib.replace_links('[[Target|Foo:]]', ('Target', 'Foo'),
                                  self.wp_site), '[[Foo|Foo:]]')

    def test_replace_modes(self) -> None:
        """Test replacing with or without label and section."""
        source_text = '[[Foo#bar|baz]]'
        self.assertEqual(
            textlib.replace_links(source_text, ('Foo', 'Bar'), self.wp_site),
            '[[Bar#bar|baz]]')
        self.assertEqual(
            textlib.replace_links(source_text,
                                  ('Foo', pywikibot.Page(self.wp_site, 'Bar')),
                                  self.wp_site),
            '[[Bar#bar|baz]]')
        self.assertEqual(
            textlib.replace_links(source_text,
                                  ('Foo', pywikibot.Link('Bar', self.wp_site)),
                                  self.wp_site),
            '[[Bar]]')
        self.assertEqual(
            textlib.replace_links(source_text, ('Foo', 'Bar#snafu'),
                                  self.wp_site),
            '[[Bar#bar|baz]]')
        self.assertEqual(
            textlib.replace_links(source_text,
                                  ('Foo', pywikibot.Page(self.wp_site,
                                                         'Bar#snafu')),
                                  self.wp_site),
            '[[Bar#bar|baz]]')
        self.assertEqual(
            textlib.replace_links(source_text,
                                  ('Foo', pywikibot.Link('Bar#snafu',
                                                         self.wp_site)),
                                  self.wp_site),
            '[[Bar#snafu]]')
        self.assertEqual(
            textlib.replace_links(source_text, ('Foo', 'Bar|foo'),
                                  self.wp_site), '[[Bar#bar|baz]]')
        self.assertEqual(
            textlib.replace_links(source_text,
                                  ('Foo', pywikibot.Page(self.wp_site,
                                                         'Bar|foo')),
                                  self.wp_site),
            '[[Bar#bar|baz]]')
        self.assertEqual(
            textlib.replace_links(source_text,
                                  ('Foo', pywikibot.Link('Bar|foo',
                                                         self.wp_site)),
                                  self.wp_site),
            '[[Bar|foo]]')
        self.assertEqual(
            textlib.replace_links(source_text, ('Foo', 'Bar#snafu|foo'),
                                  self.wp_site), '[[Bar#bar|baz]]')
        self.assertEqual(
            textlib.replace_links(source_text,
                                  ('Foo', pywikibot.Page(self.wp_site,
                                                         'Bar#snafu|foo')),
                                  self.wp_site),
            '[[Bar#bar|baz]]')
        self.assertEqual(
            textlib.replace_links(source_text,
                                  ('Foo', pywikibot.Link('Bar#snafu|foo',
                                                         self.wp_site)),
                                  self.wp_site),
            '[[Bar#snafu|foo]]')

    def test_replace_different_case(self) -> None:
        """Test that it uses piped links when the case is different."""
        source_text = '[[Foo|Bar]] and [[Foo|bar]]'
        self.assertEqual(
            textlib.replace_links(source_text, ('Foo', 'bar'),
                                  self.get_site('wp')),
            '[[Bar]] and [[bar]]')
        self.assertEqual(
            textlib.replace_links(source_text, ('Foo', 'bar'),
                                  self.get_site('wt')),
            '[[bar|Bar]] and [[bar]]')
        self.assertEqual(
            textlib.replace_links(source_text, ('Foo', 'Bar'),
                                  self.get_site('wt')),
            '[[Bar]] and [[Bar|bar]]')

    def test_label_diff_namespace(self) -> None:
        """Test that it uses the old label when the new doesn't match."""
        # These tests require to get the actual part which is before the title
        # (interwiki and namespace prefixes) which could be then compared
        # case insensitive.
        tests = [
            ('[[file:Foobar]]', '[[file:Foo]]bar'),
            ('[[Image:Foobar]]', '[[File:Foo|Image:Foobar]]'),
            ('[[Image:Foobar#Part]]',
             '[[File:Foo#Part|Image:Foobar]]'),
            ('[[en:File:Foobar]]', '[[File:Foo|en:File:Foobar]]'),
        ]
        for link, result in tests:
            with self.subTest(link=link):
                self.assertEqual(
                    textlib.replace_links(
                        link, ('File:Foobar', 'File:Foo'), self.wp_site),
                    result)

    def test_linktrails(self) -> None:
        """Test that the linktrails are used or applied."""
        self.assertEqual(
            textlib.replace_links('[[Foobar]]', ('Foobar', 'Foo'),
                                  self.wp_site),
            '[[Foo]]bar')
        self.assertEqual(
            textlib.replace_links('[[Talk:test]]s',
                                  ('Talk:Test', 'Talk:Tests'), self.wp_site),
            '[[Talk:tests]]')
        self.assertEqual(
            textlib.replace_links('[[Talk:test]]s',
                                  ('Talk:Test', 'Project:Tests'),
                                  self.wp_site),
            '[[Project:Tests|Talk:tests]]')

    def test_unicode_callback(self) -> None:
        """Test returning unicode in the callback."""
        def callback(link, text, groups, rng) -> str | None:
            self.assertEqual(link.site, self.wp_site)
            if link.title == 'World':
                # This must be a unicode instance not bytes
                return 'homewörlder'
            return None

        self.assertEqual(
            textlib.replace_links(self.text, callback, self.wp_site),
            'Hello homewörlder, [[how|are]] [[you#section|you]]? '
            'Are [[you]] a [[bug:1337]]?')

    def test_bytes_callback(self) -> None:
        """Test returning bytes in the callback."""
        def callback(link, text, groups, rng) -> bytes | None:
            self.assertEqual(link.site, self.wp_site)
            if link.title == 'World':
                # This must be a bytes instance not unicode
                return b'homeworlder'

            # 'World' is the first link and leads to ValueError
            return None  # pragma: no cover

        with self.assertRaisesRegex(ValueError,
                                    r'The result must be str and not bytes\.'):
            textlib.replace_links(self.text, callback, self.wp_site)

    def test_replace_interwiki_links(self) -> None:
        """Make sure interwiki links cannot be replaced."""
        link = '[[fr:how]]'
        self.assertEqual(
            textlib.replace_links(link, ('fr:how', 'de:are'), self.wp_site),
            link)
        self.assertEqual(
            textlib.replace_links(link, (':fr:how', ':de:are'), self.wp_site),
            link)
        self.assertEqual(
            textlib.replace_links(link, ('how', 'de:are'), self.wp_site),
            link)
        self.assertEqual(
            textlib.replace_links(link, ('de:how', 'de:are'), self.wp_site),
            link)


class TestReplaceLinksNonDry(TestCase):

    """Test the replace_links function in textlib non-dry."""

    family = 'wikipedia'
    code = 'en'

    cached = True

    def test_replace_interlanguage_links(self) -> None:
        """Test replacing interlanguage links."""
        link = '[[:fr:how]]'
        self.assertEqual(
            textlib.replace_links(link, (':fr:how', ':de:are'),
                                  self.site),
            '[[:de:Are|fr:how]]')
        self.assertEqual(
            textlib.replace_links(link, ('fr:how', 'de:are'),
                                  self.site),
            '[[:de:Are|fr:how]]')
        self.assertEqual(
            textlib.replace_links(link, ('how', ':de:are'),
                                  self.site),
            link)
        self.assertEqual(
            textlib.replace_links(link, (':de:how', ':de:are'),
                                  self.site),
            link)


class TestDigitsConversion(TestCase):

    """Test to verify that local digits are correctly being handled."""

    net = False

    def test_to_local(self) -> None:
        """Test converting ASCII digits to local digits."""
        self.assertEqual(textlib.to_local_digits(299792458, 'en'), '299792458')
        self.assertEqual(
            textlib.to_local_digits(299792458, 'fa'), '۲۹۹۷۹۲۴۵۸')
        self.assertEqual(
            textlib.to_local_digits(
                '299792458 flash', 'fa'), '۲۹۹۷۹۲۴۵۸ flash')
        self.assertEqual(
            textlib.to_local_digits('299792458', 'km'), '២៩៩៧៩២៤៥៨')
        self.assertEqual(
            textlib.to_local_digits(299792458, 'ar'), '٢٩٩٧٩٢٤٥٨')
        self.assertEqual(
            textlib.to_local_digits(299792458, 'as'), '২৯৯৭৯২৪৫৮')
        self.assertEqual(
            textlib.to_local_digits(299792458, 'mr'), '२९९७९२४५८')
        self.assertEqual(
            textlib.to_local_digits(299792458, 'ur'), '۲۹۹۷۹۲۴۵۸')

    def test_to_latin(self) -> None:
        """Test converting local digits to ASCII digits."""
        self.assertEqual(textlib.to_ascii_digits('299792458'), '299792458')
        self.assertEqual(
            textlib.to_ascii_digits('۲۹۹۷۹۲۴۵۸', 'fa'), '299792458')
        self.assertEqual(
            textlib.to_ascii_digits('۲۹۹۷۹۲۴۵۸ flash'), '299792458 flash')
        self.assertEqual(
            textlib.to_ascii_digits('២៩៩៧៩២៤៥៨', 'km'), '299792458')
        self.assertEqual(
            textlib.to_ascii_digits('២៩៩៧៩២៤៥៨'), '299792458')
        self.assertEqual(
            textlib.to_ascii_digits('២៩៩៧៩២៤៥៨', ['km', 'en']), '299792458')
        self.assertEqual(
            textlib.to_ascii_digits('២៩៩៧៩២៤៥៨', ['en']), '២៩៩៧៩២៤៥៨')
        self.assertEqual(
            textlib.to_ascii_digits('٢٩٩٧٩٢٤٥٨', 'ar'), '299792458')
        self.assertEqual(
            textlib.to_ascii_digits('২৯৯৭৯২৪৫৮', 'as'), '299792458')
        self.assertEqual(
            textlib.to_ascii_digits('२९९७९२४५८', 'mr'), '299792458')
        self.assertEqual(
            textlib.to_ascii_digits('۲۹۹۷۹۲۴۵۸', 'ur'), '299792458')


class TestReplaceExcept(DefaultSiteTestCase):

    """Test to verify the replacements with exceptions are done correctly."""

    dry = True

    def test_no_replace(self) -> None:
        """Test replacing when the old text does not match."""
        self.assertEqual(textlib.replaceExcept('12345678', 'x', 'y', [],
                                               site=self.site),
                         '12345678')

    def test_simple_replace(self) -> None:
        """Test replacing without regex."""
        self.assertEqual(textlib.replaceExcept('AxB', 'x', 'y', [],
                                               site=self.site),
                         'AyB')
        self.assertEqual(textlib.replaceExcept('AxxB', 'x', 'y', [],
                                               site=self.site),
                         'AyyB')
        self.assertEqual(textlib.replaceExcept('AxyxB', 'x', 'y', [],
                                               site=self.site),
                         'AyyyB')

    def test_regex_replace(self) -> None:
        """Test replacing with a regex."""
        self.assertEqual(textlib.replaceExcept('A123B', r'\d', r'x', [],
                                               site=self.site),
                         'AxxxB')
        self.assertEqual(textlib.replaceExcept('A123B', r'\d+', r'x', [],
                                               site=self.site),
                         'AxB')
        self.assertEqual(textlib.replaceExcept('A123B',
                                               r'A(\d)2(\d)B', r'A\1x\2B', [],
                                               site=self.site),
                         'A1x3B')
        self.assertEqual(
            textlib.replaceExcept('', r'(a?)', r'\1B', [], site=self.site),
            'B')
        self.assertEqual(
            textlib.replaceExcept('abc', r'x*', r'-', [], site=self.site),
            '-a-b-c-')
        # This is different from re.sub() as re.sub() doesn't
        # allow None groups
        self.assertEqual(
            textlib.replaceExcept('', r'(a)?', r'\1\1', [], site=self.site),
            '')
        self.assertEqual(
            textlib.replaceExcept('A123B', r'A(\d)2(\d)B', r'A\g<1>x\g<2>B',
                                  [], site=self.site),
            'A1x3B')
        self.assertEqual(
            textlib.replaceExcept('A123B', r'A(?P<a>\d)2(?P<b>\d)B',
                                  r'A\g<a>x\g<b>B', [], site=self.site),
            'A1x3B')
        self.assertEqual(
            textlib.replaceExcept('A123B', r'A(?P<a>\d)2(\d)B',
                                  r'A\g<a>x\g<2>B', [], site=self.site),
            'A1x3B')
        self.assertEqual(
            textlib.replaceExcept('A123B', r'A(?P<a>\d)2(\d)B',
                                  r'A\g<a>x\2B', [], site=self.site),
            'A1x3B')
        # test regex with lookbehind.
        self.assertEqual(
            textlib.replaceExcept('A behindB C', r'(?<=behind)\w',
                                  r'Z', [], site=self.site),
            'A behindZ C')
        # test regex with lookbehind and groups.
        self.assertEqual(
            textlib.replaceExcept('A behindB C D', r'(?<=behind)\w( )',
                                  r'\g<1>Z', [], site=self.site),
            'A behind ZC D')
        # test regex with lookahead.
        self.assertEqual(
            textlib.replaceExcept('A Bahead C', r'\w(?=ahead)',
                                  r'Z', [], site=self.site),
            'A Zahead C')
        # test regex with lookahead and groups.
        self.assertEqual(
            textlib.replaceExcept('A Bahead C D', r'( )\w(?=ahead)',
                                  r'Z\g<1>', [], site=self.site),
            'AZ ahead C D')

    def test_case_sensitive(self) -> None:
        """Test replacing with different case sensitivity."""
        self.assertEqual(textlib.replaceExcept('AxB', 'x', 'y', [],
                                               caseInsensitive=False,
                                               site=self.site),
                         'AyB')
        self.assertEqual(textlib.replaceExcept('AxB', 'X', 'y', [],
                                               caseInsensitive=False,
                                               site=self.site),
                         'AxB')
        self.assertEqual(textlib.replaceExcept('AxB', 'x', 'y', [],
                                               caseInsensitive=True,
                                               site=self.site),
                         'AyB')
        self.assertEqual(textlib.replaceExcept('AxB', 'X', 'y', [],
                                               caseInsensitive=True,
                                               site=self.site),
                         'AyB')

    def test_replace_with_marker(self) -> None:
        """Test replacing with a marker."""
        self.assertEqual(textlib.replaceExcept('AxyxB', 'x', 'y', [],
                                               marker='.',
                                               site=self.site),
                         'Ayyy.B')
        self.assertEqual(textlib.replaceExcept('AxyxB', '1', 'y', [],
                                               marker='.',
                                               site=self.site),
                         'AxyxB.')

    def test_overlapping_replace(self) -> None:
        """Test replacing with and without overlap."""
        self.assertEqual(textlib.replaceExcept('1111', '11', '21', [],
                                               allowoverlap=False,
                                               site=self.site),
                         '2121')
        self.assertEqual(textlib.replaceExcept('1111', '11', '21', [],
                                               allowoverlap=True,
                                               site=self.site),
                         '2221')
        self.assertEqual(textlib.replaceExcept('1\n= 1 =\n', '1', ' \n= 1 =\n',
                                               ['header'],
                                               allowoverlap=True,
                                               site=self.site),
                         ' \n= 1 =\n\n= 1 =\n')

    def test_replace_exception(self) -> None:
        """Test replacing not inside a specific regex."""
        self.assertEqual(textlib.replaceExcept('123x123', '123', '000', [],
                                               site=self.site),
                         '000x000')
        self.assertEqual(textlib.replaceExcept('123x123', '123', '000',
                                               [re.compile(r'\w123')],
                                               site=self.site),
                         '000x123')
        self.assertEqual(
            textlib.replaceExcept(
                '1\n= 1 =\n', '1', 'verylongreplacement', ['header'],
                site=self.site),
            'verylongreplacement\n= 1 =\n')

    def test_replace_tags(self) -> None:
        """Test replacing not inside various tags."""
        self.assertEqual(textlib.replaceExcept('A <!-- x --> B', 'x', 'y',
                                               ['comment'], site=self.site),
                         'A <!-- x --> B')
        self.assertEqual(textlib.replaceExcept('\n==x==\n', 'x', 'y',
                                               ['header'], site=self.site),
                         '\n==x==\n')
        self.assertEqual(textlib.replaceExcept('\n<!--'
                                               '\ncomment-->==x==<!--comment'
                                               '\n-->\n', 'x', 'y',
                                               ['header'], site=self.site),
                         '\n<!--\ncomment-->==x==<!--comment\n-->\n')
        self.assertEqual(textlib.replaceExcept('\n==x<!--\n'
                                               'comment-->==\n', 'x', 'y',
                                               ['header'], site=self.site),
                         '\n==x<!--\n'
                         'comment-->==\n')
        self.assertEqual(textlib.replaceExcept('\n==x==<!--==\n'
                                               'x-->\n', 'x', 'y',
                                               ['header'], site=self.site),
                         '\n==x==<!--==\n'
                         'x-->\n')
        self.assertEqual(textlib.replaceExcept('\n{|\n x \n|}\n', 'x', 'y',
                                               ['table'], site=self.site),
                         '\n{|\n x \n|}\n')
        self.assertEqual(textlib.replaceExcept('{{#invoke:foo\n|x}}', 'x', 'y',
                                               ['invoke'], site=self.site),
                         '{{#invoke:foo\n|x}}')
        self.assertEqual(textlib.replaceExcept('<pre>x</pre>', 'x', 'y',
                                               ['pre'], site=self.site),
                         '<pre>x</pre>')
        self.assertEqual(textlib.replaceExcept('<nowiki   >x</nowiki    >x',
                                               'x', 'y', ['nowiki'],
                                               site=self.site),
                         '<nowiki   >x</nowiki    >y')  # T191559
        self.assertEqual(textlib.replaceExcept('<source lang="xml">x</source>',
                                               'x', 'y', ['source'],
                                               site=self.site),
                         '<source lang="xml">x</source>')
        self.assertEqual(
            textlib.replaceExcept('<syntaxhighlight>x</syntaxhighlight>',
                                  'x', 'y', ['source'], site=self.site),
            '<syntaxhighlight>x</syntaxhighlight>')
        self.assertEqual(
            textlib.replaceExcept(
                '<syntaxhighlight lang="xml">x</syntaxhighlight>',
                'x', 'y', ['source'], site=self.site),
            '<syntaxhighlight lang="xml">x</syntaxhighlight>')
        self.assertEqual(
            textlib.replaceExcept('<source>x</source>',
                                  'x', 'y', ['syntaxhighlight'],
                                  site=self.site),
            '<source>x</source>')
        self.assertEqual(textlib.replaceExcept('<includeonly>x</includeonly>',
                                               'x', 'y', ['includeonly'],
                                               site=self.site),
                         '<includeonly>x</includeonly>')
        self.assertEqual(textlib.replaceExcept('<ref>x</ref>', 'x', 'y',
                                               ['ref'], site=self.site),
                         '<ref>x</ref>')
        self.assertEqual(textlib.replaceExcept('<ref name="x">A</ref>',
                                               'x', 'y',
                                               ['ref'], site=self.site),
                         '<ref name="x">A</ref>')
        self.assertEqual(textlib.replaceExcept(' xA ', 'x', 'y',
                                               ['startspace'], site=self.site),
                         ' xA ')
        self.assertEqual(textlib.replaceExcept(':xA ', 'x', 'y',
                                               ['startcolon'], site=self.site),
                         ':xA ')
        self.assertEqual(textlib.replaceExcept('<table>x</table>', 'x', 'y',
                                               ['table'], site=self.site),
                         '<table>x</table>')
        self.assertEqual(textlib.replaceExcept('x [http://www.sample.com x]',
                                               'x', 'y', ['hyperlink'],
                                               site=self.site),
                         'y [http://www.sample.com y]')
        self.assertEqual(textlib.replaceExcept(
            'x http://www.sample.com/x.html', 'x', 'y',
            ['hyperlink'], site=self.site), 'y http://www.sample.com/x.html')
        self.assertEqual(textlib.replaceExcept('<gallery>x</gallery>',
                                               'x', 'y', ['gallery'],
                                               site=self.site),
                         '<gallery>x</gallery>')
        self.assertEqual(textlib.replaceExcept('[[x]]', 'x', 'y', ['link'],
                                               site=self.site),
                         '[[x]]')
        self.assertEqual(textlib.replaceExcept('{{#property:p171}}', '1', '2',
                                               ['property'], site=self.site),
                         '{{#property:p171}}')
        self.assertEqual(textlib.replaceExcept('{{#invoke:x}}', 'x', 'y',
                                               ['invoke'], site=self.site),
                         '{{#invoke:x}}')
        self.assertEqual(
            textlib.replaceExcept(
                '<ref name=etwa /> not_in_ref <ref> in_ref </ref>',
                'not_in_ref', 'text', ['ref'], site=self.site),
            '<ref name=etwa /> text <ref> in_ref </ref>')
        self.assertEqual(
            textlib.replaceExcept(
                '<ab> content </a>', 'content', 'text', ['a'], site=self.site),
            '<ab> text </a>')

    def test_replace_with_count(self) -> None:
        """Test replacing with count argument."""
        self.assertEqual(textlib.replaceExcept('x [[x]] x x', 'x', 'y', [],
                                               site=self.site),
                         'y [[y]] y y')
        self.assertEqual(textlib.replaceExcept('x [[x]] x x', 'x', 'y', [],
                                               site=self.site, count=5),
                         'y [[y]] y y')
        self.assertEqual(textlib.replaceExcept('x [[x]] x x', 'x', 'y', [],
                                               site=self.site, count=2),
                         'y [[y]] x x')
        self.assertEqual(textlib.replaceExcept(
            'x [[x]] x x', 'x', 'y', ['link'], site=self.site, count=2),
            'y [[x]] y x')

    def test_replace_tag_category(self) -> None:
        """Test replacing not inside category links."""
        for ns_name in self.site.namespaces[14]:
            self.assertEqual(textlib.replaceExcept(f'[[{ns_name}:x]]',
                                                   'x', 'y', ['category'],
                                                   site=self.site),
                             f'[[{ns_name}:x]]')

    def test_replace_tag_file(self) -> None:
        """Test replacing not inside file links."""
        for ns_name in self.site.namespaces[6]:
            self.assertEqual(textlib.replaceExcept(f'[[{ns_name}:x]]',
                                                   'x', 'y', ['file'],
                                                   site=self.site),
                             f'[[{ns_name}:x]]')

        self.assertEqual(
            textlib.replaceExcept(
                '[[File:x|foo]]',
                'x', 'y', ['file'], site=self.site),
            '[[File:x|foo]]')

        self.assertEqual(
            textlib.replaceExcept(
                '[[File:x|]]',
                'x', 'y', ['file'], site=self.site),
            '[[File:x|]]')

        self.assertEqual(
            textlib.replaceExcept(
                '[[File:x|foo|bar x]] x',
                'x', 'y', ['file'], site=self.site),
            '[[File:x|foo|bar x]] y')

        self.assertEqual(
            textlib.replaceExcept(
                '[[File:x|]][[File:x|foo]]',
                'x', 'y', ['file'], site=self.site),
            '[[File:x|]][[File:x|foo]]')

        self.assertEqual(
            textlib.replaceExcept(
                '[[NonFile:x]]',
                'x', 'y', ['file'], site=self.site),
            '[[NonFile:y]]')

        # No File if filename is missing
        self.assertEqual(
            textlib.replaceExcept(
                '[[File:]]',
                'File:', 'NonFile:', ['file'], site=self.site),
            '[[NonFile:]]')

        self.assertEqual(
            textlib.replaceExcept(
                '[[File:x|[[foo]].]]',
                'x', 'y', ['file'], site=self.site),
            '[[File:x|[[foo]].]]')

        # ensure only links inside file are captured
        self.assertEqual(
            textlib.replaceExcept(
                '[[File:a|[[foo]].x]][[x]]',
                'x', 'y', ['file'], site=self.site),
            '[[File:a|[[foo]].x]][[y]]')

        self.assertEqual(
            textlib.replaceExcept(
                '[[File:a|[[foo]][[bar]].x]][[x]]',
                'x', 'y', ['file'], site=self.site),
            '[[File:a|[[foo]][[bar]].x]][[y]]')

        self.assertEqual(
            textlib.replaceExcept(
                '[[File:a|[[foo]][[bar]].x]][[x]]',
                'x', 'y', ['file'], site=self.site),
            '[[File:a|[[foo]][[bar]].x]][[y]]')

        # Correctly handle single brackets in the text.
        self.assertEqual(
            textlib.replaceExcept(
                '[[File:a|[[foo]] [bar].x]][[x]]',
                'x', 'y', ['file'], site=self.site),
            '[[File:a|[[foo]] [bar].x]][[y]]')

        self.assertEqual(
            textlib.replaceExcept(
                '[[File:a|[bar] [[foo]] .x]][[x]]',
                'x', 'y', ['file'], site=self.site),
            '[[File:a|[bar] [[foo]] .x]][[y]]')

    def test_replace_tag_file_invalid(self) -> None:
        """Test replacing not inside file links with invalid titles."""
        # Correctly handle [ and ] inside wikilinks inside file link
        # even though these are an invalid title.
        self.assertEqual(
            textlib.replaceExcept(
                '[[File:a|[[foo]] [[bar [invalid] ]].x]][[x]]',
                'x', 'y', ['file'], site=self.site),
            '[[File:a|[[foo]] [[bar [invalid] ]].x]][[y]]')

        self.assertEqual(
            textlib.replaceExcept(
                '[[File:a|[[foo]] [[bar [invalid ]].x]][[x]]',
                'x', 'y', ['file'], site=self.site),
            '[[File:a|[[foo]] [[bar [invalid ]].x]][[y]]')

    def test_replace_tag_file_unbalanced(self) -> None:
        """Test replacing text in a file link with invalid nested wikilinks."""
        # MediaWiki does not render this as a file link, so both occurrences
        # of x should be replaced without changing the malformed brackets.
        self.assertEqual(
            textlib.replaceExcept(
                '[[File:a|[[foo]] [[bar [[invalid ]].x]][[x]]',
                'x', 'y', ['file'], site=self.site),
            '[[File:a|[[foo]] [[bar [[invalid ]].y]][[y]]')

    def test_replace_tags_interwiki(self) -> None:
        """Test replacing not inside interwiki links."""
        if ('es' not in self.site.family.langs
                or 'ey' in self.site.family.langs):
            raise unittest.SkipTest(
                f"family {self.site} doesn't have languages")

        self.assertEqual(textlib.replaceExcept('[[es:s]]', 's', 't',
                                               ['interwiki'], site=self.site),
                         '[[es:s]]')  # "es" is a valid interwiki code
        self.assertEqual(textlib.replaceExcept('[[ex:x]]', 'x', 'y',
                                               ['interwiki'], site=self.site),
                         '[[ey:y]]')  # "ex" is not a valid interwiki code

    def test_replace_template(self) -> None:
        """Test replacing not inside templates."""
        template_sample = (r'a {{templatename '
                           r'    | accessdate={{Fecha|1993}} '
                           r'    |atitle=The [[real title]] }}')
        self.assertEqual(textlib.replaceExcept(template_sample, 'a', 'X',
                                               ['template'], site=self.site),
                         'X' + template_sample[1:])

        template_sample = (r'a {{templatename '
                           r'    | 1={{a}}2{{a}} '
                           r'    | 2={{a}}1{{a}} }}')
        self.assertEqual(textlib.replaceExcept(template_sample, 'a', 'X',
                                               ['template'], site=self.site),
                         'X' + template_sample[1:])

        template_sample = (r'a {{templatename '
                           r'    | 1={{{a}}}2{{{a}}} '
                           r'    | 2={{{a}}}1{{{a}}} }}')
        self.assertEqual(textlib.replaceExcept(template_sample, 'a', 'X',
                                               ['template'], site=self.site),
                         'X' + template_sample[1:])

        # sf.net bug 1575: unclosed template
        template_sample = template_sample[:-2]
        self.assertEqual(textlib.replaceExcept(template_sample, 'a', 'X',
                                               ['template'], site=self.site),
                         'X' + template_sample[1:])

    def test_replace_source_reference(self) -> None:
        """Test replacing in text which contains back references."""
        # Don't use a valid reference number in the original string,
        # in case it tries to apply that as a reference.
        self.assertEqual(textlib.replaceExcept(r'\42', r'^(.*)$', r'X\1X',
                                               [], site=self.site),
                         r'X\42X')
        self.assertEqual(textlib.replaceExcept(
            r'\g<bar>', r'^(?P<foo>.*)$', r'X\g<foo>X', [], site=self.site),
            r'X\g<bar>X')


class TestMultiTemplateMatchBuilder(DefaultSiteTestCase):

    """Test MultiTemplateMatchBuilder."""

    dry = True

    @classmethod
    def setUpClass(cls) -> None:
        """Cache namespace 10 (Template) case sensitivity."""
        super().setUpClass()
        cls._template_not_case_sensitive = (
            cls.get_site().namespaces.TEMPLATE.case != 'case-sensitive')

    def test_no_match(self) -> None:
        """Test text without any desired templates."""
        string = 'The quick brown fox'
        builder = MultiTemplateMatchBuilder(self.site)
        self.assertIsNone(re.search(builder.pattern('quick'), string))

    def test_match(self) -> None:
        """Test text with one match."""
        tests = (
            'The {{quick}} brown fox',  # without parameters
            'The {{quick|brown}} fox',  # with parameters
            'The {{msg:quick}} brown fox',  # with {{msg:..}}
        )
        builder = MultiTemplateMatchBuilder(self.site)
        for string in tests:
            with self.subTest(string=string):
                self.assertIsNotNone(
                    re.search(builder.pattern('quick'), string))
                self.assertEqual(
                    bool(re.search(builder.pattern('Quick'), string)),
                    self._template_not_case_sensitive)

    def test_match_template_prefix(self) -> None:
        """Test pages with {{template:..}}."""
        string = 'The {{%s:%s}} brown fox'
        template = 'template'
        builder = MultiTemplateMatchBuilder(self.site)
        if self._template_not_case_sensitive:
            quick_list = ('quick', 'Quick')
        else:
            quick_list = ('quick', )

        for t in (template.upper(), template.lower(), template.title()):
            for q in quick_list:
                self.assertIsNotNone(re.search(builder.pattern('quick'),
                                               string % (t, q)))
                self.assertEqual(bool(re.search(builder.pattern('Quick'),
                                                string % (t, q))),
                                 self._template_not_case_sensitive)


class TestRemoveLanguageLinks(TestCase):

    """Test language link removal with cached language data."""

    net = False

    def test_namespace_replacement(self) -> None:
        """Refresh language data when the namespace mapping is replaced."""
        site = pywikibot.site.BaseSite('en', 'wikipedia')
        retained = '<nowiki>[[yo:Hidden]]</nowiki>\n[[:yo:Inline]]'
        text = retained + '\n[[yo:Page]]'
        self.assertEqual(textlib.removeLanguageLinks(text, site), retained)

        links = site.validLanguageLinks()
        links.remove('yo')
        self.assertIn('yo', site.validLanguageLinks())

        namespaces = pywikibot.site.Namespace.builtin_namespaces()
        namespaces[100] = pywikibot.site.Namespace(100, 'Yo')
        site._namespaces = pywikibot.site.NamespacesDict(namespaces)
        self.assertNotIn('yo', site.validLanguageLinks())
        self.assertEqual(textlib.removeLanguageLinks(text, site), text)


class TestGetLanguageLinks(SiteAttributeTestCase):

    """Test :py:obj:`textlib.getLanguageLinks` function."""

    sites = {
        'enwp': {
            'family': 'wikipedia',
            'code': 'en',
        },
        'dewp': {
            'family': 'wikipedia',
            'code': 'de',
        },
        'commons': {
            'family': 'commons',
            'code': 'commons',
        },
    }

    example_text = ('[[en:Site]] [[de:Site|Piped]] [[commons:Site]] '
                    '[[baden:Site]] [[fr:{{PAGENAME}}]]')

    @classmethod
    def setUpClass(cls) -> None:
        """Define set of valid targets for the example text."""
        super().setUpClass()
        cls.sites_set = {cls.enwp, cls.dewp}

    def test_getLanguageLinks(self, key) -> None:
        """Test if the function returns the correct titles and sites."""
        with mock.patch('pywikibot.info') as m:
            lang_links = textlib.getLanguageLinks(self.example_text,
                                                  self.site)
        m.assert_called_once_with(
            '[getLanguageLinks] Text contains invalid interwiki link '
            '[[%s:%s]].', 'fr', '{{PAGENAME}}')
        self.assertEqual({page.title() for page in lang_links.values()},
                         {'Site'})
        self.assertEqual(set(lang_links), self.sites_set - {self.site})


class TestExtractSections(DefaultSiteTestCase):

    """Test the extract_sections function."""

    dry = True

    def _extract_sections_tests(self, result, header, sections, footer='',
                                title='') -> None:
        """Test extract_sections function."""
        self.assertIsInstance(result, tuple)
        self.assertIsInstance(result.sections, list)
        self.assertEqual(result.header, header)
        self.assertEqual(result.sections, sections)
        self.assertEqual(result.footer, footer)
        self.assertEqual(result.title, title)
        self.assertEqual(result, (header, sections, footer))
        for i, section in enumerate(result.sections):
            self.assertIsInstance(section, tuple)
            self.assertLength(section, 2)
            self.assertIsInstance(section.level, int)
            self.assertEqual(section.title.count('=') // 2, section.level)
            self.assertIn(section.heading, result.sections)
            count = result.sections.count(section.heading)
            self.assertGreaterEqual(count, 1)
            if count == 1:
                self.assertEqual(result.sections.index(section.heading), i)

    def test_no_sections_no_footer(self) -> None:
        """Test for text having no sections or footer."""
        text = 'text'
        result = extract_sections(text, self.site)
        self._extract_sections_tests(result, text, [], '')

    def test_no_sections_with_footer(self) -> None:
        """Test for text having footer but no section."""
        text = 'text\n\n[[Category:A]]'
        result = extract_sections(text, self.site)
        self._extract_sections_tests(result, 'text\n\n', [], '[[Category:A]]')

    def test_with_section_no_footer(self) -> None:
        """Test for text having sections but no footer."""
        text = ('text\n\n'
                '==title==\n'
                'content')
        result = extract_sections(text, self.site)
        self.assertEqual(result.sections.index('title'), 0)
        self._extract_sections_tests(
            result, 'text\n\n', [('==title==', '\ncontent')])

    def test_with_section_with_footer(self) -> None:
        """Test for text having sections and footer."""
        text = ('text\n\n'
                '==title==\n'
                'content\n'
                '[[Category:A]]\n')
        result = extract_sections(text, self.site)
        self._extract_sections_tests(
            result,
            'text\n\n', [('==title==', '\ncontent\n')], '[[Category:A]]\n')

    def test_with_h1_and_h2_sections(self) -> None:
        """Test for text having h1 and h2 sections."""
        text = ('text\n\n'
                '=first level=\n'
                'foo\n'
                '==title==\n'
                'bar')
        result = extract_sections(text, self.site)
        self._extract_sections_tests(
            result,
            'text\n\n',
            [('=first level=', '\nfoo\n'), ('==title==', '\nbar')]
        )

    def test_with_h4_and_h2_sections(self) -> None:
        """Test for text having h4 and h2 sections."""
        text = ('text\n\n'
                '====title====\n'
                '==title 2==\n'
                'content')
        result = extract_sections(text, self.site)
        self.assertEqual(result.sections.index('title'), 0)
        self.assertEqual(result.sections.index(('title', 4)), 0)
        with self.assertRaisesRegex(ValueError,
                                    r"\('title', 2\) not found in Section"):
            result.sections.index(('title', 2))
        self._extract_sections_tests(
            result,
            'text\n\n',
            [('====title====', '\n'), ('==title 2==', '\ncontent')],
        )

    def test_with_comments(self) -> None:
        """Test section headers surrounded by comments."""
        text = ('text\n\n'
                '<!--\n multiline comment\n-->== title ==\n'
                'content\n\n'
                '<!-- comment --> == not title ==\n'
                'foo\n\n'
                '== title 2 == <!-- trailing comment -->\n'
                'content 2')
        result = extract_sections(text, self.site)
        self._extract_sections_tests(
            result,
            'text\n\n<!--\n multiline comment\n-->',
            [('== title ==',
              '\ncontent\n\n<!-- comment --> == not title ==\nfoo\n\n'),
             ('== title 2 ==', ' <!-- trailing comment -->\ncontent 2')]
        )

    def test_with_multiline_trailing_comment(self) -> None:
        """Test section headers followed by a multiline comment."""
        text = ('text\n\n'
                '== title ==<!-- == not title ==\n-->\n'
                'content\n\n'
                '== title 2 == <!-- === not title ===\n-->\n'
                'content 2')
        result = extract_sections(text, self.site)
        self._extract_sections_tests(
            result,
            'text\n\n',
            [('== title ==', '<!-- == not title ==\n-->\ncontent\n\n'),
             ('== title 2 ==', ' <!-- === not title ===\n-->\ncontent 2')]
        )

    def test_long_comment(self) -> None:
        r"""Test for text having a long expanse of white space.

        This is to catch certain regex issues caused by patterns like
        r'(\s+)*$' (as found in older versions of extract_section). They
        may not halt.

        c.f.
        https://www.regular-expressions.info/catastrophic.html
        """
        text = '<!--                                         -->'
        result = extract_sections(text, self.site)
        self._extract_sections_tests(result, text, [], '')

    def test_empty_header(self) -> None:
        """Test empty section headers."""
        text = ('text\n\n'
                '== ==\n'
                '=====\n'
                '=== ===\n')
        result = extract_sections(text, self.site)
        self._extract_sections_tests(
            result,
            'text\n\n',
            [('== ==', '\n'), ('=====', '\n'), ('=== ===', '\n')]
        )

    def test_unbalanced_headers(self) -> None:
        """Test unbalanced section headers."""
        text = ('text\n\n'
                '====title===\n'
                '==title 2===\n'
                'content')
        result = extract_sections(text, self.site)
        self._extract_sections_tests(
            result,
            'text\n\n',
            [('====title===', '\n'), ('==title 2===', '\ncontent')],
        )

    def test_title(self) -> None:
        """Test title."""
        text = "Test ''' Pywikibot ''' title."
        result = extract_sections(text, self.site)
        self._extract_sections_tests(
            result,
            "Test ''' Pywikibot ''' title.",
            [],
            title='Pywikibot'
        )

    def test_index(self) -> None:
        """Test index behaviour of SectionList."""
        text = """
= Intro =
== History ==
== Usage ==
=== Details ===
= References =
"""
        result = extract_sections(text, self.site)
        self._extract_sections_tests(result, '\n', [
            ('= Intro =', '\n'),
            ('== History ==', '\n'),
            ('== Usage ==', '\n'),
            ('=== Details ===', '\n'),
            ('= References =', '\n'),
        ])
        sections = result.sections
        self.assertIsInstance(sections, textlib.SectionList)
        self.assertEqual(sections.index('Details'), 3)
        self.assertEqual(sections.index('Details', 3), 3)
        self.assertEqual(sections.index(sections[2]), 2)
        self.assertEqual(sections.index('Intro', -10, 3), 0)
        header = 'Details', 2
        pattern = re.escape(f'{header!r} not found in Section headings/levels')
        with self.assertRaisesRegex(ValueError, pattern):
            sections.index(header)
        header = 'Unknown'
        with self.assertRaisesRegex(
                ValueError, f'{header!r} not found in Section heading'):
            sections.index(header)

    def test_section_lookup_ignores_fragment_bidi_marks(self) -> None:
        """Section lookup follows MediaWiki fragments without editing headings.

        T411307: a heading can contain U+200E while the link fragment does
        not. U+200C stays part of the heading, because removing it changed
        text in languages that use ZWNJ.
        """
        text = '==== Japanese superhero films\u200e by decade ====\nContent\n'
        result = extract_sections(text, self.site)
        sections = result.sections
        self.assertEqual(
            sections[0].heading, 'Japanese superhero films\u200e by decade')
        self.assertIn('Japanese superhero films by decade', sections)
        self.assertEqual(
            sections.index('Japanese superhero films by decade'), 0)
        self.assertEqual(
            sections.index(('Japanese superhero films by decade', 4)), 0)
        override = extract_sections('== \u202eHidden ==\n', self.site).sections
        self.assertEqual(override[0].heading, '\u202eHidden')
        self.assertIn('Hidden', override)

        zwnj = '== \u0645\u200c\u06cc ==\n'
        zwnj_sections = extract_sections(zwnj, self.site).sections
        self.assertEqual(zwnj_sections[0].heading, '\u0645\u200c\u06cc')
        self.assertIn('\u0645\u200c\u06cc', zwnj_sections)
        self.assertNotIn('\u0645\u06cc', zwnj_sections)

    def test_default_site(self) -> None:
        """Test extract_sections with default site=None (T446482)."""
        text = "'''Title'''\n\n== Section 1 ==\nContent\n"
        with mock.patch('pywikibot.Site', return_value=self.site):
            result = extract_sections(text)
            self._extract_sections_tests(
                result, "'''Title'''\n\n",
                [('== Section 1 ==', '\nContent\n')],
                title='Title',
            )

            result_explicit_none = extract_sections(text, None)
            self.assertEqual(result, result_explicit_none)


if __name__ == '__main__':
    with suppress(SystemExit):
        unittest.main()
