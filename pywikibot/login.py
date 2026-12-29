#
# (C) Pywikibot team, 2003-2026
#
# Distributed under the terms of the MIT license.
#
"""Library to log the bot in to a wiki account."""
from __future__ import annotations

import datetime
import os
import re
import webbrowser
from ast import literal_eval
from enum import IntEnum
from pathlib import Path
from textwrap import fill
from typing import Any, cast
from warnings import warn

import pywikibot
from pywikibot import __url__, config
from pywikibot.comms import http
from pywikibot.exceptions import APIError, NoUsernameError
from pywikibot.tools import (
    PYTHON_VERSION,
    file_mode_checker,
    normalize_username,
)


try:
    import mwoauth
except ImportError as e:
    mwoauth = e

TEST_RUNNING = os.environ.get('PYWIKIBOT_TEST_RUNNING', '0') == '1'


class _PasswordFileWarning(UserWarning):

    """The format of password file is incorrect."""


# On some wikis you are only allowed to run a bot if there is a link to
# the bot's user page in a specific list.
# If bots are listed in a template, the templates name must be given as
# second parameter, otherwise it must be None
botList = {
    'wikipedia': {
        'simple': ['Wikipedia:Bots', '/links']
    },
}


class LoginStatus(IntEnum):

    """Enum for Login statuses.

    >>> LoginStatus.NOT_ATTEMPTED
    LoginStatus(-3)
    >>> LoginStatus.IN_PROGRESS.value
    -2
    >>> LoginStatus.NOT_LOGGED_IN.name
    'NOT_LOGGED_IN'
    >>> int(LoginStatus.AS_USER)
    0
    >>> LoginStatus(-3).name
    'NOT_ATTEMPTED'
    >>> LoginStatus(0).name
    'AS_USER'
    """

    NOT_ATTEMPTED = -3
    IN_PROGRESS = -2
    NOT_LOGGED_IN = -1
    AS_USER = 0

    def __repr__(self) -> str:
        """Return internal representation."""
        return f'LoginStatus({self})'


