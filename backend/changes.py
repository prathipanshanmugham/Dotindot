"""Changing a saved record. A change holds only what was sent, and an emptied box can arrive as "nothing" (null).

What that means is known by the form that creates the record: a name can't be empty, a list becomes an empty list, an amount becomes 0, and
a status or a yes/no stays as it was. Saved as it came, one null used to break every page that adds up or lists that field, for everyone.
"""
from typing import Any, ClassVar, Optional, Type

from pydantic import BaseModel, model_validator
from pydantic_core import PydanticCustomError

UNCHANGED = {"password"}                     # left empty on purpose: "keep the one they have"


class Changes(BaseModel):
    """class ClientUpdate(Changes, of=ClientCreate): …"""
    created_with: ClassVar[Optional[Type[BaseModel]]] = None

    def __init_subclass__(cls, of: Optional[Type[BaseModel]] = None, **kwargs: Any):
        super().__init_subclass__(**kwargs)
        if of is not None:
            cls.created_with = of

    @model_validator(mode="before")
    @classmethod
    def _emptied(cls, data: Any):
        if cls.created_with is None or not isinstance(data, dict):
            return data
        out = dict(data)
        for name, value in data.items():
            field = cls.created_with.model_fields.get(name)
            if value is not None or field is None or name not in cls.model_fields:
                continue
            if name in UNCHANGED:
                del out[name]
            elif field.is_required():
                raise PydanticCustomError("empty", "{what} can't be empty", {"what": name.replace("_", " ").strip().capitalize()})
            else:
                usual = field.get_default(call_default_factory=True)
                if isinstance(usual, bool) or (isinstance(usual, str) and usual):
                    del out[name]            # a status or a yes/no: nothing was chosen, so nothing changes
                elif usual is not None:
                    out[name] = usual        # "", 0, [] or {}
        return out
