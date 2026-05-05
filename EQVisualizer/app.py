"""
EQVisualizer Flask Backend Server
Captures system audio, processes FFT, and streams frequency data via WebSocket
"""
import numpy as np
import sounddevice as sd
from flask import Flask, jsonify, request
from flask_sock import Sock
import threading
import time
import json
from collections import deque

# Initialize Flask and Flask-Sock
app = Flask(__name__, static_folder='static', static_url_path='')
sock = Sock(app)

# Global state for audio capture
audio_analyzer = None
audio_thread = None
audio_stream = None
latest_fft_data = None
thread_lock = threading.Lock()
thread_running = False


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
                    print(f"[DEVICE LIST] Found Stereo Mix device: {stereo_mix_name} (ID: {i})")
                    break

        # Add special "System Audio" option if we found Stereo Mix
        if stereo_mix_id is not None:
            device_list.append({
                "id": stereo_mix_id,
                "name": f"🔊 System Audio (What You Hear) - {stereo_mix_name}",
                "input_channels": 2,
                "output_channels": 0,
                "default_samplerate": devices[stereo_mix_id]['default_samplerate'],
                "is_loopback": True
            })
        else:
            print("[DEVICE LIST] Warning: No Stereo Mix device found. Enable it in Windows Sound settings.")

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
            print(f"[AUDIO] Status: {status}")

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
        print(f"[AUDIO THREAD] Starting capture on device {device_id}")

        # Initialize analyzer
        audio_analyzer = AudioAnalyzer(sample_rate=sample_rate)

        if device_id is not None:
            # Get device info to determine channels and sample rate
            device_info = sd.query_devices(device_id)
            channels = min(2, device_info['max_input_channels'])

            # Use device's preferred sample rate if different from requested
            device_sample_rate = int(device_info['default_samplerate'])
            if device_sample_rate != sample_rate:
                print(f"[AUDIO THREAD] Using device sample rate: {device_sample_rate} Hz")
                sample_rate = device_sample_rate
                audio_analyzer.sample_rate = sample_rate

            print(f"[AUDIO THREAD] Opening device: {device_info['name']}")
            print(f"[AUDIO THREAD] Channels: {channels}, Sample rate: {sample_rate} Hz")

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
            print("[AUDIO THREAD] Using default input device")
            audio_stream = sd.InputStream(
                callback=audio_analyzer.audio_callback,
                channels=2,
                samplerate=sample_rate,
                blocksize=1024
            )

        audio_stream.start()
        print(f"[AUDIO THREAD] Stream started successfully")

        # Main capture loop - runs at ~60 Hz
        while thread_running:
            # Get frequency bands (20 bands)
            fft_data = audio_analyzer.get_frequency_bands(num_bands=20)

            # Update global state with thread safety
            with thread_lock:
                latest_fft_data = fft_data.tolist()  # Convert numpy array to list for JSON

            # Sleep to maintain ~60 Hz update rate
            time.sleep(1.0 / 60.0)

        print("[AUDIO THREAD] Stopping...")

    except Exception as e:
        print(f"[AUDIO THREAD ERROR] {e}")
        import traceback
        traceback.print_exc()

    finally:
        # Clean up audio stream
        if audio_stream is not None:
            try:
                audio_stream.stop()
                audio_stream.close()
                print("[AUDIO THREAD] Stream closed")
            except Exception as e:
                print(f"[AUDIO THREAD] Error closing stream: {e}")

        audio_stream = None


# API Endpoints

@app.route('/')
def index():
    """
    Serve the main index.html page.
    """
    from flask import send_from_directory
    return send_from_directory(app.static_folder, 'index.html')


@app.route('/api/devices', methods=['GET'])
def get_devices():
    """
    GET /api/devices
    Returns a JSON list of all available audio input devices.
    """
    try:
        analyzer = AudioAnalyzer()
        devices_data = analyzer.list_audio_devices()
        return jsonify(devices_data), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/api/start', methods=['POST'])
def start_capture():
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

        print(f"[API] Started audio capture on device {device_id}")

        return jsonify({
            "status": "started",
            "device_id": device_id
        }), 200

    except Exception as e:
        thread_running = False
        return jsonify({"error": str(e)}), 500


@app.route('/api/stop', methods=['POST'])
def stop_capture():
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

        print("[API] Stopped audio capture")

        return jsonify({"status": "stopped"}), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500


# WebSocket route for streaming FFT data

@sock.route('/ws/fft')
def websocket_fft(ws):
    """
    WebSocket endpoint that streams FFT data to connected clients.
    Sends JSON arrays of 20 frequency band values at ~60 Hz.
    """
    print("[WEBSOCKET] Client connected")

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
        print(f"[WEBSOCKET] Error: {e}")

    finally:
        print("[WEBSOCKET] Client disconnected")


# Main entry point

if __name__ == '__main__':
    print("="*60)
    print("EQVisualizer Backend Server")
    print("="*60)
    print("Starting Flask server on http://localhost:5000")
    print("")
    print("API Endpoints:")
    print("  GET  /api/devices - List audio input devices")
    print("  POST /api/start   - Start audio capture")
    print("  POST /api/stop    - Stop audio capture")
    print("")
    print("WebSocket:")
    print("  WS   /ws/fft      - Stream FFT data")
    print("="*60)

    # Run Flask server
    app.run(host='0.0.0.0', port=5000, debug=True)