class LoginManager:

    """Site login manager."""

    def __init__(self, password: str | None = None,
                 site: pywikibot.site.BaseSite | None = None,
                 user: str | None = None) -> None:
        """Initializer.

        All parameters default to defaults in user-config.

        :param site: Site object to log into
        :param user: Username to use. If user is None, the username is
            loaded from config.usernames.
        :param password: Password to use
        :raises pywikibot.exceptions.NoUsernameError: No username is
            configured for the requested site.
        """
        site = cast('pywikibot.site.APISite', site or pywikibot.Site())

        if not user:
            config_names = config.usernames

            code_to_usr = config_names[site.family.name] or config_names['*']
            try:
                user = code_to_usr.get(site.code) or code_to_usr['*']
            except KeyError:
                raise NoUsernameError(
                    f"""\
Username for {site.family.name}:{site.code} is undefined.

To configure a username, use one of the following methods:

* Global option:         -user:<username>
* Environment variable:  PYWIKIBOT_USERNAME=<username>
* User config file:      Add the following line:
  usernames['{site.family.name}']['{site.code}'] = '<username>'

You can also create a user config file using generate_user_files script.
"""
                )

        self.password = password
        self.login_name = self.username = user
        self.site = site

        if getattr(config, 'password_file', ''):
            self.readPassword()

    def __repr__(self) -> str:
        """Return representation string for LoginManager.

        .. version-added:: 10.0
        """
        return f'{type(self).__name__}(user={self.username!r})'

    def check_user_exists(self) -> None:
        """Check that the username exists on the site.

        .. seealso:: :api:`Users`

        :raises pywikibot.exceptions.NoUsernameError: Username doesn't exist in
            user list.
        """
        # convert any Special:BotPassword usernames to main account equivalent
        main_username = self.username
        if '@' in self.username:
            warn('When using BotPasswords it is recommended that you store'
                 ' your login credentials in a password_file instead. See '
                 f'{__url__}/BotPasswords for instructions and more'
                 ' information.', stacklevel=2)
            main_username = self.username.partition('@')[0]

        try:
            data = self.site.allusers(start=main_username, total=1)
            user = next(data, {'name': None})
        except APIError as e:
            if e.code == 'readapidenied':
                pywikibot.warning("Could not check user '%s' exists on %s",
                                  main_username, self.site)
                return
            raise

        if user['name'] != main_username:
            # Report the same error as server error code NotExists
            msg = f"Username '{main_username}' does not exist on {self.site}"
            raise NoUsernameError(msg)

    def botAllowed(self) -> bool:
        """Check whether the bot is listed on a specific page.

        This allows bots to comply with the policy on the respective
        wiki.
        """
        code, fam = self.site.code, self.site.family.name
        if code in botList.get(fam, []):
            botlist_pagetitle, bot_template_title = botList[fam][code]
            botlist_page = pywikibot.Page(self.site, botlist_pagetitle)
            if bot_template_title:
                for template, params in botlist_page.templatesWithParams():
                    if (template.title() == bot_template_title
                            and params[0] == self.username):
                        return True
            else:
                for linked_page in botlist_page.linkedPages():
                    if linked_page.title(with_ns=False) == self.username:
                        return True
            return False

        # No bot policies on other sites
        return True

    def login_to_site(self) -> None:
        """Login to the site."""
        # This is overridden in ClientLoginManager
        raise NotImplementedError

    def storecookiedata(self) -> None:
        """Store cookie data."""
        http.cookie_jar.save(ignore_discard=True)

    def readPassword(self) -> None:
        """Read passwords from a file.

        .. warning:: **Do not forget to remove read access for other
           users!** Use chmod 600 for password-file.

        All lines below should be valid Python tuples in the form
        ``(code, family, username, password)``,
        ``(family, username, password)`` or ``(username, password)`` to
        set a default password for an username. The last matching entry
        will be used, so default usernames should occur above specific
        usernames.

        .. note:: For BotPasswords the password should be given like a
           :class:`BotPassword` object.

        The file must be either encoded in ASCII or UTF-8.

        **Example**::

         ('my_username', 'my_default_password')
         ('wikipedia', 'my_wikipedia_user', 'my_wikipedia_pass')
         ('en', 'wikipedia', 'my_en_wikipedia_user', 'my_en_wikipedia_pass')
         ('my_username', BotPassword('my_suffix', 'my_password'))

        .. version-changed:: 10.2
           Raises ValueError instead of AttributeError if password_file
               is not set.
        .. version-changed:: 10.7.1
           Due to vulnerability issue the password lines are no longer
           evaluated as Python source but parsed as literals.
           Raises ValueError if an exception occurs while evaluating a
           password line.


        :raises ValueError: `password_file` is not set in the
            ``user-config.py`` or entries are critical malformed
        :raises FileNotFoundError: Password file does not exist
        """
        if config.password_file is None:
            raise ValueError('password_file is not set in the user-config.py')

        # Set path to password file relative to the user_config
        # but fall back on absolute path for backwards compatibility
        password_path = Path(config.base_dir, config.password_file)

        params = {} if PYTHON_VERSION < (3, 13) else {'follow_symlinks': False}
        # test for symlink required for Python < 3.13
        if not password_path.is_file(**params) or password_path.is_symlink():
            password_path = Path(config.password_file)

        # ignore this check when running tests
        if not TEST_RUNNING and (not password_path.is_file(**params)
                                 or password_path.is_symlink()):
            raise FileNotFoundError(
                f'Password file {password_path.name} does not exist in '
                f'{password_path.parent}'
            )

        # We fix password file permission first.
        file_mode_checker(password_path, mode=config.private_files_permission)

        lines = password_path.read_text('utf-8').splitlines()
        line_len = len(lines)
        for n, line in enumerate(reversed(lines)):
            line = line.strip()
            if not line or line.startswith('#'):
                continue

            # sanity check
            if (line.count(', ') > 4 or len(line) > 250) and not TEST_RUNNING:
                raise ValueError('Password line too long or too complex')

            botpassword = 'BotPassword' in line
            if botpassword:
                line = line.replace('BotPassword', '')

            try:
                entry = literal_eval(line)
            except Exception:
                # catch the exceptions to not leak passwords to console or logs
                raise ValueError('Invalid password line format') from None

            if not isinstance(entry, tuple):
                warn(f'Invalid tuple in line {line_len - n}',
                     _PasswordFileWarning, stacklevel=2)
                continue

            if not 2 <= (entry_len := len(entry)) <= 4:
                warn(f'The length of tuple in line {line_len - n} should be 2 '
                     f'to 4, {entry_len} given',
                     _PasswordFileWarning, stacklevel=2)
                continue

            if botpassword:
                entry = (*entry[:-1], BotPassword(*entry[-1]))

            code, family, username, password = (
                self.site.code, self.site.family.name)[:4 - entry_len] + entry

            if (normalize_username(username) == self.username
                    and family == self.site.family.name
                    and code == self.site.code):
                if isinstance(password, str):
                    self.password = password
                    break

                if isinstance(password, BotPassword):
                    self.password = password.password
                    self.login_name = password.login_name(self.username)
                    break

                warn('Invalid password format', _PasswordFileWarning,
                     stacklevel=2)

    def login(self, retry: bool = False, autocreate: bool = False) -> bool:
        """Attempt to log into the server.

        .. seealso:: :api:`Login`

        :param retry: Infinitely retry if the API returns an unknown error
        :param autocreate: If true, allow auto-creation of the account
                           using unified login

        :raises pywikibot.exceptions.NoUsernameError: Username is not
            recognised by the site.
        """
        if not self.password:
            # First check that the username exists,
            # to avoid asking for a password that will not work.
            if not autocreate:
                self.check_user_exists()

            # As we don't want the password to appear on the screen, we set
            # password = True
            self.password = pywikibot.input(
                f'Password for user {self.login_name} on {self.site}'
                ' (no characters will be shown):',
                password=True
            )
        else:
            pywikibot.info('Logging in to %s as %s',
                           self.site, self.login_name)

        try:
            self.login_to_site()
        except APIError as e:
            error_code = e.code

            if error_code in ('NotExists', 'Illegal', 'readapidenied',
                              'Failed', 'Aborted', 'FAIL'):
                error_msg = f'{e.code} on {self.site}: {e.info}'
                raise NoUsernameError(error_msg)

            pywikibot.error('Login failed (%s).', error_code)
            if retry:
                self.password = None
                return self.login(retry=False)

        else:
            self.storecookiedata()
            pywikibot.log('Should be logged in now')
            return True

        return False


