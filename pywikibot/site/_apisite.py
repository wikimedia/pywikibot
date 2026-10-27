#
# (C) Pywikibot team, 2008-2026
#
# Distributed under the terms of the MIT license.
#
"""Objects representing API interface to MediaWiki site."""
from __future__ import annotations

import datetime
import re
import time
import webbrowser
from collections import defaultdict
from contextlib import suppress
from textwrap import fill
from typing import TYPE_CHECKING, Any, Literal, NamedTuple, TypeVar
from warnings import warn

import pywikibot
from pywikibot import bot, login
from pywikibot.comms import http
from pywikibot.data import api
from pywikibot.exceptions import (
    AbuseFilterDisallowedError,
    APIError,
    ArticleExistsConflictError,
    CaptchaError,
    CascadeLockedPageError,
    CircularRedirectError,
    EditConflictError,
    Error,
    InconsistentTitleError,
    InterwikiRedirectPageError,
    IsNotRedirectPageError,
    LockedNoPageError,
    LockedPageError,
    NoCreateError,
    NoPageError,
    NoSiteLinkError,
    NoUsernameError,
    PageCreatedConflictError,
    PageDeletedConflictError,
    PageRelatedError,
    PageSaveRelatedError,
    ServerError,
    SiteDefinitionError,
    SpamblacklistError,
    TitleblacklistError,
)
from pywikibot.site._basesite import BaseSite
from pywikibot.site._decorators import need_right
from pywikibot.site._extensions import (
    EchoMixin,
    FlaggedRevsMixin,
    GeoDataMixin,
    GlobalBlockingMixin,
    GlobalUsageMixin,
    LinterMixin,
    PageImagesMixin,
    PageViewInfoMixin,
    ProofreadPageMixin,
    TextExtractsMixin,
    ThanksMixin,
    UrlShortenerMixin,
    WikibaseClientMixin,
)
from pywikibot.site._generators import GeneratorsMixin
from pywikibot.site._interwikimap import _InterwikiMap
from pywikibot.site._namespace import Namespace, NamespaceArgType
from pywikibot.site._siteinfo import Siteinfo
from pywikibot.site._tokenwallet import TokenWallet
from pywikibot.site._upload import Uploader
from pywikibot.tools import (
    MediaWikiVersion,
    cached,
    deprecated,
    deprecated_args,
    deprecated_signature,
    merge_unique_dicts,
    normalize_username,
)
from pywikibot.tools.collections import RateLimit


if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from pywikibot.page import BasePage

    _CompType = int | str | pywikibot.page.Page | pywikibot.page.Revision
    _RequestWrapperT = TypeVar('_RequestWrapperT', bound='api._RequestWrapper')


__all__ = ('APISite', )

_mw_msg_cache: defaultdict[str, dict[str, str]] = defaultdict(dict)

CAPTCHA_TYPES = {'math', 'simple'}


class _OnErrorExc(NamedTuple):
    exception: Exception
    on_new_page: bool | None


