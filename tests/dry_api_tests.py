#!/usr/bin/env python3
#
# (C) Pywikibot team, 2012-2026
#
# Distributed under the terms of the MIT license.
#
"""API tests which do not interact with a site."""
from __future__ import annotations

import datetime
import json
import unittest
from pathlib import Path
from unittest.mock import patch

import requests

import pywikibot
from pywikibot.data.api import (
    CachedRequest,
    ParamInfo,
    QueryGenerator,
    Request,
)
from pywikibot.exceptions import APIError, CaptchaError, Error
from pywikibot.family import Family
from pywikibot.login import LoginStatus
from pywikibot.tools import suppress_warnings
from tests import join_images_path
from tests.aspects import DefaultSiteTestCase, SiteAttributeTestCase, TestCase


class DryCachedRequestTests(SiteAttributeTestCase):

    """Test CachedRequest using real site objects."""

    sites = {
        'basesite': {
            'family': 'wikipedia',
            'code': 'en',
        },
        'altsite': {
            'family': 'wikipedia',
            'code': 'de',
        },
    }

    dry = True

    def setUp(self) -> None:
        """Initialize the fake requests."""
        super().setUp()
        self.params = {'action': 'query',
                       'meta': 'userinfo'}
        self.req = CachedRequest(expiry=1, site=self.basesite,
                                 parameters=self.params)
        self.expreq = CachedRequest(expiry=0, site=self.basesite,
                                    parameters=self.params)
        self.diffreq = CachedRequest(
            expiry=1, site=self.basesite,
            parameters={'action': 'query', 'meta': 'siteinfo'})
        self.diffsite = CachedRequest(
            expiry=1, site=self.altsite,
            parameters={'action': 'query', 'meta': 'userinfo'})

        with suppress_warnings('Instead of using kwargs ', DeprecationWarning):
            self.deprecated_explicit = CachedRequest(
                expiry=1, site=self.basesite, action='query', meta='userinfo')
            self.deprecated_asterisks = CachedRequest(
                expiry=1, site=self.basesite, **self.params)

    def test_expiry_formats(self) -> None:
        """Test using a timedelta as expiry."""
        self.assertEqual(self.req.expiry,
                         CachedRequest(datetime.timedelta(days=1),
                                       site=self.basesite,
                                       parameters=self.params).expiry)

    def test_expired(self) -> None:
        """Test if the request is expired."""
        now = pywikibot.Timestamp.nowutc()
        self.assertFalse(self.req._expired(now))
        self.assertTrue(
            self.req._expired(now - datetime.timedelta(days=2)),
            msg=f'\nreq.expiry: {self.req.expiry}, now: {now}')

    def test_parameter_types(self) -> None:
        """Test _uniquedescriptionstr is identical using different ways."""
        # This test is done as create_file_name and cachefile_path only use
        # the hashed name which is not very helpful
        self.assertEqual(self.req._uniquedescriptionstr(),
                         self.req._uniquedescriptionstr())
        self.assertEqual(self.req._uniquedescriptionstr(),
                         self.expreq._uniquedescriptionstr())
        self.assertEqual(self.req._uniquedescriptionstr(),
                         self.deprecated_explicit._uniquedescriptionstr())
        self.assertEqual(self.req._uniquedescriptionstr(),
                         self.deprecated_asterisks._uniquedescriptionstr())
        self.assertNotEqual(self.req._uniquedescriptionstr(),
                            self.diffreq._uniquedescriptionstr())
        self.assertNotEqual(self.req._uniquedescriptionstr(),
                            self.diffsite._uniquedescriptionstr())

    def test_get_cache_dir(self) -> None:
        """Test that 'apicache' is in the cache dir."""
        retval = self.req._get_cache_dir()
        self.assertIsInstance(retval, Path)
        self.assertIn('apicache', retval.parts)

    def test_create_file_name(self) -> None:
        """Test the file names for the cache."""
        self.assertEqual(self.req._create_file_name(),
                         self.req._create_file_name())
        self.assertEqual(self.req._create_file_name(),
                         self.expreq._create_file_name())
        self.assertEqual(self.req._create_file_name(),
                         self.deprecated_explicit._create_file_name())
        self.assertEqual(self.req._create_file_name(),
                         self.deprecated_asterisks._create_file_name())
        self.assertNotEqual(self.req._create_file_name(),
                            self.diffreq._create_file_name())

    def test_cachefile_path(self) -> None:
        """Test the file paths for the cache."""
        self.assertEqual(self.req._cachefile_path(),
                         self.req._cachefile_path())
        self.assertEqual(self.req._cachefile_path(),
                         self.expreq._cachefile_path())
        self.assertEqual(self.req._cachefile_path(),
                         self.deprecated_explicit._cachefile_path())
        self.assertEqual(self.req._cachefile_path(),
                         self.deprecated_asterisks._cachefile_path())
        self.assertNotEqual(self.req._cachefile_path(),
                            self.diffreq._cachefile_path())
        self.assertNotEqual(self.req._cachefile_path(),
                            self.diffsite._cachefile_path())


