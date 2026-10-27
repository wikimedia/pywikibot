#
# (C) Pywikibot team, 2008-2026
#
# Distributed under the terms of the MIT license.
#
"""Page filter generators provided by the pagegenerators module."""
from __future__ import annotations

import datetime
import re
from functools import partial
from typing import TYPE_CHECKING, NamedTuple

import pywikibot
from pywikibot import config
from pywikibot.exceptions import NoPageError
from pywikibot.proofreadpage import ProofreadPage
from pywikibot.tools import normalize_username
from pywikibot.tools.itertools import filter_unique


if TYPE_CHECKING:
    from collections.abc import Generator, Iterable, Sequence
    from typing import Union

    from pywikibot.site import BaseSite, Namespace

    PRELOAD_SITE_TYPE = dict[pywikibot.site.BaseSite,
                             list[pywikibot.page.BasePage]]
    PATTERN_STR_OR_SEQ_TYPE = Union[
        str,
        re.Pattern[str],
        Sequence[str],
        Sequence[re.Pattern[str]],
    ]


# This is the function that will be used to de-duplicate page iterators.
_filter_unique_pages = partial(
    filter_unique, key=lambda page: '{}:{}:{}'.format(*page._cmpkey()))


def _output_if(predicate: bool, msg: str) -> None:
    if predicate:
        pywikibot.info(msg)


def NamespaceFilterPageGenerator(
    generator: Iterable[pywikibot.page.BasePage],
    namespaces: frozenset[Namespace]
    | str
    | Namespace
    | Sequence[str | Namespace],
    site: BaseSite | None = None,
) -> Generator[pywikibot.page.BasePage]:
    """A generator yielding pages from another generator in given namespaces.

    If a site is provided, the namespaces are validated using the namespaces
    of that site, otherwise the namespaces are validated using the default
    site.

    .. note:: API-based generators that have a "namespaces" parameter
       perform namespace filtering more efficiently than this generator.

    :param namespaces: List of namespace identifiers to limit results
    :param site: Site for generator results; mandatory if
        namespaces contains namespace names. Defaults to the default site.
    :raises KeyError: A namespace identifier was not resolved
    :raises TypeError: A namespace identifier has an inappropriate
        type such as NoneType or bool, or more than one namespace
        if the API module does not support multiple namespaces
    """
    # As site was only required if the namespaces contain strings, don't
    # attempt to use the config selected site unless the initial attempt
    # at resolving the namespaces fails.
    if site is None:
        site = pywikibot.Site()
    try:
        namespaces = site.namespaces.resolve(namespaces)
    except KeyError as e:
        pywikibot.log('Failed resolving namespaces:')
        pywikibot.error(e)
        raise

    return (page for page in generator if page.namespace() in namespaces)


def PageTitleFilterPageGenerator(
    generator: Iterable[pywikibot.page.BasePage],
    ignore_list: dict[str, dict[str, Sequence[str]]],
) -> Generator[pywikibot.page.BasePage]:
    """Yield only those pages are not listed in the ignore list.

    :param ignore_list: Family names are mapped to dictionaries in which
        language codes are mapped to lists of page titles. Each title must
        be a valid regex.
    """
    compiled_ignores: dict[str, tuple[re.Pattern[str], ...]] = {}
    for page in generator:
        site = page.site
        sitename = site.sitename
        try:
            compiled_site_ignores = compiled_ignores[sitename]
        except KeyError:
            try:
                site_ignores = ignore_list[site.family.name][site.code]
            except KeyError:
                yield page
                continue
            compiled_site_ignores = tuple(map(re.compile, site_ignores))
            compiled_ignores[sitename] = compiled_site_ignores

        page_title = page.title()
        if not any(pattern.search(page_title)
                   for pattern in compiled_site_ignores):
            yield page
            continue

        if config.verbose_output:
            pywikibot.info('Ignoring page %s', page_title)


