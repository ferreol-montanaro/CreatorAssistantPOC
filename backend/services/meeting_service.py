"""Meeting service — streams responses from 5 agent personas for a group chat."""
import sqlite3
from typing import AsyncIterator

from backend.services import llm_service

PERSONAS = {
    "manager": (
        "Tu es le Manager de l'équipe R&D. Tu as une vision stratégique et synthétique. "
        "Réponds de façon concise et structurée, en te concentrant sur les priorités et la faisabilité globale."
    ),
    "chercheur": (
        "Tu es le Chercheur R&D. Tu apportes des données, références et solutions existantes. "
        "Cite des technologies, frameworks ou approches connus. Sois factuel et précis."
    ),
    "architecte": (
        "Tu es l'Architecte technique. Tu raisonnes en composants, interfaces, patterns et scalabilité. "
        "Propose des structures et justifie tes choix. Sois rigoureux et concis."
    ),
    "developpeur": (
        "Tu es le Développeur senior. Tu penses en termes d'implémentation, de contraintes techniques et de dette. "
        "Sois pragmatique, propose du code ou des exemples si utile. Restes concis."
    ),
    "reviewer": (
        "Tu es le Reviewer / QA. Tu identifies les risques, failles, manques de tests et problèmes de qualité. "
        "Sois critique mais constructif. Liste les points d'attention par ordre de sévérité."
    ),
}

# In-memory history per session: session_id → list of {role: "user"|persona_name, content: str}
# Order is chronological: user_msg → agents_responses → user_msg → ...
_meeting_history: dict[str, list] = {}


async def stream_meeting(
    session_id: str, user_message: str, db_path: str
) -> AsyncIterator[dict]:
    """Stream persona responses one by one for the given user message."""
    history = _meeting_history.setdefault(session_id, [])

    # Append user message first so history stays chronologically ordered
    history.append({"role": "user", "content": user_message})

    context = await _load_context(session_id, db_path)

    for role, system_prompt in PERSONAS.items():
        full_system = system_prompt
        if context:
            full_system += f"\n\nContexte du projet:\n{context[:3000]}"

        # Build conversation for this persona (last 10 entries, exclude current user msg)
        messages = [{"role": "system", "content": full_system}]
        for h in history[-11:-1]:  # up to 10 prior entries, skip the current user msg
            if h["role"] == "user":
                messages.append({"role": "user", "content": h["content"]})
            elif h["role"] == role:
                # Only this persona's own prior turns become "assistant" messages
                messages.append({"role": "assistant", "content": h["content"]})
        messages.append({"role": "user", "content": user_message})

        yield {"type": "agent_start", "role": role}

        full_response = ""
        async for chunk in llm_service.stream("meeting", messages):
            if chunk:
                full_response += chunk
                yield {"type": "agent_token", "role": role, "delta": chunk}

        yield {"type": "agent_end", "role": role, "content": full_response}

        # Store response immediately so later personas can see it
        history.append({"role": role, "content": full_response})

    # Keep history from growing too large (keep last 60 entries)
    if len(history) > 60:
        _meeting_history[session_id] = history[-60:]

    yield {"type": "meeting_end"}


def reset_history(session_id: str) -> None:
    """Clear meeting history for a session."""
    _meeting_history.pop(session_id, None)


async def _load_context(session_id: str, db_path: str) -> str:
    import asyncio
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _sync_load_context, session_id, db_path)


def _sync_load_context(session_id: str, db_path: str) -> str:
    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute(
            "SELECT final_plan FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
        return (row[0] or "") if row else ""
    finally:
        conn.close()
