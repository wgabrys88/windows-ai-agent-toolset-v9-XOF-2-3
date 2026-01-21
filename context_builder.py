"""
Context generation for model prompts.
Separates memory state from prompt formatting.
"""

from typing import Optional
from memory import AgentMemory

def normalize_phase(phase: Optional[str]) -> str:
    p = (phase or "").strip().upper()
    if p.startswith("EXECUTION"):
        return "EXECUTION"
    if p.startswith("RECON"):
        return "RECONNAISSANCE"
    if p.startswith("VERIFY") or p.startswith("VERIFICATION"):
        return "VERIFICATION"
    return p or "EXECUTION"

class ContextBuilder:
    """
    Builds model context strings from agent state and memory.
    Handles stagnation detection and loop warnings.
    """
    
    def __init__(self, memory: AgentMemory):
        self.memory = memory
    
    def build_history_context(
        self,
        task: str,
        doctrine: str,
        current_phase: str,
        current_turn: int
    ) -> str:
        """Generate full context string for model input."""
        lines = [f"MISSION: {task}\n"]
        
        if doctrine:
            doctrine_excerpt = doctrine[:400] + "..." if len(doctrine) > 400 else doctrine
            lines.append(f"DOCTRINE:\n{doctrine_excerpt}\n")
        
        lines.append(f"CURRENT PHASE: {current_phase}\n")
        lines.append(f"TURN: {current_turn}\n")
        
        stagnation_warning = self._get_stagnation_warning(current_phase, current_turn)
        if stagnation_warning:
            lines.append(stagnation_warning)
        
        history_summary = self.memory.get_context_history()
        if history_summary:
            lines.append("RECENT ACTIONS:")
            for action_line in history_summary:
                lines.append(f"  {action_line}")
        
        loop_details = self.memory.get_loop_details()
        if loop_details:
            pos_str = str(loop_details["position"]) if loop_details["position"] else "N/A"
            lines.append(
                f"\nLOOP DETECTED: {loop_details['tool']} on '{loop_details['label']}' @ {pos_str} "
                f"repeated {loop_details['repetitions']}x - CHANGE APPROACH IMMEDIATELY\n"
            )
        
        return "\n".join(lines)
    
    def _get_stagnation_warning(self, phase: str, turn: int) -> Optional[str]:
        """Generate phase-specific stagnation warnings."""
        normalized = normalize_phase(phase)
        
        if normalized == "RECONNAISSANCE" and turn >= 15:
            return (
                "\nSTAGNATION DETECTED: RECONNAISSANCE phase >15 turns.\n"
                "ENFORCEMENT: Force transition to EXECUTION immediately.\n"
                "Launch target application, dismiss blocking dialogs, spawn execution tools.\n"
            )
        elif normalized == "EXECUTION" and turn >= 25:
            return (
                "\nSTAGNATION DETECTED: EXECUTION phase >25 turns.\n"
                "ENFORCEMENT: Force phase transition now.\n"
                "Treat current progress as sufficient, resolve blocking UI, transition to next phase.\n"
            )
        elif normalized == "VERIFICATION" and turn >= 15:
            return (
                "\nSTAGNATION DETECTED: VERIFICATION phase >15 turns.\n"
                "ENFORCEMENT: Finalize mission now.\n"
                "If success visible, use report_completion immediately.\n"
            )
        
        return None