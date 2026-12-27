"""Writes the TypeScript types the pages use, from the classes in state.py.

    uv run python -m local_app.web.types
"""
from pydantic.json_schema import models_json_schema

from ..paths import ROOT
from .state import (Action, ChatState, Forget, Heard, ImagesChosen, ItemsChosen, Question, SavedDetails, Speak, State,
                    TopicsChosen)

FILE = ROOT / "packages/ui/src/api-types.ts"
SIMPLE = {"string": "string", "integer": "number", "number": "number", "boolean": "boolean", "null": "null"}


def _type(schema: dict) -> str:
    if "$ref" in schema:
        return schema["$ref"].rsplit("/", 1)[1]
    if "const" in schema:
        return f'"{schema["const"]}"'
    if "enum" in schema:
        return " | ".join(f'"{value}"' for value in schema["enum"])
    if options := schema.get("oneOf") or schema.get("anyOf"):
        return " | ".join(map(_type, options))
    if schema["type"] == "array":
        return f"Array<{_type(schema['items'])}>"
    if schema["type"] == "object":
        return f"Record<string, {_type(schema['additionalProperties'])}>"
    return SIMPLE[schema["type"]]


def typescript() -> str:
    _, schema = models_json_schema([(model, "serialization") for model in
                                    (State, Action, ImagesChosen, TopicsChosen, ItemsChosen, ChatState, Question,
                                     SavedDetails, Forget, Heard, Speak)])
    parts = ["// Made from apps/local/src/local_app/web/state.py. Don't edit it here.\n"
             "// To make it again: uv run python -m local_app.web.types\n"]
    for name, model in schema["$defs"].items():
        fields = "".join(f"  {field}: {_type(kind)};\n" for field, kind in model["properties"].items())
        parts.append(f"export interface {name} {{\n{fields}}}\n")
    return "\n".join(parts)


if __name__ == "__main__":
    FILE.write_text(typescript())
    print(f"Wrote {FILE.relative_to(ROOT)}")
