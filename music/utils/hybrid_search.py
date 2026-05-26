"""
Hybrid Search — ChromaDB semantic mood search → Neo4j harmonic ordering.

Main function:
    get_harmonically_smooth_playlist(user_mood_prompt, limit=10)

Pipeline:
    1. Embed user's mood prompt via sentence-transformers
    2. Query ChromaDB for top-N mood-compatible song IDs
    3. Pass those IDs to Neo4j to fetch harmonic key data
    4. Greedy-order the candidates so consecutive songs are
       connected by HARMONIC_TO (Circle of Fifths adjacency)
    5. Return the final ordered playlist
"""

import logging
import json
import random
import requests

import chromadb
from sentence_transformers import SentenceTransformer
from neo4j import GraphDatabase

from django.conf import settings
from langchain_core.messages import SystemMessage, HumanMessage
from music.services.llm_setup import get_fast_llm

logger = logging.getLogger(__name__)

# ═══════════════════════════════════════════════════════════
# Module-level singletons (lazy-loaded)
# ═══════════════════════════════════════════════════════════

_chroma_client = None
_chroma_collection = None
_embedding_model = None
_neo4j_driver = None


def _get_chroma_collection():
    """Get or create the ChromaDB collection (lazy singleton)."""
    global _chroma_client, _chroma_collection
    if _chroma_collection is None:
        _chroma_client = chromadb.PersistentClient(
            path=settings.CHROMA_PERSIST_DIR
        )
        _chroma_collection = _chroma_client.get_collection(
            name=settings.CHROMA_COLLECTION_NAME
        )
    return _chroma_collection


def _get_embedding_model():
    """Get the sentence-transformers model (lazy singleton)."""
    global _embedding_model
    if _embedding_model is None:
        _embedding_model = SentenceTransformer(settings.CHROMA_EMBEDDING_MODEL)
    return _embedding_model


def _get_neo4j_driver():
    """Get the Neo4j driver (lazy singleton)."""
    global _neo4j_driver
    if _neo4j_driver is None:
        _neo4j_driver = GraphDatabase.driver(
            settings.NEO4J_URI,
            auth=(settings.NEO4J_USERNAME, settings.NEO4J_PASSWORD)
        )
    return _neo4j_driver


# ═══════════════════════════════════════════════════════════
# Step 1: ChromaDB Semantic Search
# ═══════════════════════════════════════════════════════════

def _chroma_mood_search(mood_prompt, n_results=20):
    """
    Query ChromaDB for mood-compatible songs.

    Args:
        mood_prompt: Natural language mood description
                     (e.g. "sad melancholic blues guitar")
        n_results:   Max candidates to retrieve

    Returns:
        List of dicts: [{id, title, artist, distance}, ...]
        Sorted by semantic similarity (lowest distance = best match).
    """
    collection = _get_chroma_collection()
    model = _get_embedding_model()

    # Embed the user's prompt
    query_embedding = model.encode(mood_prompt).tolist()

    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=n_results,
        include=['metadatas', 'distances'],
    )

    candidates = []
    for i, song_id in enumerate(results['ids'][0]):
        meta = results['metadatas'][0][i]
        dist = results['distances'][0][i]
        candidates.append({
            'id': int(song_id),
            'title': meta.get('title', ''),
            'artist': meta.get('artist', ''),
            'key': meta.get('key', ''),
            'mode': meta.get('mode', ''),
            'distance': dist,
        })

    logger.info(
        f'ChromaDB returned {len(candidates)} candidates for "{mood_prompt}"'
    )
    return candidates


# ═══════════════════════════════════════════════════════════
# Step 2: Neo4j Harmonic Data Fetch
# ═══════════════════════════════════════════════════════════

def _fetch_harmonic_graph(song_ids):
    """
    Fetch song key info and HARMONIC_TO adjacency from Neo4j
    for a given set of candidate song IDs.

    Returns:
        songs_with_keys: dict  {song_id: key_name}
        harmonic_adj:    dict  {key_name: set(adjacent_key_names)}
    """
    driver = _get_neo4j_driver()

    with driver.session() as session:
        # Get songs and their keys
        result = session.run(
            '''
            MATCH (s:Song)-[:IN_KEY]->(k:Key)
            WHERE s.song_id IN $song_ids
            RETURN s.song_id AS song_id, k.name AS key_name
            ''',
            song_ids=song_ids
        )

        songs_with_keys = {}
        relevant_keys = set()
        for record in result:
            songs_with_keys[record['song_id']] = record['key_name']
            relevant_keys.add(record['key_name'])

        # Get HARMONIC_TO adjacency for relevant keys
        harmonic_adj = {k: set() for k in relevant_keys}

        if relevant_keys:
            result = session.run(
                '''
                MATCH (a:Key)-[:HARMONIC_TO]->(b:Key)
                WHERE a.name IN $keys AND b.name IN $keys
                RETURN a.name AS from_key, b.name AS to_key
                ''',
                keys=list(relevant_keys)
            )

            for record in result:
                harmonic_adj[record['from_key']].add(record['to_key'])

    logger.info(
        f'Neo4j: {len(songs_with_keys)} songs with keys, '
        f'{len(relevant_keys)} unique keys'
    )
    return songs_with_keys, harmonic_adj


