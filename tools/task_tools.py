from datetime import datetime, timedelta
import re
from typing import Dict, List, Optional

from memory_system.manager import MemoryManager


_IN_REL_RE = re.compile(
    r"in\s+(\d+)\s*(sec|secs|second|seconds|min|mins|minute|minutes|hr|hrs|hour|hours|day|days)\b",
    re.IGNORECASE,
)
_TIME_RE = re.compile(r"\b(\d{1,2}):(\d{2})(?:\s*(am|pm))?\b", re.IGNORECASE)


def parse_reminder_time(when_str: str, now: Optional[datetime] = None, strict: bool = False) -> str:
    """Parse natural reminder expressions into an ISO-8601 local timestamp."""
    ref = now or datetime.now()
    text = (when_str or "").strip()
    if not text:
        if strict:
            raise ValueError("Reminder time cannot be empty.")
        return (ref + timedelta(minutes=10)).isoformat(timespec="seconds")

    # Direct ISO check
    try:
        parsed = datetime.fromisoformat(text)
        return parsed.isoformat(timespec="seconds")
    except ValueError:
        pass

    rel_match = _IN_REL_RE.search(text)
    if rel_match:
        amount = int(rel_match.group(1))
        if amount <= 0:
            raise ValueError("Reminder offset must be greater than 0.")
        unit = rel_match.group(2).lower()
        if unit.startswith("sec"):
            dt = ref + timedelta(seconds=amount)
        elif unit.startswith("min"):
            dt = ref + timedelta(minutes=amount)
        elif unit.startswith("h"):
            dt = ref + timedelta(hours=amount)
        else:
            dt = ref + timedelta(days=amount)
        return dt.isoformat(timespec="seconds")

    time_match = _TIME_RE.search(text)
    if time_match:
        hour = int(time_match.group(1))
        minute = int(time_match.group(2))
        ampm = (time_match.group(3) or "").lower()
        if ampm:
            if hour < 1 or hour > 12 or minute > 59:
                raise ValueError(f"Invalid 12-hour reminder time: '{when_str}'")
            if ampm == "pm" and hour < 12:
                hour += 12
            elif ampm == "am" and hour == 12:
                hour = 0
        else:
            if hour > 23 or minute > 59:
                raise ValueError(f"Invalid 24-hour reminder time: '{when_str}'")

        candidate = ref.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if "tomorrow" in text.lower() or candidate <= ref:
            candidate += timedelta(days=1)
        return candidate.isoformat(timespec="seconds")

    if strict:
        raise ValueError(f"Unrecognized reminder time: '{when_str}'")
    return (ref + timedelta(minutes=10)).isoformat(timespec="seconds")


def run_routine(routine: Dict, memory: MemoryManager) -> str:
    """Execute a saved routine's declarative steps and return a summary."""
    outputs: List[str] = []
    for step in routine.get("steps", []):
        action = step.get("action")
        if action == "create_task":
            title = step.get("title", routine["name"])
            steps = step.get("steps", ["Start", "Finish"])
            task_id = memory.add_task(title=title, steps=steps, priority="high")
            outputs.append(f"Created task #{task_id}: {title}")
        elif action == "create_reminder":
            title = step.get("title", routine["name"])
            when_iso = parse_reminder_time(step.get("when", "in 25 min"))
            rem_id = memory.add_reminder(title=title, remind_at_iso=when_iso)
            outputs.append(f"Scheduled reminder #{rem_id} for {when_iso}: {title}")
        elif action == "list_tasks":
            tasks = memory.get_tasks(status="active")
            outputs.append(f"Active tasks: {len(tasks)}")
        elif action == "list_reminders":
            rems = memory.get_reminders(status="pending")
            outputs.append(f"Pending reminders: {len(rems)}")
        elif action == "launch_app":
            from tools.system_actions import launch_application
            outputs.append(launch_application(step.get("app", "")))

    memory.mark_routine_run(routine["id"])
    memory.log_activity("routine", f"Ran routine: {routine['name']}", {"outputs": outputs})
    if not outputs:
        return f"Routine '{routine['name']}' executed."
    return f"Routine '{routine['name']}' activated:\n" + "\n".join(f"- {o}" for o in outputs)
