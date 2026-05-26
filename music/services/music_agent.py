"""
Music Intelligence Agent -- LangGraph Orchestration.

Three-node agent graph:
    1. Intent Router  -- Classifies user message as playlist/tutor/chat
    2. DJ Node        -- Calls hybrid search for harmonically smooth playlists
    3. Tutor Node     -- LLM-powered guitar theory instructor

Graph structure:
    [START] --> [Intent Router] --playlist--> [DJ Node]     --> [END]
                                --tutor----> [Tutor Node]   --> [END]
                                --chat-----> [Chat Node]    --> [END]

Usage:
    from music.services.music_agent import invoke_agent

    result = invoke_agent("I want a sad blues playlist")
    result = invoke_agent(
        "What scale should I play over this?",
        song_context={"title": "Gravity", "artist": "John Mayer",
                       "key": "G", "mode": "major"}
    )
"""

import logging
import json

from langgraph.graph import StateGraph, END
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage

from music.services.graph_state import AgentState
from music.services.llm_setup import get_llm, get_fast_llm

logger = logging.getLogger(__name__)


# ================================================================
# Node 1: Intent Router
# ================================================================

ROUTER_SYSTEM_PROMPT = """You are an intent classifier for a Music Intelligence Engine.

Classify the user's message into EXACTLY ONE of these categories:
- "generate_playlist" -- User wants a playlist, song recommendations, or describes a mood/vibe for music.
- "ask_tutor" -- User asks about music theory, scales, chords, modes, what to play over a song, guitar technique, or music learning.
- "general_chat" -- General conversation, greetings, or anything that doesn't fit the above.

Respond with ONLY a JSON object. No other text:
{"intent": "generate_playlist" | "ask_tutor" | "general_chat", "mood_prompt": "<extracted mood if playlist intent, else empty>"}

Examples:
User: "Give me something chill and bluesy"
{"intent": "generate_playlist", "mood_prompt": "chill and bluesy"}

User: "What scale works over a G dominant 7th chord?"
{"intent": "ask_tutor", "mood_prompt": ""}

User: "Hey, how are you?"
{"intent": "general_chat", "mood_prompt": ""}

User: "I want melancholic jazz for a rainy night"
{"intent": "generate_playlist", "mood_prompt": "melancholic jazz rainy night"}

User: "Explain the mixolydian mode"
{"intent": "ask_tutor", "mood_prompt": ""}"""


def intent_router(state: AgentState) -> dict:
    """
    Classify user intent using the fast LLM (Llama 3 8B).

    Reads the latest user message, classifies it, and updates
    the state with user_intent and mood_prompt.
    """
    messages = state.get("messages", [])
    if not messages:
        return {"user_intent": "general_chat", "mood_prompt": ""}

    # Get the last user message
    last_message = messages[-1]
    user_text = last_message.content if hasattr(last_message, 'content') else str(last_message)

    logger.info(f'[Router] Classifying: "{user_text[:80]}..."')

    fast_llm = get_fast_llm()

    try:
        response = fast_llm.invoke([
            SystemMessage(content=ROUTER_SYSTEM_PROMPT),
            HumanMessage(content=user_text),
        ])

        # Parse the JSON response
        raw = response.content.strip()

        # Handle cases where LLM wraps in markdown code blocks
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
            raw = raw.strip()

        parsed = json.loads(raw)
        intent = parsed.get("intent", "general_chat")
        mood_prompt = parsed.get("mood_prompt", "")

        # Validate intent value
        if intent not in ("generate_playlist", "ask_tutor", "general_chat"):
            intent = "general_chat"

        logger.info(f'[Router] Intent: {intent}, Mood: "{mood_prompt}"')

        return {
            "user_intent": intent,
            "mood_prompt": mood_prompt or user_text,  # Fallback to full message
        }

    except (json.JSONDecodeError, Exception) as e:
        logger.warning(f'[Router] Failed to parse intent: {e}. Defaulting to general_chat.')
        return {
            "user_intent": "general_chat",
            "mood_prompt": user_text,
        }


# ================================================================
# Node 2: DJ Node (Playlist Generation)
# ================================================================

