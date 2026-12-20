#!/usr/bin/env python3
#
# (C) Pywikibot team, 2015-2026
#
# Distributed under the terms of the MIT license.
#
"""Tests for the category bot script."""
from __future__ import annotations

import unittest
from contextlib import suppress
from unittest.mock import Mock, call, patch

import pywikibot
from pywikibot.site import BaseSite
from scripts import category
from scripts.category import CategoryMoveRobot, CategoryPreprocess
from tests.aspects import DefaultSiteTestCase, TestCase


MOCKED_USERNAME = Mock(return_value='FakeUsername')


# Temporarily set a username to circumvent NoUsernameError; T161692
@patch.object(BaseSite, 'username', new=MOCKED_USERNAME)
class CfdActions(DefaultSiteTestCase):

    """Test CFD (Categories for deletion) actions."""

    def test_strip_cfd_templates_does_nothing_when_no_templates(self) -> None:
        """Test when the're no CFD templates, the page text is not changed."""
        bot = CategoryMoveRobot(oldcat='Old', newcat='New')
        bot.newcat.text = 'Nothing should change.\n\nAnother line.'
        bot._strip_cfd_templates(commit=False)
        self.assertEqual(bot.newcat.text,
                         'Nothing should change.\n\nAnother line.')

    def test_strip_cfd_templates_with_spaces_in_comments(self) -> None:
        """Test CFD templates with spaces in the syntax are removed."""
        self._runtest_strip_cfd_templates('<!-- BEGIN CFD TEMPLATE -->',
                                          '<!-- END CFD TEMPLATE -->')

    def test_strip_cfd_templates_without_spaces_in_comments(self) -> None:
        """Test CFD templates without spaces in the syntax are removed."""
        self._runtest_strip_cfd_templates('<!--BEGIN CFD TEMPLATE-->',
                                          '<!--END CFD TEMPLATE-->')

    def _runtest_strip_cfd_templates(self,
                                     template_start,
                                     template_end) -> None:
        """Run a CFD template stripping test, given CFD start/end templates."""
        bot = CategoryMoveRobot(oldcat='Old', newcat='New')
        bot.newcat.text = (
            f'Preamble\n{template_start}\nRandom text inside template\n'
            f'Even another template: {{{{cfr-speedy}}}}\n{template_end}\n'
            f'Footer stuff afterwards\n\n[[Category:Should remain]]'
        )
        expected = ('Preamble\nFooter stuff afterwards\n\n'
                    '[[Category:Should remain]]')
        bot._strip_cfd_templates(commit=False)
        self.assertEqual(bot.newcat.text, expected)


class TestPreprocessingCategory(TestCase):

    """Test determining template or type categorization target."""

    family = 'wikipedia'
    code = 'en'

    def test_determine_type_target(self) -> None:
        """Test determining type target."""
        page = pywikibot.Page(self.site, 'Template:Doc')
        bot = CategoryPreprocess(follow_redirects=True)
        bot.site = self.site
        new_page = bot.determine_type_target(page)
        expected = pywikibot.Page(self.site, 'Template:Documentation')
        self.assertEqual(new_page, expected)

        page = pywikibot.Page(self.site, 'Template:Doc')
        bot = CategoryPreprocess()
        bot.site = self.site
        new_page = bot.determine_type_target(page)
        self.assertIsNone(new_page)

        page = pywikibot.Page(self.site, 'Template:Baz')
        bot = CategoryPreprocess()
        bot.site = self.site
        new_page = bot.determine_type_target(page)
        self.assertIsNone(new_page)

    def test_determine_template_target(self) -> None:
        """Test determining template target."""
        page = pywikibot.Page(self.site, 'Template:Documentation')
        bot = CategoryPreprocess()
        bot.site = self.site
        new_page = bot.determine_template_target(page)
        expected = pywikibot.Page(self.site, 'Template:Documentation/doc')
        self.assertEqual(new_page, expected)
        self.assertEqual(bot.includeonly, ['includeonly'])

        page = pywikibot.Page(self.site, 'Template:Branches of chemistry')
        bot = CategoryPreprocess()
        bot.site = self.site
        new_page = bot.determine_template_target(page)
        expected = pywikibot.Page(self.site, 'Template:Branches of chemistry')
        self.assertEqual(new_page, expected)
        self.assertEqual(bot.includeonly, [])


