"""
Memory subsystem for agent state tracking and context management.
Separates memory operations from business logic.
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple, Union

from tool_definitions import (
    ClickArgs, DragArgs, TypeTextArgs, PressKeyArgs, ScrollArgs, ReportCompletionArgs
)

@dataclass
class ActionRecord:
    turn: int
    tool: str
    args: Union[ClickArgs, DragArgs, TypeTextArgs, PressKeyArgs, ScrollArgs, ReportCompletionArgs, Dict[str, Any]]
    justification: str
    result: str
    screenshot: str
    
    def get_target_label(self) -> str:
        if isinstance(self.args, (ClickArgs, DragArgs)):
            return self.args.label[:30]
        elif isinstance(self.args, TypeTextArgs):
            return self.args.text[:30]
        elif isinstance(self.args, PressKeyArgs):
            return self.args.key[:30]
        elif isinstance(self.args, dict):
            return self.args.get('label', self.args.get('text', self.args.get('key', '')))[:30]
        return ""
    
    def get_position_signature(self) -> Optional[Tuple[float, float]]:
        if isinstance(self.args, ClickArgs):
            return self.args.position.signature()
        elif isinstance(self.args, dict) and "position" in self.args:
            pos = self.args["position"]
            if isinstance(pos, list) and len(pos) == 2:
                return (round(float(pos[0]), 1), round(float(pos[1]), 1))
        return None
    
    def get_action_signature(self) -> Tuple[str, Optional[Tuple[float, float]], str]:
        """Unique signature for loop detection."""
        return (self.tool, self.get_position_signature(), self.get_target_label())

@dataclass
class MemoryConfig:
    max_recent_items: int = 10
    max_context_items: int = 8
    loop_detection_window: int = 5
    loop_detection_threshold: int = 3
    enable_full_archive: bool = True
    enable_loop_detection: bool = True

class AgentMemory:
    """
    Centralized memory management for agent actions and state.
    Handles history pruning, loop detection, and context generation.
    """
    
    def __init__(self, config: MemoryConfig):
        self.config = config
        self.recent: List[ActionRecord] = []
        self.archive: List[ActionRecord] = [] if config.enable_full_archive else None
        self.last_recovery_turn: int = -10000
        self.last_recovery_reason: str = ""
    
    def add_action(self, record: ActionRecord) -> None:
        """Add action to memory with automatic pruning."""
        self.recent.append(record)
        
        if self.archive is not None:
            self.archive.append(record)
        
        if len(self.recent) > self.config.max_recent_items:
            self.recent = self.recent[-self.config.max_recent_items:]
    
    def get_recent_actions(self, count: Optional[int] = None) -> List[ActionRecord]:
        """Get last N actions from recent memory."""
        if count is None:
            count = self.config.max_context_items
        return self.recent[-count:]
    
    def detect_loop(self) -> bool:
        """Detect action repetition loops."""
        if not self.config.enable_loop_detection:
            return False
        
        if len(self.recent) < self.config.loop_detection_threshold:
            return False
        
        window = self.recent[-self.config.loop_detection_window:]
        
        if len(window) < self.config.loop_detection_threshold:
            return False
        
        last = window[-1]
        last_sig = last.get_action_signature()
        
        matches = sum(1 for action in window if action.get_action_signature() == last_sig)
        
        return matches >= self.config.loop_detection_threshold
    
    def get_loop_details(self) -> Optional[Dict[str, Any]]:
        """Get details about detected loop."""
        if not self.detect_loop():
            return None
        
        window = self.recent[-self.config.loop_detection_window:]
        last = window[-1]
        last_sig = last.get_action_signature()
        
        matches = sum(1 for action in window if action.get_action_signature() == last_sig)
        
        return {
            "tool": last.tool,
            "label": last.get_target_label(),
            "position": last.get_position_signature(),
            "repetitions": matches
        }
    
    def get_action_summary(self, record: ActionRecord) -> str:
        """Generate compact action summary for context."""
        target = record.get_target_label()
        outcome = record.result[:60]
        return f"T{record.turn}: {record.tool}({target}) -> {outcome}"
    
    def get_context_history(self) -> List[str]:
        """Get formatted action history for model context."""
        recent = self.get_recent_actions()
        return [self.get_action_summary(action) for action in recent]
    
    def mark_recovery(self, turn: int, reason: str) -> None:
        """Record loop recovery event."""
        self.last_recovery_turn = turn
        self.last_recovery_reason = reason
    
    def should_recover(self, current_turn: int, cooldown_turns: int) -> bool:
        """Check if recovery action should be executed."""
        return (current_turn - self.last_recovery_turn) > cooldown_turns
    
    def export_archive(self) -> Optional[List[Dict[str, Any]]]:
        """Export full archive for checkpointing."""
        if self.archive is None:
            return None
        
        return [{
            "turn": a.turn,
            "tool": a.tool,
            "result": a.result,
            "justification": a.justification
        } for a in self.archive]
    
    def get_statistics(self) -> Dict[str, Any]:
        """Get memory statistics."""
        return {
            "recent_count": len(self.recent),
            "archive_count": len(self.archive) if self.archive else 0,
            "last_recovery_turn": self.last_recovery_turn,
            "loop_detected": self.detect_loop()
        }