DJ_FORMAT_PROMPT = """You are a music curator AI. Given a playlist of songs, write a brief, 
enthusiastic 2-3 sentence introduction for this playlist. Mention the mood and 
what makes these tracks flow well together. Keep it conversational and warm.

Playlist:
{playlist_text}

Mood requested: "{mood_prompt}"
"""


def dj_node(state: AgentState) -> dict:
    """
    Generate a harmonically smooth playlist using the hybrid search pipeline.

    Calls get_harmonically_smooth_playlist() from Phase 2, then uses the LLM
    to generate a natural language playlist description.
    """
    mood_prompt = state.get("mood_prompt", "")
    messages = state.get("messages", [])

    if not mood_prompt:
        return {
            "playlist": [],
            "messages": messages + [
                AIMessage(content="I'd love to create a playlist for you! Could you describe the mood or vibe you're looking for?")
            ],
        }

    logger.info(f'[DJ] Generating playlist for: "{mood_prompt}"')

    try:
        # Import here to avoid circular imports at module level
        from music.utils.hybrid_search import get_harmonically_smooth_playlist

        playlist = get_harmonically_smooth_playlist(mood_prompt, limit=15)

        if not playlist:
            return {
                "playlist": [],
                "messages": messages + [
                    AIMessage(content="I couldn't find any tracks matching that mood. Try something like 'chill blues' or 'upbeat jazz'.")
                ],
            }

        # Format playlist for display and LLM context
        playlist_lines = []
        for song in playlist:
            key_info = f" [{song['key']} {song['mode']}]" if song['key'] else ""
            playlist_lines.append(
                f"  {song['harmonic_position']}. {song['artist']} - {song['title']}{key_info}"
            )
        playlist_text = "\n".join(playlist_lines)

        # Generate a natural language introduction
        llm = get_llm()
        intro_response = llm.invoke([
            SystemMessage(content=DJ_FORMAT_PROMPT.format(
                playlist_text=playlist_text,
                mood_prompt=mood_prompt,
            )),
        ])

        # Compose the full response
        full_response = (
            f"{intro_response.content.strip()}\n\n"
            f"{playlist_text}\n\n"
            f"({len(playlist)} tracks, harmonically ordered via Circle of Fifths)"
        )

        # Set current_song_context to the first song for Tutor follow-ups
        first_song = playlist[0]
        song_context = {
            "title": first_song.get("title", ""),
            "artist": first_song.get("artist", ""),
            "key": first_song.get("key", ""),
            "mode": first_song.get("mode", ""),
            "bpm": None,
            "chord_progression": [],
        }

        logger.info(f'[DJ] Playlist generated: {len(playlist)} tracks')

        return {
            "playlist": playlist,
            "current_song_context": song_context,
            "messages": messages + [AIMessage(content=full_response)],
        }

    except Exception as e:
        logger.error(f'[DJ] Playlist generation failed: {e}')
        return {
            "playlist": [],
            "messages": messages + [
                AIMessage(content=f"Sorry, I hit a snag generating your playlist. Error: {str(e)}")
            ],
            "error": str(e),
        }


# ================================================================
# Node 3: Tutor Node (Music Theory Instructor)
# ================================================================

TUTOR_SYSTEM_PROMPT = """You are a world-class guitar instructor and music theory expert.
Your student is currently listening to a song and wants to learn what to play over it.

Current Song Context:
- Title: {title}
- Artist: {artist}
- Key: {key} {mode}
{bpm_line}
{chords_line}

Your job:
1. Suggest a specific scale or mode to play (e.g. "G Mixolydian", "A Minor Pentatonic")
2. Explain WHY this scale works over the current key and explicitly reference the specific chords in the Chord Progression (2-3 sentences)
3. Give a brief, practical guitar tip for applying it over these specific chords
4. Mention 1-2 related scales/modes the student could also explore

Format your response clearly with these sections:
**Suggested Scale:** [scale name]
**Why It Works:** [explanation]
**Guitar Tip:** [practical advice]
**Also Try:** [related scales]

Keep it concise, encouraging, and educational. Use music theory terms but explain them simply."""


