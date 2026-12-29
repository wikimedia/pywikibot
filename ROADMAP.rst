Release 12
==========

**Improvements**

* Omit form-encoded Content-Type on API GET in :meth:`data.api.Request._get_request_params`.
  (:phab:`T450264`)
* Validate :mod:`config.authenticate<config>` entries before use.
  Extract OAuth1 authentication preparation from :func:`comms.http.fetch`.
  Centralize OAuth1 credential detection in :mod:`comms.http`. (:phab:`T323849`)
* Show the username with hCaptcha message in :class:`data.api.Request`.
  (:phab:`T450241`)
* Redact sensitive data from API request logging. (:phab:`T446599`)
* Various performance, stability, and code quality improvements.
* Use lazy formatting in :mod:`logging` calls. (:phab:`T438257`)
* Add :meth:`pywikibot.User.autoconfirmed_timestamp` and
  :meth:`APISite.autoconfirmed_timestamp()<pywikibot.site._apisite.APISite.autoconfirmed_timestamp>`
  method. (:phab:`T446689`)
* Update saved qualifiers by hash in :meth:`page.Claim.changeTarget`. (:phab:`T186198`)
* Add :meth:`newly_categorized()<pywikibot.Category.newly_categorized>`  method to
  :class:`pywikibot.Category`. (:phab:`T440739`)
* Report hCaptcha edit failures with :exc:`exceptions.CaptchaError`. (:phab:`T444003`)
* Retry WikiHistory call on :exc:`exceptions.ServerError` with
  :meth:`WikiBlameMixin.authorship()<page._toolforge.WikiBlameMixin.authorship>`. (:phab:`T446347`)
* L10N updates
* Add crop support to OCR in :class:`proofreadpage.ProofreadPage`. (:phab:`T443552`)
* Add missing language mappings for ar, as, mr and ur to
  :attr:`userinterfaces.transliteration.NON_ASCII_DIGITS`. (:phab:`T445470`)
* Retry :class:`SPARQL queries<data.sparql.SparqlQuery>` when CentralAuth
  tokens are invalid. (:phab:`T444491`)
* Explicitly track :mod:`pagegenerators` options. (:phab:`T430137`)
* Recompute category position after removing templates in :func:`textlib.replaceCategoryLinks`
* Improve the color palette of :class:`interwiki_graph.GraphDrawer`. (:phab:`T442972`)
* Take the *timeout* keyword parameter into account in :func:`comms.http.fetch`.
* Add Transkribus OCR support to the :mod:`proofreadpage` module. (:phab:`T443330`)
* Update translations (i18n).

**Bugfixes**

* Match section fragments of :class:`textlib.SectionList` without bidirectional marks.
  (:phab:`T411307`)
* Handle None response in :meth:`data.sparql.SparqlQuery.ask`. (:phab:`T449195`)
* Support iterators in :meth:`tools.formatter.SequenceOutputter.out` (:phab:`T449667`)
* Raise KeyError in :meth:`NamespacesDict.resolve()
  <pywikibot.site._namespace.NamespacesDict.resolve>` for '--1' (:phab:`T449771`)
* Handle Spanish month name changes in :class:`textlib.TimeStripper` (:phab:`T448089`)
* Raise ValueError in :func:`tools.chars.url2string` when encodings is empty. (:phab:`T449768`)
* Handle empty uri list in :meth:`data.memento.get_closest_memento_url`. (:phab:`T449544`)
* Return empty list in :meth:`data.wikistats.WikiStats.sorted` when data is empty. (:phab:`T449348`)
* Refresh form elements in :meth:`page.LexemeForm.edit_elements` after successful edits.
* Defer commonsMedia claim conversion until :attr:`page.Claim.target` access. (:phab:`T168222`)
* Fix parent lookup for unsaved forms in :meth:`page.LexemeSubEntity.on_lexeme`.
* Preserve literal braces in :meth:`bot_choice.Option.formatted`. (:phab:`T448065`)
* Fix :class:`data.api.OptionSet` key validation. (:phab:`T447869`)
* Fix logging error when formatting captured warnings in :meth:`bot.LoggingFormatter.format`.
  (:phab:`T393957`)
