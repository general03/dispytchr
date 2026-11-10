import asyncio
from collections.abc import Callable, Coroutine
from typing import Any

import pytest
from fastapi import Request
from fastapi.responses import JSONResponse

from dispytchr.adapters.inbound.http.errors import domain_error_handler, validation_error_handler

REQUEST = Request({"type": "http", "method": "POST", "path": "/", "headers": []})


@pytest.mark.parametrize("handler", [domain_error_handler, validation_error_handler])
def test_handler_re_raises_an_exception_it_does_not_handle(
    handler: Callable[[Request, Exception], Coroutine[Any, Any, JSONResponse]],
) -> None:
    with pytest.raises(ValueError, match="not for this handler"):
        asyncio.run(handler(REQUEST, ValueError("not for this handler")))
