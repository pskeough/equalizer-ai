# EqualizerAI

EqualizerAI is a real-time audio equalization orchestrator that dynamically adjusts your Spotify listening experience based on AI-driven song analysis and personalized user profiles. It bridges the gap between streaming audio and advanced DSP (Digital Signal Processing) like Equalizer APO.

## Core Features

- **Real-Time EQ Orchestration:** Automatically detects the current Spotify track and applies optimal EQ settings in real-time.
- **AI-Powered Song Tagging:** Leverages Google's Gemini models to analyze track characteristics (mood, genre, atmosphere) for precise equalization.
- **Library Archival:** Imports and manages your entire Spotify library in a local SQLite database for fast retrieval and analysis.
- **Multi-Interface Control:**
  - **Visual Web UI:** A Flask-based dashboard for managing profiles and settings.
  - **AI Music Chatbot:** A conversational terminal interface for natural language music control.
- **Automated Configuration:** Includes a comprehensive setup wizard and environment validator for easy deployment on Windows systems.

## Tech Stack

- **Backend:** Python, Flask
- **Audio Control:** Equalizer APO Integration
- **AI:** Google Gemini (Generative AI)
- **API:** Spotify Web API
- **Data:** SQLite, YAML Configuration

## Prerequisites

1. **Python 3.8+**
2. **Equalizer APO** (for real-time audio adjustments)
3. **Spotify Developer Account** (Client ID/Secret)
4. **Google Gemini API Key** (for AI features)

*Note: Developed as a portfolio project. See the [Setup Guide](SETUP_GUIDE.md) for detailed installation instructions.*


---

[View Project on GitHub](https://github.com/pskeough/equalizer-ai)


---

[View Project on GitHub](https://github.com/pskeough/equalizer-ai)
