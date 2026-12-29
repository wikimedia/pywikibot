#!/usr/bin/env python3
#
# (C) Pywikibot team, 2007-2026
#
# Distributed under the terms of the MIT license.
#
"""API test module."""
from __future__ import annotations

import datetime
import types
import unittest
from collections import defaultdict
from contextlib import suppress
from typing import NoReturn
from unittest.mock import MagicMock, patch

import pywikibot.family
import pywikibot.site
from pywikibot.data import api
from pywikibot.exceptions import APIError, NoUsernameError
from pywikibot.throttle import Throttle
from pywikibot.tools import suppress_warnings
from tests.aspects import DefaultSiteTestCase, TestCase
from tests.utils import FakeLoginManager


SET_NAMESPACE_TYPE_MSG = (
    r'int\(\) argument must be a string, a bytes-like object '
    r"or (?:a real number|a number), not '?NoneType'?"
)
SET_NAMESPACE_MODULE = 'module does not support a namespace parameter'


class TestApiFunctions(DefaultSiteTestCase):

    """API Request object test class."""

    @suppress_warnings(r'Request\(\) invoked without a site', RuntimeWarning)
    def testObjectCreation(self) -> None:
        """Test api.Request() constructor with implicit site creation."""
        req = api.Request(parameters={'action': 'test', 'foo': '',
                                      'bar': 'test'})
        self.assertTrue(req)
        self.assertEqual(req.site, self.get_site())


class TestDryApiFunctions(DefaultSiteTestCase):

    """API Request object test class."""

    dry = True

    def testObjectCreation(self) -> None:
        """Test api.Request() constructor."""
        mysite = self.get_site()
        req = api.Request(site=mysite, parameters={'action': 'test', 'foo': '',
                                                   'bar': 'test'})
        self.assertTrue(req)
        self.assertEqual(req.site, mysite)
        self.assertIn('foo', req._params)
        self.assertEqual(req['bar'], ['test'])
        # test item assignment
        req['one'] = '1'
        self.assertEqual(req._params['one'], ['1'])
        # test compliance with dict interface
        # req.keys() should contain 'action', 'foo', 'bar', 'one'
        self.assertLength(req.keys(), 4)
        self.assertIn('test', req._encoded_items().values())
        for item in req.items():
            self.assertLength(item, 2)

    def test_oauth_get(self) -> None:
        """OAuth permits GET unless a global header forces form encoding."""
        params = {'action': 'query', 'meta': 'userinfo'}
        req = api.Request(site=self.site, parameters=params)
        auth = {self.site.hostname(): ('consumer', 'secret', 'access', 'key')}
        headers: dict[str, str] = {}
        form = 'application/x-www-form-urlencoded'
        with (
            patch.object(pywikibot.config, 'authenticate', auth),
            patch.object(pywikibot.config, 'extra_headers', headers),
            patch.dict('pywikibot.comms.http.session.headers',
                       clear=True) as session_headers,
        ):
            self.assertTrue(req._use_get())
            headers['content-type'] = form
            self.assertFalse(req._use_get())
            headers.clear()
            session_headers['Content-Type'] = form
            self.assertFalse(req._use_get())
            headers['content-type'] = 'application/json'
            self.assertTrue(req._use_get())

    def test_wait_context(self) -> None:
        """Test passing request context to the timeout exception."""
        uri = 'https://yo.wikipedia.org/w/api.php'
        req = api.Request(site=self.site, parameters={'action': 'query'},
                          max_retries=0)
        req.last_error = {'code': 'error', 'info': 'error'}

        with self.assertRaisesRegex(
            pywikibot.exceptions.ApiTimeoutError,
            r'Maximum retries attempted without success\.',
        ) as cm:
            req.wait(site=self.site, uri=uri)

        self.assertIs(cm.exception.site, self.site)
        self.assertEqual(cm.exception.uri, uri)
        self.assertEqual(req.last_error, {'code': None, 'info': None})

    @suppress_warnings(
        'Instead of using kwargs |Both kwargs and parameters are set',
        DeprecationWarning)
    def test_mixed_mode(self) -> None:
        """Test using parameters with kwargs."""
        req1 = api.Request(site=self.site, action='test', parameters='foo')
        self.assertIn('parameters', req1._params)

        req2 = api.Request(site=self.site, parameters={'action': 'test',
                                                       'parameters': 'foo'})
        self.assertEqual(req2['parameters'], ['foo'])
        self.assertEqual(req1._params, req2._params)


