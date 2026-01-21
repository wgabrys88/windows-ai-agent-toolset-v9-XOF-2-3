"""
User-facing logging interface.
Separates debug/status output from memory operations.
"""

from typing import Any, Optional
from memory import ActionRecord
from tool_definitions import ClickArgs, DragArgs, TypeTextArgs, PressKeyArgs

class AgentLogger:
    """
    Centralized logging for user feedback.
    Does not affect agent memory or state.
    """
    
    def __init__(self, verbose: bool = True):
        self.verbose = verbose
    
    def log_turn_start(self, turn: int, phase: str) -> None:
        if not self.verbose:
            return
        print(f"\n{'='*70}")
        print(f"TURN {turn} | Phase: {phase}")
        print(f"{'='*70}")
    
    def log_phase_header(self, title: str) -> None:
        if not self.verbose:
            return
        print("="*70)
        print(title)
        print("="*70 + "\n")
    
    def log_tactician_status(self, message: str) -> None:
        if not self.verbose:
            return
        print(f"\n[TACTICIAN] {message}")
    
    def log_executor_prompt_spawn(self, phase: str, rationale: str) -> None:
        if not self.verbose:
            return
        print(f"\nExecutor prompt spawned for phase: {phase}")
        print(f"  Rationale: {rationale[:100]}...")
    
    def log_tools_update(self, tool_names: list, rationale: str) -> None:
        if not self.verbose:
            return
        print(f"Tools updated: {tool_names}")
        print(f"  Rationale: {rationale[:100]}...")
    
    def log_auto_heal(self, phase: str, tool_names: list) -> None:
        if not self.verbose:
            return
        print(f"Auto-healing: Tactician spawned prompt but omitted tools; filling for {phase}: {tool_names}")
    
    def log_executor_action_start(self) -> None:
        if not self.verbose:
            return
        print(f"\n[EXECUTOR] Operative action...")
    
    def log_action_details(self, tool_name: str, args: Any) -> None:
        if not self.verbose:
            return
        print(f"\nAction: {tool_name}")
        
        if isinstance(args, ClickArgs):
            print(f"Target: {args.label}")
        elif isinstance(args, DragArgs):
            print(f"Target: {args.label}")
        elif isinstance(args, TypeTextArgs):
            print(f"Target: {args.text[:30]}")
        elif isinstance(args, PressKeyArgs):
            print(f"Target: {args.key}")
    
    def log_action_result(self, result: str, success: bool) -> None:
        if not self.verbose:
            return
        prefix = "SUCCESS" if success else "ERROR"
        print(f"{prefix}: {result}")
    
    def log_completion(self, evidence: str, turn: int) -> None:
        if not self.verbose:
            return
        print(f"\n{'='*70}")
        print("MISSION COMPLETE")
        print(f"{'='*70}")
        print(f"Evidence: {evidence}")
        print(f"{'='*70}\n")
    
    def log_debrief(self, result: str, turn: int, phase: str, archive_count: Optional[int]) -> None:
        if not self.verbose:
            return
        print("\n" + "="*70)
        print("MISSION DEBRIEF")
        print("="*70)
        print(f"\nStatus: {result}")
        print(f"Total Turns: {turn}")
        print(f"Final Phase: {phase}")
        
        if archive_count is not None:
            print(f"Full Archive: {archive_count} actions")
        
        print("="*70 + "\n")
    
    def log_recovery(self, reason: str) -> None:
        if not self.verbose:
            return
        print(f"Loop recovery executed: {reason}")
    
    def log_error(self, message: str) -> None:
        print(f"ERROR: {message}")
    
    def log_warning(self, message: str) -> None:
        if not self.verbose:
            return
        print(f"WARNING: {message}")