TUTOR_GENERAL_PROMPT = """You are a world-class guitar instructor and music theory expert.
Answer the student's music theory question clearly and concisely.
Use music theory terms but explain them in simple, approachable language.
If relevant, relate your answer to guitar playing and provide practical examples.
Keep your response focused and under 200 words."""


def tutor_node(state: AgentState) -> dict:
    """
    Music Theory Tutor -- analyzes current song context and provides
    scale/mode suggestions, or answers general theory questions.

    If current_song_context is available, generates context-aware suggestions.
    Otherwise, answers the theory question generally.
    """
    messages = state.get("messages", [])
    song_ctx = state.get("current_song_context", {})
    last_message = messages[-1] if messages else None
    user_text = last_message.content if last_message and hasattr(last_message, 'content') else ""

    logger.info(f'[Tutor] Processing theory question with context: {bool(song_ctx)}')

    llm = get_llm()

    try:
        if song_ctx and song_ctx.get("key"):
            # Context-aware tutor response
            bpm_line = f"- BPM: {int(song_ctx['bpm'])}" if song_ctx.get("bpm") else ""
            chords_line = (
                f"- Chord Progression: {' -> '.join(song_ctx['chord_progression'])}"
                if song_ctx.get("chord_progression")
                else ""
            )

            system_prompt = TUTOR_SYSTEM_PROMPT.format(
                title=song_ctx.get("title", "Unknown"),
                artist=song_ctx.get("artist", "Unknown"),
                key=song_ctx.get("key", "?"),
                mode=song_ctx.get("mode", ""),
                bpm_line=bpm_line,
                chords_line=chords_line,
            )

            response = llm.invoke([
                SystemMessage(content=system_prompt),
                HumanMessage(content=user_text or "What scale should I play over this song?"),
            ])

            # Build structured tutor output
            tutor_output = {
                "suggested_scale": _extract_section(response.content, "Suggested Scale"),
                "explanation": _extract_section(response.content, "Why It Works"),
                "practice_tips": _extract_section(response.content, "Guitar Tip"),
                "related_modes": _extract_list(response.content, "Also Try"),
            }

        else:
            # General theory question (no song context)
            response = llm.invoke([
                SystemMessage(content=TUTOR_GENERAL_PROMPT),
                HumanMessage(content=user_text),
            ])

            tutor_output = {
                "suggested_scale": "",
                "explanation": response.content.strip(),
                "practice_tips": "",
                "related_modes": [],
            }

        logger.info(f'[Tutor] Response generated ({len(response.content)} chars)')

        return {
            "tutor_suggestions": tutor_output,
            "messages": messages + [AIMessage(content=response.content.strip())],
        }

    except Exception as e:
        logger.error(f'[Tutor] Theory response failed: {e}')
        return {
            "messages": messages + [
                AIMessage(content=f"Sorry, I couldn't process that theory question. Error: {str(e)}")
            ],
            "error": str(e),
        }


# ================================================================
# Node 4: General Chat Node (Fallback)
# ================================================================

CHAT_SYSTEM_PROMPT = """You are a friendly AI music assistant called the Harmonic Discovery Engine.
You help users discover music, generate playlists by mood, and learn guitar/music theory.

If the user greets you or asks general questions, be warm and brief.
Gently guide them toward your two main features:
1. Playlist generation ("Tell me a mood and I'll create a harmonically smooth playlist!")
2. Theory Tutor ("Ask me about scales, modes, or what to play over any song!")

Keep responses under 100 words."""


def chat_node(state: AgentState) -> dict:
    """Handle general chat / greetings / off-topic messages."""
    messages = state.get("messages", [])
    last_message = messages[-1] if messages else None
    user_text = last_message.content if last_message and hasattr(last_message, 'content') else ""

    llm = get_fast_llm()  # Use fast model for simple chat

    try:
        response = llm.invoke([
            SystemMessage(content=CHAT_SYSTEM_PROMPT),
            HumanMessage(content=user_text),
        ])

        return {
            "messages": messages + [AIMessage(content=response.content.strip())],
        }

    except Exception as e:
        return {
            "messages": messages + [
                AIMessage(content="Hey there! I'm the Harmonic Discovery Engine. "
                          "Tell me a mood for a playlist, or ask me a music theory question!")
            ],
            "error": str(e),
        }


