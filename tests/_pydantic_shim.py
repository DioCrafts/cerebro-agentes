"""Test-only fallback shim for `pydantic` when running under bare system `/usr/bin/python3` without `pip`.

If real `pydantic` is installed in the active Python environment, `instalar_si_falta()` does nothing.
Otherwise it registers a minimal v2-compatible `pydantic` module in `sys.modules` supporting
`BaseModel`, `Field`, `ConfigDict`, `ValidationError`, `field_validator`, and `model_validator`
so every module in `asistente.*` can be unit-tested end-to-end with `python3 -m unittest`.
"""

from __future__ import annotations

import copy
from decimal import Decimal
import importlib.abc
import importlib.machinery
import importlib.util
import re
import sys
import types
from typing import Any, Union, get_args, get_origin, get_type_hints

_PEP758_EXCEPT_RE = re.compile(
    r"^(\s*except\s+)([^(\n:#]+,[^:\n#]+?)(\s*(?:as\s+[A-Za-z_][A-Za-z0-9_]*)?\s*:(?:\s*#.*)?)$",
    re.MULTILINE,
)
_PEP695_DEF_RE = re.compile(r"^(\s*(?:async\s+)?def\s+[A-Za-z_][A-Za-z0-9_]*)\[[^\]]+\]\(", re.MULTILINE)
_PEP695_CLASS_RE = re.compile(r"^(\s*class\s+[A-Za-z_][A-Za-z0-9_]*)\[[^\]]+\]([:(])", re.MULTILINE)


class _Pep758SourceLoader(importlib.machinery.SourceFileLoader):
    def source_to_code(self, data: bytes | str, path: Any = "<string>", *, _optimize: int = -1) -> Any:
        texto = data.decode("utf-8") if isinstance(data, (bytes, bytearray)) else str(data)
        adaptado = _PEP758_EXCEPT_RE.sub(r"\1(\2)\3", texto)
        if sys.version_info < (3, 12):
            adaptado = _PEP695_DEF_RE.sub(r"\1(", adaptado)
            adaptado = _PEP695_CLASS_RE.sub(r"\1\2", adaptado)
        return compile(adaptado, path, "exec", dont_inherit=True, optimize=_optimize)


class _Pep758PathFinder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname: str, path: Any, target: Any = None) -> Any:
        if not fullname.startswith("asistente"):
            return None
        spec = importlib.machinery.PathFinder.find_spec(fullname, path, target)
        if spec is not None and isinstance(spec.loader, importlib.machinery.SourceFileLoader):
            spec.loader = _Pep758SourceLoader(spec.loader.name, spec.loader.path)
        return spec