class TestParamInfo(DefaultSiteTestCase):

    """Test ParamInfo."""

    def test_init(self) -> None:
        """Test common initialization."""
        site = self.get_site()
        pi = api.ParamInfo(site)
        self.assertIsEmpty(pi)
        pi._init()

        self.assertIn('main', pi._paraminfo)
        self.assertIn('paraminfo', pi._paraminfo)
        self.assertLength(pi, pi._preloaded_modules)

        self.assertIn('info', pi.query_modules)
        self.assertIn('login', pi._action_modules)

    def test_init_query_first(self) -> None:
        """Test init where it first adds query and then main."""
        pi = api.ParamInfo(self.site, {'query', 'main'})
        self.assertIsEmpty(pi)
        pi._init()
        self.assertIn('main', pi._paraminfo)
        self.assertIn('query', pi._paraminfo)

    def test_init_pageset(self) -> None:
        """Test initializing with deprecated pageset."""
        site = self.get_site()
        self.assertNotIn('query', api.ParamInfo.init_modules)
        pi = api.ParamInfo(site, {'pageset'})
        self.assertNotIn('query', api.ParamInfo.init_modules)
        self.assertIsEmpty(pi)
        pi._init()

        self.assertIn('main', pi._paraminfo)
        self.assertIn('paraminfo', pi._paraminfo)
        self.assertNotIn('pageset', pi._paraminfo)
        self.assertIn('query', pi._paraminfo)
        self.assertLength(pi, 3)
        self.assertLength(pi._preloaded_modules, 4)
        with self.assertRaisesRegex(ValueError,
                                    "paraminfo for 'pageset' not loaded"):
            pi.parameter('pageset', 'generator')

    def test_generators(self) -> None:
        """Test requesting the generator parameter."""
        site = self.get_site()
        pi = api.ParamInfo(site, {'query'})
        self.assertIsEmpty(pi)
        pi._init()

        self.assertIn('main', pi._paraminfo)
        self.assertIn('paraminfo', pi._paraminfo)
        self.assertIn('query', pi._paraminfo)

        query_generators_param = pi.parameter('query', 'generator')
        self.assertIn('submodules', query_generators_param)
        self.assertEqual(query_generators_param['submoduleparamprefix'], 'g')
        for submodule, query in query_generators_param['submodules'].items():
            self.assertEqual('query+' + submodule, query)

    def test_with_module_info(self) -> None:
        """Test requesting the module info."""
        site = self.get_site()
        pi = api.ParamInfo(site)
        self.assertIsEmpty(pi)
        pi.fetch(['info'])
        self.assertIn('query+info', pi._paraminfo)

        self.assertIn('main', pi._paraminfo)
        self.assertIn('paraminfo', pi._paraminfo)
        self.assertLength(pi, 1 + len(pi._preloaded_modules))

        self.assertEqual(pi['info']['prefix'], 'in')

        param = pi.parameter('info', 'prop')
        self.assertIsInstance(param, dict)

        self.assertEqual(param['name'], 'prop')
        self.assertNotIn('deprecated', param)

        self.assertIsInstance(param['type'], list)

        self.assertIn('protection', param['type'])

    def test_with_module_revisions(self) -> None:
        """Test requesting the module revisions."""
        site = self.get_site()
        pi = api.ParamInfo(site)
        self.assertIsEmpty(pi)
        pi.fetch(['revisions'])
        self.assertIn('query+revisions', pi._paraminfo)

        self.assertIn('main', pi._paraminfo)
        self.assertIn('paraminfo', pi._paraminfo)
        self.assertLength(pi, 1 + len(pi._preloaded_modules))

        self.assertEqual(pi['revisions']['prefix'], 'rv')

        param = pi.parameter('revisions', 'prop')
        self.assertIsInstance(param, dict)

        self.assertEqual(param['name'], 'prop')
        self.assertNotIn('deprecated', param)

        self.assertIsInstance(param['type'], list)

        self.assertIn('user', param['type'])

    def test_multiple_modules(self) -> None:
        """Test requesting multiple modules in one fetch."""
        site = self.get_site()
        pi = api.ParamInfo(site)
        self.assertIsEmpty(pi)
        pi.fetch(['info', 'revisions'])
        self.assertIn('query+info', pi._paraminfo)
        self.assertIn('query+revisions', pi._paraminfo)

        self.assertIn('main', pi._paraminfo)
        self.assertIn('paraminfo', pi._paraminfo)

        self.assertLength(pi, 2 + len(pi._preloaded_modules))

    def test_with_invalid_module(self) -> None:
        """Test requesting different kind of invalid modules."""
        site = self.get_site()
        pi = api.ParamInfo(site)
        self.assertIsEmpty(pi)

        with patch.object(pywikibot, 'warning') as w:
            pi.fetch('foobar')
            with self.assertRaisesRegex(KeyError, r"^'query\+foobar'$"):
                pi.__getitem__('foobar')
            with self.assertRaisesRegex(KeyError, r"^'foobar\+foobar'$"):
                pi.__getitem__('foobar+foobar')
        # The warning message may be different with older MW versions.
        self.assertIn('API warning (paraminfo): ',
                      w.call_args.args[0] % w.call_args.args[1:])

        self.assertNotIn('foobar', pi._paraminfo)
        self.assertIn('main', pi._paraminfo)
        self.assertIn('paraminfo', pi._paraminfo)

        self.assertLength(pi, pi._preloaded_modules)

    def test_submodules(self) -> None:
        """Test another module apart from query having submodules."""
        pi = api.ParamInfo(self.site)
        self.assertFalse(pi._modules)
        pi.fetch(['query'])
        self.assertIn('query', pi._modules)
        self.assertIsInstance(pi._modules['query'], set)
        self.assertIn('revisions', pi._modules['query'])
        self.assertEqual(pi.submodules('query'), pi.query_modules)
        for mod in pi.submodules('query', True):
            self.assertEqual(mod[:6], 'query+')
            self.assertEqual(mod[6:], pi[mod]['name'])
            self.assertEqual(mod, pi[mod]['path'])

        with (
            patch.object(pywikibot, 'warning') as w,
            self.assertRaises(KeyError)
        ):
            pi.__getitem__('query+foobar')

        self.assertIn('API warning (paraminfo): ',
                      w.call_args.args[0] % w.call_args.args[1:])

        with self.assertRaises(KeyError):
            pi.submodules('edit')

    def test_module_paths(self) -> None:
        """Test module paths use the complete paths."""
        pi = api.ParamInfo(self.site)
        self.assertIn('help', pi.module_paths)
        self.assertNotIn('revisions', pi.module_paths)
        self.assertIn('query+revisions', pi.module_paths)
        self.assertNotIn('allpages', pi.module_paths)
        self.assertIn('query+allpages', pi.module_paths)

    def test_prefix_map(self) -> None:
        """Test module prefixes use the path."""
        pi = api.ParamInfo(self.site)
        self.assertIn('query+revisions', pi.prefix_map)
        self.assertIn('login', pi.prefix_map)
        self.assertIn('query+allpages', pi.prefix_map)
        for mod in pi.prefix_map:
            self.assertEqual(mod, pi[mod]['path'])

    def test_attributes(self) -> None:
        """Test attributes method."""
        pi = api.ParamInfo(self.site)
        attributes = pi.attributes('mustbeposted')
        self.assertIn('edit', attributes)
        for mod, value in attributes.items():
            self.assertEqual(mod, pi[mod]['path'])
            self.assertEqual(value, '')


class TestParaminfoModules(DefaultSiteTestCase):

    """Test loading all paraminfo modules."""

    def test_action_modules(self) -> None:
        """Test loading all action modules."""
        self.site._paraminfo.fetch(self.site._paraminfo.action_modules)

    def test_query_modules(self) -> None:
        """Test loading all query modules."""
        self.site._paraminfo.fetch(self.site._paraminfo.query_modules)