# ================================================================
# Conditional Edge: Route based on intent
# ================================================================

def route_by_intent(state: AgentState) -> str:
    """
    Conditional edge function.
    Routes to the appropriate node based on classified intent.
    """
    intent = state.get("user_intent", "general_chat")

    if intent == "generate_playlist":
        return "dj_node"
    elif intent == "ask_tutor":
        return "tutor_node"
    else:
        return "chat_node"


# ================================================================
# Helper: Extract sections from structured LLM response
# ================================================================

def _extract_section(text, section_name):
    """Extract content after a **Section Name:** marker."""
    marker = f"**{section_name}:**"
    if marker in text:
        after = text.split(marker, 1)[1]
        # Take until the next ** marker or end
        next_marker = after.find("\n**")
        if next_marker != -1:
            return after[:next_marker].strip()
        return after.strip()
    return ""


def _extract_list(text, section_name):
    """Extract a comma-separated list from a section."""
    content = _extract_section(text, section_name)
    if content:
        return [item.strip() for item in content.split(",") if item.strip()]
    return []


# ================================================================
# Graph Compilation
# ================================================================

def build_music_agent() -> StateGraph:
    """
    Compile the Music Intelligence Agent as a LangGraph StateGraph.

    Graph topology:
        START --> intent_router --> (conditional)
            "generate_playlist" --> dj_node   --> END
            "ask_tutor"         --> tutor_node --> END
            "general_chat"      --> chat_node  --> END
    """
    graph = StateGraph(AgentState)

    # Register nodes
    graph.add_node("intent_router", intent_router)
    graph.add_node("dj_node", dj_node)
    graph.add_node("tutor_node", tutor_node)
    graph.add_node("chat_node", chat_node)

    # Entry point
    graph.set_entry_point("intent_router")

    # Conditional routing from intent_router
    graph.add_conditional_edges(
        "intent_router",
        route_by_intent,
        {
            "dj_node": "dj_node",
            "tutor_node": "tutor_node",
            "chat_node": "chat_node",
        }
    )

    # All terminal nodes go to END
    graph.add_edge("dj_node", END)
    graph.add_edge("tutor_node", END)
    graph.add_edge("chat_node", END)

    return graph


# ================================================================
# Compiled app (singleton)
# ================================================================

_compiled_agent = None


def get_agent():
    """Get the compiled LangGraph agent (lazy singleton)."""
    global _compiled_agent
    if _compiled_agent is None:
        graph = build_music_agent()
        _compiled_agent = graph.compile()
        logger.info('[Agent] Music Intelligence Agent compiled successfully')
    return _compiled_agent


# ================================================================
# Convenience function for invoking the agent
# ================================================================

def invoke_agent(user_message: str, song_context: dict | None = None) -> dict:
    """
    High-level function to invoke the Music Intelligence Agent.

    Args:
        user_message:  The user's natural language input.
        song_context:  Optional dict with current song info for the Tutor.
                       Keys: title, artist, key, mode, bpm, chord_progression

    Returns:
        dict with keys:
            - response:    The AI's text response (str)
            - intent:      Classified intent (str)
            - playlist:    Playlist data if generated (list | None)
            - tutor_data:  Tutor suggestions if applicable (dict | None)
    """
    agent = get_agent()

    # Build initial state
    initial_state = {
        "messages": [HumanMessage(content=user_message)],
    }

    if song_context:
        initial_state["current_song_context"] = song_context

    # Run the graph
    result = agent.invoke(initial_state)

    # Extract the AI's response (last AI message)
    ai_messages = [m for m in result.get("messages", []) if isinstance(m, AIMessage)]
    response_text = ai_messages[-1].content if ai_messages else "No response generated."

    return {
        "response": response_text,
        "intent": result.get("user_intent", "unknown"),
        "playlist": result.get("playlist"),
        "tutor_data": result.get("tutor_suggestions"),
    }