class TestCategoryArguments(TestCase):

    """Test category script argument handling."""

    net = False

    @patch.object(category.pywikibot, 'handle_args', side_effect=lambda x: x)
    def test_parse_args(self, handle_args) -> None:
        """Test parsing category and generator options."""
        args = (
            'move', '-nodelete', '-person', '-rebuild', '-from:Old_cat',
            '-to:New_cat', '-batch', '-inplace', '-nodelsum', '-append',
            '-overwrite', '-showimages', '-summary:summary', '-match:title',
            '-talkpages', '-recurse:2', '-pagesonly', '-nowb', '-allowsplit',
            '-mvtogether', '-create', '-redirect', '-hist', '-depth:7',
            '-keepsortkey', '-prefix:#', '-always', '-page:Example',
            'unknown',
        )

        settings = category._parse_args(args)

        handle_args.assert_called_once_with(args)
        self.assertEqual(settings.action, 'move')
        self.assertEqual(settings.options, {
            'always': True,
            'from': 'Old cat',
            'prefix': '#',
            'recurse': 2,
            'to': 'New cat',
        })
        expected = {
            'allow_split': True,
            'append': True,
            'batch': True,
            'create_pages': True,
            'delete_empty_cat': False,
            'depth': 7,
            'follow_redirects': True,
            'history': True,
            'inplace': True,
            'keep_sortkey': True,
            'move_together': True,
            'overwrite': True,
            'pagesonly': True,
            'rebuild': True,
            'showimages': True,
            'sort_by_last_name': True,
            'summary': 'summary',
            'talkpages': True,
            'title_regex': 'title',
            'use_deletion_summary': False,
            'wikibase': False,
        }
        for name, value in expected.items():
            with self.subTest(option=name):
                self.assertEqual(getattr(settings, name), value)
        self.assertEqual(settings.generator_args, ['-page:Example'])
        self.assertEqual(settings.unknown, ['unknown'])

        with patch.object(category.pywikibot, 'input', return_value='title'):
            settings = category._parse_args(('listify', '-match', '-recurse'))
        self.assertEqual(settings.title_regex, 'title')
        self.assertIs(settings.options['recurse'], True)

    def test_configure_generator_factory(self) -> None:
        """Test generator option support for category actions."""
        for action, enabled in (
            ('listify', ['namespace']),
            ('move', None),
        ):
            with (
                self.subTest(action=action),
                patch.object(category.pagegenerators,
                             'GeneratorFactory') as factory_class,
            ):
                factory = factory_class.return_value
                factory.handle_args.return_value = ['-unknown']
                settings = category._CategorySettings(
                    action=action, generator_args=['-page:Example'])

                result = category._configure_generator_factory(settings)

                self.assertIs(result, factory)
                factory_class.assert_called_once_with(
                    enabled_options=enabled)
                factory.handle_args.assert_called_once_with(
                    ['-page:Example'])
                self.assertEqual(settings.unknown, ['-unknown'])

        settings = category._CategorySettings(
            action='tree', generator_args=['-page:Example'])
        with patch.object(category.pagegenerators,
                          'GeneratorFactory') as factory_class:
            result = category._configure_generator_factory(settings)
        self.assertIsNone(result)
        factory_class.assert_not_called()
        self.assertEqual(settings.unknown, ['-page:Example'])


