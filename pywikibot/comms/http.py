#
# (C) Pywikibot team, 2007-2026
#
# Distributed under the terms of the MIT license.
#
"""Basic HTTP access interface.

This module handles communication between the bot and the HTTP threads.

This module is responsible for
    - Setting up a connection pool
    - Providing a (blocking) interface for HTTP requests
    - Translate site objects with query strings into URLs
    - URL-encoding all data
    - Basic HTTP error handling

This module creates and uses its own ``requests.Session`` object.
The session is closed if the module terminates. If required you can use
your own Session object passing it to the ``http.session`` variable::

    from pywikibot.comms import http
    session = requests.Session()
    http.session = session

To enable access via cookies, assign cookie handling class::

    session.cookies = http.cookie_jar

.. version-changed:: 8.0
   Cookies are lazy loaded when logging to site.
"""
from __future__ import annotations

import atexit
import codecs
import os
import re
import sys
import threading
import traceback
from contextlib import suppress
from http import HTTPStatus, cookiejar
from string import Formatter
from typing import TypeGuard, cast
from urllib.parse import quote, urlparse
from warnings import warn

import requests

import pywikibot
from pywikibot import config, tools
from pywikibot.exceptions import (
    Client414Error,
    FatalServerError,
    Server504Error,
    ServerError,
)
from pywikibot.logging import critical, debug, error, log, warning
from pywikibot.tools import file_mode_checker, issue_deprecation_warning


try:
    import requests_oauthlib
except ImportError as e:
    requests_oauthlib = e


class PywikibotCookieJar(cookiejar.LWPCookieJar):

    """CookieJar which create the filename and checks file permissions.

    .. version-added:: 8.0
    .. version-changed:: 10.2
       use `threading.Lock` in :meth:`load` and :meth:`save` to be thread
       safe.
    """

    _lock = threading.Lock()  # Class-level lock shared across all instances

    def load(self, user: str = '', *args, **kwargs) -> None:
        """Loads cookies from a file.

        Insert the account name to the cookie filename, set the
        instance`s filename and load the cookies.

        :param user: account name to be part of the cookie filename.
        """
        _user = '-' + tools.as_filename(user) if user else ''
        self.filename = config.datafilepath(f'pywikibot{_user}.lwp')

        try:
            with self._lock:
                super().load(*args, **kwargs)
        except (cookiejar.LoadError, FileNotFoundError):
            debug(f'Loading cookies for user {user} failed.')
        else:
            debug(f'Loaded cookies for user {user} from file.')

    def save(self, *args, **kwargs) -> None:
        """Check the file mode and save cookies to a file.

        .. note:: *PywikibotCookieJar* must be loaded previously to set
           the filename.

        :raises ValueError: a filename was not supplied; :meth:`load`
            must be called first.
        """
        with self._lock:
            if self.filename:
                file_mode_checker(self.filename, create=True)
            super().save(*args, **kwargs)


#: global :class:`PywikibotCookieJar` instance.
cookie_jar = PywikibotCookieJar()
#: global :class:`requests.Session`.
session = requests.Session()
session.cookies = cookie_jar


def flush() -> None:  # pragma: no cover
    """Close the session object. This is called when the module terminates.

    .. version-changed:: 8.1
       log the traceback and show the exception value in the critical
       message
    """
    log('Closing network session.')
    session.close()

    if hasattr(sys, 'last_type'):
        log(
            ''.join(
                traceback.format_exception(
                    sys.last_type,
                    value=sys.last_value,
                    tb=sys.last_traceback
                )
            )
        )
        critical(
            f'Exiting due to uncaught exception {sys.last_type.__name__}: '
            f'{sys.last_value}'
        )

    log('Network session closed.')


atexit.register(flush)

USER_AGENT_PRODUCTS = {
    'python': 'Python/' + '.'.join(str(i) for i in sys.version_info),
    'http_backend': 'requests/' + requests.__version__,
    'pwb': 'Pywikibot/' + pywikibot.__version__,
}


