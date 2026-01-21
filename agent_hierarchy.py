"""
Three-body hierarchy agent system with separated memory and logging.
"""

import base64
import json
import os
import sys
import time
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

from windows_primitives import (
    CONFIG, TIMING, FEATURES, VK_MAP, Coordinate,
    init_dpi, get_screen_size, capture_png,
    move_mouse, click, double_click, right_click, drag, scroll_action,
    type_text, press_key
)

from tool_definitions import (
    ToolCall, ClickArgs, DragArgs, TypeTextArgs, PressKeyArgs, ScrollArgs,
    ReportCompletionArgs, SpawnExecutorArgs, UpdatePhaseToolsArgs,
    TACTICIAN_TOOLS, EXECUTOR_TOOLS, TOOL_REGISTRY
)

from memory import AgentMemory, MemoryConfig, ActionRecord
from context_builder import ContextBuilder, normalize_phase
from logging_interface import AgentLogger

TACTICIAN_INTERVAL = 5

STRATEGIST_PROMPT = """You are a General for Windows desktop automation.

INPUT: User mission + initial screenshot.

OUTPUT (6 sections):

1. MISSION RESTATEMENT
   [Concise operational rewrite]

2. PHASE 1: RECONNAISSANCE
   [Required observations before action]

3. INTERMEDIATE PHASE OPTIONS (4-7 options)
   [Execution paths based on recon]

4. FINAL PHASE: VERIFICATION
   [Success confirmation criteria]

5. OPERATIONAL RISKS
   [Context-specific hazards]

6. FIELD COMMANDER DIRECTIVES
   [High-level guidance for Tactician, 150 words max]

Output exactly 6 sections. No conversational filler."""

TACTICIAN_PROMPT_TEMPLATE = """You are a Field Commander managing mission:

{mission}

STRATEGIC DOCTRINE:
{doctrine}

ROLE:
- Assess phase via screenshot
- Transition phases based on visual evidence
- Spawn phase-specific Executor configs
- Monitor execution progress

TOOLS:
1. spawn_executor_prompt - Create Executor system prompt
2. update_phase_tools - Define tool subset

DECISION FRAMEWORK:
- RECONNAISSANCE: Minimal tools, no report_completion
- EXECUTION: Full relevant toolset, no report_completion
- VERIFICATION: All tools including report_completion

CRITICAL:
- Only spawn when phase actually changes
- Always output both tools together when spawning
"""

EXECUTOR_BASE_POLICY = """You are an Operative executing Windows automation.

RULES:
- ONE tool call per turn
- Do NOT repeat same tool+position more than 2 times
- If loop warning appears, change approach immediately
- Preferred app launch: press_key(windows) -> type_text -> press_key(enter)
- Justification: 50+ words (what you see, why this action, expected outcome)

COORDINATES:
- [x,y] in 0-1000 scale
- (0,0) top-left, (1000,1000) bottom-right
"""

EXECUTOR_FALLBACK_PROMPT = """Execute ONE action per turn based on phase goals.

COORDINATES: [x,y] 0-1000 scale.
JUSTIFICATION: 50+ words per action.

CRITICAL:
- Single action only
- Only interact with visible UI
- Do not repeat same click more than 2 times
"""

DEFAULT_TOOLS_BY_PHASE = {
    "RECONNAISSANCE": ["click_element", "double_click_element", "press_key", "type_text", "scroll_down", "scroll_up"],
    "EXECUTION": ["click_element", "double_click_element", "right_click_element", "drag_element", "press_key", "type_text", "scroll_down", "scroll_up"],
    "VERIFICATION": ["click_element", "double_click_element", "right_click_element", "drag_element", "press_key", "type_text", "scroll_down", "scroll_up", "report_completion"],
}