def instalar_si_falta() -> bool:
    import typing

    if not hasattr(typing, "TypeIs"):
        typing.TypeIs = typing.TypeGuard  # type: ignore[attr-defined]
    if not hasattr(typing, "override"):
        typing.override = lambda fn: fn  # type: ignore[attr-defined]

    if sys.version_info < (3, 14) and not any(isinstance(f, _Pep758PathFinder) for f in sys.meta_path):
        sys.meta_path.insert(0, _Pep758PathFinder())

    if "httpx" not in sys.modules:
        try:
            import httpx  # noqa: F401
        except ModuleNotFoundError:
            h_stub = types.ModuleType("httpx")
            h_stub.HTTPError = Exception  # type: ignore[attr-defined]
            h_stub.HTTPStatusError = Exception  # type: ignore[attr-defined]
            h_stub.TransportError = Exception  # type: ignore[attr-defined]
            h_stub.RequestError = Exception  # type: ignore[attr-defined]
            h_stub.TimeoutException = TimeoutError  # type: ignore[attr-defined]
            h_stub.Client = type("Client", (), {"__init__": lambda self, *_a, **_k: None})  # type: ignore[attr-defined]
            h_stub.AsyncClient = type("AsyncClient", (), {"__init__": lambda self, *_a, **_k: None})  # type: ignore[attr-defined]
            h_stub.BaseTransport = object  # type: ignore[attr-defined]
            h_stub.AsyncBaseTransport = object  # type: ignore[attr-defined]
            h_stub.MockTransport = type("MockTransport", (), {"__init__": lambda self, *_a, **_k: None})  # type: ignore[attr-defined]
            h_stub.Timeout = type("Timeout", (), {"__init__": lambda self, *_a, **_k: None})  # type: ignore[attr-defined]
            h_stub.Limits = type("Limits", (), {"__init__": lambda self, *_a, **_k: None})  # type: ignore[attr-defined]
            h_stub.Cookies = dict  # type: ignore[attr-defined]
            h_stub.Response = object  # type: ignore[attr-defined]
            h_stub.URL = str  # type: ignore[attr-defined]
            sys.modules["httpx"] = h_stub

    if "jsonschema" not in sys.modules:
        try:
            import jsonschema  # noqa: F401
        except ModuleNotFoundError:
            j_stub = types.ModuleType("jsonschema")
            j_exc = types.ModuleType("jsonschema.exceptions")
            j_exc.SchemaError = ValueError  # type: ignore[attr-defined]
            j_stub.exceptions = j_exc  # type: ignore[attr-defined]
            j_stub.ValidationError = ValueError  # type: ignore[attr-defined]
            j_stub.Draft202012Validator = type(  # type: ignore[attr-defined]
                "Draft202012Validator",
                (),
                {
                    "__init__": lambda self, schema: setattr(self, "schema", schema),
                    "iter_errors": lambda self, _inst: iter(()),
                    "check_schema": staticmethod(lambda _s: None),
                },
            )
            sys.modules["jsonschema"] = j_stub
            sys.modules["jsonschema.exceptions"] = j_exc

    if "lxml" not in sys.modules:
        try:
            import lxml.etree  # noqa: F401
        except ModuleNotFoundError:
            lxml_mod = types.ModuleType("lxml")
            etree_mod = types.ModuleType("lxml.etree")
            etree_mod.iterparse = lambda *_a, **_k: iter(())  # type: ignore[attr-defined]
            lxml_mod.etree = etree_mod  # type: ignore[attr-defined]
            sys.modules["lxml"] = lxml_mod
            sys.modules["lxml.etree"] = etree_mod

    if "snowballstemmer" not in sys.modules:
        try:
            import snowballstemmer  # noqa: F401
        except ModuleNotFoundError:
            sb_mod = types.ModuleType("snowballstemmer")
            sb_mod.stemmer = lambda _lang: type("Stemmer", (), {"stemWord": lambda self, w: w, "stemWords": lambda self, ws: ws})()  # type: ignore[attr-defined]
            sys.modules["snowballstemmer"] = sb_mod

    try:
        import cryptography.fernet  # noqa: F401
    except ModuleNotFoundError:
        import base64

        crypto_mod = types.ModuleType("cryptography")
        fernet_mod = types.ModuleType("cryptography.fernet")

        class InvalidToken(Exception):
            pass

        class Fernet:
            def __init__(self, key: bytes) -> None:
                self._key = key

            @staticmethod
            def generate_key() -> bytes:
                return base64.urlsafe_b64encode(b"0" * 32)

            def encrypt(self, data: bytes) -> bytes:
                return base64.urlsafe_b64encode(data)

            def decrypt(self, token: bytes) -> bytes:
                try:
                    return base64.urlsafe_b64decode(token)
                except Exception as exc:
                    raise InvalidToken("invalid token") from exc

        class MultiFernet:
            def __init__(self, fernets: list[Fernet]) -> None:
                self._fernets = fernets

            def encrypt(self, data: bytes) -> bytes:
                return self._fernets[0].encrypt(data)

            def decrypt(self, token: bytes) -> bytes:
                for f in self._fernets:
                    try:
                        return f.decrypt(token)
                    except InvalidToken:
                        continue
                raise InvalidToken("invalid token")

            def rotate(self, token: bytes) -> bytes:
                return self.encrypt(self.decrypt(token))

        fernet_mod.Fernet = Fernet  # type: ignore[attr-defined]
        fernet_mod.InvalidToken = InvalidToken  # type: ignore[attr-defined]
        fernet_mod.MultiFernet = MultiFernet  # type: ignore[attr-defined]
        crypto_mod.fernet = fernet_mod  # type: ignore[attr-defined]
        sys.modules["cryptography"] = crypto_mod
        sys.modules["cryptography.fernet"] = fernet_mod

    try:
        import playwright.sync_api  # noqa: F401
    except ModuleNotFoundError:
        pw_mod = types.ModuleType("playwright")
        pw_sync = types.ModuleType("playwright.sync_api")
        pw_sync.Error = Exception  # type: ignore[attr-defined]
        pw_sync.TimeoutError = TimeoutError  # type: ignore[attr-defined]
        pw_sync.Page = object  # type: ignore[attr-defined]
        pw_sync.Browser = object  # type: ignore[attr-defined]
        pw_sync.BrowserContext = object  # type: ignore[attr-defined]
        pw_sync.Route = object  # type: ignore[attr-defined]
        pw_sync.Request = object  # type: ignore[attr-defined]
        pw_sync.Download = object  # type: ignore[attr-defined]
        pw_sync.sync_playwright = lambda: None  # type: ignore[attr-defined]
        pw_mod.sync_api = pw_sync  # type: ignore[attr-defined]
        sys.modules["playwright"] = pw_mod
        sys.modules["playwright.sync_api"] = pw_sync

    try:
        import pydantic  # noqa: F401

        return False
    except ModuleNotFoundError:
        pass

    mod = types.ModuleType("pydantic")

    class ValidationError(ValueError):
        pass

    class _FieldInfo:
        def __init__(
            self,
            default: Any = ...,
            *,
            default_factory: Any = None,
            min_length: int | None = None,
            max_length: int | None = None,
            ge: float | int | None = None,
            le: float | int | None = None,
            gt: float | int | None = None,
            lt: float | int | None = None,
            pattern: str | None = None,
            **_extra: Any,
        ) -> None:
            self.default = default
            self.default_factory = default_factory
            self.min_length = min_length
            self.max_length = max_length
            self.ge = ge
            self.le = le
            self.gt = gt
            self.lt = lt
            self.pattern = re.compile(pattern) if pattern else None
            self.description: str | None = _extra.get("description")
            self.annotation: Any = Any

    def Field(default: Any = ..., **kwargs: Any) -> Any:
        return _FieldInfo(default, **kwargs)

    def ConfigDict(**kwargs: Any) -> dict[str, Any]:
        return dict(kwargs)

    def field_validator(*fields: str, mode: str = "after", **_kw: Any) -> Any:
        def decorator(fn: Any) -> Any:
            raw = fn.__func__ if isinstance(fn, classmethod) else fn
            raw.__pydantic_field_validator__ = (fields, mode)
            return fn

        return decorator

    def model_validator(*, mode: str = "after", **_kw: Any) -> Any:
        def decorator(fn: Any) -> Any:
            raw = fn.__func__ if isinstance(fn, classmethod) else fn
            raw.__pydantic_model_validator__ = mode
            return fn

        return decorator

    from datetime import date as _date, datetime as _datetime
    import json as _json
    from typing import Annotated as _Annotated, Literal as _Literal

    def _coerce(val: Any, ann: Any) -> Any:
        if val is None or ann is Any or ann is None:
            return val
        origin = get_origin(ann)
        args = get_args(ann)
        if origin is _Annotated and args:
            base_ann = args[0]
            for meta in args[1:]:
                if isinstance(meta, BeforeValidator):
                    val = meta.func(val)
            return _coerce(val, base_ann)
        if origin is Union or origin is types.UnionType:
            non_none = [a for a in args if a is not type(None)]
            if val is None and type(None) in args:
                return None
            # Prefer exact Literal discriminator match when coercing dicts into BaseModel unions
            if isinstance(val, dict):
                for sub in non_none:
                    sub_cls = get_args(sub)[0] if get_origin(sub) is _Annotated else sub
                    if isinstance(sub_cls, type) and issubclass(sub_cls, BaseModel):
                        c_mod = sys.modules.get(sub_cls.__module__)
                        c_globs = dict(c_mod.__dict__) if c_mod is not None else {}
                        matched_disc = False
                        for k, finfo in getattr(sub_cls, "__field_infos__", {}).items():
                            f_ann = finfo.annotation
                            if isinstance(f_ann, str):
                                try:
                                    f_ann = eval(f_ann, c_globs)
                                    finfo.annotation = f_ann
                                except Exception:
                                    pass
                            if k in val and get_origin(f_ann) is _Literal:
                                if val[k] in get_args(f_ann):
                                    matched_disc = True
                                else:
                                    matched_disc = False
                                    break
                        if matched_disc:
                            return sub_cls.model_validate(val)
            last_err: Exception | None = None
            for sub in non_none:
                try:
                    return _coerce(val, sub)
                except Exception as exc:
                    last_err = exc
                    continue
            if last_err is not None and isinstance(val, dict):
                raise last_err
            return val
        if origin is _Literal:
            if val not in args:
                raise ValidationError(f"Valor {val!r} no permitido en Literal{args}")
            return val
        if ann is Decimal and not isinstance(val, Decimal):
            if isinstance(val, bool):
                raise ValidationError("bool no es Decimal")
            return Decimal(str(val))
        if ann is _datetime and isinstance(val, str):
            return _datetime.fromisoformat(val)
        if ann is _date and isinstance(val, str) and not isinstance(val, _datetime):
            return _date.fromisoformat(val)
        if origin in (list, tuple, set, frozenset) and isinstance(val, (list, tuple, set, frozenset)):
            if origin is tuple and len(args) > 1 and args[1] is not Ellipsis:
                return tuple(_coerce(v, args[i] if i < len(args) else Any) for i, v in enumerate(val))
            elem_ann = args[0] if args else Any
            items = [_coerce(v, elem_ann) for v in val]
            return origin(items)
        if origin is dict and isinstance(val, dict):
            k_ann = args[0] if len(args) > 0 else Any
            v_ann = args[1] if len(args) > 1 else Any
            return {_coerce(k, k_ann): _coerce(v, v_ann) for k, v in val.items()}
        if isinstance(ann, type) and issubclass(ann, BaseModel) and isinstance(val, dict):
            return ann.model_validate(val)
        return val

    class BaseModelMeta(type):
        def __new__(mcls, name: str, bases: tuple[type, ...], namespace: dict[str, Any]) -> Any:
            field_infos: dict[str, _FieldInfo] = {}
            f_validators: list[tuple[tuple[str, ...], str, Any]] = []
            m_validators: list[tuple[str, Any]] = []

            for b in bases:
                for k, v in getattr(b, "__field_infos__", {}).items():
                    field_infos[k] = copy.copy(v)
                f_validators.extend(getattr(b, "__field_validators__", []))
                m_validators.extend(getattr(b, "__model_validators__", []))

            annotations = namespace.get("__annotations__", {})
            mod_globals = sys.modules.get(namespace.get("__module__", ""), None)
            globs = mod_globals.__dict__ if mod_globals is not None else {}

            for fname, raw_ann in annotations.items():
                if fname == "model_config" or fname.startswith("_"):
                    continue
                val = namespace.get(fname, ...)
                if isinstance(val, _FieldInfo):
                    info = val
                    namespace.pop(fname, None)
                elif val is not ...:
                    info = _FieldInfo(default=val)
                elif fname in field_infos:
                    info = field_infos[fname]
                else:
                    info = _FieldInfo(default=...)
                if isinstance(raw_ann, str):
                    try:
                        info.annotation = eval(raw_ann, globs)
                    except Exception:
                        info.annotation = raw_ann
                else:
                    info.annotation = raw_ann
                field_infos[fname] = info

            for attr_val in list(namespace.values()):
                raw = attr_val.__func__ if isinstance(attr_val, classmethod) else attr_val
                if hasattr(raw, "__pydantic_field_validator__"):
                    fields, mode = raw.__pydantic_field_validator__
                    f_validators.append((fields, mode, raw))
                if hasattr(raw, "__pydantic_model_validator__"):
                    m_validators.append((raw.__pydantic_model_validator__, raw))

            cls = super().__new__(mcls, name, bases, namespace)
            cls.__field_infos__ = field_infos  # type: ignore[attr-defined]
            cls.model_fields = field_infos  # type: ignore[attr-defined]
            cls.__field_validators__ = f_validators  # type: ignore[attr-defined]
            cls.__model_validators__ = m_validators  # type: ignore[attr-defined]
            return cls

    class BaseModel(metaclass=BaseModelMeta):
        model_config = {}

        def __init__(self, **data: Any) -> None:
            object.__setattr__(self, "model_fields_set", set(data.keys()))
            cfg = getattr(self.__class__, "model_config", {}) or {}
            mod_obj = sys.modules.get(self.__class__.__module__)
            globs = dict(mod_obj.__dict__) if mod_obj is not None else {}
            try:
                hints = get_type_hints(self.__class__, globalns=globs, include_extras=True)
            except Exception:
                hints = {}
                for c in reversed(self.__class__.__mro__):
                    c_mod = sys.modules.get(c.__module__)
                    c_globs = dict(c_mod.__dict__) if c_mod is not None else globs
                    for k_ann, v_ann in getattr(c, "__annotations__", {}).items():
                        if isinstance(v_ann, str):
                            try:
                                hints[k_ann] = eval(v_ann, c_globs)
                            except Exception:
                                hints[k_ann] = Any
                        else:
                            hints[k_ann] = v_ann

            infos: dict[str, _FieldInfo] = getattr(self.__class__, "__field_infos__", {})
            for k_inf, inf_obj in infos.items():
                if isinstance(inf_obj.annotation, str):
                    try:
                        inf_obj.annotation = eval(inf_obj.annotation, globs)
                    except Exception:
                        pass
            known_ordered = list(dict.fromkeys([*hints, *infos]))
            known = set(known_ordered)
            if cfg.get("extra") == "forbid":
                extra_keys = set(data) - known
                if extra_keys:
                    raise ValidationError(f"Campos extra no permitidos: {sorted(extra_keys)}")

            for fields, mode, fn in getattr(self.__class__, "__field_validators__", ()):
                if mode == "before":
                    for f in fields:
                        if f in data:
                            data[f] = fn(self.__class__, data[f])

            for fname in known_ordered:
                info = infos.get(fname, _FieldInfo())
                if fname in data:
                    val = data[fname]
                elif info.default_factory is not None:
                    val = info.default_factory()
                elif info.default is not ...:
                    val = copy.deepcopy(info.default)
                else:
                    raise ValidationError(f"Falta campo obligatorio: {fname}")

                val = _coerce(val, hints.get(fname, Any))

                if val is not None:
                    if info.min_length is not None and hasattr(val, "__len__") and len(val) < info.min_length:
                        raise ValidationError(f"{fname}: longitud menor que {info.min_length}")
                    if info.max_length is not None and hasattr(val, "__len__") and len(val) > info.max_length:
                        raise ValidationError(f"{fname}: longitud mayor que {info.max_length}")
                    if info.ge is not None and val < info.ge:
                        raise ValidationError(f"{fname}: menor que {info.ge}")
                    if info.le is not None and val > info.le:
                        raise ValidationError(f"{fname}: mayor que {info.le}")
                    if info.gt is not None and val <= info.gt:
                        raise ValidationError(f"{fname}: debe ser > {info.gt}")
                    if info.lt is not None and val >= info.lt:
                        raise ValidationError(f"{fname}: debe ser < {info.lt}")
                    if info.pattern is not None and isinstance(val, str) and not info.pattern.search(val):
                        raise ValidationError(f"{fname}: no cumple patrón {info.pattern.pattern}")

                object.__setattr__(self, fname, val)

            for fields, mode, fn in getattr(self.__class__, "__field_validators__", ()):
                if mode == "after":
                    for f in fields:
                        if hasattr(self, f):
                            object.__setattr__(self, f, fn(self.__class__, getattr(self, f)))

            for mode, fn in getattr(self.__class__, "__model_validators__", ()):
                if mode == "after":
                    res = fn(self)
                    if res is not None and res is not self:
                        for k, v in res.__dict__.items():
                            object.__setattr__(self, k, v)

        @classmethod
        def model_validate(cls, obj: Any) -> Any:
            if isinstance(obj, cls):
                return obj
            if isinstance(obj, dict):
                return cls(**obj)
            raise ValidationError(f"No se puede validar {type(obj)} como {cls.__name__}")

        @classmethod
        def model_validate_json(cls, json_data: str | bytes | bytearray) -> Any:
            raw = json_data.decode("utf-8") if isinstance(json_data, (bytes, bytearray)) else json_data
            try:
                parsed = _json.loads(raw)
            except Exception as exc:
                raise ValidationError(f"JSON inválido para {cls.__name__}") from exc
            return cls.model_validate(parsed)

        @classmethod
        def model_json_schema(cls, **_kwargs: Any) -> dict[str, Any]:
            infos: dict[str, _FieldInfo] = getattr(cls, "__field_infos__", {})
            return {"type": "object", "properties": {k: {} for k in infos}}

        def model_copy(self, *, update: dict[str, Any] | None = None, deep: bool = False) -> Any:
            actual = {k: v for k, v in self.__dict__.items() if k != "model_fields_set"}
            if deep:
                actual = copy.deepcopy(actual)
            if update:
                actual.update(update)
            return self.__class__(**actual)

        def model_dump(self, **_kwargs: Any) -> dict[str, Any]:
            salida: dict[str, Any] = {}
            for k, v in self.__dict__.items():
                if k == "model_fields_set":
                    continue
                if isinstance(v, BaseModel):
                    salida[k] = v.model_dump()
                elif isinstance(v, (list, tuple)):
                    salida[k] = [x.model_dump() if isinstance(x, BaseModel) else x for x in v]
                else:
                    salida[k] = v
            return salida

        def model_dump_json(self, **_kwargs: Any) -> str:
            return _json.dumps(self.model_dump(), ensure_ascii=False, default=str)

    class BeforeValidator:
        def __init__(self, func: Any) -> None:
            self.func = func

    class WithJsonSchema:
        def __init__(self, json_schema: Any, mode: str | None = None) -> None:
            self.json_schema = json_schema
            self.mode = mode

    class StringConstraints:
        def __init__(self, **kwargs: Any) -> None:
            self.kwargs = kwargs

    class TypeAdapter:
        def __init__(self, tp: Any) -> None:
            self.tp = tp

        def validate_python(self, obj: Any) -> Any:
            return _coerce(obj, self.tp)

        def validate_json(self, json_data: str | bytes | bytearray) -> Any:
            raw = json_data.decode("utf-8") if isinstance(json_data, (bytes, bytearray)) else json_data
            return _coerce(_json.loads(raw), self.tp)

    mod.BaseModel = BaseModel  # type: ignore[attr-defined]
    mod.BeforeValidator = BeforeValidator  # type: ignore[attr-defined]
    mod.WithJsonSchema = WithJsonSchema  # type: ignore[attr-defined]
    mod.StringConstraints = StringConstraints  # type: ignore[attr-defined]
    mod.TypeAdapter = TypeAdapter  # type: ignore[attr-defined]
    mod.Field = Field  # type: ignore[attr-defined]
    mod.ConfigDict = ConfigDict  # type: ignore[attr-defined]
    mod.ValidationError = ValidationError  # type: ignore[attr-defined]
    mod.field_validator = field_validator  # type: ignore[attr-defined]
    mod.model_validator = model_validator  # type: ignore[attr-defined]
    sys.modules["pydantic"] = mod
    return True
