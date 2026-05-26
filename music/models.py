"""
Models for the Harmonic Discovery Engine.

Song        — Core track metadata (title, artist, key, BPM, mode, YouTube URL).
MoodTag     — Semantic mood/genre labels from Last.fm (e.g. "bluesy", "chill").
TheoryData  — Cached music-theory analysis (chord progressions, scale suggestions).
"""

from django.db import models


class MoodTag(models.Model):
    """
    A mood or genre tag sourced from Last.fm.
    Examples: 'bluesy', 'chill', 'melancholic', 'upbeat', 'jazz fusion'.
    """
    name = models.CharField(max_length=100, unique=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'Mood Tag'
        verbose_name_plural = 'Mood Tags'

    def __str__(self):
        return self.name


class Song(models.Model):
    """
    Core track record with metadata.
    Key and BPM are nullable — populated later by Essentia/Librosa analysis.
    """

    # ── Musical key choices (chromatic scale) ──
    KEY_CHOICES = [
        ('C', 'C'), ('C#', 'C# / Db'),
        ('D', 'D'), ('D#', 'D# / Eb'),
        ('E', 'E'),
        ('F', 'F'), ('F#', 'F# / Gb'),
        ('G', 'G'), ('G#', 'G# / Ab'),
        ('A', 'A'), ('A#', 'A# / Bb'),
        ('B', 'B'),
    ]

    # ── Mode choices (covers common modes for theory tutor) ──
    MODE_CHOICES = [
        ('major', 'Major (Ionian)'),
        ('minor', 'Minor (Aeolian)'),
        ('dorian', 'Dorian'),
        ('mixolydian', 'Mixolydian'),
        ('phrygian', 'Phrygian'),
        ('lydian', 'Lydian'),
        ('locrian', 'Locrian'),
        ('pentatonic_major', 'Pentatonic Major'),
        ('pentatonic_minor', 'Pentatonic Minor'),
        ('blues', 'Blues Scale'),
        ('unknown', 'Unknown'),
    ]

    title = models.CharField(max_length=300)
    artist = models.CharField(max_length=300)
    youtube_url = models.URLField(
        max_length=500,
        blank=True,
        default='',
        help_text='YouTube video URL for playback'
    )
    lastfm_url = models.URLField(
        max_length=500,
        blank=True,
        default='',
        help_text='Last.fm track page URL'
    )
    bpm = models.FloatField(
        null=True,
        blank=True,
        help_text='Beats per minute — detected by Essentia/Librosa'
    )
    key = models.CharField(
        max_length=2,
        choices=KEY_CHOICES,
        blank=True,
        default='',
        help_text='Musical key — detected by Essentia/Librosa'
    )
    mode = models.CharField(
        max_length=20,
        choices=MODE_CHOICES,
        default='unknown',
        help_text='Musical mode/scale type'
    )
    mood_tags = models.ManyToManyField(
        MoodTag,
        blank=True,
        related_name='songs',
        help_text='Associated mood/genre tags from Last.fm'
    )
    duration = models.IntegerField(
        null=True,
        blank=True,
        help_text='Track duration in seconds'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['artist', 'title']
        verbose_name = 'Song'
        verbose_name_plural = 'Songs'
        # Prevent duplicate entries for the same track
        unique_together = ['title', 'artist']

    def __str__(self):
        key_display = f" [{self.key} {self.get_mode_display()}]" if self.key else ""
        return f"{self.artist} — {self.title}{key_display}"


class TheoryData(models.Model):
    """
    Cached music-theory analysis for a song.
    Stores chord progressions and scale suggestions to avoid re-computation.
    """
    song = models.OneToOneField(
        Song,
        on_delete=models.CASCADE,
        related_name='theory'
    )
    chord_progression = models.JSONField(
        default=list,
        blank=True,
        help_text='Detected chord progression, e.g. ["Am", "F", "C", "G"]'
    )
    suggested_scales = models.JSONField(
        default=list,
        blank=True,
        help_text='Suggested scales for soloing, e.g. ["A minor pentatonic", "A Dorian"]'
    )
    analysis_notes = models.TextField(
        blank=True,
        default='',
        help_text='Free-form theory notes or AI-generated explanations'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Theory Data'
        verbose_name_plural = 'Theory Data'

    def __str__(self):
        return f"Theory: {self.song.title}"
