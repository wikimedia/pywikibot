#
# (C) Pywikibot team, 2009-2026
#
# Distributed under the terms of the MIT license.
#
"""Logging tools."""
from __future__ import annotations

import logging

from pywikibot.userinterfaces.terminal_interface_base import colorTagR


class LoggingFormatter(logging.Formatter):

    """Format LogRecords for output to file."""

    def format(self, record):
        """Strip trailing newlines before outputting text to file.

        Warnings captured from the warnings system bypass ``logoutput()``,
        so their context variables must be set here.
        """
        if record.name == 'py.warnings' \
           and 'caller_file' not in record.__dict__:
            record.__dict__['caller_file'] = record.filename
            record.__dict__['caller_name'] = record.module
            record.__dict__['caller_line'] = record.lineno

        # remove color tags
        if record.msg and isinstance(record.msg, str):
            record.msg = colorTagR.sub('', record.msg)

        return super().format(record).rstrip()