class _UserAgentFormatter(Formatter):

    """User-agent formatter to load version/revision only if necessary."""

    def get_value(self, key, args, kwargs):
        """Lazy load revision key. Also replace deprecated variables.

        See :func:`user_agent` for the deprecated variables.
        """
        replacements = {
            'script_product': 'script',
            'version': 'revision',
        }
        replacements.update(dict.fromkeys(['code', 'lang', 'family'], 'site'))

        revision: str = ''
        if key in ('version', 'revision'):
            # lazy load the revision
            revision = pywikibot.version.getversiondict()['rev']
            if key == 'revision':
                return revision

        if key in (
            'code',
            'lang',
            'family',
            'script_product',
            'version'
        ):  # pragma: no cover
            repl = replacements[key]
            issue_deprecation_warning(
                f'{{{key}}} value for user_agent',
                f'{{{repl}}}',
                depth=7,
                since='11.0.0'
            )
            if key == 'version':
                return revision
            return super().get_value(repl, args, kwargs)
        return super().get_value(key, args, kwargs)


_USER_AGENT_FORMATTER = _UserAgentFormatter()


def user_agent_username(username=None) -> str:
    """Reduce username to a representation permitted in HTTP headers.

    To achieve that, this function:

    - replaces spaces (' ') with '_'
    - URL encodes the username if it is not ASCII or contains '%'

    .. version-changed:: 11.0
       If *username* is not given, get it from environment variables
       'PYWIKIBOT_USERNAME' usually used by tests or 'PWB_USERNAME' used
       on toolforge.
    """
    if not username:
        username = os.getenv('PYWIKIBOT_USERNAME') or os.getenv('PWB_USERNAME')
    if not username:
        return ''

    username = username.replace(' ', '_')  # Avoid spaces or %20.
    # % is legal in the default $wgLegalTitleChars
    # This is so that ops know the real pywikibot will not
    # allow a useragent in the username to allow through a hand-coded
    # percent-encoded value.
    if '%' in username or not username.isascii():
        username = quote(username)
    return username


def user_agent(site: pywikibot.site.BaseSite | None = None,
               format_string: str | None = '') -> str:
    """Generate the user agent string for a given site and format.

    .. version-changed:: 11.0
       The ``code``, ``lang`` and ``family`` variables in the format
       string are deprecated and replaced by ``site``. The
       ``script_version`` and ``version`` variables are deprecated and
       replaced by ``script`` and ``revision`` respectively.

       If *site* is provided and a username is returned by the helper
       function :func:`user_agent_username`, the URL to the user's wiki
       page is added to ``script_comments`` when the sitename does not
       start with "wiki" (e.g., commons or wiktionary) or the site code
       has more than two characters.

    :param site: The site for which this user agent is intended. May be
        None.
    :param format_string: The string to which the values will be added
        using str.format. Is using config.user_agent_format when it is
        empty.
    :return: The formatted user agent
    """
    # NOTE: only BaseSite methods can be used here
    values = USER_AGENT_PRODUCTS.copy()
    values['script'] = pywikibot.bot.calledModuleName()
    values['site'] = ''

    script_comments: list[str] = []
    if config.user_agent_description:
        script_comments.append(config.user_agent_description)

    username = user_agent_username(site.username() if site else None)

    if site:
        values['site'] = site.sitename
        if site.sitename.startswith('wiki') and len(site.code) == 2:
            # use "sitename:code; User:username"
            script_comments.append(site.sitename)
            if username:
                script_comments.append('User:' + username)
        elif username:
            # use url to user wikipage
            full_url = site.base_url(f'wiki/User:{username}')
            script_comments.append(full_url)

    values['username'] = username
    values['script_comments'] = '; '.join(script_comments)

    format_string = format_string or config.user_agent_format
    formatted = _USER_AGENT_FORMATTER.format(format_string, **values)

    # clean up after any blank components
    return formatted.replace('()', '').replace('  ', ' ').strip()


def fake_user_agent() -> str:  # pragma: no cover
    """Return a fake user agent."""
    try:
        from fake_useragent import UserAgent
    except ImportError:
        raise ImportError(  # Actually complain when fake_useragent is missing.
            'fake_useragent must be installed to get fake UAs.')
    return UserAgent().random


