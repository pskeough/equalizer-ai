import sys
import os

# --- Diagnostic Logging ---
interpreter_path = sys.executable
site_packages_path = ""
for p in sys.path:
    if "site-packages" in p:
        site_packages_path = p
        break

print(f"--- Python Interpreter: {interpreter_path}")
print(f"--- Site-packages Path: {site_packages_path}")

if site_packages_path and os.path.isdir(site_packages_path):
    print("--- Contents of site-packages ---")
    try:
        for item in sorted(os.listdir(site_packages_path)):
            print(f"  {item}")
    except Exception as e:
        print(f"  Error listing directory: {e}")
    print("---------------------------------")
else:
    print("--- site-packages directory not found or is not a directory ---")
# --- End Diagnostic Logging ---

import sys
import threading
import logging
from flask import Flask, jsonify, request, render_template
import webview
from queue import Queue
import numpy as np
import sounddevice as sd
from flask_sock import Sock
import time
import json
from collections import deque

# Add src to path to allow imports
sys.path.insert(0, './src')

from utils import Config
from spotify.service import SpotifyService
from song_archivist import SongArchivist
from eq_generator import EQGenerator
from song_tagger import SongTagger
from orchestrator import Orchestrator

# --- Basic Setup ---
app = Flask(__name__, static_folder='frontend', template_folder='frontend')
sock = Sock(app)  # Initialize Flask-Sock for WebSocket support
config = Config()

# Suppress /api/status logging to reduce console spam
class StatusRouteFilter(logging.Filter):
    def filter(self, record):
        return '/api/status' not in record.getMessage()

logging.getLogger('werkzeug').addFilter(StatusRouteFilter())

# --- Logging Handler to Capture Output for UI ---
class QueueHandler(logging.Handler):
    def __init__(self, queue):
        super().__init__()
        self.queue = queue
    def emit(self, record):
        self.queue.put(self.format(record))

logging.getLogger('werkzeug').setLevel(logging.WARNING)


# --- Core Application Logic ---
# These objects will be shared across requests
orchestrator_thread = None
orchestrator_instance = None
stop_event = threading.Event()

spotify_service = SpotifyService()
archivist = SongArchivist(
    client_id=config.spotify_client_id,
    client_secret=config.spotify_client_secret,
    redirect_uri=config.spotify_redirect_uri,
    database_path=config.database_path
)
generator = EQGenerator(config)
tagger = SongTagger(config)

# --- Audio Visualizer State ---
# Global state for audio capture (integrated from EQVisualizer)
audio_analyzer = None
audio_thread = None
audio_stream = None
latest_fft_data = None
thread_lock = threading.Lock()
thread_running = False