class APISite(
    BaseSite,
    EchoMixin,
    FlaggedRevsMixin,
    GeneratorsMixin,
    GeoDataMixin,
    GlobalBlockingMixin,
    GlobalUsageMixin,
    LinterMixin,
    PageImagesMixin,
    PageViewInfoMixin,
    ProofreadPageMixin,
    TextExtractsMixin,
    ThanksMixin,
    UrlShortenerMixin,
    WikibaseClientMixin,
):

    """API interface to MediaWiki site.

    Do not instantiate directly; use :py:obj:`pywikibot.Site` function.
    """

    def __init__(
        self,
        code: str,
        fam: str | pywikibot.family.Family | None = None,
        user: str | None = None
    ) -> None:
        """Initializer."""
        super().__init__(code, fam, user)
        self._oauth_disabled = False
        self._globaluserinfo: dict[int | str, Any] = {}
        self._interwikimap = _InterwikiMap(self)
        self._msgcache: dict[str, str] = {}
        self._paraminfo = api.ParamInfo(self)
        self._siteinfo = Siteinfo(self)
        self._tokens = TokenWallet(self)
        self._loginstatus = login.LoginStatus.NOT_ATTEMPTED
        with suppress(SiteDefinitionError):
            self.login(cookie_only=True)

    def __getstate__(self) -> dict[str, Any]:
        """Remove TokenWallet before pickling, for security reasons."""
        state = super().__getstate__()
        del state['_tokens']
        del state['_interwikimap']
        return state

    def __setstate__(self, state: dict[str, Any]) -> None:
        """Restore things removed in __getstate__."""
        super().__setstate__(state)
        self._interwikimap = _InterwikiMap(self)
        self._tokens = TokenWallet(self)

    def interwiki(self, prefix: str) -> BaseSite:
        """Return the site for a corresponding interwiki prefix.

        :raises pywikibot.exceptions.SiteDefinitionError: if the url
            given in the interwiki table doesn't match any of the
            existing families.
        :raises KeyError: If the prefix is not an interwiki prefix.
        """
        return self._interwikimap[prefix].site

    def interwiki_prefix(self, site: BaseSite) -> list[str]:
        """Return the interwiki prefixes going to that site.

        The interwiki prefixes are ordered first by length (shortest first)
        and then alphabetically. :py:obj:`interwiki(prefix)` is not
        guaranteed to equal ``site`` (i.e. the parameter passed to this
        function).

        :param site: The targeted site, which might be its own.
        :raises KeyError: If there is no interwiki prefix for that site.
        """
        assert site is not None, 'Site must not be None'
        prefixes = set()
        for path in site._interwiki_urls():
            # the interwiki map holds full URLs with a $1 placeholder
            url = site.base_url(path.replace('{}', '$1'))
            prefixes.update(self._interwikimap.get_by_url(url))
        if not prefixes:
            raise KeyError(
                f"There is no interwiki prefix to '{site}'")
        return sorted(prefixes, key=lambda p: (len(p), p))

    def local_interwiki(self, prefix: str) -> bool:
        """Return whether the interwiki prefix is local.

        A local interwiki prefix is handled by the target site like a
        normal link. So if that link also contains an interwiki link it
        does follow it as long as it's a local link.

        :raises pywikibot.exceptions.SiteDefinitionError: if the url
            given in the interwiki table doesn't match any of the
            existing families.
        :raises KeyError: If the prefix is not an interwiki prefix.
        """
        return self._interwikimap[prefix].local

    @staticmethod
    def fromDBName(  # noqa: N802
        dbname: str,
        site: BaseSite | None = None
    ) -> BaseSite:
        """Create a site from a database name using the sitematrix.

        .. version-changed:: 8.3.3
           Changed from classmethod to staticmethod.

        :param dbname: Database name
        :param site: Site to load sitematrix from (default meta.wikimedia.org)
        :return: Site object for the database name
        """
        # TODO this only works for some WMF sites
        if not site:
            site = pywikibot.Site('meta')
        param = {
            'action': 'sitematrix',
            'smlangprop': 'site',
            'smsiteprop': ('code', 'dbname'),
            'formatversion': 2,
        }
        req = site._request(expiry=datetime.timedelta(days=10),
                            parameters=param)
        data = req.submit()
        for key, val in data['sitematrix'].items():
            if key == 'count':
                continue
            if 'site' in val:
                for m_site in val['site']:
                    if m_site['dbname'] == dbname:
                        # extract site from dbname
                        family = m_site['code']
                        code = dbname.removesuffix(family).replace('_', '-')
                        if family == 'wiki':
                            family = 'wikipedia'
                        return pywikibot.Site(code, family)
            else:  # key == 'specials'
                for m_site in val:
                    if m_site['dbname'] == dbname:
                        url = m_site['url'] + '/w/index.php'
                        return pywikibot.Site(url=url)
        raise ValueError(f'Cannot parse a site out of {dbname}.')

    def _generator(
        self,
        gen_class: type[_RequestWrapperT],
        type_arg: str | None = None,
        namespaces: NamespaceArgType = None,
        total: int | None = None,
        **args: Any
    ) -> _RequestWrapperT:
        """Convenience method that returns an API generator.

        All generic keyword arguments are passed as MW API parameter
        except for 'g_content' which is passed as a normal parameter to
        the generator's Initializer.

        :param gen_class: The type of generator to construct (must be a
            subclass of pywikibot.data.api._RequestWrapper)
        :param type_arg: Query type argument to be passed to generator's
            constructor unchanged (not all types require this)
        :param namespaces: If not None, limit the query to namespaces in
            this list
        :param total: If not None, limit the generator to yielding this
            many items in total
        :return: Iterable with parameters set
        :raises KeyError: A namespace identifier was not resolved
        :raises TypeError: A namespace identifier has an inappropriate
            type such as NoneType or bool
        """
        req_args: dict[str, Any] = {'site': self}
        if 'g_content' in args:
            req_args['g_content'] = args.pop('g_content')
        if 'parameters' in args:
            req_args.update(args)
        else:
            req_args['parameters'] = args
        if type_arg is not None:
            gen = gen_class(type_arg, **req_args)
        else:
            gen = gen_class(**req_args)
        if namespaces is not None:
            gen.set_namespace(namespaces)
        gen.set_maximum_items(total)
        return gen

    @staticmethod
    def _request_class(kwargs: dict[str, Any]) -> type[api.Request]:
        """Get the appropriate class.

        Inside this class kwargs use the parameters mode but
        QueryGenerator may use the old kwargs mode.
        """
        # This checks expiry in kwargs and not kwargs['parameters'] so it won't
        # create a CachedRequest when there is an expiry in an API parameter
        # and kwargs here are actually in parameters mode.
        if 'expiry' in kwargs and kwargs['expiry'] is not None:
            return api.CachedRequest
        return api.Request

    def _request(self, **kwargs: Any) -> api.Request:
        """Create a request by forwarding all parameters directly."""
        if 'expiry' in kwargs and kwargs['expiry'] is None:
            del kwargs['expiry']

        return self._request_class(kwargs)(site=self, **kwargs)

    def simple_request(self, **kwargs: Any) -> api.Request:
        """Create a request by defining all kwargs as parameters.

        .. version-added:: 7.1
           `_simple_request` becomes a public method
        """
        return self._request_class({'parameters': kwargs}).create_simple(
            self, **kwargs)

    def logged_in(self) -> bool:
        """Verify the bot is logged into the site as the expected user.

        The expected usernames are those provided as the user parameter
        at instantiation.
        """
        if not hasattr(self, '_userinfo'):
            return False

        if 'anon' in self.userinfo or not self.userinfo.get('id'):
            return False

        if not self.userinfo.get('name'):
            return False

        return self.userinfo['name'] == self.username()

    def is_oauth_token_available(self) -> bool:
        """Check whether OAuth token is set for this site."""
        if getattr(self, '_oauth_disabled', False):
            return False
        auth_token = http.get_authentication(self.base_url(''))
        return auth_token is not None and len(auth_token) == 4

    def _is_global_user_override(self) -> bool:
        """Return whether this site uses the global ``-user`` option."""
        override = bot._user_override
        return (
            override is not None
            and self.family.name == override[0]
            and self.code == override[1]
            and normalize_username(override[2]) == self.username()
        )

    def login(
        self,
        autocreate: bool = False,
        user: str | None = None,
        *,
        cookie_only: bool = False
    ) -> None:
        """Log the user in if not already logged in.

        .. version-changed:: 8.0
           lazy load cookies when logging in. This was dropped in 8.0.4
        .. version-changed:: 8.0.4
           the *cookie_only* parameter was added and cookies are loaded
           whenever the site is initialized.

        .. seealso:: :api:`Login`

        :param autocreate: If true, allow auto-creation of the account
            using unified login
        :param user: Bot user name. Overrides the username set by
            BaseSite initializer parameter or user config setting
        :param cookie_only: Only try to login from cookie but do not
            force to login with username/password settings.

        :raises pywikibot.exceptions.NoUsernameError: Username is not
            recognised by the site.
        """
        # TODO: this should include an assert that loginstatus
        #       is not already IN_PROGRESS, however the
        #       login status may be left 'IN_PROGRESS' because
        #       of exceptions or if the first method of login
        #       (below) is successful. Instead, log the problem,
        #       to be increased to 'warning' level once majority
        #       of issues are resolved.
        if self._loginstatus == login.LoginStatus.IN_PROGRESS:
            pywikibot.log(
                '%r.login() called when a previous login was in progress.',
                self)

        # There are several ways that the site may already be
        # logged in, and we do not need to hit the server again.
        # logged_in() is False if _userinfo exists, which means this
        # will have no effect for the invocation from api.py
        if self.logged_in():
            self._loginstatus = login.LoginStatus.AS_USER
            return

        # check whether a login cookie already exists for this user
        # or check user identity when OAuth enabled
        self._loginstatus = login.LoginStatus.IN_PROGRESS
        if user:
            self._username = normalize_username(user)

        # load the password for self.username from cookie file
        http.cookie_jar.load(self.username(), ignore_discard=True)

        try:
            del self.userinfo  # force reload
            if self.userinfo['name'] == self.user():
                self._loginstatus = login.LoginStatus.AS_USER
                return

        # May occur if you are not logged in (no API read permissions).
        except APIError:
            pass
        except NoUsernameError:
            if not autocreate:
                raise

        if self.is_oauth_token_available():
            if (self.userinfo['name'] != self.username()
                    and self._is_global_user_override()):
                oauth_user = self.userinfo['name']
                self._oauth_disabled = True
                pywikibot.info(
                    'OAuth authentication on %s uses %s; '
                    'ignoring it because -user:%s was given.',
                    self, oauth_user, self.username())
                del self.userinfo
                self._loginstatus = login.LoginStatus.NOT_ATTEMPTED
                self.login(autocreate=autocreate, user=user,
                           cookie_only=cookie_only)
                return

            if self.userinfo['name'] == self.username():
                error_msg = f'Logging in on {self} via OAuth failed'
            elif self.username() is None:
                error_msg = ('No username has been defined in your '
                             'user config file: you have to add in this '
                             'file the following line:\n'
                             f"usernames['{self.family}'][{self.lang!r}]= "
                             f"{self.userinfo['name']!r}")
            else:
                error_msg = (f'Logged in on {self} via OAuth as '
                             f"{self.userinfo['name']}, but "
                             f'expect as {self.username()}')

            raise NoUsernameError(error_msg)

        if not cookie_only:
            login_manager = login.ClientLoginManager(site=self,
                                                     user=self.username())
            if login_manager.login(retry=True, autocreate=autocreate):
                self._username = login_manager.username
                del self.userinfo  # force reloading

                # load userinfo
                if self.userinfo['name'] == self.username():
                    self._loginstatus = login.LoginStatus.AS_USER
                    return

                pywikibot.error(fill(
                    '%s != %s after %s.login() and successful '
                    '%s.login(). You should probably delete the cookie '
                    'file "pywikibot-%s.lwp" and re-login. You may use '
                    'the login script.',
                    self.userinfo['name'],
                    self.username(),
                    type(self).__name__,
                    type(login_manager).__name__,
                    self.username(),
                    77
                ))

        self._loginstatus = login.LoginStatus.NOT_LOGGED_IN  # failure

    def _relogin(self) -> None:
        """Force a login sequence without logging out, using the current user.

        This is an internal function which is used to re-login when the
        internal login state does not match the state we receive from
        the site.
        """
        del self.userinfo
        self._loginstatus = login.LoginStatus.NOT_LOGGED_IN
        self.login()

    def logout(self) -> None:
        """Logout of the site and load details for the logged out user.

        Also logs out of the global account if linked to the user.

        .. seealso:: :api:`Logout`

        :raises APIError: Logout is not available when OAuth enabled.
        """
        if self.is_oauth_token_available():
            pywikibot.warning('Using OAuth suppresses logout function')

        # check if already logged out to avoid requiring logging in
        if self._loginstatus != login.LoginStatus.NOT_LOGGED_IN:
            req_params = {'action': 'logout', 'token': self.tokens['csrf']}
            uirequest = self.simple_request(**req_params)
            uirequest.submit()
            self._loginstatus = login.LoginStatus.NOT_LOGGED_IN

        # Reset tokens and user properties
        del self.userinfo
        self.tokens.clear()
        self._paraminfo = api.ParamInfo(self)

        # Clear also cookies for site's second level domain (T224712)
        api._invalidate_superior_cookies(self.family)

    @property
    def file_extensions(self) -> list[str]:
        """File extensions enabled on the wiki.

        .. version-added:: 8.4
        .. version-changed:: 9.2
           also include extensions from the image repository
        """
        ext = self.siteinfo.get('fileextensions')
        if self.has_image_repository:
            ext.extend(self.image_repository().siteinfo.get('fileextensions'))
        return sorted({e['ext'] for e in ext})

    @property
    def maxlimit(self) -> int:
        """Get the maximum limit of pages to be retrieved.

        .. version-added:: 7.0
        """
        parameter = self._paraminfo.parameter('query+info', 'prop')
        assert parameter is not None
        if self.logged_in() and self.has_right('apihighlimits'):
            return int(parameter['highlimit'])

        return int(parameter['limit'])  # T78333, T161783

    def ratelimit(self, action: str) -> RateLimit:
        """Get the rate limit for a given action.

        This method get the ratelimit for a given action and returns a
        :class:`tools.collections.RateLimit` namedtuple which has the
        following fields and properties:

        - ``group`` --- The current user group  returned by the API. If
          the user is not logged in, the group will be 'ip'.
        - ``hits`` --- rate limit hits; API requests should not exceed
          this limit value for the given action.
        - ``seconds`` --- time base in seconds for the maximum hits
        - ``delay`` --- *(property)* calculated as seconds per hits
          which may be used for wait cycles.
        - ``ratio`` --- *(property)* inverse of delay, calculated as
          hits per seconds. The result may be Infinite.

        If the user has 'noratelimit' rights, :meth:`maxlimit` is used
        for ``hits`` and ``seconds`` will be 0. 'noratelimit' is
        returned as group parameter in that case.

        If no rate limit is found for the given action, :meth:`maxlimit`
        is used for ``hits`` and ``seconds`` will be
        :ref:`config.put_throttle<Settings to Avoid Server Overload>`.
        As group parameter 'unknown' is returned in that case.

        **Examples:**

        This is an example for a bot user which is not logged in. The
        rate limit user group is 'ip'

        >>> site = pywikibot.Site()
        >>> limit = site.ratelimit('edit')  # get rate limit for 'edit' action
        >>> limit
        RateLimit(group='ip', hits=5, seconds=60)
        >>> limit.delay  # delay and ratio must be get as attributes
        12.0
        >>> site.ratelimit('purge').hits  # get purge hits
        30
        >>> group, *limit = site.ratelimit('urlshortcode')
        >>> group  # the user is not logged in, we get 'ip' as group
        'ip'
        >>> limit  # starred assignment is allowed for the fields
        [10, 120]

        After login to the site and the rate limit will change. The
        limit user group might be 'user':

        >>> limit = site.ratelimit('edit')  # doctest: +SKIP
        >>> limit  # doctest: +SKIP
        RateLimit(group='user', hits=90, seconds=60)
        >>> limit.ratio  # doctest: +SKIP
        1.5
        >>> limit = site.ratelimit('urlshortcode')  # no action limit found
        >>> group, *limits = limit
        >>> group  # doctest: +SKIP
        'unknown'  # the group is 'unknown' because action was not found
        >>> limits  # doctest: +SKIP
        (50, 10)  # hits is maxlimit and seconds is config.put_throttle
        >>> site.maxlimit, pywikibot.config.put_throttle
        (50, 10)

        If a user is logged in and has no rate limit, e.g bot accounts,
        we always get a default RateLimit namedtuple like this:

        >>> site.has_right['noratelimit']  # doctest: +SKIP
        True
        >>> limit = site.ratelimit('any_action')  # maxlimit is used
        >>> limit # doctest: +SKIP
        RateLimit(group='noratelimit', hits=500, seconds=0)
        >>> limit.delay, limit.ratio  # doctest: +SKIP
        (0.0, inf)

        .. note:: It is not verified whether ``action`` parameter has a
           valid value.
        .. seealso::
           - :class:`tools.collections.RateLimit` for RateLimit examples.
           - :api:`Ratelimit`
        .. version-added:: 9.0

        :param action: Action which might be limited
        :return: RateLimit tuple with ``group``, ``hits`` and ``seconds``
            fields and properties for ``delay`` and ``ratio``.
        """
        ratio = 0
        for key, value in self.userinfo['ratelimits'].get(action, {}).items():
            h, s = value['hits'], value['seconds']
            # find the highest ratio hits per seconds
            if h / s > ratio:
                limit = value
                limit['group'] = key
                ratio = h / s

        if not ratio:  # no limits found
            limit = {'hits': self.maxlimit}
            if self.has_right('noratelimit'):
                limit['group'] = 'noratelimit'
            else:
                limit['seconds'] = pywikibot.config.put_throttle

        return RateLimit(**limit)

    @property
    def userinfo(self) -> dict[str, Any]:
        """Retrieve userinfo from site and store in _userinfo attribute.

        To force retrieving userinfo ignoring cache, just delete this
        property.

        **Usage**

        >>> site = pywikibot.Site('test')
        >>> info = site.userinfo
        >>> info['id']  # returns 0 if no ip user
        ... # doctest: +SKIP
        0
        >>> info['name']  # username or ip
        ...
        ... # doctest: +SKIP
        '92.198.174.192'
        >>> info['groups']
        ['*']
        >>> info['rights']  # doctest: +ELLIPSIS
        ['createaccount', 'autocreateaccount', 'read', 'edit', ...]
        >>> info['messages']
        False
        >>> del site.userinfo  # delete userinfo cache
        >>> 'blockinfo' in site.userinfo
        False
        >>> 'anon' in site.userinfo
        True

        **Useful alternatives to userinfo property**

        - :meth:`has_group` to verify the group membership
        - :meth:`has_right` to verify that the user has a given right
        - :meth:`logged_in` to verify the user is logged in to a site

        .. seealso:: :api:`Userinfo`
        .. version-changed:: 8.0
           Use API formatversion 2.
        .. version-changed:: 11.8
           Raise ServerError instead of AttributeError if response lacks
           'query' or 'userinfo' key.

        :return: A dict with the following keys and values:

          - id: user id (int)
          - name: username (if user is logged in)
          - anon: present if user is not logged in
          - groups: list of groups (could be empty)
          - rights: list of rights (could be empty)
          - messages: True if user has a new message on talk page (bool)
          - blockinfo: present if user is blocked (dict)
        :raises ServerError: response lacks 'query' or 'userinfo' key.
        """
        if not hasattr(self, '_userinfo'):
            uirequest = self.simple_request(
                action='query',
                meta='userinfo',
                uiprop='blockinfo|hasmsg|groups|rights|ratelimits',
                formatversion=2,
            )
            uidata = uirequest.submit()
            if 'query' not in uidata:
                raise ServerError("API userinfo response lacks 'query' key")
            if 'userinfo' not in uidata['query']:
                raise ServerError("API userinfo response lacks 'userinfo' key")

            self._userinfo = uidata['query']['userinfo']
            if self._loginstatus != login.LoginStatus.IN_PROGRESS \
               and ('anon' in self._userinfo or not self._userinfo.get('id')):
                pywikibot.warning('No user is logged in on site %s', self)
        return self._userinfo

    @userinfo.deleter
    def userinfo(self) -> None:
        """Delete cached userinfo.

        .. version-added:: 5.5
        """
        if hasattr(self, '_userinfo'):
            del self._userinfo

    @deprecated_args(force='refresh')  # since 12.0.0
    def get_globaluserinfo(self,
                           user: str | int | None = None,
                           refresh: bool = False) -> dict[str, Any]:
        """Retrieve globaluserinfo from site and cache it.

        .. version-added:: 7.0
        .. version-changed:: 12.0
           The *force* parameter was renamed to *refresh*.

        :param user: The user name or user ID whose global info is
            retrieved. Defaults to the current user.
        :param refresh: Whether the cache should be discarded.
        :return: A dict with the following keys and values:

          - id: user id (numeric str)
          - home: dbname of home wiki
          - registration: registration date as Timestamp
          - groups: list of groups (could be empty)
          - rights: list of rights (could be empty)
          - editcount: global editcount

        :raises TypeError: Inappropriate argument type of 'user'
        """
        param: dict[str, int | str] = {}
        if user is None:
            user = self.username()
            assert isinstance(user, str)
        elif isinstance(user, str):
            param = {'guiuser': user}
        elif isinstance(user, int):
            param = {'guiid': user}
        else:
            raise TypeError("Inappropriate argument type of 'user' "
                            f'({type(user).__name__})')

        if refresh or user not in self._globaluserinfo:
            param.update(
                action='query',
                meta='globaluserinfo',
                guiprop='groups|rights|editcount',
            )
            uirequest = self.simple_request(**param)
            uidata = uirequest.submit()
            assert 'query' in uidata, \
                   "API userinfo response lacks 'query' key"
            assert 'globaluserinfo' in uidata['query'], \
                   "API userinfo response lacks 'globaluserinfo' key"
            data = uidata['query']['globaluserinfo']
            if 'missing' not in data:
                ts = data['registration']
                data['registration'] = pywikibot.Timestamp.fromISOformat(ts)
            self._globaluserinfo[user] = data
        return self._globaluserinfo[user]

    @property
    def globaluserinfo(self) -> dict[str, Any]:
        """Retrieve globaluserinfo of the current user from site.

        To get globaluserinfo for a given user or user ID use
        :meth:`get_globaluserinfo` method instead

        .. version-added:: 3.0
        """
        return self.get_globaluserinfo()

    @globaluserinfo.deleter
    def globaluserinfo(self) -> None:
        """Delete cached globaluserinfo of current user.

        .. version-added:: 7.0
        """
        username = self.username()
        assert username is not None
        with suppress(KeyError):
            del self._globaluserinfo[username]

    @deprecated_args(force='refresh')  # since 12.0.0
    def is_blocked(self, refresh: bool = False) -> bool:
        """Return True when logged in user is blocked.

        To check whether a user can perform an action,
        the method :meth:`has_right` should be used.

        .. seealso::
           - :meth:`is_partial_blocked`
           - :meth:`User.is_blocked()<pywikibot.User.is_blocked>`
           - :attr:`userinfo`

        .. version-changed:: 7.0
           The *force* parameter was added.
        .. version-changed:: 12.0
           The *force* parameter was renamed to *refresh*.

        :param refresh: Whether the cache should be discarded.
        """
        if refresh:
            del self.userinfo
        return 'blockinfo' in self.userinfo

    @deprecated_args(force='refresh')  # since 12.0.0
    def is_partial_blocked(self, *, refresh: bool = False) -> bool:
        """Return True if the logged-in user is partially blocked.

        .. seealso::
           - :meth:`is_blocked`
           - :meth:`User.is_partial_blocked()
             <pywikibot.User.is_partial_blocked>`
           - :attr:`userinfo`

        .. version-added:: 11.0
        .. version-changed:: 12.0
           The *force* parameter was renamed to *refresh*.

        :param refresh: If True, forces reloading the data from API
        """
        if refresh:
            del self.userinfo
        return 'partial' in self.userinfo.get('blockinfo', {})

    @deprecated_args(force='refresh')  # since 12.0.0
    def is_locked(self,
                  user: str | int | None = None,
                  refresh: bool = False) -> bool:
        """Return True when given user is locked globally.

        .. seealso::
           - :meth:`is_blocked`
           - :attr:`globaluserinfo`

        .. version-added:: 7.0
        .. version-changed:: 12.0
           The *force* parameter was renamed to *refresh*.

        :param user: The user name or user ID. Defaults to the current
            user.
        :param refresh: Whether the cache should be discarded.
        """
        return 'locked' in self.get_globaluserinfo(user, refresh)

    @staticmethod
    def _max_autopromote_edits(cond: dict[str, Any]) -> int:
        """Validate autopromote rule and return max edit count needed."""
        if 'operand' in cond:
            operand = cond['operand']
            if operand not in ('&', '|'):
                raise NotImplementedError(
                    f'Unsupported autopromote operand: {operand!r}')
            return max(
                (APISite._max_autopromote_edits(v)
                 for k, v in cond.items() if k != 'operand'),
                default=0,
            )

        condname = cond.get('condname')
        params = cond.get('params', ())
        if condname == 'APCOND_EDITCOUNT':
            return max(int(params[0]) if params else 0, 0)
        if condname == 'APCOND_AGE_FROM_EDIT':
            req_age = int(params[0]) if params else 0
            return 1 if req_age > 0 else 0
        if condname == 'APCOND_AGE':
            return 0
        raise NotImplementedError(
            f'Unsupported autopromote condition: {condname!r}')

    @staticmethod
    def _eval_autopromote_condition(
        cond: dict[str, Any],
        registration: pywikibot.Timestamp | None,
        edit_count: int,
        get_nth_edit: Callable[[int], pywikibot.Timestamp | None],
    ) -> pywikibot.Timestamp | None:
        """Evaluate an autopromote rule tree into a promotion timestamp."""
        immediate = registration or pywikibot.Timestamp(1, 1, 1)
        if 'operand' in cond:
            operand = cond['operand']
            keys = sorted(
                (k for k in cond if k != 'operand'),
                key=lambda k: int(k) if str(k).isdigit() else 0,
            )
            if operand == '&':
                met: list[pywikibot.Timestamp] = []
                for k in keys:
                    res = APISite._eval_autopromote_condition(
                        cond[k], registration, edit_count, get_nth_edit)
                    if res is None:
                        return None
                    met.append(res)
                return max(met) if met else immediate
            if operand == '|':
                valid: list[pywikibot.Timestamp] = []
                for k in keys:
                    res = APISite._eval_autopromote_condition(
                        cond[k], registration, edit_count, get_nth_edit)
                    if res is not None:
                        valid.append(res)
                return min(valid) if valid else None
            raise NotImplementedError(
                f'Unsupported autopromote operand: {operand!r}')

        condname = cond.get('condname')
        params = cond.get('params', ())
        req = int(params[0]) if params else 0
        if condname == 'APCOND_EDITCOUNT':
            if req <= 0:
                return immediate
            return None if edit_count < req else get_nth_edit(req)

        if condname in ('APCOND_AGE', 'APCOND_AGE_FROM_EDIT'):
            if req <= 0:
                return immediate
            base_ts = (
                registration if condname == 'APCOND_AGE' else get_nth_edit(1)
            )
            if base_ts is None:
                return None
            return base_ts + datetime.timedelta(seconds=req)

        raise NotImplementedError(
            f'Unsupported autopromote condition: {condname!r}')

    def autoconfirmed_timestamp(
        self,
        user: pywikibot.User | str | None = None,
        refresh: bool = False,
    ) -> pywikibot.Timestamp | None:
        """Return the timestamp when the user became autoconfirmed.

        Evaluates the wiki's ``autoconfirmed`` rule from
        ``siprop=autopromote`` using the user's registration time,
        edit count, and contribution timestamps.

        .. version-added:: 12.0
        .. seealso::
           - :meth:`User.autoconfirmed_timestamp()
             <pywikibot.User.autoconfirmed_timestamp>`

        :param user: User name or :class:`pywikibot.User` object.
            Defaults to the currently logged-in user.
        :param refresh: Whether cached siteinfo and user properties
            should be refreshed from the API.
        :return: Timestamp when the user became autoconfirmed, or
            ``None`` if not yet autoconfirmed or indeterminate.
        :raises NotImplementedError: If the wiki's autopromote rule
            uses unsupported operators or conditions.
        """
        if isinstance(user, pywikibot.User):
            user_obj = (
                user if user.site == self
                else pywikibot.User(self, user.username)
            )
        else:
            username = self.user() if user is None else user
            if not username:
                return None
            user_obj = pywikibot.User(self, username)

        if (not user_obj.username or user_obj.isAnonymous()
                or user_obj.is_CIDR()):
            return None

        autopromote = self.siteinfo.get('autopromote', expiry=refresh)
        if not isinstance(autopromote, dict):
            return None
        cond = autopromote.get('autoconfirmed')
        if not isinstance(cond, dict) or not cond:
            return None

        max_edits = self._max_autopromote_edits(cond)
        if not user_obj.isRegistered(refresh):
            return None

        registration = user_obj.registration()
        edit_count = user_obj.editCount()
        contribs: list[pywikibot.Timestamp] | None = None

        def get_nth_edit(n: int) -> pywikibot.Timestamp | None:
            nonlocal contribs
            if contribs is None:
                contribs = [
                    pywikibot.Timestamp.fromISOformat(c['timestamp'])
                    for c in self.usercontribs(
                        user=user_obj.username,
                        reverse=True,
                        total=max_edits,
                        prop='timestamp',
                    )
                ]
            if n < 1 or n > len(contribs):
                return None
            return contribs[n - 1]

        result = self._eval_autopromote_condition(
            cond, registration, edit_count, get_nth_edit)
        if result is None or result == pywikibot.Timestamp(1, 1, 1):
            return None

        now = pywikibot.Timestamp.nowutc(with_tz=result.tzinfo is not None)
        if result > now:
            return None
        return result

    @deprecated_args(force='refresh')  # since 12.0.0
    def get_searched_namespaces(self, refresh: bool = False) -> set[Namespace]:
        """Retrieve the default searched namespaces for the user.

        If no user is logged in, it returns the namespaces used by
        default. Otherwise it returns the user preferences. It caches
        the last result and returns it, if the username or login status
        hasn't changed.

        .. version-changed:: 12.0
           The *force* parameter was renamed to *refresh*.

        :param refresh: Whether the cache should be discarded.
        :return: The namespaces which are searched by default.
        """
        # TODO: Integrate into _userinfo
        if (refresh or not hasattr(self, '_useroptions')
                or self.user() != self._useroptions['_name']):
            uirequest = self.simple_request(
                action='query',
                meta='userinfo',
                uiprop='options'
            )
            uidata = uirequest.submit()
            assert 'query' in uidata, \
                   "API userinfo response lacks 'query' key"
            assert 'userinfo' in uidata['query'], \
                   "API userinfo response lacks 'userinfo' key"
            self._useroptions: dict[str, Any] = uidata['query']['userinfo']['options']  # noqa: E501
            # To determine if user name has changed
            self._useroptions['_name'] = (
                None if 'anon' in uidata['query']['userinfo'] else
                uidata['query']['userinfo']['name'])
        return {ns for ns in self.namespaces.values() if ns.id >= 0
                and self._useroptions[f'searchNs{ns.id}']
                in ['1', True]}

    @property
    def articlepath(self) -> str:
        """Return article path with a ``{}`` placeholder.

        Replaces the ``$1`` placeholder from MediaWiki with a
        Python-compatible ``{}``.

        .. version-added:: 7.0

        .. version-changed:: 10.3
           raises ValueError instead of AttributeError if "$1"
           placeholder is missing.

        :raises ValueError: Missing "$1" placeholder
        """
        path = self.siteinfo['articlepath']
        if '$1' not in path:
            raise ValueError(
                f'Invalid article path "{path}": missing "$1" placeholder')
        return path.replace('$1', '{}')

    @cached
    def linktrail(self) -> str:
        """Build linktrail regex from siteinfo linktrail.

        Letters that can follow a wikilink and are regarded as part of
        this link. This depends on the linktrail setting in LanguageXx.php

        .. version-added:: 7.3

        :return: The linktrail regex.
        """
        unresolved_linktrails = {
            'br': '(?:[a-zA-ZàâçéèêîôûäëïöüùñÇÉÂÊÎÔÛÄËÏÖÜÀÈÙÑ]'
                  "|[cC]['’]h|C['’]H)*",
            'ca': "(?:[a-zàèéíòóúç·ïü]|'(?!'))*",
            'kaa': "(?:[a-zıʼ’“»]|'(?!'))*",
        }
        linktrail = self.siteinfo['linktrail']
        if linktrail == '/^()(.*)$/sD':  # empty linktrail
            return ''

        # T378787
        linktrail = linktrail.replace(r'\p{L}', r'[^\W\d_]')

        match = re.search(r'\((?:\:\?|\?\:)?\[(?P<pattern>.+?)\]'
                          r'(?P<letters>(\|.)*)\)?\+\)', linktrail)
        if not match:
            with suppress(KeyError):
                return unresolved_linktrails[self.code]
            raise KeyError(f'"{self.code}": No linktrail pattern extracted '
                           f'from "{linktrail}"')

        pattern = match['pattern']
        letters = match['letters']

        if r'x{' in pattern:
            pattern = re.sub(r'\\x\{([A-F0-9]{4})\}',
                             lambda match: chr(int(match[1], 16)),
                             pattern)
        if letters:
            pattern += ''.join(letters.split('|'))
        return f'[{pattern}]*'

    @staticmethod
    @deprecated_signature(since='11.7.0')
    def assert_valid_iter_params(
        msg_prefix: str,
        /,
        start: datetime.datetime | int | str,
        end: datetime.datetime | int | str,
        reverse: bool,
        *,
        is_ts: bool = True
    ) -> None:
        """Validate iterating API parameters.

        .. version-changed:: 11.7
           *msg_prefix* is now positional-only and *is_ts* is now
           keyword-only. If *start* and *end* are ``datetime`` objects,
           *is_ts* is always treated as ``True``. A ``ValueError`` is
           raised instead of ``AssertionError`` when *start* and *end*
           are in wrong order.

        :param msg_prefix: The calling method name
        :param start: The start value to compare
        :param end: The end value to compare
        :param reverse: The reverse option
        :param is_ts: When comparing timestamps (with :code:`is_ts=True`)
            the start is usually greater than end. Comparing titles this
            is vice versa.
        :raises TypeError: The *start* and *end* values are not
            comparable types.
        :raises ValueError: The *start* and *end* values are in the wrong
            order.
        """
        if not (isinstance(end, type(start)) or isinstance(start, type(end))):
            raise TypeError(
                f'start ({start!r}) and end ({end!r}) must be comparable')

        if isinstance(start, datetime.datetime):
            is_ts = True

        if reverse ^ is_ts:
            low, high = end, start
            order = 'follow'
        else:
            low, high = start, end
            order = 'precede'

        if low >= high:  # type: ignore[operator]
            msg = fill(
                f"{msg_prefix}: 'start' must {order} 'end' with {reverse=} "
                f"and {is_ts=} but 'start' is '{start}' and 'end' is '{end}'."
            )
            raise ValueError(msg)

    def has_right(self, right: str) -> bool:
        """Return true if and only if the user has a specific right.

        Possible values of 'right' may vary depending on wiki settings.

        .. seealso:: :api:`Userinfo`

        :param right: A specific right to be validated
        """
        return right.lower() in self.userinfo['rights']

    def has_group(self, group: str) -> bool:
        """Return true if and only if the user is a member of specified group.

        Possible values of 'group' may vary depending on wiki settings,
        but will usually include bot.

        .. seealso:: :api:`Userinfo`
        """
        return group.lower() in self.userinfo['groups']

    def mediawiki_messages(
        self,
        keys: Iterable[str],
        lang: str | None = None
    ) -> dict[str, str]:
        """Fetch the text of a set of MediaWiki messages.

        The returned dict uses each key to store the associated message.

        .. seealso:: :api:`Allmessages`

        :param keys: MediaWiki messages to fetch
        :param lang: A language code, default is self.lang
        """
        amlang = lang or self.lang
        keys = list(keys)
        messages = _mw_msg_cache.get(amlang, {})
        missing_keys = [key for key in keys if key not in messages]

        if missing_keys:
            parameters = {'meta': 'allmessages',
                          'ammessages': missing_keys,
                          'amlang': amlang,
                          'formatversion': 2,
                          }
            msg_query = api.QueryGenerator(site=self, parameters=parameters)

            for msg in msg_query:
                if 'missing' not in msg:
                    messages[msg['name']] = msg['content']
                    _mw_msg_cache[amlang] = messages

        # Check requested keys
        result = {}
        for key in keys:
            try:
                result[key] = messages[key]
            except KeyError:
                raise KeyError(
                    f"No message '{key}' found for lang '{amlang}'")

        return result

    def mediawiki_message(
        self,
        key: str,
        lang: str | None = None
    ) -> str:
        """Fetch the text for a MediaWiki message.

        :param key: Name of MediaWiki message
        :param lang: A language code, default is self.lang
        """
        return self.mediawiki_messages([key], lang=lang)[key]

    def has_mediawiki_message(
        self,
        key: str,
        lang: str | None = None
    ) -> bool:
        """Determine if the site defines a MediaWiki message.

        :param key: Name of MediaWiki message
        :param lang: A language code, default is self.lang
        """
        return self.has_all_mediawiki_messages([key], lang=lang)

    def has_all_mediawiki_messages(
        self,
        keys: Iterable[str],
        lang: str | None = None
    ) -> bool:
        """Confirm that the site defines a set of MediaWiki messages.

        :param keys: Names of MediaWiki messages
        :param lang: A language code, default is self.lang
        """
        try:
            self.mediawiki_messages(keys, lang=lang)
        except KeyError:
            return False
        return True

    @property
    def months_names(self) -> list[tuple[str, str]]:
        """Obtain month names from the site messages.

        The list is zero-indexed, ordered by month in calendar, and
        should be in the original site language.

        :return: List of tuples (month name, abbreviation)
        """
        if hasattr(self, '_months_names'):
            return self._months_names

        months_long = ['january', 'february', 'march',
                       'april', 'may_long', 'june',
                       'july', 'august', 'september',
                       'october', 'november', 'december']
        months_short = ['jan', 'feb', 'mar', 'apr', 'may', 'jun',
                        'jul', 'aug', 'sep', 'oct', 'nov', 'dec']

        months = self.mediawiki_messages(months_long + months_short)

        self._months_names: list[tuple[str, str]] = []
        for m_l, m_s in zip(months_long, months_short):
            self._months_names.append((months[m_l], months[m_s]))

        return self._months_names

    def list_to_text(self, args: Iterable[str]) -> str:
        """Convert a list of strings into human-readable text.

        The MediaWiki messages 'and' and 'word-separator' are used as
        separator between the last two arguments. If more than two
        arguments are given, other arguments are joined using MediaWiki
        message 'comma-separator'.

        :param args: Text to be expanded
        """
        needed_mw_messages = ('and', 'comma-separator', 'word-separator')
        if not args:
            return ''

        try:
            msgs = self.mediawiki_messages(needed_mw_messages)
        except KeyError:
            raise NotImplementedError(
                f'MediaWiki messages missing: {needed_mw_messages}')

        args = list(args)
        concat = msgs['and'] + msgs['word-separator']
        return msgs['comma-separator'].join(
            args[:-2] + [concat.join(args[-2:])])

    def expand_text(
        self,
        text: str,
        title: str | None = None,
        includecomments: bool | None = None
    ) -> str:
        """Parse the given text for preprocessing and rendering.

        Expand templates and strip comments if *includecomments*
        parameter is not ``True``. Keeps text inside ``<nowiki></nowiki>``
        tags unchanged. Can be used to parse magic parser words like
        {{CURRENTTIMESTAMP}}.

        :param text: Text to be expanded
        :param title: Page title without section
        :param includecomments: If ``True`` do not strip comments
        """
        if not isinstance(text, str):
            raise ValueError('text must be a string')

        if not text:
            return ''

        req = self.simple_request(action='expandtemplates',
                                  text=text, prop='wikitext')
        if title is not None:
            req['title'] = title
        if includecomments is True:
            req['includecomments'] = ''

        return req.submit()['expandtemplates']['wikitext']

    def getcurrenttimestamp(self) -> str:
        """Return the server time as a MediaWiki timestamp string.

        It calls :py:obj:`server_time` first so it queries the server to
        get the current server time.

        :return: The server time (as 'yyyymmddhhmmss')
        """
        return self.server_time().totimestampformat()

    def server_time(self) -> pywikibot.Timestamp:
        """Return a Timestamp object representing the current server time.

        It uses the 'time' property of the siteinfo 'general'. It'll
        force a reload before returning the time.

        :return: The current server time
        """
        return pywikibot.Timestamp.fromISOformat(
            self.siteinfo.get('time', expiry=True))

    def getmagicwords(self, word: str) -> list[str]:
        """Return list of localized "word" magic words for the site."""
        if not hasattr(self, '_magicwords'):
            magicwords = self.siteinfo.get('magicwords', cache=False)
            self._magicwords = {item['name']: item['aliases']
                                for item in magicwords}

        if word in self._magicwords:
            return self._magicwords[word]
        return [word]

    def redirects(self) -> list[str]:
        """Return a list of localized tags for the site without preceding '#'.

        .. seealso::
           :meth:`BaseSite.redirect()
           <pywikibot.site._basesite.BaseSite.redirect>` and
           :meth:`BaseSite.redirects()
           <pywikibot.site._basesite.BaseSite.redirects>`

        .. version-added:: 8.4
        """
        return [s.lstrip('#') for s in self.getmagicwords('redirect')]

    def pagenamecodes(self) -> list[str]:
        """Return list of localized PAGENAME tags for the site."""
        return self.getmagicwords('pagename')

    def pagename2codes(self) -> list[str]:
        """Return list of localized PAGENAMEE tags for the site."""
        return self.getmagicwords('pagenamee')

    def _build_namespaces(self) -> dict[int, Namespace]:
        _namespaces = {}

        for nsdata in self.siteinfo.get('namespaces', cache=False).values():
            ns = nsdata.pop('id')
            custom_name = nsdata.pop('name')
            if ns == 0:
                canonical_name = custom_name
            else:
                canonical_name = nsdata.pop('canonical')

            default_case = Namespace.default_case(ns)
            if 'case' not in nsdata:
                nsdata['case'] = default_case or self.siteinfo['case']
            elif default_case is not None:
                assert default_case == nsdata['case'], \
                    'Default case is not consistent'

            namespace = Namespace(ns, canonical_name, custom_name, **nsdata)
            _namespaces[ns] = namespace

        for item in self.siteinfo['namespacealiases']:
            ns = int(item['id'])
            try:
                namespace = _namespaces[ns]
            except KeyError:
                pywikibot.warning('Broken namespace alias "%s" (id: %s) on %s',
                                  item['alias'], ns, self)
            else:
                if item['alias'] not in namespace:
                    namespace.aliases.append(item['alias'])

        return _namespaces

    def has_extension(self, name: str) -> bool:
        """Determine whether extension `name` is loaded.

        :param name: The extension to check for, case sensitive
        :return: If the extension is loaded
        """
        return any('name' in ext and ext['name'] == name
                   for ext in self.siteinfo['extensions'])

    @property
    def siteinfo(self) -> Siteinfo:
        """Site information dict."""
        return self._siteinfo

    def dbName(self) -> str:  # noqa: N802
        """Return this site's internal id."""
        return self.siteinfo['wikiid']

    @property
    def lang(self) -> str:
        """Return the code for the language of this Site."""
        return self.siteinfo['lang']

    def version(self) -> str:
        """Return live project version number as a string.

        Use :attr:`mw_version` to compare MediaWiki versions.
        """
        try:
            version = self.siteinfo.get('generator', expiry=1).split(' ')[1]
        except APIError:
            msg = 'You have no API read permissions.'
            if not self.logged_in():
                msg += ' Seems you are not logged in.'
            pywikibot.error(msg)
            raise

        if MediaWikiVersion(version) < '1.33':
            raise RuntimeError(f'Pywikibot "{pywikibot.__version__}" does not '
                               f'support MediaWiki "{version}".\nUse '
                               f'Pywikibot prior to "12.0" branch instead.')
        return version

    @property
    def mw_version(self) -> MediaWikiVersion:
        """Return :meth:`version()<pywikibot.site._apisite.APISite.version>` as
        a :class:`tools.MediaWikiVersion` object.

        Cache the result for 24 hours.
        """  # noqa: D205, D400
        mw_ver, cache_time = getattr(self, '_mw_version_time', (None, None))
        if (
            mw_ver is None
            or cache_time is None
            or time.time() - cache_time > 60 * 60 * 24
        ):
            mw_ver = MediaWikiVersion(self.version())
            self._mw_version_time = mw_ver, time.time()
        return mw_ver

    @property
    def has_image_repository(self) -> bool:
        """Return True if site has a shared image repository like Commons."""
        return self.image_repository() is not None

    @property
    def has_data_repository(self) -> bool:
        """Return True if site has a shared data repository like Wikidata."""
        return self.data_repository() is not None

    def image_repository(self) -> BaseSite | None:
        """Return Site object for image repository e.g. commons."""
        code, fam = self.shared_image_repository()
        if code or fam:
            return pywikibot.Site(code, fam, self.username())

        return None

    def data_repository(self) -> pywikibot.site.DataSite | None:
        """Return the data repository connected to this site.

        :return: The data repository if one is connected or None
            otherwise.
        """
        def handle_warning(
            mod: str,
            warning: str
        ) -> re.Match[str] | bool | None:
            return (mod == 'query' and re.match(
                r'Unrecognized value for parameter [\'"]meta[\'"]: wikibase',
                warning))

        req = self._request(
            expiry=7, parameters={'action': 'query', 'meta': 'wikibase'})
        req._warning_handler = handle_warning
        data = req.submit()
        if 'query' in data and 'wikibase' in data['query']:
            data = data['query']['wikibase']['repo']['url']
            url = data['base'] + data['scriptpath'] + '/index.php'
            try:
                return pywikibot.Site(url=url, user=self.username(),
                                      interface='DataSite')
            except SiteDefinitionError as e:
                pywikibot.warning('Site "%s" supports wikibase at "%s", '
                                  'but creation failed: %s.', self, url, e)
                return None
        else:
            assert 'warnings' in data
            return None

    def is_image_repository(self) -> bool:
        """Return True if Site object is the image repository."""
        return self is self.image_repository()

    def is_data_repository(self) -> bool:
        """Return True if its data repository is itself."""
        # fixme: this was an identity check
        return self == self.data_repository()

    def page_from_repository(
        self,
        item: str
    ) -> pywikibot.page.Page | None:
        """Return a Page for this site object specified by Wikibase item.

        Usage:

        >>> site = pywikibot.Site('wikipedia:zh')
        >>> page = site.page_from_repository('Q131303')
        >>> page.title()
        'Hello World'

        This method is able to upcast categories:

        >>> site = pywikibot.Site('commons')
        >>> page = site.page_from_repository('Q131303')
        >>> page.title()
        'Category:Hello World!'
        >>> page
        Category('Category:Hello World!')

        It also works for wikibase repositories:

        >>> site = pywikibot.Site('wikidata')
        >>> page = site.page_from_repository('Q5296')
        >>> page.title()
        'Wikidata:Main Page'

        If no page exists for a given site, None is returned:

        >>> site = pywikibot.Site('wikidata')
        >>> page = site.page_from_repository('Q131303')
        >>> page is None
        True

        .. version-changed:: 7.7
           No longer raise NotimplementedError if used with a Wikibase
           site.
        .. version-changed:: 11.0
           No longer raise UnknownExtensionError if site is not
           connected to a wikibase but return None instead.

        :param item: Id number of item, "Q###",
        :return: Page, or Category object given by Wikibase item number
            for this site object.
        """
        if not self.has_data_repository:
            return None

        repo = self.data_repository()
        dp = pywikibot.ItemPage(repo, item)

        try:
            page_title = dp.getSitelink(self)
        except (NoPageError, NoSiteLinkError):
            return None

        page = pywikibot.Page(self, page_title)
        if page.namespace() == Namespace.CATEGORY:
            page = pywikibot.Category(page)

        return page

    def nice_get_address(self, title: str) -> str:
        """Return shorter URL path to retrieve page titled 'title'."""
        # 'title' is expected to be URL-encoded already
        return self.siteinfo['articlepath'].replace('$1', title)

    def namespace(self, num: int, all_ns: bool = False) -> str | Namespace:
        """Return string containing local name of namespace 'num'.

        If optional argument *all_ns* is true, return all recognized
        values for this namespace.

        .. version-changed:: 9.0
           *all* parameter was renamed to *all_ns*.

        :param num: Namespace constant.
        :param all_ns: If True return a :class:`Namespace` object.
            Otherwise return the namespace name.
        :return: Local name or :class:`Namespace` object
        """
        if all_ns:
            return self.namespaces[num]
        return self.namespaces[num][0]

    def _update_page(
        self,
        page: BasePage,
        query: api.PropertyGenerator,
        verify_imageinfo: bool = False
    ) -> None:
        """Update page attributes.

        :param page: Page object to be updated
        :param query: API query generator
        :param verify_imageinfo: If given, every pageitem is checked
            whether 'imageinfo' is missing. In that case an exception is
            raised.
        :raises NoPageError: 'missing' key is found in pageitem
        :raises PageRelatedError: 'imageinfo' is missing in pageitem
        """
        for pageitem in query:
            if not self.sametitle(pageitem['title'],
                                  page.title(with_section=False)):
                raise InconsistentTitleError(page, pageitem['title'])
            api.update_page(page, pageitem, query.props)

            if verify_imageinfo and 'imageinfo' not in pageitem:
                if 'missing' in pageitem:
                    raise NoPageError(page)
                raise PageRelatedError(
                    page, 'loadimageinfo: Query on {} returned no imageinfo')

    def loadpageinfo(
        self,
        page: BasePage,
        preload: bool = False
    ) -> None:
        """Load page info from api and store in page attributes.

        .. seealso:: :api:`Info`
        """
        title = page.title(with_section=False)
        inprop = 'protection'
        if preload:
            if self.mw_version >= MediaWikiVersion('1.41'):
                inprop += '|preloadcontent'
            else:
                inprop += '|preload'

        query = self._generator(api.PropertyGenerator,
                                type_arg='info',
                                titles=title,
                                inprop=inprop)
        self._update_page(page, query)

    def loadpageprops(self, page: BasePage) -> None:
        """Load page props for the given page."""
        title = page.title(with_section=False)
        query = self._generator(api.PropertyGenerator,
                                type_arg='pageprops',
                                titles=title,
                                )
        self._update_page(page, query)

    def loadimageinfo(
        self,
        page: pywikibot.page.FilePage,
        history: bool = False,
        url_width: int | None = None,
        url_height: int | None = None,
        url_param: str | None = None,
        timestamp: pywikibot.Timestamp | None = None
    ) -> None:
        """Load image info from api and save in page attributes.

        The following properties are loaded: ``timestamp``, ``user``,
        ``comment``, ``url``, ``size``, ``sha1``, ``mime``, ``mediatype``,
        ``archivename`` and ``bitdepth``. ``metadata`` is loaded only if
        *history* is False. If *url_width*, *url_height* or *url_param*
        is given, additional properties ``thumbwidth``, ``thumbheight``,
        ``thumburl`` and ``responsiveUrls`` are given.

        .. note:: Parameters validation and error handling left to the
           API call.
        .. version-changed:: 8.2
           *mediatype* and *bitdepth* properties were added.
        .. version-changed:: 8.6.
           Added *timestamp* parameter.
           Metadata are loaded only if *history* is False.
        .. seealso:: :api:`Imageinfo`

        :param history: If true, return the image's version history
        :param url_width: Get info for a thumbnail with given width
        :param url_height: Get info for a thumbnail with given height
        :param url_param:  Get info for a thumbnail with given param
        :param timestamp: Timestamp of the image's version to retrieve.
            It has effect only if *history* is False.
            If omitted, the latest version will be fetched.
        """
        args = {
            'titles': page.title(with_section=False),
            'iiurlwidth': url_width,
            'iiurlheight': url_height,
            'iiurlparam': url_param,
            'iiprop': pywikibot.site._IIPROP
        }
        if not history:
            args['total'] = 1
            args['iiprop'] += ('metadata', )
            if timestamp:
                args['iistart'] = args['iiend'] = timestamp.isoformat()

        query = self._generator(api.PropertyGenerator,
                                type_arg='imageinfo',
                                **args)
        self._update_page(page, query, verify_imageinfo=True)

    def page_restrictions(
        self,
        page: BasePage
    ) -> dict[str, tuple[str, str]]:
        """Return a dictionary reflecting page protections.

        **Example:**

        >>> site = pywikibot.Site('wikipedia:test')
        >>> page = pywikibot.Page(site, 'Main Page')
        >>> site.page_restrictions(page)
        {'edit': ('sysop', 'infinity'), 'move': ('sysop', 'infinity')}

        .. seealso:: :meth:`page.BasePage.protection` (should be preferred)
        """
        if not hasattr(page, '_protection'):
            self.loadpageinfo(page)
        return page._protection

    def page_can_be_edited(
        self,
        page: BasePage,
        action: str = 'edit'
    ) -> bool:
        """Determine if the page can be modified.

        Return True if the bot has the permission of needed restriction level
        for the given action type.

        .. seealso:: :meth:`page.BasePage.has_permission` (should be preferred)

        :param page: A pywikibot.page.BasePage object
        :param action: A valid restriction type like 'edit', 'move'

        :raises ValueError: Invalid action parameter
        """
        if action not in self.restrictions['types']:
            raise ValueError(
                f'{type(self).__name__}.page_can_be_edited(): '
                f'Invalid value "{action}" for "action" parameter'
            )
        prot_rights = {
            '': action,
            'autoconfirmed': 'editsemiprotected',
            'sysop': 'editprotected',
            'steward': 'editprotected'
        }
        restriction = self.page_restrictions(page).get(action, ('', None))[0]
        return self.has_right(prot_rights.get(restriction, restriction))

    def page_isredirect(self, page: BasePage) -> bool:
        """Return True if and only if page is a redirect."""
        if not hasattr(page, '_isredir'):
            page._isredir = False  # bug T56684
            self.loadpageinfo(page)
        return page._isredir

    def getredirtarget(
        self,
        page: BasePage,
        *,
        ignore_section: bool = True
    ) -> pywikibot.page.Page:
        """Return page object for the redirect target of page.

        .. version-added:: 9.3
           *ignore_section* parameter

        .. seealso:: :meth:`page.BasePage.getRedirectTarget`

        :param page: Page to search redirects for
        :param ignore_section: Skip checking the target section against raw
            wikitext headings.
        :return: Redirect target of page

        :raises CircularRedirectError: Page is a circular redirect
        :raises InterwikiRedirectPageError: The redirect target is on
            another site
        :raises IsNotRedirectPageError: Page is not a redirect
        :raises RuntimeError: No redirects found
        :raises SectionError: The section does not match a raw wikitext
            heading on the target page and *ignore_section* is not set
        """
        if not self.page_isredirect(page):
            raise IsNotRedirectPageError(page)
        if hasattr(page, '_redirtarget'):
            return page._redirtarget

        title = page.title(with_section=False)
        query = self.simple_request(
            action='query',
            prop='info',
            titles=title,
            redirects=True
        )
        result = query.submit()
        if 'query' not in result or 'redirects' not in result['query']:
            raise RuntimeError(
                f"getredirtarget: No 'redirects' found for page {title}.")

        redirmap = {
            item['from']: {
                'title': item['to'],
                'section': '#' + item['tofragment']
                if item.get('tofragment') else ''
            }
            for item in result['query']['redirects']
        }

        # Normalize title
        for item in result['query'].get('normalized', []):
            if item['from'] == title:
                title = item['to']
                break

        if title not in redirmap:
            raise RuntimeError(f"getredirtarget: 'redirects' contains no key "
                               f'for page {title}.')
        target_title = '{title}{section}'.format_map(redirmap[title])

        if self.sametitle(title, target_title):
            raise CircularRedirectError(page)

        if 'pages' not in result['query']:
            # No "pages" element might indicate a circular redirect
            # Check that a "to" link is also a "from" link in redirmap
            for _to in redirmap.values():
                if _to['title'] in redirmap:
                    raise CircularRedirectError(page)

            target = pywikibot.Page(source=page.site, title=target_title)
            # Check if target is on another site.
            if target.site != page.site:
                raise InterwikiRedirectPageError(page, target)
            # Redirect to Special: & Media: pages, which do not work
            # like redirects, but are rendered like a redirect.
            page._redirtarget = target
            return page._redirtarget

        pagedata = next(iter(result['query']['pages'].values()))
        # There should be only one value in 'pages' (the ultimate
        # target, also in case of double redirects).
        if self.sametitle(pagedata['title'], target_title):
            # target_title is the ultimate target
            target = pywikibot.Page(self, pagedata['title'], pagedata['ns'])
            api.update_page(target, pagedata, ['info'])
        else:
            # Target is an intermediate redirect -> double redirect.
            # Do not bypass double-redirects and return the ultimate target;
            # it would be impossible to detect and fix double-redirects.
            # This handles also redirects to sections, as sametitle()
            # does not ignore sections.
            target = pywikibot.Page(self, target_title)

        # Upcast to proper Page subclass.
        ns = target.namespace()
        if ns == Namespace.USER:
            target = pywikibot.User(target)
        elif ns == Namespace.FILE:
            target = pywikibot.FilePage(target)
        elif ns == Namespace.CATEGORY:
            target = pywikibot.Category(target)

        if not ignore_section:
            target._check_section()

        page._redirtarget = target
        return page._redirtarget

    def get_tokens(self, types: list[str]) -> dict[str, str]:
        r"""Preload one or multiple tokens.

        **Usage**

        >>> site = pywikibot.Site()
        >>> tokens = site.get_tokens([])  # get all tokens
        >>> list(tokens)  # result depends on user
        ['createaccount', 'login']
        >>> tokens = site.get_tokens(['csrf', 'patrol'])
        >>> list(tokens)  # doctest: +SKIP
        ['csrf', 'patrol']
        >>> token = site.get_tokens(['csrf']).get('csrf')  # get a single token
        >>> token  # doctest: +SKIP
        'a9f...0a0+\\'
        >>> token = site.get_tokens(['unknown'])  # try an invalid token
        ... # doctest: +SKIP
        ... # invalid token names shows a warning and the key is not in result
        ...
        WARNING: API warning (tokens) of unknown format:
        ... {'warnings': 'Unrecognized value for parameter "type": foo'}
        {}

        You should not call this method directly, especially if you only
        need a specific token. Use :attr:`tokens` property instead.

        .. version-changed:: 8.0
           *all* parameter is deprecated. Use an empty list for
           ``types`` instead.
        .. version-changed:: 11.0
           *all* parameter was removed.
        .. seealso:: :api:`Tokens`

        :param types: The types of token (e.g., "csrf", "login", "patrol").
            If the list is empty all available tokens are loaded. See
            API documentation for full list of types.
        :return: A dict with retrieved valid tokens.
        """
        if not types:  # load all
            pdata = self._paraminfo.parameter('query+tokens', 'type')
            assert pdata is not None
            types = pdata['type']

        req = self.simple_request(action='query', meta='tokens',
                                  type=types, formatversion=2)

        data = req.submit()
        data = data.get('query', data)

        user_tokens = {}
        if data.get('tokens'):
            user_tokens = {key.removesuffix('token'): val
                           for key, val in data['tokens'].items()
                           if val != '+\\'}

        return user_tokens

    @property
    def tokens(self) -> pywikibot.site._tokenwallet.TokenWallet:
        r"""Return the TokenWallet collection.

        :class:`TokenWallet<pywikibot.site._tokenwallet.TokenWallet>`
        collection holds all available tokens. The tokens are loaded
        via :meth:`get_tokens` method with the first token request and
        is retained until the TokenWallet is cleared.

        **Usage:**

        >>> site = pywikibot.Site()
        >>> token = site.tokens['csrf']  # doctest: +SKIP
        >>> token  # doctest: +SKIP
        'df8...9e6+\\'
        >>> 'csrf' in site.tokens  # doctest: +SKIP
        ... # Check whether the token exists
        True
        >>> 'invalid' in site.tokens  # doctest: +SKIP
        False
        >>> token = site.tokens['invalid']  # doctest: +SKIP
        Traceback (most recent call last):
        ...
        KeyError: "Invalid token 'invalid' for user ...
        >>> site.tokens.clear()  # clears the internal cache
        >>> site.tokens['csrf']  # doctest: +SKIP
        ... # get a new token
        '1c8...9d3+\\'
        >>> del site.tokens  # another variant to clear the cache

        .. version-changed:: 8.0
           ``tokens`` attribute became a property to enable deleter.
        .. warning:: A deprecation warning is shown if the token name is
           outdated, see :api:`Tokens (action)`.
        .. seealso:: :api:`Tokens` for valid token types
        """
        return self._tokens

    @tokens.deleter
    def tokens(self) -> None:
        """Deleter method to clear the TokenWallet collection."""
        self._tokens.clear()

    # TODO: expand support to other parameters of action=parse?
    def get_parsed_page(self, page: BasePage) -> str:
        """Retrieve parsed text of the page using action=parse.

        .. version-changed:: 7.1
           raises KeyError instead of AssertionError

        .. seealso::
           - :api:`Parse`
           - :meth:`page.BasePage.get_parsed_page`.
        """
        req = self.simple_request(action='parse', page=page)
        data = req.submit()
        try:
            parsed_text = data['parse']['text']['*']
        except KeyError as e:
            raise KeyError(f'API parse response lacks {e} key')
        return parsed_text

    def getcategoryinfo(self, category: pywikibot.page.Category) -> None:
        """Retrieve data on contents of category.

        .. seealso:: :api:`Categoryinfo`
        """
        cititle = category.title(with_section=False)
        ciquery = self._generator(api.PropertyGenerator,
                                  type_arg='categoryinfo',
                                  titles=cititle)
        self._update_page(category, ciquery)

    def categoryinfo(
        self,
        category: pywikibot.page.Category
    ) -> dict[str, int]:
        """Retrieve data on contents of category."""
        if not hasattr(category, '_catinfo'):
            self.getcategoryinfo(category)
        if not hasattr(category, '_catinfo'):
            # a category that exists but has no contents returns no API result
            category._catinfo = {'size': 0, 'pages': 0, 'files': 0,
                                 'subcats': 0}
        return category._catinfo

    def isBot(self, username: str) -> bool:  # noqa: N802
        """Return True if username is a bot user."""
        return username in (userdata['name'] for userdata in self.botusers())

    @property
    def logtypes(self) -> set[str]:
        """Return a set of log types available on current site."""
        data = self._paraminfo.parameter('query+logevents', 'type')
        assert data is not None
        return set(filter(None, data['type']))

    @need_right('deleterevision')
    def deleterevs(
        self,
        targettype: str,
        ids: int | str | list[int | str],
        *,
        hide: str | list[str] | None = None,
        show: str | list[str] | None = None,
        reason: str = '',
        target: pywikibot.page.Page | str | None = None
    ) -> None:
        """Delete or undelete specified page revisions, file versions or logs.

        .. seealso:: :api:`Revisiondelete`

        If more than one target id is provided, the same action is taken for
        all of them.

        .. version-added:: 6.0

        :param targettype: Type of target. One of "archive", "filearchive",
            "logging", "oldimage", "revision".
        :param ids: Identifiers for the revision, log, file version or archive.
        :param hide: What to delete. Can be "comment", "content", "user" or a
            combination of them in pipe-separate form such as "comment|user".
        :param show: What to undelete. Can be "comment", "content", "user" or
            a combination of them in pipe-separate form such as "comment|user".
        :param reason: Deletion reason.
        :param target: Page object or page title, if required for the type.
        """
        if isinstance(target, pywikibot.Page):
            page = target
            target = page.title()
        elif target:
            page = pywikibot.Page(self, target)

        token = self.tokens['csrf']
        params = {
            'action': 'revisiondelete',
            'token': token,
            'type': targettype,
            'ids': ids,
            'hide': hide,
            'show': show,
            'target': target,
            'reason': reason}

        req = self.simple_request(**params)

        if target:
            self.lock_page(page)

        try:
            req.submit()
        except APIError as err:
            errdata = {
                'site': self,
                'title': target,
                'user': self.user(),
            }
            if err.code in self._dl_errors:
                raise Error(
                    self._dl_errors[err.code].format_map(errdata)
                ) from None
            pywikibot.debug(
                "revdelete: Unexpected error code '%s' received.",
                err.code)
            raise
        else:
            if target:
                page.clear_cache()
        finally:
            if target:
                self.unlock_page(page)

    # Catalog of editpage error codes, for use in generating messages.
    # The block at the bottom are page related errors.
    _ep_errors: dict[str, str | type[PageSaveRelatedError]] = {
        'noapiwrite': 'API editing not enabled on {site} wiki',
        'writeapidenied':
            'User {user} is not authorized to edit on {site} wiki',
        'cantcreate':
            'User {user} not authorized to create new pages on {site} '
            'wiki',
        'cantcreate-anon':
            'Bot is not logged in, and anon users are not authorized to '
            'create new pages on {site} wiki',
        'noimageredirect-anon':
            'Bot is not logged in, and anon users are not authorized to '
            'create image redirects on {site} wiki',
        'noimageredirect': 'User {user} not authorized to create image '
                           'redirects on {site} wiki',
        'filtered': '{info}',
        'contenttoobig': '{info}',
        'noedit-anon': 'Bot is not logged in, and anon users are not '
                       'authorized to edit on {site} wiki',
        'noedit':
            'User {user} not authorized to edit pages on {site} wiki',
        'missingtitle': NoCreateError,
        'editconflict': EditConflictError,
        'articleexists': PageCreatedConflictError,
        'pagedeleted': PageDeletedConflictError,
        'protectedpage': LockedPageError,
        'protectedtitle': LockedNoPageError,
        'cascadeprotected': CascadeLockedPageError,
        'titleblacklist-forbidden': TitleblacklistError,
        'spamblacklist': SpamblacklistError,
        'abusefilter-disallowed': AbuseFilterDisallowedError,
    }

    @need_right('edit')
    def editpage(
        self,
        page: BasePage,
        summary: str | None = None,
        minor: bool = True,
        notminor: bool = False,
        bot: bool = True,
        recreate: bool = True,
        createonly: bool = False,
        nocreate: bool = False,
        watch: str | None = None,
        **kwargs: Any
    ) -> bool:
        """Submit an edit to be saved to the wiki.

        .. seealso::
           - :api:`Edit`
           - :meth:`BasePage.save()<page.BasePage.save>`
             (should be preferred)

        :param page: The Page to be saved.
            By default its .text property will be used
            as the new text to be saved to the wiki
        :param summary: The edit summary for the modification (optional,
            but most wikis strongly encourage its use)
        :param minor: If True (default), mark edit as minor
        :param notminor: If True, override account preferences to mark
            edit as non-minor
        :param bot: If True and bot right is given, mark edit with bot
            flag
        :param recreate: If True (default), create new page even if this
            title has previously been deleted
        :param createonly: If True, raise an error if this title already
            exists on the wiki
        :param nocreate: If True, raise a :exc:`exceptions.NoCreateError`
            exception if the page does not exist
        :param watch: Specify how the watchlist is affected by this edit,
            set to one of ``watch``, ``unwatch``, ``preferences``,
            ``nochange``:

            * watch --- add the page to the watchlist
            * unwatch --- remove the page from the watchlist
            * preferences --- use the preference settings (default)
            * nochange --- don't change the watchlist

            If None (default), follow bot account's default settings

        :keyword str text: Overrides Page.text
        :keyword int | str section: Edit an existing numbered section or
            a new section ('new')
        :keyword str prependtext: Prepend text. Overrides Page.text
        :keyword str appendtext: Append text. Overrides Page.text.
        :keyword int undo: Revision id to undo. Overrides Page.text

        :return: True if edit succeeded, False if it failed

        :raises AbuseFilterDisallowedError: This action has been
            automatically identified as harmful, and therefore disallowed
        :raises CaptchaError: Saving requires a CAPTCHA and
            :ref:`config.solve_captcha <Account Settings>` is False, or
            requires hCaptcha, which Pywikibot cannot complete.
        :raises CascadeLockedPageError: The page is protected with
            protection cascade
        :raises EditConflictError: An edit conflict occurred
        :raises Error: No text to be saved or API editing not enabled on
            site or user is not authorized to edit, create pages or
            create image redirects on site or bot is not logged in and
            anon users are not authorized to edit, create pages or to
            create image redirects or the edit was filtered or the
            content is too big
        :raises KeyError: No 'result' found in API response
        :raises LockedNoPageError: The page title is protected
        :raises LockedPageError: The page has been protected to prevent
            editing or other actions
        :raises NoCreateError: The page you specified doesn't exist and
            *nocreate* is set
        :raises NoPageError: *recreate* is disabled and page does not
            exist
        :raises PageCreatedConflictError: The page you tried to create
            has been created already
        :raises PageDeletedConflictError: The page has been deleted in
            meantime
        :raises SpamblacklistError: The title is blacklisted as spam
        :raises TitleblacklistError: The title is blacklisted
        :raises ValueError: *text* keyword is used with one of the
            override keywords *appendtext*, *prependtext* or *undo* or
            more than one of the override keywords are used or no *text*
            keyword is used together with *section* keyword.
        """
        basetimestamp = True
        text_overrides = {'appendtext', 'prependtext', 'undo'} & kwargs.keys()

        if text_overrides:
            if 'text' in kwargs:
                raise ValueError(
                    'text cannot be used with any of '
                    f'{", ".join(text_overrides)}')
            if len(text_overrides) > 1:
                raise ValueError(
                    'Multiple text overrides used: '
                    f'{", ".join(text_overrides)}')
            text = None
            basetimestamp = False
        elif 'text' in kwargs:
            text = kwargs.pop('text')
            if 'section' in kwargs and kwargs['section'] == 'new':
                basetimestamp = False
        elif 'section' in kwargs:
            raise ValueError('text must be used with section')
        else:
            text = page.text
            if text is None:
                raise Error('editpage: no text to be saved')

        if basetimestamp or not recreate:
            try:
                lastrev = page.latest_revision
                basetimestamp = lastrev.timestamp
            except NoPageError:
                basetimestamp = False
                if not recreate:
                    raise

        token = self.tokens['csrf']
        if bot:
            bot = self.has_right('bot')
            # show a warning if user is a bot member but hasn't bot right
            if not bot and 'bot' in self.userinfo['groups']:
                msg = '\n' + fill(
                    f"{self.user()} is within 'bot' group but 'bot' right"
                    " wasn't activated with OAuth or BotPassword settings"
                )
                warn(msg, stacklevel=2)

        params = dict(
            action='edit',
            title=page,
            text=text,
            token=token,
            summary=summary,
            bot=bot,
            recreate=recreate,
            createonly=createonly,
            nocreate=nocreate,
            minor=minor,
            notminor=not minor and notminor,
            **kwargs
        )

        if basetimestamp and 'basetimestamp' not in kwargs:
            params['basetimestamp'] = basetimestamp

        watch_items = {'watch', 'unwatch', 'preferences', 'nochange'}
        if watch in watch_items:
            params['watchlist'] = watch
        elif watch:
            pywikibot.warning(
                "editpage: Invalid watch value '%s' ignored.",
                watch)
        req = self.simple_request(**params)

        self.lock_page(page)
        try:
            while True:
                try:
                    response = req.submit()
                    pywikibot.debug('editpage response: %s', response)
                except APIError as err:
                    if err.code.endswith('anon') and self.logged_in():
                        pywikibot.debug(
                            "editpage: received '%s' even though bot is "
                            'logged in', err.code)

                    if err.code == 'abusefilter-warning':
                        pywikibot.warning('%s\nRetrying.', err.info)
                        continue

                    if err.code in self._ep_errors:
                        exception = self._ep_errors[err.code]
                        if isinstance(exception, str):
                            errdata = {
                                'site': self,
                                'title': page.title(with_section=False),
                                'user': self.user(),
                                'info': err.info
                            }
                            raise Error(
                                exception.format_map(errdata)
                            ) from None

                        if issubclass(exception, AbuseFilterDisallowedError):
                            raise exception(page, info=err.info) from None

                        if issubclass(exception, SpamblacklistError):
                            urls = ', '.join(err.other[err.code]['matches'])
                            raise exception(page, url=urls) from None

                        raise exception(page) from None

                    pywikibot.debug(
                        'editpage: Unexpected error code %r received.',
                        err.code)
                    raise

                try:
                    result = response['edit']['result']
                except KeyError:
                    raise KeyError(
                        f"No 'result' key found in response\n{response}")

                if result == 'Success':
                    if 'nochange' in response['edit']:
                        # null edit, page not changed
                        pywikibot.log(
                            'Page %s saved without any changes.', page)
                        return True

                    page.latest_revision_id = response['edit']['newrevid']
                    # See:
                    # https://www.mediawiki.org/wiki/API:Wikimania_2006_API_discussion#Notes
                    # not safe to assume that saved text is the same as sent
                    del page.text
                    return True

                if result == 'Failure':
                    captcha = response['edit'].get('captcha')
                    if captcha is not None:
                        if not pywikibot.config.solve_captcha:
                            raise CaptchaError('captcha encountered while '
                                               'config.solve_captcha is False')

                        req['captchaid'] = captcha['id']

                        if captcha['type'] in CAPTCHA_TYPES:
                            req['captchaword'] = input(captcha['question'])
                            continue

                        if 'url' in captcha:
                            webbrowser.open(
                                f'{self.protocol()}://{self.hostname()}'
                                f"{captcha['url']}"
                            )
                            req['captchaword'] = pywikibot.input(
                                'Please view CAPTCHA in your browser, '
                                'then type answer here:'
                            )
                            continue

                        pywikibot.error(
                            'editpage: unknown CAPTCHA response %s, page '
                            'not saved', captcha)
                        break

                    if 'spamblacklist' in response['edit']:
                        raise SpamblacklistError(
                            page, response['edit']['spamblacklist']) from None
                    code = response['edit'].get('code')
                    info = response['edit'].get('info')
                    if code is not None and info is not None:
                        pywikibot.error('editpage: %s\n%s', code, info)
                        break

                    pywikibot.error(
                        'editpage: unknown failure reason %s', response)
                    break

                pywikibot.error(
                    'editpage: Unknown result code %r received; page not '
                    'saved',
                    result)
                pywikibot.log(str(response))
                break

        finally:
            self.unlock_page(page)

        return False

    # catalog of merge history errors for use in error messages
    _mh_errors = {
        'noapiwrite': 'API editing not enabled on {site} wiki',
        'writeapidenied':
            'User {user} is not authorized to edit on {site} wiki',
        'mergehistory-fail-invalid-source': 'Source {source} is invalid '
            '(this may be caused by an invalid page ID in the database)',
        'mergehistory-fail-invalid-dest': 'Destination {dest} is invalid '
            '(this may be caused by an invalid page ID in the database)',
        'mergehistory-fail-no-change':
            'History merge did not merge any revisions; '
            'please recheck the page and timestamp parameters',
        'mergehistory-fail-permission':
            'User {user} has insufficient permissions to merge history',
        'mergehistory-fail-timestamps-overlap':
            'Source revisions from {source} overlap or come after '
            'destination revisions of {dest}'
    }

    @need_right('mergehistory')
    def merge_history(
        self,
        source: BasePage,
        dest: BasePage,
        timestamp: pywikibot.Timestamp | None = None,
        reason: str | None = None,
    ) -> None:
        """Merge revisions from one page into another.

        .. seealso::

           - :api:`Mergehistory`
           - :meth:`page.BasePage.merge_history` (should be preferred)

        Revisions dating up to the given timestamp in the source will be
        moved into the destination page history. History merge fails if
        the timestamps of source and dest revisions overlap (all source
        revisions must be dated before the earliest dest revision).

        :param source: Source page from which revisions will be merged
        :param dest: Destination page to which revisions will be merged
        :param timestamp: Revisions from this page dating up to this timestamp
            will be merged into the destination page (if not given or False,
            all revisions will be merged)
        :param reason: Optional reason for the history merge
        :raises APIError: Unexpected APIError
        :raises Error: Expected APIError or unexpected response
        :raises NoPageError: *source* or *dest* does not exist
        :raises PageSaveRelatedError: *source* is equal to *dest*
        """
        # Data for error messages
        errdata = {
            'site': self,
            'source': source,
            'dest': dest,
            'user': self.user(),
        }

        # Check if pages exist before continuing
        if not source.exists():
            raise NoPageError(source,
                              'Cannot merge revisions from source {source} '
                              'because it does not exist on {site}'
                              .format_map(errdata))
        if not dest.exists():
            raise NoPageError(dest,
                              'Cannot merge revisions to destination {dest} '
                              'because it does not exist on {site}'
                              .format_map(errdata))

        if source == dest:  # Same pages
            raise PageSaveRelatedError(
                page=source,
                message='Cannot merge revisions of {page} to itself'
            )

        # Send the merge API request
        token = self.tokens['csrf']
        req = self.simple_request(action='mergehistory', token=token)
        req['from'] = source
        req['to'] = dest
        if reason:
            req['reason'] = reason
        if timestamp:
            req['timestamp'] = timestamp

        self.lock_page(source)
        self.lock_page(dest)
        try:
            result = req.submit()
            pywikibot.debug('mergehistory response: %s', result)
        except APIError as err:
            if err.code in self._mh_errors:
                on_error = self._mh_errors[err.code]
                raise Error(on_error.format_map(errdata)) from None

            pywikibot.debug(
                "mergehistory: Unexpected error code '%s' received", err.code)
            raise
        finally:
            self.unlock_page(source)
            self.unlock_page(dest)

        if 'mergehistory' not in result:
            pywikibot.error('mergehistory: %s', result)
            raise Error('mergehistory: unexpected response')

    # catalog of move errors for use in error messages
    _mv_errors: dict[str, str | _OnErrorExc] = {
        'noapiwrite': 'API editing not enabled on {site} wiki',
        'writeapidenied':
            'User {user} is not authorized to edit on {site} wiki',
        'nosuppress':
            'User {user} is not authorized to move pages without '
            'creating redirects',
        'cantmove-anon':
            'Bot is not logged in, and anon users are not authorized to '
            'move pages on {site} wiki',
        'cantmove':
            'User {user} is not authorized to move pages on {site} wiki',
        'immobilenamespace':
            'Pages in {oldnamespace} namespace cannot be moved on {site} '
            'wiki',
        'articleexists': _OnErrorExc(exception=ArticleExistsConflictError,
                                     on_new_page=True),
        # "protectedpage" can happen in both directions.
        'protectedpage': _OnErrorExc(exception=LockedPageError,
                                     on_new_page=None),
        'protectedtitle': _OnErrorExc(exception=LockedNoPageError,
                                      on_new_page=True),
        'nonfilenamespace':
            'Cannot move a file to {newnamespace} namespace on {site} '
            'wiki',
        'filetypemismatch':
            '[[{newtitle}]] file extension does not match content of '
            '[[{oldtitle}]]',
        'missingtitle': "{oldtitle} doesn't exist",
    }

    @need_right('move')
    def movepage(
        self,
        page: BasePage,
        newtitle: str,
        summary: str,
        movetalk: bool = True,
        noredirect: bool = False,
        movesubpages: bool = True
    ) -> pywikibot.page.Page:
        """Move a Page to a new title.

        .. seealso:: :api:`Move`

        .. version-changed:: 7.2
           The `movesubpages` parameter was added

        :param page: The Page to be moved (must exist)
        :param newtitle: The new title for the Page
        :param summary: Edit summary (required!)
        :param movetalk: If True (default), also move the talk page if possible
        :param noredirect: If True, suppress creation of a redirect from the
            old title to the new one
        :param movesubpages: Rename subpages, if applicable.
        :return: Page object with the new title
        """
        oldtitle = page.title(with_section=False)
        newlink = pywikibot.Link(newtitle, self)
        newpage = pywikibot.Page(newlink)
        if newlink.namespace:
            newtitle = self.namespace(newlink.namespace) + ':' + newlink.title
        else:
            newtitle = newlink.title
        if oldtitle == newtitle:
            raise Error(f'Cannot move page {oldtitle} to its own title.')
        if not page.exists():
            raise NoPageError(page,
                              'Cannot move page {page} because it '
                              'does not exist on {site}.')
        token = self.tokens['csrf']
        self.lock_page(page)
        req = self.simple_request(action='move',
                                  noredirect=noredirect,
                                  reason=summary,
                                  movetalk=movetalk,
                                  movesubpages=movesubpages,
                                  token=token,
                                  to=newtitle)
        req['from'] = oldtitle  # "from" is a python keyword
        try:
            result = req.submit()
            pywikibot.debug('movepage response: %s', result)
        except APIError as err:
            if err.code.endswith('anon') and self.logged_in():
                pywikibot.debug(
                    "movepage: received '%s' even though bot is logged in",
                    err.code)

            if err.code in self._mv_errors:
                on_error = self._mv_errors[err.code]
                if not isinstance(on_error, str):
                    # LockedPageError can be raised both if "from" or "to" page
                    # are locked for the user.
                    # Both pages locked is not considered
                    # (a double failure has low probability)
                    if issubclass(on_error.exception, LockedPageError):
                        # we assume "from" is locked unless proven otherwise
                        failed_page = page
                        if newpage.exists():
                            for prot in self.page_restrictions(
                                    newpage).values():
                                if not self.has_group(prot[0]):
                                    failed_page = newpage
                                    break
                    else:
                        failed_page = newpage if on_error.on_new_page else page
                    raise on_error.exception(failed_page) from None

                errdata = {
                    'site': self,
                    'oldtitle': oldtitle,
                    'oldnamespace': self.namespace(page.namespace()),
                    'newtitle': newtitle,
                    'newnamespace': self.namespace(newlink.namespace),
                    'user': self.user(),
                }

                raise Error(on_error.format_map(errdata)) from None

            pywikibot.debug(
                "movepage: Unexpected error code '%s' received.", err.code)
            raise
        finally:
            self.unlock_page(page)
        if 'move' not in result:
            pywikibot.error('movepage: %s', result)
            raise Error('movepage: unexpected response')
        # TODO: Check for talkmove-error messages
        if 'talkmove-error-code' in result['move']:
            pywikibot.warning(
                'movepage: Talk page %s not moved',
                page.toggleTalkPage().title(as_link=True))
        return pywikibot.Page(page, newtitle)

    # catalog of rollback errors for use in error messages
    _rb_errors = {
        'alreadyrolled': 'The last edit of page {title!r} by user {user!r} '
                         'was already rolled back.',
        'onlyauthor': 'The page {title!r} has only {user!r} as author',
    }  # standard error messages raises API error

    @need_right('rollback')
    def rollbackpage(
        self,
        page: BasePage | None = None,
        *,
        pageid: int | None = None,
        **kwargs: Any
    ) -> dict[str, int | str]:
        """Roll back a page to the version before the last edit by a user.

        This method wraps the MediaWiki :api:`Rollback`. The rollback
        will revert the last edit(s) made by the specified user on the
        given page.

        .. version-changed:: 10.5
           Added *pageid* as alternative to *page* (one must be given).
           *markbot* defaults to True if the rollbacker is a bot and not
           explicitly given. The method now returns a dictionary with
           rollback information.

        .. seealso::
           :meth:`page.BasePage.rollback`

        :param page: The Page to be rolled back. Cannot be used together
            with *pageid*.
        :param pageid: Page ID of the page to be rolled back. Cannot be
            used together with *page*.
        :keyword tags: Tags to apply to the rollback.
        :kwtype tags: str | Sequence[str] | None
        :keyword str user: The last user to be rolled back; Must be
            given with *pageid*. Default is
            :attr:`BasePage.latest_revision.user
            <page.BasePage.latest_revision>` if *page* is given.
        :keyword str | None summary: Custom edit summary for the rollback
        :keyword bool | None markbot: Mark the reverted edits and the
            revert as bot edits. If not given, it is set to True if the
            rollback user belongs to the 'bot' group, otherwise False.
        :keyword watchlist: Unconditionally add or remove the page from
            the current user's watchlist; 'preferences' is ignored for
            bot users.
        :kwtype watchlist: Literal['watch', 'unwatch', 'preferences',
            'nochange'] | None
        :keyword watchlistexpiry: Watchlist expiry timestamp. Omit this
            parameter entirely to leave the current expiry unchanged.
        :kwtype watchlistexpiry: pywikibot.Timestamp | str | Literal[
            'infinite', 'indefinite', 'infinity', 'never'] | None
        :returns: Dictionary containing rollback result like

            .. code:: python

               {
                   'title': <page title>,
                   'pageid': <page ID>,
                   'summary': <rollback summary>,
                   'revid': <ID of the new revision created by the rollback>,
                   'old_revid': <ID of the newest revision being rolled back>,
                   'last_revid': <ID of the revision restored by the rollback>,
               }

        :raises APIError: An error was returned by the rollback API, or
            another standard API error occurred.
        :raises Error: The page was already rolled back, or the given
            *user* is the only author.
        :raises NoPageError: The given *page* or *pageid* does not exist.
        :raises TypeError: *pageid* is of invalid type.
        :raises ValueError: Both *page* and *pageid* were given, or none
            of them, or *pageid* has an invalid value.
        """
        if page is not None and pageid is not None:
            raise ValueError(
                "The parameters 'page' and 'pageid' cannot be used together.")

        if page is None and pageid is None:
            raise ValueError(
                "One of parameters 'page' or 'pageid' is required.")

        if page is None and pageid is not None:
            page = next(self.load_pages_from_pageids(str(pageid)), None)

        if page is None:
            raise NoPageError(pageid)

        user = kwargs.pop('user', page.latest_revision.user)
        params = merge_unique_dicts(
            kwargs,
            action='rollback',
            title=page,
            token=self.tokens['rollback'],
            user=user,
        )

        rb_user = self.user()
        if rb_user is not None and 'markbot' not in kwargs:
            params['markbot'] = self.has_group('bot')

        self.lock_page(page)
        req = self.simple_request(**params)
        try:
            result = req.submit()
        except APIError as err:
            errdata = {
                'title': page.title(with_section=False),
                'user': user,
            }
            if err.code in self._rb_errors:
                raise Error(
                    self._rb_errors[err.code].format_map(errdata)
                ) from None
            raise
        else:
            return result['rollback']
        finally:
            self.unlock_page(page)

    # catalog of delete errors for use in error messages
    _dl_errors = {
        'noapiwrite': 'API editing not enabled on {site} wiki',
        'writeapidenied': 'User {user} not allowed to edit through the API',
        'permissiondenied': 'User {user} not authorized to (un)delete '
                            'pages on {site} wiki.',
        'cantdelete':
            'Could not delete [[{title}]]. Maybe it was deleted already.',
        'cantundelete': 'Could not undelete [[{title}]]. '
                        'Revision may not exist or was already undeleted.',
        'nodeleteablefile': 'No such old version of file',
    }  # other errors shouldn't occur because of pre-submission checks

    @need_right('delete')
    @deprecated_args(reason='summary')  # since 11.8.0
    def delete(
        self,
        page: BasePage | int | str,
        summary: str,
        *,
        deletetalk: bool = False,
        oldimage: str | None = None
    ) -> None:
        """Delete a page or a specific old version of a file from the wiki.

        Requires appropriate privileges.

        Page to be deleted can be given either as Page object or as pageid.
        To delete a specific version of an image the oldimage identifier
        must be provided.

        .. version-added:: 6.1
           renamed from `deletepage`

        .. version-changed:: 6.1
           keyword only parameter `oldimage` was added.

        .. version-changed:: 7.1
           keyword only parameter `deletetalk` was added.

        .. version-changed:: 8.1
           raises :exc:`exceptions.NoPageError` if page does not exist.

        .. version-changed:: 11.2
           *deletetalk* option was implemented for MediaWiki < 1.38wmf24.

        .. version-changed:: 11.8
           The *reason* parameter was renamed to *summary*.

        .. seealso::
           - :api:`Delete`
           - :meth:`undelete`
           - :meth:`page.BasePage.delete`

        :param page: Page to be deleted or its pageid.
        :param summary: Deletion summary.
        :param deletetalk: Also delete the talk page, if it exists.
        :param oldimage: Oldimage id of the file version to be deleted.
            If a BasePage object is given with page parameter, it has to
            be a FilePage.
        :raises TypeError: *oldimage* option is given but page object is
            neither a page id nor a :class:`pywikibot.FilePage`.
        :raises NoPageError: the *page* does not exist.
        :raises Error: Any of the following conditions occurred:
            noapiwrite, writeapidenied, permissiondenied, cantdelete,
            nodeleteablefile.
        :raises APIError: Any other API error occurred.
        """
        if oldimage and isinstance(page, pywikibot.page.BasePage) \
           and not isinstance(page, pywikibot.FilePage):
            raise TypeError(
                f"'page' must be a FilePage not a '{page.__class__.__name__}'"
            )

        token = self.tokens['csrf']
        params = {
            'action': 'delete',
            'token': token,
            'reason': summary,
            'oldimage': oldimage,
        }

        if isinstance(page, pywikibot.page.BasePage):
            params['title'] = page
            title = page.title(with_section=False)
        else:
            params['pageid'] = int(page)
            title = str(page)
            if deletetalk and self.mw_version < '1.38':
                raise TypeError(
                    "'page' must be a BasePage not a "
                    f"'{page.__class__.__name__}' when "
                    'deletetalk=True.'
                )

        if self.mw_version >= '1.38':
            params['deletetalk'] = deletetalk

        req = self.simple_request(**params)
        self.lock_page(page)
        try:
            req.submit()
        except APIError as err:
            if err.code == 'missingtitle':
                raise NoPageError(page) from None

            errdata = {
                'site': self,
                'title': title,
                'user': self.user(),
            }

            if err.code in self._dl_errors:
                raise Error(
                    self._dl_errors[err.code].format_map(errdata)
                ) from None
            pywikibot.debug(
                'delete: Unexpected error code %r received.', err.code)
            raise
        else:
            if isinstance(page, pywikibot.page.BasePage):
                page.clear_cache()
        finally:
            self.unlock_page(page)

        if deletetalk and self.mw_version < '1.38':
            talk_page = page.toggleTalkPage()
            if page.isTalkPage():
                pywikibot.warning(
                    'Cannot delete associated talk page of a talk page.'
                )
            elif not talk_page.exists():
                pywikibot.warning(
                    'Cannot delete a non-existing associated talk page.'
                )
            else:
                self.delete(talk_page, summary=summary)

    @need_right('undelete')
    @deprecated_args(reason='summary')  # since 11.8.0
    def undelete(
        self,
        page: BasePage,
        summary: str,
        *,
        revisions: list[str] | None = None,
        fileids: list[int | str] | None = None
    ) -> None:
        """Undelete page from the wiki. Requires appropriate privilege level.

        .. version-added:: 6.1
           renamed from `undelete_page`

        .. version-changed:: 6.1
           `fileids` parameter was added,
           keyword argument required for `revisions`.

        .. version-changed:: 11.8
           The *reason* parameter was renamed to *summary*.

        .. seealso::
           - :api:`Undelete`
           - :meth:`delete`
           - :meth:`page.BasePage.undelete`

        :param page: Page to be deleted.
        :param summary: Undeletion summary.
        :param revisions: List of timestamps to restore.
            If None, restores all revisions.
        :param fileids: List of fileids to restore.
        """
        token = self.tokens['csrf']
        params = {
            'action': 'undelete',
            'title': page,
            'reason': summary,
            'token': token,
            'timestamps': revisions,
            'fileids': fileids,
        }

        req = self.simple_request(**params)
        self.lock_page(page)
        try:
            req.submit()
        except APIError as err:
            errdata = {
                'site': self,
                'title': page.title(with_section=False),
                'user': self.user(),
            }
            if err.code in self._dl_errors:
                raise Error(
                    self._dl_errors[err.code].format_map(errdata)
                ) from None
            pywikibot.debug(
                'undelete: Unexpected error code %r received.', err.code)
            raise
        finally:
            self.unlock_page(page)

    @deprecated("the 'restrictions' property", since='10.5.0')
    def protection_types(self) -> set[str]:
        """Return the protection types available on this site.

        **Example:**

        >>> site = pywikibot.Site('wikipedia:test')
        >>> sorted(site.protection_types())
        ['create', 'edit', 'move', 'upload']

        .. version-deprecated:: 10.5
           Use :attr:`restrictions[types]<restrictions>` instead.

        :return: Protection types available
        """
        return self.restrictions['types']

    @deprecated("the 'restrictions' property", since='10.5.0')
    def protection_levels(self) -> set[str]:
        """Return the protection levels available on this site.

        **Example:**

        >>> site = pywikibot.Site('wikipedia:test')
        >>> sorted(site.protection_levels())
        ['', 'autoconfirmed', ... 'sysop', 'templateeditor']

        .. version-deprecated:: 10.5
           Use :attr:`restrictions[levels]<restrictions>` instead.

        :return: Protection levels available
        """
        return self.restrictions['levels']

    @property
    def restrictions(self) -> dict[str, set[str]]:
        """Return the page restrictions available on this site.

        **Example:**

        >>> site = pywikibot.Site('wikipedia:test')
        >>> r = site.restrictions
        >>> sorted(r['types'])
        ['create', 'edit', 'move', 'upload']
        >>> sorted(r['levels'])
        ['', 'autoconfirmed', ... 'sysop', 'templateeditor']

        .. version-added:: 10.5
        .. seealso:: :meth:`page_restrictions`

        :return: Dict with keys 'types', 'levels', 'cascadinglevels' and
            'semiprotectedlevels', all as sets of strings
        """
        return {k: set(v) for k, v in self.siteinfo['restrictions'].items()}

    _protect_errors = {
        'noapiwrite': 'API editing not enabled on {site} wiki',
        'writeapidenied': 'User {user} not allowed to edit through the API',
        'permissiondenied':
            'User {user} not authorized to protect pages on {site} wiki.',
        'cantedit':
            "User {user} can't protect this page because user {user} "
            "can't edit it.",
        'protect-invalidlevel': 'Invalid protection level'
    }

    @need_right('protect')
    @deprecated_args(reason='summary')  # since 11.8.0
    def protect(
        self,
        page: BasePage,
        protections: dict[str, str | None],
        summary: str,
        expiry: datetime.datetime | str | None = None,
        **kwargs: Any
    ) -> None:
        """(Un)protect a wiki page. Requires *protect* right.

        .. seealso::
           - :meth:`page.BasePage.protect`
           - :attr:`restrictions`
           - :meth:`page_restrictions`
           - :api:`Protect`

        .. version-changed:: 11.8
           The *reason* parameter was renamed to *summary*.

        :param protections: A dict mapping type of protection to
            protection level of that type. Refer :meth:`restrictions`
            for valid restriction types restriction levels. If None is
            given, however, that protection will be skipped.
        :param summary: Summary for the action.
        :param expiry: When the block should expire. This expiry will be
            applied to all protections. If ``None``, ``'infinite'``,
            ``'indefinite'``, ``'never'``, or ``''`` is given, there is
            no expiry.
        """
        token = self.tokens['csrf']
        self.lock_page(page)

        protections_list = [ptype + '=' + level
                            for ptype, level in protections.items()
                            if level is not None]
        parameters = merge_unique_dicts(
            kwargs,
            action='protect',
            title=page,
            token=token,
            protections=protections_list,
            reason=summary,
            expiry=expiry or None,  # pass None instead of empty str
        )

        req = self.simple_request(**parameters)
        try:
            result = req.submit()
        except APIError as err:
            errdata = {
                'site': self,
                'user': self.user(),
            }
            if err.code in self._protect_errors:
                raise Error(
                    self._protect_errors[err.code].format_map(errdata)
                ) from None
            pywikibot.debug(
                'protect: Unexpected error code %s received.', err.code)
            raise
        else:
            protection = {}
            for d in result['protect']['protections']:
                expiry = d.pop('expiry')
                ptype, level = d.popitem()
                if level:
                    protection[ptype] = (level, expiry)
            page._protection = protection
        finally:
            self.unlock_page(page)

    @need_right('block')
    def blockuser(
        self,
        user: pywikibot.page.User,
        expiry: datetime.datetime | str | bool,
        reason: str,
        anononly: bool = True,
        nocreate: bool = True,
        autoblock: bool = True,
        noemail: bool = False,
        reblock: bool = False,
        allowusertalk: bool = False
    ) -> dict[str, Any]:
        """Block a user for certain amount of time and for a certain reason.

        .. seealso:: :api:`Block`

        :param user: The username/IP to be blocked without a namespace.
        :param expiry: The length or date/time when the block expires. If
            'never', 'infinite', 'indefinite' it never does. If the value is
            given as a str it's parsed by php's strtotime function:

                https://www.php.net/manual/en/function.strtotime.php

            The relative format is described there:

                https://www.php.net/manual/en/datetime.formats.relative.php

            It is recommended to not use a str if possible to be
            independent of the API.
        :param reason: The reason for the block.
        :param anononly: Disable anonymous edits for this IP.
        :param nocreate: Prevent account creation.
        :param autoblock: Automatically block the last used IP address and all
            subsequent IP addresses from which this account logs in.
        :param noemail: Prevent user from sending email through the wiki.
        :param reblock: If the user is already blocked, overwrite the existing
            block.
        :param allowusertalk: Whether the user can edit their talk page while
            blocked.
        :return: The data retrieved from the API request.
        """
        token = self.tokens['csrf']
        if expiry is False:
            expiry = 'never'
        req = self.simple_request(action='block', user=user.username,
                                  expiry=expiry, reason=reason, token=token,
                                  anononly=anononly, nocreate=nocreate,
                                  autoblock=autoblock, noemail=noemail,
                                  reblock=reblock, allowusertalk=allowusertalk)
        return req.submit()

    @need_right('unblock')
    def unblockuser(
        self,
        user: pywikibot.page.User,
        reason: str | None = None
    ) -> dict[str, Any]:
        """Remove the block for the user.

        .. seealso:: :api:`Block`

        :param user: The username/IP without a namespace.
        :param reason: Reason for the unblock.
        """
        req = self.simple_request(action='unblock',
                                  user=user.username,
                                  token=self.tokens['csrf'],
                                  reason=reason)
        return req.submit()

    @need_right('editmywatchlist')
    @deprecated_signature(since='10.4.0')
    def watch(
        self,
        pages: BasePage | str | list[BasePage | str],
        *,
        unwatch: bool = False,
        expiry: pywikibot.Timestamp | str | Literal[
            'infinite', 'indefinite', 'infinity', 'never'] | None = None
    ) -> bool:
        """Add or remove pages from watchlist.

        .. version-changed:: 10.4.0
           Added the *expiry* parameter to specify watch expiry time.
           Passing *unwatch* as a positional parameter is deprecated;
           it must be passed as keyword argument.

           .. note:: When watching a page without *expiry*, the function
              returns False if any page does not exist, because it was
              not added to the watchlist.

        .. seealso::
           - :api:`Watch`
           - :meth:`BasePage.watch`
           - :meth:`Site.watched_pages()
             <pywikibot.site._generators.GeneratorsMixin.watched_pages>`

        :param pages: A single page or a sequence of pages.
        :param unwatch: If True, remove pages from watchlist;
            if False add them (default).
        :param expiry: Expiry timestamp to apply to the watch. Passing
            None or omitting this parameter leaves any existing expiry
            unchanged. Expiry values may be relative (e.g. ``5 months``
            or ``2 weeks``) or absolute (e.g. ``2014-09-18T12:34:56Z``).
            For no expiry, use ``infinite``, ``indefinite``, ``infinity``
            or `never`. For absolute timestamps the :class:`Timestamp`
            class can be used.
        :return: True if API returns expected response; False otherwise.
            If *unwatch* is False, *expiry* is None or specifies no
            defined end date, return False if the page does not exist.
        :raises APIError: badexpiry: Invalid value for expiry parameter
        :raises KeyError: 'watch' isn't in API response
        :raises TypeError: Unexpected keyword argument
        """
        parameters = {
            'action': 'watch',
            'titles': pages,
            'token': self.tokens['watch'],
            'unwatch': unwatch,
            'expiry': expiry or None,
        }

        if not unwatch:
            parameters['expiry'] = expiry or None
        elif expiry:
            msg = (f'\nexpiry parameter ({expiry!r}) is ignored when '
                   f"unwatch=True.\nPlease omit 'expiry' when unwatching.")
            warn(msg, category=UserWarning, stacklevel=2)

        req = self.simple_request(**parameters)
        results = req.submit()
        watchtype = 'unwatched' if unwatch else 'watched'

        for r in results['watch']:
            if watchtype not in r:
                return False

            if 'missing' in r and 'watched' in r and 'expiry' not in r:
                return False

        return True

    def purgepages(
        self,
        pages: list[BasePage],
        forcelinkupdate: bool = False,
        forcerecursivelinkupdate: bool = False,
        converttitles: bool = False,
        redirects: bool = False
    ) -> bool:
        """Purge the server's cache for one or multiple pages.

        :param pages: List of Page objects
        :param forcelinkupdate: Update the links tables.
        :param forcerecursivelinkupdate: Update the links table, and
            update the links tables for any page that uses this page as
            a template.
        :param converttitles: Convert titles to other variants if
            necessary. Only works if the wiki's content language
            supports variant conversion.
        :param redirects: Automatically resolve redirects.
        :return: True if API returned expected response; False otherwise
        """
        req = self.simple_request(action='purge', titles=list(set(pages)))
        if converttitles:
            req['converttitles'] = True
        if redirects:
            req['redirects'] = True
        if forcelinkupdate:
            req['forcelinkupdate'] = True
        if forcerecursivelinkupdate:
            req['forcerecursivelinkupdate'] = True
        result = req.submit()
        try:
            result = result['purge']
        except KeyError:
            pywikibot.error(
                'purgepages: Unexpected API response:\n%s', result)
            return False
        if not all('purged' in page for page in result):
            return False
        if forcelinkupdate or forcerecursivelinkupdate:
            return all('linkupdate' in page for page in result)
        return True

    @need_right('edit')
    def is_uploaddisabled(self) -> bool:
        """Return True if upload is disabled on site.

        **Example:**

        >>> site = pywikibot.Site('commons')
        >>> site.is_uploaddisabled()
        False
        >>> site = pywikibot.Site('wikidata')
        >>> site.is_uploaddisabled()
        True
        """
        return not self.siteinfo['uploadsenabled']

    def stash_info(
        self,
        file_key: str,
        props: list[str] | None = None
    ) -> dict[str, Any]:
        """Get the stash info for a given file key.

        .. seealso:: :api:`Stashimageinfo`
        """
        props = props or None
        req = self.simple_request(action='query', prop='stashimageinfo',
                                  siifilekey=file_key, siiprop=props)
        return req.submit()['query']['stashimageinfo'][0]

    @need_right('upload')
    def upload(
        self,
        filepage: pywikibot.page.FilePage,
        **kwargs: Any
    ) -> bool:
        """Upload a file to the wiki.

        .. seealso:: :api:`Upload`

        Either source_filename or source_url, but not both, must be provided.

        .. version-changed:: 6.0
           keyword arguments required for all parameters except `filepage`

        .. version-changed:: 6.2:
           asynchronous upload is used if `asynchronous` parameter is set.

        For keyword arguments refer :class:`pywikibot.site._upload.Uploader`

        :param filepage: A FilePage object from which the wiki-name of the
            file will be obtained.
        :return: It returns True if the upload was successful and False
            otherwise.
        """
        if self.is_uploaddisabled():
            pywikibot.error(
                'Upload error: Local file uploads are disabled on %s.', self)
            return False

        return Uploader(self, filepage, **kwargs).upload()

    @deprecated_args(force='refresh')  # since 12.0.0
    def get_property_names(self, refresh: bool = False) -> list[str]:
        """Get property names for pages_with_property().

        .. seealso:: :api:`Pagepropnames`

        .. version-changed:: 12.0
           The *force* parameter was renamed to *refresh*.

        :param refresh: Force to retrieve userinfo ignoring cache
        """
        if refresh or not hasattr(self, '_property_names'):
            ppngen = self._generator(api.ListGenerator, 'pagepropnames')
            self._property_names = [pn['propname'] for pn in ppngen]
        return self._property_names

    def compare(
        self,
        old: _CompType,
        diff: _CompType,
        difftype: str = 'table'
    ) -> str:
        """Corresponding method to the 'action=compare' API action.

        .. hint:: Use :func:`diff.html_comparator` function to parse
           result.
        .. seealso:: :api:`Compare`

        :param old: Starting revision ID, title, Page, or Revision
        :param diff: Ending revision ID, title, Page, or Revision
        :param difftype: Type of diff. One of 'table' or 'inline'.
        :return: Returns an HTML string of a diff between two revisions.
        """
        # check old and diff types
        def get_param(item: object) -> tuple[str, str | int] | None:
            param = None
            if isinstance(item, str):
                param = 'title', item
            elif isinstance(item, pywikibot.Page):
                param = 'title', item.title()
            elif isinstance(item, int):
                param = 'rev', item
            elif isinstance(item, pywikibot.page.Revision):
                param = 'rev', item.revid
            return param

        old_t = get_param(old)
        if not old_t:
            raise TypeError('old parameter is of invalid type')
        diff_t = get_param(diff)
        if not diff_t:
            raise TypeError('diff parameter is of invalid type')

        params = {'action': 'compare',
                  f'from{old_t[0]}': old_t[1],
                  f'to{diff_t[0]}': diff_t[1],
                  'difftype': difftype}

        req = self.simple_request(**params)
        data = req.submit()
        return data['compare']['*']