MIN_TOOLS_FOR_PHASE = {
    "RECONNAISSANCE": ["click_element", "double_click_element", "press_key", "type_text"],
    "EXECUTION": ["click_element", "double_click_element", "press_key", "type_text", "drag_element"],
    "VERIFICATION": ["click_element", "double_click_element", "press_key", "type_text", "drag_element", "report_completion"],
}

def apply_tool_floor(phase: str, tool_names: List[str]) -> List[str]:
    phase = normalize_phase(phase)
    floor = MIN_TOOLS_FOR_PHASE.get(phase, MIN_TOOLS_FOR_PHASE["EXECUTION"])
    return sorted(set(tool_names) | set(floor))

def ensure_tools_for_phase(phase: str, tool_names: Optional[List[str]]) -> List[str]:
    phase = normalize_phase(phase)
    if tool_names is None or len(tool_names) == 0:
        return DEFAULT_TOOLS_BY_PHASE.get(phase, DEFAULT_TOOLS_BY_PHASE["EXECUTION"])
    return tool_names

@dataclass
class AgentState:
    task: str
    screenshot: bytes
    screen_dims: Tuple[int, int]
    turn: int = 0
    
    memory: AgentMemory = field(default_factory=lambda: AgentMemory(MemoryConfig()))
    context_builder: ContextBuilder = field(init=False)
    logger: AgentLogger = field(default_factory=lambda: AgentLogger(verbose=True))
    
    strategist_doctrine: str = ""
    tactician_prompt: str = ""
    current_executor_prompt: Optional[str] = None
    current_phase: str = "INIT"
    current_tool_names: List[str] = field(default_factory=list)
    
    def __post_init__(self):
        self.context_builder = ContextBuilder(self.memory)
    
    def increment_turn(self):
        self.turn += 1
    
    def update_screenshot(self, png: bytes):
        self.screenshot = png
    
    def add_action(
        self,
        tool: str,
        args: Any,
        justification: str,
        result: str,
        screenshot_path: str
    ):
        record = ActionRecord(self.turn, tool, args, justification, result, screenshot_path)
        self.memory.add_action(record)
    
    def apply_executor_updates(
        self,
        prompt: Optional[str] = None,
        phase: Optional[str] = None,
        tool_names: Optional[List[str]] = None
    ):
        if prompt is not None:
            self.current_executor_prompt = prompt
        if phase is not None:
            self.current_phase = normalize_phase(phase)
        if tool_names is not None:
            self.current_tool_names = apply_tool_floor(self.current_phase, tool_names)
    
    def get_executor_tools(self) -> List[Dict]:
        if not self.current_tool_names:
            return []
        return [TOOL_REGISTRY[name] for name in self.current_tool_names if name in TOOL_REGISTRY]
    
    def get_history_context(self) -> str:
        return self.context_builder.build_history_context(
            self.task,
            self.strategist_doctrine,
            self.current_phase,
            self.turn
        )

def save_screenshot(png: bytes, turn: int) -> str:
    os.makedirs(CONFIG.DUMP_DIR, exist_ok=True)
    path = os.path.join(CONFIG.DUMP_DIR, f"{CONFIG.DUMP_PREFIX}{turn:04d}.png")
    with open(path, "wb") as f:
        f.write(png)
    return path

def post_json(payload: Dict[str, Any]) -> Dict[str, Any]:
    data = json.dumps(payload, ensure_ascii=True).encode("utf-8")
    req = urllib.request.Request(CONFIG.LMSTUDIO_ENDPOINT, data=data, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=CONFIG.LMSTUDIO_TIMEOUT) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        raise RuntimeError(f"API call failed: {e}")

