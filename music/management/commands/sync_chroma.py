"""
ChromaDB Vector Sync — Embeds songs into a local vector store for mood search.

Usage:
    python manage.py sync_chroma
    python manage.py sync_chroma --reset   (wipe and rebuild collection)

Reads Songs + MoodTags from Django SQLite, builds descriptive text chunks,
generates embeddings via sentence-transformers (all-MiniLM-L6-v2), and upserts
into a persistent ChromaDB collection called 'song_moods'.

Idempotent: uses upsert() so re-running updates without duplicates.
"""

import chromadb
from sentence_transformers import SentenceTransformer

from django.conf import settings
from django.core.management.base import BaseCommand

from music.models import Song


class Command(BaseCommand):
    help = 'Sync Song data into ChromaDB vector store for semantic mood search'

    def add_arguments(self, parser):
        parser.add_argument(
            '--reset',
            action='store_true',
            help='Delete and recreate the collection before syncing'
        )

    def handle(self, *args, **options):
        self.stdout.write(
            self.style.MIGRATE_HEADING(
                '\n[ChromaDB] Vector Sync -- Embedding songs...\n'
            )
        )

        # -- Initialize ChromaDB persistent client --
        client = chromadb.PersistentClient(path=settings.CHROMA_PERSIST_DIR)

        if options['reset']:
            self.stdout.write('  [RESET] Clearing collection...')
            try:
                client.delete_collection(settings.CHROMA_COLLECTION_NAME)
            except ValueError:
                pass  # Collection didn't exist

        collection = client.get_or_create_collection(
            name=settings.CHROMA_COLLECTION_NAME,
            metadata={'description': 'Song mood embeddings for semantic search'}
        )

        # -- Load embedding model --
        self.stdout.write(
            f'  [MODEL] Loading: {settings.CHROMA_EMBEDDING_MODEL}'
        )
        model = SentenceTransformer(settings.CHROMA_EMBEDDING_MODEL)

        # -- Fetch all songs with tags --
        songs = Song.objects.prefetch_related('mood_tags').all()
        total = songs.count()

        if total == 0:
            self.stdout.write(
                self.style.WARNING('  [WARN] No songs in database. Run ingest_data first.')
            )
            return

        self.stdout.write(f'  [DATA] Processing {total} songs...\n')

        # -- Build documents, embeddings, metadata --
        ids = []
        documents = []
        metadatas = []

        for song in songs:
            # Build a rich text chunk for embedding
            tags = [t.name for t in song.mood_tags.all()]
            tag_str = ', '.join(tags) if tags else 'untagged'

            key_str = ''
            if song.key:
                mode_display = song.get_mode_display() if song.mode != 'unknown' else ''
                key_str = f' Key: {song.key} {mode_display}.'.strip()

            bpm_str = f' BPM: {int(song.bpm)}.' if song.bpm else ''

            doc = (
                f'Artist: {song.artist}. '
                f'Title: {song.title}. '
                f'Genre/Mood: {tag_str}.'
                f'{key_str}'
                f'{bpm_str}'
            )

            ids.append(str(song.id))
            documents.append(doc)
            metadatas.append({
                'artist': song.artist,
                'title': song.title,
                'key': song.key or '',
                'mode': song.mode or '',
                'song_id': song.id,
            })

        # -- Generate embeddings --
        self.stdout.write('  [EMBED] Generating embeddings...')
        embeddings = model.encode(documents, show_progress_bar=True).tolist()

        # -- Upsert into ChromaDB (batch for efficiency) --
        BATCH_SIZE = 100
        for i in range(0, len(ids), BATCH_SIZE):
            batch_end = min(i + BATCH_SIZE, len(ids))
            collection.upsert(
                ids=ids[i:batch_end],
                documents=documents[i:batch_end],
                embeddings=embeddings[i:batch_end],
                metadatas=metadatas[i:batch_end],
            )

        # -- Report --
        final_count = collection.count()
        self.stdout.write('')
        for doc, meta in zip(documents[:5], metadatas[:5]):
            self.stdout.write(
                f'    + {meta["artist"]} -- {meta["title"]}'
            )
        if total > 5:
            self.stdout.write(f'    ... and {total - 5} more')

        self.stdout.write(
            self.style.SUCCESS(
                f'\n[OK] ChromaDB sync complete!'
                f'\n   Collection: {settings.CHROMA_COLLECTION_NAME}'
                f'\n   Documents:  {final_count}'
                f'\n   Persisted:  {settings.CHROMA_PERSIST_DIR}\n'
            )
        )