class MockCachedRequestKeyTests(TestCase):

    """Test CachedRequest using moke site objects."""

    net = False

    def setUp(self) -> None:
        """Create a mock family and site."""
        class MockFamily(Family):

            @property
            def langs(self) -> str:
                return {'mock': ''}

        class MockSite(pywikibot.site.APISite):

            _loginstatus = LoginStatus.NOT_ATTEMPTED
            _namespaces = {2: ['User']}

            def __init__(self) -> None:
                pywikibot.site.BaseSite.__init__(
                    self, 'mock', MockFamily(), 'MyUser')

            def __repr__(self) -> str:
                return 'MockSite()'

        self.mocksite = MockSite()
        super().setUp()

    def test_cachefile_path_different_users(self) -> None:
        """Test and compare file paths when different usernames are used."""
        req = CachedRequest(expiry=1, site=self.mocksite,
                            parameters={'action': 'query', 'meta': 'siteinfo'})
        anonpath = req._cachefile_path()

        self.assertIsNone(self.mocksite.user())

        self.mocksite._userinfo = {'name': 'MyUser', 'id': 4711}
        self.mocksite._loginstatus = LoginStatus.AS_USER
        req = CachedRequest(expiry=1, site=self.mocksite,
                            parameters={'action': 'query', 'meta': 'siteinfo'})
        userpath = req._cachefile_path()

        self.assertNotEqual(anonpath, userpath)
        self.assertEqual(self.mocksite.user(), 'MyUser')

        self.mocksite._userinfo = {'name': 'MyOtherUser', 'id': 4712}
        self.mocksite._loginstatus = LoginStatus.AS_USER
        req = CachedRequest(expiry=1, site=self.mocksite,
                            parameters={'action': 'query', 'meta': 'siteinfo'})
        otherpath = req._cachefile_path()

        self.assertNotEqual(anonpath, otherpath)
        self.assertNotEqual(userpath, otherpath)
        self.assertIsNone(self.mocksite.user())
        self.assertEqual(self.mocksite.username(), 'MyUser')

    def test_unicode(self) -> None:
        """Test caching with Unicode content."""
        self.mocksite._userinfo = {'name': 'محمد الفلسطيني'}
        self.mocksite._loginstatus = LoginStatus.AS_USER

        req = CachedRequest(expiry=1, site=self.mocksite,
                            parameters={'action': 'query', 'meta': 'siteinfo'})
        en_user_path = req._cachefile_path()

        self.mocksite._namespaces = {2: ['مستخدم']}

        req = CachedRequest(expiry=1, site=self.mocksite,
                            parameters={'action': 'query', 'meta': 'siteinfo'})

        expect = ('MockSite()User(User:محمد الفلسطيني)'
                  "[('action', 'query'), ('meta', 'siteinfo')]")

        self.assertEqual(repr(req._uniquedescriptionstr()), repr(expect))

        self.assertEqual(req._uniquedescriptionstr().encode('utf-8'),
                         expect.encode('utf-8'))

        ar_user_path = req._cachefile_path()

        self.assertEqual(en_user_path, ar_user_path)


