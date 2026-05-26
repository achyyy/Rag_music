"""
Data ingestion command — fetches tracks from Last.fm API.

Usage:
    python manage.py ingest_data
    python manage.py ingest_data --tags blues jazz funk
    python manage.py ingest_data --limit 15

Fetches top tracks for given genre tags from Last.fm's tag.getTopTracks
endpoint and populates the Song and MoodTag tables.

Idempotent: uses get_or_create to avoid duplicates on re-run.
"""

import time
import requests

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from music.models import Song, MoodTag


class Command(BaseCommand):
    help = 'Ingest tracks from Last.fm API by genre/mood tags'

    def add_arguments(self, parser):
        parser.add_argument(
            '--tags',
            nargs='+',
            default=['blues', 'jazz'],
            help='Last.fm tags to fetch tracks for (default: blues jazz)'
        )
        parser.add_argument(
            '--limit',
            type=int,
            default=10,
            help='Number of tracks to fetch per tag (default: 10)'
        )

    def handle(self, *args, **options):
        api_key = settings.LASTFM_API_KEY

        if not api_key or api_key == 'your_actual_key_here':
            raise CommandError(
                '\n╔══════════════════════════════════════════════════════╗\n'
                '║  Last.fm API key not configured!                     ║\n'
                '║                                                      ║\n'
                '║  1. Get a free key: https://www.last.fm/api/account  ║\n'
                '║  2. Paste it in:   .env → LASTFM_API_KEY=...        ║\n'
                '╚══════════════════════════════════════════════════════╝'
            )

        tags = options['tags']
        limit = options['limit']

        self.stdout.write(
            self.style.MIGRATE_HEADING(
                f'\n🎵 Harmonic Discovery Engine — Data Ingestion'
            )
        )
        self.stdout.write(f'   Tags:  {", ".join(tags)}')
        self.stdout.write(f'   Limit: {limit} tracks per tag\n')

        total_created = 0
        total_skipped = 0

        for tag_name in tags:
            created, skipped = self._ingest_tag(api_key, tag_name, limit)
            total_created += created
            total_skipped += skipped
            # Respect Last.fm rate limits (5 requests/second)
            time.sleep(0.3)

        self.stdout.write(
            self.style.SUCCESS(
                f'\n✅ Done! Created {total_created} songs, '
                f'skipped {total_skipped} duplicates.\n'
                f'   Total songs in DB: {Song.objects.count()}'
            )
        )

    def _ingest_tag(self, api_key, tag_name, limit):
        """Fetch top tracks for a single Last.fm tag and save to DB."""

        self.stdout.write(
            self.style.HTTP_INFO(f'  ⏳ Fetching "{tag_name}" tracks...')
        )

        url = 'https://ws.audioscrobbler.com/2.0/'
        params = {
            'method': 'tag.getTopTracks',
            'tag': tag_name,
            'api_key': api_key,
            'format': 'json',
            'limit': limit,
        }

        try:
            response = requests.get(url, params=params, timeout=15)
            response.raise_for_status()
        except requests.RequestException as e:
            self.stderr.write(
                self.style.ERROR(f'  ❌ API error for "{tag_name}": {e}')
            )
            return 0, 0

        data = response.json()

        # Handle API errors
        if 'error' in data:
            self.stderr.write(
                self.style.ERROR(
                    f'  ❌ Last.fm error: {data.get("message", "Unknown")}'
                )
            )
            return 0, 0

        tracks = data.get('tracks', {}).get('track', [])
        if not tracks:
            self.stdout.write(
                self.style.WARNING(f'  ⚠ No tracks found for "{tag_name}"')
            )
            return 0, 0

        # Get or create the mood tag
        mood_tag, _ = MoodTag.objects.get_or_create(name=tag_name.lower())

        created = 0
        skipped = 0

        for track in tracks:
            title = track.get('name', '').strip()
            artist_name = track.get('artist', {}).get('name', '').strip()

            if not title or not artist_name:
                continue

            # Extract Last.fm URL
            lastfm_url = track.get('url', '')

            # Extract duration (Last.fm gives it in seconds as string)
            raw_duration = track.get('duration', 0)
            try:
                duration = int(raw_duration) if raw_duration else None
            except (ValueError, TypeError):
                duration = None
            # Last.fm sometimes returns 0 for unknown durations
            if duration == 0:
                duration = None

            # Create or fetch the song
            song, was_created = Song.objects.get_or_create(
                title=title,
                artist=artist_name,
                defaults={
                    'lastfm_url': lastfm_url,
                    'duration': duration,
                }
            )

            # Always add the mood tag (M2M, idempotent)
            song.mood_tags.add(mood_tag)

            if was_created:
                created += 1
                self.stdout.write(
                    f'    ✓ {artist_name} — {title}'
                )
            else:
                skipped += 1

        self.stdout.write(
            self.style.SUCCESS(
                f'  📦 "{tag_name}": {created} new, {skipped} existing'
            )
        )

        return created, skipped
