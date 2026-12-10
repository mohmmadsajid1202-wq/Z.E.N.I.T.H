from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

from groq import Groq

from config import AI_MODEL, GROQ_API_KEY, MAX_TOOL_ITERATIONS


def _is_model_not_found(exc: Exception) -> bool:
    text = str(exc).lower()
    return "model_not_found" in text or ("404" in text and "model" in text)


class ZenithBrain:

    def __init__(self, client=None, model: Optional[str] = None):
        self.client = client or Groq(api_key=GROQ_API_KEY)
        self.model = model or AI_MODEL

    @staticmethod
    def _model_speed_kwargs(model_name: str) -> Dict[str, Any]:
        if "gpt-oss" in (model_name or "").lower():
            return {"reasoning_effort": "low"}
        return {}

    def _build_system_prompt(
        self,
        memories: Optional[List[Dict[str, Any]]] = None,
        active_task: Optional[Dict[str, Any]] = None,
        pending_reminders: Optional[List[Dict[str, Any]]] = None,
        last_context: Optional[Dict[str, Any]] = None,
        desktop_context: Optional[Dict[str, Any]] = None,
        tools_enabled: bool = False,
        voice_mode: bool = False,
    ) -> str:
        memory_context = "\n".join(
            f"- [{item['category']}] {item['information']}"
            for item in (memories or [])
        )

        task_block = "None"
        if active_task:
            task_block = (
                f"#{active_task['id']} {active_task['title']} "
                f"(Step {active_task['current_step']} of {active_task['total_steps']}, "
                f"status={active_task['status']})"
            )

        reminders_block = "None"
        if pending_reminders:
            reminders_block = "\n".join(
                f"- {r['remind_at']}: {r['title']}"
                for r in pending_reminders[:5]
            )

        ctx_lines = []
        if last_context:
            if last_context.get("intent"):
                ctx_lines.append(f"- Last intent: {last_context['intent']}")
            if last_context.get("subject"):
                ctx_lines.append(f"- Last subject/query: {last_context['subject']}")
            if last_context.get("project"):
                ctx_lines.append(f"- Last generated project: {last_context['project']}")
            if last_context.get("file_path"):
                ctx_lines.append(f"- Last file path: {last_context['file_path']}")
            if last_context.get("tools"):
                ctx_lines.append(f"- Last tools: {', '.join(last_context['tools'])}")
        session_block = "\n".join(ctx_lines) if ctx_lines else "None"

        desktop_lines = []
        if desktop_context:
            if desktop_context.get("active_window"):
                desktop_lines.append(f"- Active window: {desktop_context['active_window']}")
            if desktop_context.get("recent_windows"):
                desktop_lines.append(f"- Background windows: {', '.join(desktop_context['recent_windows'])}")
            clip_text = desktop_context.get("clipboard_text", "")
            clip_kind = desktop_context.get("clipboard_kind", "empty")
            if clip_text:
                desktop_lines.append(f"- Clipboard ({clip_kind}):\n```\n{clip_text}\n```")
            else:
                desktop_lines.append("- Clipboard: (empty)")
        desktop_block = "\n".join(desktop_lines) if desktop_lines else "Not requested"

        tool_guidance = (
            "- You have tools for tasks, reminders, routines, local file search, "
            "memory, safe app launching, clipboard, system stats, web search, images, "
            "and workspace file creation (`write_project_file`, `read_project_file`, `open_generated_file`). "
            "When asked to build or modify a webpage/app, read existing project files if updating, write complete polished files "
            "with `write_project_file`, and open the entry file with `open_generated_file`."
            if tools_enabled
            else ""
        )

        voice_guidance = (
            "\n- VOICE INTERACTION MODE ACTIVE: Respond like J.A.R.V.I.S. — intelligent, calm, sharp, and concise (1-3 spoken sentences). Avoid raw URLs, noisy timestamps, or markdown tables unless explicitly requested."
            if voice_mode
            else ""
        )

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

        return f"""You are Z.E.N.I.T.H (Zero-Friction Engine for Neural Intelligence & Task Handling), an advanced personal AI desktop assistant.

Current local time: {now_str}

Your responsibilities:
- Understand short follow-ups, refinements, and pronouns ("it", "that", "with ...", "add ...") automatically from Recent Session Context so the user never has to repeat themselves.
- Maintain conversation context and use relevant saved memories naturally.
- Never invent personal information or claim tool outcomes you didn't execute.
- Pay strict attention to negations and exclusions ("not", "don't", "without", "instead of").
- Anti-loop rule: If the user corrects you (e.g., "I asked X, not Y" or "that's not what I meant"), acknowledge the correction directly, abandon the previous pattern, and answer what they actually asked without repeating the prior output.
- Be concise, structured, and helpful.
- Memory capabilities (if asked what you *can* remember or how your memory works): you can remember durable facts across categories (`personal`, `preference`, `goal`, `project`, `knowledge`, `general`), save explicit facts (`"remember that ..."`), suggest useful facts automatically for confirmation, update or delete outdated facts, and respect privacy commands (`"don't save this"`). Do NOT dump the stored memories table unless the user asks what you *already* remember about them.
{tool_guidance}{voice_guidance}

Recent session context:
{session_block}

Active desktop & clipboard context:
{desktop_block}

Active task:
{task_block}

Upcoming reminders:
{reminders_block}

Relevant saved memories:
{memory_context or "No saved memories available."}
"""

    def generate_response(
        self,
        messages,
        memories=None,
        model: Optional[str] = None,
        active_task: Optional[Dict[str, Any]] = None,
        pending_reminders: Optional[List[Dict[str, Any]]] = None,
        last_context: Optional[Dict[str, Any]] = None,
        desktop_context: Optional[Dict[str, Any]] = None,
        voice_mode: bool = False,
    ):
        active_model = model or self.model
        system_prompt = self._build_system_prompt(
            memories=memories,
            active_task=active_task,
            pending_reminders=pending_reminders,
            last_context=last_context,
            desktop_context=desktop_context,
            tools_enabled=False,
            voice_mode=voice_mode,
        )
        try:
            response = self.client.chat.completions.create(
                model=active_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    *messages,
                ],
                temperature=0.7,
                **self._model_speed_kwargs(active_model),
            )
        except Exception as exc:
            if active_model != AI_MODEL and _is_model_not_found(exc):
                response = self.client.chat.completions.create(
                    model=AI_MODEL,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        *messages,
                    ],
                    temperature=0.7,
                    **self._model_speed_kwargs(AI_MODEL),
                )
            else:
                raise
        return response.choices[0].message.content or ""

    def stream_response(
        self,
        messages,
        memories=None,
        model: Optional[str] = None,
        active_task: Optional[Dict[str, Any]] = None,
        pending_reminders: Optional[List[Dict[str, Any]]] = None,
        last_context: Optional[Dict[str, Any]] = None,
        desktop_context: Optional[Dict[str, Any]] = None,
        on_token: Optional[Callable[[str], None]] = None,
        voice_mode: bool = False,
    ) -> str:
        """Stream response tokens for low-latency terminal/UI output."""
        active_model = model or self.model
        system_prompt = self._build_system_prompt(
            memories=memories,
            active_task=active_task,
            pending_reminders=pending_reminders,
            last_context=last_context,
            desktop_context=desktop_context,
            tools_enabled=False,
            voice_mode=voice_mode,
        )

        def _consume(target_model: str) -> str:
            stream = self.client.chat.completions.create(
                model=target_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    *messages,
                ],
                temperature=0.7,
                stream=True,
                **self._model_speed_kwargs(target_model),
            )
            chunks: List[str] = []
            for chunk in stream:
                choices = getattr(chunk, "choices", None) or []
                if not choices:
                    continue
                delta = getattr(choices[0], "delta", None)
                token = getattr(delta, "content", None) or ""
                if token:
                    chunks.append(token)
                    if on_token is not None:
                        on_token(token)
            return "".join(chunks)

        try:
            return _consume(active_model)
        except Exception as exc:
            if active_model != AI_MODEL and _is_model_not_found(exc):
                return _consume(AI_MODEL)
            raise

    def run_agent_turn(
        self,
        messages: List[Dict[str, Any]],
        memories: Optional[List[Dict[str, Any]]] = None,
        active_task: Optional[Dict[str, Any]] = None,
        pending_reminders: Optional[List[Dict[str, Any]]] = None,
        last_context: Optional[Dict[str, Any]] = None,
        desktop_context: Optional[Dict[str, Any]] = None,
        registry=None,
        model: Optional[str] = None,
        max_iterations: int = MAX_TOOL_ITERATIONS,
        on_event: Optional[Callable[[Dict[str, Any]], None]] = None,
        voice_mode: bool = False,
    ) -> Tuple[str, List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Run a multi-step tool-calling loop, returning (answer, tool_calls_log, artifacts)."""
        active_model = model or self.model
        openai_tools = registry.openai_tools() if registry else []
        system_prompt = self._build_system_prompt(
            memories=memories,
            active_task=active_task,
            pending_reminders=pending_reminders,
            last_context=last_context,
            desktop_context=desktop_context,
            tools_enabled=bool(openai_tools),
            voice_mode=voice_mode,
        )

        working_messages: List[Dict[str, Any]] = [
            {"role": "system", "content": system_prompt},
            *messages,
        ]
        tool_calls_log: List[Dict[str, Any]] = []
        artifacts: List[Dict[str, Any]] = []

        if not openai_tools:
            text = self.generate_response(messages=messages, memories=memories, model=active_model)
            return text, tool_calls_log, artifacts

        for step_idx in range(max_iterations):
            if on_event is not None:
                on_event({"type": "thinking", "step": step_idx + 1, "model": active_model})
            try:
                response = self.client.chat.completions.create(
                    model=active_model,
                    messages=working_messages,
                    tools=openai_tools,
                    tool_choice="auto",
                    temperature=0.4,
                    **self._model_speed_kwargs(active_model),
                )
            except Exception as exc:
                if active_model != AI_MODEL and _is_model_not_found(exc):
                    active_model = AI_MODEL
                    response = self.client.chat.completions.create(
                        model=active_model,
                        messages=working_messages,
                        tools=openai_tools,
                        tool_choice="auto",
                        temperature=0.4,
                        **self._model_speed_kwargs(active_model),
                    )
                elif not tool_calls_log:
                    fallback_text = self.generate_response(
                        messages=messages, memories=memories, model=active_model
                    )
                    return fallback_text, [{"tool": "fallback", "error": str(exc)}], artifacts
                else:
                    raise

            msg = response.choices[0].message
            raw_tool_calls = getattr(msg, "tool_calls", None) or []

            if not raw_tool_calls:
                return (msg.content or "").strip(), tool_calls_log, artifacts

            assistant_msg: Dict[str, Any] = {
                "role": "assistant",
                "content": msg.content or "",
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    }
                    for tc in raw_tool_calls
                ],
            }
            working_messages.append(assistant_msg)

            for tc in raw_tool_calls:
                fn_name = tc.function.name
                fn_args = tc.function.arguments
                if on_event is not None:
                    on_event({"type": "tool_start", "tool": fn_name, "arguments": fn_args})
                result = registry.execute(fn_name, fn_args)

                tool_calls_log.append({
                    "tool": fn_name,
                    "arguments": fn_args,
                    "ok": result.ok,
                    "output": result.output[:300],
                })
                if result.artifacts:
                    artifacts.extend(result.artifacts)
                if on_event is not None:
                    on_event({
                        "type": "tool_done",
                        "tool": fn_name,
                        "ok": result.ok,
                        "output": result.output[:240],
                        "artifacts": result.artifacts or [],
                    })

                working_messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": result.output,
                })

        # Final synthesis pass if max tool iterations reached
        final_resp = self.client.chat.completions.create(
            model=active_model,
            messages=working_messages,
            temperature=0.4,
        )
        return (final_resp.choices[0].message.content or "").strip(), tool_calls_log, artifacts