class DryWriteAssertTests(DefaultSiteTestCase):

    """Test client site write assert."""

    dry = True

    def test_no_user(self) -> None:
        """Test Request object when not a user."""
        self.site._userinfo = {}
        with (
            self.subTest(userinfo=self.site._userinfo),
            self.assertRaisesRegex(Error,
                                   'API write action attempted without user')
        ):
            Request(site=self.site, parameters={'action': 'edit'})

        self.site._userinfo = {'name': '1.2.3.4', 'groups': [], 'anon': ''}
        with (
            self.subTest(userinfo=self.site._userinfo),
            self.assertRaisesRegex(Error, " as IP '1.2.3.4'")
        ):
            Request(site=self.site, parameters={'action': 'edit'})

    def test_unexpected_user(self) -> None:
        """Test Request object when username is not correct."""
        self.site._userinfo = {'name': 'other_username', 'groups': [],
                               'id': '1'}
        self.site._username = 'myusername'
        # Ignore warning: API write action by unexpected username commenced.
        with patch('pywikibot.warning'):
            Request(site=self.site, parameters={'action': 'edit'})
        self.assertNotEqual(self.site.user(), self.site.username())
        self.assertNotEqual(self.site.userinfo['name'], self.site.username())
        self.assertFalse(self.site.logged_in())

    def test_normal(self) -> None:
        """Test Request object when username is correct."""
        self.site._userinfo = {'name': 'myusername', 'groups': [], 'id': '1'}
        self.site._username = 'myusername'
        Request(site=self.site, parameters={'action': 'edit'})
        self.assertEqual(self.site.user(), self.site.username())
        self.assertTrue(self.site.logged_in())


class DryBadTokenTests(DefaultSiteTestCase):

    """Test bad token handling of Request objects."""

    dry = True

    def test_login_request(self) -> None:
        """Test that a bad login token is left to the login code.

        Another thread may finish its login while this login request is
        still running, so the login status is no longer IN_PROGRESS when
        the API answers with badtoken (T423001).
        """
        self.site._loginstatus = LoginStatus.AS_USER
        for params in ({'action': 'login', 'lgtoken': 'abc'},
                       {'action': 'clientlogin', 'logintoken': 'abc'}):
            req = Request(site=self.site, parameters=params)
            with (
                self.subTest(action=params['action']),
                patch.object(self.site.tokens, 'update_tokens') as update
            ):
                self.assertFalse(req._bad_token('badtoken'))
                update.assert_not_called()