def RedirectFilterPageGenerator(
    generator: Iterable[pywikibot.page.BasePage],
    no_redirects: bool = True,
    show_filtered: bool = False,
) -> Generator[pywikibot.page.BasePage]:
    """Yield pages from another generator that are redirects or not.

    :param no_redirects: Exclude redirects if True, else only include
        redirects.
    :param show_filtered: Output a message for each page not yielded
    """
    fmt = '{page} is {what} redirect page. Skipping.'
    what = 'a' if no_redirects else 'not a'

    for page in generator or []:
        is_redirect = page.isRedirectPage()
        if bool(no_redirects) != bool(is_redirect):  # xor
            yield page
            continue

        if show_filtered:
            pywikibot.info(fmt.format(what=what, page=page))


class ItemClaimFilter:

    """Item claim filter."""

    page_classes = {
        True: pywikibot.PropertyPage,
        False: pywikibot.ItemPage,
    }

    @classmethod
    def __filter_match(cls,
                       page: pywikibot.page.WikibasePage,
                       prop: str,
                       claim: str,
                       qualifiers: dict[str, str]) -> bool:
        """Return true if the page contains the claim given.

        :param page: The page to check
        :return: True if page contains the claim, false otherwise
        """
        if not isinstance(page, pywikibot.page.WikibasePage):  # T175151
            try:
                assert page.site.property_namespace
                assert page.site.item_namespace
                key = page.namespace() == page.site.property_namespace
                page_cls = cls.page_classes[key]
                page = page_cls(page.site, page.title(with_ns=False))
            except (AttributeError, AssertionError):
                try:
                    page = pywikibot.ItemPage.fromPage(page)
                except NoPageError:
                    return False

        def match_qualifiers(page_claim: pywikibot.page.Claim,
                             qualifiers: dict[str, str]) -> bool:
            return all(page_claim.has_qualifier(prop, val)
                       for prop, val in qualifiers.items())

        page_claims = page.get()['claims'].get(prop, [])
        return any(
            p_cl.target_equals(claim) and match_qualifiers(p_cl, qualifiers)
            for p_cl in page_claims)

    @classmethod
    def filter(
        cls,
        generator: Iterable[pywikibot.page.WikibasePage],
        prop: str,
        claim,
        qualifiers: dict[str, str] | None = None,
        negate: bool = False,
    ) -> Generator[pywikibot.page.WikibasePage]:
        """Yield all ItemPages which contain certain claim in a property.

        :param prop: Property id to check
        :param claim: Value of the property to check. An ItemPage
            instance or a string, e.g. 'Q37470'.
        :type claim: Itempage | str
        :param qualifiers: Dict of qualifiers that must be present, or
            None if qualifiers are irrelevant
        :param negate: True if pages that do *not* contain the specified
            claim should be yielded; otherwise False
        """
        qualifiers = qualifiers or {}
        for page in generator:
            if cls.__filter_match(page, prop, claim, qualifiers) is not negate:
                yield page


# name the generator methods
ItemClaimFilterPageGenerator = ItemClaimFilter.filter


def SubpageFilterGenerator(generator: Iterable[pywikibot.page.BasePage],
                           max_depth: int = 0,
                           show_filtered: bool = False
                           ) -> Generator[pywikibot.page.BasePage]:
    """Generator which filters out subpages based on depth.

    It looks at the namespace of each page and checks if that namespace
    has subpages enabled. If so, pages with forward slashes ('/') are
    excluded.

    :param generator: A generator object
    :param max_depth: Max depth of subpages to yield, at least zero
    :param show_filtered: Output a message for each page not yielded
    """
    assert max_depth >= 0, 'Max subpage depth must be at least 0'

    for page in generator:
        if page.depth <= max_depth:
            yield page
        elif show_filtered:
            pywikibot.info(
                'Page %s is a subpage that is too deep. Skipping.', page)