class ClientLoginManager(LoginManager):

    """Supply login_to_site method to use API interface.

    .. version-changed:: 8.0
       2FA login was enabled. LoginManager was moved from :mod:`data.api`
       to :mod:`login` module and renamed to *ClientLoginManager*.
    .. version-changed:: 10.2
       Secondary authentication via email was enabled.
    .. seealso::
       - :ext:`OATHAuth`
       - :ext:`EmailAuth`
    """

    _waituntil: datetime.datetime

    # API login parameters mapping
    mapping = {
        'user': ('lgname', 'username'),
        'password': ('lgpassword', 'password'),
        'ldap': ('lgdomain', 'domain'),
        'token': ('lgtoken', 'logintoken'),
        'result': ('result', 'status'),
        'success': ('Success', 'PASS'),
        'fail': ('Failed', 'FAIL'),
        'reason': ('reason', 'message')
    }

    def keyword(self, key):
        """Get API keyword from mapping."""
        return self.mapping[key][self.action != 'login']

    def _login_parameters(self, user: str, password: str) -> dict[str, str]:
        """Return login parameters."""
        botpassword = '@' in user or '@' in password
        self.action = 'login' if botpassword else 'clientlogin'
        # prepare default login parameters
        parameters = {'action': self.action,
                      self.keyword('user'): user,
                      self.keyword('password'): password}

        if self.action == 'login':
            parameters['lgtoken'] = self.site.tokens['login']

        if self.action == 'clientlogin':
            # clientlogin requires non-empty loginreturnurl
            parameters['loginreturnurl'] = 'https://example.com'
            parameters['rememberMe'] = '1'
            parameters['logintoken'] = self.site.tokens['login']

        if self.site.family.ldapDomain:
            parameters[self.keyword('ldap')] = self.site.family.ldapDomain

        return parameters

    def login_to_site(self) -> None:
        """Login to the site.

        Note, this doesn't do anything with cookies. The http module
        takes care of all the cookie stuff. Throws exception on failure.

        .. version-changed:: 8.0
           2FA login was implemented.
        .. version-changed:: 10.2
           Secondary authentication via email was implemented.
        .. version-changed:: 11.6
           Raise RuntimeError if login name  or password were not set.

        :raises RuntimeError: Unexpected API login response key or
            unexpected API login requests response, or login name  or
            password were not set.
        :raises APIError: API login error
        """
        if hasattr(self, '_waituntil') \
           and (now := datetime.datetime.now()) < self._waituntil:
            diff = self._waituntil - now
            pywikibot.warning(
                'Too many tries, waiting %s seconds before retrying.',
                diff.seconds)
            pywikibot.sleep(diff.seconds)

        self.site._loginstatus = LoginStatus.IN_PROGRESS

        if self.login_name is None or self.password is None:
            raise RuntimeError("'login_name' or 'password' were not set")

        # Bot passwords username contains @,
        # otherwise @ is not allowed in usernames.
        # @ in bot password is deprecated,
        # but we don't want to break bots using it.
        parameters = self._login_parameters(self.login_name, self.password)

        # base login request
        login_request = self.site._request(use_get=False,
                                           parameters=parameters)
        while True:
            # try to login
            try:
                login_result = login_request.submit()
            except pywikibot.exceptions.APIError as e:  # pragma: no cover
                login_result = {'error': e.__dict__}

            # clientlogin response can be clientlogin or error
            if self.action in login_result:
                response = login_result[self.action]
                result_key = self.keyword('result')
            elif 'error' in login_result:
                response = login_result['error']
                result_key = 'code'
            else:
                raise RuntimeError('Unexpected API login response key.')

            status = response[result_key]
            fail_reason = response.get(self.keyword('reason'), '')
            if status == self.keyword('success'):
                return

            if status in ('NeedToken', 'WrongToken', 'badtoken'):
                # if incorrect login token was used,
                # force relogin and generate fresh one
                pywikibot.error(
                    '%s: Received incorrect login token. Forcing re-login.',
                    status)
                # invalidate superior wiki cookies (T224712)
                pywikibot.data.api._invalidate_superior_cookies(
                    self.site.family)
                token = response.get('token')
                if not token:
                    self.site.tokens.clear()
                    token = self.site.tokens['login']
                login_request[self.keyword('token')] = token
                continue

            if status == 'UI':  # pragma: no cover
                # find token key
                token_key = None
                for request in response['requests']:
                    if 'fields' in request:
                        fields = request['fields']
                        keys = list(fields)
                        if len(keys) == 1:
                            token_key = keys[0]
                            field = fields[token_key]
                        break

                if not token_key:
                    raise RuntimeError('Unexpected API login requests response'
                                       f':\n{response["requests"]}')

                pywikibot.info(fill(response['message'], 77))
                if fail := response['messagecode'].endswith(('-failure',
                                                             '-failed')):
                    pywikibot.info(fill(field['help'], 77))
                token_val = pywikibot.input(field['label'], password=True)
                login_request[token_key] = token_val
                login_request['logincontinue'] = True

                if not fail:
                    del login_request['username']
                    del login_request['password']
                    del login_request['rememberMe']

                continue

            login_throttled = response.get('messagecode') == 'login-throttled'
            if (status == 'Throttled' or status == self.keyword('fail')
                    and (login_throttled or 'wait' in fail_reason)):
                wait = response.get('wait')
                if wait:
                    delta = datetime.timedelta(seconds=int(wait))
                else:
                    match = re.search(r'(\d+) (seconds|minutes)', fail_reason)
                    if match:
                        delta = datetime.timedelta(**{match[2]: int(match[1])})
                    else:
                        delta = datetime.timedelta()
                self._waituntil = datetime.datetime.now() + delta

            break

        if 'error' in login_result:
            raise pywikibot.exceptions.APIError(**response)

        raise pywikibot.exceptions.APIError(code=status, info=fail_reason)