def request(site: pywikibot.site.BaseSite,
            uri: str | None = None,
            headers: dict | None = None,
            **kwargs) -> requests.Response:
    """Request to Site with default error handling and response decoding.

    See :py:obj:`requests.Session.request` for additional parameters.

    The optional uri is a relative uri from site base uri including the
    document root '/'.

    .. version-changed:: 7.0
       The *body* parameter was removed; use *data* instead.
    .. version-changed:: 8.2
       A *protocol* parameter can be given which is passed to the
       :meth:`family.Family.base_url` method.

    :param site: The Site to connect to
    :param uri: The URI to retrieve
    :keyword CodecInfo or str or None charset: Either a valid charset
        (usable for `str.decode()`) or None to automatically chose the
        charset from the returned header (defaults to latin-1).
    :keyword str | None protocol: A url scheme
    :return: The received data Response
    """
    kwargs.setdefault('verify', site.verify_SSL_certificate())
    if not headers:
        headers = {}
        format_string = None
    else:
        format_string = headers.get('user-agent')
    headers['user-agent'] = user_agent(site, format_string)

    baseuri = site.base_url(uri, protocol=kwargs.pop('protocol', None))
    if getattr(site, '_oauth_disabled', False):
        kwargs.setdefault('auth', None)
    r = fetch(baseuri, headers=headers, **kwargs)
    retry_after = r.headers.get('retry-after', '0')
    # literal of retry_after may int or float (T414197)
    site.throttle.retry_after = int(float(retry_after))
    return r


def get_authentication(uri: str) -> config.AuthCredentials | None:
    """Retrieve authentication token.

    :param uri: The URI to access
    :return: Authentication token
    """
    parsed_uri = urlparse(uri)
    netloc_parts = parsed_uri.netloc.split('.')
    netlocs = [parsed_uri.netloc] + ['.'.join(['*'] + netloc_parts[i + 1:])
                                     for i in range(len(netloc_parts))]
    for path in netlocs:
        if path in config.authenticate:
            credentials = config.authenticate[path]
            if not isinstance(credentials, tuple):
                reason = 'It should be a tuple of 2 or 4 strings.'
            elif len(credentials) not in (2, 4):
                reason = ('It should contain 2 or 4 items, '
                          f'not {len(credentials)}.')
            elif not all(isinstance(item, str) for item in credentials):
                reason = 'All items should be strings.'
            else:
                return credentials

            warn(f'config.authenticate[{path!r}] has invalid value.\n'
                 f'{reason}\n'
                 f'See {pywikibot.__url__}/OAuth for more info.', stacklevel=2)

    return None


def _is_oauth1_tuple(
    auth: config.AuthCredentials | requests.auth.AuthBase | None,
) -> TypeGuard[tuple[str, str, str, str]]:
    """Return whether auth has the OAuth 1.0a credential tuple format."""
    return isinstance(auth, tuple) and len(auth) == 4


def _prepare_authentication(
    auth: config.AuthCredentials | requests.auth.AuthBase | None,
) -> tuple[str, str] | requests.auth.AuthBase | None:
    """Convert OAuth 1.0a credentials to a Requests authentication handler."""
    if not _is_oauth1_tuple(auth):
        # TypeGuard only narrows the positive branch.
        return cast('tuple[str, str] | requests.auth.AuthBase | None', auth)

    if isinstance(requests_oauthlib, ImportError):
        raise ModuleNotFoundError(f"""{requests_oauthlib}. Install it with

    pip install requests_oauthlib
""")

    return requests_oauthlib.OAuth1(*auth)


def error_handling_callback(response: requests.Response | Exception) -> None:
    """Raise exceptions and log alerts.

    :param response: Response returned by Session.request() or Exception
        raised during request.
    """
    # TODO: do some error correcting stuff
    if isinstance(response, requests.exceptions.SSLError) \
       and 'certificate verify failed' in str(response):
        raise FatalServerError(str(response))

    if isinstance(response, requests.ConnectionError):
        msg = str(response)

        is_known_connection_error = (
            ('NewConnectionError' in msg or 'NameResolutionError' in msg)
            and any(f'[Errno {errno}]' in msg for errno in (-2, 8, 11001))
        )

        is_socks_disconnect = all(
            text in msg
            for text in (
                'NewConnectionError',
                'SOCKSConnection',
                'Connection closed unexpectedly',
            )
        )

        if is_known_connection_error or is_socks_disconnect:
            raise ConnectionError(response)

    # catch requests.ReadTimeout and requests.ConnectTimeout and convert
    # it to ServerError
    if isinstance(response, requests.Timeout):
        raise ServerError(response)

    if isinstance(response, ValueError):
        # MissingSchema, InvalidSchema, InvalidURL, InvalidHeader
        raise FatalServerError(str(response))

    if isinstance(response, Exception):
        with suppress(Exception):
            # request exception may contain response and request attribute
            error('An error occurred for uri ' + response.request.url)
        raise response from None

    if response.status_code == HTTPStatus.REQUEST_URI_TOO_LONG:
        raise Client414Error(HTTPStatus(response.status_code).description)

    if response.status_code == HTTPStatus.GATEWAY_TIMEOUT:
        raise Server504Error(
            f'Server {urlparse(response.url).netloc} timed out')

    if (not response.ok
            and response.status_code >= HTTPStatus.INTERNAL_SERVER_ERROR):
        raise ServerError(
            f'{response.status_code} Server Error: {response.reason}')

    # TODO: shall it raise? this might break some code, TBC
    # response.raise_for_status()

    # HTTP status 207 is also a success status for Webdav FINDPROP,
    # used by the version module.
    if response.status_code not in (HTTPStatus.OK, HTTPStatus.MULTI_STATUS):
        warning(f'Http response status {response.status_code}')


