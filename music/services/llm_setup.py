"""
LLM Setup -- ChatGroq initialization for the Music Intelligence Agent.

Uses Groq's free API with Meta's Llama 3 models.
The model and API key are loaded from Django settings (which reads from .env).

Supported models (free tier):
    - llama-3.1-8b-instant     (fast, good for routing/classification)
    - llama-3.3-70b-versatile  (high quality, best for theory explanations)

Usage:
    from music.services.llm_setup import get_llm, get_fast_llm
    llm = get_llm()               # Primary model (70b)
    fast_llm = get_fast_llm()     # Fast model for intent routing (8b)
"""

import logging

from langchain_groq import ChatGroq
from django.conf import settings

logger = logging.getLogger(__name__)

# ================================================================
# Lazy-loaded LLM singletons
# ================================================================

_llm = None
_fast_llm = None


def get_llm():
    """
    Get the primary LLM instance (Llama 3 70B via Groq).

    Used for: Theory Tutor explanations, playlist descriptions,
    and any task requiring high-quality reasoning.
    """
    global _llm
    if _llm is None:
        api_key = settings.GROQ_API_KEY
        if not api_key:
            raise ValueError(
                'GROQ_API_KEY not set in .env. '
                'Get a free key at: https://console.groq.com/'
            )

        model_name = settings.GROQ_MODEL_NAME
        logger.info(f'Initializing ChatGroq with model: {model_name}')

        _llm = ChatGroq(
            api_key=api_key,
            model_name=model_name,
            temperature=0.7,
            max_tokens=1024,
        )
    return _llm


def get_fast_llm():
    """
    Get the fast LLM instance (Llama 3 8B via Groq).

    Used for: Intent classification and routing decisions
    where speed matters more than depth.
    """
    global _fast_llm
    if _fast_llm is None:
        api_key = settings.GROQ_API_KEY
        if not api_key:
            raise ValueError(
                'GROQ_API_KEY not set in .env. '
                'Get a free key at: https://console.groq.com/'
            )

        logger.info('Initializing ChatGroq (fast) with model: llama-3.1-8b-instant')

        _fast_llm = ChatGroq(
            api_key=api_key,
            model_name='llama-3.1-8b-instant',
            temperature=0.0,   # Deterministic for classification
            max_tokens=256,
        )
    return _fast_llm