def loop_recovery_action(state: AgentState, reason: str) -> None:
    if not FEATURES.ENABLE_LOOP_RECOVERY:
        return
    
    if not state.memory.should_recover(state.turn, FEATURES.LOOP_RECOVERY_COOLDOWN_TURNS):
        return
    
    sw, sh = get_screen_size()
    
    try:
        press_key("esc")
        time.sleep(0.15)
        
        cx, cy = sw // 2, sh // 2
        move_mouse(cx, cy)
        time.sleep(0.05)
        move_mouse(min(cx + 12, sw - 1), cy)
        time.sleep(0.05)
        move_mouse(cx, min(cy + 12, sh - 1))
        time.sleep(0.05)
        move_mouse(cx, cy)
        time.sleep(0.10)
        
        if FEATURES.LOOP_RECOVERY_CLICK_START:
            move_mouse(20, max(sh - 20, 0))
            time.sleep(0.05)
            click()
            time.sleep(0.15)
        
        press_key("ctrl+esc")
        time.sleep(TIMING.UI_RENDER)
        
        state.memory.mark_recovery(state.turn, reason)
        state.logger.log_recovery(reason)
    except Exception as e:
        state.logger.log_error(f"Loop recovery failed: {e}")

def execute_click_action(args: ClickArgs, sw: int, sh: int, action_func: Callable[[], None], action_name: str) -> str:
    if not args.label:
        return "Error: label required"
    
    px, py = args.position.to_pixels(sw, sh)
    move_mouse(px, py)
    time.sleep(TIMING.CURSOR_SETTLE)
    action_func()
    time.sleep(TIMING.UI_RENDER)
    return f"{action_name}: {args.label}"

def execute_drag_action(args: DragArgs, sw: int, sh: int) -> str:
    if not args.label:
        return "Error: label required"
    
    sx, sy = args.start.to_pixels(sw, sh)
    ex, ey = args.end.to_pixels(sw, sh)
    drag(sx, sy, ex, ey)
    time.sleep(TIMING.UI_RENDER)
    return f"Dragged {args.label}"

def execute_type_text_action(args: TypeTextArgs) -> str:
    if not args.text:
        return "Error: text required"
    type_text(args.text)
    time.sleep(TIMING.UI_RENDER)
    return f"Typed: {args.text[:50]}"

def execute_press_key_action(args: PressKeyArgs) -> str:
    key = args.key.strip().lower()
    if not key:
        return "Error: key required"
    
    parts = [p.strip() for p in key.split("+")]
    for part in parts:
        if part not in VK_MAP:
            return f"Error: Unknown key '{part}'"
    
    press_key(key)
    time.sleep(TIMING.UI_RENDER)
    return f"Pressed: {key}"

def execute_scroll_action(args: ScrollArgs, sw: int, sh: int, direction: int) -> str:
    move_mouse(sw // 2, sh // 2)
    time.sleep(TIMING.CURSOR_SETTLE)
    scroll_action(direction)
    time.sleep(TIMING.UI_RENDER)
    return "Scrolled down" if direction < 0 else "Scrolled up"

def execute_tool_action(tool_call: ToolCall, sw: int, sh: int) -> str:
    args = tool_call.arguments
    
    if tool_call.name == "click_element":
        return execute_click_action(args, sw, sh, click, "Clicked")
    elif tool_call.name == "double_click_element":
        return execute_click_action(args, sw, sh, double_click, "Double-clicked")
    elif tool_call.name == "right_click_element":
        return execute_click_action(args, sw, sh, right_click, "Right-clicked")
    elif tool_call.name == "drag_element":
        return execute_drag_action(args, sw, sh)
    elif tool_call.name == "type_text":
        return execute_type_text_action(args)
    elif tool_call.name == "press_key":
        return execute_press_key_action(args)
    elif tool_call.name == "scroll_down":
        return execute_scroll_action(args, sw, sh, -1)
    elif tool_call.name == "scroll_up":
        return execute_scroll_action(args, sw, sh, 1)
    else:
        return f"Error: unknown tool '{tool_call.name}'"

def invoke_strategist(task: str, screenshot: bytes) -> str:
    b64 = base64.b64encode(screenshot).decode("ascii")
    
    try:
        resp = post_json({
            "model": CONFIG.LMSTUDIO_MODEL,
            "messages": [
                {"role": "system", "content": STRATEGIST_PROMPT},
                {"role": "user", "content": [
                    {"type": "text", "text": f"Mission: {task}"},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}}
                ]}
            ],
            "temperature": 0.3,
            "max_tokens": 1200
        })
        
        return resp["choices"][0]["message"].get("content", "").strip()
    except Exception as e:
        return f"Strategist invocation failed: {e}"