def fetch(uri: str,
          method: str = 'GET',
          headers: dict[str, str] | None = None,
          default_error_handling: bool = True,
          use_fake_user_agent: bool | str = False,
          **kwargs) -> requests.Response | Exception:
    """HTTP request.

    .. version-changed:: 7.0
        The *body* parameter was removed; use *data* instead.
    .. version-changed:: 11.8
       Avoid mutating headers inputs.
    .. version-changed:: 11.9
       Streamed responses no longer read the body to detect its encoding.
    .. version-changed:: 12.0
       Take the *timeout* keyword parameter into account.

    See :py:obj:`requests.Session.request` for parameters.

    :param uri: URL to send
    :param method: HTTP method of the request (default: GET)
    :param headers: Dictionary of headers of the request
    :param default_error_handling: Use default error handling
    :param use_fake_user_agent: Set to True to use fake UA, False to use
        pywikibot's UA, str to specify own UA. This behaviour might be
        overridden by domain in config.

    :keyword auth: Authentication handler. If omitted, authentication is
        read from :attr:`config.authenticate`; use ``None`` to disable
        configured authentication.
    :keyword callbacks: Methods to call once data is fetched
    :type callbacks: list of callable
    :keyword charset: Either a valid charset (usable for str.decode())
        or None to automatically choose the charset from the returned
        header (defaults to latin-1 when not streaming)
    :type charset: CodecInfo, str, None
    :keyword bool stream: Defer reading the response body until consumed.
        When True, use the explicit *charset* or retain the encoding
        chosen by requests from the response headers, without inspecting
        the body.
    :keyword int | float | tuple(int | float) timeout: How many seconds
        to wait for the server to send data before giving up. If not
        given, :attr:`config.socket_timeout` is used.
    :keyword verify: Verify the SSL certificate (default is True)
    :type verify: bool or path to certificates
    """
    # Change user agent depending on fake UA settings.
    # Set header to new UA if needed.
    headers = (headers or {}) | config.extra_headers

    def assign_fake_user_agent(use_fake_user_agent, uri):
        uri_domain = urlparse(uri).netloc
        use_fake_user_agent = config.fake_user_agent_exceptions.get(
            uri_domain, use_fake_user_agent)

        if use_fake_user_agent is False:
            return user_agent()
        if use_fake_user_agent is True:
            return fake_user_agent()
        if use_fake_user_agent and isinstance(use_fake_user_agent, str):
            return use_fake_user_agent  # Custom UA.
        raise ValueError('Invalid parameter: '
                         f'{use_fake_user_agent=!s}')

    def assign_user_agent(user_agent_format_string):
        if not user_agent_format_string or '{' in user_agent_format_string:
            return user_agent(None, user_agent_format_string)
        # do nothing, it is already a UA
        return user_agent_format_string

    # If not already specified.
    if 'user-agent' not in headers:
        # Get fake UA exceptions from `fake_user_agent_exceptions` config.
        headers['user-agent'] = assign_fake_user_agent(use_fake_user_agent,
                                                       uri)
    # Already specified.
    else:
        headers['user-agent'] = assign_user_agent(headers.get('user-agent'))

    callbacks = list(kwargs.pop('callbacks', []))
    # error_handling_callback will be executed first.
    if default_error_handling:
        callbacks.insert(0, error_handling_callback)

    charset = kwargs.pop('charset', None)

    if 'auth' in kwargs:
        auth = kwargs.pop('auth')
    else:
        auth = get_authentication(uri)
    auth = _prepare_authentication(auth)

    if 'timeout' in kwargs:
        timeout = kwargs.pop('timeout')
    else:
        timeout = config.socket_timeout

    try:
        # Note that the connections are pooled which mean that a future
        # HTTPS request can succeed even if the certificate is invalid and
        # verify=True, when a request with verify=False happened before
        response = session.request(method, uri,
                                   headers=headers, auth=auth, timeout=timeout,
                                   **kwargs)
    except Exception as e:
        response = e
    else:
        if kwargs.get('stream'):
            if charset is not None:
                response.encoding = charset
        else:
            response.encoding = _decide_encoding(response, charset)

    for callback in callbacks:
        # Note: error_handling_callback raises the Exception
        callback(response)

    return response