class TestCategoryListify(TestCase):

    """Test category list placement without editing a wiki."""

    net = False

    def _listify(self, *args: str, text: str | None = 'Existing') -> Mock:
        """Run listify and return the mock destination page."""
        with (
            patch.object(pywikibot, 'handle_args', side_effect=lambda x: x),
            patch.object(pywikibot, 'Site') as site,
            patch.object(pywikibot, 'Category') as source,
            patch.object(pywikibot, 'Page') as target,
        ):
            site.return_value.namespaces.resolve.return_value = []
            article = Mock()
            article.title.return_value = '[[Hyderabad]]'
            source.return_value.articles.return_value = [article]
            source.return_value.subcategories.return_value = []
            page = target.return_value
            page.exists.return_value = text is not None
            page.text = text or ''
            settings = category._parse_args(
                ('listify', '-from:Cities', '-to:Report', '-summary:Test',
                 *args))
            bot = category._build_listify_bot(settings, Mock(namespaces=[]))
            bot.run()
        return page

    def test_list_placement(self) -> None:
        """Preserve the old page except when explicitly overwriting it."""
        item = '* [[Hyderabad]]\n'
        for option, expected in (
            ('-append', 'Existing\n' + item),
            ('-prepend', item + '\nExisting'),
            ('-overwrite', item),
        ):
            with self.subTest(option=option):
                page = self._listify(option)
                page.put.assert_called_once_with(expected, summary='Test')

    def test_header(self) -> None:
        """Place the heading immediately above the new list."""
        page = self._listify('-prepend', '-header:Telangana')
        page.put.assert_called_once_with(
            '== Telangana ==\n* [[Hyderabad]]\n\nExisting', summary='Test')
        page = self._listify('-append', '-header:3:Cities: India', '-prefix:#')
        page.put.assert_called_once_with(
            'Existing\n=== Cities: India ===\n# [[Hyderabad]]\n',
            summary='Test')

    def test_header_without_placement(self) -> None:
        """A heading alone may create a page but cannot replace one."""
        self._listify('-header:Cities').put.assert_not_called()
        page = self._listify('-header:Cities', text=None)
        page.put.assert_called_once_with(
            '== Cities ==\n* [[Hyderabad]]\n', summary='Test')

    def test_empty_destination(self) -> None:
        """Avoid an extra separator when prepending to an empty page."""
        page = self._listify('-prepend', text='')
        page.put.assert_called_once_with('* [[Hyderabad]]\n', summary='Test')

    @patch.object(pywikibot, 'handle_args', side_effect=lambda x: x)
    def test_invalid_options(self, handle_args) -> None:
        """Reject ambiguous placement and malformed headers before edits."""
        for args in (
            ('-append', '-prepend'), ('-prepend', '-overwrite'),
            ('-append', '-overwrite'), ('-header',), ('-header:3:',),
            ('-header:0:Cities',), ('-header:7:Cities',),
            ('-header:Cities\nOther',),
        ):
            with (
                self.subTest(args=args),
                patch.object(category, 'suggest_help') as help_mock,
                patch.object(category, '_build_bot') as build_bot,
            ):
                category.main('listify', *args)
                help_mock.assert_called_once()
                self.assertIn('additional_text', help_mock.call_args.kwargs)
                build_bot.assert_not_called()


