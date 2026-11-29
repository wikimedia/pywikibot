#
# (C) Pywikibot team, 2022-2026
#
# Distributed under the terms of the MIT license.
#
"""Tests for the WikiHistoryMixin."""
from __future__ import annotations

import re
import unittest
from contextlib import suppress
from http import HTTPStatus
from unittest.mock import call, patch

import requests

import pywikibot
from pywikibot.comms import http
from pywikibot.exceptions import (
    Client414Error,
    FatalServerError,
    Server504Error,
    ServerError,
)
from tests.aspects import TestCase
from tests.utils import skipping


class TestWikiBlameMixin(TestCase):

    """Test WikiBlameMixin using nds wiki."""

    family = 'wikipedia'
    code = 'nds'

    def test_exceptions(self) -> None:
        """Test that authorship fails if page does not exist."""
        page = pywikibot.Page(self.site, 'Pywikibot')
        title = re.escape(page.title(as_link=True))
        with self.assertRaisesRegex(pywikibot.exceptions.NoPageError,
                                    f"Page {title} doesn't exist"):
            page.authorship()

        page = pywikibot.Page(self.site, 'Diskuschoon:Wikipedia')
        with self.assertRaisesRegex(
            NotImplementedError,
                'authorship method is not implemented for Talk: namespace'):
            page.authorship()

        page = pywikibot.Page(pywikibot.Site('wikipedia:nl'),
                              'Project:Pywikibot')
        with self.assertRaisesRegex(
            NotImplementedError,
                'authorship method is not implemented for wikipedia:nl'):
            page.authorship()

    def test_authorship(self) -> None:
        """Test authorship() method."""
        page = pywikibot.Page(self.site, 'Python (Programmeerspraak)')
        with skipping(ServerError):
            auth = page.authorship(5)
        self.assertLessEqual(len(auth), 5)
        self.assertLessEqual(sum(pct for _, pct in auth.values()), 100)
        user, values = next(iter(auth.items()))
        self.assertEqual(user, 'RebeccaBreu')
        self.assertIsInstance(values[0], int)
        self.assertIsInstance(values[1], float)

    def test_restrictions(self) -> None:
        """Test authorship() method with restrictions."""
        page = pywikibot.Page(pywikibot.Site('wikipedia:en'), 'Python')
        with skipping(ServerError):
            auth = page.authorship(4, min_chars=100, min_pct=5.0)
        self.assertLessEqual(len(auth), 4)
        for k, (chars, pct) in auth.items():
            with self.subTest(user=k):
                self.assertGreaterEqual(chars, 100)
                self.assertGreaterEqual(pct, 5.0)

    def test_wikiwho_exceptions(self) -> None:
        """Test that get_annotations fails for unsupported configurations."""
        en_site = pywikibot.Site('wikipedia:en')
        page = pywikibot.Page(en_site, 'NonExistentPageXYZ123')
        with self.assertRaisesRegex(pywikibot.exceptions.NoPageError,
                                    "doesn't exist"):
            page.get_annotations()

        page = pywikibot.Page(en_site, 'Talk:Wikipedia')
        with self.assertRaisesRegex(
            NotImplementedError,
                'WikiWho API is not implemented for Talk: namespace'):
            page.get_annotations()

        page = pywikibot.Page(pywikibot.Site('wikipedia:ru'),
                              'Python')
        with self.assertRaisesRegex(
            NotImplementedError,
                'WikiWho API is not implemented for wikipedia:ru'):
            page.get_annotations()

    def test_wikiwho_url_construction(self) -> None:
        """Test WikiWho URL construction."""
        page = pywikibot.Page(pywikibot.Site('wikipedia:en'), 'Test')
        url = page._build_wikiwho_url('all_content')
        expected = ('https://wikiwho-api.wmcloud.org/en/api/v1.0.0-beta/'
                    'all_content/Test/')
        self.assertEqual(url, expected)

        page = pywikibot.Page(pywikibot.Site('wikipedia:en'),
                              'Python (programming language)')
        url = page._build_wikiwho_url('all_content')
        self.assertIn('Python%20%28programming%20language%29', url)

    def test_wikiwho_supported_languages(self) -> None:
        """Test that WIKIWHO_CODES contains expected languages."""
        from pywikibot.page._toolforge import WikiWhoMixin
        codes = WikiWhoMixin.WIKIWHO_CODES
        expected_langs = ['ar', 'de', 'en', 'es', 'eu', 'fr', 'hu', 'id',
                          'it', 'ja', 'nl', 'pl', 'pt', 'tr', 'zh']
        for lang in expected_langs:
            self.assertIn(lang, codes)