# --- Audio Analyzer Class (from EQVisualizer) ---
class AudioAnalyzer:
    """Audio analysis with FFT processing - adapted from music_visualizer.py"""

    def __init__(self, sample_rate=44100, buffer_size=2048):
        self.sample_rate = sample_rate
        self.buffer_size = buffer_size
        self.audio_buffer = deque(maxlen=buffer_size)
        self.current_device = None

        # Dynamic threshold tracking
        self.energy_history = deque(maxlen=30)  # Track last 30 frames
        self.noise_floor = 0.002  # Absolute silence threshold

        # Spectral flux for onset detection
        self.prev_magnitude = None
        self.spectral_flux_history = deque(maxlen=10)

    def list_audio_devices(self):
        """
        List all audio input devices and return as JSON structure.
        Modified from original to return data instead of printing.
        Includes Stereo Mix detection for system audio capture.
        """
        devices = sd.query_devices()
        device_list = []

        # Search for Stereo Mix or similar loopback devices
        stereo_mix_id = None
        stereo_mix_name = None

        for i, device in enumerate(devices):
            # Look for Stereo Mix, What U Hear, or other loopback device names
            if device['max_input_channels'] > 0:
                device_name_lower = device['name'].lower()
                if any(keyword in device_name_lower for keyword in ['stereo mix', 'what u hear', 'wave out mix', 'loopback']):
                    stereo_mix_id = i
                    stereo_mix_name = device['name']
                    logging.info(f"Found Stereo Mix device: {stereo_mix_name} (ID: {i})")
                    break

        # Add special "System Audio" option if we found Stereo Mix
        if stereo_mix_id is not None:
            device_list.append({
                "id": stereo_mix_id,
                "name": f"🔊 System Audio (Recommended) - {stereo_mix_name}",
                "input_channels": 2,
                "output_channels": 0,
                "default_samplerate": devices[stereo_mix_id]['default_samplerate'],
                "is_loopback": True,
                "recommended": True
            })
        else:
            logging.warning("No Stereo Mix device found. Enable it in Windows Sound settings.")
            # Add a helpful placeholder message
            device_list.append({
                "id": -1,
                "name": "⚠️ Stereo Mix not enabled - Click here for instructions",
                "input_channels": 0,
                "output_channels": 0,
                "default_samplerate": 44100,
                "is_loopback": False,
                "help_message": True
            })

        for i, device in enumerate(devices):
            # Only include devices with input channels (can capture audio)
            if device['max_input_channels'] > 0:
                # Skip if this is the stereo mix device we already added
                if i == stereo_mix_id:
                    continue

                device_info = {
                    "id": i,
                    "name": device['name'],
                    "input_channels": device['max_input_channels'],
                    "output_channels": device['max_output_channels'],
                    "default_samplerate": device['default_samplerate'],
                    "is_loopback": False
                }
                device_list.append(device_info)

        return {
            "devices": device_list,
            "count": len(device_list)
        }

    def audio_callback(self, indata, frames, time_info, status):
        """Callback for sounddevice InputStream - processes incoming audio"""
        if status:
            logging.info(f"Audio callback status: {status}")

        # Convert to mono if stereo
        mono = np.mean(indata, axis=1) if len(indata.shape) > 1 else indata
        self.audio_buffer.extend(mono.flatten())

    def get_frequency_bands(self, num_bands=20):
        """
        Advanced frequency analysis with spectral flux and perceptual weighting.
        Adapted from music_visualizer.py
        """
        if len(self.audio_buffer) < self.buffer_size:
            return np.zeros(num_bands)

        audio_data = np.array(list(self.audio_buffer))

        # Calculate RMS for noise gating
        rms = np.sqrt(np.mean(audio_data**2))

        # NOISE GATE: If too quiet, return zeros
        if rms < self.noise_floor:
            return np.zeros(num_bands)

        # Track energy history for dynamic threshold
        self.energy_history.append(rms)

        # FFT Analysis with Hanning window
        window = np.hanning(len(audio_data))
        audio_data = audio_data * window

        fft_data = np.fft.rfft(audio_data)
        fft_magnitude = np.abs(fft_data)
        freqs = np.fft.rfftfreq(len(audio_data), 1/self.sample_rate)

        # Spectral flux (onset detection) - detect sudden changes in spectrum
        if self.prev_magnitude is not None and len(self.prev_magnitude) == len(fft_magnitude):
            flux = np.sum(np.maximum(fft_magnitude - self.prev_magnitude, 0))
            spectral_flux = flux / len(fft_magnitude)
            self.spectral_flux_history.append(spectral_flux)

        self.prev_magnitude = fft_magnitude.copy()

        # Perceptually-weighted frequency bands (mel-inspired spacing)
        # More resolution in bass/mid, less in treble (like human hearing)
        band_edges = [
            20, 40, 60, 80, 100, 130, 170, 220, 280, 360,
            460, 600, 800, 1100, 1500, 2100, 3000, 4500, 7000, 11000, 22050
        ]

        band_intensities = []
        band_flux = []

        for i in range(num_bands):
            mask = (freqs >= band_edges[i]) & (freqs < band_edges[i + 1])
            if np.any(mask):
                # Energy in this band
                band_power = np.mean(fft_magnitude[mask])
                band_intensities.append(band_power)

                # Flux (change) in this band
                if self.prev_magnitude is not None:
                    prev_band = self.prev_magnitude[mask]
                    curr_band = fft_magnitude[mask]
                    band_change = np.mean(np.maximum(curr_band - prev_band, 0))
                    band_flux.append(band_change)
                else:
                    band_flux.append(0)
            else:
                band_intensities.append(0)
                band_flux.append(0)

        band_intensities = np.array(band_intensities)
        band_flux = np.array(band_flux)

        # Dynamic normalization based on recent energy history
        if len(self.energy_history) > 5:
            dynamic_ref = np.percentile(list(self.energy_history), 90) * 50
            dynamic_ref = max(dynamic_ref, 5.0)
        else:
            dynamic_ref = 20.0

        band_intensities = band_intensities / dynamic_ref

        # Normalize flux separately
        max_flux = np.max(band_flux)
        if max_flux > 0:
            band_flux = band_flux / max_flux

        # Combine energy + onset information (70% energy, 30% flux)
        band_intensities = band_intensities * 0.7 + band_flux * 0.3

        # Perceptual bass boost
        bass_boost = np.linspace(1.8, 1.0, num_bands)
        band_intensities = band_intensities * bass_boost

        # Compression curve for musical dynamics
        band_intensities = np.power(band_intensities, 0.65) * 1.2

        # Clip to valid range [0, 1]
        band_intensities = np.clip(band_intensities, 0, 1)

        return band_intensities


