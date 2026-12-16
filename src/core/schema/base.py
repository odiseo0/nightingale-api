from pydantic import BaseModel as _BaseModel, model_validator
from pydantic.alias_generators import to_camel


def _reject_null_bytes(value: object) -> None:
    stack: list[object] = [value]
    while stack:
        current = stack.pop()
        if isinstance(current, str):
            if "\x00" in current:
                raise ValueError("No se permiten caracteres nulos")
        elif isinstance(current, dict):
            stack.extend(current.keys())
            stack.extend(current.values())
        elif isinstance(current, (list, tuple, set, frozenset)):
            stack.extend(current)


class BaseModel(_BaseModel):
    model_config = {
        "str_strip_whitespace": True,
        "from_attributes": True,
        "populate_by_name": True,
        "arbitrary_types_allowed": True,
        "protected_namespaces": (),
        "alias_generator": to_camel,
    }

    @model_validator(mode="before")
    @classmethod
    def _no_null_bytes(cls, value: object) -> object:
        if isinstance(value, (dict, list, tuple, set, frozenset, str)):
            _reject_null_bytes(value)
        return value
