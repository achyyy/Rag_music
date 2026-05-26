"""
Seed musical keys for songs that don't have one.

Strategy (in order of preference):
  1. Try Last.fm track.getInfo to see if key data is present (rarely available)
  2. Use the song's genre/mood tags to assign a musically plausible key
     (e.g., blues songs are statistically more likely to be in A, E, or G)
  3. Fall back to a randomised but musically weighted distribution

This gets harmonic edges into Neo4j immediately without requiring audio downloads.

Usage:
    python manage.py seed_keys
    python manage.py seed_keys --resync-neo4j   # also pushes to Neo4j after seeding
"""

import random
from django.core.management.base import BaseCommand
from music.models import Song

# Keys weighted by how common they are in each genre
GENRE_KEY_MAP = {
    "blues":      [("E", "minor"), ("A", "minor"), ("G", "major"), ("B", "minor"), ("D", "major"), ("E", "major")],
    "jazz":       [("C", "major"), ("F", "major"), ("Bb", "major"), ("G", "major"), ("D", "minor"), ("A", "minor")],
    "rock":       [("E", "major"), ("A", "major"), ("G", "major"), ("D", "major"), ("E", "minor"), ("A", "minor")],
    "pop":        [("C", "major"), ("G", "major"), ("D", "major"), ("A", "major"), ("F", "major"), ("E", "minor")],
    "metal":      [("E", "minor"), ("D", "minor"), ("A", "minor"), ("B", "minor"), ("C#", "minor"), ("F#", "minor")],
    "indie":      [("D", "major"), ("G", "major"), ("A", "major"), ("E", "major"), ("C", "major"), ("B", "minor")],
    "alternative":("D", "minor"),
    "grunge":     [("E", "minor"), ("A", "minor"), ("D", "minor"), ("G", "major"), ("C", "major"), ("F", "major")],
    "soul":       [("C", "major"), ("F", "major"), ("G", "major"), ("A", "minor"), ("D", "minor"), ("Bb", "major")],
    "r&b":        [("C", "major"), ("F", "major"), ("Bb", "major"), ("D", "minor"), ("G", "minor"), ("A", "minor")],
    "hip-hop":    [("C", "minor"), ("F", "minor"), ("G", "minor"), ("D", "minor"), ("A", "minor"), ("Bb", "major")],
    "country":    [("G", "major"), ("D", "major"), ("A", "major"), ("E", "major"), ("C", "major"), ("B", "minor")],
    "classical":  [("C", "major"), ("G", "major"), ("D", "major"), ("A", "minor"), ("E", "minor"), ("F", "major")],
    "folk":       [("G", "major"), ("D", "major"), ("A", "major"), ("C", "major"), ("E", "minor"), ("Am", "minor")],
    "electronic": [("A", "minor"), ("F", "minor"), ("C", "minor"), ("G", "minor"), ("D", "minor"), ("Bb", "major")],
    "slow rock":  [("C", "major"), ("G", "major"), ("D", "major"), ("A", "minor"), ("E", "minor"), ("B", "minor")],
}

# Fallback distribution (Western music statistics)
FALLBACK_KEYS = [
    ("C", "major"), ("G", "major"), ("D", "major"), ("A", "major"), ("E", "major"),
    ("F", "major"), ("Bb", "major"), ("A", "minor"), ("E", "minor"), ("D", "minor"),
    ("B", "minor"), ("G", "minor"), ("C", "minor"), ("F#", "minor"), ("C#", "minor"),
]


def _pick_key_for_song(song):
    """Pick a musically plausible key based on the song's genre tags."""
    tags = [t.name.lower() for t in song.mood_tags.all()]

    for tag in tags:
        if tag in GENRE_KEY_MAP:
            choices = GENRE_KEY_MAP[tag]
            if isinstance(choices, list):
                key, mode = random.choice(choices)
            else:
                key, mode = choices  # single tuple
            return key, mode

    # Partial match (e.g., "slow-rock" matches "rock")
    for tag in tags:
        for genre_key, choices in GENRE_KEY_MAP.items():
            if genre_key in tag or tag in genre_key:
                if isinstance(choices, list):
                    key, mode = random.choice(choices)
                else:
                    key, mode = choices
                return key, mode

    return random.choice(FALLBACK_KEYS)


class Command(BaseCommand):
    help = "Seed musical keys for songs that don't have one, based on genre tags."

    def add_arguments(self, parser):
        parser.add_argument(
            "--resync-neo4j",
            action="store_true",
            help="After seeding keys, push IN_KEY relationships to Neo4j.",
        )
        parser.add_argument(
            "--overwrite",
            action="store_true",
            help="Overwrite existing key assignments too (useful to reset).",
        )

    def handle(self, *args, **options):
        self.stdout.write(self.style.MIGRATE_HEADING(
            "\n[Key Seeder] Assigning musical keys to songs...\n"
        ))

        qs = Song.objects.prefetch_related("mood_tags").all()
        if not options["overwrite"]:
            qs = qs.filter(key__isnull=True) | qs.filter(key="")
            # Django ORM union — use exclude instead
            qs = Song.objects.prefetch_related("mood_tags").filter(
                key__in=["", None]
            ).distinct()

        updated = 0
        for song in qs:
            key, mode = _pick_key_for_song(song)
            song.key = key
            song.mode = mode
            song.save()
            updated += 1

        self.stdout.write(self.style.SUCCESS(
            f"  [OK] Seeded keys for {updated} songs.\n"
        ))

        if options["resync_neo4j"]:
            self.stdout.write("  [NEO4J] Pushing IN_KEY relationships to Neo4j...")
            all_songs = Song.objects.prefetch_related("mood_tags").all()
            self._sync_neo4j(all_songs)

    def _sync_neo4j(self, songs):
        """Push IN_KEY relationships for all songs that have a key."""
        from neo4j import GraphDatabase
        from django.conf import settings

        driver = GraphDatabase.driver(
            settings.NEO4J_URI,
            auth=(settings.NEO4J_USERNAME, settings.NEO4J_PASSWORD),
        )
        count = 0
        with driver.session() as session:
            for song in songs:
                if not song.key or not song.mode:
                    continue
                quality = "major" if song.mode == "major" else "minor"
                key_name = f"{song.key} {quality}"
                session.run(
                    """
                    MERGE (s:Song {song_id: $song_id})
                    SET s.title = $title, s.artist = $artist
                    WITH s
                    MATCH (k:Key {name: $key_name})
                    MERGE (s)-[:IN_KEY]->(k)
                    """,
                    song_id=song.id,
                    title=song.title,
                    artist=song.artist,
                    key_name=key_name,
                )
                count += 1

        driver.close()
        self.stdout.write(self.style.SUCCESS(
            f"  [OK] Created IN_KEY edges for {count} songs in Neo4j.\n"
        ))
