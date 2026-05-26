"""
Views for the music app.

index                -- Renders the main SPA page.
api_songs            -- Returns songs as JSON, supports ?q= search filtering.
api_chat             -- LangGraph agent chat endpoint. Enriches playlist with iTunes data.
api_tutor            -- Music theory tutor (yt-dlp + librosa + LLM).
api_get_yt_url       -- Lazy YouTube URL resolver.
api_export_playlist  -- Returns YouTube video IDs for a list of song IDs (DB-only, fast).
"""

import json
import logging
import requests
import concurrent.futures

from django.shortcuts import render
from django.http import JsonResponse
from django.db.models import Q
from django.views.decorators.csrf import csrf_exempt

from music.services.music_agent import invoke_agent
from music.utils.audio_analyzer import analyze_youtube_audio
from music.utils.visuals import generate_scale_svg

from .models import Song

logger = logging.getLogger(__name__)


# ================================================================
# iTunes Search API helpers
# ================================================================

def _fetch_itunes_data(artist, title):
    """
    Fetch a 30-second preview URL and album artwork from the iTunes Search API.
    Returns dict with 'preview_url' and 'artwork_url' (empty strings on failure).
    """
    try:
        term = f"{artist} {title}"
        resp = requests.get(
            'https://itunes.apple.com/search',
            params={'term': term, 'entity': 'song', 'limit': 1},
            timeout=2,
        )
        if resp.status_code == 200:
            results = resp.json().get('results', [])
            if results:
                track = results[0]
                # Upscale artwork from 100x100 to 600x600 for better quality
                artwork = track.get('artworkUrl100', '')
                artwork = artwork.replace('100x100bb', '600x600bb')
                return {
                    'preview_url': track.get('previewUrl', ''),
                    'artwork_url': artwork,
                }
    except Exception as e:
        logger.warning(f'iTunes API failed for "{artist} - {title}": {e}')
    return {'preview_url': '', 'artwork_url': ''}


def _enrich_with_itunes(playlist):
    """
    Enrich a playlist list with iTunes preview URLs and artwork.
    Runs up to 5 iTunes calls in parallel to minimize latency.
    """
    def fetch_one(song):
        data = _fetch_itunes_data(song['artist'], song['title'])
        song.update(data)
        return song

    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
        return list(executor.map(fetch_one, playlist))


import re as _re

def _extract_video_id(url):
    """Extract the 11-character YouTube video ID from any YouTube URL format."""
    if not url:
        return ''
    match = _re.search(
        r'(?:youtu\.be/|youtube\.com/(?:watch\?(?:.*&)?v=|embed/|shorts/|v/))([A-Za-z0-9_-]{11})',
        url
    )
    return match.group(1) if match else ''




def index(request):
    """Render the main single-page application."""
    return render(request, 'index.html')


def api_songs(request):
    """
    Return songs as JSON.

    Query params:
        q  — Search by title or artist (case-insensitive partial match)
        tag — Filter by mood tag name (exact match)
        limit — Max results (default 50)
    """
    queryset = Song.objects.prefetch_related('mood_tags').all()

    # Search filter
    query = request.GET.get('q', '').strip()
    if query:
        queryset = queryset.filter(
            Q(title__icontains=query) | Q(artist__icontains=query)
        )

    # Tag filter
    tag = request.GET.get('tag', '').strip()
    if tag:
        queryset = queryset.filter(mood_tags__name__iexact=tag)

    # Limit results
    try:
        limit = int(request.GET.get('limit', 50))
    except (ValueError, TypeError):
        limit = 50
    limit = min(limit, 200)  # Cap at 200

    songs = queryset.distinct()[:limit]

    data = []
    for song in songs:
        data.append({
            'id': song.id,
            'title': song.title,
            'artist': song.artist,
            'youtube_url': song.youtube_url,
            'lastfm_url': song.lastfm_url,
            'bpm': song.bpm,
            'key': song.key,
            'mode': song.get_mode_display() if song.mode else '',
            'duration': song.duration,
            'mood_tags': [t.name for t in song.mood_tags.all()],
        })

    return JsonResponse({
        'count': len(data),
        'songs': data,
    })


@csrf_exempt
def api_chat(request):
    """
    JSON endpoint for the chat interface.
    Accepts POST with {"message": "..."}
    Returns agent response, intent, and iTunes-enriched playlist.
    """
    if request.method != 'POST':
        return JsonResponse({"error": "Method not allowed"}, status=405)

    try:
        data = json.loads(request.body)
        message = data.get('message', '')

        if not message:
            return JsonResponse({"error": "Message is required"}, status=400)

        result = invoke_agent(message)
        playlist = result.get('playlist', []) or []

        # Enrich the 15-song playlist with iTunes preview URLs and album art in parallel
        if playlist:
            playlist = _enrich_with_itunes(playlist)

        return JsonResponse({
            "response": result.get("response", ""),
            "intent": result.get("intent", ""),
            "playlist": playlist,
        })
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)