# ═══════════════════════════════════════════════════════════
# Step 3: Greedy Harmonic Ordering
# ═══════════════════════════════════════════════════════════

def _greedy_harmonic_order(candidates, songs_with_keys, harmonic_adj):
    """
    Order candidates so consecutive songs have harmonically
    adjacent keys (Circle of Fifths neighbors).

    Uses a greedy nearest-neighbor approach:
      1. Start with the top mood-match candidate
      2. Among remaining candidates, prefer ones whose key
         is HARMONIC_TO the current song's key
      3. If no harmonic neighbor exists, pick the next best
         mood-match (preserving semantic relevance)

    Songs without key data are interleaved at the end.

    Returns:
        Ordered list of candidate dicts.
    """
    if not candidates:
        return []

    # Separate songs with and without key data
    keyed = [c for c in candidates if c['id'] in songs_with_keys]
    unkeyed = [c for c in candidates if c['id'] not in songs_with_keys]

    if not keyed:
        # No key data at all — return by mood relevance
        return candidates

    # Start with the best mood match
    ordered = [keyed.pop(0)]
    remaining = set(range(len(keyed)))

    while remaining:
        current_key = songs_with_keys.get(ordered[-1]['id'], '')
        adjacent_keys = harmonic_adj.get(current_key, set())

        best_idx = None
        best_is_harmonic = False

        for idx in remaining:
            candidate_key = songs_with_keys.get(keyed[idx]['id'], '')

            if candidate_key in adjacent_keys:
                # Harmonic match — prefer this
                if not best_is_harmonic:
                    best_idx = idx
                    best_is_harmonic = True
                # If multiple harmonic matches, keep the first (best mood)
                elif best_is_harmonic and best_idx is not None:
                    continue
            elif not best_is_harmonic:
                # No harmonic match found yet — take first remaining
                if best_idx is None:
                    best_idx = idx

        if best_idx is not None:
            remaining.discard(best_idx)
            ordered.append(keyed[best_idx])
        else:
            break

    # Append any unkeyed songs at the end
    ordered.extend(unkeyed)

    return ordered


# ═══════════════════════════════════════════════════════════
# Main Public Function
# ═══════════════════════════════════════════════════════════

def _jit_ingest_tags(user_mood_prompt):
    """Dynamically fetch and ingest new tracks based on the prompt."""
    logger.info(f"JIT Ingest: Extracting tags for '{user_mood_prompt}'")
    fast_llm = get_fast_llm()
    prompt = "Extract 2-3 single-word musical genres or mood tags from the user's prompt. Respond ONLY with a JSON array of strings. Example: [\"blues\", \"jazz\"]"
    
    try:
        res = fast_llm.invoke([SystemMessage(content=prompt), HumanMessage(content=user_mood_prompt)])
        raw = res.content.strip()
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"): raw = raw[4:]
            raw = raw.strip()
        tags = json.loads(raw)
        if not isinstance(tags, list): tags = []
    except Exception as e:
        logger.warning(f"JIT tag extraction failed: {e}")
        tags = []

    if not tags:
        return

    api_key = settings.LASTFM_API_KEY
    if not api_key or api_key == 'your_actual_key_here':
        return
        
    from music.models import Song, MoodTag
    new_songs = []
    
    for tag in tags[:3]:
        tag = tag.lower()
        url = 'https://ws.audioscrobbler.com/2.0/'
        params = {'method': 'tag.getTopTracks', 'tag': tag, 'api_key': api_key, 'format': 'json', 'limit': 30}
        try:
            resp = requests.get(url, params=params, timeout=5)
            if resp.status_code != 200: continue
            data = resp.json()
            tracks = data.get('tracks', {}).get('track', [])
            if not tracks: continue
            
            mood_tag, _ = MoodTag.objects.get_or_create(name=tag)
            
            for t in tracks:
                title = t.get('name', '').strip()
                artist = t.get('artist', {}).get('name', '').strip()
                if not title or not artist: continue
                
                song, created = Song.objects.get_or_create(
                    title=title, artist=artist,
                    defaults={'lastfm_url': t.get('url', '')}
                )
                song.mood_tags.add(mood_tag)
                if created: new_songs.append(song)
        except Exception as e:
            logger.error(f"JIT fetch error for {tag}: {e}")
            
    if new_songs:
        logger.info(f"JIT: Discovered {len(new_songs)} new songs. Syncing to Chroma/Neo4j...")
        # Sync Chroma
        collection = _get_chroma_collection()
        model = _get_embedding_model()
        ids = []
        docs = []
        metas = []
        for song in new_songs:
            song_tags = [mt.name for mt in song.mood_tags.all()]
            tag_str = ', '.join(song_tags) if song_tags else 'untagged'
            ids.append(str(song.id))
            docs.append(f'Artist: {song.artist}. Title: {song.title}. Genre/Mood: {tag_str}.')
            metas.append({
                'title': song.title, 'artist': song.artist, 
                'key': song.key or '', 'mode': song.mode or ''
            })
        
        embeddings = model.encode(docs).tolist()
        collection.upsert(ids=ids, embeddings=embeddings, documents=docs, metadatas=metas)
        
        # Sync Neo4j
        driver = _get_neo4j_driver()
        with driver.session() as session:
            for song in new_songs:
                session.run('''
                    MERGE (s:Song {song_id: $song_id})
                    SET s.title = $title, s.artist = $artist, s.bpm = $bpm
                ''', song_id=song.id, title=song.title, artist=song.artist, bpm=song.bpm)
                
                for mt in song.mood_tags.all():
                    session.run('''
                        MERGE (g:Genre {name: $genre})
                        MERGE (s:Song {song_id: $song_id})
                        MERGE (s)-[:HAS_GENRE]->(g)
                    ''', song_id=song.id, genre=mt.name)