class TestWikiBlameRetry(TestCase):

    """Test WikiBlameMixin retry behavior using mocked responses."""

    family = 'wikipedia'
    code = 'nds'
    dry = True

    _VALID_HTML = b'><bdi>RebeccaBreu</bdi></a> (75&nbsp;%)'

    def _make_page(self, text: str = 'x' * 200) -> pywikibot.Page:
        """Return an offline Page without triggering MediaWiki API calls."""
        page = pywikibot.Page(self.site, 'Python (Programmeerspraak)')
        page._pageid = 12345
        page._text = text
        return page

    @staticmethod
    def _make_response(
        body: bytes = _VALID_HTML,
        status_code: HTTPStatus = HTTPStatus.OK,
        reason: str = 'OK',
    ) -> requests.Response:
        """Create a minimal requests.Response for WikiHistory tests."""
        response = requests.Response()
        response.status_code = status_code
        response.reason = reason
        response.url = 'https://wikihistory.toolforge.org/wiki/getauthors.php'
        response.request = requests.Request('GET', response.url).prepare()
        response._content = body
        response.encoding = 'utf-8'
        response.headers['content-type'] = 'text/html; charset=utf-8'
        return response

    def test_retry_503_then_success(self) -> None:
        """Test that HTTP 503 retries and parses a subsequent 200 response."""
        responses = [
            self._make_response(
                b'Service Unavailable',
                status_code=HTTPStatus.SERVICE_UNAVAILABLE,
                reason='Service Unavailable',
            ),
            self._make_response(),
        ]
        with (
            patch.object(pywikibot.config, 'max_retries', 2),
            patch.object(pywikibot.config, 'retry_wait', 5),
            patch.object(pywikibot.config, 'retry_max', 120),
            patch.object(pywikibot, 'sleep') as mock_sleep,
            patch.object(http.session, 'request', side_effect=responses)
            as mock_request,
        ):
            auth = self._make_page().authorship(5)

        self.assertEqual(auth, {'RebeccaBreu': (150, 75.0)})
        self.assertEqual(mock_request.call_count, 2)
        self.assertEqual(mock_sleep.call_args_list, [call(5)])

    def test_persistent_503_exhausts_retries(self) -> None:
        """Test persistent 503 exhausts retries and keeps original error."""
        errors = [
            ServerError('503 Server Error: Service Unavailable'),
            ServerError('503 Server Error: Service Unavailable'),
            ServerError('503 Server Error: Service Unavailable'),
        ]
        with (
            patch.object(pywikibot.config, 'max_retries', 2),
            patch.object(pywikibot.config, 'retry_wait', 5),
            patch.object(pywikibot.config, 'retry_max', 120),
            patch.object(pywikibot, 'sleep') as mock_sleep,
            patch.object(http, 'fetch', side_effect=errors) as mock_fetch,
            self.assertRaises(ServerError) as ctx,
        ):
            self._make_page().authorship()

        self.assertIs(ctx.exception, errors[-1])
        self.assertIsNone(ctx.exception.__cause__)
        self.assertTrue(ctx.exception.__suppress_context__)
        self.assertEqual(mock_fetch.call_count, 3)
        self.assertEqual(mock_sleep.call_args_list, [call(5), call(10)])

    def test_non_retryable_errors_propagate(self) -> None:
        """Test non-retryable errors propagate immediately without sleeping."""
        not_found = self._make_response(
            b'Not Found',
            status_code=HTTPStatus.NOT_FOUND,
            reason='Not Found',
        )
        cases: list[tuple[str, object, type[Exception]]] = [
            (
                'FatalServerError',
                FatalServerError('certificate verify failed'),
                FatalServerError,
            ),
            (
                'FatalServerError-503',
                FatalServerError('503 fatal server error'),
                FatalServerError,
            ),
            (
                'HTTP-500',
                ServerError('500 Server Error: Internal Server Error'),
                ServerError,
            ),
            (
                'HTTP-501',
                ServerError('501 Server Error: Not Implemented'),
                ServerError,
            ),
            (
                'HTTP-5030-token',
                ServerError('5030 Custom Error'),
                ServerError,
            ),
            (
                'HTTP-504',
                Server504Error('Server wikihistory.toolforge.org timed out'),
                Server504Error,
            ),
            (
                'Client414Error',
                Client414Error('URI Too Long'),
                Client414Error,
            ),
            (
                'ConnectionError',
                ConnectionError('NameResolutionError'),
                ConnectionError,
            ),
            ('HTTPError-404', not_found, requests.HTTPError),
        ]

        for label, effect, exc_type in cases:
            with (
                self.subTest(case=label),
                patch.object(pywikibot.config, 'max_retries', 3),
                patch.object(pywikibot.config, 'retry_wait', 5),
                patch.object(pywikibot.config, 'retry_max', 120),
                patch.object(pywikibot, 'sleep') as mock_sleep,
                patch.object(http, 'fetch', side_effect=[effect])
                as mock_fetch,
                self.assertRaises(exc_type) as ctx,
            ):
                self._make_page().authorship()

            if isinstance(effect, Exception):
                self.assertIs(ctx.exception, effect)
            self.assertEqual(mock_fetch.call_count, 1)
            mock_sleep.assert_not_called()

    def test_retry_wait_config_and_max_retries_zero(self) -> None:
        """Test retry_wait doubling, retry_max cap, and max_retries=0."""
        effects: list[object] = [
            ServerError('503 Server Error: Service Unavailable')
            for _ in range(4)
        ] + [self._make_response()]
        with (
            patch.object(pywikibot.config, 'max_retries', 4),
            patch.object(pywikibot.config, 'retry_wait', 5),
            patch.object(pywikibot.config, 'retry_max', 12),
            patch.object(pywikibot, 'sleep') as mock_sleep,
            patch.object(http, 'fetch', side_effect=effects) as mock_fetch,
        ):
            auth = self._make_page().authorship()

        self.assertEqual(auth, {'RebeccaBreu': (150, 75.0)})
        self.assertEqual(mock_fetch.call_count, 5)
        self.assertEqual(
            mock_sleep.call_args_list,
            [call(5), call(10), call(12), call(12)],
        )

        err = ServerError('503 Server Error: Service Unavailable')
        with (
            patch.object(pywikibot.config, 'max_retries', 0),
            patch.object(pywikibot.config, 'retry_wait', 5),
            patch.object(pywikibot.config, 'retry_max', 120),
            patch.object(pywikibot, 'sleep') as mock_sleep,
            patch.object(http, 'fetch', side_effect=[err]) as mock_fetch,
            self.assertRaises(ServerError) as ctx,
        ):
            self._make_page().authorship()

        self.assertIs(ctx.exception, err)
        self.assertEqual(mock_fetch.call_count, 1)
        mock_sleep.assert_not_called()

    def test_timeout_fallback_after_503_recovery(self) -> None:
        """Test onlynew=1/0 Timeout fallback after recovering from 503."""
        effects: list[object] = [
            ServerError('503 Server Error: Service Unavailable'),
            self._make_response(body=b'Timeout'),
            self._make_response(),
        ]
        with (
            patch.object(pywikibot.config, 'max_retries', 2),
            patch.object(pywikibot.config, 'retry_wait', 5),
            patch.object(pywikibot.config, 'retry_max', 120),
            patch.object(pywikibot, 'sleep') as mock_sleep,
            patch.object(http, 'fetch', side_effect=effects) as mock_fetch,
        ):
            auth = self._make_page().authorship()

        self.assertEqual(auth, {'RebeccaBreu': (150, 75.0)})
        self.assertEqual(mock_fetch.call_count, 3)
        self.assertEqual(mock_sleep.call_args_list, [call(5), call(5)])


if __name__ == '__main__':
    with suppress(SystemExit):
        unittest.main()