def invoke_tactician(state: AgentState) -> Tuple[Optional[str], Optional[str], Optional[List[str]]]:
    b64 = base64.b64encode(state.screenshot).decode("ascii")
    history_text = state.get_history_context()
    
    prompt = f"""{history_text}

CURRENT SCREENSHOT: [below]

ASSESSMENT REQUIRED:
1. Phase status (complete/in-progress/blocked)
2. If phase transition: use spawn_executor_prompt + update_phase_tools
3. If continuing: brief text status

REMEMBER: Include report_completion in tools ONLY during verification phase."""
    
    try:
        resp = post_json({
            "model": CONFIG.LMSTUDIO_MODEL,
            "messages": [
                {"role": "system", "content": state.tactician_prompt},
                {"role": "user", "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}}
                ]}
            ],
            "tools": TACTICIAN_TOOLS,
            "tool_choice": "auto",
            "temperature": 0.4,
            "max_tokens": 800
        })
        
        msg = resp["choices"][0]["message"]
        tool_calls = msg.get("tool_calls")
        
        if not tool_calls:
            state.logger.log_tactician_status(msg.get('content', 'No updates')[:150])
            return (None, None, None)
        
        executor_prompt = None
        phase_name = None
        tool_names = None
        saw_spawn = False
        saw_tools = False
        
        for tc_dict in tool_calls:
            try:
                tc = ToolCall.from_api_response(tc_dict)
            except (ValueError, KeyError, json.JSONDecodeError) as e:
                state.logger.log_error(f"Tool call parse error: {e}")
                continue
            
            if tc.name == "spawn_executor_prompt":
                spawn_args: SpawnExecutorArgs = tc.arguments
                executor_prompt = spawn_args.prompt
                phase_name = spawn_args.phase
                saw_spawn = True
                state.logger.log_executor_prompt_spawn(phase_name, spawn_args.rationale)
            
            elif tc.name == "update_phase_tools":
                tools_args: UpdatePhaseToolsArgs = tc.arguments
                tool_names = tools_args.tool_names
                saw_tools = True
                state.logger.log_tools_update(tool_names, tools_args.rationale)
        
        if saw_spawn and not saw_tools:
            healed_phase = normalize_phase(phase_name or state.current_phase)
            tool_names = ensure_tools_for_phase(healed_phase, None)
            state.logger.log_auto_heal(healed_phase, tool_names)
        
        return (executor_prompt, phase_name, tool_names)
    
    except Exception as e:
        state.logger.log_error(f"Tactician call failed: {e}")
        return (None, None, None)