# Extract charset (from content-type header)
CHARSET_RE = re.compile(
    r'charset\s*=\s*(?P<q>[\'"]?)(?P<charset>[^\'",;>/]+)(?P=q)',
    flags=re.IGNORECASE,
)


def get_charset_from_content_type(content_type: str) -> str | None:
    """Get charset from the content-type header.

    .. version-added:: 7.3
    """
    m = CHARSET_RE.search(content_type)
    if not m:
        return None
    charset = m['charset'].strip('"\' ').lower()
    # Convert to python correct encoding names
    if re.sub(r'[ _\-]', '', charset) == 'xeucjp':
        charset = 'euc_jp'
    else:
        # fix cp encodings (T304830, T307760, T312230)
        # remove delimiter in front of the code number
        # replace win/windows with cp
        # remove language code in front of win/windows
        charset = re.sub(
            r'\A(?:cp[ _\-]|(?:[a-z]+[_\-]?)?win(?:dows)?[_\-]?)(\d{3,4})',
            r'cp\1', charset)
    return charset


def _get_encoding_from_response_headers(
    response: requests.Response
) -> str | None:
    """Return charset given by the response header."""
    content_type = response.headers.get('content-type')

    if not content_type:
        return None

    charset = get_charset_from_content_type(content_type)
    if charset:
        header_encoding = charset
    elif 'json' in content_type:
        # application/json | application/sparql-results+json
        header_encoding = 'utf-8'
    elif 'xml' in content_type:
        header = response.content[:100].splitlines()[0]  # bytes
        m = re.search(
            br'encoding=(["\'])(?P<encoding>.+?)\1', header)
        header_encoding = m['encoding'].decode('utf-8') if m else 'utf-8'
    else:
        header_encoding = None

    return header_encoding


def _decide_encoding(response: requests.Response,
                     charset: str | None = None) -> str | None:
    """Detect the response encoding.

    .. version-changed:: 10.1
       retrieve charset from `Accept-Charset` list which may look like
       `'ISO-8859-1,utf-8;q=0.7,*;q=0.7'`.

    :meta public:
    """
    def _try_decode(content: bytes, encoding: str | None) -> str | None:
        """Helper function to try decoding."""
        if encoding is None:
            return None

        try:
            content.decode(encoding)
        except LookupError:
            pywikibot.warning(
                'Unknown or invalid encoding %r for %s',
                encoding, response.url)
        except UnicodeDecodeError as e:
            pywikibot.warning('%s found in %r', e, content)
        else:
            return encoding

        return None  # let chardet do the job

    header_encoding = _get_encoding_from_response_headers(response)
    if header_encoding is None:
        pywikibot.log('Http response does not contain a charset.')

    if charset is None:
        charset = response.request.headers.get('accept-charset', '')
        charset = charset.split(',', 1)[0].split(';', 1)[0].strip() or None

    # No charset requested, or in request headers or response headers.
    # Defaults to latin1.
    if charset is None:
        return _try_decode(response.content, header_encoding or 'latin1')

    if header_encoding is None:
        return _try_decode(response.content, charset)

    # Both charset and header_encoding are available.
    header_codecs = charset_codecs = None
    with suppress(LookupError):
        header_codecs = codecs.lookup(header_encoding)

    with suppress(LookupError):
        charset_codecs = codecs.lookup(charset)

    if header_codecs and charset_codecs and header_codecs != charset_codecs:
        pywikibot.warning(
            'Encoding "%s" requested but "%s" received in the '
            'response header.',
            charset, header_encoding)

    return _try_decode(response.content, header_encoding) \
        or _try_decode(response.content, charset)
