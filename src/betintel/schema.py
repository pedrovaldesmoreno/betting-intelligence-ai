"""Validación de JSON Schema (subconjunto usado en ``schemas/``), solo biblioteca estándar.

Soporta: type, enum, minimum, maximum, exclusiveMinimum, required, properties,
additionalProperties=false, items, minItems, maxItems, uniqueItems y $ref a ficheros
de ``schemas/``. Un test lo contrasta con la biblioteca ``jsonschema`` si está instalada.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

SCHEMAS_DIR = Path(__file__).resolve().parents[2] / "schemas"

_TYPES = {
    "object": dict, "array": list, "string": str, "boolean": bool,
    "integer": int, "number": (int, float), "null": type(None),
}


def _type_ok(value: Any, t: str) -> bool:
    if t in {"integer", "number"} and isinstance(value, bool):
        return False
    return isinstance(value, _TYPES[t])


def validate(instance: Any, schema: dict[str, Any], path: str = "$") -> list[str]:
    """Validador del subconjunto de JSON Schema usado en schemas/ (sin dependencias)."""
    if "$ref" in schema:
        ref = json.loads((SCHEMAS_DIR / schema["$ref"]).read_text(encoding="utf-8"))
        return validate(instance, ref, path)
    errs: list[str] = []
    t = schema.get("type")
    if t is not None:
        types = t if isinstance(t, list) else [t]
        if not any(_type_ok(instance, x) for x in types):
            return [f"{path}: tipo {type(instance).__name__}, se esperaba {types}"]
    if "enum" in schema and instance not in schema["enum"]:
        errs.append(f"{path}: {instance!r} no está en {schema['enum']}")
    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            errs.append(f"{path}: {instance} < {schema['minimum']}")
        if "maximum" in schema and instance > schema["maximum"]:
            errs.append(f"{path}: {instance} > {schema['maximum']}")
        if "exclusiveMinimum" in schema and instance <= schema["exclusiveMinimum"]:
            errs.append(f"{path}: {instance} <= {schema['exclusiveMinimum']}")
    if isinstance(instance, dict):
        for req in schema.get("required", []):
            if req not in instance:
                errs.append(f"{path}: falta '{req}'")
        props = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            for k in instance:
                if k not in props:
                    errs.append(f"{path}: propiedad no permitida '{k}'")
        for k, v in instance.items():
            if k in props:
                errs.extend(validate(v, props[k], f"{path}.{k}"))
    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errs.append(f"{path}: menos de {schema['minItems']} elementos")
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            errs.append(f"{path}: más de {schema['maxItems']} elementos")
        if schema.get("uniqueItems") and len({json.dumps(x, sort_keys=True) for x in instance}) != len(instance):
            errs.append(f"{path}: elementos duplicados")
        if "items" in schema:
            for i, v in enumerate(instance):
                errs.extend(validate(v, schema["items"], f"{path}[{i}]"))
    return errs


def load_schema(name: str) -> dict[str, Any]:
    return json.loads((SCHEMAS_DIR / f"{name}.schema.json").read_text(encoding="utf-8"))
