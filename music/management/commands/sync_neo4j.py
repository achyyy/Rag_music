"""
Neo4j Graph Seed -- Populates the harmonic knowledge graph.

Usage:
    python manage.py sync_neo4j
    python manage.py sync_neo4j --reset   (wipe graph before seeding)

Creates the following graph schema:
    (:Song)  -[:IN_KEY]->     (:Key)
    (:Song)  -[:HAS_GENRE]->  (:Genre)
    (:Key)   -[:HARMONIC_TO]- (:Key)     (bidirectional Circle of Fifths)

The Circle of Fifths is hardcoded for all 24 major/minor keys with
3 types of harmonic relationships:
    1. Circle of Fifths neighbors (clockwise + counterclockwise)
    2. Relative major/minor pairs
    3. Parallel major/minor (same root note)
"""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from neo4j import GraphDatabase

from music.models import Song


# ================================================================
# Circle of Fifths -- Hardcoded Music Theory
# ================================================================

# Chromatic notes in Circle of Fifths order (clockwise)
CIRCLE_MAJOR = ['C', 'G', 'D', 'A', 'E', 'B', 'F#', 'C#', 'G#', 'D#', 'A#', 'F']
CIRCLE_MINOR = ['A', 'E', 'B', 'F#', 'C#', 'G#', 'D#', 'A#', 'F', 'C', 'G', 'D']

# Relative major/minor pairs (same key signature)
RELATIVE_PAIRS = {
    'C major': 'A minor',
    'G major': 'E minor',
    'D major': 'B minor',
    'A major': 'F# minor',
    'E major': 'C# minor',
    'B major': 'G# minor',
    'F# major': 'D# minor',
    'C# major': 'A# minor',
    'G# major': 'F minor',
    'D# major': 'C minor',
    'A# major': 'G minor',
    'F major': 'D minor',
}


def get_all_24_keys():
    """Return all 24 major + minor key names."""
    keys = []
    for note in CIRCLE_MAJOR:
        keys.append(f'{note} major')
    for note in CIRCLE_MINOR:
        keys.append(f'{note} minor')
    return keys


def get_circle_of_fifths_edges():
    """
    Generate all HARMONIC_TO relationships.

    Returns a set of (key_a, key_b) tuples (bidirectional).
    Three types of harmonic compatibility:
      1. Circle of Fifths neighbors (same quality) -- 5th up/down
      2. Relative major/minor -- shared key signature
      3. Parallel major/minor -- same root note
    """
    edges = set()

    def add_edge(a, b):
        """Add bidirectional edge (store as sorted tuple to dedup)."""
        if a != b:
            edges.add(tuple(sorted([a, b])))

    # 1. Circle of Fifths -- major keys (clockwise neighbors)
    for i in range(len(CIRCLE_MAJOR)):
        current = f'{CIRCLE_MAJOR[i]} major'
        clockwise = f'{CIRCLE_MAJOR[(i + 1) % 12]} major'
        add_edge(current, clockwise)

    # 2. Circle of Fifths -- minor keys (clockwise neighbors)
    for i in range(len(CIRCLE_MINOR)):
        current = f'{CIRCLE_MINOR[i]} minor'
        clockwise = f'{CIRCLE_MINOR[(i + 1) % 12]} minor'
        add_edge(current, clockwise)

    # 3. Relative major/minor pairs
    for major_key, minor_key in RELATIVE_PAIRS.items():
        add_edge(major_key, minor_key)

    # 4. Parallel major/minor (same root note)
    for note in CIRCLE_MAJOR:
        add_edge(f'{note} major', f'{note} minor')

    return edges


