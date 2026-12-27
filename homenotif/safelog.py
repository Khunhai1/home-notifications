"""The job's logs are public (GitHub Actions on a public repo): they must not reveal the search or the matches."""
import traceback

import httpx


def describe(exc):
    """What failed and where, without the message: it can hold search URLs, addresses or listing data."""
    what = type(exc).__name__
    if isinstance(exc, httpx.HTTPStatusError):
        what += f" {exc.response.status_code}"
    elif isinstance(exc, RuntimeError):  # raised by this project, with a message that is safe to show
        what += f": {exc}"
    what += "\n" + "".join(traceback.format_tb(exc.__traceback__))
    earlier = exc.__cause__ or exc.__context__  # a failing clean-up otherwise hides the error that led to it
    return what + (f"after {describe(earlier)}" if earlier else "")
