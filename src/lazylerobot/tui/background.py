"""Do something slow while the screen goes on."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable
from functools import partial


async def in_background[T](call: Callable[[], T]) -> T:
    """Like ``asyncio.to_thread``, but the program can end before the call does: a folder
    that is on another computer may never answer."""
    loop = asyncio.get_running_loop()
    future: asyncio.Future[T] = loop.create_future()

    def deliver(put: Callable[[], None]) -> None:
        if not future.done():  # nobody may be waiting any more
            put()

    def run() -> None:
        try:
            put = partial(future.set_result, call())
        except Exception as error:
            put = partial(future.set_exception, error)
        if not loop.is_closed():
            loop.call_soon_threadsafe(deliver, put)

    threading.Thread(target=run, daemon=True).start()
    return await future