class Command(BaseCommand):
    help = 'Seed Neo4j AuraDB with songs, keys, genres, and Circle of Fifths'

    def add_arguments(self, parser):
        parser.add_argument(
            '--reset',
            action='store_true',
            help='Wipe all nodes/relationships before seeding'
        )

    def handle(self, *args, **options):
        # -- Validate credentials --
        uri = settings.NEO4J_URI
        user = settings.NEO4J_USERNAME
        password = settings.NEO4J_PASSWORD

        if not uri or 'xxxxxxxx' in uri:
            raise CommandError(
                '\n+------------------------------------------------------+\n'
                '|  Neo4j AuraDB credentials not configured!             |\n'
                '|                                                       |\n'
                '|  1. Create free instance: neo4j.com/cloud/aura-free   |\n'
                '|  2. Add credentials to .env:                          |\n'
                '|     NEO4J_URI=neo4j+s://xxx.databases.neo4j.io        |\n'
                '|     NEO4J_USERNAME=neo4j                              |\n'
                '|     NEO4J_PASSWORD=your_password                      |\n'
                '+------------------------------------------------------+'
            )

        self.stdout.write(
            self.style.MIGRATE_HEADING(
                '\n[Neo4j] Graph Seed -- Building harmonic knowledge graph...\n'
            )
        )

        # -- Connect to Neo4j --
        self.stdout.write('  [CONN] Connecting to Neo4j AuraDB...')
        driver = GraphDatabase.driver(uri, auth=(user, password))

        try:
            driver.verify_connectivity()
            self.stdout.write(self.style.SUCCESS('  [OK] Connected!\n'))
        except Exception as e:
            raise CommandError(f'Failed to connect to Neo4j: {e}')

        try:
            with driver.session() as session:
                # -- Reset if requested --
                if options['reset']:
                    self.stdout.write('  [RESET] Wiping existing graph...')
                    session.run('MATCH (n) DETACH DELETE n')
                    self.stdout.write(self.style.SUCCESS('  [OK] Graph cleared\n'))

                # -- Step 1: Create Key nodes --
                self._create_key_nodes(session)

                # -- Step 2: Create Circle of Fifths relationships --
                self._create_harmonic_edges(session)

                # -- Step 3: Create Genre nodes from MoodTags --
                self._create_genre_nodes(session)

                # -- Step 4: Create Song nodes with relationships --
                self._create_song_nodes(session)

            # -- Summary --
            with driver.session() as session:
                stats = session.run(
                    '''
                    MATCH (k:Key) WITH count(k) AS keys
                    MATCH (s:Song) WITH keys, count(s) AS songs
                    MATCH (g:Genre) WITH keys, songs, count(g) AS genres
                    MATCH ()-[h:HARMONIC_TO]->() WITH keys, songs, genres, count(h) AS harmonics
                    RETURN keys, songs, genres, harmonics
                    '''
                ).single()

                self.stdout.write(
                    self.style.SUCCESS(
                        f'\n[OK] Neo4j graph seed complete!'
                        f'\n   Key nodes:        {stats["keys"]}'
                        f'\n   Song nodes:       {stats["songs"]}'
                        f'\n   Genre nodes:      {stats["genres"]}'
                        f'\n   HARMONIC_TO edges: {stats["harmonics"]}\n'
                    )
                )
        finally:
            driver.close()

    def _create_key_nodes(self, session):
        """Create all 24 major/minor Key nodes."""
        self.stdout.write('  [KEYS] Creating 24 Key nodes...')

        keys = get_all_24_keys()
        for key_name in keys:
            note, quality = key_name.rsplit(' ', 1)
            session.run(
                '''
                MERGE (k:Key {name: $name})
                SET k.note = $note, k.quality = $quality
                ''',
                name=key_name, note=note, quality=quality
            )

        self.stdout.write(self.style.SUCCESS(f'  [OK] {len(keys)} Key nodes created'))

    def _create_harmonic_edges(self, session):
        """Create Circle of Fifths HARMONIC_TO relationships."""
        self.stdout.write('  [HARMONICS] Creating Circle of Fifths edges...')

        edges = get_circle_of_fifths_edges()
        for key_a, key_b in edges:
            # Create bidirectional relationships
            session.run(
                '''
                MATCH (a:Key {name: $key_a}), (b:Key {name: $key_b})
                MERGE (a)-[:HARMONIC_TO]->(b)
                MERGE (b)-[:HARMONIC_TO]->(a)
                ''',
                key_a=key_a, key_b=key_b
            )

        self.stdout.write(
            self.style.SUCCESS(
                f'  [OK] {len(edges)} harmonic pairs ({len(edges) * 2} directed edges)'
            )
        )

    def _create_genre_nodes(self, session):
        """Create Genre nodes from Django MoodTags."""
        self.stdout.write('  [GENRES] Creating Genre nodes from MoodTags...')

        from music.models import MoodTag
        tags = MoodTag.objects.all()
        count = 0

        for tag in tags:
            session.run(
                'MERGE (g:Genre {name: $name})',
                name=tag.name
            )
            count += 1

        self.stdout.write(self.style.SUCCESS(f'  [OK] {count} Genre nodes created'))

    def _create_song_nodes(self, session):
        """Create Song nodes with IN_KEY and HAS_GENRE relationships."""
        self.stdout.write('  [SONGS] Creating Song nodes + relationships...')

        songs = Song.objects.prefetch_related('mood_tags').all()
        count = 0

        for song in songs:
            # Create Song node
            session.run(
                '''
                MERGE (s:Song {song_id: $song_id})
                SET s.title = $title,
                    s.artist = $artist,
                    s.bpm = $bpm
                ''',
                song_id=song.id,
                title=song.title,
                artist=song.artist,
                bpm=song.bpm,
            )

            # Create IN_KEY relationship if key is known
            if song.key and song.mode and song.mode != 'unknown':
                # Map Django mode to graph key quality
                quality = 'major' if song.mode == 'major' else 'minor'
                key_name = f'{song.key} {quality}'

                session.run(
                    '''
                    MATCH (s:Song {song_id: $song_id}), (k:Key {name: $key_name})
                    MERGE (s)-[:IN_KEY]->(k)
                    ''',
                    song_id=song.id, key_name=key_name
                )

            # Create HAS_GENRE relationships
            for tag in song.mood_tags.all():
                session.run(
                    '''
                    MATCH (s:Song {song_id: $song_id}), (g:Genre {name: $genre})
                    MERGE (s)-[:HAS_GENRE]->(g)
                    ''',
                    song_id=song.id, genre=tag.name
                )

            count += 1
            safe_title = f'    + {song.artist} -- {song.title}'.encode('ascii', 'replace').decode('ascii')
            self.stdout.write(safe_title)

        self.stdout.write(self.style.SUCCESS(f'  [OK] {count} Song nodes created'))