class TestCategoryBotConstruction(TestCase):

    """Test construction of category action bots."""

    net = False

    @patch.object(category, 'CategoryAddBot')
    def test_build_add_bot(self, bot_class) -> None:
        """Test add bot construction and its default generator."""
        generator = object()
        generator_factory = Mock()
        generator_factory.getCombinedGenerator.side_effect = [
            None, generator]
        settings = category._CategorySettings(
            action='add',
            options={'to': 'New'},
            summary='summary',
            sort_by_last_name=True,
            create_pages=True,
            follow_redirects=True,
        )

        result = category._build_add_bot(settings, generator_factory)

        self.assertIs(result, bot_class.return_value)
        self.assertEqual(
            generator_factory.getCombinedGenerator.call_args_list,
            [call(preload=True), call(preload=True)],
        )
        generator_factory.handle_arg.assert_called_once_with('-links')
        bot_class.assert_called_once_with(
            generator,
            newcat='New',
            sort_by_last_name=True,
            create=True,
            comment='summary',
            follow_redirects=True,
        )

    @patch.object(category, 'CategoryMoveRobot')
    @patch.object(category.pywikibot, 'input', return_value='Old')
    def test_build_remove_bot(self, input_mock, bot_class) -> None:
        """Test remove bot construction and its source prompt."""
        generator = object()
        generator_factory = Mock()
        generator_factory.getCombinedGenerator.return_value = generator
        settings = category._CategorySettings(
            action='remove',
            batch=True,
            summary='summary',
            inplace=True,
            delete_empty_cat=False,
            title_regex='title',
            history=True,
            pagesonly=True,
            use_deletion_summary=False,
        )

        result = category._build_remove_bot(settings, generator_factory)

        self.assertIs(result, bot_class.return_value)
        input_mock.assert_called_once_with(
            'Please enter the name of the category that should be removed:')
        bot_class.assert_called_once_with(
            oldcat='Old',
            batch=True,
            comment='summary',
            inplace=True,
            delete_oldcat=False,
            title_regex='title',
            history=True,
            pagesonly=True,
            deletion_comment=False,
            generator=generator,
        )

    @patch.object(category.pywikibot, 'error')
    @patch.object(category.pywikibot, 'input', side_effect=['Old', 'New'])
    def test_resolve_equal_move_categories(
        self,
        input_mock,
        error_mock,
    ) -> None:
        """Test prompting again for equal move categories."""
        settings = category._CategorySettings(
            action='move', options={'from': 'Same', 'to': 'Same'})

        result = category._resolve_move_categories(settings)

        self.assertTrue(result)
        self.assertEqual(settings.options, {'from': 'Old', 'to': 'New'})
        error_mock.assert_called_once_with(
            '-from and -to arguments are equal, please retry.')
        self.assertEqual(input_mock.call_count, 2)

        settings = category._CategorySettings(action='move')
        with patch.object(category.pywikibot, 'input', return_value=''):
            result = category._resolve_move_categories(settings)
        self.assertFalse(result)

    def test_build_move_bot(self) -> None:
        """Test move bot construction."""
        original_class = category.CategoryMoveRobot
        bot = Mock()
        bot_class = Mock(return_value=bot)
        bot_class.DELETION_COMMENT_SAME_AS_EDIT_COMMENT = (
            original_class.DELETION_COMMENT_SAME_AS_EDIT_COMMENT
        )
        bot_class.DELETION_COMMENT_AUTOMATIC = (
            original_class.DELETION_COMMENT_AUTOMATIC
        )
        generator = object()
        generator_factory = Mock()
        generator_factory.getCombinedGenerator.return_value = generator
        settings = category._CategorySettings(
            action='move',
            options={'from': 'Old', 'to': 'New'},
            batch=True,
            summary='summary',
            inplace=True,
            delete_empty_cat=False,
            title_regex='title',
            history=True,
            pagesonly=True,
            wikibase=False,
            allow_split=True,
            move_together=True,
            keep_sortkey=True,
        )

        with patch.object(category, 'CategoryMoveRobot', bot_class):
            result = category._build_move_bot(settings, generator_factory)

            self.assertIs(result, bot)
            bot_class.assert_called_once_with(
                oldcat='Old',
                newcat='New',
                batch=True,
                comment='summary',
                inplace=True,
                delete_oldcat=False,
                title_regex='title',
                history=True,
                pagesonly=True,
                deletion_comment=(
                    original_class.DELETION_COMMENT_SAME_AS_EDIT_COMMENT),
                wikibase=False,
                allow_split=True,
                move_together=True,
                keep_sortkey=True,
                generator=generator,
            )

            bot_class.reset_mock()
            settings.use_deletion_summary = False
            result = category._build_move_bot(settings, generator_factory)

        self.assertIs(result, bot)
        self.assertEqual(
            bot_class.call_args.kwargs['deletion_comment'],
            original_class.DELETION_COMMENT_AUTOMATIC,
        )

    def test_build_bot_dispatch(self) -> None:
        """Test dispatching every category action to its builder."""
        generator_factory = Mock()
        category_database = Mock()
        builder_names = {
            'add': '_build_add_bot',
            'clean': '_build_clean_bot',
            'listify': '_build_listify_bot',
            'move': '_build_move_bot',
            'remove': '_build_remove_bot',
            'tidy': '_build_tidy_bot',
            'tree': '_build_tree_bot',
        }

        for action, builder_name in builder_names.items():
            with (
                self.subTest(action=action),
                patch.object(category, builder_name) as builder,
            ):
                settings = category._CategorySettings(action=action)

                result = category._build_bot(
                    settings, generator_factory, category_database)

                self.assertIs(result, builder.return_value)
                if action == 'tidy':
                    builder.assert_called_once_with(
                        settings, generator_factory, category_database)
                elif action == 'tree':
                    builder.assert_called_once_with(
                        settings, category_database)
                elif action in category._GENERATOR_ACTIONS:
                    builder.assert_called_once_with(
                        settings, generator_factory)
                else:
                    builder.assert_called_once_with(settings)


