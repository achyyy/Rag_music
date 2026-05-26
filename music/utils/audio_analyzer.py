"""
Audio Engine -- Fetches YouTube snippets and analyzes key/BPM.

Uses yt-dlp to download a 30s chunk of audio.
Uses librosa to estimate the key, mode, and BPM.
Includes a robust fallback to database metadata if the download fails 
(e.g., due to YouTube anti-bot protections).
"""

import os
import glob
import logging
import subprocess
from pathlib import Path

# We'll import librosa lazily to save memory during startup
import librosa
import numpy as np

from django.conf import settings
from music.models import Song

logger = logging.getLogger(__name__)


def analyze_youtube_audio(song_id, youtube_url=None):
    """
    Attempt to download and analyze a YouTube video for Key and BPM.
    Falls back to the database if the download or analysis fails.
    
    Returns:
        dict: {"key": "G", "mode": "major", "bpm": 120}
    """
    try:
        song = Song.objects.get(id=song_id)
    except Song.DoesNotExist:
        return {"key": "C", "mode": "major", "bpm": 120}  # Ultimate fallback
    
    if not youtube_url:
        youtube_url = song.youtube_url
        
    if not youtube_url:
        logger.info(f"No YouTube URL for {song.title}. Attempting ytsearch1...")
        try:
            search_query = f"ytsearch1:{song.artist} {song.title} official audio"
            cmd = ["yt-dlp", "--get-id", search_query]
            result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=15)
            if result.returncode == 0 and result.stdout.strip():
                youtube_url = f"https://www.youtube.com/watch?v={result.stdout.strip()}"
                song.youtube_url = youtube_url
                song.save()
                logger.info(f"Discovered and saved URL: {youtube_url}")
            else:
                logger.warning("ytsearch1 failed to find a URL.")
                return _db_fallback(song)
        except Exception as e:
            logger.error(f"ytsearch1 error: {e}")
            return _db_fallback(song)

    # Clean up old temp files first
    _cleanup_temp_files()

    output_template = os.path.join(settings.TEMP_AUDIO_DIR, f"temp_{song_id}.%(ext)s")
    
    logger.info(f"Downloading snippet for {song.title} from {youtube_url}...")
    
    # We use yt-dlp via subprocess because it's often more stable than the python API
    # for handling frequent updates and complex arguments
    cmd = [
        "yt-dlp",
        "-x",                     # Extract audio
        "--audio-format", "wav",  # Convert to WAV for librosa
        "--download-sections", "*00:30-01:00", # Download 30s from the middle
        "-o", output_template,
        "--no-playlist",
        youtube_url
    ]
    
    try:
        # Run yt-dlp
        result = subprocess.run(
            cmd, 
            stdout=subprocess.PIPE, 
            stderr=subprocess.PIPE, 
            text=True,
            timeout=45 # Hard timeout
        )
        
        if result.returncode != 0:
            logger.warning(f"yt-dlp failed: {result.stderr}")
            return _db_fallback(song)
            
        # Find the downloaded file
        wav_files = glob.glob(os.path.join(settings.TEMP_AUDIO_DIR, f"temp_{song_id}.wav"))
        if not wav_files:
            logger.warning("yt-dlp succeeded but no WAV file found.")
            return _db_fallback(song)
            
        audio_path = wav_files[0]
        
        # Analyze with librosa
        logger.info(f"Analyzing audio for {song.title}...")
        y, sr = librosa.load(audio_path, sr=22050, duration=30)
        
        # Get BPM
        tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
        bpm = float(tempo[0] if isinstance(tempo, np.ndarray) else tempo)
        
        # Get Key (simplified algorithm for demo purposes)
        # 1. Get chromagram (stft for better chord resolution)
        chroma = librosa.feature.chroma_stft(y=y, sr=sr)
        
        # 2. Sum chroma across time
        chroma_sum = np.sum(chroma, axis=1)
        
        # 3. Define key profiles (Krumhansl-Schmuckler)
        maj_profile = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
        min_profile = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]
        
        # 4. Correlate with all 12 shifts
        maj_corrs = [np.corrcoef(chroma_sum, np.roll(maj_profile, i))[0, 1] for i in range(12)]
        min_corrs = [np.corrcoef(chroma_sum, np.roll(min_profile, i))[0, 1] for i in range(12)]
        
        notes = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
        
        if max(maj_corrs) > max(min_corrs):
            best_idx = np.argmax(maj_corrs)
            key = notes[best_idx]
            mode = "major"
        else:
            best_idx = np.argmax(min_corrs)
            key = notes[best_idx]
            mode = "minor"
            
        # Chord Progression Extraction
        chord_templates = []
        chord_names = []
        for i in range(12):
            maj_chord = np.zeros(12)
            maj_chord[i] = 1; maj_chord[(i+4)%12] = 1; maj_chord[(i+7)%12] = 1
            chord_templates.append(maj_chord)
            chord_names.append(f"{notes[i]}")
            
            min_chord = np.zeros(12)
            min_chord[i] = 1; min_chord[(i+3)%12] = 1; min_chord[(i+7)%12] = 1
            chord_templates.append(min_chord)
            chord_names.append(f"{notes[i]}m")
            
        chord_templates = np.array(chord_templates)
        
        pool_size = 43 # ~1 second window
        n_frames = chroma.shape[1]
        raw_chords = []
        for start_idx in range(0, n_frames, pool_size):
            end_idx = min(start_idx + pool_size, n_frames)
            frame_chroma = np.mean(chroma[:, start_idx:end_idx], axis=1)
            scores = np.dot(chord_templates, frame_chroma)
            raw_chords.append(chord_names[np.argmax(scores)])
            
        # Deduplicate consecutive chords
        chord_progression = []
        for c in raw_chords:
            if not chord_progression or chord_progression[-1] != c:
                chord_progression.append(c)
                
        # Limit to 8 for the UI
        chord_progression = chord_progression[:8]
            
        logger.info(f"Analysis complete: {key} {mode}, {bpm:.1f} BPM. Chords: {chord_progression}")
        
        # Self-Healing: Update DB if Key/Mode differ
        if song.key != key or song.mode != mode:
            logger.info(f"Self-Healing: Updating DB {song.key} {song.mode} -> {key} {mode}")
            song.key = key
            song.mode = mode
            song.save()
            
            # Sync self-healed key to Neo4j
            try:
                from music.utils.hybrid_search import _get_neo4j_driver
                driver = _get_neo4j_driver()
                with driver.session() as session:
                    quality = 'major' if mode == 'major' else 'minor'
                    key_name = f'{key} {quality}'
                    session.run('''
                        MATCH (s:Song {song_id: $song_id})
                        MATCH (k:Key {name: $key_name})
                        MERGE (s)-[:IN_KEY]->(k)
                    ''', song_id=song.id, key_name=key_name)
            except Exception as neo_e:
                logger.error(f"Failed to sync healed key to Neo4j: {neo_e}")
        
        # Clean up
        os.remove(audio_path)
        
        return {
            "key": key,
            "mode": mode,
            "bpm": round(bpm),
            "chord_progression": chord_progression
        }
        
    except Exception as e:
        logger.error(f"Audio analysis failed: {e}")
        return _db_fallback(song)
    finally:
        _cleanup_temp_files()

def _db_fallback(song):
    """Fallback to database metadata."""
    logger.info(f"Using DB fallback for {song.title}")
    return {
        "key": song.key or "C",
        "mode": song.get_mode_display() if song.mode else "major",
        "bpm": round(song.bpm) if song.bpm else 120,
        "chord_progression": ["C", "F", "G", "C"]
    }

def _cleanup_temp_files():
    """Remove any leftover wav files in the temp directory."""
    temp_dir = settings.TEMP_AUDIO_DIR
    if temp_dir.exists():
        for f in temp_dir.glob("*.wav"):
            try:
                f.unlink()
            except:
                pass