* Catch ImportError in :mod:`textlib`. (:phab:`T446999`)
* Fix false positives in :func:`t4xtlib.does_text_contain_section`. (:phab:`T445996`)
* Fix nested *removetags* and *keeptags* in :class:`textlib.GetDataHTML`. (:phab:`T446941`)
* Match spaces and unicode whitespace in :func:`textlib.expandmarker`. (:phab:`T446371`)
* Set default site in :func:`textlib.extract_sections`. (:phab:`T446482`)
* Support empty sort_key in :meth:`pywikibot.Category.aslink`.  (:phab:`T446519`)
* Do not refresh tokens for a login request with a bad token. (:phab:`T423001`)
* Allow empty sort key in :func:`textlib.replaceCategoryInPlace`. (:phab:`T446276`)
* Clean up empty keys and suppress KeyError in
  :meth:`tools.collections.SizedKeyCollection.remove`. (:phab:`T445740`)
* Only take a source starting with a URL scheme as URL in :meth:`FilePage.upload()
  <pywikibot.FilePage.upload>` and :class:`specialbots.UploadRobot`; a local path
  containing ``://`` like ``C://image.png`` is uploaded as file. :func:`tools.is_url`
  was added for this check. (:phab:`T164450`)
* Use the page's data repository for its :meth:`page.BasePage.coordinates`. (:phab:`T363303`)


**Code cleanups**

* The *force* parameter of :class:`APISite<pywikibot.site._apisite.APISite>` and
  :class:`page.BasePage` methods was renamed to *refresh*. (:phab:`T433225`)
* Imports of :mod:`logging` functions from the :mod:`bot` module are are no longer supported.
* Remove ``Page.main_authors()``, deprecated since 9.3. Use
  :meth:`Page.authorship()<page._toolforge.WikiBlameMixin.authorship>` instead.
* The *content* parameter of :meth:`proofreadpage.IndexPage.page_gen` was dropped. (:phab:`T358635`)
* *total* argument in ``-logevents`` pagegenerators option was dropped;
  use ``-limit`` instead. (:phab:`T128981`)
* :class:`xmlreader.XmlDump` now defaults to ``revisions='latest'`` instead of
  ``'first_found'``. Use ``revisions='first_found'`` explicitly to retain the
  previous revision selection. (:phab:`T340804`)
* Remove the deprecated ``xmlreader.parseRestrictions`` alias; use
  :meth:`xmlreader.XmlDump.parse_restrictions` instead.
* Remove the deprecated conversion of ``bot=None`` to ``bot=True`` in
  :meth:`APISite.editpage()<pywikibot.site._apisite.APISite.editpage>`; use
  a boolean value for *bot*.
* *botflag* parameter of :meth:`Page.save()<page.BasePage.save>`, :meth:`Page.put()
  <page.BasePage.put>`, :meth:`Page.touch()<page.BasePage.touch>` and
  :meth:`Page.set_redirect_target()<page.Page.set_redirect_target>` was dropped; use *bot* instead.
* :meth:`BaseSite.languages()<pywikibot.site._basesite.BaseSite.languages>` was removed in
  favour of :attr:`BaseSite.codes<pywikibot.site._basesite.BaseSite.codes>`.
* :meth:`DataSite.getPropertyType()<pywikibot.site._datasite.DataSite.getPropertyType>`
  was removed in favour of :meth:`DataSite.get_property_type()
  <pywikibot.site._datasite.DataSite.get_property_type>`.
* :meth:`page.BasePage.userName` and :meth:`page.BasePage.isIpEdit` was removed in favour of
  ``user`` or ``anon`` attributes of :attr:`page.BasePage.latest_revision` property.
* The ``type`` parameter of :meth:`site.APISite.protectedpages()
  <pywikibot.site._generators.GeneratorsMixin.protectedpages>` was renamed to ``protect_type``.
* The ``all`` parameter of :meth:`site.APISite.namespace()
  <pywikibot.site._apisite.APISite.namespace>` was renamed to ``all_ns``.
* ``filter`` parameter of :func:`date.dh` was renamed to ``filter_func``.
* ``dict`` parameter of :class:`data.api.OptionSet` was renamed to ``data``.
* All parameters of :meth:`Page.templates<page.BasePage.templates>` and
  :meth:`Page.itertemplates()<page.BasePage.itertemplates>` must be given as keyworded arguments.
* ``iteritems`` method of :class:`data.api.Request` was removed; use ``items`` instead.
* :func:`version.get_toolforge_hostname` was remmoved.
* ``SequenceOutputter.output()`` was dropped; use :attr:`tools.formatter.SequenceOutputter.out`
  property instead.
* ``next`` parameter of :meth:`userinterfaces.transliteration.Transliterator.transliterate`
  was removed; use ``succ`` instead.
* ``userinterfaces.transliteration.transliterator`` object was dropped;  use
  :class:`Transliterator<userinterfaces.transliteration.Transliterator>` instead.

**Other breaking changes**