class TestCategoryMain(TestCase):

    """Test category script orchestration."""

    net = False

    @patch.object(category, '_run_bot')
    @patch.object(category, '_build_bot')
    @patch.object(category, 'CategoryDatabase')
    @patch.object(category, '_configure_generator_factory')
    @patch.object(category, '_parse_args')
    @patch.object(category, 'suggest_help', return_value=False)
    def test_main_runs_bot(
        self,
        suggest_help_mock,
        parse_args,
        configure_generator_factory,
        database_class,
        build_bot,
        run_bot,
    ) -> None:
        """Test valid arguments construct and run the selected bot."""
        args = ('clean', '-always')
        settings = category._CategorySettings(
            action='clean', rebuild=True)
        parse_args.return_value = settings
        generator_factory = configure_generator_factory.return_value
        category_database = database_class.return_value
        bot = build_bot.return_value

        category.main(*args)

        parse_args.assert_called_once_with(args)
        configure_generator_factory.assert_called_once_with(settings)
        suggest_help_mock.assert_called_once_with(
            unknown_parameters=[], missing_action=False)
        database_class.assert_called_once_with(rebuild=True)
        build_bot.assert_called_once_with(
            settings, generator_factory, category_database)
        run_bot.assert_called_once_with(bot, category_database)

    @patch.object(category, '_run_bot')
    @patch.object(category, '_build_bot')
    @patch.object(category, 'CategoryDatabase')
    @patch.object(category, '_configure_generator_factory')
    @patch.object(category, '_parse_args')
    @patch.object(category, 'suggest_help', return_value=True)
    def test_main_stops_after_help(
        self,
        suggest_help_mock,
        parse_args,
        configure_generator_factory,
        database_class,
        build_bot,
        run_bot,
    ) -> None:
        """Test invalid arguments stop before constructing a bot."""
        settings = category._CategorySettings(
            action='clean', unknown=['unknown'])
        parse_args.return_value = settings

        category.main('clean', 'unknown')

        configure_generator_factory.assert_called_once_with(settings)
        suggest_help_mock.assert_called_once_with(
            unknown_parameters=['unknown'], missing_action=False)
        database_class.assert_not_called()
        build_bot.assert_not_called()
        run_bot.assert_not_called()

    @patch.object(category, '_run_bot')
    @patch.object(category, '_build_bot', return_value=None)
    @patch.object(category, 'CategoryDatabase')
    @patch.object(category, '_configure_generator_factory')
    @patch.object(category, '_parse_args')
    @patch.object(category, 'suggest_help', return_value=False)
    def test_main_reports_missing_bot(
        self,
        suggest_help_mock,
        parse_args,
        configure_generator_factory,
        database_class,
        build_bot,
        run_bot,
    ) -> None:
        """Test a failed bot construction is reported to the user."""
        settings = category._CategorySettings(action='move')
        parse_args.return_value = settings
        generator_factory = configure_generator_factory.return_value
        category_database = database_class.return_value

        category.main('move')

        build_bot.assert_called_once_with(
            settings, generator_factory, category_database)
        suggest_help_mock.assert_has_calls([
            call(unknown_parameters=[], missing_action=False),
            call(additional_text=(
                'Unable to create a bot for the move action.')),
        ])
        run_bot.assert_not_called()

    @patch.object(category.pywikibot, 'exception')
    @patch.object(category.pywikibot, 'Site')
    def test_run_bot_error(self, site_class, exception_mock) -> None:
        """Test cleanup when the category bot reports a fatal error."""
        bot = Mock()
        bot.run.side_effect = category.Error('failure')
        category_database = Mock()

        category._run_bot(bot, category_database)

        site_class.return_value.login.assert_called_once_with()
        exception_mock.assert_called_once_with('Fatal error:')
        category_database.dump.assert_called_once_with()


if __name__ == '__main__':
    with suppress(SystemExit):
        unittest.main()