def get_harmonically_smooth_playlist(user_mood_prompt, limit=10):
    """
    Generate a harmonically smooth playlist from a mood prompt.

    Pipeline:
        1. ChromaDB: semantic mood search → top 20 candidates
        2. Neo4j: fetch harmonic key data for candidates
        3. Python: greedy-order by Circle of Fifths adjacency
        4. Trim to requested limit

    Args:
        user_mood_prompt: Natural language mood description
                          (e.g. "upbeat funky jazz groove")
        limit: Max songs in final playlist (default 10)

    Returns:
        List of dicts:
        [
            {
                'id': 1,
                'title': 'The Thrill Is Gone',
                'artist': 'B.B. King',
                'key': 'B',
                'mode': 'minor',
                'mood_score': 0.42,       # semantic distance (lower = better match)
                'harmonic_position': 1,   # position in harmonic ordering
            },
            ...
        ]
    """
    # ── Step 0: JIT Dynamic Ingestion ──
    _jit_ingest_tags(user_mood_prompt)

    # ── Step 1: Semantic mood search ──
    DISTANCE_THRESHOLD = 1.3  # Strict semantic filter — prevents genre bleeding
    n_candidates = 50
    candidates = _chroma_mood_search(user_mood_prompt, n_results=n_candidates)

    if not candidates:
        logger.warning(f'No candidates found for prompt: "{user_mood_prompt}"')
        return []

    # ── Step 1b: Distance threshold filter ──
    filtered = [c for c in candidates if c['distance'] < DISTANCE_THRESHOLD]
    if len(filtered) >= 5:
        candidates = filtered
        logger.info(f'Distance filter: {len(candidates)}/{n_candidates} passed (threshold={DISTANCE_THRESHOLD})')
    else:
        logger.warning(f'Distance filter too strict ({len(filtered)} passed), falling back to sorted raw candidates')
        candidates = sorted(candidates, key=lambda x: x['distance'])

    # Shuffle then take 20 as the harmonic ordering pool (gives Neo4j more material for Circle-of-Fifths path)
    random.shuffle(candidates)
    candidates = candidates[:20]

    # ── Step 2: Fetch harmonic data from Neo4j ──
    song_ids = [c['id'] for c in candidates]

    try:
        songs_with_keys, harmonic_adj = _fetch_harmonic_graph(song_ids)
    except Exception as e:
        logger.error(f'Neo4j query failed: {e}. Returning mood-only results.')
        # Graceful degradation: return mood-ordered results without harmonic sort
        songs_with_keys = {}
        harmonic_adj = {}

    # ── Step 3: Greedy harmonic ordering ──
    ordered = _greedy_harmonic_order(candidates, songs_with_keys, harmonic_adj)

    # ── Step 4: Trim and format ──
    playlist = []
    
    # Fetch extra data from Django ORM
    song_ids = [s['id'] for s in ordered[:limit]]
    from music.models import Song
    db_songs = {s.id: s for s in Song.objects.filter(id__in=song_ids)}
    
    for i, song in enumerate(ordered[:limit]):
        db_song = db_songs.get(song['id'])
        youtube_url = db_song.youtube_url if db_song else ''
        
        playlist.append({
            'id': song['id'],
            'title': song['title'],
            'artist': song['artist'],
            'key': song.get('key', ''),
            'mode': song.get('mode', ''),
            'youtube_url': youtube_url,
            'mood_score': round(song.get('distance', 0), 4),
            'harmonic_position': i + 1,
        })

    logger.info(
        f'Playlist generated: {len(playlist)} songs for "{user_mood_prompt}"'
    )
    return playlist