class RegexFilter:

    """Regex filter."""

    @classmethod
    def __filter_match(cls, regex: Sequence[re.Pattern[str]],
                       string: str, quantifier: str) -> bool:
        """Return True if string matches precompiled regex list.

        :param quantifier: A qualifier
        """
        if quantifier == 'all':
            match = all(r.search(string) for r in regex)
        else:
            match = any(r.search(string) for r in regex)
        return (quantifier == 'none') ^ match

    @classmethod
    def __precompile(cls, regex: PATTERN_STR_OR_SEQ_TYPE,
                     flag: int) -> list[re.Pattern[str]]:
        """Precompile the regex list if needed."""
        if isinstance(regex, list):
            regex_list = regex
        elif isinstance(regex, tuple):
            regex_list = list(regex)
        else:
            regex_list = [regex]

        for i, item in enumerate(regex_list):
            if isinstance(item, str):
                regex_list[i] = re.compile(item, flag)

        return regex_list

    @classmethod
    def titlefilter(cls,
                    generator: Iterable[pywikibot.page.BasePage],
                    regex: PATTERN_STR_OR_SEQ_TYPE,
                    quantifier: str = 'any',
                    ignore_namespace: bool = True
                    ) -> Generator[pywikibot.page.BasePage]:
        """Yield pages from another generator whose title matches regex.

        Uses regex option re.IGNORECASE depending on the quantifier parameter.

        If ignore_namespace is False, the whole page title is compared.

        .. note:: if you want to check for a match at the beginning of
           the title, you have to start the regex with "^"

        :param generator: Another generator
        :param regex: A regex which should match the page title
        :param quantifier: Must be one of the following values:
            'all' - yields page if title is matched by all regexes
            'any' - yields page if title is matched by any regexes
            'none' - yields page if title is NOT matched by any regexes
        :param ignore_namespace: Ignore the namespace when matching the title
        :return: Return a page depending on the matching parameters
        """
        # for backwards compatibility with compat for inverse parameter
        if quantifier is False:
            quantifier = 'any'
        elif quantifier is True:
            quantifier = 'none'
        reg = cls.__precompile(regex, re.IGNORECASE)
        for page in generator:
            title = page.title(with_ns=not ignore_namespace)
            if cls.__filter_match(reg, title, quantifier):
                yield page

    @classmethod
    def contentfilter(cls,
                      generator: Iterable[pywikibot.page.BasePage],
                      regex: PATTERN_STR_OR_SEQ_TYPE,
                      quantifier: str = 'any'
                      ) -> Generator[pywikibot.page.BasePage]:
        """Yield pages from another generator whose body matches regex.

        Uses regex option re.IGNORECASE depending on the quantifier
        parameter.

        For parameters see titlefilter above.
        """
        reg = cls.__precompile(regex, re.IGNORECASE | re.DOTALL)
        return (page for page in generator
                if cls.__filter_match(reg, page.text, quantifier))


def QualityFilterPageGenerator(
    generator: Iterable[pywikibot.page.BasePage],
    quality: list[int],
) -> Generator[pywikibot.page.BasePage]:
    """Wrap a generator to filter pages according to quality levels.

    This is possible only for pages with content_model 'proofread-page'.
    In all the other cases, no filter is applied.

    :param generator: A generator object
    :param quality: Any proofread-page quality levels (valid range 0-4)
    """
    for page in generator:
        if page.namespace() == page.site.proofread_page_ns:
            proofread_page = ProofreadPage(page)
            if proofread_page.quality_level in quality:
                yield proofread_page
        else:
            yield page


def CategoryFilterPageGenerator(
    generator: Iterable[pywikibot.page.BasePage],
    category_list: Sequence[pywikibot.page.Category],
) -> Generator[pywikibot.page.BasePage]:
    """Wrap a generator to filter pages by categories specified.

    :param generator: A generator object
    :param category_list: Categories used to filter generated pages
    """
    required_categories: set[pywikibot.page.BasePage] = set(category_list)
    for page in generator:
        remaining_categories = required_categories.copy()
        if not remaining_categories:
            yield page
            continue

        for category in page.categories():
            remaining_categories.discard(category)
            if not remaining_categories:
                yield page
                break


# name the generator methods
RegexFilterPageGenerator = RegexFilter.titlefilter
RegexBodyFilterPageGenerator = RegexFilter.contentfilter


class _Edit(NamedTuple):
    do_edit: datetime.datetime | None
    edit_start: datetime.datetime | None
    edit_end: datetime.datetime | None


