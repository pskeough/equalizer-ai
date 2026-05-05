document.addEventListener('DOMContentLoaded', () => {
    console.log("Main DOMContentLoaded started");
    // --- Global State ---
    let statusInterval;
    let queueInterval;
    let isUserSeeking = false;
    let currentTrackUri = null;
    let currentTrackId = null;

    // Playlist Selection Mode State
    let playlistSelectionMode = false;
    let selectedPlaylists = new Set();
    let currentPlaylistId = null; // For single playlist processing

    // EQ State Management
    let savedEQValues = {
        bass: 0,
        low_mid: 0,
        mid: 0,
        high_mid: 0,
        treble: 0
    };
    let currentEQValues = {
        bass: 0,
        low_mid: 0,
        mid: 0,
        high_mid: 0,
        treble: 0
    };

    // --- Element Cache ---
    const elements = {
        // Sidebar
        sidebar: document.getElementById('sidebar'),
        hamburgerBtn: document.getElementById('hamburger-btn'),

        // Navigation
        navOrchestrator: document.getElementById('nav-orchestrator'),
        navLibrary: document.getElementById('nav-library'),
        navProfile: document.getElementById('nav-profile'),
        navSettings: document.getElementById('nav-settings'),

        // Views
        orchestratorView: document.getElementById('orchestrator-view'),
        libraryView: document.getElementById('library-view'),
        chatView: document.getElementById('chat-view'),

        // Orchestrator View
        startBtn: document.getElementById('start-orchestrator-btn'),
        stopBtn: document.getElementById('stop-orchestrator-btn'),
        albumArt: document.getElementById('album-art'),
        trackName: document.getElementById('track-name'),
        trackArtist: document.getElementById('track-artist'),

        // Player Controls
        progressSlider: document.getElementById('progress-slider'),
        timeCurrent: document.getElementById('time-current'),
        timeTotal: document.getElementById('time-total'),
        playPauseBtn: document.getElementById('play-pause-btn'),
        shuffleBtn: document.getElementById('shuffle-btn'),
        prevBtn: document.getElementById('prev-btn'),
        nextBtn: document.getElementById('next-btn'),
        loopBtn: document.getElementById('loop-btn'),

        // Modals
        archivistModal: document.getElementById('archivist-modal'),
        generatorModal: document.getElementById('generator-modal'),
        profileModal: document.getElementById('profile-modal'),
        settingsModal: document.getElementById('settings-modal'),

        // Library View Elements
        libraryPlaylistSection: document.getElementById('library-playlist-section'),
        libraryDetailSection: document.getElementById('library-detail-section'),
        libraryBackBtn: document.getElementById('library-back-btn'),
        processPlaylistsBtn: document.getElementById('process-playlists-btn'),
        confirmProcessBtn: document.getElementById('confirm-process-btn'),
        cancelProcessBtn: document.getElementById('cancel-process-btn'),
        processSinglePlaylistBtn: document.getElementById('process-single-playlist-btn'),

        // Notification
        notificationToast: document.getElementById('notification-toast'),
        notificationMessage: document.getElementById('notification-message'),

        // Archivist Content
        playlistList: document.getElementById('playlist-list'),
        refreshPlaylistsBtn: document.getElementById('refresh-playlists-btn'),

        // Generator Content
        generatorStats: document.getElementById('generator-stats'),
        runGeneratorBtn: document.getElementById('run-generator-btn'),

        // Settings Elements
        authStatusText: document.getElementById('auth-status-text'),
        reauthenticateBtn: document.getElementById('reauthenticate-btn'),

        // Chat Elements
        navChat: document.getElementById('nav-chat'),
        chatMessages: document.getElementById('chat-messages'),
        chatInput: document.getElementById('chat-input'),
        chatSendBtn: document.getElementById('chat-send-btn'),
        clearChatBtn: document.getElementById('clear-chat-btn'),
        chatModeRadios: document.querySelectorAll('input[name="chat-mode"]'),

        // EQ Elements
        saveEqBtn: document.getElementById('save-eq-btn'),
        eqValueInputs: document.querySelectorAll('.eq-value-input')
    };

    // --- Handlers ---
    const handlers = {
        // Navigation
        togglePlaylistSelection: (playlistId) => {
            const card = document.querySelector(`.playlist-card[data-id="${playlistId}"]`);
            if (card) {
                if (selectedPlaylists.has(playlistId)) {
                    selectedPlaylists.delete(playlistId);
                    card.classList.remove('selected');
                } else {
                    selectedPlaylists.add(playlistId);
                    card.classList.add('selected');
                }
                // Update process button state
                const count = selectedPlaylists.size;
                if (elements.confirmProcessBtn) {
                    elements.confirmProcessBtn.textContent = `✓ Process ${count} Playlists`;
                    elements.confirmProcessBtn.disabled = count === 0;
                }
            }
        },

        openPlaylistDetail: async (playlistId) => {
            if (!elements.libraryDetailSection || !elements.libraryPlaylistSection) return;

            // Show loading state & hide/show appropriate UI elements
            elements.libraryPlaylistSection.style.display = 'none';
            elements.libraryDetailSection.style.display = 'block';
            if (elements.libraryBackBtn) elements.libraryBackBtn.style.display = 'block';
            if (elements.processPlaylistsBtn) elements.processPlaylistsBtn.style.display = 'none';

            currentPlaylistId = playlistId;

            try {
                const response = await fetch(`/api/playlist/${playlistId}/tracks`);
                const data = await response.json();

                if (data.success && data.playlist) {
                    const pl = data.playlist;
                    // Update header
                    document.getElementById('playlist-detail-name').textContent = pl.playlist_name || 'Unknown Playlist';
                    document.getElementById('playlist-detail-track-count').textContent = `${pl.tracks ? pl.tracks.length : 0} tracks`;
                    const coverImg = document.getElementById('playlist-detail-cover');
                    if (coverImg && pl.playlist_image_url) {
                        coverImg.src = pl.playlist_image_url;
                        coverImg.style.display = 'block';
                    } else if (coverImg) {
                        coverImg.style.display = 'none';
                    }

                    // Render tracks with album art
                    const trackList = document.getElementById('playlist-track-list');
                    if (trackList && pl.tracks) {
                        trackList.innerHTML = pl.tracks.map((t, idx) => {
                            const trackUri = t.track_uri || t.uri || '';
                            const albumArtHtml = t.album_art_url
                                ? `<img src="${t.album_art_url}" alt="${t.album || 'Album'}" class="track-album-art">`
                                : '';
                            return `
                            <div class="track-item">
                                <span class="track-number">${idx + 1}</span>
                                <div class="track-info">
                                    <div class="track-name">${t.name}</div>
                                    <div class="track-artist">${t.artist}</div>
                                </div>
                                <div class="track-actions">
                                    <button class="track-play-btn" data-uri="${trackUri}" title="Play now">▶</button>
                                    <button class="track-queue-btn" data-uri="${trackUri}" title="Add to queue">+</button>
                                </div>
                                ${albumArtHtml}
                            </div>
                            `;
                        }).join('');
                    }
                }
            } catch (e) {
                console.error('Failed to load playlist details', e);
                ui.showNotification('Failed to load playlist', 'error');
            }
        },

        closePlaylistDetail: () => {
            if (!elements.libraryDetailSection || !elements.libraryPlaylistSection) return;

            // Hide detail view and show playlist grid
            elements.libraryDetailSection.style.display = 'none';
            elements.libraryPlaylistSection.style.display = 'block';
            if (elements.libraryBackBtn) elements.libraryBackBtn.style.display = 'none';
            if (elements.processPlaylistsBtn) elements.processPlaylistsBtn.style.display = 'block';

            currentPlaylistId = null;
        },

        // Chat
        sendChatMessage: async () => {
            const message = elements.chatInput.value.trim();
            if (!message) return;

            // Get mode first to use for loading state
            const mode = document.querySelector('input[name="chat-mode"]:checked')?.value || 'general';

            // Add user message
            ui.addChatMessage(message, 'user');
            elements.chatInput.value = '';

            // Show typing/loading state
            if (elements.chatTypingIndicator) {
                elements.chatTypingIndicator.style.display = 'block';
                // Update text if it's a playlist request
                const loadingText = elements.chatTypingIndicator.querySelector('.typing-text');
                if (loadingText) {
                    if (mode === 'playlist') {
                        loadingText.textContent = "Curating your playlist...";
                    } else {
                        loadingText.textContent = "AI is thinking...";
                    }
                }
            }

            try {
                const response = await fetch('/api/chat', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ message, mode })
                });
                const data = await response.json();

                if (elements.chatTypingIndicator) elements.chatTypingIndicator.style.display = 'none';

                if (data.success) {
                    // Pass metadata to render playlist drafts
                    // Also pass recommended songs if available
                    const meta = data.metadata || {};
                    if (data.songs) {
                        meta.recommended_songs = data.songs;
                    }
                    ui.addChatMessage(data.response_text, 'ai', meta);

                    // Allow session ID updates
                    if (data.session_id) {
                        // Store session ID if needed globally, currently handled via closures/metadata
                    }
                } else {
                    ui.addChatMessage('Error: ' + data.message, 'error');
                }
            } catch (e) {
                if (elements.chatTypingIndicator) elements.chatTypingIndicator.style.display = 'none';
                console.error("Chat error", e);
                ui.addChatMessage('Network error', 'error');
            }
        },

        clearChat: () => {
            if (elements.chatMessages) elements.chatMessages.innerHTML = '';
        },

        handleChatModeChange: (mode) => {
            console.log('Chat mode:', mode);
        },

        // Playback Controls
        togglePlayPause: async () => {
            const isPlaying = elements.playPauseBtn.classList.contains('playing');
            const endpoint = isPlaying ? '/api/player/pause' : '/api/player/play';
            try {
                await fetch(endpoint, { method: 'POST' });
                pollStatusAndLogs(); // Update UI immediately
            } catch (e) {
                console.error("Playback toggle failed", e);
            }
        },

        nextTrack: async () => {
            try {
                await fetch('/api/player/next', { method: 'POST' });
                pollStatusAndLogs();
            } catch (e) { console.error("Next track failed", e); }
        },

        prevTrack: async () => {
            try {
                await fetch('/api/player/previous', { method: 'POST' });
                pollStatusAndLogs();
            } catch (e) { console.error("Prev track failed", e); }
        },

        toggleShuffle: async () => {
            try {
                await fetch('/api/player/shuffle', { method: 'POST' });
                pollStatusAndLogs();
            } catch (e) { console.error("Shuffle toggle failed", e); }
        },

        toggleRepeat: async () => {
            try {
                await fetch('/api/player/repeat', { method: 'POST' });
                pollStatusAndLogs();
            } catch (e) { console.error("Repeat toggle failed", e); }
        },

        seekTrack: async (e) => {
            if (!currentTrackId) return;
            // Optimistic update
            const percent = parseInt(e.target.value);
            const duration = parseInt(elements.progressSlider.max);
            // If slider max isn't set correct in MS yet, we might need state. 
            // But usually pollStatus sets it. Assuming max is set to duration_ms or 100

            // Actually, best to use the total duration from state if possible, 
            // but let's rely on the element state for now as it syncs with poll
            // Wait, poll updates slider.value. 

            // We need to know duration. 
            // Let's defer actual logic to the event listener which has access to element context
        },

        // Helper for seek
        performSeek: async (position_ms) => {
            try {
                await fetch('/api/player/seek', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ position_ms })
                });
            } catch (e) { console.error("Seek failed", e); }
        },

        playTrack: (e) => {
            // Existing playlist playback logic stub - kept for now as backend 
            // support for specific track/context play might need more arguments
            const btn = e.target.closest('.track-play-btn');
            if (btn) {
                console.log('Play track requested:', btn.dataset.uri);
                ui.showNotification('Direct track selection not fully wired', 'info');
            }
        },

        queueTrack: (e) => {
            console.log('Queue track requested');
        },

        playSongFromChat: async (uri, name, artist) => {
            console.log('Play from chat:', name);
            try {
                const response = await fetch('/api/player/play', {
                    method: 'PUT',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ uri })
                });
                const data = await response.json();
                if (data.success) {
                    ui.showNotification(`Playing ${name}`, 'success');
                } else {
                    ui.showNotification('Failed to play song', 'error');
                }
            } catch (e) {
                console.error(e);
                ui.showNotification('Error playing song', 'error');
            }
        },

        queueSongFromChat: async (uri, name, artist) => {
            console.log('Queue from chat:', name);
            try {
                const response = await fetch('/api/player/queue', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ uri })
                });
                const data = await response.json();
                if (data.success) {
                    ui.showNotification(`Queued ${name}`, 'success');
                } else {
                    ui.showNotification('Failed to queue song', 'error');
                }
            } catch (e) {
                console.error(e);
                ui.showNotification('Error queuing song', 'error');
            }
        },

        saveGeneratedPlaylist: () => {
            console.log('Save playlist requested');
        },

        // EQ
        handleEQInputChange: (e) => {
            const input = e.target;
            const val = parseFloat(input.value);
            // Logic to update EQ visualizer or state would go here
        },

        handleEQBarDragStart: (e) => {
            // Drag logic stub
        },

        saveEQProfile: async () => {
            // Save logic stub
            ui.showNotification('EQ Save Stub', 'info');
        },
        // Playlist Confirmation
        confirmPlaylistCreation: async (sessionId, btnElement) => {
            btnElement.disabled = true;
            btnElement.textContent = "Saving...";

            try {
                const response = await fetch('/api/playlist/confirm', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ session_id: sessionId })
                });
                const data = await response.json();

                if (data.success) {
                    btnElement.textContent = "Saved! ✓";
                    btnElement.classList.add('success');
                    ui.addChatMessage(`Playlist saved successfully! [Open in Spotify](${data.playlist_url})`, 'ai');
                } else {
                    btnElement.textContent = "Failed";
                    btnElement.disabled = false;
                    ui.showNotification(data.message, 'error');
                }
            } catch (e) {
                console.error("Confirm playlist failed", e);
                btnElement.textContent = "Error";
                btnElement.disabled = false;
            }
        },

        loadLibraryPlaylists: async () => {
            const playlistGrid = document.getElementById('playlist-grid');
            if (!playlistGrid) return;

            try {
                playlistGrid.innerHTML = '<p>Loading playlists...</p>';

                const response = await fetch('/api/library/playlists');
                const data = await response.json();

                if (data.success && data.playlists) {
                    handlers.renderPlaylistGrid(data.playlists);
                } else {
                    playlistGrid.innerHTML = '<p class="error-message">Failed to load playlists. Please try again.</p>';
                    ui.showNotification(data.message || 'Failed to load playlists', 'error');
                }
            } catch (e) {
                console.error("Failed to load library playlists", e);
                playlistGrid.innerHTML = '<p class="error-message">Error loading playlists. Please check your connection.</p>';
                ui.showNotification('Error loading playlists', 'error');
            }
        },

        renderPlaylistGrid: (playlists) => {
            const playlistGrid = document.getElementById('playlist-grid');
            if (!playlistGrid) return;

            if (!playlists || playlists.length === 0) {
                playlistGrid.innerHTML = '<p>No playlists found. Create one on Spotify!</p>';
                return;
            }

            playlistGrid.innerHTML = playlists.map(playlist => {
                const trackCount = playlist.tracks || 0;
                const coverImg = playlist.image_url
                    ? `<img src="${playlist.image_url}" alt="${playlist.name}" class="playlist-cover">`
                    : '<div class="playlist-cover playlist-cover-placeholder"></div>';

                return `
                    <div class="playlist-card" data-playlist-id="${playlist.id}" onclick="handlers.openPlaylistDetail('${playlist.id}')">
                        ${coverImg}
                        <h3 class="playlist-title">${playlist.name}</h3>
                        <p class="playlist-info">${trackCount} track${trackCount !== 1 ? 's' : ''}</p>
                    </div>
                `;
            }).join('');
        }
    };

    // --- UI Helpers ---
    const ui = {
        showNotification: (msg, type = 'info') => {
            if (elements.notificationToast && elements.notificationMessage) {
                elements.notificationMessage.textContent = msg;
                elements.notificationToast.style.display = 'block';
                elements.notificationToast.className = `notification-toast ${type}`;
                setTimeout(() => elements.notificationToast.style.display = 'none', 3000);
            }
        },
        addChatMessage: (text, sender, metadata = {}) => {
            if (!elements.chatMessages) return;
            const div = document.createElement('div');
            div.className = `chat-message ${sender}-message`;

            let contentHtml = `<div class="message-text">${marked.parse(text || '')}</div>`;

            // Render Playlist Draft
            if (metadata && metadata.is_draft && metadata.playlist_tracks) {
                const tracks = metadata.playlist_tracks;
                const trackListHtml = tracks.map((t, i) => `
                    <div class="draft-track-item">
                        <span class="draft-track-num">${i + 1}.</span>
                        <div class="draft-track-info">
                            <span class="draft-track-name">${t.name}</span>
                            <span class="draft-track-artist">${t.artist}</span>
                        </div>
                    </div>
                `).join('');

                contentHtml += `
                    <div class="playlist-draft-card">
                        <div class="draft-header">
                            <span class="draft-badge">DRAFT PLAYLIST</span>
                            <span class="draft-count">${tracks.length} Tracks</span>
                        </div>
                        <div class="draft-track-list">
                            ${trackListHtml}
                        </div>
                        <div class="draft-actions">
                             <input type="text" class="refine-input" placeholder="Refine (e.g., 'remove slow songs')..." 
                                onkeydown="if(event.key==='Enter') { 
                                    document.getElementById('chat-input').value = this.value; 
                                    document.getElementById('chat-send-btn').click(); 
                                    this.value='';
                                }">
                            <button class="save-draft-btn" onclick="window.handlers.confirmPlaylistCreation('${metadata.session_id || ''}', this)">
                                Save to Spotify
                            </button>
                        </div>
                    </div>
                `;
            }

            // Render Recommended Songs Card
            if (metadata && metadata.recommended_songs && metadata.recommended_songs.length > 0) {
                const songs = metadata.recommended_songs;
                const songListHtml = songs.map(s => {
                    // Escape names for JS strings
                    const safeName = (s.name || '').replace(/'/g, "\\'");
                    const safeArtist = (s.artist || '').replace(/'/g, "\\'");
                    const uri = s.uri || '';
                    const imgUrl = s.image_url || ''; // Fallback to placeholder in CSS if empty or valid URL

                    const imgTag = imgUrl
                        ? `<img src="${imgUrl}" class="rec-song-art" alt="${s.name}">`
                        : `<div class="rec-song-art" style="display:flex;align-items:center;justify-content:center;">🎵</div>`;

                    return `
            <div class="rec-song-item">
                ${imgTag}
                <div class="rec-song-info">
                    <div class="rec-song-title">${s.name}</div>
                    <div class="rec-song-meta">${s.artist} • ${s.album || 'Unknown Album'}</div>
                </div>
                <div class="rec-actions">
                    <button class="rec-btn play-btn" onclick="window.handlers.playSongFromChat('${uri}', '${safeName}', '${safeArtist}')" title="Play Now">
                        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="18" height="18" class="rec-icon" fill="currentColor"><path d="M8 5v14l11-7z"/></svg>
                    </button>
                    <button class="rec-btn queue-btn" onclick="window.handlers.queueSongFromChat('${uri}', '${safeName}', '${safeArtist}')" title="Add to Queue">
                        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="18" height="18" class="rec-icon" fill="currentColor"><path d="M14 10H2v2h12v-2zm0-4H2v2h12V6zm4 8v-4h-2v4h-4v2h4v4h2v-4h4v-2h-4zM2 16h8v-2H2v2z"/></svg>
                    </button>
                </div>
            </div>`;
                }).join('');

                contentHtml += `
            <div class="recommendation-card">
                <div class="rec-header">
                    <span class="rec-title">Recommended</span>
                    <span class="rec-count">${songs.length} Songs</span>
                </div>
                <div class="rec-song-list">
                    ${songListHtml}
                </div>
            </div>
        `;
            }

            div.innerHTML = `<div class="message-bubble">${contentHtml}</div>`;
            elements.chatMessages.appendChild(div);
            elements.chatMessages.scrollTop = elements.chatMessages.scrollHeight;
        }
    };

    // Expose handlers globally for inline onclicks
    window.handlers = handlers;

    // --- Event Listeners Wrapper ---
    function setupEventListeners() {

        // --- Sidebar Navigation ---
        if (elements.hamburgerBtn && elements.sidebar) {
            elements.hamburgerBtn.addEventListener('click', () => {
                elements.sidebar.classList.toggle('collapsed');
                document.body.classList.toggle('sidebar-collapsed');
            });
        }

        document.querySelectorAll('.nav-button').forEach(btn => {
            btn.addEventListener('click', () => {
                const targetId = btn.id.replace('nav-', '');

                // Update active nav state
                document.querySelectorAll('.nav-button').forEach(b => b.classList.remove('active'));
                btn.classList.add('active');

                // Hide all views first
                if (elements.orchestratorView) elements.orchestratorView.style.display = 'none';
                if (elements.libraryView) elements.libraryView.style.display = 'none';
                if (elements.chatView) {
                    elements.chatView.style.display = 'none';
                    elements.chatView.classList.remove('active');
                }
                const profileView = document.getElementById('profile-view');
                if (profileView) profileView.style.display = 'none';

                // Show target view
                if (targetId === 'orchestrator') {
                    if (elements.orchestratorView) elements.orchestratorView.style.display = 'block';
                } else if (targetId === 'library') {
                    if (elements.libraryView) {
                        elements.libraryView.style.display = 'block';
                        // Load playlists when library view is shown
                        handlers.loadLibraryPlaylists();
                    }
                } else if (targetId === 'chat') {
                    // Chat uses flex
                    if (elements.chatView) {
                        elements.chatView.style.display = 'flex';
                        elements.chatView.classList.add('active');
                    }
                } else if (targetId === 'profile') {
                    if (profileView) profileView.style.display = 'block';
                }
            });
        });

        // --- Library Back Button ---
        if (elements.libraryBackBtn) {
            elements.libraryBackBtn.addEventListener('click', () => {
                handlers.closePlaylistDetail();
            });
        }

        // --- Process Single Playlist Button ---
        if (elements.processSinglePlaylistBtn) {
            elements.processSinglePlaylistBtn.addEventListener('click', async () => {
                if (!currentPlaylistId) {
                    ui.showNotification('No playlist selected', 'error');
                    return;
                }

                const btn = elements.processSinglePlaylistBtn;
                const originalText = btn.textContent;
                btn.textContent = '⚙️ Processing...';
                btn.disabled = true;

                try {
                    const response = await fetch('/api/process/playlists', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ playlist_ids: [currentPlaylistId] })
                    });
                    const data = await response.json();

                    if (data.success) {
                        ui.showNotification('Playlist processing started! Check Orchestrator view for progress.', 'success');
                        btn.textContent = '✓ Processing Started';
                        setTimeout(() => {
                            btn.textContent = originalText;
                            btn.disabled = false;
                        }, 3000);
                    } else {
                        ui.showNotification(data.message || 'Failed to start processing', 'error');
                        btn.textContent = originalText;
                        btn.disabled = false;
                    }
                } catch (e) {
                    console.error('Failed to process playlist', e);
                    ui.showNotification('Error processing playlist', 'error');
                    btn.textContent = originalText;
                    btn.disabled = false;
                }
            });
        }

        // --- Orchestrator Controls ---
        if (elements.startBtn) {
            elements.startBtn.addEventListener('click', async () => {
                try {
                    console.log("Starting orchestrator...");
                    await fetch('/api/orchestrator/start', { method: 'POST' });
                    // Immediate poll to update UI
                    setTimeout(pollStatusAndLogs, 500);
                } catch (e) {
                    console.error("Failed to start orchestrator", e);
                }
            });
        }

        if (elements.stopBtn) {
            elements.stopBtn.addEventListener('click', async () => {
                try {
                    console.log("Stopping orchestrator...");
                    await fetch('/api/orchestrator/stop', { method: 'POST' });
                    setTimeout(pollStatusAndLogs, 500);
                } catch (e) {
                    console.error("Failed to stop orchestrator", e);
                }
            });
        }

        // --- Profile Tabs ---
        document.querySelectorAll('.tab-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                const tabId = btn.dataset.tab;

                // Update buttons
                document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
                btn.classList.add('active');

                // Update content
                document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
                const content = document.getElementById(`tab-${tabId}`);
                if (content) content.classList.add('active');
            });
        });

        // Playlist List Click Handler
        if (elements.playlistList) {
            elements.playlistList.addEventListener('click', (e) => {
                const item = e.target.closest('.playlist-item');
                if (item) {
                    const playlistId = item.dataset.id;
                    if (playlistSelectionMode) {
                        // In selection mode, toggle selection
                        handlers.togglePlaylistSelection(playlistId);
                    } else {
                        // Normal mode, open playlist detail
                        handlers.openPlaylistDetail(playlistId);
                    }
                }
            });
        }

        // Track actions (event delegation)
        const trackList = document.getElementById('playlist-track-list');
        if (trackList) {
            trackList.addEventListener('click', (e) => {
                if (e.target.classList.contains('track-play-btn')) {
                    handlers.playTrack(e);
                } else if (e.target.classList.contains('track-queue-btn')) {
                    handlers.queueTrack(e);
                }
            });
        }

        // AI Tags expand/collapse
        const aiTagsExpandBtn = document.getElementById('ai-tags-expand-btn');
        if (aiTagsExpandBtn) {
            aiTagsExpandBtn.addEventListener('click', () => {
                const aiTags = document.getElementById('ai-tags');
                if (aiTags) {
                    const isExpanded = aiTags.classList.toggle('expanded');
                    aiTagsExpandBtn.textContent = isExpanded ? 'Show Less' : 'Show More';
                }
            });
        }

        // Chat actions
        if (elements.chatSendBtn) {
            elements.chatSendBtn.addEventListener('click', handlers.sendChatMessage);
        }
        if (elements.chatInput) {
            elements.chatInput.addEventListener('keypress', (e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault();
                    handlers.sendChatMessage();
                }
            });
        }
        if (elements.clearChatBtn) {
            elements.clearChatBtn.addEventListener('click', handlers.clearChat);
        }
        if (elements.chatModeRadios) {
            elements.chatModeRadios.forEach(radio => {
                radio.addEventListener('change', (e) => {
                    if (e.target.checked) {
                        handlers.handleChatModeChange(e.target.value);
                    }
                });
            });
        }

        // Song link interaction (click = queue, double-click = play)
        let clickTimer = null;
        if (elements.chatMessages) {
            elements.chatMessages.addEventListener('click', (e) => {
                if (e.target.classList.contains('song-link')) {
                    const uri = e.target.dataset.uri;
                    const name = e.target.dataset.name;
                    const artist = e.target.dataset.artist;

                    if (clickTimer) {
                        // Double click detected
                        clearTimeout(clickTimer);
                        clickTimer = null;
                        handlers.playSongFromChat(uri, name, artist);
                    } else {
                        // Single click - wait to see if double click follows
                        clickTimer = setTimeout(() => {
                            handlers.queueSongFromChat(uri, name, artist);
                            clickTimer = null;
                        }, 300);
                    }
                }
            });
        }

        // --- Player Controls ---
        if (elements.playPauseBtn) elements.playPauseBtn.addEventListener('click', handlers.togglePlayPause);
        if (elements.nextBtn) elements.nextBtn.addEventListener('click', handlers.nextTrack);
        if (elements.prevBtn) elements.prevBtn.addEventListener('click', handlers.prevTrack);
        if (elements.shuffleBtn) elements.shuffleBtn.addEventListener('click', handlers.toggleShuffle);
        if (elements.loopBtn) elements.loopBtn.addEventListener('click', handlers.toggleRepeat);

        if (elements.progressSlider) {
            elements.progressSlider.addEventListener('input', (e) => {
                isUserSeeking = true;
                // Update time display while dragging
                const val = e.target.value;
                if (elements.timeCurrent) {
                    const totalSec = Math.floor(val / 1000);
                    const min = Math.floor(totalSec / 60);
                    const sec = totalSec % 60;
                    elements.timeCurrent.textContent = `${min}:${sec.toString().padStart(2, '0')}`;
                }
            });

            elements.progressSlider.addEventListener('change', (e) => {
                isUserSeeking = false;
                handlers.performSeek(parseInt(e.target.value));
            });
        }

        // Save playlist button
        const savePlaylistBtn = document.getElementById('save-playlist-btn');
        if (savePlaylistBtn) {
            savePlaylistBtn.addEventListener('click', handlers.saveGeneratedPlaylist);
        }

        // EQ input listeners
        elements.eqValueInputs.forEach(input => {
            input.addEventListener('input', handlers.handleEQInputChange);
            input.addEventListener('change', handlers.handleEQInputChange);
        });

        document.querySelectorAll('.eq-bar-track').forEach(track => {
            track.addEventListener('mousedown', handlers.handleEQBarDragStart);
        });

        // --- Display Toggle (New Icon Buttons) ---
        const btnArt = document.getElementById('view-btn-art');
        const btnViz = document.getElementById('view-btn-visualizer');

        if (btnArt && btnViz) {
            const setDisplayMode = (mode) => {
                const albumView = document.getElementById('album-art-view');
                const visualizerView = document.getElementById('visualizer-view');

                if (mode === 'art') {
                    // Update buttons
                    btnArt.classList.add('active');
                    btnViz.classList.remove('active');

                    // Update view
                    if (albumView) albumView.classList.add('active');
                    if (visualizerView) visualizerView.classList.remove('active');
                } else if (mode === 'visualizer') {
                    // Update buttons
                    btnViz.classList.add('active');
                    btnArt.classList.remove('active');

                    // Update view
                    if (albumView) albumView.classList.remove('active');
                    if (visualizerView) visualizerView.classList.add('active');

                    // Trigger resize for canvas
                    setTimeout(() => {
                        window.dispatchEvent(new Event('resize'));
                    }, 50);
                }
            };

            btnArt.addEventListener('click', () => setDisplayMode('art'));
            btnViz.addEventListener('click', () => setDisplayMode('visualizer'));
        }

    }

    // --- Status Polling ---
    async function pollStatusAndLogs() {
        try {
            const response = await fetch('/api/status');
            const data = await response.json();

            if (data.orchestrator_running) {
                elements.startBtn.style.display = 'none';
                elements.stopBtn.style.display = 'flex';
            } else {
                elements.startBtn.style.display = 'flex';
                elements.stopBtn.style.display = 'none';
            }

            if (data.current_track) {
                const t = data.current_track;

                // Track Change Detection
                let isNewTrack = false;
                if (t.track_uri && t.track_uri !== currentTrackUri) {
                    console.log("[Player] New track detected:", t.name);
                    currentTrackUri = t.track_uri;
                    currentTrackId = t.track_uri.split(':').pop();
                    isNewTrack = true;

                    // Reset EQ dirty state for new song
                    if (typeof isEQDirty !== 'undefined') {
                        isEQDirty = false;
                        console.log("[EQ] Dirty state reset for new track");
                    }
                    // Reset save guard for new song
                    if (typeof lastSaveTime !== 'undefined') {
                        lastSaveTime = 0;
                    }
                }

                if (elements.trackName) elements.trackName.textContent = t.name;
                if (elements.trackArtist) elements.trackArtist.textContent = t.artist;
                if (elements.albumArt) {
                    const imgUrl = t.image_url;
                    // Find or create img element
                    let img = elements.albumArt.querySelector('img');

                    if (imgUrl) {
                        if (!img) {
                            elements.albumArt.innerHTML = `<img src="${imgUrl}" alt="Album Art" style="width:100%; height:100%; object-fit:cover;">`;
                        } else if (img.src !== imgUrl) {
                            img.src = imgUrl;
                        }
                        // Ensure placeholder is hidden if it exists as a sibling (depending on html structure)
                        const placeholder = elements.albumArt.querySelector('.placeholder-art');
                        if (placeholder) placeholder.style.display = 'none';
                    } else {
                        // Revert to placeholder if no image
                        const placeholder = elements.albumArt.querySelector('.placeholder-art');
                        if (placeholder) {
                            placeholder.style.display = 'flex';
                            if (img) img.style.display = 'none';
                        } else {
                            // If no placeholder ref, maybe clear or set default
                            elements.albumArt.innerHTML = '<div class="placeholder-art"><span>🎵</span></div>';
                        }
                    }
                }

                // Update EQ readouts & visualizer - CENTRALIZED UPDATE
                if (t.eq && window.updateEQFromPoll) {
                    window.updateEQFromPoll({
                        bass: t.eq.bass || 0,
                        low_mid: t.eq.low_mid || 0,
                        mid: t.eq.mid || 0,
                        high_mid: t.eq.high_mid || 0,
                        treble: t.eq.treble || 0
                    }, isNewTrack); // Force update if it's a new track
                } else if (isNewTrack && window.updateEQFromPoll) {
                    // Fallback for pending generation: force reset to neutral
                    console.log("[EQ] New track pending generation - resetting to neutral");
                    window.updateEQFromPoll({
                        bass: 0, low_mid: 0, mid: 0, high_mid: 0, treble: 0
                    }, true);
                }

                // Update Progress Bar & Time
                if (t.duration_ms > 0) {
                    const totalSec = Math.floor(t.duration_ms / 1000);
                    const minTotal = Math.floor(totalSec / 60);
                    const secTotal = totalSec % 60;
                    if (elements.timeTotal) elements.timeTotal.textContent = `${minTotal}:${secTotal.toString().padStart(2, '0')}`;

                    if (elements.progressSlider && !isUserSeeking) {
                        elements.progressSlider.max = t.duration_ms;
                        elements.progressSlider.value = t.progress_ms;

                        const curSec = Math.floor(t.progress_ms / 1000);
                        const minCur = Math.floor(curSec / 60);
                        const secCur = curSec % 60;
                        if (elements.timeCurrent) elements.timeCurrent.textContent = `${minCur}:${secCur.toString().padStart(2, '0')}`;
                    }
                }

                // Update Player Button States
                if (elements.playPauseBtn) {
                    if (t.is_playing) {
                        elements.playPauseBtn.innerHTML = '⏸'; // Pause icon
                        elements.playPauseBtn.classList.add('playing');
                    } else {
                        elements.playPauseBtn.innerHTML = '▶'; // Play icon
                        elements.playPauseBtn.classList.remove('playing');
                    }
                }
                if (elements.shuffleBtn) {
                    t.shuffle_state ? elements.shuffleBtn.classList.add('active') : elements.shuffleBtn.classList.remove('active');
                }
                if (elements.loopBtn) {
                    // Check repeat state: off, context, track
                    elements.loopBtn.classList.toggle('active', t.repeat_state !== 'off');
                    elements.loopBtn.style.color = t.repeat_state === 'track' ? 'var(--primary-color)' : ''; // Visual hint for track repeat
                }


                // Update Genre Tags (Limited to 6)
                const genreContainer = document.getElementById('genre-tags');
                if (genreContainer) {
                    if (t.genre_tags && t.genre_tags.length > 0) {
                        genreContainer.innerHTML = ''; // Clear existing
                        t.genre_tags.slice(0, 6).forEach(tag => {
                            const span = document.createElement('span');
                            span.className = 'genre-tag';
                            span.textContent = tag;
                            genreContainer.appendChild(span);
                        });
                    } else {
                        genreContainer.innerHTML = '';
                    }
                }

                // Update AI Tags (Show all, CSS controls visibility)
                const aiContainer = document.getElementById('ai-tags');
                const aiExpandBtn = document.getElementById('ai-tags-expand-btn');
                if (aiContainer) {
                    if (t.ai_tags && t.ai_tags.length > 0) {
                        aiContainer.innerHTML = '';
                        t.ai_tags.forEach(tag => {
                            const span = document.createElement('span');
                            span.className = 'ai-tag';
                            span.textContent = tag;
                            aiContainer.appendChild(span);
                        });
                        // Show expand button if content overflows
                        if (aiExpandBtn) {
                            // Check if tags exceed 120px height (collapsed state)
                            const shouldShowButton = aiContainer.scrollHeight > 120;
                            aiExpandBtn.classList.toggle('visible', shouldShowButton);
                            // Reset expanded state ONLY on new track, not every poll
                            if (isNewTrack) {
                                aiContainer.classList.remove('expanded');
                                aiExpandBtn.textContent = 'Show More';
                            }
                        }
                    } else {
                        aiContainer.innerHTML = '';
                        if (aiExpandBtn) aiExpandBtn.classList.remove('visible');
                    }
                }
            } else {
                // Clear things if no track
                if (elements.trackName) elements.trackName.textContent = "Welcome to EqualizerAI";
                if (elements.trackArtist) elements.trackArtist.textContent = "Start the orchestrator to begin";
            }

            // Queue Rendering - safely access from data.queue if t is not available or use data.queue directly
            const queueList = document.getElementById('queue-list');
            const queueData = data.queue || (data.current_track ? data.current_track.queue : []);

            if (queueList) {
                if (queueData && Array.isArray(queueData) && queueData.length > 0) {
                    queueList.innerHTML = '';
                    queueData.forEach(track => {
                        const item = document.createElement('div');
                        item.className = 'queue-item';

                        // Image
                        const img = document.createElement('img');
                        img.src = track.image_url || '';
                        img.style.width = '32px';
                        img.style.height = '32px';
                        img.style.borderRadius = '4px';
                        img.style.objectFit = 'cover';
                        img.style.backgroundColor = '#333';
                        img.onerror = () => { img.style.display = 'none'; }; // Hide if broken

                        // Info
                        const info = document.createElement('div');
                        info.style.display = 'flex';
                        info.style.flexDirection = 'column';
                        info.style.overflow = 'hidden';

                        const name = document.createElement('span');
                        name.className = 'queue-track-name';
                        name.textContent = track.name;
                        name.style.fontSize = '12px';
                        name.style.fontWeight = 'bold';
                        name.style.whiteSpace = 'nowrap';
                        name.style.textOverflow = 'ellipsis';
                        name.style.overflow = 'hidden';

                        const artist = document.createElement('span');
                        artist.className = 'queue-artist-name';
                        artist.textContent = track.artist;
                        artist.style.fontSize = '10px';
                        artist.style.color = '#B3B3B3';
                        artist.style.whiteSpace = 'nowrap';
                        artist.style.textOverflow = 'ellipsis';
                        artist.style.overflow = 'hidden';

                        info.appendChild(name);
                        info.appendChild(artist);

                        item.appendChild(img);
                        item.appendChild(info);
                        queueList.appendChild(item);
                    });
                } else {
                    queueList.innerHTML = '<div class="empty-queue-state"><p>Queue is empty</p></div>';
                }
            }

        } catch (e) {
            console.error('Poll error:', e);
        }
    }


    // --- Initialization ---
    function init() {
        setupEventListeners();
        pollStatusAndLogs(); // Initial status check
        statusInterval = setInterval(pollStatusAndLogs, 2000); // Start polling
    }

    init();
});