@csrf_exempt
def api_export_playlist(request):
    """
    Fast DB-only lookup of YouTube video IDs for a list of song IDs.
    Accepts POST with {"song_ids": [1, 2, ...]}
    Returns {"songs": [{"id": N, "video_id": "..."}, ...]}
    Only returns IDs already saved in the DB — no yt-dlp blocking.
    The frontend handles progressive background prefetch for missing IDs.
    """
    if request.method != 'POST':
        return JsonResponse({"error": "Method not allowed"}, status=405)

    try:
        data = json.loads(request.body)
        song_ids = data.get('song_ids', [])

        songs = Song.objects.filter(id__in=song_ids).only('id', 'youtube_url')
        result = []
        for song in songs:
            video_id = _extract_video_id(song.youtube_url) if song.youtube_url else ''
            result.append({'id': song.id, 'video_id': video_id})

        return JsonResponse({'songs': result})
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)


@csrf_exempt
def api_get_yt_url(request):
    """
    On-demand YouTube URL resolver.
    Accepts POST with {"song_id": N}
    Checks the DB first; if missing, uses yt-dlp ytsearch1: to find and
    permanently save it. Returns {"youtube_url": "...", "video_id": "..."}
    """
    if request.method != 'POST':
        return JsonResponse({"error": "Method not allowed"}, status=405)

    try:
        data = json.loads(request.body)
        song_id = data.get('song_id')
        if not song_id:
            return JsonResponse({"error": "song_id is required"}, status=400)

        try:
            song = Song.objects.get(id=song_id)
        except Song.DoesNotExist:
            return JsonResponse({"error": "Song not found"}, status=404)

        # Already have a URL? Return it immediately.
        if song.youtube_url:
            video_id = _extract_video_id(song.youtube_url)
            return JsonResponse({"youtube_url": song.youtube_url, "video_id": video_id})

        # Try yt-dlp search
        import subprocess
        search_query = f"ytsearch1:{song.artist} {song.title} official audio"
        cmd = ["yt-dlp", "--get-id", "--no-playlist", search_query]
        try:
            result = subprocess.run(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, timeout=20
            )
            if result.returncode == 0 and result.stdout.strip():
                vid = result.stdout.strip().splitlines()[0]
                url = f"https://www.youtube.com/watch?v={vid}"
                song.youtube_url = url
                song.save()
                return JsonResponse({"youtube_url": url, "video_id": vid})
        except Exception:
            pass

        return JsonResponse({"youtube_url": "", "video_id": ""})

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)


def _extract_video_id(url):
    """Extract YouTube video ID from any valid YouTube URL."""
    import re
    match = re.search(r'(?:v=|youtu\.be/|/embed/)([A-Za-z0-9_-]{11})', url)
    return match.group(1) if match else ""


@csrf_exempt
def api_tutor(request):
    """
    JSON endpoint for the theory tutor.
    Accepts POST with {"song_id": N}
    Returns LLM theory explanation + generated SVG fretboard.
    """
    if request.method != 'POST':
        return JsonResponse({"error": "Method not allowed"}, status=405)
        
    try:
        data = json.loads(request.body)
        song_id = data.get('song_id')
        
        if not song_id:
            return JsonResponse({"error": "song_id is required"}, status=400)
            
        try:
            song = Song.objects.get(id=song_id)
        except Song.DoesNotExist:
            return JsonResponse({"error": "Song not found"}, status=404)
            
        # 1. Analyze Audio (or fallback to DB)
        audio_data = analyze_youtube_audio(song.id, song.youtube_url)
        
        # 2. Build Context
        song_context = {
            "title": song.title,
            "artist": song.artist,
            "key": audio_data["key"],
            "mode": audio_data["mode"],
            "bpm": audio_data["bpm"],
            "chord_progression": audio_data.get("chord_progression", []),
            "youtube_url": song.youtube_url or "",  # Expose so JS can cache for export
        }
        
        # 3. Invoke Agent
        result = invoke_agent("What scale should I play over this song?", song_context=song_context)
        tutor_data = result.get("tutor_data", {})
        
        # 4. Generate Visuals
        suggested_scale = tutor_data.get("suggested_scale", f"{audio_data['key']} {audio_data['mode']}")
        # Ensure we don't pass an empty string if LLM failed to extract scale name perfectly
        if not suggested_scale.strip():
             suggested_scale = f"{audio_data['key']} {audio_data['mode']}"
             
        svg_data = generate_scale_svg(suggested_scale, audio_data["key"])
        
        return JsonResponse({
            "response": result.get("response", ""),
            "tutor_data": tutor_data,
            "svg_data": svg_data,
            "song_context": song_context
        })
        
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)
