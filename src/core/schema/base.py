from contextvars import ContextVar
from typing import Self

from pydantic import BaseModel as _BaseModel
from pydantic import ModelWrapValidatorHandler, model_validator
from pydantic.alias_generators import to_camel

_null_bytes_checked: ContextVar[bool] = ContextVar("_null_bytes_checked", default=False)
_CONTAINER_TYPES = (dict, list, tuple, set, frozenset)


def _reject_null_bytes(value: object) -> None:
    if isinstance(value, str):
        if "\x00" in value:
            raise ValueError("No se permiten caracteres nulos")
        return

    stack: list[object] = []
    if isinstance(value, dict):
        for k, v in value.items():
            if isinstance(k, str):
                if "\x00" in k:
                    raise ValueError("No se permiten caracteres nulos")
            elif isinstance(k, _CONTAINER_TYPES):
                stack.append(k)
            if isinstance(v, str):
                if "\x00" in v:
                    raise ValueError("No se permiten caracteres nulos")
            elif isinstance(v, _CONTAINER_TYPES):
                stack.append(v)
    elif isinstance(value, _CONTAINER_TYPES):
        stack.append(value)

    while stack:
        current = stack.pop()
        if isinstance(current, str):
            if "\x00" in current:
                raise ValueError("No se permiten caracteres nulos")
        elif isinstance(current, dict):
            for k, v in current.items():
                if isinstance(k, str):
                    if "\x00" in k:
                        raise ValueError("No se permiten caracteres nulos")
                elif isinstance(k, _CONTAINER_TYPES):
                    stack.append(k)
                if isinstance(v, str):
                    if "\x00" in v:
                        raise ValueError("No se permiten caracteres nulos")
                elif isinstance(v, _CONTAINER_TYPES):
                    stack.append(v)
        elif isinstance(current, (list, tuple, set, frozenset)):
            for item in current:
                if isinstance(item, str):
                    if "\x00" in item:
                        raise ValueError("No se permiten caracteres nulos")
                elif isinstance(item, _CONTAINER_TYPES):
                    stack.append(item)


class BaseModel(_BaseModel):
    model_config = {
        "str_strip_whitespace": True,
        "from_attributes": True,
        "populate_by_name": True,
        "arbitrary_types_allowed": True,
        "protected_namespaces": (),
        "alias_generator": to_camel,
    }

    @model_validator(mode="wrap")
    @classmethod
    def _no_null_bytes(
        cls, value: object, handler: ModelWrapValidatorHandler[Self]
    ) -> Self:
        if _null_bytes_checked.get() or not isinstance(
            value, (dict, list, tuple, set, frozenset, str)
        ):
            return handler(value)

        _reject_null_bytes(value)
        token = _null_bytes_checked.set(True)
        try:
            return handler(value)
        finally:
            _null_bytes_checked.reset(token)