// ============================================================
// PROFESSIONAL EQ VISUALIZER - Audio Software Design
// ============================================================

var targetEQValues = { bass: 0, low_mid: 0, mid: 0, high_mid: 0, treble: 0 };
var currentVisualizerValues = { bass: 0, low_mid: 0, mid: 0, high_mid: 0, treble: 0 };
var userEQValues = { bass: 0, low_mid: 0, mid: 0, high_mid: 0, treble: 0 };
var userEQValues = { bass: 0, low_mid: 0, mid: 0, high_mid: 0, treble: 0 };
let eqCanvas, eqCtx, cachedDPR = 1;

// Global animation speed control
window.currentEQTransitionSpeed = 0.03; // Default slow for smooth start

// Drag state
let isDragging = false;
let dragIndex = -1;
let hoveredIndex = -1;
const NODE_RADIUS = 8;
const NODE_HIT_RADIUS = 15;

// Color scheme - professional, subdued
const COLORS = {
    grid: 'rgba(255, 255, 255, 0.06)',
    gridMajor: 'rgba(255, 255, 255, 0.12)',
    gridZero: 'rgba(255, 255, 255, 0.18)',
    label: 'rgba(255, 255, 255, 0.35)',
    labelZero: 'rgba(255, 255, 255, 0.5)',
    curveStroke: 'rgba(120, 160, 90, 0.9)',
    curveGlow: 'rgba(100, 140, 70, 0.3)',
    fillTop: 'rgba(90, 130, 60, 0.25)',
    fillMid: 'rgba(80, 120, 55, 0.12)',
    fillBottom: 'rgba(70, 110, 50, 0.05)',
    nodeOuter: 'rgba(140, 180, 90, 0.15)',
    nodeFill: '#f0f0f0',
    nodeStroke: 'rgba(120, 160, 90, 0.8)',
    nodeHover: '#ffffff',
    nodeStrokeHover: 'rgba(150, 200, 100, 1)',
    nodeDrag: '#ffffff',
    nodeStrokeDrag: 'rgba(180, 220, 120, 1)'
};