* Allow using Pywikibot without user-config.py by default.
  Invoking scripts via the pwb wrapper no longer fails or forces
  :mod:`pywikibot.scripts.generate_user_files` when user-config.py is absent.
  Explicitly setting ``PYWIKIBOT_NO_USER_CONFIG=0`` keeps the old behaviour and
  still raises RuntimeError, ``PYWIKIBOT_NO_USER_CONFIG=1`` still emits warnings,
  and a missing user config file set by *-config:* :ref:`global option<global options>`
  still fails when ``PYWIKIBOT_NO_USER_CONFIG`` is unset. The default site
  is `wikipedia:de`. The default usernames can be set by the environ variables
  ``PYWIKIBOT_USERNAME`` or ``PWB_USERNAME``. The :ref:`global options` *-site*,
  *-family*, *-code* and *-user* can be used to set or overwite these settings.
  See also the :mod:`config` module for further information. (:phab:`T439903`)
* Mandatory package requirements were updated (``packaging``, ``requests``)
* Optional package requirements were updated (``beautifulsoup4``, ``Pillow``, ``PyMySQL``,
  ``requests-sse``, ``wikitextparser``)
* Raise AttributeError instead of KeyError on `__getattr__` with
  :class:`tools.collections.DataRecord` so that `hasattr()` and `getattr()` work as expected;
  fix RecursionError when copying. (:phab:`T445740`)
* Support for MediaWiki <= 1.32 has been dropped. (:phab:`T430457`)
* Return insertion-ordered plain dictionaries for template parameters from
  :func:`textlib.extract_templates_and_params`,
  :func:`textlib.extract_templates_and_params_regex_simple`, and
  :attr:`page.Page.raw_extracted_templates`. These replace ``OrderedDict``;
  mapping equality no longer compares parameter order, and ``OrderedDict``
  methods such as ``move_to_end()`` are no longer available on the results.
* Python 3.9 support was dropped. (:phab:`T423572`)

Deprecations
============

This section lists features, methods, parameters, or attributes that are deprecated
and scheduled for removal in future Pywikibot releases.

Deprecated items may still work in the current release but are no longer recommended for use.
Users should update their code according to the recommended alternatives.

Pywikibot follows a clear deprecation policy: features are typically deprecated in one release and
removed in the third subsequent major release, remaining available for the two releases in between.


Pending removal in Pywikibot 13
-------------------------------

* 10.7.0: The old ``(type, value, traceback)`` signature in
  :meth:`tools.collections.GeneratorWrapper.throw` will be removed in Pywikibot 13, or earlier if it
  is dropped from a future Python release. (:phab:`T340641`)
* 10.6.0: :meth:`Family.isPublic()<family.Family.isPublic>` will be removed (:phab:`T407049`)
* 10.6.0: :meth:`Family.interwiki_replacements<family.Family.interwiki_replacements>` is deprecated;
  use :attr:`Family.code_aliases<family.Family.code_aliases>` instead.
* Keyword argument for *char* parameter of :meth:`Transliterator.transliterate
  <userinterfaces.transliteration.Transliterator.transliterate>` and
  positional arguments for *prev* and *succ* parameters are deprecated.
* 10.6.0: Positional arguments of :func:`daemonize()<daemonize.daemonize>` are deprecated and must
  be given as keyword arguments.
* 10.5.0: Accessing the fallback '*' keys in 'languages', 'namespaces', 'namespacealiases', and
  'skins' properties of :attr:`APISite.siteinfo<pywikibot.site._apisite.APISite.siteinfo>` are
  deprecated and will be removed.
* 10.5.0: The methods :meth:`APISite.protection_types()
  <pywikibot.site._apisite.APISite.protection_types>` and :meth:`APISite.protection_levels()
  <pywikibot.site._apisite.APISite.protection_levels>` are deprecated.
  :attr:`APISite.restrictions<pywikibot.site._apisite.APISite.restrictions>` should be used instead.
* 10.4.0: Require all parameters of :meth:`Site.allpages()
  <pywikibot.site._generators.GeneratorsMixin.allpages>` except *start* to be keyword arguments.
* 10.4.0: Positional arguments of :class:`pywikibot.Coordinate` are deprecated and must be given as
  keyword arguments.
* 10.3.0: :meth:`throttle.Throttle.getDelay` and :meth:`throttle.Throttle.setDelays` were renamed to
  :meth:`get_delay()<throttle.Throttle.get_delay>` and :meth:`set_delays()
  <throttle.Throttle.set_delays>`; the old methods will be removed (:phab:`T289318`)
* 10.3.0: :attr:`throttle.Throttle.next_multiplicity` attribute is unused and will be removed
  (:phab:`T289318`)
