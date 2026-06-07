"""
Print override module - loads first in both pytest and uvicorn contexts.
Redirects print() through uvicorn's own error logger so output reaches terminal.
"""
import sys
import builtins
import logging

# Use uvicorn.error which is the logger that uvicorn itself uses
# This ensures output goes through the same channel as uvicorn's INFO messages
_uvicorn_logger = logging.getLogger('uvicorn.error')

_orig_print = builtins.print
def _print_override(*args, sep=' ', end='\n', file=None, flush=False):
    if file is None or file is sys.stdout:
        _uvicorn_logger.info(sep.join(str(a) for a in args))
    else:
        _orig_print(*args, sep=sep, end=end, file=file, flush=flush)

builtins.print = _print_override