function initEQVisualizer() {
    eqCanvas = document.getElementById('eq-waveform-canvas');
    if (!eqCanvas) return;

    eqCtx = eqCanvas.getContext('2d');
    cachedDPR = window.devicePixelRatio || 1;

    const resizeCanvas = () => {
        cachedDPR = window.devicePixelRatio || 1;
        const rect = eqCanvas.getBoundingClientRect();
        eqCanvas.width = rect.width * cachedDPR;
        eqCanvas.height = rect.height * cachedDPR;
        eqCtx.setTransform(1, 0, 0, 1, 0, 0);
        eqCtx.scale(cachedDPR, cachedDPR);
    };

    window.removeEventListener('resize', resizeCanvas);
    window.addEventListener('resize', resizeCanvas);
    resizeCanvas();

    // Setup interaction events
    setupEQInteraction();

    requestAnimationFrame(animateEQ);
}

// Polyfill for roundRect if not available
if (!CanvasRenderingContext2D.prototype.roundRect) {
    CanvasRenderingContext2D.prototype.roundRect = function (x, y, w, h, r) {
        if (w < 2 * r) r = w / 2;
        if (h < 2 * r) r = h / 2;
        this.moveTo(x + r, y);
        this.arcTo(x + w, y, x + w, y + h, r);
        this.arcTo(x + w, y + h, x, y + h, r);
        this.arcTo(x, y + h, x, y, r);
        this.arcTo(x, y, x + w, y, r);
        this.closePath();
        return this;
    };
}