def run_audio_capture(device_id, sample_rate=44100):
    """
    Background thread function that manages audio capture and FFT processing.
    Runs continuously until thread_running is set to False.
    Supports Stereo Mix capture for system audio on Windows.
    """
    global latest_fft_data, thread_running, audio_stream, audio_analyzer

    try:
        logging.info(f"Starting audio capture on device {device_id}")

        # Initialize analyzer
        audio_analyzer = AudioAnalyzer(sample_rate=sample_rate)

        if device_id is not None:
            # Get device info to determine channels and sample rate
            device_info = sd.query_devices(device_id)
            channels = min(2, device_info['max_input_channels'])

            # Use device's preferred sample rate if different from requested
            device_sample_rate = int(device_info['default_samplerate'])
            if device_sample_rate != sample_rate:
                logging.info(f"Using device sample rate: {device_sample_rate} Hz")
                sample_rate = device_sample_rate
                audio_analyzer.sample_rate = sample_rate

            logging.info(f"Opening device: {device_info['name']}")
            logging.info(f"Channels: {channels}, Sample rate: {sample_rate} Hz")

            # Create audio stream for specified device
            audio_stream = sd.InputStream(
                callback=audio_analyzer.audio_callback,
                device=device_id,
                channels=channels,
                samplerate=sample_rate,
                blocksize=1024
            )
        else:
            # Use default input device
            logging.info("Using default input device")
            audio_stream = sd.InputStream(
                callback=audio_analyzer.audio_callback,
                channels=2,
                samplerate=sample_rate,
                blocksize=1024
            )

        audio_stream.start()
        logging.info("Audio stream started successfully")

        # Main capture loop - runs at ~60 Hz
        while thread_running:
            # Get frequency bands (20 bands)
            fft_data = audio_analyzer.get_frequency_bands(num_bands=20)

            # Update global state with thread safety
            with thread_lock:
                latest_fft_data = fft_data.tolist()  # Convert numpy array to list for JSON

            # Sleep to maintain ~60 Hz update rate
            time.sleep(1.0 / 60.0)

        logging.info("Audio capture stopping...")

    except Exception as e:
        logging.error(f"Audio capture error: {e}", exc_info=True)

    finally:
        # Clean up audio stream
        if audio_stream is not None:
            try:
                audio_stream.stop()
                audio_stream.close()
                logging.info("Audio stream closed")
            except Exception as e:
                logging.error(f"Error closing stream: {e}")

        audio_stream = None

# --- Backend API Routes ---

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/style.css')
def serve_css():
    from flask import send_from_directory
    return send_from_directory('frontend', 'style.css')

@app.route('/script.js')
def serve_js():
    from flask import send_from_directory
    return send_from_directory('frontend', 'script.js')

@app.route('/api/logs')
def get_logs():
    logs = []
    while not log_queue.empty():
        logs.append(log_queue.get_nowait())
    return jsonify(logs)

@app.route('/api/status')
def get_status():
    global orchestrator_thread
    is_running = orchestrator_thread is not None and orchestrator_thread.is_alive()
    track_info = spotify_service.get_current_track() if is_running else None
    
    # Inject live EQ/Tag data from DB if track is playing
    # Inject live EQ/Tag data from DB if track is playing
    track_uri = track_info.get('track_uri') if track_info else None
    
    if track_uri:
        try:
            track_id = track_uri.split(':')[-1]
            profile = archivist.get_song_profile(track_id)
            
            if profile:
                # Add EQ
                track_info['eq'] = {
                    'bass': profile.get('eq_bass', 0.0),
                    'low_mid': profile.get('eq_low_mid', 0.0),
                    'mid': profile.get('eq_mid', 0.0),
                    'high_mid': profile.get('eq_high_mid', 0.0),
                    'treble': profile.get('eq_treble', 0.0)
                }
                
                # Add Tags - Safe Parsing
                tags_string = profile.get('tags') or ''
                track_info['ai_tags'] = [t.strip() for t in tags_string.split(',') if t.strip()]
                
                # Add Genres - Safe Parsing
                genre_tags = set()
                
                artist_gen_str = profile.get('artist_genres') or ''
                if artist_gen_str:
                    genre_tags.update([g.strip() for g in artist_gen_str.split(',') if g.strip()])
                    
                related_gen_str = profile.get('related_artists_genres') or ''
                if related_gen_str:
                    genre_tags.update([g.strip() for g in related_gen_str.split(',') if g.strip()])
                    
                track_info['genre_tags'] = sorted(list(genre_tags))
                
        except Exception as e:
            logging.error(f"Error fetching profile for status: {e}")

    # Fetch Queue (Only if running)
    queue_data = spotify_service.get_queue() if is_running else None
    
    response_data = {
        'orchestrator_running': is_running,
        'current_track': track_info
    }
    
    if queue_data:
        response_data['queue'] = queue_data.get('queue', [])
        
    return jsonify(response_data)

@app.route('/api/orchestrator/start', methods=['POST'])
def start_orchestrator():
    global orchestrator_thread, orchestrator_instance, stop_event
    if orchestrator_thread is None or not orchestrator_thread.is_alive():
        # Verify authentication BEFORE starting orchestrator
        if not spotify_service.is_authenticated():
            logging.warning("Spotify service not authenticated. Attempting authentication...")
            if not spotify_service.authenticate():
                logging.error("Spotify authentication failed. Cannot start orchestrator.")
                return jsonify({'success': False, 'message': 'Spotify authentication failed. Please try again.'}), 500
            logging.info("Spotify authentication successful.")

        # Double-check authentication succeeded
        if not spotify_service.is_authenticated():
            logging.error("Spotify service failed authentication validation after authenticate() returned True.")
            return jsonify({'success': False, 'message': 'Authentication validation failed. Please check your Spotify credentials.'}), 500

        logging.info("Creating orchestrator instance...")
        stop_event.clear()
        orchestrator_instance = Orchestrator(config)

        logging.info("Starting orchestrator thread...")
        orchestrator_thread = threading.Thread(target=run_orchestrator_loop, args=(orchestrator_instance, stop_event))
        orchestrator_thread.daemon = True  # Make thread daemon so it exits when main thread exits
        orchestrator_thread.start()

        logging.info("Orchestrator started successfully.")
        return jsonify({'success': True, 'message': 'Orchestrator started.'})
    return jsonify({'success': False, 'message': 'Orchestrator is already running.'})

