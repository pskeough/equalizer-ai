# EqualizerAI Test Suite

## Overview

This directory contains test suites for various components of EqualizerAI, with a focus on authentication and core functionality.

## Test Files

### `test_spotify_auth.py`

Comprehensive test suite for Spotify authentication flow, covering:

- **Token Management**
  - Loading tokens from disk
  - Saving tokens to disk
  - Handling corrupted token files
  - Token validation logic

- **Authentication Flow**
  - Service initialization
  - Authentication state checking
  - Token refresh with exponential backoff retry
  - Token expiry detection and refresh

- **API Integration**
  - Authenticated API requests
  - Unauthenticated request handling
  - Error handling and retries

- **Orchestrator Integration**
  - Authentication requirements
  - Graceful degradation when not authenticated

## Running Tests

### Unit Tests (Automated)

Run the automated unit tests that don't require user interaction:

```bash
python tests/test_spotify_auth.py --unit
```

### Manual Authentication Test

Run the manual test that requires browser authentication:

```bash
python tests/test_spotify_auth.py --manual
```

**Note:** The manual test will:
1. Open a browser for Spotify authentication
2. Test token persistence across service instances
3. Verify API functionality
4. Confirm token reload works correctly

## Test Requirements

- Python 3.8+
- All dependencies from `requirements.txt`
- Valid Spotify API credentials in `.env` file (for manual tests)

## What the Tests Verify

### Critical Authentication Issues Fixed

These tests verify the fixes for the reported authentication issues:

1. **Immediate Token Invalidation** ✓
   - Tests verify tokens persist immediately after authentication
   - Confirms `is_authenticated()` doesn't invalidate fresh tokens

2. **Token Refresh Logic** ✓
   - Tests exponential backoff retry mechanism
   - Verifies graceful handling of refresh failures
   - Confirms tokens are saved after successful refresh

3. **State Validation** ✓
   - Tests token expiry detection
   - Verifies refresh happens when tokens are near expiry (5 min buffer)
   - Confirms valid tokens aren't unnecessarily refreshed

4. **Error Recovery** ✓
   - Tests handling of corrupted token files
   - Verifies graceful degradation when not authenticated
   - Confirms proper logging of state transitions

## Expected Test Results

All unit tests should pass:
- ✓ Service initialization
- ✓ Token load/save cycle
- ✓ Authentication state checking
- ✓ Token refresh with retry
- ✓ Token validation logic
- ✓ API request handling
- ✓ Orchestrator integration

Manual test should show:
- ✓ Browser authentication successful
- ✓ `is_authenticated()` returns True immediately after auth
- ✓ Tokens persist across service instances
- ✓ API requests work correctly

## Troubleshooting

If tests fail:

1. **Environment Variables**: Ensure `.env` file has valid credentials
2. **Token Files**: Delete `data/spotify_tokens.json` and `.spotify_cache` for fresh start
3. **Network**: Verify internet connection and Spotify API access
4. **Redirect URI**: Ensure redirect URI matches Spotify Developer Dashboard settings

## Adding New Tests

When adding new authentication-related features:

1. Add unit tests to `test_spotify_auth.py`
2. Update this README with new test descriptions
3. Ensure tests cover both success and failure scenarios
4. Add integration tests if the feature affects the orchestrator