function setupEQInteraction() {
    if (!eqCanvas) return;

    const getMousePos = (e) => {
        const rect = eqCanvas.getBoundingClientRect();
        return {
            x: (e.clientX - rect.left),
            y: (e.clientY - rect.top)
        };
    };

    const getTouchPos = (e) => {
        const rect = eqCanvas.getBoundingClientRect();
        const touch = e.touches[0];
        return {
            x: (touch.clientX - rect.left),
            y: (touch.clientY - rect.top)
        };
    };

    const getNodePositions = () => {
        const width = eqCanvas.width / cachedDPR;
        const height = eqCanvas.height / cachedDPR;
        const padding = 38;
        const paddingTop = 18;
        const paddingBottom = 12;
        const graphWidth = width - padding * 2;
        const graphHeight = height - paddingTop - paddingBottom;
        const centerY = paddingTop + graphHeight / 2;
        const maxVisualHeight = graphHeight * 0.48;
        const bands = ['bass', 'low_mid', 'mid', 'high_mid', 'treble'];

        return bands.map((band, i) => {
            const db = currentVisualizerValues[band] || 0;
            const clampedDb = Math.max(-5, Math.min(5, db));
            return {
                x: padding + (graphWidth / (bands.length - 1)) * i,
                y: centerY - (clampedDb / 5.0) * maxVisualHeight,
                band: band
            };
        });
    };

    const findHoveredNode = (pos) => {
        const nodes = getNodePositions();
        for (let i = 0; i < nodes.length; i++) {
            const dx = pos.x - nodes[i].x;
            const dy = pos.y - nodes[i].y;
            if (dx * dx + dy * dy <= NODE_HIT_RADIUS * NODE_HIT_RADIUS) {
                return i;
            }
        }
        return -1;
    };

    const yToDb = (y) => {
        const height = eqCanvas.height / cachedDPR;
        const paddingTop = 18;
        const paddingBottom = 12;
        const graphHeight = height - paddingTop - paddingBottom;
        const centerY = paddingTop + graphHeight / 2;
        const maxVisualHeight = graphHeight * 0.48;
        const db = -((y - centerY) / maxVisualHeight) * 5.0;
        return Math.max(-5, Math.min(5, db));
    };

    // Send EQ values to backend
    const sendEQToBackend = async () => {
        try {
            await fetch('/api/eq/set', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(userEQValues)
            });
        } catch (e) {
            console.log('EQ update sent (API may not exist yet)');
        }
    };

    // Mouse events
    eqCanvas.addEventListener('mousedown', (e) => {
        const pos = getMousePos(e);
        const nodeIndex = findHoveredNode(pos);
        if (nodeIndex !== -1) {
            isDragging = true;
            dragIndex = nodeIndex;
            isEQDirty = true; // Mark dirty
            if (window.setEQSpeed) window.setEQSpeed('drag'); // Use helper if available or set global
            window.currentEQTransitionSpeed = 0.35; // SPEED_DRAG

            eqCanvas.classList.add('dragging-node');
            eqCanvas.classList.remove('hovering-node');
            e.preventDefault();
        }
    });

    // Global mousemove for dragging even outside canvas
    const handleMouseMove = (e) => {
        const pos = getMousePos(e);

        if (isDragging && dragIndex !== -1) {
            const bands = ['bass', 'low_mid', 'mid', 'high_mid', 'treble'];
            const db = yToDb(pos.y);
            const band = bands[dragIndex];
            userEQValues[band] = db;
            targetEQValues[band] = db;

            // Update readout display
            const readout = document.getElementById(`readout-${band}`);
            if (readout) readout.textContent = db.toFixed(1);
        } else {
            // Only check hover when not dragging
            const nodeIndex = findHoveredNode(pos);
            if (nodeIndex !== hoveredIndex) {
                hoveredIndex = nodeIndex;
                if (hoveredIndex !== -1) {
                    eqCanvas.classList.add('hovering-node');
                } else {
                    eqCanvas.classList.remove('hovering-node');
                }
            }
        }
    };

    eqCanvas.addEventListener('mousemove', handleMouseMove);
    window.addEventListener('mousemove', (e) => {
        if (isDragging && dragIndex !== -1) {
            handleMouseMove(e);
        }
    });

    // Global mouseup to catch release outside canvas
    const handleMouseUp = () => {
        if (isDragging) {
            isDragging = false;
            dragIndex = -1;
            eqCanvas.classList.remove('dragging-node');
            console.log("Mouse drag ended. Changes pending update.");
        }
    };

    eqCanvas.addEventListener('mouseup', handleMouseUp);
    window.addEventListener('mouseup', handleMouseUp);

    eqCanvas.addEventListener('mouseleave', () => {
        if (!isDragging) {
            hoveredIndex = -1;
            eqCanvas.classList.remove('hovering-node');
        }
    });

    // State for dirty tracking
    let isEQDirty = false;
    let initialEQValues = { ...targetEQValues }; // Store initial values for reset
    let lastSaveTime = 0; // Guard against race conditions

    // Animation Speed State
    const SPEED_DRAG = 0.35;
    const SPEED_TRANSITION = 0.03; // Calibrated for ~1.5s smooth transition at 60fps
    window.currentEQTransitionSpeed = SPEED_TRANSITION; // Make accessible globally

    // Touch events for mobile
    eqCanvas.addEventListener('touchstart', (e) => {
        const pos = getTouchPos(e);
        const nodeIndex = findHoveredNode(pos);
        if (nodeIndex !== -1) {
            isDragging = true;
            dragIndex = nodeIndex;
            isEQDirty = true; // Mark as dirty on interaction
            window.currentEQTransitionSpeed = SPEED_DRAG; // Immediate response for dragging
            e.preventDefault();
        }
    }, { passive: false });

    eqCanvas.addEventListener('touchmove', (e) => {
        if (isDragging && dragIndex !== -1) {
            const pos = getTouchPos(e);
            const bands = ['bass', 'low_mid', 'mid', 'high_mid', 'treble'];
            const db = yToDb(pos.y);
            const band = bands[dragIndex];
            userEQValues[band] = db;
            targetEQValues[band] = db;

            const readout = document.getElementById(`readout-${band}`);
            if (readout) readout.textContent = db.toFixed(1);
            e.preventDefault();
        }
    }, { passive: false });

    // REMOVED manual sendEQToBackend from touchend/mouseup to prevent auto-save
    eqCanvas.addEventListener('touchend', () => {
        if (isDragging) {
            isDragging = false;
            dragIndex = -1;
            console.log("Touch drag ended. Changes pending update.");
        }
    });

    eqCanvas.addEventListener('touchcancel', () => {
        isDragging = false;
        dragIndex = -1;
    });

    // Manual Save Function
    const saveEQManual = async () => {
        console.log("[EQ] saveEQManual triggered"); // Debug log

        if (!currentTrackId) {
            ui.showNotification("No track playing to update.", "error");
            return;
        }

        console.log(`[EQ] Manually saving EQ for track ${currentTrackId}:`, userEQValues);

        try {
            const response = await fetch(`/api/track/${currentTrackId}/eq`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(userEQValues)
            });

            const data = await response.json();

            if (data.success) {
                ui.showNotification("EQ Profile Updated Successfully", "success");
                isEQDirty = false; // Reset dirty flag
                initialEQValues = { ...userEQValues }; // Update baseline
                lastSaveTime = Date.now(); // Mark save time
                console.log("[EQ] Save successful. Polling overwrite blocked for 3s.");
            } else {
                ui.showNotification("Failed to update EQ: " + data.message, "error");
                console.error("[EQ] Save failed:", data.message);
            }
        } catch (e) {
            console.error("[EQ] Save Error:", e);
            ui.showNotification("Network error saving EQ", "error");
        }
    };

    // Manual Reset Function
    const resetEQManual = () => {
        console.log("[EQ] Reset triggered");
        console.log("[EQ] Resetting to initial/server values");
        targetEQValues = { ...initialEQValues };
        userEQValues = { ...initialEQValues };
        window.currentEQTransitionSpeed = SPEED_TRANSITION; // Slow transition for reset

        // Update readouts
        const bands = ['bass', 'low_mid', 'mid', 'high_mid', 'treble'];
        bands.forEach(band => {
            const readout = document.getElementById(`readout-${band}`);
            if (readout) readout.textContent = userEQValues[band].toFixed(1);
        });

        isEQDirty = false;
        console.log("[EQ] Reset complete");
    };

    // Regenerate EQ with different values (thumbs down)
    const regenerateEQManual = async () => {
        console.log("[EQ] regenerateEQManual triggered");

        if (!currentTrackId) {
            ui.showNotification("No track playing to regenerate.", "error");
            return;
        }

        console.log(`[EQ] Regenerating different EQ for track ${currentTrackId}`);
        ui.showNotification("Generating new EQ mix...", "info");

        try {
            const response = await fetch(`/api/track/${currentTrackId}/eq/regenerate`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ current_eq: userEQValues })
            });

            const data = await response.json();

            if (data.success && data.new_eq) {
                // Update EQ values with the new mix
                userEQValues = {
                    bass: data.new_eq.bass,
                    low_mid: data.new_eq.low_mid,
                    mid: data.new_eq.mid,
                    high_mid: data.new_eq.high_mid,
                    treble: data.new_eq.treble
                };
                initialEQValues = { ...userEQValues };
                isEQDirty = false;

                // Update UI immediately
                updateEQReadout(userEQValues);
                updateSliderPositions(userEQValues);

                // Trigger visualizer update
                window.updateEQFromPoll(userEQValues, true);

                ui.showNotification("New EQ mix generated!", "success");
                console.log("[EQ] Regeneration successful:", data.new_eq);
            } else {
                ui.showNotification("Failed to regenerate EQ: " + data.message, "error");
                console.error("[EQ] Regeneration failed:", data.message);
            }
        } catch (e) {
            console.error("[EQ] Regeneration Error:", e);
            ui.showNotification("Network error regenerating EQ", "error");
        }
    };

    // Attach listeners to new buttons
    const updateBtn = document.getElementById('update-eq-btn');
    if (updateBtn) updateBtn.onclick = saveEQManual;

    const resetBtn = document.getElementById('reset-eq-btn');
    if (resetBtn) resetBtn.onclick = resetEQManual;

    const regenerateBtn = document.getElementById('regenerate-eq-btn');
    if (regenerateBtn) regenerateBtn.onclick = regenerateEQManual;

    // Update global state to use dirty checking during polling
    window.updateEQFromPoll = (newEQ, force = false) => {
        if (!force) {
            if (isEQDirty) {
                console.log("[EQ] Poll ignored - user has unsaved changes");
                return;
            }

            // Race condition guard: ignore server updates for 3s after save
            if (Date.now() - lastSaveTime < 3000) {
                console.log("[EQ] Poll ignored - waiting for server consistency");
                return;
            }
        }

        // Check if values actually changed to trigger slow transition
        const bands = ['bass', 'low_mid', 'mid', 'high_mid', 'treble'];
        let hasChanged = false;
        bands.forEach(b => {
            if (Math.abs(targetEQValues[b] - newEQ[b]) > 0.1) hasChanged = true;
        });

        if (hasChanged) {
            console.log("[EQ] syncing from server (animating)");
            window.currentEQTransitionSpeed = SPEED_TRANSITION; // Slow transition for new values
        }

        targetEQValues = { ...newEQ };
        userEQValues = { ...newEQ }; // Sync user values too
        initialEQValues = { ...newEQ }; // Update baseline for reset

        // Update readout displays
        bands.forEach(band => {
            const readout = document.getElementById(`readout-${band}`);
            if (readout) readout.textContent = newEQ[band].toFixed(1);
        });

        // console.log("[EQ] Synced from server", newEQ);
    };
}

