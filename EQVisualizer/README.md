# EQVisualizer Prototype

A standalone audio equalizer visualizer prototype that captures system audio and displays real-time frequency spectrum visualization in a web browser.

## Purpose

This is an independent prototype for testing and developing an audio visualization interface. It demonstrates real-time audio frequency analysis and visualization capabilities that may be integrated into a larger application in the future.

## Prerequisites

### Audio Device Configuration

To capture system audio (e.g., music playing from Spotify, YouTube, etc.), you need a **loopback audio device**:

- **Windows**: Enable "Stereo Mix" in your sound settings
  1. Right-click the speaker icon in the system tray
  2. Select "Sound settings" → "Sound Control Panel"
  3. Go to the "Recording" tab
  4. Right-click and enable "Show Disabled Devices"
  5. Enable "Stereo Mix" and set as default recording device

- **macOS**: Use BlackHole or similar virtual audio device
- **Linux**: Use PulseAudio loopback module

### Python Requirements

- Python 3.7 or higher

## Setup

1. Install the required dependencies:
   ```bash
   pip install -r requirements.txt
   ```

## Running the Application

1. Start the Flask server:
   ```bash
   python app.py
   ```

2. Open your web browser and navigate to:
   ```
   http://localhost:5000
   ```

3. The visualizer will begin capturing and displaying audio from your default recording device (Stereo Mix/loopback).

## Features

- Real-time audio frequency spectrum analysis
- WebSocket-based communication for low-latency updates
- Browser-based visualization (no additional client installation required)

## Project Structure

```
EQVisualizer/
├── app.py              # Flask server and audio processing
├── static/             # Frontend assets (HTML, CSS, JavaScript)
├── requirements.txt    # Python dependencies
└── README.md          # This file
```

## Notes

- This prototype is designed to be completely standalone and self-contained
- Ensure your audio loopback device is properly configured before running
- The visualizer captures audio at the system level, so any playing audio will be visualized