class BotPassword:

    """BotPassword object for storage in password file."""

    def __init__(self, suffix: str, password: str) -> None:
        """Initializer.

        BotPassword function by using a separate password paired with a
        suffixed username of the form <username>@<suffix>.

        :param suffix: Suffix of the login name
        :param password: Bot password
        :raises _PasswordFileWarning: Suffix improperly specified
        """
        if '@' in suffix:
            warn('The BotPassword entry should only include the suffix',
                 _PasswordFileWarning, stacklevel=2)
        self.suffix = suffix
        self.password = password

    def login_name(self, username: str) -> str:
        """Construct the login name from the username and suffix.

        :param username: Username (without suffix)
        """
        return f'{username}@{self.suffix}'


class OauthLoginManager(LoginManager):

    """Site login manager using OAuth."""

    # NOTE: Currently OauthLoginManager use mwoauth directly to complete OAuth
    # authentication process

    def __init__(self, password: str | None = None,
                 site: pywikibot.site.BaseSite | None = None,
                 user: str | None = None) -> None:
        """Initializer.

        All parameters default to defaults in user-config.

        :param site: Site object to log into
        :param user: Consumer key
        :param password: Consumer secret
        :raises pywikibot.exceptions.NoUsernameError: No username is
            configured for the requested site.
        :raises ImportError: mwoauth package isn't installed
        """
        if isinstance(mwoauth, ImportError):
            raise ImportError(f'mwoauth is not installed: {mwoauth}.')
        assert password is not None and user is not None
        super().__init__(password=None, site=site, user=None)
        if self.password:
            warn(
                f'Password exists in password file for {self.site}: '
                f'{self.username}. Password is unnecessary and should be'
                ' removed if OAuth enabled.',
                _PasswordFileWarning, stacklevel=2
            )
        self._consumer_token = (user, password)
        self._access_token: tuple[str, str] | None = None

    def login(self, retry: bool = False, force: bool = False) -> bool:
        """Attempt to log into the server.

        .. seealso:: :api:`Login`

        :param retry: Infinitely retry if exception occurs during
            authentication.
        :param force: Force to re-authenticate
        """
        if self.access_token is None or force:
            pywikibot.info('Logging in to %s via OAuth consumer %s',
                           self.site, self.consumer_token[0])
            consumer_token = mwoauth.ConsumerToken(*self.consumer_token)
            handshaker = mwoauth.Handshaker(
                self.site.base_url(self.site.path()), consumer_token)
            try:
                redirect, request_token = handshaker.initiate()
                pywikibot.stdout('Authenticate via web browser..')
                webbrowser.open(redirect)
                pywikibot.stdout(
                    'If your web browser does not open automatically, please '
                    f'point it to: {redirect}'
                )
                request_qs = pywikibot.input('Response query string: ')
                access_token = handshaker.complete(request_token, request_qs)
                self._access_token = (access_token.key, access_token.secret)
                return True
            except Exception as e:
                pywikibot.error(e)
                if retry:
                    return self.login(retry=True, force=force)
                return False
        else:
            pywikibot.info('Logged in to %s via consumer %s',
                           self.site, self.consumer_token[0])
            return True

    @property
    def consumer_token(self) -> tuple[str, str]:
        """Return OAuth consumer key token and secret token.

        .. seealso:: :api:`Tokens`
        """
        return self._consumer_token

    @property
    def access_token(self) -> tuple[str, str] | None:
        """OAuth access key token and secret token.

        .. seealso:: :api:`Tokens`

        :getter: Return OAuth access key token and secret token.
        :setter: Add OAuth access key token and secret token.
            Implemented to discard user interaction token fetching,
            usually for tests.

            .. version-added:: 10.0
        """
        return self._access_token

    @access_token.setter
    def access_token(self, token: tuple[str, str]) -> None:
        """Add OAuth access key token and secret token."""
        self._access_token = token

    @property
    def identity(self) -> dict[str, Any] | None:
        """Get identifying information about a user via an authorized token.

        .. version-changed:: 9.6
           *leeway* parameter for ``mwoauth.identify`` function was
           increased to 30.0 seconds.
        """
        if self.access_token is None:
            pywikibot.error('Access token not set')
            return None

        consumer_token = mwoauth.ConsumerToken(*self.consumer_token)
        access_token = mwoauth.AccessToken(*self.access_token)
        try:
            identity = mwoauth.identify(self.site.base_url(self.site.path()),
                                        consumer_token,
                                        access_token,
                                        leeway=30.0)
        except Exception as e:
            pywikibot.error(e)
        else:
            return identity

        return None