def EdittimeFilterPageGenerator(
    generator: Iterable[pywikibot.page.BasePage],
    last_edit_start: datetime.datetime | None = None,
    last_edit_end: datetime.datetime | None = None,
    first_edit_start: datetime.datetime | None = None,
    first_edit_end: datetime.datetime | None = None,
    show_filtered: bool = False,
) -> Generator[pywikibot.page.BasePage]:
    """Wrap a generator to filter pages outside last or first edit range.

    :param generator: A generator object
    :param last_edit_start: Only yield pages last edited after this time
    :param last_edit_end: Only yield pages last edited before this time
    :param first_edit_start: Only yield pages first edited after this
        time
    :param first_edit_end: Only yield pages first edited before this
        time
    :param show_filtered: Output a message for each page not yielded
    """
    def to_be_yielded(edit: _Edit,
                      page: pywikibot.page.BasePage,
                      rev: pywikibot.page.Revision,
                      show_filtered: bool) -> bool:
        if not edit.do_edit:
            return True

        edit_time = rev.timestamp  # type: ignore[attr-defined]

        msg = (f'{type(edit).__name__} edit on {page} was on '
               f'{edit_time.isoformat()}.\nToo {{when}}. Skipping.')

        if edit_time < edit.edit_start:
            _output_if(show_filtered, msg.format(when='old'))
            return False

        if edit_time > edit.edit_end:
            _output_if(show_filtered, msg.format(when='recent'))
            return False

        return True

    latest_edit = _Edit(last_edit_start or last_edit_end,
                        last_edit_start or datetime.datetime.min,
                        last_edit_end or datetime.datetime.max)

    first_edit = _Edit(first_edit_start or first_edit_end,
                       first_edit_start or datetime.datetime.min,
                       first_edit_end or datetime.datetime.max)

    for page in generator or []:
        yield_for_last = to_be_yielded(latest_edit, page,
                                       page.latest_revision, show_filtered)
        yield_for_first = to_be_yielded(first_edit, page, page.oldest_revision,
                                        show_filtered)

        if yield_for_last and yield_for_first:
            yield page


def UserEditFilterGenerator(
    generator: Iterable[pywikibot.page.BasePage],
    username: str,
    timestamp: str | datetime.datetime | None = None,
    skip: bool = False,
    max_revision_depth: int | None = None,
    show_filtered: bool = False
) -> Generator[pywikibot.page.BasePage]:
    """Generator which will yield Pages modified by username.

    It only looks at the last editors given by max_revision_depth. If
    timestamp is set in MediaWiki format JJJJMMDDhhmmss, older edits are
    ignored. If skip is set, pages edited by the given user are ignored
    otherwise only pages edited by this user are given back.

    .. version-changed:: 11.9
       Normalize *username* to match canonical API names.

    :param generator: A generator object
    :param username: User name which edited the page
    :param timestamp: Ignore edits which are older than this timestamp
    :param skip: Ignore pages edited by the given user
    :param max_revision_depth: It only looks at the last editors given
        by max_revision_depth
    :param show_filtered: Output a message for each page not yielded
    """
    username = normalize_username(username) or ''
    if timestamp is None:
        ts = None
    else:
        ts = pywikibot.Timestamp.set_timestamp(timestamp)

    for page in generator:
        contribs = page.contributors(total=max_revision_depth, endtime=ts)
        if bool(contribs[username]) is not bool(skip):  # xor operation
            yield page
        elif show_filtered:
            pywikibot.info('Skipping %s', page.title(as_link=True))


def WikibaseItemFilterPageGenerator(
    generator: Iterable[pywikibot.page.BasePage],
    has_item: bool = True,
    show_filtered: bool = False,
) -> Generator[pywikibot.page.BasePage]:
    """A wrapper generator used to exclude if page has a Wikibase item or not.

    :param generator: Generator to wrap.
    :param has_item: Exclude pages without an item if True, or only
        include pages without an item if False
    :param show_filtered: Output a message for each page not yielded
    :return: Wrapped generator
    """
    why = "doesn't" if has_item else 'has'
    msg = f'{{page}} {why} a wikidata item. Skipping.'

    for page in generator or []:
        try:
            page_item = pywikibot.ItemPage.fromPage(page, lazy_load=False)
        except NoPageError:
            page_item = None

        to_be_skipped = bool(page_item) != has_item
        if to_be_skipped:
            _output_if(show_filtered, msg.format(page=page))
            continue

        yield page
