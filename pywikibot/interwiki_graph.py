#
# (C) Pywikibot team, 2006-2026
#
# Distributed under the terms of the MIT license.
#
"""Module with the Graphviz drawing calls."""
from __future__ import annotations

import itertools
import threading
from collections import Counter

import pywikibot
from pywikibot import config


try:
    import pydot
    PYDOT_ERROR = None
except ImportError as e:
    PYDOT_ERROR = e


class GraphSavingThread(threading.Thread):

    """Threaded graph renderer.

    Rendering a graph can take extremely long. We use
    multithreading because of that.

    TODO: Find out if several threads running in parallel
    can slow down the system too much. Consider adding a
    mechanism to kill a thread if it takes too long.
    """

    def __init__(self, graph: pydot.Dot,
                 origin: pywikibot.page.Page) -> None:
        """Initializer."""
        super().__init__()
        self.graph = graph
        self.origin = origin

    def run(self) -> None:
        """Write graphs to the data directory.

        .. version-changed:: 11.0
           use explicit ``utf-8`` encoding.
        """
        for fmt in config.interwiki_graph_formats:
            filename = config.datafilepath(
                'interwiki-graphs/' + getFilename(self.origin, fmt))
            if self.graph.write(filename, prog='dot', format=fmt,
                                encoding='utf-8'):
                pywikibot.info('Graph saved as %s', filename)
            else:
                pywikibot.info('Graph could not be saved as %s', filename)


class Subject:

    """Data about a page with translations on multiple wikis."""

    def __init__(self, origin: pywikibot.page.Page | None = None) -> None:
        """Initializer.

        :param origin: The page on the 'origin' wiki
        """
        # Remember the "origin page"
        self.origin = origin

        # found_in is a dictionary where pages are keys and lists of
        # pages are values. It stores where we found each page.
        # As we haven't yet found a page that links to the origin page, we
        # start with an empty list for it.
        self.found_in: dict[pywikibot.Page, list[pywikibot.Page]] = {}
        if origin:
            self.found_in = {origin: []}


class GraphDrawer:

    """Graphviz (dot) code creator."""

    def __init__(self, subject: pywikibot.interwiki_graph.Subject) -> None:
        """Initializer.

        :param subject: Page data to graph :raises ImportError if pydot
            is not installed
        """
        if PYDOT_ERROR:
            msg = f'pydot is not installed: {PYDOT_ERROR}.'
            raise ImportError(msg)
        self.graph: pydot.Dot | None = None
        self.subject = subject

    @staticmethod
    def getLabel(page: pywikibot.page.Page) -> str:
        """Get label for page."""
        return f'"{page.site.code}:{page.title()}"'

    def _octagon_site_set(self) -> set[pywikibot.site.BaseSite]:
        """Build a list of sites with more than one valid page."""
        page_list = self.subject.found_in

        # Only track sites of normal pages
        each_site = (page.site for page in page_list
                     if page.exists() and not page.isRedirectPage())

        return {x[0] for x in itertools.takewhile(
            lambda x: x[1] > 1,
            Counter(each_site).most_common())}

    def addNode(self, page: pywikibot.page.Page) -> None:
        """Add a node for page."""
        assert self.graph is not None
        node = pydot.Node(self.getLabel(page), shape='rectangle')
        node.set_URL(f'"http://{page.site.hostname()}'
                     f'{page.site.get_address(page.title(as_url=True))}"')
        node.set_style('filled')
        node.set_fillcolor('white')
        node.set_fontsize('11')
        if not page.exists():
            node.set_fillcolor('#aaa')
            node.set_style('filled,bold')  # non exists page
        elif page.isRedirectPage():
            node.set_fillcolor('#aff')  # redirect
        elif page.isDisambig():
            node.set_fillcolor('#fda')  # disambig
        elif page.site in self.octagon_sites:
            node.set_fillcolor('pink')  # conflicted page
        if page.namespace() != self.subject.origin.namespace():
            node.set_color('green')
            node.set_style('filled,bold')  # diffs NS
        if page.site in self.octagon_sites:
            node.set_shape('octagon')  # conflicted page
        self.graph.add_node(node)

    def addDirectedEdge(self, page: pywikibot.page.Page,
                        refPage: pywikibot.page.Page) -> None:
        """Add a directed edge from refPage to page."""
        assert self.graph is not None
        # if page was given as a hint, referrers would be [None]
        if refPage is not None:
            sourceLabel = self.getLabel(refPage)
            targetLabel = self.getLabel(page)
            edge = pydot.Edge(sourceLabel, targetLabel)

            oppositeEdge = self.graph.get_edge(targetLabel, sourceLabel)
            if oppositeEdge:
                oppositeEdge = oppositeEdge[0]
                oppositeEdge.set_dir('both')
                oppositeEdge.set_color('black')
                oppositeEdge.set_tooltip(
                    f'{targetLabel[1:-1]} <-> {sourceLabel[1:-1]}'
                )
            # workaround for sf.net bug 401: prevent duplicate edges
            # (it is unclear why duplicate edges occur)
            # https://sourceforge.net/p/pywikipediabot/bugs/401/
            elif self.graph.get_edge(sourceLabel, targetLabel):
                pywikibot.error(
                    'Tried to create duplicate edge from %s to %s',
                    refPage, page)
                # duplicate edges would be bad because then get_edge() would
                # give a list of edges, not a single edge when we handle the
                # opposite edge.
            else:
                edge.set_color('#990')  # one-way links
                # add edge
                if refPage.site == page.site:
                    edge.set_color('blue')  # mark redirect
                elif not page.exists():
                    edge.set_color('red')  # mark dead links
                elif refPage.isDisambig() != page.isDisambig():
                    edge.set_color('orange')  # disambig and non-disambig
                elif (
                    refPage.site in self.octagon_sites
                    or page.site in self.octagon_sites
                ):
                    edge.set_color('red')  # conflicted pages
                elif refPage.namespace() != page.namespace():
                    edge.set_color('green')  # pages in diffs NS
                self.graph.add_edge(edge)

    def saveGraphFile(self) -> None:
        """Write graphs to the data directory."""
        assert self.graph is not None
        thread = GraphSavingThread(self.graph, self.subject.origin)
        thread.start()

    def createGraph(self) -> None:
        """Create graph of the interwiki links.

        For more info see
        https://meta.wikimedia.org/wiki/Interwiki_graphs
        """
        pywikibot.info(
            'Preparing graph for %s', self.subject.origin.title())
        # create empty graph
        self.graph = pydot.Dot()

        self.octagon_sites = self._octagon_site_set()

        for page in self.subject.found_in:
            # a node for each found page
            self.addNode(page)
        # mark start node by pointing there from a black dot.
        firstLabel = self.getLabel(self.subject.origin)
        self.graph.add_node(pydot.Node('start', shape='point'))
        self.graph.add_edge(pydot.Edge('start', firstLabel))
        for page, referrers in self.subject.found_in.items():
            for refPage in referrers:
                self.addDirectedEdge(page, refPage)
        self.saveGraphFile()


def getFilename(page: pywikibot.page.Page,
                extension: str | None = None) -> str:
    """Create a filename that is unique for the page.

    :param page: Page used to create the new filename
    :param extension: File extension
    :return: Filename of <family>-<lang>-<page>.<ext>
    """
    filename = '-'.join((page.site.family.name,
                         page.site.code,
                         page.title(as_filename=True)))
    if extension:
        filename += f'.{extension}'
    return filename
