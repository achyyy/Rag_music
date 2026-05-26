# Harmonic Discovery Engine

An AI-powered web application that generates harmonically smooth playlists based on mood descriptions. It leverages music theory to transition between songs seamlessly and provides a "Tutor" feature to break down the theoretical structure of individual tracks.

## Core Features

- **Mood-Based Generation:** Describe a vibe (e.g., "head popping heavy metal") and let the AI extract genre tags and build a playlist.
- **Harmonic Mixing:** Uses a graph database (Neo4j) mapping the Circle of Fifths to ensure songs flow smoothly by key.
- **Music Theory Tutor:** Analyzes 30-second audio previews using Librosa to extract tempo, key, and chord progressions. Generates a dynamic SVG guitar fretboard and provides LLM-driven theoretical insights.
- **Monochrome UI:** A sleek interface with a persistent mini-player and a slide-up full player overlay.
- **YouTube Export:** One-click export of your curated harmonic slice into a continuous YouTube playlist.

## Technology Stack

### Backend
- **Django:** Core application framework and routing.
- **SQLite:** Relational data storage for song metadata.
- **ChromaDB:** Vector store for semantic similarity search on music moods/genres.
- **Neo4j:** Graph database modeling songs, genres, keys, and their harmonic relationships (Circle of Fifths).

### AI & Data Pipeline
- **LangGraph & Groq (Llama 3 70B):** Handles natural language processing, intent routing, and intelligent responses.
- **yt-dlp & FFmpeg:** Background fetching and processing of audio tracks.
- **Librosa:** Python library for advanced audio and music analysis (tempo, beat, chroma, key extraction).
- **iTunes Search API:** Fast retrieval of 30-second audio previews and high-res album artwork.

### Frontend
- **Vanilla JS, HTML5, CSS3:** Zero-dependency, lightweight, and fast client-side architecture.
- **CSS Custom Properties:** Used extensively for dynamic theming and custom UI controls (like the filled-track progress sliders).

## Setup & Installation

### 1. Clone & Navigate to Repository
```bash
git clone https://github.com/achyyy/Rag_music.git
cd "Rag music"
```

### 2. Environment Configuration
It is highly recommended to configure your environment variables before running the application. An example template is provided in the repository.

```bash
# Copy the template file to create your active .env
copy .env.example .env
```

Open `.env` in your editor and configure the required settings:
* **Groq API Key**: Essential for running the LangGraph orchestration and the Music Theory Tutor. Retrieve a free key from the [Groq Console](https://console.groq.com/).
* **Neo4j Settings**: Provide credentials for your Neo4j instance. If you are using local Neo4j Desktop or Neo4j Aura (Cloud), update the `NEO4J_URI` and password accordingly.
* **Last.fm Keys** (Optional): Register an API account on [Last.fm](https://www.last.fm/api) to populate fallback metadata.

### 3. Install Dependencies
Make sure you have a Python 3.10+ virtual environment active:

```bash
# Create a virtual environment
python -m venv .venv


# Install the required packages
pip install -r requirements.txt
```

> [!NOTE]
> The Tutor features rely on **FFmpeg** to download and transcode audio blocks behind the scenes. Ensure `ffmpeg` is installed on your system and added to your system's PATH.

### 4. Database Setup & Migrations
Initialize the relational SQLite schema and seed necessary models:

```bash
# Run Django database migrations
python manage.py migrate
```

### 5. Run the Server
Launch the local development server:

```bash
python manage.py runserver
```