* 10.3.0: *requestsize* parameter of :class:`throttle.Throttle` call is deprecated and will be
  dropped (:phab:`T289318`)
* 10.3.0: :func:`textlib.to_latin_digits` will be removed in favour of
  :func:`textlib.to_ascii_digits`, ``NON_LATIN_DIGITS`` of :mod:`userinterfaces.transliteration`
  will be removed in favour of ``NON_ASCII_DIGITS`` (:phab:`T398146#10958283`)
* 10.2.0: :mod:`tools.threading.RLock<tools.threading>` is deprecated and moved to :mod:`backports`
  module. The :meth:`backports.RLock.count` method is also deprecated. For Python 3.14+ use ``RLock``
  from Python library ``threading`` instead. (:phab:`T395182`)
* 10.1.0: *revid* and *date* parameters of :meth:`Page.authorship()
  <page._toolforge.WikiBlameMixin.authorship>` were dropped
* 10.0.0: *last_id* of :class:`comms.eventstreams.EventStreams` was renamed to *last_event_id*
  (:phab:`T309380`)
* 10.0.0: 'millenia' argument for *precision* parameter of :class:`pywikibot.WbTime` is deprecated;
  'millennium' must be used instead
* 10.0.0: *includeredirects* parameter of :func:`pagegenerators.AllpagesPageGenerator` and
  :func:`pagegenerators.PrefixingPageGenerator` is deprecated and should be replaced by *filterredir*

Pending removal in Pywikibot 14
-------------------------------

* 11.9.0: The *force* parameter of :class:`pywikibot.User` methods was renamed to
  *refresh*. The old parameter name will be removed. (:phab:`T433225`)
* 11.8.0: The ``config.maxlag`` setting was renamed to :ref:`write_maxlag
  <Settings to Avoid Server Overload>`. The old setting variable will be dropped. (:phab:`T421642`)
* 11.8.0: Public *reason* and *comment* parameters used for page-action and
  upload summaries were renamed to *summary*. The old parameter names will
  be removed. (:phab:`T62442`)
* 11.7.0: :meth:`page.BasePage.getOldVersion` is now deprecated in favour of
  :meth:`get_revision(oldid, content=True).text<page.BasePage.get_revision>`. (:phab:`T433799`)
* 11.7.0: The *lang* parameter of the :func:`i18n.altlang` function is positional-only. Passing
  *lang* as a keyword argument is deprecated.
* 11.7.0: The interface of :meth:`APISite.assert_valid_iter_params()
  <pywikibot.site._apisite.APISite.assert_valid_iter_params>` was changed. The *msg_prefix*
  parameter is now positional-only and the *is_ts* parameter is now keyword-only. The previous
  interface is deprecated.
* 11.6.0: The *top_only* parameter of :meth:`APISite.usercontribs
  <pywikibot.site._generators.GeneratorsMixin.usercontribs>` has been deprecated; use *top* instead
  (:phab:`T308961`)
* 11.5.0: :func:`family.Family.post_get_convert` and :func:`family.Family.pre_put_convert` functions
  are deprecated and will be removed (:phab:`T431188`)
* 11.5.0: ``exceptions.TimeoutError`` is deprecated in favour of :exc:`exceptions.ApiTimeoutError`
* 11.5.0: :mod:`config` ``textfile_encoding`` variable will be removed; use 'utf-8' directly instead
  (:phab:`T430454`)
* 11.4.0: The signature of :meth:`APISite.allusers()
  <pywikibot.site._generators.GeneratorsMixin.allusers>` was changed;
  all parameters are keyword-only.
* 11.4.0: The signature of :func:`tools.open_archive` was changed. *filename* parameter is
  positional only, *use_extension* is keyword only.
* 11.0.0: The User-Agent variable *script_product* is deprecated; use *script* instead.
  The User-Agent variable *version* is deprecated; use *revision* instead.
  The User-Agent variables *lang*, *code* and *family* are deprecated; use *site* instead.
* 11.0.0: Positional argument for *block* parameter of :func:`pywikibot.async_manager` is
  deprecated; use a keyword argument instead.
* 11.0.0: Keyword parameters for *text_a* and *text_b* of :class:`diff.PatchManager` are deprecated.
  Positional parameters for *by_letter* and *replace_invisible* are deprecated.

Pending removal in Pywikibot 15
-------------------------------

* 12.0.0: The *force* parameter of :class:`APISite<pywikibot.site._apisite.APISite>` and
  :class:`page.BasePage` methods was renamed to *refresh*. The old parameter name will be
  removed. (:phab:`T433225`)
