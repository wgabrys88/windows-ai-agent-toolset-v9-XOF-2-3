"""
Typed tool argument definitions and OpenAI function schemas.
"""

from dataclasses import dataclass
from typing import Any, Dict, List, Protocol
from windows_primitives import Coordinate

@dataclass
class ClickArgs:
    justification: str
    label: str
    position: Coordinate
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'ClickArgs':
        pos_list = data.get("position", [0, 0])
        return cls(
            justification=data.get("justification", ""),
            label=data.get("label", ""),
            position=Coordinate(float(pos_list[0]), float(pos_list[1]))
        )

@dataclass
class DragArgs:
    justification: str
    label: str
    start: Coordinate
    end: Coordinate
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'DragArgs':
        start_list = data.get("start", [0, 0])
        end_list = data.get("end", [0, 0])
        return cls(
            justification=data.get("justification", ""),
            label=data.get("label", ""),
            start=Coordinate(float(start_list[0]), float(start_list[1])),
            end=Coordinate(float(end_list[0]), float(end_list[1]))
        )

@dataclass
class TypeTextArgs:
    justification: str
    text: str
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'TypeTextArgs':
        return cls(
            justification=data.get("justification", ""),
            text=data.get("text", "")
        )

@dataclass
class PressKeyArgs:
    justification: str
    key: str
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'PressKeyArgs':
        return cls(
            justification=data.get("justification", ""),
            key=data.get("key", "")
        )

@dataclass
class ScrollArgs:
    justification: str
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'ScrollArgs':
        return cls(justification=data.get("justification", ""))

@dataclass
class ReportCompletionArgs:
    evidence: str
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'ReportCompletionArgs':
        return cls(evidence=data.get("evidence", ""))

@dataclass
class SpawnExecutorArgs:
    prompt: str
    phase: str
    rationale: str
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'SpawnExecutorArgs':
        return cls(
            prompt=data.get("prompt", ""),
            phase=data.get("phase", ""),
            rationale=data.get("rationale", "")
        )

@dataclass
class UpdatePhaseToolsArgs:
    tool_names: List[str]
    rationale: str
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'UpdatePhaseToolsArgs':
        return cls(
            tool_names=data.get("tool_names", []),
            rationale=data.get("rationale", "")
        )

class ToolArguments(Protocol):
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'ToolArguments':
        ...

@dataclass
class ToolCall:
    name: str
    arguments: ToolArguments
    raw_json: str
    
    @classmethod
    def from_api_response(cls, tool_call_dict: Dict[str, Any]) -> 'ToolCall':
        name = tool_call_dict["function"]["name"]
        raw_json = tool_call_dict["function"]["arguments"]
        
        import json
        args_dict = json.loads(raw_json)
        
        arg_class_map = {
            "click_element": ClickArgs,
            "double_click_element": ClickArgs,
            "right_click_element": ClickArgs,
            "drag_element": DragArgs,
            "type_text": TypeTextArgs,
            "press_key": PressKeyArgs,
            "scroll_down": ScrollArgs,
            "scroll_up": ScrollArgs,
            "report_completion": ReportCompletionArgs,
            "spawn_executor_prompt": SpawnExecutorArgs,
            "update_phase_tools": UpdatePhaseToolsArgs,
        }
        
        arg_class = arg_class_map.get(name)
        if not arg_class:
            raise ValueError(f"Unknown tool name: {name}")
        
        arguments = arg_class.from_dict(args_dict)
        
        return cls(name=name, arguments=arguments, raw_json=raw_json)

JUSTIFICATION_DESC = "Brief reasoning (30-50 words): what you see, why this action, expected outcome"

TACTICIAN_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "spawn_executor_prompt",
            "description": "Create/update Executor system prompt for current phase",
            "parameters": {
                "type": "object",
                "properties": {
                    "prompt": {"type": "string", "description": "Complete system prompt (200-400 words)"},
                    "phase": {"type": "string", "description": "Phase name"},
                    "rationale": {"type": "string", "description": "Why this update (50-100 words)"}
                },
                "required": ["prompt", "phase", "rationale"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "update_phase_tools",
            "description": "Define tool subset for Executor",
            "parameters": {
                "type": "object",
                "properties": {
                    "tool_names": {"type": "array", "items": {"type": "string"}},
                    "rationale": {"type": "string", "description": "Why these tools (50 words)"}
                },
                "required": ["tool_names", "rationale"]
            }
        }
    }
]

EXECUTOR_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "report_completion",
            "description": "Report task completion (verification phase only)",
            "parameters": {
                "type": "object",
                "properties": {
                    "evidence": {"type": "string", "description": "Visual proof (100 words)"}
                },
                "required": ["evidence"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "click_element",
            "description": "Click UI element",
            "parameters": {
                "type": "object",
                "properties": {
                    "justification": {"type": "string", "description": JUSTIFICATION_DESC},
                    "label": {"type": "string"},
                    "position": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2}
                },
                "required": ["justification", "label", "position"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "double_click_element",
            "description": "Double-click element",
            "parameters": {
                "type": "object",
                "properties": {
                    "justification": {"type": "string", "description": JUSTIFICATION_DESC},
                    "label": {"type": "string"},
                    "position": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2}
                },
                "required": ["justification", "label", "position"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "right_click_element",
            "description": "Right-click element",
            "parameters": {
                "type": "object",
                "properties": {
                    "justification": {"type": "string", "description": JUSTIFICATION_DESC},
                    "label": {"type": "string"},
                    "position": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2}
                },
                "required": ["justification", "label", "position"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "drag_element",
            "description": "Drag from start to end",
            "parameters": {
                "type": "object",
                "properties": {
                    "justification": {"type": "string", "description": JUSTIFICATION_DESC},
                    "label": {"type": "string"},
                    "start": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
                    "end": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2}
                },
                "required": ["justification", "label", "start", "end"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "type_text",
            "description": "Type text",
            "parameters": {
                "type": "object",
                "properties": {
                    "justification": {"type": "string", "description": JUSTIFICATION_DESC},
                    "text": {"type": "string"}
                },
                "required": ["justification", "text"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "press_key",
            "description": "Press key or combo",
            "parameters": {
                "type": "object",
                "properties": {
                    "justification": {"type": "string", "description": JUSTIFICATION_DESC},
                    "key": {"type": "string", "description": "Key name or combo"}
                },
                "required": ["justification", "key"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "scroll_down",
            "description": "Scroll downward",
            "parameters": {
                "type": "object",
                "properties": {
                    "justification": {"type": "string", "description": JUSTIFICATION_DESC}
                },
                "required": ["justification"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "scroll_up",
            "description": "Scroll upward",
            "parameters": {
                "type": "object",
                "properties": {
                    "justification": {"type": "string", "description": JUSTIFICATION_DESC}
                },
                "required": ["justification"]
            }
        }
    }
]

TOOL_REGISTRY = {tool["function"]["name"]: tool for tool in EXECUTOR_TOOLS}