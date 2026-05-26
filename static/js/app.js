/**
 * Harmonic Discovery Engine — Frontend Controller
 * Monochrome UI: native audio, session tutor cache, YouTube export.
 */

(function () {
    'use strict';

    // ── Audio Engine ──────────────────────────────────────────
    const audio = document.getElementById('audio-engine');

    // ── DOM refs ──────────────────────────────────────────────
    const chatForm = document.getElementById('chat-form');
    const chatInput = document.getElementById('chat-input');
    const aiResponseEl = document.getElementById('ai-response');
    const sendBtn = document.getElementById('send-btn');

    const sectionHeader = document.getElementById('section-header');
    const playlistEl = document.getElementById('playlist-container');
    const emptyState = document.getElementById('empty-state');

    const sidebar = document.getElementById('sidebar');
    const sidebarToggle = document.getElementById('sidebar-toggle');
    const themeToggle = document.getElementById('theme-toggle');

    const exportBtn = document.getElementById('export-btn');

    // Mini player
    const miniPlayer = document.getElementById('mini-player');
    const miniExpandTrig = document.getElementById('mini-expand-trigger');
    const miniArt = document.getElementById('mini-art');
    const miniArtPH = document.getElementById('mini-art-placeholder');
    const miniTitle = document.getElementById('mini-title');
    const miniArtist = document.getElementById('mini-artist');
    const prevBtn = document.getElementById('prev-btn');
    const nextBtn = document.getElementById('next-btn');
    const playPauseBtn = document.getElementById('play-pause-btn');
    const progressBar = document.getElementById('progress-bar');
    const currentTimeEl = document.getElementById('current-time');
    const totalTimeEl = document.getElementById('total-time');
    const likeBtn = document.getElementById('like-btn');
    const volSlider = document.getElementById('volume-slider');
    const volIcon = document.getElementById('vol-icon');

    // Full player
    const fullPlayer = document.getElementById('full-player');
    const closeFullBtn = document.getElementById('close-full-player');
    const fullArt = document.getElementById('full-art');
    const fullArtPH = document.getElementById('full-art-placeholder');
    const fullTitle = document.getElementById('full-title');
    const fullArtist = document.getElementById('full-artist');
    const fullProgBar = document.getElementById('full-progress-bar');
    const fullCurrentTime = document.getElementById('full-current-time');
    const fullTotalTime = document.getElementById('full-total-time');
    const fullPlayPauseBtn = document.getElementById('full-play-pause-btn');
    const fullPrevBtn = document.getElementById('full-prev-btn');
    const fullNextBtn = document.getElementById('full-next-btn');
    const fullLikeBtn = document.getElementById('full-like-btn');

    // Tutor (lives in full-player right panel)
    const tutorInit = document.getElementById('tutor-init');
    const tutorBtn = document.getElementById('tutor-btn');
    const tutorLoadingEl = document.getElementById('tutor-loading');
    const tutorPanel = document.getElementById('tutor-panel');
    const tutorScale = document.getElementById('tutor-scale');
    const tutorExplain = document.getElementById('tutor-explanation');
    const tutorTips = document.getElementById('tutor-tips');
    const chordBadgesEl = document.getElementById('chord-badges');
    const fretboardEl = document.getElementById('fretboard-container');

    // ── State ────────────────────────────────────────────────
    let currentPlaylist = [];
    let currentIndex = -1;
    let isLiked = false;
    const tutorCache = {};   // { songId: tutorResponseData } — session-only

    // ── Init ─────────────────────────────────────────────────
    function init() {
        // Sidebar toggle
        sidebarToggle.addEventListener('click', () => {
            sidebar.classList.toggle('collapsed');
        });

        // Theme toggle
        themeToggle.addEventListener('click', toggleTheme);

        // Chat
        chatForm.addEventListener('submit', handleChatSubmit);

        // Mini player controls
        miniExpandTrig.addEventListener('click', openFullPlayer);
        playPauseBtn.addEventListener('click', togglePlay);
        prevBtn.addEventListener('click', prevSong);
        nextBtn.addEventListener('click', nextSong);
        progressBar.addEventListener('input', () => seekAudio(progressBar.value));
        volSlider.addEventListener('input', () => setVolume(volSlider.value));
        likeBtn.addEventListener('click', (e) => { e.stopPropagation(); toggleLike(); });

        // Full player controls
        closeFullBtn.addEventListener('click', closeFullPlayer);
        fullPlayPauseBtn.addEventListener('click', togglePlay);
        fullPrevBtn.addEventListener('click', prevSong);
        fullNextBtn.addEventListener('click', nextSong);
        fullProgBar.addEventListener('input', () => seekAudio(fullProgBar.value));
        fullLikeBtn.addEventListener('click', toggleLike);

        // Tutor
        tutorBtn.addEventListener('click', handleTutorRequest);

        // Export
        exportBtn.addEventListener('click', handleExportPlaylist);

        // Audio events
        audio.addEventListener('timeupdate', updateProgress);
        audio.addEventListener('ended', nextSong);
        audio.addEventListener('loadedmetadata', () => {
            const d = audio.duration;
            totalTimeEl.textContent = formatTime(d);
            fullTotalTime.textContent = formatTime(d);
        });
        audio.addEventListener('play', () => setPlayingUI(true));
        audio.addEventListener('pause', () => setPlayingUI(false));

        // Initial volume
        audio.volume = 0.8;
        setSliderFill(volSlider, 80);
    }

    // ── Chat & Playlist ──────────────────────────────────────
    async function handleChatSubmit(e) {
        e.preventDefault();
        const message = chatInput.value.trim();
        if (!message) return;

        chatInput.value = '';
        chatInput.disabled = true;
        sendBtn.disabled = true;
        aiResponseEl.textContent = 'Generating playlist…';

        try {
            const res = await fetch('/api/chat/', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ message })
            });
            if (!res.ok) throw new Error('API error');
            const data = await res.json();

            aiResponseEl.textContent = data.response || '';
            if (data.playlist?.length) {
                currentPlaylist = data.playlist;
                renderPlaylist(data.playlist);
                // Background prefetch YouTube IDs for export
                prefetchYouTubeIds(data.playlist);
            }
        } catch (err) {
            console.error(err);
            aiResponseEl.textContent = 'Something went wrong. Please try again.';
        } finally {
            chatInput.disabled = false;
            sendBtn.disabled = false;
            chatInput.focus();
        }
    }

    function renderPlaylist(playlist) {
        if (emptyState) emptyState.remove();
        playlistEl.innerHTML = '';
        sectionHeader.classList.remove('hidden');

        playlist.forEach((song, i) => {
            const card = document.createElement('div');
            card.className = 'song-card';
            card.dataset.index = i;

            // Album art
            const artEl = song.artwork_url
                ? `<img class="song-card-art" src="${escapeHtml(song.artwork_url)}" alt="" loading="lazy">`
                : `<div class="song-card-art-placeholder">
                       <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
                           <path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>
                       </svg>
                   </div>`;

            // Key badge if available
            const keyTag = song.key ? ` <span style="font-size:0.7rem;color:var(--text-3);font-family:var(--mono)">${song.key}</span>` : '';

            card.innerHTML = `
                ${artEl}
                <div class="song-card-info">
                    <div class="song-card-title">${escapeHtml(song.title)}${keyTag}</div>
                    <div class="song-card-artist">${escapeHtml(song.artist)}</div>
                </div>
                <button class="song-card-heart ctrl-btn" title="Like" aria-label="Like">
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z"/>
                    </svg>
                </button>
                <span class="song-card-duration">${song.preview_url ? '0:30' : '—'}</span>
            `;

            // Heart toggle on card (cosmetic only)
            card.querySelector('.song-card-heart').addEventListener('click', (e) => {
                e.stopPropagation();
                const btn = e.currentTarget;
                btn.classList.toggle('liked');
            });

            card.addEventListener('click', () => playSong(i));
            playlistEl.appendChild(card);
        });
    }

    // ── Playback ─────────────────────────────────────────────
    function playSong(index) {
        if (index < 0 || index >= currentPlaylist.length) return;
        currentIndex = index;
        const song = currentPlaylist[index];
        isLiked = false;
        syncLikeButtons();

        // Highlight active card
        document.querySelectorAll('.song-card').forEach((c, i) => {
            c.classList.toggle('active', i === index);
        });

        // Update mini player info
        miniTitle.textContent = song.title;
        miniArtist.textContent = song.artist;
        if (song.artwork_url) {
            miniArt.src = song.artwork_url;
            miniArt.style.display = 'block';
            miniArtPH.style.display = 'none';
        } else {
            miniArt.style.display = 'none';
            miniArtPH.style.display = 'flex';
        }

        // Update full player info
        fullTitle.textContent = song.title;
        fullArtist.textContent = song.artist;
        if (song.artwork_url) {
            fullArt.src = song.artwork_url;
            fullArt.style.display = 'block';
            fullArtPH.style.display = 'none';
        } else {
            fullArt.style.display = 'none';
            fullArtPH.style.display = 'flex';
        }

        // Reset tutor to initial state (new song)
        showTutorState('init');

        // Load audio
        audio.pause();
        progressBar.value = 0;
        fullProgBar.value = 0;
        setSliderFill(progressBar, 0);
        setSliderFill(fullProgBar, 0);
        currentTimeEl.textContent = '0:00';
        fullCurrentTime.textContent = '0:00';

        if (song.preview_url) {
            audio.src = song.preview_url;
            audio.play().catch(() => { /* autoplay blocked — user can press play */ });
        } else {
            audio.removeAttribute('src');
            totalTimeEl.textContent = '—';
            fullTotalTime.textContent = '—';
        }
    }

    function togglePlay() {
        if (!audio.src || audio.src === window.location.href) return;
        if (audio.paused) {
            audio.play().catch(console.warn);
        } else {
            audio.pause();
        }
    }

    function prevSong() {
        if (currentIndex <= 0) return;
        playSong(currentIndex - 1);
    }

    function nextSong() {
        if (currentIndex < currentPlaylist.length - 1) {
            playSong(currentIndex + 1);
        } else {
            audio.pause();
            setPlayingUI(false);
        }
    }

    function seekAudio(val) {
        const pct = parseFloat(val) / 100;
        if (isFinite(audio.duration)) {
            audio.currentTime = pct * audio.duration;
        }
        setSliderFill(progressBar, val);
        setSliderFill(fullProgBar, val);
        // Keep both sliders in sync
        progressBar.value = val;
        fullProgBar.value = val;
    }

    function setVolume(val) {
        audio.volume = val / 100;
        setSliderFill(volSlider, val);
        // Update icon
        if (val == 0) {
            volIcon.innerHTML = '<path d="M16.5 12A4.5 4.5 0 0 0 14 7.97v2.21l2.45 2.45c.03-.2.05-.41.05-.63zm2.5 0c0 .94-.2 1.82-.54 2.64l1.51 1.51A8.796 8.796 0 0 0 21 12c0-4.28-2.99-7.86-7-8.77v2.06c2.89.86 5 3.54 5 6.71zM4.27 3L3 4.27 7.73 9H3v6h4l5 5v-6.73l4.25 4.25c-.67.52-1.42.93-2.25 1.18v2.06A8.99 8.99 0 0 0 17.73 18L19 19.27 20.27 18 5.27 3 4.27zM12 4L9.91 6.09 12 8.18V4z"/>';
        } else if (val < 50) {
            volIcon.innerHTML = '<path d="M3 9v6h4l5 5V4L7 9H3zm10.5 3c0-1.77-1.02-3.29-2.5-4.03v8.05c1.48-.73 2.5-2.25 2.5-4.02z"/>';
        } else {
            volIcon.innerHTML = '<path d="M3 9v6h4l5 5V4L7 9H3zm13.5 3c0-1.77-1.02-3.29-2.5-4.03v8.05c1.48-.73 2.5-2.25 2.5-4.02zM14 3.23v2.06c2.89.86 5 3.54 5 6.71s-2.11 5.85-5 6.71v2.06c4.01-.91 7-4.49 7-8.77s-2.99-7.86-7-8.77z"/>';
        }
    }

    function updateProgress() {
        if (!isFinite(audio.duration) || audio.duration === 0) return;
        const pct = (audio.currentTime / audio.duration) * 100;
        progressBar.value = pct;
        fullProgBar.value = pct;
        setSliderFill(progressBar, pct);
        setSliderFill(fullProgBar, pct);
        currentTimeEl.textContent = formatTime(audio.currentTime);
        fullCurrentTime.textContent = formatTime(audio.currentTime);
    }

    function setPlayingUI(playing) {
        // Mini player icons
        playPauseBtn.querySelector('.icon-play').classList.toggle('hidden', playing);
        playPauseBtn.querySelector('.icon-pause').classList.toggle('hidden', !playing);
        // Full player icons
        fullPlayPauseBtn.querySelector('.icon-play').classList.toggle('hidden', playing);
        fullPlayPauseBtn.querySelector('.icon-pause').classList.toggle('hidden', !playing);
    }

    // ── Full Player ──────────────────────────────────────────
    function openFullPlayer() {
        if (currentIndex === -1) return; // Nothing playing
        fullPlayer.classList.add('open');
    }

    function closeFullPlayer() {
        fullPlayer.classList.remove('open');
    }

    // ── Like (cosmetic) ──────────────────────────────────────
    function toggleLike() {
        isLiked = !isLiked;
        syncLikeButtons();
    }

    function syncLikeButtons() {
        [likeBtn, fullLikeBtn].forEach(btn => {
            btn.classList.toggle('liked', isLiked);
            btn.querySelector('.icon-heart-empty').classList.toggle('hidden', isLiked);
            btn.querySelector('.icon-heart-filled').classList.toggle('hidden', !isLiked);
        });
    }

    // ── Tutor ────────────────────────────────────────────────
    function showTutorState(state) {
        tutorInit.classList.toggle('hidden', state !== 'init');
        tutorLoadingEl.classList.toggle('hidden', state !== 'loading');
        tutorPanel.classList.toggle('hidden', state !== 'results');
    }

    async function handleTutorRequest() {
        if (currentIndex === -1) return;
        const song = currentPlaylist[currentIndex];
        const songId = song.id;

        // Cache hit — render instantly
        if (tutorCache[songId]) {
            renderTutorData(tutorCache[songId]);
            showTutorState('results');
            return;
        }

        showTutorState('loading');

        try {
            const res = await fetch('/api/tutor/', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ song_id: songId })
            });
            if (!res.ok) throw new Error('API error');
            const data = await res.json();

            // Cache + update song's youtube_url for export
            tutorCache[songId] = data;
            if (data.song_context?.youtube_url) {
                song.youtube_url = data.song_context.youtube_url;
            }

            renderTutorData(data);
            showTutorState('results');

        } catch (err) {
            console.error(err);
            showTutorState('init');
            alert('Could not analyze this track. Try another.');
        }
    }

    function renderTutorData(data) {
        tutorScale.textContent = data.tutor_data?.suggested_scale || '—';
        tutorExplain.textContent = data.tutor_data?.explanation || data.response || '—';
        tutorTips.textContent = data.tutor_data?.practice_tips || '—';

        if (data.svg_data) fretboardEl.innerHTML = data.svg_data;

        if (data.song_context?.chord_progression?.length) {
            chordBadgesEl.innerHTML = data.song_context.chord_progression
                .map(c => `<div class="chord-badge">${escapeHtml(c)}</div>`)
                .join('');
        }
    }

    // ── Export to YouTube ────────────────────────────────────
    function handleExportPlaylist() {
        if (!currentPlaylist.length) { alert('Generate a playlist first!'); return; }

        const ids = currentPlaylist
            .map(s => s.youtube_url ? extractVideoId(s.youtube_url) : null)
            .filter(Boolean);

        if (!ids.length) {
            alert(
                'No YouTube IDs cached yet.\n\n' +
                'Tip: open the full player and click "Ask the Tutor" on a few songs — ' +
                'it fetches their YouTube IDs automatically.'
            );
            return;
        }
        window.open(
            `https://www.youtube.com/watch_videos?video_ids=${ids.join(',')}`,
            '_blank',
            'noopener,noreferrer'
        );
    }

    // ── Background YouTube ID prefetch ───────────────────────
    async function prefetchYouTubeIds(playlist) {
        for (const song of playlist) {
            if (song.youtube_url) continue;
            try {
                const res = await fetch('/api/get-yt-url/', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ song_id: song.id })
                });
                const d = await res.json();
                if (d.youtube_url) song.youtube_url = d.youtube_url;
            } catch (_) { /* silently skip */ }
        }
    }

    // ── Theme Toggle ─────────────────────────────────────────
    function toggleTheme() {
        const root = document.documentElement;
        root.classList.toggle('theme-light');
        const isLight = root.classList.contains('theme-light');

        // Swap icon between moon and sun
        const icon = themeToggle.querySelector('svg');
        if (isLight) {
            // Sun icon
            icon.innerHTML = '<circle cx="12" cy="12" r="5"></circle><line x1="12" y1="1" x2="12" y2="3"></line><line x1="12" y1="21" x2="12" y2="23"></line><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"></line><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"></line><line x1="1" y1="12" x2="3" y2="12"></line><line x1="21" y1="12" x2="23" y2="12"></line><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"></line><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"></line>';
        } else {
            // Moon icon
            icon.innerHTML = '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"></path>';
        }
    }

    // ── Helpers ──────────────────────────────────────────────
    /**
     * Update a range slider's fill via CSS custom property.
     * Enables the filled-track visual (filled portion = white, empty = dimmed).
     */
    function setSliderFill(el, pct) {
        el.style.setProperty('--pct', `${parseFloat(pct)}%`);
    }

    function formatTime(secs) {
        if (!isFinite(secs)) return '0:00';
        const m = Math.floor(secs / 60);
        const s = Math.floor(secs % 60).toString().padStart(2, '0');
        return `${m}:${s}`;
    }

    /** Bulletproof YouTube video ID extraction from any YouTube URL format. */
    function extractVideoId(url) {
        if (!url) return null;
        const m = url.match(
            /(?:youtu\.be\/|youtube\.com\/(?:watch\?(?:.*&)?v=|embed\/|shorts\/|v\/))([A-Za-z0-9_-]{11})/
        );
        return m ? m[1] : null;
    }

    function escapeHtml(str) {
        if (!str) return '';
        const d = document.createElement('div');
        d.textContent = str;
        return d.innerHTML;
    }

    document.addEventListener('DOMContentLoaded', init);
})();