class DryCaptchaTests(DefaultSiteTestCase):

    """Test CAPTCHA failures through the API response processing path."""

    dry = True

    def setUp(self) -> None:
        """Provide an authenticated user and mock only HTTP transport."""
        super().setUp()
        self.site._username = 'myusername'
        self.site._userinfo = {'name': 'myusername', 'groups': [], 'id': 1}
        self.response = requests.Response()
        self.response.status_code = 200
        patcher = patch.object(Request, '_http_request',
                               return_value=(self.response, False))
        self.http_request = patcher.start()
        self.addCleanup(patcher.stop)

    def submit(self, action, result):
        """Submit a request using a JSON-encoded response fixture."""
        self.response._content = json.dumps(result).encode('utf-8')
        request = Request(site=self.site, parameters={'action': action},
                          use_get=False, throttle=False)
        return request.submit()

    def test_hcaptcha(self) -> None:
        """Reject hCaptcha without legacy fields or repeated requests."""
        for action, solve, reason in (
            ('edit', True, 'missing-token'),
            ('wbeditentity', False, 'forceshowcaptcha'),
        ):
            captcha = {'type': 'hcaptcha', 'mime': 'application/javascript',
                       'key': 'site-key', 'error': reason}
            if action == 'edit':
                result = {'edit': {'result': 'Failure', 'captcha': captcha}}
            else:
                result = {'error': {'code': 'failed-save',
                                    'info': 'The save has failed.',
                                    'captcha': captcha}}
            with (
                self.subTest(action=action, solve_captcha=solve),
                patch.object(pywikibot.config, 'solve_captcha', solve),
            ):
                self.http_request.reset_mock()
                with self.assertRaises(CaptchaError) as context:
                    self.submit(action, result)
                message = str(context.exception)
                self.assertIn(
                    f'hCaptcha is required for this edit on {self.site}',
                    message)
                self.assertIn("wiki's web interface", message)
                self.assertIn('skipcaptcha', message)
                self.http_request.assert_called_once()

    def test_legacy_captcha(self) -> None:
        """Leave supported challenges for the existing page edit handler."""
        result = {'edit': {'result': 'Failure', 'captcha': {
            'type': 'simple', 'id': '123', 'question': '1+1',
        }}}
        self.assertEqual(self.submit('edit', result), result)
        self.http_request.assert_called_once()

    def test_other_error(self) -> None:
        """Keep unrelated Wikibase save failures as APIError."""
        result = {'error': {'code': 'failed-save',
                            'info': 'The save has failed.'}}
        with self.assertRaises(APIError) as context:
            self.submit('wbeditentity', result)
        self.assertEqual(context.exception.code, 'failed-save')
        self.http_request.assert_called_once()


class DryMimeTests(TestCase):

    """Test MIME request handling without a real site."""

    net = False

    def test_mime_file_payload(self) -> None:
        """Test Request._generate_mime_part loads binary as binary."""
        local_filename = join_images_path('MP_sounds.png')
        with open(local_filename, 'rb') as f:
            file_content = f.read()
        submsg = Request._generate_mime_part(
            'file', file_content, ('image', 'png'),
            {'filename': local_filename})
        self.assertEqual(file_content, submsg.get_payload(decode=True))

    def test_mime_file_container(self) -> None:
        """Test Request._build_mime_request encodes binary."""
        local_filename = join_images_path('MP_sounds.png')
        with open(local_filename, 'rb') as f:
            file_content = f.read()
        _, body = Request._build_mime_request({}, {
            'file': (file_content, ('image', 'png'),
                     {'filename': local_filename})
        })
        self.assertNotEqual(body.find(file_content), -1)