def run_orchestrator_loop(instance, stop_event):
    while not stop_event.is_set():
        instance.run_step()
        stop_event.wait(config.polling_interval)
    instance.stop()

@app.route('/api/orchestrator/stop', methods=['POST'])
def stop_orchestrator():
    global orchestrator_thread, stop_event
    if orchestrator_thread and orchestrator_thread.is_alive():
        stop_event.set()
        orchestrator_thread.join() # Wait for thread to finish
        orchestrator_thread = None
        return jsonify({'success': True, 'message': 'Orchestrator stopped.'})
    return jsonify({'success': False, 'message': 'Orchestrator is not running.'})

@app.route('/api/playlists')
def get_playlists():
    try:
        playlists = archivist.get_user_playlists()
        return jsonify({'success': True, 'playlists': playlists})
    except Exception as e:
        logging.error(f"Failed to get playlists: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/library/playlists')
def get_library_playlists():
    """Get user's playlists with cover images for library grid view."""
    try:
        if not spotify_service.is_authenticated():
            return jsonify({'success': False, 'message': 'Not authenticated'}), 401

        playlists = spotify_service.get_user_playlists_with_images()
        if playlists is not None:
            return jsonify({'success': True, 'playlists': playlists})
        else:
            return jsonify({'success': False, 'message': 'Failed to fetch playlists'}), 500
    except Exception as e:
        logging.error(f"Failed to get library playlists: {e}", exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/playlist/<playlist_id>/tracks')
def get_playlist_tracks(playlist_id):
    """Get tracks from a specific playlist."""
    try:
        if not spotify_service.is_authenticated():
            return jsonify({'success': False, 'message': 'Not authenticated'}), 401

        playlist_data = spotify_service.get_playlist_tracks(playlist_id)
        if playlist_data is not None:
            return jsonify({'success': True, 'playlist': playlist_data})
        else:
            return jsonify({'success': False, 'message': 'Failed to fetch playlist tracks'}), 500
    except Exception as e:
        logging.error(f"Failed to get playlist tracks: {e}", exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/archive', methods=['POST'])
def archive_playlist():
    data = request.json
    playlist_id = data.get('playlist_id')
    if not playlist_id:
        return jsonify({'success': False, 'message': 'Playlist ID is required.'}), 400
    
    # Run in a thread to avoid blocking UI
    threading.Thread(target=archivist.run_archive_playlist, args=(playlist_id,)).start()
    return jsonify({'success': True, 'message': f'Archiving started for playlist {playlist_id}.'})

@app.route('/api/generator/stats')
def get_generator_stats():
    stats = generator.get_processing_stats()
    return jsonify({'success': True, 'stats': stats})

@app.route('/api/generator/run', methods=['POST'])
def run_generator():
    # Run in a thread to avoid blocking UI
    threading.Thread(target=generator.run_processing).start()
    return jsonify({'success': True, 'message': 'EQ profile generation started.'})

@app.route('/api/process/playlists', methods=['POST'])
def process_playlists():
    """
    Batch process multiple playlists through the full pipeline:
    1. Archive playlist songs to database
    2. Generate EQ profiles for songs
    3. Generate AI tags for songs
    """
    data = request.json
    playlist_ids = data.get('playlist_ids', [])

    if not playlist_ids:
        return jsonify({'success': False, 'message': 'Playlist IDs are required.'}), 400

    def batch_process():
        """Background processing function for playlist pipeline."""
        for playlist_id in playlist_ids:
            try:
                logging.info(f"[BATCH PROCESS] Starting processing for playlist: {playlist_id}")

                # Step 1: Archive playlist
                logging.info(f"[BATCH PROCESS] Step 1/3: Archiving playlist {playlist_id}...")
                archivist.run_archive_playlist(playlist_id)

                # Step 2: Generate EQ profiles for newly archived songs
                logging.info(f"[BATCH PROCESS] Step 2/3: Generating EQ profiles...")
                success_count, fail_count = generator.process_pending_songs()
                logging.info(f"[BATCH PROCESS] EQ generation complete: {success_count} succeeded, {fail_count} failed")

                # Step 3: Generate tags for songs
                logging.info(f"[BATCH PROCESS] Step 3/3: Generating AI tags...")
                tag_success, tag_fail = tagger.process_pending_songs()
                logging.info(f"[BATCH PROCESS] Tag generation complete: {tag_success} succeeded, {tag_fail} failed")

                logging.info(f"[BATCH PROCESS] ✓ Completed processing playlist {playlist_id}")

            except Exception as e:
                logging.error(f"[BATCH PROCESS] ✗ Failed to process playlist {playlist_id}: {e}")

        logging.info(f"[BATCH PROCESS] === All playlists processed ({len(playlist_ids)} total) ===")

    # Run in background thread
    threading.Thread(target=batch_process, daemon=True).start()

    return jsonify({
        'success': True,
        'message': f'Batch processing started for {len(playlist_ids)} playlist(s).'
    })

@app.route('/api/chat', methods=['POST'])
def chat():
    """
    AI Chat endpoint supporting multiple modes:
    - general: Conversational chat about music, knowledge, recommendations
    - playlist: AI-powered playlist generation using Google Search
    """
    data = request.json
    user_message = data.get('message')
    session_id = data.get('session_id')
    chat_mode = data.get('mode', 'general')  # 'general' or 'playlist'

    if not user_message:
        return jsonify({'success': False, 'message': 'Message is required.'}), 400

    try:
        if chat_mode == 'playlist':
            # Route to playlist generation (uses Google Search + AI curation)
            from src.ai_pipeline import process_playlist_request

            result = process_playlist_request(user_message, session_id)

            # Format response with playlist data
            playlist_tracks = result.get('playlist_tracks', [])
            
            # Check if this is from the new PlaylistBuilder (contains 'playlist_data')
            if 'playlist_data' in result:
                playlist_data = result['playlist_data']
                playlist_tracks = playlist_data.get('tracks', [])
                justification = playlist_data.get('justification', '')
                is_draft = True
            else:
                 # Support legacy return format if needed
                 justification = result.get('justification', '')
                 is_draft = False

            # Build response text that includes the justification and track list
            response_text = justification
            if playlist_tracks:
                response_text += f"\n\n**Generated Playlist ({len(playlist_tracks)} tracks):**\n"
                for i, track in enumerate(playlist_tracks, 1):
                    response_text += f"{i}. {track['name']} by {track['artist']}\n"

            return jsonify({
                'success': True,
                'response_text': response_text,
                'session_id': result.get('session_id'),
                'metadata': {
                    **result.get('metadata', {}),
                    'playlist_tracks': playlist_tracks,
                    'is_playlist': True,
                    'is_draft': is_draft
                }
            })
        elif chat_mode == 'recommendation':
            # Route to recommendation engine
            from src.ai_pipeline import process_recommendation_request

            result = process_recommendation_request(user_message, session_id)

            return jsonify({
                'success': True,
                'response_text': result.get('response_text'),
                'session_id': result.get('session_id'),
                'songs': result.get('songs', []),
                'metadata': result.get('metadata', {})
            })
        else:
            # Route to general chat (conversational AI with music knowledge)
            from src.ai_pipeline import process_chat_message

            result = process_chat_message(user_message, session_id)

            return jsonify({
                'success': True,
                'response_text': result.get('response_text'),
                'session_id': result.get('session_id'),
                'metadata': result.get('metadata', {})
            })
    except Exception as e:
        logging.error(f"Chat request failed: {e}", exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/recommend', methods=['POST'])
def recommend_songs():
    """Get AI-powered song recommendations based on user request."""
    data = request.json
    user_message = data.get('message')
    session_id = data.get('session_id')
    if not user_message:
        return jsonify({'success': False, 'message': 'Message is required.'}), 400

    try:
        # Import the recommendation function
        from src.ai_pipeline import process_recommendation_request

        # Get recommendations
        result = process_recommendation_request(user_message, session_id)

        return jsonify({
            'success': True,
            'response_text': result.get('response_text'),
            'session_id': result.get('session_id'),
            'songs': result.get('songs', []),
            'metadata': result.get('metadata', {})
        })

    except Exception as e:
        logging.error(f"Recommendation request failed: {e}", exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/track/<track_id>/eq', methods=['POST'])
def update_track_eq(track_id):
    """Update EQ settings for a specific track."""
    try:
        # Extract track ID from Spotify URI if needed
        if track_id.startswith('spotify:track:'):
            track_id = track_id.split(':')[2]

        # Get EQ values from request body
        data = request.json
        if not data:
            return jsonify({'success': False, 'message': 'No data provided'}), 400

        # Extract and validate EQ values
        eq_values = {
            'bass': data.get('bass', 0.0),
            'low_mid': data.get('low_mid', 0.0),
            'mid': data.get('mid', 0.0),
            'high_mid': data.get('high_mid', 0.0),
            'treble': data.get('treble', 0.0)
        }

        # Validate values are within acceptable range (-12 to +12 dB)
        for band, value in eq_values.items():
            try:
                value = float(value)
                if value < -12 or value > 12:
                    return jsonify({
                        'success': False,
                        'message': f'EQ value for {band} out of range (-12 to +12 dB)'
                    }), 400
                eq_values[band] = value
            except (ValueError, TypeError):
                return jsonify({
                    'success': False,
                    'message': f'Invalid EQ value for {band}'
                }), 400

        # Update database
        success = archivist.update_song_eq(track_id, eq_values)

        if success:
            logging.info(f"Updated EQ profile for track {track_id}")
            return jsonify({
                'success': True,
                'message': 'EQ profile updated successfully',
                'track_id': track_id,
                'eq': eq_values
            })
        else:
            return jsonify({
                'success': False,
                'message': 'Failed to update EQ profile'
            }), 500

    except Exception as e:
        logging.error(f"Update track EQ failed: {e}", exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/track/<track_id>/eq/regenerate', methods=['POST'])
def regenerate_track_eq(track_id):
    """Regenerate EQ with different values when user dislikes current mix."""
    try:
        # Extract track ID from Spotify URI if needed
        if track_id.startswith('spotify:track:'):
            track_id = track_id.split(':')[2]

        # Get current EQ from request or database
        data = request.json or {}
        current_eq = data.get('current_eq')

        if not current_eq:
            # Fetch from database if not provided
            song_profile = archivist.get_song_profile(track_id)
            if not song_profile:
                return jsonify({
                    'success': False,
                    'message': 'Song not found in database'
                }), 404

            current_eq = {
                'bass': song_profile.get('eq_bass', 0.0),
                'low_mid': song_profile.get('eq_low_mid', 0.0),
                'mid': song_profile.get('eq_mid', 0.0),
                'high_mid': song_profile.get('eq_high_mid', 0.0),
                'treble': song_profile.get('eq_treble', 0.0)
            }

        # Generate new EQ using thumbs down logic
        new_eq = generator.regenerate_different_eq_for_song(track_id, current_eq)

        if new_eq:
            logging.info(f"Regenerated different EQ for track {track_id}")
            return jsonify({
                'success': True,
                'message': 'New EQ profile generated successfully',
                'track_id': track_id,
                'old_eq': current_eq,
                'new_eq': new_eq
            })
        else:
            return jsonify({
                'success': False,
                'message': 'Failed to regenerate EQ profile'
            }), 500

    except Exception as e:
        logging.error(f"Regenerate track EQ failed: {e}", exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/spotify/reauthenticate', methods=['POST'])
def reauthenticate_spotify():
    """Trigger Spotify re-authentication flow."""
    try:
        logging.info("User requested Spotify re-authentication.")
        success = spotify_service.authenticate()
        if success:
            return jsonify({'success': True, 'message': 'Spotify authentication successful.'})
        else:
            return jsonify({'success': False, 'message': 'Spotify authentication failed or was cancelled.'}), 500
    except Exception as e:
        logging.error(f"Re-authentication failed: {e}", exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/spotify/auth-status', methods=['GET'])
def check_auth_status():
    """Check if Spotify service is currently authenticated."""
    try:
        is_auth = spotify_service.is_authenticated()
        return jsonify({
            'success': True,
            'authenticated': is_auth
        })
    except Exception as e:
        logging.error(f"Auth status check failed: {e}", exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/profile/generate', methods=['POST'])
def generate_initial_profile():
    """
    Multi-turn conversational profile generation endpoint using Gemini Function Calling.

    This endpoint manages a conversational flow where the AI learns about the user's
    music preferences and autonomously decides when to create the profile.

    Request Actions:
    - "start": Initialize the conversation (optionally with Spotify context)
    - "message": Continue the conversation with a user response

    Request Body:
    {
        "action": "start" | "message",
        "message": "user's message" (required if action is "message"),
        "session_id": "uuid" (required if action is "message"),
        "include_spotify_data": true (optional, default true for "start")
    }

    Response (Continuing Conversation):
    {
        "success": true,
        "profile_created": false,
        "response_text": "AI's conversational response",
        "session_id": "uuid",
        "turn_count": 2,
        "metadata": {...}
    }

    Response (Profile Created):
    {
        "success": true,
        "profile_created": true,
        "profile_data": {
            "core_tastes": "...",
            "recent_trends": "...",
            "listening_patterns": "...",
            "evolution_notes": "..."
        },
        "session_id": "uuid",
        "turn_count": 5,
        "metadata": {...}
    }
    """
    try:
        data = request.json
        action = data.get('action')

        if not action:
            return jsonify({
                'success': False,
                'message': 'Action is required (start or message)'
            }), 400

        # Import the profile generation function
        from src.ai_pipeline import process_initial_profile_generation

        if action == 'start':
            # Starting a new profile generation conversation
            logging.info("Starting new profile generation conversation")

            # Optionally fetch Spotify top items for context
            include_spotify = data.get('include_spotify_data', True)
            spotify_top_items = None

            if include_spotify:
                try:
                    # Authenticate if needed
                    if not spotify_service.is_authenticated():
                        logging.info("Spotify authentication required for profile generation")
                        if not spotify_service.authenticate():
                            logging.warning("Spotify authentication failed, continuing without Spotify data")
                        else:
                            # Fetch top items
                            spotify_top_items = spotify_service.get_user_top_items(
                                time_range='medium_term',
                                limit=20  # Limit to 20 for context
                            )
                            if spotify_top_items:
                                logging.info(f"Fetched {len(spotify_top_items.get('top_tracks', []))} top tracks and {len(spotify_top_items.get('top_artists', []))} top artists")
                except Exception as e:
                    logging.warning(f"Failed to fetch Spotify data: {e}, continuing without it")
                    spotify_top_items = None

            # Start the conversation
            result = process_initial_profile_generation(
                user_message=None,
                session_id=None,
                spotify_top_items=spotify_top_items
            )

            return jsonify({
                'success': True,
                'profile_created': result.get('profile_created', False),
                'response_text': result.get('response_text'),
                'session_id': result.get('session_id'),
                'turn_count': result.get('turn_count', 0),
                'metadata': result.get('metadata', {})
            })

        elif action == 'message':
            # Continue existing conversation
            user_message = data.get('message')
            session_id = data.get('session_id')

            if not user_message:
                return jsonify({
                    'success': False,
                    'message': 'Message is required when action is "message"'
                }), 400

            if not session_id:
                return jsonify({
                    'success': False,
                    'message': 'Session ID is required when action is "message"'
                }), 400

            logging.info(f"Continuing profile generation conversation (session: {session_id[:8]}...)")

            # Continue the conversation
            result = process_initial_profile_generation(
                user_message=user_message,
                session_id=session_id,
                spotify_top_items=None  # Only include Spotify data on first turn
            )

            # Check if profile was created
            if result.get('profile_created'):
                logging.info("Profile successfully created!")
                return jsonify({
                    'success': True,
                    'profile_created': True,
                    'profile_data': result.get('profile_data'),
                    'session_id': result.get('session_id'),
                    'turn_count': result.get('turn_count', 0),
                    'metadata': result.get('metadata', {})
                })
            else:
                # Conversation continues
                return jsonify({
                    'success': True,
                    'profile_created': False,
                    'response_text': result.get('response_text'),
                    'session_id': result.get('session_id'),
                    'turn_count': result.get('turn_count', 0),
                    'metadata': result.get('metadata', {})
                })

        else:
            return jsonify({
                'success': False,
                'message': f'Invalid action: {action}. Must be "start" or "message"'
            }), 400

    except Exception as e:
        logging.error(f"Profile generation request failed: {e}", exc_info=True)
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


# --- Audio Visualizer API Endpoints ---

@app.route('/api/devices', methods=['GET'])
def get_audio_devices():
    """
    GET /api/devices
    Returns a JSON list of all available audio input devices.
    """
    try:
        analyzer = AudioAnalyzer()
        devices_data = analyzer.list_audio_devices()
        return jsonify(devices_data), 200
    except Exception as e:
        logging.error(f"Failed to get audio devices: {e}", exc_info=True)
        return jsonify({"error": str(e)}), 500


@app.route('/api/start', methods=['POST'])
def start_audio_capture():
    """
    POST /api/start
    Starts audio capture on the specified device.
    Expects JSON body: {"device_id": <int or null>}
    """
    global audio_thread, thread_running

    try:
        # Check if already running
        if thread_running:
            return jsonify({"error": "Audio capture already running"}), 400

        # Get device_id from request
        data = request.get_json()
        device_id = data.get('device_id') if data else None

        # Validate device_id if provided
        if device_id is not None:
            # Device must be an integer
            try:
                device_id = int(device_id)
                devices = sd.query_devices()
                if device_id < 0 or device_id >= len(devices):
                    return jsonify({"error": f"Invalid device_id: {device_id}"}), 400

                device = devices[device_id]
                if device['max_input_channels'] == 0:
                    return jsonify({"error": f"Device {device_id} has no input channels"}), 400
            except (ValueError, TypeError):
                return jsonify({"error": "device_id must be an integer or null"}), 400

        # Start audio thread
        thread_running = True
        audio_thread = threading.Thread(target=run_audio_capture, args=(device_id,), daemon=True)
        audio_thread.start()

        logging.info(f"Started audio capture on device {device_id}")

        return jsonify({
            "status": "started",
            "device_id": device_id
        }), 200

    except Exception as e:
        thread_running = False
        logging.error(f"Failed to start audio capture: {e}", exc_info=True)
        return jsonify({"error": str(e)}), 500


@app.route('/api/stop', methods=['POST'])
def stop_audio_capture():
    """
    POST /api/stop
    Stops audio capture.
    """
    global audio_thread, thread_running

    try:
        if not thread_running:
            return jsonify({"error": "Audio capture not running"}), 400

        # Signal thread to stop
        thread_running = False

        # Wait for thread to finish (with timeout)
        if audio_thread is not None:
            audio_thread.join(timeout=2.0)

        audio_thread = None

        logging.info("Stopped audio capture")

        return jsonify({"status": "stopped"}), 200

    except Exception as e:
        logging.error(f"Failed to stop audio capture: {e}", exc_info=True)
        return jsonify({"error": str(e)}), 500


@app.route('/api/fft', methods=['GET'])
def get_fft_data():
    """
    GET /api/fft
    Returns current FFT data as JSON array (polling endpoint for visualizer).
    Alternative to WebSocket for compatibility with pywebview.
    """
    global latest_fft_data, thread_running

    try:
        # Quick, non-blocking read with timeout
        acquired = thread_lock.acquire(timeout=0.01)
        if acquired:
            try:
                data = latest_fft_data if latest_fft_data is not None else [0.0] * 20
                is_running = thread_running
            finally:
                thread_lock.release()
        else:
            # If we can't acquire lock, return zeros
            data = [0.0] * 20
            is_running = thread_running

        return jsonify({
            "fft_data": data,
            "is_running": is_running
        }), 200
    except Exception as e:
        logging.error(f"Failed to get FFT data: {e}", exc_info=True)
        return jsonify({"error": str(e), "fft_data": [0.0] * 20, "is_running": False}), 200  # Return 200 with error to avoid breaking frontend


# --- WebSocket Endpoint for FFT Streaming ---

@sock.route('/ws/fft')
def websocket_fft(ws):
    """
    WebSocket endpoint that streams FFT data to connected clients.
    Sends JSON arrays of 20 frequency band values at ~60 Hz.
    """
    logging.info("WebSocket client connected")

    try:
        while True:
            # Get latest FFT data with thread safety
            with thread_lock:
                data = latest_fft_data

            # Send data if available
            if data is not None:
                ws.send(json.dumps(data))
            else:
                # Send zeros if no data available
                ws.send(json.dumps([0.0] * 20))

            # Maintain ~60 Hz update rate
            time.sleep(1.0 / 60.0)

    except Exception as e:
        logging.info(f"WebSocket error (likely client disconnected): {e}")

    finally:
        logging.info("WebSocket client disconnected")

# --- Player Control API Endpoints ---

@app.route('/api/player/play', methods=['POST'])
def player_play():
    if spotify_service.resume_playback():
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Failed to resume playback'}), 500

@app.route('/api/player/pause', methods=['POST'])
def player_pause():
    if spotify_service.pause_playback():
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Failed to pause playback'}), 500

@app.route('/api/player/queue', methods=['POST'])
def player_queue():
    data = request.json
    uri = data.get('uri')
    if not uri:
        return jsonify({'success': False, 'message': 'URI is required'}), 400
    
    if spotify_service.add_to_queue(uri):
        return jsonify({'success': True, 'message': 'Added to queue'})
    return jsonify({'success': False, 'message': 'Failed to add to queue'}), 500

@app.route('/api/player/next', methods=['POST'])
def player_next():
    if spotify_service.skip_to_next():
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Failed to skip to next track'}), 500

@app.route('/api/player/previous', methods=['POST'])
def player_previous():
    if spotify_service.skip_to_previous():
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Failed to skip to previous track'}), 500

@app.route('/api/player/seek', methods=['POST'])
def player_seek():
    data = request.json
    position_ms = data.get('position_ms')
    if position_ms is None:
        return jsonify({'success': False, 'message': 'Position required'}), 400
    if spotify_service.seek_to_position(position_ms):
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Failed to seek'}), 500

@app.route('/api/player/shuffle', methods=['POST'])
def player_shuffle():
    if spotify_service.toggle_shuffle():
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Failed to toggle shuffle'}), 500

@app.route('/api/player/repeat', methods=['POST'])
def player_repeat():
    if spotify_service.cycle_repeat():
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Failed to cycle repeat'}), 500

@app.route('/api/playlist/confirm', methods=['POST'])
def confirm_playlist():
    """Endpoint to trigger saving the active draft playlist to Spotify."""
    data = request.json
    session_id = data.get('session_id')
    
    if not session_id:
        return jsonify({'success': False, 'message': 'Session ID is required.'}), 400
        
    try:
        from src.ai_pipeline import active_playlist_builders
        
        if session_id not in active_playlist_builders:
            return jsonify({'success': False, 'message': 'No active playlist draft found for this session.'}), 404
            
        builder = active_playlist_builders[session_id]
        result = builder.save_playlist_to_spotify()
        
        if result.get("status") == "success":
             return jsonify({
                'success': True, 
                'message': f"Playlist active and saved to Spotify! ({result.get('track_count')} tracks)",
                'playlist_url': result.get('playlist_url')
            })
        else:
            return jsonify({'success': False, 'message': result.get('message')}), 500
            
    except Exception as e:
        logging.error(f"Failed to confirm playlist: {e}", exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/player/play', methods=['PUT'])
def play_track():
    """Play a specific track or context."""
    data = request.json
    uri = data.get('uri')
    context_uri = data.get('context_uri')
    offset = data.get('offset')

    if not uri and not context_uri:
        return jsonify({'success': False, 'message': 'URI is required.'}), 400

    try:
        # 1. Start playback on Spotify
        success = spotify_service.play_track(uri, context_uri, offset)
        
        # 2. Log playback locally if it's a track
        if success and uri and uri.startswith('spotify:track:'):
            track_id = uri.split(':')[-1]
            try:
                # Log the play count locally
                archivist.log_song_play(track_id)
                logging.info(f"Logged local play for track {track_id}")
            except Exception as e:
                logging.warning(f"Failed to log local play: {e}")

        if success:
            return jsonify({'success': True, 'message': 'Playback started.'})
        else:
            return jsonify({'success': False, 'message': 'Failed to start playback.'}), 500
    except Exception as e:
        logging.error(f"Play track failed: {e}", exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500

if __name__ == '__main__':
    logging.info("--- Starting EqualizerAI Application ---")
    
    try:
        logging.info("Creating webview window...")
        window = webview.create_window('EqualizerAI', app, width=1200, height=800, resizable=True)
        logging.info("webview window created.")

        logging.info("Starting webview event loop...")
        webview.start(debug=True)
        logging.info("webview event loop stopped.")

    except Exception as e:
        logging.critical(f"--- An unhandled exception occurred: {e} ---", exc_info=True)
        # In case of a critical error, we might want to see the message in the console
        print(f"CRITICAL: An unhandled exception occurred: {e}")
        # Pause to allow user to see the error in the console if running from a .bat file
        input("Press Enter to exit...")

    logging.info("--- EqualizerAI Application has shut down ---")