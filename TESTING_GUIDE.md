# Testing Guide - Spotify Authentication Fix

## Quick Start: Verify the Fix

Follow these steps to verify the authentication issue is resolved:

### Step 1: Clean Previous Authentication

```bash
# Delete old token files for a fresh start
del data\spotify_tokens.json
del .spotify_cache
```

### Step 2: Run Automated Tests

```bash
# Run the unit test suite
python tests/test_spotify_auth.py --unit
```

**Expected Result:** All tests should pass ✓

### Step 3: Test Manual Authentication Flow

```bash
# Run the manual authentication test
python tests/test_spotify_auth.py --manual
```

**Expected Output:**
```
================================================================================================
MANUAL AUTHENTICATION FLOW TEST
================================================================================================

This test will open a browser window for Spotify authentication.
You will need to authorize the application.

1. Testing initial authentication...
   Not authenticated. Starting auth flow...
   Opening browser for Spotify authorization...
   Waiting for authorization callback at http://127.0.0.1:8888/callback...
   Spotify authentication successful!
   ✓ Authentication successful!

2. Testing is_authenticated() after successful auth...
   ✓ is_authenticated() returns True

3. Testing API request (get current track)...
   ✓ Successfully retrieved track: [Your Current Song Name]

4. Testing token persistence...
   Creating new service instance to test token reload...
   ✓ Tokens persisted and loaded successfully

================================================================================================
MANUAL TEST COMPLETE
================================================================================================
```

### Step 4: Test the Full Application

```bash
# Start the full application
python app.py
```

**In the UI:**

1. Click **"Start Orchestrator"**
2. Browser should open for Spotify authentication (if first time)
3. Authorize the application
4. Check the logs panel in the UI

**Expected Logs:**
```
[INFO] SpotifyService initialized. Token file: ...
[INFO] Spotify authentication successful! Token expires in 3600 seconds
[INFO] Creating orchestrator instance...
[INFO] Starting orchestrator thread...
[INFO] Orchestrator started successfully.
[INFO] Orchestrator (v2) initialized successfully
```

**Should NOT see:**
```
[WARNING] Spotify service not authenticated. Skipping this cycle.  ❌ BAD
```

### Step 5: Verify EQ Application

1. Start playing a song on Spotify
2. Watch the logs in the UI

**Expected Logs:**
```
[INFO] ♪ Now playing: [Song Name] - [Artist Name]
[INFO] Found pre-computed EQ profile.
  EQ Applied:
    Bass (60Hz):      [████████░░░░] +2.5 dB
    Low-Mid (250Hz):  [████░░░░░░░░] +1.2 dB
    Mid (1kHz):       [██████████░░] +3.0 dB
    High-Mid (4kHz):  [░░░░░░░████] -1.5 dB
    Treble (12kHz):   [████████████] +4.0 dB
```

## Troubleshooting

### Issue: Tests Fail with "Spotify credentials not found"

**Solution:**
1. Ensure you have a `.env` file in the project root
2. Verify it contains:
   ```
   SPOTIFY_CLIENT_ID=your_client_id
   SPOTIFY_CLIENT_SECRET=your_client_secret
   SPOTIFY_REDIRECT_URI=http://127.0.0.1:8888/callback
   ```
3. Get credentials from [Spotify Developer Dashboard](https://developer.spotify.com/dashboard)

### Issue: "Authentication failed or was cancelled"

**Possible Causes:**

1. **Redirect URI Mismatch**
   - Check Spotify Developer Dashboard settings
   - Ensure redirect URI is exactly: `http://127.0.0.1:8888/callback`
   - Note: Use `127.0.0.1`, not `localhost`

2. **Port Already in Use**
   - Close any application using port 8888
   - Check with: `netstat -ano | findstr :8888` (Windows)

3. **Browser Issues**
   - Try a different browser
   - Disable ad blockers
   - Clear cookies for `spotify.com`

### Issue: "Token refresh failed"

**Possible Causes:**

1. **Network Issues**
   - Check internet connection
   - Verify Spotify API is accessible
   - Try disabling VPN temporarily

2. **Invalid Credentials**
   - Verify client secret in `.env` is correct
   - Regenerate credentials in Spotify Dashboard if needed

3. **Token Expired**
   - Run: `service.clear_tokens()` to force fresh authentication

### Issue: Orchestrator Still Skips Cycles

**Debug Steps:**

1. **Enable Debug Logging:**
   ```python
   import logging
   logging.basicConfig(level=logging.DEBUG)
   ```

2. **Check Token File:**
   ```python
   import json
   with open('data/spotify_tokens.json', 'r') as f:
       print(json.dumps(json.load(f), indent=2))
   ```

3. **Verify Authentication State:**
   ```python
   from src.spotify.service import SpotifyService
   service = SpotifyService()
   print(f"Authenticated: {service.is_authenticated()}")
   print(f"Access Token: {bool(service.access_token)}")
   print(f"Refresh Token: {bool(service.refresh_token)}")
   print(f"Expires At: {service.token_expires_at}")
   ```

4. **Force Clear and Re-auth:**
   ```python
   service.clear_tokens()
   service.authenticate()
   ```

## What Changed - Quick Reference

### Before (Broken):
```python
def is_authenticated(self) -> bool:
    return self.access_token is not None and self._ensure_valid_token()
    # ❌ Problem: _ensure_valid_token() called every time,
    #    could invalidate fresh tokens
```

### After (Fixed):
```python
def is_authenticated(self) -> bool:
    # Quick checks first
    if not self.access_token or not self.refresh_token:
        return False
    if not self.token_expires_at:
        return False
    # ✓ Only validate when we have all required data
    return self._ensure_valid_token()
```

### Key Improvements:

1. **Token Validation Logic**: Only refreshes when actually near expiry (5 min buffer)
2. **Retry Mechanism**: Exponential backoff (1s, 2s, 4s) for transient failures
3. **Comprehensive Logging**: Track every token state transition
4. **Error Handling**: Graceful degradation and clear error messages
5. **Test Coverage**: Extensive unit and integration tests

## Success Criteria

After the fix, you should see:

✅ Authentication succeeds on first try
✅ `is_authenticated()` returns `True` immediately after auth
✅ Tokens persist across app restarts
✅ Token refresh works automatically before expiry
✅ Orchestrator runs without authentication warnings
✅ EQ profiles apply correctly to playing tracks
✅ Logs are clear and informative

## Need More Help?

1. **Check the logs**: Look for ERROR or WARNING messages
2. **Run debug test**: `python tests/test_spotify_auth.py --manual`
3. **Read the summary**: See [SPOTIFY_AUTH_FIX_SUMMARY.md](SPOTIFY_AUTH_FIX_SUMMARY.md)
4. **Check test documentation**: See [tests/README.md](tests/README.md)

## Quick Commands Reference

```bash
# Clean authentication
del data\spotify_tokens.json && del .spotify_cache

# Run unit tests
python tests/test_spotify_auth.py --unit

# Run manual auth test
python tests/test_spotify_auth.py --manual

# Start application
python app.py

# Enable debug logging (in Python)
import logging; logging.basicConfig(level=logging.DEBUG)
```

---

**Note:** All tests should complete successfully before deploying. If any test fails, refer to the troubleshooting section above.