class ParamInfoDictTests(DefaultSiteTestCase):

    """Test extracting data from the ParamInfo."""

    dry = True

    # ParamInfo data for the query+info, query+tokens, and edit modules.
    paraminfodata = {
        'paraminfo': {
            'modules': [
                {
                    'name': 'info',
                    'classname': 'ApiQueryInfo',
                    'path': 'query+info',
                    'group': 'prop',
                    'prefix': 'in',
                    'parameters': [
                        {
                            'index': 1,
                            'name': 'prop',
                            'type': [
                                'displaytitle',
                                'notificationtimestamp',
                                'protection',
                                'subjectid',
                                'talkid',
                                'url',
                                'watched',
                                'watchers',
                                'preloadcontent',
                                'preload',
                                'readable',
                            ],
                            'multi': '',
                            'lowlimit': 50,
                            'highlimit': 500,
                            'limit': 50,
                            'deprecatedvalues': [
                                'preload',
                                'readable'
                            ]
                        }
                    ]
                },
                {
                    'name': 'tokens',
                    'classname': 'ApiQueryTokens',
                    'path': 'query+tokens',
                    'group': 'meta',
                    'prefix': '',
                    'parameters': [
                        {
                            'index': 1,
                            'name': 'type',
                            'type': [
                                'csrf',
                                'deleteglobalaccount',
                                'login',
                                'patrol',
                                'rollback',
                                'userrights',
                                'watch'
                            ],
                            'default': 'csrf',
                            'multi': '',
                            'limit': 50,
                            'lowlimit': 50,
                            'highlimit': 500
                        }
                    ]
                },
                {
                    'name': 'edit',
                    'path': 'edit',
                }
            ]
        }
    }

    def setUp(self) -> None:
        """Add a real ParamInfo to the DrySite."""
        super().setUp()
        site = self.get_site()
        site._paraminfo = ParamInfo(site)
        # Pretend that paraminfo has been loaded
        for mod in site._paraminfo.init_modules:
            site._paraminfo._paraminfo[mod] = {}
        site._paraminfo._action_modules = frozenset(['edit'])
        site._paraminfo._modules = {'query': frozenset(['info', 'tokens'])}
        data = site._paraminfo.normalize_paraminfo(self.paraminfodata)
        site._paraminfo._paraminfo.update(data)

    def test_format(self) -> None:
        """Test using a dummy formatted in the new modules-only mode."""
        pi = self.get_site()._paraminfo
        with patch.object(pi.site, '_request') as request:
            self.assertIn('query+info', pi._paraminfo)
            self.assertIn('query+tokens', pi._paraminfo)
            self.assertIn('edit', pi._paraminfo)
            self.assertIn('edit', pi)
            self.assertIn('info', pi)
            self.assertIn('tokens', pi)
        request.assert_not_called()

    def test_attribute(self) -> None:
        """Test using __getitem__."""
        pi = self.get_site()._paraminfo
        self.assertEqual(pi._paraminfo['query+info']['group'], 'prop')
        self.assertEqual(pi['query+info']['prefix'], 'in')

    def test_info_parameter(self) -> None:
        """Test parameter() method with 'info' module."""
        pi = self.get_site()._paraminfo
        param = pi.parameter('info', 'prop')
        self.assertIsInstance(param, dict)
        self.assertEqual(param['name'], 'prop')
        self.assertIn('deprecatedvalues', param)
        self.assertIsInstance(param['type'], list)
        self.assertIn('preload', param['type'])
        self.assertIn('preloadcontent', param['type'])

    def test_tokens_parameter(self) -> None:
        """Test parameter() method with 'tokens' module."""
        pi = self.get_site()._paraminfo
        param = pi.parameter('tokens', 'type')
        self.assertIsInstance(param, dict)
        self.assertEqual(param['name'], 'type')
        self.assertIn('default', param)
        self.assertIsInstance(param['type'], list)
        self.assertIn('login', param['type'])


class QueryGenTests(DefaultSiteTestCase):

    """Test QueryGenerator with a real site."""

    dry = True

    def test_cached_constructor_args(self) -> None:
        """Reuse constructor arguments without sharing subclass results."""
        kwargs = {'site': self.site, 'parameters': {'action': 'query'}}
        cached_kwargs = dict(kwargs, expiry=1)
        Request._get_constructor_args.cache_clear()
        self.addCleanup(Request._get_constructor_args.cache_clear)
        self.assertEqual(Request.clean_kwargs(kwargs), kwargs)
        self.assertEqual(CachedRequest.clean_kwargs(cached_kwargs),
                         cached_kwargs)

        with patch('pywikibot.data.api._requests.inspect.getfullargspec',
                   side_effect=AssertionError('Repeated introspection')):
            self.assertEqual(Request.clean_kwargs(kwargs), kwargs)
            self.assertEqual(CachedRequest.clean_kwargs(cached_kwargs),
                             cached_kwargs)

    def test_query_constructor(self) -> None:
        """Test QueryGenerator constructor."""
        q_gen1 = QueryGenerator(
            site=self.site, parameters={'action': 'query', 'meta': 'siteinfo'})
        q_gen2 = QueryGenerator(
            site=self.site, parameters={'meta': 'siteinfo'})
        self.assertCountEqual(
            q_gen1.request._params.items(), q_gen2.request._params.items())


if __name__ == '__main__':
    unittest.main()
