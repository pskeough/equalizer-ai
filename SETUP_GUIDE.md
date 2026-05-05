# EqualizerAI - Quick Setup Guide

## 🚀 Quick Start (New Users)

### First Time Setup

1. **Double-click** `setup_and_launch.bat`
2. The script will automatically:
   - Detect your Python installation
   - Create a virtual environment
   - Install all dependencies
   - Run the configuration wizard
   - Show you the main menu

That's it! The script handles everything automatically.

---

## 📋 What the Script Does

### Automated Setup Steps

1. ✅ **Detects Python** - Finds Python in your PATH automatically
2. ✅ **Creates Virtual Environment** - Isolates dependencies from system Python
3. ✅ **Installs Dependencies** - Installs from `requirements.txt`
4. ✅ **Validates Configuration** - Checks for `config.yaml` and `.env`
5. ✅ **Runs Setup Wizard** - First-time configuration if needed
6. ✅ **Verifies Directories** - Creates `data/` and `logs/` folders
7. ✅ **Checks Equalizer APO** - Verifies audio software installation

---

## 🎯 Main Menu Options

After setup completes, you'll see an interactive menu:

### 1. Run Real-Time EQ Orchestrator
- **What it does:** Monitors Spotify playback in real-time
- **Use when:** You want automatic EQ adjustments while listening
- **Requires:** Spotify running, Equalizer APO installed

### 2. Archive Songs from Spotify
- **What it does:** Imports your Spotify library into local database
- **Use when:** First time setup or when you want to update your library
- **Time:** A few minutes (depends on library size)

### 3. Generate EQ Profiles
- **What it does:** Creates custom EQ settings for your songs
- **Use when:** After archiving songs, before using orchestrator
- **Requires:** Songs in database (run option 2 first)

### 4. Generate Song Tags (AI)
- **What it does:** Uses AI to analyze and tag songs with metadata
- **Use when:** You want enhanced song information for better EQ matching
- **Requires:** Google Gemini API key, songs in database

### 5. Launch Visual UI
- **What it does:** Opens the web-based graphical interface
- **Use when:** You want to interact via web browser instead of terminal
- **Opens:** http://localhost:5000 (default)

### 6. Launch AI Music Chatbot
- **What it does:** Terminal-based conversational interface
- **Use when:** You want to chat about music and control EQ via text
- **Requires:** Google Gemini API key configured

### 7. Run Setup Wizard
- **What it does:** Re-runs the configuration wizard
- **Use when:** You need to change API keys or settings

### 8. Exit
- **What it does:** Closes the application gracefully

---

## ⚙️ Prerequisites

### Required Software

1. **Python 3.8 or higher**
   - Download: https://www.python.org/downloads/
   - ⚠️ **Important:** Check "Add Python to PATH" during installation

2. **Equalizer APO** (Optional but recommended)
   - Download: https://sourceforge.net/projects/equalizerapo/
   - Used for: Real-time audio equalization
   - Works without it, but EQ features will be disabled

### Required API Keys

1. **Spotify Developer Account**
   - Create app: https://developer.spotify.com/dashboard
   - Get: Client ID and Client Secret
   - Set redirect URI: `http://127.0.0.1:8888/callback`

2. **Google Gemini API Key** (Optional)
   - Get key: https://aistudio.google.com/apikey
   - Used for: AI chatbot and song tagging features

---

## 🔧 Troubleshooting

### "Python not found in PATH!"

**Solution:**
- Reinstall Python and check "Add Python to PATH" option
- OR manually add Python to PATH:
  1. Find your Python installation (e.g., `C:\Python312\`)
  2. Add to System PATH environment variable

### "Failed to create virtual environment"

**Solution:**
```bash
python -m pip install --user virtualenv
```

### "Dependencies installation failed"

**Solution:**
- Check internet connection
- Try running manually:
  ```bash
  venv\Scripts\activate
  pip install -r requirements.txt
  ```

### "Equalizer APO not found"

**Impact:** Real-time EQ features won't work
**Solution:**
- Install Equalizer APO from link above
- OR continue without it (other features still work)

### "Spotify authentication failed"

**Solution:**
1. Check your Client ID and Client Secret in `config.yaml`
2. Verify redirect URI is: `http://127.0.0.1:8888/callback`
3. Make sure Spotify app is not in "Development Mode" restrictions

---

## 📁 File Structure

```
EqualizerAI/
├── setup_and_launch.bat    ← **RUN THIS FILE**
├── setup.py                 (Configuration wizard)
├── app.py                   (Flask web UI)
├── requirements.txt         (Python dependencies)
├── config.yaml              (Your configuration - auto-generated)
├── config.example.yaml      (Configuration template)
├── .env                     (Optional: backup for API keys)
├── venv/                    (Virtual environment - auto-created)
├── data/                    (Database files - auto-created)
│   ├── songs.db
│   └── spotify_tokens.json
├── logs/                    (Log files - auto-created)
└── src/                     (Application source code)
    ├── orchestrator.py
    ├── song_archivist.py
    ├── eq_generator.py
    ├── song_tagger.py
    ├── chatbot_cli.py
    └── spotify/
        └── service.py
```

---

## 🔄 Updating EqualizerAI

If you update the code (git pull, download new version):

1. **Just run** `setup_and_launch.bat` again
2. It will automatically:
   - Update dependencies if `requirements.txt` changed
   - Preserve your existing configuration
   - Keep your database intact

---

## 🆚 Differences from Old `startup.bat`

### ✅ Improvements in `setup_and_launch.bat`

| Feature | Old `startup.bat` | New `setup_and_launch.bat` |
|---------|-------------------|----------------------------|
| Python Detection | ❌ Hardcoded path | ✅ Auto-detects |
| Portability | ❌ User-specific | ✅ Works on any system |
| Virtual Environment | ❌ Manual | ✅ Auto-creates |
| Error Handling | ❌ Minimal | ✅ Comprehensive |
| Config Validation | ❌ None | ✅ Full validation |
| First-Run Setup | ❌ Manual | ✅ Automated wizard |
| Status Messages | ⚠️ Basic | ✅ Detailed |
| Menu Options | ✅ 7 options | ✅ 8 options (added setup) |

### Migration Notes

- **Old file:** Keep `startup.bat` as backup if desired
- **New file:** Use `setup_and_launch.bat` going forward
- **Configuration:** Automatically uses existing `config.yaml`
- **Database:** Preserves all existing data

---

## 💡 Tips

1. **First time?** Run option 2 (Archive Songs) before option 1 (Orchestrator)
2. **Best experience:** Run option 3 (Generate EQ Profiles) after archiving
3. **AI features:** Optional but enhance the experience significantly
4. **Web UI vs Terminal:** Option 5 (Visual UI) is more user-friendly
5. **Background monitoring:** Option 1 keeps running until you stop it

---

## 📞 Getting Help

If you encounter issues:

1. Check the `logs/` directory for error details
2. Verify all prerequisites are installed
3. Try running the setup wizard again (option 7)
4. Check that API keys are correctly configured in `config.yaml`

---

## 🎵 Enjoy Your Music!

The setup is complete. Now you can:
- Let AI analyze your music taste
- Get personalized EQ profiles
- Control everything through voice/chat
- Enjoy automatic EQ adjustments while listening to Spotify

**Happy listening! 🎧**
