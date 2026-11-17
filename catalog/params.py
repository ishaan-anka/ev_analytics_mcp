"""Validates and resolves saved-query parameters against their declared type/range."""

from typing import Any

from catalog.models import SavedQuery

_CASTERS = {"int": int, "float": float, "str": str, "bool": bool}


def coerce_params(query: SavedQuery, provided: dict[str, Any]) -> dict[str, Any]:
    unknown = set(provided) - set(query.params)
    if unknown:
        raise ValueError(f"Unknown parameter(s): {', '.join(sorted(unknown))}")

    resolved: dict[str, Any] = {}
    for name, spec in query.params.items():
        value = provided.get(name)
        if value is None:
            if spec.default is not None:
                value = spec.default
            elif spec.required:
                raise ValueError(f"Missing required parameter '{name}'")
            else:
                resolved[name] = None
                continue

        try:
            value = _CASTERS[spec.type](value)
        except (ValueError, TypeError):
            raise ValueError(f"Parameter '{name}' must be of type {spec.type}")

        if spec.min is not None and value < spec.min:
            raise ValueError(f"Parameter '{name}' must be >= {spec.min}")
        if spec.max is not None and value > spec.max:
            raise ValueError(f"Parameter '{name}' must be <= {spec.max}")

        resolved[name] = value
    return resolved