def invoke_executor(state: AgentState) -> Optional[ToolCall]:
    if not state.current_executor_prompt:
        state.logger.log_warning("No executor prompt available - waiting for tactician")
        return None
    
    executor_tools = state.get_executor_tools()
    if not executor_tools:
        state.logger.log_warning("No tools available - using fallback")
        executor_tools = EXECUTOR_TOOLS
    
    b64 = base64.b64encode(state.screenshot).decode("ascii")
    history_text = state.get_history_context()
    
    prompt = f"""{history_text}

CURRENT SCREENSHOT: [below]

EXECUTE: ONE action based on phase goals.
Output single tool call with detailed justification (50+ words)."""
    
    is_looping = state.memory.detect_loop()
    temperature = CONFIG.LMSTUDIO_TEMPERATURE * 1.5 if is_looping else CONFIG.LMSTUDIO_TEMPERATURE
    
    try:
        resp = post_json({
            "model": CONFIG.LMSTUDIO_MODEL,
            "messages": [
                {"role": "system", "content": EXECUTOR_BASE_POLICY + "\n\n" + state.current_executor_prompt},
                {"role": "user", "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}}
                ]}
            ],
            "tools": executor_tools,
            "tool_choice": "auto",
            "temperature": temperature,
            "max_tokens": CONFIG.LMSTUDIO_MAX_TOKENS
        })
        
        msg = resp["choices"][0]["message"]
        tool_calls = msg.get("tool_calls")
        
        if not tool_calls:
            state.logger.log_warning(f"Executor returned no tool calls: {msg.get('content', '')[:100]}")
            return None
        
        try:
            return ToolCall.from_api_response(tool_calls[0])
        except (ValueError, KeyError, json.JSONDecodeError) as e:
            state.logger.log_error(f"Tool call parse error: {e}")
            return None
    
    except Exception as e:
        state.logger.log_error(f"Executor call failed: {e}")
        return None

def run_agent(state: AgentState) -> str:
    for iteration in range(CONFIG.MAX_STEPS):
        state.increment_turn()
        
        loop_detected = state.memory.detect_loop()
        if loop_detected:
            loop_recovery_action(state, reason="terminal_loop_detected")
        
        cap_w, cap_h = (CONFIG.LOOP_IMAGE_W, CONFIG.LOOP_IMAGE_H) if loop_detected else (CONFIG.AGENT_IMAGE_W, CONFIG.AGENT_IMAGE_H)
        png, sw, sh = capture_png(cap_w, cap_h)
        screenshot_path = save_screenshot(png, state.turn)
        state.update_screenshot(png)
        
        state.logger.log_turn_start(state.turn, state.current_phase)
        
        if loop_detected and state.memory.last_recovery_turn == state.turn:
            state.add_action(
                tool="system_loop_recovery",
                args={"reason": state.memory.last_recovery_reason, "capture": f"{cap_w}x{cap_h}"},
                justification="Automated recovery: ESC + mouse jiggle + Start/Win to break loop",
                result="Recovery executed",
                screenshot_path=screenshot_path
            )
        
        if state.turn == 1 or state.turn % TACTICIAN_INTERVAL == 0 or loop_detected:
            state.logger.log_tactician_status("Field Commander oversight...")
            
            executor_prompt, phase_name, tool_names = invoke_tactician(state)
            
            if executor_prompt is not None:
                state.apply_executor_updates(prompt=executor_prompt)
            if phase_name is not None:
                state.apply_executor_updates(phase=phase_name)
            if tool_names is not None:
                state.apply_executor_updates(tool_names=tool_names)
            
            if state.current_executor_prompt and not state.current_tool_names:
                state.apply_executor_updates(
                    tool_names=ensure_tools_for_phase(state.current_phase, None)
                )
            
            if state.turn == 1 and not state.current_executor_prompt:
                state.logger.log_warning("Tactician produced no executor prompt - using fallback config")
                state.apply_executor_updates(
                    prompt=EXECUTOR_FALLBACK_PROMPT,
                    phase="RECONNAISSANCE",
                    tool_names=ensure_tools_for_phase("RECONNAISSANCE", None),
                )
            
            time.sleep(TIMING.TURN_DELAY)
        
        if state.current_executor_prompt:
            state.logger.log_executor_action_start()
            
            tool_call = invoke_executor(state)
            
            if not tool_call:
                state.logger.log_warning("No action taken this turn")
                time.sleep(TIMING.TURN_DELAY)
                continue
            
            if tool_call.name == "report_completion":
                completion_args: ReportCompletionArgs = tool_call.arguments
                if len(completion_args.evidence.strip()) < 100:
                    state.logger.log_warning("Insufficient completion evidence")
                    time.sleep(TIMING.TURN_DELAY)
                    continue
                
                state.logger.log_completion(completion_args.evidence, state.turn)
                return f"Completed in {state.turn} turns"
            
            state.logger.log_action_details(tool_call.name, tool_call.arguments)
            
            result = execute_tool_action(tool_call, sw, sh)
            
            success = not result.startswith("Error:")
            state.logger.log_action_result(result, success)
            
            justification = ""
            if hasattr(tool_call.arguments, 'justification'):
                justification = tool_call.arguments.justification
            
            state.add_action(
                tool=tool_call.name,
                args=tool_call.arguments,
                justification=justification,
                result=result,
                screenshot_path=screenshot_path
            )
        else:
            state.logger.log_warning("Waiting for tactician initialization...")
        
        time.sleep(TIMING.TURN_DELAY)
    
    return f"Max iterations reached ({CONFIG.MAX_STEPS} turns)"