class TestOptionSet(TestCase):

    """OptionSet class test class."""

    family = 'wikipedia'
    code = 'en'

    def test_non_lazy_load(self) -> None:
        """Test OptionSet with initialised site."""
        options = api.OptionSet(self.get_site(), 'recentchanges', 'show')
        with self.assertRaisesRegex(KeyError, 'Invalid name "invalid_name"'):
            options.__setitem__('invalid_name', True)
        with self.assertRaisesRegex(KeyError, 'Invalid name "invalid_name"'):
            _ = options['invalid_name']
        self.assertNotIn('invalid_name', options)
        self.assertIsNone(options['anon'])
        with self.assertRaisesRegex(
                ValueError, 'Invalid value "invalid_value"'):
            options.__setitem__('anon', 'invalid_value')
        options['anon'] = True
        self.assertCountEqual(['anon'], options._enabled)
        self.assertEqual(set(), options._disabled)
        self.assertLength(options, 1)
        self.assertEqual(['anon'], list(options))
        self.assertEqual(['anon'], list(options.api_iter()))
        options['bot'] = False
        self.assertCountEqual(['anon'], options._enabled)
        self.assertCountEqual(['bot'], options._disabled)
        self.assertLength(options, 2)
        self.assertEqual(['anon', 'bot'], list(options))
        self.assertEqual(['anon', '!bot'], list(options.api_iter()))
        options.clear()
        self.assertEqual(set(), options._enabled)
        self.assertEqual(set(), options._disabled)
        self.assertIsEmpty(options)
        self.assertEqual([], list(options))
        self.assertEqual([], list(options.api_iter()))

    def test_lazy_load(self) -> None:
        """Test OptionSet with delayed site initialisation."""
        options = api.OptionSet()
        options['invalid_name'] = True
        options['anon'] = True
        self.assertIn('invalid_name', options._enabled)
        self.assertLength(options, 2)
        with self.assertRaisesRegex(
                KeyError,
                r'OptionSet already contains invalid name\(s\) "invalid_name"'
        ):
            options._set_site(self.get_site(), 'recentchanges', 'show')
        self.assertLength(options, 2)
        options._set_site(self.get_site(), 'recentchanges', 'show',
                          clear_invalid=True)
        self.assertLength(options, 1)
        with self.assertRaisesRegex(
                TypeError, 'The site cannot be set multiple times.'):
            options._set_site(self.get_site(), 'recentchanges', 'show')


class TestDryOptionSet(DefaultSiteTestCase):

    """OptionSet class test class."""

    dry = True

    def test_mutable_mapping(self) -> None:
        """Test keys, values and items from MutableMapping."""
        options = api.OptionSet()
        options['a'] = True
        options['b'] = False
        options['c'] = None
        self.assertTrue(options['a'])
        self.assertFalse(options['b'])
        self.assertIsNone(options['c'])
        self.assertIsNone(options['unset'])
        self.assertIsNone(options.get('unset', False))
        self.assertCountEqual(['a', 'b'], list(options.keys()))
        self.assertCountEqual([True, False], list(options.values()))
        self.assertEqual(set(), set(options.values()) - {True, False})
        self.assertCountEqual([('a', True), ('b', False)],
                              list(options.items()))

    def test_site_validation_getitem_and_clear(self) -> None:
        """Test validation in __getitem__, __setitem__(None), and clear."""
        site = self.get_site()
        param_data = {
            'type': ['both', '!both', 'only_enable', '!only_disable']
        }
        with patch.object(site._paraminfo, 'parameter',
                          return_value=param_data):
            options = api.OptionSet(site, 'recentchanges', 'show')

        self.assertIsNone(options['both'])
        self.assertIsNone(options['only_enable'])
        self.assertIsNone(options['only_disable'])
        with self.assertRaisesRegex(KeyError, 'Invalid name "invalid_name"'):
            _ = options['invalid_name']
        self.assertNotIn('invalid_name', options)
        self.assertEqual(options.get('invalid_name', 'fallback'), 'fallback')

        options['only_enable'] = True
        options['only_disable'] = False
        self.assertTrue(options['only_enable'])
        self.assertFalse(options['only_disable'])

        del options['only_enable']
        self.assertIsNone(options['only_enable'])
        options['only_disable'] = None
        self.assertIsNone(options['only_disable'])

        options['only_enable'] = True
        options['only_disable'] = False
        options['both'] = True
        options.clear()
        self.assertIsEmpty(options)

        with self.assertRaisesRegex(KeyError, 'Invalid name "invalid_name"'):
            options['invalid_name'] = None
        with self.assertRaisesRegex(KeyError, 'Invalid name "invalid_name"'):
            del options['invalid_name']


class TestDryPageGenerator(TestCase):

    """Dry API PageGenerator object test class."""

    family = 'wikipedia'
    code = 'en'

    dry = True

    # api.py sorts 'pages' using the string key, which is not a
    # numeric comparison.
    titles = ('Broadcaster (definition)', 'Wiktionary', 'Broadcaster.com',
              'Wikipedia:Disambiguation')

    def setUp(self) -> None:
        """Set up test case."""
        super().setUp()
        mysite = self.get_site()
        self.gen = api.PageGenerator(site=mysite,
                                     generator='links',
                                     parameters={'titles': "User:R'n'B"})
        # following test data is copied from an actual api.php response,
        # but that query no longer matches this dataset.
        # http://en.wikipedia.org/w/api.php?action=query&generator=links&titles=User:R%27n%27B
        self.gen.request.submit = types.MethodType(lambda self: {
            'query': {'pages': {'296589': {'pageid': 296589,
                                           'ns': 0,
                                           'title': 'Broadcaster.com'
                                           },
                                '13918157': {'pageid': 13918157,
                                             'ns': 0,
                                             'title': 'Broadcaster '
                                                      '(definition)'
                                             },
                                '156658': {'pageid': 156658,
                                           'ns': 0,
                                           'title': 'Wiktionary'
                                           },
                                '47757': {'pageid': 47757,
                                          'ns': 4,
                                          'title': 'Wikipedia:Disambiguation'
                                          }
                                }
                      }
        }, self.gen.request)

        # On a dry site, the namespace objects only have canonical names.
        # Add custom_name for this site namespace, to match the live site.
        if 'Wikipedia' not in self.site.namespaces:
            self.site.namespaces[4].custom_name = 'Wikipedia'
            self.site.namespaces._namespace_names['wikipedia'] = (
                self.site.namespaces[4])

    def test_results(self) -> None:
        """Test that PageGenerator yields pages with expected attributes."""
        self.assertPageTitlesEqual(self.gen, self.titles)

    def test_initial_limit(self) -> None:
        """Test the default limit."""
        self.assertIsNone(self.gen.limit)  # limit is initially None

    def test_set_limit_as_number(self) -> None:
        """Test setting the limit using an int."""
        for i in range(-2, 4):
            self.gen.set_maximum_items(i)
            self.assertEqual(self.gen.limit, i)

    def test_set_limit_as_string(self) -> None:
        """Test setting the limit using an int cast into a string."""
        for i in range(-2, 4):
            self.gen.set_maximum_items(str(i))
            self.assertEqual(self.gen.limit, i)

    def test_set_limit_not_number(self) -> None:
        """Test setting the limit to not a number."""
        with self.assertRaisesRegex(
                ValueError,
                r"invalid literal for int\(\) with base 10: 'test'"):
            self.gen.set_maximum_items('test')

    def test_limit_range(self) -> None:
        """Test that PageGenerator yields the requested amount of pages."""
        for i in range(1, 6):
            with self.subTest(amount=i):
                self.gen.set_maximum_items(i)
                self.assertPageTitlesEqual(self.gen, self.titles[:i])
                self.gen.restart()

    def test_limit_zero(self) -> None:
        """Test that a limit of zero is the same as limit None."""
        self.gen.set_maximum_items(0)
        self.assertPageTitlesEqual(self.gen, self.titles)

    def test_limit_omit(self) -> None:
        """Test that limit omitted is the same as limit None."""
        self.gen.set_maximum_items(-1)
        self.assertPageTitlesEqual(self.gen, self.titles)

    def test_namespace(self) -> None:
        """Test PageGenerator set_namespace."""
        for namespace in (0, 1, None):
            with (
                self.subTest(namespace=namespace),
                self.assertRaisesRegex(TypeError, SET_NAMESPACE_MODULE)
            ):
                self.gen.set_namespace(namespace)


