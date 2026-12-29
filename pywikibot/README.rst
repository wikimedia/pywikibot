=========================================================================
**This is a package to build robots for MediaWiki wikis like Wikipedia.**
=========================================================================


Please do not play with this package.
-------------------------------------
These programs can actually modify the live wiki on the net, and proper
wiki-etiquette should be followed before running it on any wiki.

To get started on proper usage of the bot framework, please refer to:

    `Manual:Pywikibot <https://www.mediawiki.org/wiki/Manual:Pywikibot>`_

.. include:: CONTENT.rst

**External software can be used with Pywikibot:**
  * Pydot, Pyparsing and Graphviz for use with interwiki_graph.py
  * PyMySQL to access MySQL database for use with pagegenerators.py
  * googlesearch-python to access Google Web API for use with pagegenerators.py


You need to have at least Python version `3.10 <https://www.python.org/downloads/>`_
or newer installed on your computer to be able to run any of the code in this
package. Please refer the manual at mediawiki for further details and
restrictions.


You do not need to "install" this package to be able to make use of
it. You can actually just run it from the directory where you unpacked
it or where you have your copy of the git sources, the directory mode.


Pywikibot can be used without a user configuration file but it is recommended to
have one. The default file name is ``user-config.py``. If no user configuration
file is found, Pywikibot uses default settings. You can create the configuration
file using the :mod:`generate_user_files<pywikibot.scripts.generate_user_files>`
script. It allows you to specify the family and language code of the site you are
working on, your bot's username, and other configuration settings. You can choose
to create a minimal or extended configuration file. For additional configuration
options, see the :mod:`config` module.


To make authenticated changes, create an account and configure its username and
authentication credentials. You can then use the :mod:`login<pywikibot.scripts.login>`
script to log in. Anonymous editing is not possible.