def main() -> None:
    init_dpi()
    
    logger = AgentLogger(verbose=True)
    
    logger.log_phase_header("THREE-BODY MILITARY HIERARCHY AGENT")
    print(f"Configuration:")
    print(f"  Max Steps: {CONFIG.MAX_STEPS}")
    print(f"  Tactician Interval: {TACTICIAN_INTERVAL} turns")
    print("="*70 + "\n")
    
    task = input("Mission: ").strip()
    if not task:
        sys.exit("Error: Mission required")
    
    time.sleep(TIMING.STARTUP_DELAY)
    
    png, sw, sh = capture_png(CONFIG.AGENT_IMAGE_W, CONFIG.AGENT_IMAGE_H)
    screenshot_path = save_screenshot(png, 0)
    print(f"Initial recon: {screenshot_path}\n")
    
    logger.log_phase_header("PHASE 0: STRATEGIC COMMAND")
    
    strategist_output = invoke_strategist(task, png)
    print(f"Strategic Doctrine:\n{strategist_output}\n")
    
    tactician_prompt = TACTICIAN_PROMPT_TEMPLATE.format(
        mission=task,
        doctrine=strategist_output
    )
    
    logger.log_phase_header("PHASE 1: FIELD OPERATIONS")
    
    memory_config = MemoryConfig(
        max_recent_items=10,
        max_context_items=8,
        loop_detection_window=5,
        loop_detection_threshold=FEATURES.LOOP_DETECTION_THRESHOLD,
        enable_full_archive=FEATURES.ENABLE_FULL_ARCHIVE,
        enable_loop_detection=FEATURES.ENABLE_ACTIVE_LOOP_PREVENTION
    )
    
    state = AgentState(task, png, (sw, sh), memory=AgentMemory(memory_config), logger=logger)
    state.strategist_doctrine = strategist_output
    state.tactician_prompt = tactician_prompt
    
    try:
        result = run_agent(state)
        
        archive_count = len(state.memory.archive) if state.memory.archive else None
        logger.log_debrief(result, state.turn, state.current_phase, archive_count)
        
    except KeyboardInterrupt:
        print("\n\nMission Aborted")
        print(f"Progress: {state.turn} turns in phase {state.current_phase}")
        
        archive_data = state.memory.export_archive()
        if archive_data:
            checkpoint = os.path.join(CONFIG.DUMP_DIR, f"checkpoint_T{state.turn}.json")
            with open(checkpoint, "w") as f:
                json.dump({
                    "task": state.task,
                    "turn": state.turn,
                    "phase": state.current_phase,
                    "strategist_doctrine": state.strategist_doctrine,
                    "tactician_prompt": state.tactician_prompt,
                    "current_executor_prompt": state.current_executor_prompt,
                    "full_archive": archive_data
                }, f, indent=2)
            print(f"Checkpoint saved: {checkpoint}")
        
        sys.exit(1)
    except Exception as e:
        print(f"\nFatal Error: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        raise

if __name__ == "__main__":
    main()