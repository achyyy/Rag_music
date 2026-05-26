"""
Graph State Definition for the Music Intelligence Agent.

This TypedDict defines the complete state that flows through every node
in the LangGraph. Each node reads from and writes to this shared state.

State Fields:
    messages           -- Full conversation history (LangChain message objects)
    user_intent        -- Classified intent: "generate_playlist" | "ask_tutor" | "general_chat"
    mood_prompt        -- Extracted mood/vibe description for playlist generation
    playlist           -- Generated playlist from the DJ node (list of song dicts)
    current_song_context -- Currently playing song's theory context (key, BPM, mode, title, artist)
    tutor_suggestions  -- Theory Tutor output: scale suggestions, explanations, practice tips
    error              -- Error message if any node fails (for graceful handling)
"""

from typing import TypedDict, Literal
from langchain_core.messages import BaseMessage


class SongContext(TypedDict, total=False):
    """Context about the currently playing song for the Theory Tutor."""
    title: str
    artist: str
    key: str          # e.g. "G"
    mode: str         # e.g. "major", "minor", "mixolydian"
    bpm: float | None
    chord_progression: list[str]  # e.g. ["G", "C", "D", "Em"]


class TutorOutput(TypedDict, total=False):
    """Structured output from the Theory Tutor node."""
    suggested_scale: str       # e.g. "G Major Pentatonic"
    explanation: str           # Why this scale works over the current chords
    practice_tips: str         # How to apply it on guitar
    related_modes: list[str]   # Other modes that work (e.g. ["G Mixolydian", "E Minor Pentatonic"])


class AgentState(TypedDict, total=False):
    """
    The shared state dictionary for the LangGraph Music Agent.

    Every node in the graph receives this full state and returns
    a partial dict of the fields it wants to update.
    """
    # -- Conversation --
    messages: list[BaseMessage]

    # -- Intent Classification --
    user_intent: Literal["generate_playlist", "ask_tutor", "general_chat"]

    # -- DJ Node (Playlist Generation) --
    mood_prompt: str               # Extracted mood/vibe from user message
    playlist: list[dict]           # Output from get_harmonically_smooth_playlist()

    # -- Tutor Node (Theory Analysis) --
    current_song_context: SongContext
    tutor_suggestions: TutorOutput

    # -- Error Handling --
    error: str
