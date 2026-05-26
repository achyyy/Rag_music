"""
Admin configuration for the music app.
"""

from django.contrib import admin
from .models import Song, MoodTag, TheoryData


@admin.register(MoodTag)
class MoodTagAdmin(admin.ModelAdmin):
    list_display = ('name', 'song_count', 'created_at')
    search_fields = ('name',)

    @admin.display(description='Songs')
    def song_count(self, obj):
        return obj.songs.count()


@admin.register(Song)
class SongAdmin(admin.ModelAdmin):
    list_display = ('title', 'artist', 'key', 'mode', 'bpm', 'tag_list', 'updated_at')
    list_filter = ('key', 'mode', 'mood_tags')
    search_fields = ('title', 'artist')
    filter_horizontal = ('mood_tags',)

    @admin.display(description='Tags')
    def tag_list(self, obj):
        return ', '.join(tag.name for tag in obj.mood_tags.all()[:5])


@admin.register(TheoryData)
class TheoryDataAdmin(admin.ModelAdmin):
    list_display = ('song', 'chord_preview', 'updated_at')
    search_fields = ('song__title', 'song__artist')

    @admin.display(description='Chords')
    def chord_preview(self, obj):
        chords = obj.chord_progression
        if chords:
            return ' → '.join(chords[:6])
        return '—'
