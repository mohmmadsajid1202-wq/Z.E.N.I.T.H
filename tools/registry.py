from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Type
import json
from pydantic import BaseModel, ValidationError


@dataclass
class ToolResult:
    ok: bool
    output: str
    data: Any = None
    artifacts: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class ToolSpec:
    name: str
    description: str
    args_schema: Type[BaseModel]
    handler: Callable[[BaseModel], ToolResult]
    category: str = "general"

    def to_openai_schema(self) -> Dict[str, Any]:
        schema = self.args_schema.model_json_schema()
        schema.pop("title", None)
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": schema,
            },
        }


class ToolRegistry:
    """Central registry for validated, inspectable Z.E.N.I.T.H tools."""

    def __init__(self):
        self._tools: Dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        self._tools[spec.name] = spec

    def get(self, name: str) -> Optional[ToolSpec]:
        return self._tools.get(name)

    def list_specs(self) -> List[ToolSpec]:
        return list(self._tools.values())

    def openai_tools(self) -> List[Dict[str, Any]]:
        return [spec.to_openai_schema() for spec in self._tools.values()]

    def execute(self, name: str, raw_arguments: Any) -> ToolResult:
        spec = self._tools.get(name)
        if not spec:
            return ToolResult(ok=False, output=f"Unknown tool: {name}")

        if isinstance(raw_arguments, str):
            try:
                parsed_args = json.loads(raw_arguments) if raw_arguments.strip() else {}
            except json.JSONDecodeError as exc:
                return ToolResult(ok=False, output=f"Invalid JSON arguments for {name}: {exc}")
        elif isinstance(raw_arguments, dict):
            parsed_args = raw_arguments
        else:
            parsed_args = {}

        try:
            validated = spec.args_schema(**parsed_args)
        except ValidationError as exc:
            return ToolResult(ok=False, output=f"Validation error for {name}: {exc}")

        try:
            return spec.handler(validated)
        except Exception as exc:
            return ToolResult(ok=False, output=f"Tool '{name}' failed: {exc}")