function animateEQ() {
    if (!eqCanvas || !eqCtx) return;

    const width = eqCanvas.width / cachedDPR;
    const height = eqCanvas.height / cachedDPR;

    // Smooth interpolation
    const lerp = (start, end, t) => start * (1 - t) + end * t;
    const speed = (window.currentEQTransitionSpeed !== undefined) ? window.currentEQTransitionSpeed : 0.12;

    const bands = ['bass', 'low_mid', 'mid', 'high_mid', 'treble'];
    bands.forEach(band => {
        currentVisualizerValues[band] = lerp(currentVisualizerValues[band], targetEQValues[band], speed);
    });

    // Clear canvas
    eqCtx.clearRect(0, 0, width, height);

    // Layout - expanded to fill container
    const padding = 38;
    const paddingTop = 18;
    const paddingBottom = 12;
    const graphWidth = width - padding * 2;
    const graphHeight = height - paddingTop - paddingBottom;
    const centerY = paddingTop + graphHeight / 2;
    const maxVisualHeight = graphHeight * 0.48;

    // Map dB to Y coordinate
    const getFreqY = (db) => centerY - (db / 5.0) * maxVisualHeight;

    // Grid setup - professional dB scale
    const gridLines = [
        { label: "+5", db: 5.0, major: true },
        { label: "+4", db: 4.0, major: false },
        { label: "+3", db: 3.0, major: false },
        { label: "+2", db: 2.0, major: true },
        { label: "+1", db: 1.0, major: false },
        { label: "0", db: 0.0, zero: true },
        { label: "-1", db: -1.0, major: false },
        { label: "-2", db: -2.0, major: true },
        { label: "-3", db: -3.0, major: false },
        { label: "-4", db: -4.0, major: false },
        { label: "-5", db: -5.0, major: true }
    ];

    // Draw grid
    eqCtx.save();
    eqCtx.font = '500 10px "SF Mono", "Roboto Mono", monospace';
    eqCtx.textAlign = 'right';
    eqCtx.textBaseline = 'middle';

    gridLines.forEach(grid => {
        const y = getFreqY(grid.db);

        // Grid lines
        eqCtx.beginPath();
        if (grid.zero) {
            eqCtx.strokeStyle = COLORS.gridZero;
            eqCtx.lineWidth = 1;
        } else if (grid.major) {
            eqCtx.strokeStyle = COLORS.gridMajor;
            eqCtx.lineWidth = 0.5;
        } else {
            eqCtx.strokeStyle = COLORS.grid;
            eqCtx.lineWidth = 0.5;
        }
        eqCtx.moveTo(padding, y);
        eqCtx.lineTo(width - padding, y);
        eqCtx.stroke();

        // Labels - only show major and zero
        if (grid.zero || grid.major) {
            eqCtx.fillStyle = grid.zero ? COLORS.labelZero : COLORS.label;
            eqCtx.fillText(grid.label, padding - 8, y);
        }
    });

    // Vertical separator lines at node positions
    bands.forEach((band, i) => {
        const x = padding + (graphWidth / (bands.length - 1)) * i;
        eqCtx.beginPath();
        eqCtx.strokeStyle = COLORS.grid;
        eqCtx.lineWidth = 0.5;
        eqCtx.moveTo(x, paddingTop);
        eqCtx.lineTo(x, height - paddingBottom);
        eqCtx.stroke();
    });

    eqCtx.restore();

    // Node positions
    const points = bands.map((band, i) => {
        const db = currentVisualizerValues[band] || 0;
        const clampedDb = Math.max(-5, Math.min(5, db));
        return {
            x: padding + (graphWidth / (bands.length - 1)) * i,
            y: getFreqY(clampedDb),
            db: clampedDb,
            band: band
        };
    });

    // Catmull-Rom spline curve - smoother with higher tension
    function drawSmoothCurve(ctx, pts, tension = 1.0) {
        if (pts.length < 2) return;

        // Extended phantom points for smooth ends
        const extendedPts = [
            { x: pts[0].x - (pts[1].x - pts[0].x), y: pts[0].y },
            ...pts,
            { x: pts[pts.length - 1].x + (pts[pts.length - 1].x - pts[pts.length - 2].x), y: pts[pts.length - 1].y }
        ];

        ctx.moveTo(pts[0].x, pts[0].y);

        for (let i = 0; i < pts.length - 1; i++) {
            const p0 = extendedPts[i];
            const p1 = extendedPts[i + 1];
            const p2 = extendedPts[i + 2];
            const p3 = extendedPts[i + 3];

            // Catmull-Rom to Bezier conversion with adjustable tension
            const cp1x = p1.x + (p2.x - p0.x) / 6 * tension;
            const cp1y = p1.y + (p2.y - p0.y) / 6 * tension;
            const cp2x = p2.x - (p3.x - p1.x) / 6 * tension;
            const cp2y = p2.y - (p3.y - p1.y) / 6 * tension;

            ctx.bezierCurveTo(cp1x, cp1y, cp2x, cp2y, p2.x, p2.y);
        }
    }

    // Fill under curve with gradient
    eqCtx.save();
    eqCtx.beginPath();
    eqCtx.moveTo(points[0].x, centerY);
    eqCtx.lineTo(points[0].x, points[0].y);
    drawSmoothCurve(eqCtx, points, 1.5);
    eqCtx.lineTo(points[points.length - 1].x, centerY);
    eqCtx.closePath();

    const fillGradient = eqCtx.createLinearGradient(0, paddingTop, 0, height - paddingBottom);
    fillGradient.addColorStop(0, COLORS.fillTop);
    fillGradient.addColorStop(0.5, COLORS.fillMid);
    fillGradient.addColorStop(1, COLORS.fillBottom);
    eqCtx.fillStyle = fillGradient;
    eqCtx.fill();
    eqCtx.restore();

    // Draw curve stroke - subtle glow first
    eqCtx.save();
    eqCtx.beginPath();
    drawSmoothCurve(eqCtx, points, 1.5);
    eqCtx.strokeStyle = COLORS.curveGlow;
    eqCtx.lineWidth = 5;
    eqCtx.lineCap = 'round';
    eqCtx.lineJoin = 'round';
    eqCtx.stroke();

    // Main curve line
    eqCtx.beginPath();
    drawSmoothCurve(eqCtx, points, 1.5);
    eqCtx.strokeStyle = COLORS.curveStroke;
    eqCtx.lineWidth = 2;
    eqCtx.stroke();
    eqCtx.restore();

    // Draw nodes
    points.forEach((p, i) => {
        const isHovered = hoveredIndex === i && !isDragging;
        const isDraggedNode = isDragging && dragIndex === i;

        eqCtx.save();

        // Outer glow for hovered/dragged nodes
        if (isHovered || isDraggedNode) {
            eqCtx.beginPath();
            eqCtx.arc(p.x, p.y, 16, 0, Math.PI * 2);
            const glowGradient = eqCtx.createRadialGradient(p.x, p.y, 0, p.x, p.y, 16);
            glowGradient.addColorStop(0, 'rgba(150, 200, 100, 0.3)');
            glowGradient.addColorStop(1, 'rgba(150, 200, 100, 0)');
            eqCtx.fillStyle = glowGradient;
            eqCtx.fill();
        }

        // Subtle outer ring
        eqCtx.beginPath();
        eqCtx.arc(p.x, p.y, NODE_RADIUS + 3, 0, Math.PI * 2);
        eqCtx.fillStyle = COLORS.nodeOuter;
        eqCtx.fill();

        // Main node circle
        const nodeSize = isDraggedNode ? NODE_RADIUS + 2 : (isHovered ? NODE_RADIUS + 1 : NODE_RADIUS);
        eqCtx.beginPath();
        eqCtx.arc(p.x, p.y, nodeSize, 0, Math.PI * 2);

        // Fill with gradient
        const nodeGradient = eqCtx.createRadialGradient(
            p.x - nodeSize * 0.3, p.y - nodeSize * 0.3, 0,
            p.x, p.y, nodeSize
        );
        if (isDraggedNode) {
            nodeGradient.addColorStop(0, '#ffffff');
            nodeGradient.addColorStop(1, '#e8e8e8');
        } else if (isHovered) {
            nodeGradient.addColorStop(0, '#ffffff');
            nodeGradient.addColorStop(1, '#f0f0f0');
        } else {
            nodeGradient.addColorStop(0, '#f5f5f5');
            nodeGradient.addColorStop(1, '#e0e0e0');
        }
        eqCtx.fillStyle = nodeGradient;
        eqCtx.fill();

        // Node border
        eqCtx.beginPath();
        eqCtx.arc(p.x, p.y, nodeSize, 0, Math.PI * 2);
        eqCtx.strokeStyle = isDraggedNode ? COLORS.nodeStrokeDrag :
            (isHovered ? COLORS.nodeStrokeHover : COLORS.nodeStroke);
        eqCtx.lineWidth = isDraggedNode ? 2.5 : (isHovered ? 2 : 1.5);
        eqCtx.stroke();

        // Value tooltip for hovered/dragged nodes
        if (isHovered || isDraggedNode) {
            const valueText = p.db.toFixed(1) + ' dB';
            eqCtx.font = 'bold 11px "SF Mono", "Roboto Mono", monospace';
            const textWidth = eqCtx.measureText(valueText).width;
            const tooltipY = p.y - 28;

            // Tooltip background
            eqCtx.fillStyle = 'rgba(0, 0, 0, 0.75)';
            eqCtx.beginPath();
            eqCtx.roundRect(p.x - textWidth / 2 - 8, tooltipY - 10, textWidth + 16, 20, 4);
            eqCtx.fill();

            // Tooltip text
            eqCtx.fillStyle = '#ffffff';
            eqCtx.textAlign = 'center';
            eqCtx.textBaseline = 'middle';
            eqCtx.fillText(valueText, p.x, tooltipY);
        }

        eqCtx.restore();
    });

    requestAnimationFrame(animateEQ);
}

document.addEventListener('DOMContentLoaded', initEQVisualizer);