class TestPropertyGenerator(TestCase):

    """API PropertyGenerator object test class."""

    family = 'wikipedia'
    code = 'en'

    def test_info(self) -> None:
        """Test PropertyGenerator with prop 'info'."""
        mainpage = self.get_mainpage()
        links = list(self.site.pagelinks(mainpage, total=10))
        titles = [link.title(with_section=False) for link in links]
        gen = api.PropertyGenerator(site=self.site,
                                    prop='info',
                                    parameters={'titles': '|'.join(titles)})

        count = 0
        for count, pagedata in enumerate(gen, start=1):
            self.assertIsInstance(pagedata, dict)
            self.assertIn('pageid', pagedata)
            self.assertIn('lastrevid', pagedata)
        self.assertLength(links, count)

    def test_one_continuation(self) -> None:
        """Test PropertyGenerator with prop 'revisions'."""
        mainpage = self.get_mainpage()
        links = list(self.site.pagelinks(mainpage, total=10))
        titles = [link.title(with_section=False) for link in links]
        gen = api.PropertyGenerator(site=self.site,
                                    prop='revisions',
                                    parameters={'titles': '|'.join(titles)})
        gen.set_maximum_items(-1)  # suppress use of "rvlimit" parameter

        count = 0
        for count, pagedata in enumerate(gen, start=1):
            self.assertIsInstance(pagedata, dict)
            self.assertIn('pageid', pagedata)
            self.assertIn('revisions', pagedata)
            self.assertIn('revid', pagedata['revisions'][0])
        self.assertLength(links, count)

    def test_two_continuations(self) -> None:
        """Test PropertyGenerator with prop 'revisions' and 'coordinates'."""
        mainpage = self.get_mainpage()
        links = list(self.site.pagelinks(mainpage, total=10))
        titles = [link.title(with_section=False) for link in links]
        gen = api.PropertyGenerator(site=self.site,
                                    prop='revisions|coordinates',
                                    parameters={'titles': '|'.join(titles)})
        gen.set_maximum_items(-1)  # suppress use of "rvlimit" parameter

        count = 0
        for count, pagedata in enumerate(gen, start=1):
            self.assertIsInstance(pagedata, dict)
            self.assertIn('pageid', pagedata)
            self.assertIn('revisions', pagedata)
            self.assertIn('revid', pagedata['revisions'][0])
        self.assertLength(links, count)

    def test_many_continuations_limited(self) -> None:
        """Test PropertyGenerator with many limited props."""
        mainpage = self.get_mainpage()
        links = list(self.site.pagelinks(mainpage, total=30))
        titles = [link.title(with_section=False) for link in links]
        params = {
            'rvprop': 'ids|flags|timestamp|user|comment|content',
            'rvslots': 'main',
            'titles': '|'.join(titles),
        }

        gen = api.PropertyGenerator(
            site=self.site,
            prop='revisions|info|categoryinfo|langlinks|templates',
            parameters=params
        )

        # An APIError is raised if set_maximum_items is not called.
        gen.set_maximum_items(-1)  # suppress use of "rvlimit" parameter
        # Force the generator into continuation mode
        gen.set_query_increment(5)

        count = 0
        for count, pagedata in enumerate(gen, start=1):
            self.assertIsInstance(pagedata, dict)
            if 'missing' in pagedata:
                self.assertNotIn('pageid', pagedata)  # pragma: no cover
            else:
                self.assertIn('pageid', pagedata)
        self.assertLength(links, count)

    def test_two_continuations_limited(self) -> None:
        """Test PropertyGenerator with many limited props and continuations."""
        total = 20
        increment = total // 4
        mainpage = self.get_mainpage()
        links = tuple(self.site.pagelinks(mainpage, total=total))
        titles = (link.title(with_section=False) for link in links)
        gen = api.PropertyGenerator(
            site=self.site,
            prop='info|categoryinfo|langlinks|templates',
            parameters={'titles': '|'.join(titles)})
        # Force the generator into continuation mode
        gen.set_query_increment(increment)

        count = 0
        for count, pagedata in enumerate(gen, start=1):
            self.assertIsInstance(pagedata, dict)
            if 'missing' in pagedata:
                self.assertNotIn('pageid', pagedata)  # pragma: no cover
            else:
                self.assertIn('pageid', pagedata)
        self.assertLength(links, count)
        self.assertGreaterEqual(total, count)
        # ensure we have enough continuations
        self.assertGreater(count, total // 2 + 1)


class TestDryQueryGeneratorNamespaceParam(TestCase):

    """Test setting of namespace param with ListGenerator.

    Generators with different characteristics are used. site._paraminfo
    is not always faithful to API, but serves the purpose here.
    """

    family = 'wikipedia'
    code = 'en'

    dry = True

    def setUp(self) -> None:
        """Set up test case."""
        super().setUp()
        self.site = self.get_site()
        self.site._paraminfo['query+querypage'] = {
            'prefix': 'qp',
            'limit': {'max': 10},
        }
        self.site._paraminfo['query+allpages'] = {
            'prefix': 'ap',
            'limit': {'max': 10},
            'namespace': {'multi': True}
        }
        self.site._paraminfo['query+links'] = {
            'prefix': 'pl',
        }

    def test_namespace_for_module_with_no_limit(self) -> None:
        """Test PageGenerator set_namespace."""
        self.gen = api.PageGenerator(site=self.site,
                                     generator='links',
                                     parameters={'titles': 'test'})
        for namespace in (0, 1, None):
            with (
                self.subTest(namespace=namespace),
                self.assertRaisesRegex(TypeError, SET_NAMESPACE_MODULE)
            ):
                self.gen.set_namespace(namespace)

    def test_namespace_param_is_not_settable(self) -> None:
        """Test ListGenerator support_namespace."""
        self.gen = api.ListGenerator(listaction='querypage', site=self.site)
        self.assertFalse(self.gen.support_namespace())
        with self.assertRaisesRegex(TypeError, SET_NAMESPACE_MODULE):
            self.gen.set_namespace([0, 1])

    def test_namespace_none(self) -> None:
        """Test ListGenerator set_namespace with None."""
        self.gen = api.ListGenerator(listaction='allpages', site=self.site)
        with self.assertRaisesRegex(TypeError, SET_NAMESPACE_TYPE_MSG):
            self.gen.set_namespace(None)

    def test_namespace_multi(self) -> None:
        """Test ListGenerator set_namespace when multi."""
        self.gen = api.ListGenerator(listaction='allpages', site=self.site)
        self.assertTrue(self.gen.support_namespace())
        self.assertIsNone(self.gen.set_namespace([0, 1]))

    def test_namespace_resolve_failed(self) -> None:
        """Test ListGenerator set_namespace when resolve fails."""
        self.gen = api.ListGenerator(listaction='allpages', site=self.site)
        self.assertTrue(self.gen.support_namespace())
        with self.assertRaisesRegex(KeyError, '10000'):
            self.gen.set_namespace(10000)


class TestDryListGenerator(TestCase):

    """Test ListGenerator."""

    family = 'wikipedia'
    code = 'en'

    dry = True

    def setUp(self) -> None:
        """Set up test case."""
        super().setUp()
        mysite = self.get_site()
        mysite._paraminfo['query+allpages'] = {
            'prefix': 'ap',
            'limit': {'max': 10},
            'namespace': {'multi': True}
        }
        self.gen = api.ListGenerator(listaction='allpages', site=mysite)

    def test_namespace_none(self) -> None:
        """Test ListGenerator set_namespace with None."""
        with self.assertRaisesRegex(TypeError, SET_NAMESPACE_TYPE_MSG):
            self.gen.set_namespace(None)

    def test_namespace_zero(self) -> None:
        """Test ListGenerator set_namespace with 0."""
        self.assertIsNone(self.gen.set_namespace(0))


class TestCachedRequest(DefaultSiteTestCase):

    """Test API Request caching.

    This test class does not use the forced test caching.
    """

    cached = False

    def test_normal_use(self) -> None:
        """Test the caching of CachedRequest with an ordinary request."""
        mysite = self.get_site()
        mainpage = self.get_mainpage()
        # Run the cached query three times to ensure the
        # data returned is equal, and the last two have
        # the same cache time.
        params = {'action': 'query',
                  'prop': 'info',
                  'titles': mainpage.title(),
                  }
        req1 = api.CachedRequest(datetime.timedelta(minutes=10),
                                 site=mysite, parameters=params)
        data1 = req1.submit()
        req2 = api.CachedRequest(datetime.timedelta(minutes=10),
                                 site=mysite, parameters=params)
        data2 = req2.submit()
        req3 = api.CachedRequest(datetime.timedelta(minutes=10),
                                 site=mysite, parameters=params)
        data3 = req3.submit()
        self.assertEqual(data1, data2)
        self.assertEqual(data2, data3)
        self.assertIsNotNone(req2._cachetime)
        self.assertIsNotNone(req3._cachetime)
        self.assertEqual(req2._cachetime, req3._cachetime)

    def test_internals(self) -> None:
        """Test the caching of CachedRequest by faking a unique request."""
        mysite = self.get_site()
        # Run tests on a missing page unique to this test run so it can
        # not be cached the first request, but will be cached after.
        now = pywikibot.time.Timestamp.nowutc()
        params = {
            'action': 'query',
            'prop': 'info',
            'titles': 'TestCachedRequest_test_internals ' + str(now),
        }
        req = api.CachedRequest(datetime.timedelta(minutes=10),
                                site=mysite, parameters=params)
        rv = req._load_cache()
        self.assertFalse(rv)
        self.assertIsNone(req._data)
        self.assertIsNone(req._cachetime)

        data = req.submit()

        self.assertIsNotNone(req._data)
        self.assertIsNone(req._cachetime)

        rv = req._load_cache()

        self.assertTrue(rv)
        self.assertIsNotNone(req._data)
        self.assertIsNotNone(req._cachetime)
        self.assertIsNotNone(req._cachetime.tzinfo)
        self.assertEqual(req._cachetime.tzinfo, datetime.timezone.utc)
        self.assertGreater(req._cachetime, now)
        self.assertEqual(req._data, data)


class TestLazyLoginBase(TestCase):

    """Test that it tries to login when read API access is denied.

    Because there is no such family configured it creates an AutoFamily
    and BaseSite on its own. It's testing against steward.wikimedia.org.

    These tests are split into two subclasses as only the first failed
    login behaves as expected. All subsequent logins will raise an
    APIError, making it impossible to test two scenarios with the same
    APISite object.
    """

    hostname = 'steward.wikimedia.org'

    @classmethod
    def setUpClass(cls) -> None:
        """Set up steward Family."""
        super().setUpClass()
        fam = pywikibot.family.AutoFamily(
            'steward', 'https://steward.wikimedia.org/w/api.php')
        cls.site = pywikibot.site.APISite('steward', fam)


class TestLazyLoginNotExistUsername(TestLazyLoginBase):

    """Test missing username."""

    # FIXME: due to limitations of LoginManager, it will ask the user
    # for a password even if the username does not exist, and even if
    # pywikibot is not connected to a tty. T100964

    def setUp(self) -> None:
        """Patch the LoginManager to avoid UI interaction."""
        super().setUp()
        self.orig_login_manager = pywikibot.login.ClientLoginManager
        pywikibot.login.ClientLoginManager = FakeLoginManager

    def tearDown(self) -> None:
        """Restore the original LoginManager."""
        pywikibot.login.ClientLoginManager = self.orig_login_manager
        super().tearDown()

    @patch.object(pywikibot, 'info')
    @patch.object(pywikibot, 'warning')
    def test_access_denied_notexist_username(self, warning, info) -> None:
        """Test the query with a username which does not exist."""
        self.site._username = 'Not registered username'
        req = api.Request(site=self.site, parameters={'action': 'query'})
        with self.assertRaises(NoUsernameError):
            req.submit()
        # FIXME: T100965
        with self.assertRaises(APIError):
            req.submit()
        warning.assert_called_with(
            'API error %s: %s', 'readapidenied',
            'You need read permission to use this module.')
        self.assertIn(
            'Logging in to steward:steward as ',
            info.call_args.args[0] % info.call_args.args[1:])


class TestLazyLoginNoUsername(TestLazyLoginBase):

    """Test no username."""

    @patch.object(pywikibot, 'warning')
    @patch.object(pywikibot.config, 'usernames', defaultdict(dict))
    def test_access_denied_no_username(self, warning) -> None:
        """Test the query without a username."""
        self.site._username = None
        req = api.Request(site=self.site, parameters={'action': 'query'})
        with self.assertRaises(NoUsernameError):
            req.submit()
        # FIXME: T100965
        with self.assertRaises(APIError):
            req.submit()
        warning.assert_called_with(
            'API error %s: %s', 'readapidenied',
            'You need read permission to use this module.')


class TestUrlEncoding(TestCase):

    """Test encode_url() function."""

    net = False

    def test_url_encoding_from_list(self) -> None:
        """Test moving 'token' parameters from a list to the end."""
        query = [('action', 'edit'), ('token', 'a'), ('supertoken', 'b'),
                 ('text', 'text')]
        original_query = query[:]
        expect = 'action=edit&text=text&token=a&supertoken=b'
        result = api.encode_url(query)
        self.assertEqual(result, expect)
        self.assertIsInstance(result, str)
        self.assertEqual(query, original_query)

    def test_url_encoding_from_tuple(self) -> None:
        """Test moving 'token' parameters from a tuple to the end."""
        query = (('action', 'edit'), ('token', 'a'), ('text', 'text'))
        expect = 'action=edit&text=text&token=a'
        result = api.encode_url(query)
        self.assertEqual(result, expect)
        self.assertIsInstance(result, str)

    def test_url_encoding_from_dict(self) -> None:
        """Test moving 'token' parameters from a dict to the end."""
        # do not add other keys because dictionary is not deterministic
        query = {'supertoken': 'b', 'text': 'text'}
        expect = 'text=text&supertoken=b'
        result = api.encode_url(query)
        self.assertEqual(result, expect)
        self.assertIsInstance(result, str)

    def test_url_encoding_from_unicode(self) -> None:
        """Test encoding unicode values."""
        query = {'token': 'токен'}
        expect = 'token=%D1%82%D0%BE%D0%BA%D0%B5%D0%BD'
        result = api.encode_url(query)
        self.assertEqual(result, expect)
        self.assertIsInstance(result, str)

    def test_url_encoding_from_str(self) -> None:
        """Test encoding str values."""
        query = {'token': 'test\xe2\x80\x94test'}
        expect = 'token=test%C3%A2%C2%80%C2%94test'
        result = api.encode_url(query)
        self.assertEqual(result, expect)
        self.assertIsInstance(result, str)

    def test_moving_special_tokens(self) -> None:
        """Test moving wpEditToken to the very end."""
        query = {'wpEditToken': 'c', 'token': 'b', 'text': 'a'}
        expect = 'text=a&token=b&wpEditToken=c'
        result = api.encode_url(query)
        self.assertEqual(result, expect)
        self.assertIsInstance(result, str)


class DummyThrottle(Throttle):

    """Dummy Throttle class."""

    def lag(self, lag) -> NoReturn:
        """Override lag method, save the lag value and exit the api loop."""
        self._lagvalue = lag  # save the lag value
        raise SystemExit  # exit the api loop


class TestLagpattern(DefaultSiteTestCase):

    """Test the lag pattern."""

    cached = False

    def test_valid_lagpattern(self) -> None:
        """Test whether api lagpattern is valid."""
        mysite = self.get_site()
        if ('dbrepllag' not in mysite.siteinfo
                or mysite.siteinfo['dbrepllag'][0]['lag'] == -1):
            self.skipTest(
                f'{mysite} is not running on a replicated database cluster.'
            )
        mythrottle = DummyThrottle(mysite)
        mysite._throttle = mythrottle
        params = {'action': 'query',
                  'titles': self.get_mainpage().title(),
                  'maxlag': -1}
        req = api.Request(site=mysite, parameters=params)
        try:
            req.submit()
        except SystemExit:
            pass  # expected exception from DummyThrottle instance
        except APIError:  # pragma: no cover
            pywikibot.warning(
                'Wrong api lagpattern regex, cannot retrieve lag value')
            raise
        self.assertIsInstance(mythrottle._lagvalue, (int, float))
        self.assertGreaterEqual(mythrottle._lagvalue, 0)
        self.assertIsInstance(mythrottle.retry_after, int)
        self.assertGreaterEqual(mythrottle.retry_after, 0)

    def test_individual_patterns(self) -> None:
        """Test api lagpattern with example patterns."""
        patterns = {
            'Waiting for 10.64.32.115: 0.14024019241333 seconds lagged':
                0.14024019241333,
            'Waiting for hostname: 5 seconds lagged': 5,
            'Waiting for 127.0.0.1: 1.7 seconds lagged': 1.7
        }
        for info, time in patterns.items():
            lag = api._requests.lagpattern.search(info)
            self.assertIsNotNone(lag)
            self.assertEqual(float(lag['lag']), time)


class TestRequestRedaction(DefaultSiteTestCase):

    """Test redaction of sensitive data in API request logging."""

    dry = True

    SECRET_PW = 'dummy-pw-value'
    SECRET_TOK = 'dummy-tok-value'
    SECRET_RETYPE = 'dummy-retype-value'
    SECRET_OATH = 'dummy-oath-value'
    SECRET_CLIENT = 'dummy-client-secret-value'
    SECRET_COOKIE = 'sessionid=dummy-cookie-value'
    SECRET_AUTH = 'Bearer dummy-auth-value'
    SECRET_PROXY = 'Basic dummy-proxy-value'
    SECRET_APIKEY = 'dummy-apikey-value'

    def _make_request(self, **extra: str) -> api.Request:
        """Create a dry API Request containing dummy sensitive params."""
        params = {
            'action': 'login',
            'lgname': 'ExampleUser',
            'lgpassword': self.SECRET_PW,
            'lgtoken': self.SECRET_TOK,
            'retype': self.SECRET_RETYPE,
            'oath_token': self.SECRET_OATH,
            'client_secret': self.SECRET_CLIENT,
            **extra,
        }
        return api.Request(site=self.get_site(), parameters=params)

    def _assert_no_secrets(self, text: str) -> None:
        """Assert that no dummy secret value appears in *text*."""
        for secret in (
            self.SECRET_PW,
            self.SECRET_TOK,
            self.SECRET_RETYPE,
            self.SECRET_OATH,
            self.SECRET_CLIENT,
        ):
            self.assertNotIn(secret, text)

    def test_redact_data_matches_keys_and_case(self) -> None:
        """Test _redact_data matches exact, suffix, and mixed-case keys."""
        data = {
            'action': 'login',
            'lgname': 'ExampleUser',
            'api_key': self.SECRET_APIKEY,
            'client_key': 'dummy-client-key',
            'code_verifier': 'dummy-code-verifier',
            'cookie': self.SECRET_COOKIE,
            'credential': 'dummy-credential',
            'passwd': 'dummy-passwd',
            'private_key': 'dummy-private-key',
            'refresh_token': 'dummy-refresh-token',
            'retype': self.SECRET_RETYPE,
            'oath_token': self.SECRET_OATH,
            'custom_password': self.SECRET_PW,
            'client_secret': self.SECRET_CLIENT,
            'LgPassword': self.SECRET_PW,
            'CSRF_TOKEN': self.SECRET_TOK,
            'secret': 'dummy-raw-secret',
        }
        redacted = api._requests.Request._redact_data(
            data, api._requests.SENSITIVE_PARAMS)
        self.assertEqual(redacted['action'], 'login')
        self.assertEqual(redacted['lgname'], 'ExampleUser')
        # Original mapping must not be mutated.
        self.assertEqual(data['custom_password'], self.SECRET_PW)
        for key in data:
            if key in ('action', 'lgname'):
                continue
            with self.subTest(key=key):
                self.assertEqual(redacted[key], api._requests.REDACTED)

    def test_http_param_string_redaction_and_payload(self) -> None:
        """Test _http_param_string redacts logs without mutating payload."""
        req = self._make_request()
        raw_paramstring = req._http_param_string()
        redacted_paramstring = req._http_param_string(redact=True)

        self.assertIn(self.SECRET_PW, raw_paramstring)
        self.assertIn(self.SECRET_TOK, raw_paramstring)
        self.assertIn('action=login', redacted_paramstring)
        self.assertIn('lgname=ExampleUser', redacted_paramstring)
        self._assert_no_secrets(redacted_paramstring)
        self.assertIn('%5BREDACTED%5D', redacted_paramstring)

    def test_str_and_repr_redaction(self) -> None:
        """Test Request.__str__ and __repr__ redact sensitive params."""
        req = self._make_request()
        for rendered in (str(req), repr(req)):
            self._assert_no_secrets(rendered)
            self.assertIn('action=login', rendered)
            self.assertIn('lgname=ExampleUser', rendered)
            self.assertIn(api._requests.REDACTED, rendered)

    def test_get_request_params_get_and_post(self) -> None:
        """Test _get_request_params redacts GET URI and POST body logs."""
        for use_get in (True, False):
            with self.subTest(use_get=use_get):
                req = self._make_request()
                paramstring = req._http_param_string()
                with patch('pywikibot.debug') as mock_debug:
                    (res_get, uri, body, headers, log_uri,
                     log_msg) = req._get_request_params(use_get, paramstring)

                self.assertEqual(res_get, use_get)
                if use_get:
                    self.assertNotIn('Content-Type', headers)
                    self.assertIsNone(body)
                    self.assertIn(self.SECRET_PW, uri)
                    self._assert_no_secrets(log_uri)
                    self.assertIn('%5BREDACTED%5D', log_uri)
                else:
                    self.assertEqual(
                        headers['Content-Type'],
                        'application/x-www-form-urlencoded',
                    )
                    self.assertEqual(body, paramstring)
                    self.assertIn(self.SECRET_PW, body)

                self._assert_no_secrets(log_msg)
                self.assertIn('%5BREDACTED%5D', log_msg)
                mock_debug.assert_called_once()
                debug_msg = mock_debug.call_args.args[0]
                self._assert_no_secrets(debug_msg)
                self.assertIn('%5BREDACTED%5D', debug_msg)

    def test_get_request_params_multipart_omits_body(self) -> None:
        """Test multipart body is omitted from debug log but sent intact."""
        req = self._make_request()
        req.mime = {'file': (b'dummy-mime-payload', None, {})}
        paramstring = req._http_param_string()
        with patch('pywikibot.debug') as mock_debug:
            (use_get, _uri, body, headers, _log_uri,
             log_msg) = req._get_request_params(True, paramstring)

        self.assertFalse(use_get)
        self.assertIsInstance(body, bytes)
        self.assertIn(b'dummy-mime-payload', body)
        self.assertIn(self.SECRET_PW.encode(), body)
        self.assertIn('multipart/form-data', headers['Content-Type'])
        self.assertIn('<multipart body omitted>', log_msg)
        self._assert_no_secrets(log_msg)
        self.assertNotIn('dummy-mime-payload', log_msg)
        mock_debug.assert_called_once()
        debug_msg = mock_debug.call_args.args[0]
        self.assertIn('<multipart body omitted>', debug_msg)
        self._assert_no_secrets(debug_msg)
        self.assertNotIn('dummy-mime-payload', debug_msg)

    def test_redact_headers(self) -> None:
        """Test sensitive request and response headers are redacted."""
        headers = {
            'Content-Type': 'application/json',
            'Authorization': self.SECRET_AUTH,
            'cookie': self.SECRET_COOKIE,
            'Proxy-Authorization': self.SECRET_PROXY,
            'Set-Cookie': self.SECRET_COOKIE,
            'X-Api-Key': self.SECRET_APIKEY,
        }
        redacted = api._requests.Request._redact_data(
            headers, api._requests.SENSITIVE_HEADERS)
        self.assertEqual(redacted['Content-Type'], 'application/json')
        for key in (
            'Authorization',
            'cookie',
            'Proxy-Authorization',
            'Set-Cookie',
            'X-Api-Key',
        ):
            self.assertEqual(redacted[key], api._requests.REDACTED)

        req = self._make_request()
        paramstring = req._http_param_string()
        with (
            patch.object(
                api._requests.Request,
                '_build_mime_request',
                return_value=(headers, b'body'),
            ),
            patch('pywikibot.debug') as mock_debug,
        ):
            req.mime = {'file': (b'body', None, {})}
            _use_get, _uri, _body, out_headers, _log_uri, _log_msg = (
                req._get_request_params(False, paramstring)
            )

        self.assertEqual(out_headers['Authorization'], self.SECRET_AUTH)
        debug_msg = mock_debug.call_args.args[0]
        self.assertIn('application/json', debug_msg)
        for secret in (
            self.SECRET_AUTH,
            self.SECRET_COOKIE,
            self.SECRET_PROXY,
            self.SECRET_APIKEY,
        ):
            self.assertNotIn(secret, debug_msg)

    def test_http_request_exception_redacts_log_msg(self) -> None:
        """Test _http_request logs redacted log_msg on unexpected errors."""
        req = self._make_request()
        paramstring = req._http_param_string()
        use_get, uri, body, headers, log_uri, log_msg = (
            req._get_request_params(True, paramstring)
        )

        for test_running in (True, False):
            with self.subTest(test_running=test_running):
                log_target = (
                    'tests.unittest_print' if test_running else 'pywikibot.log'
                )
                err_target = (
                    'tests.unittest_print'
                    if test_running else 'pywikibot.error'
                )
                with (
                    patch.object(api._requests, 'TEST_RUNNING', test_running),
                    patch.object(
                        api._requests.http,
                        'request',
                        side_effect=RuntimeError('boom'),
                    ),
                    patch.object(req, 'wait') as mock_wait,
                    patch(err_target),
                    patch(log_target) as mock_log,
                ):
                    response, _ = req._http_request(
                        use_get, uri, body, headers, log_uri, log_msg)

                self.assertIsNone(response)
                mock_wait.assert_called_once_with(
                    site=req.site, uri=log_uri)
                logged = '\n'.join(
                    str(call.args[0])
                    for call in mock_log.call_args_list
                    if call.args
                )
                self._assert_no_secrets(logged)
                self.assertIn('%5BREDACTED%5D', logged)

    def test_encoded_items_encoding_error_redacts_secret(self) -> None:
        """Test _encoded_items redacts sensitive values on encoding error."""
        req = self._make_request()
        req._params['lgpassword'] = [self.SECRET_PW + '\u20ac']
        with (
            patch.object(req.site, 'encoding', return_value='ascii'),
            patch('pywikibot.error') as mock_error,
        ):
            req._encoded_items()

        mock_error.assert_called_once()
        err_text = ' '.join(str(arg) for arg in mock_error.call_args.args)
        self.assertNotIn(self.SECRET_PW, err_text)
        self.assertIn(api._requests.REDACTED, err_text)

    def test_internal_api_error_redacts_params(self) -> None:
        """Test _internal_api_error redacts self._params in log output."""
        req = self._make_request()
        error = {
            'code': 'internal_api_error_DBConnectionError',
            'info': 'db error',
        }
        with (
            patch.object(req, 'wait'),
            patch('pywikibot.error'),
            patch('pywikibot.log') as mock_log,
        ):
            retried = req._internal_api_error(
                'internal_api_error_DBConnectionError', error, {})

        self.assertTrue(retried)
        logged = ' '.join(
            str(arg)
            for call in mock_log.call_args_list
            for arg in call.args
        )
        self._assert_no_secrets(logged)
        self.assertIn(api._requests.REDACTED, logged)

    def test_submit_api_error_redacts_params_and_headers(self) -> None:
        """Test submit APIError logging redacts params and headers."""
        req = self._make_request()
        mock_resp = MagicMock()
        mock_resp.headers = {
            'Content-Type': 'application/json',
            'Set-Cookie': self.SECRET_COOKIE,
            'Authorization': self.SECRET_AUTH,
            'Cookie': self.SECRET_COOKIE,
            'Proxy-Authorization': self.SECRET_PROXY,
            'X-Api-Key': self.SECRET_APIKEY,
        }
        with (
            patch.object(
                req, '_http_request', return_value=(mock_resp, False)),
            patch.object(
                req,
                '_json_loads',
                return_value={'error': {'code': 'badlogin', 'info': 'wrong'}},
            ),
            patch.object(req, '_simulate', return_value=False),
            patch.object(req, '_logged_in', return_value=True),
            patch.object(req, '_bad_token', return_value=False),
            patch('pywikibot.warning'),
            patch('pywikibot.log') as mock_log,
            patch('tests.unittest_print') as mock_print,
            self.assertRaises(APIError),
        ):
            api._requests.Request.submit(req)

        logged = ' '.join(
            str(arg)
            for call in mock_log.call_args_list
            for arg in call.args
        )
        printed = ' '.join(
            str(arg)
            for call in mock_print.call_args_list
            for arg in call.args
        )
        combined = f'{logged}\n{printed}'
        self.assertIn('application/json', logged)
        self.assertIn(api._requests.REDACTED, logged)
        for secret in (
            self.SECRET_COOKIE,
            self.SECRET_AUTH,
            self.SECRET_PROXY,
            self.SECRET_APIKEY,
        ):
            self.assertNotIn(secret, logged)
        self._assert_no_secrets(combined)


if __name__ == '__main__':
    with suppress(SystemExit):
        unittest.main()
