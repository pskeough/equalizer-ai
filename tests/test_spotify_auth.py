"""
Comprehensive test suite for Spotify authentication flow
Tests token validation, refresh logic, and orchestrator integration
"""

import sys
import os
from pathlib import Path
import unittest
from unittest.mock import Mock, patch, MagicMock
from datetime import datetime, timedelta
import json

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from src.spotify.service import SpotifyService


class TestSpotifyAuthFlow(unittest.TestCase):
    """Test suite for Spotify authentication and token management"""

    def setUp(self):
        """Set up test environment before each test"""
        # Mock environment variables
        self.env_patcher = patch.dict(os.environ, {
            'SPOTIFY_CLIENT_ID': 'test_client_id',
            'SPOTIFY_CLIENT_SECRET': 'test_client_secret',
            'SPOTIFY_REDIRECT_URI': 'http://localhost:8888/callback'
        })
        self.env_patcher.start()

        # Create a temporary token file path for testing
        self.test_token_file = project_root / "data" / "test_spotify_tokens.json"
        self.test_cache_file = project_root / ".test_spotify_cache"

    def tearDown(self):
        """Clean up after each test"""
        self.env_patcher.stop()

        # Clean up test files
        if self.test_token_file.exists():
            self.test_token_file.unlink()
        if self.test_cache_file.exists():
            self.test_cache_file.unlink()

    @patch('src.spotify.service.SpotifyService._load_tokens')
    def test_service_initialization(self, mock_load_tokens):
        """Test that SpotifyService initializes correctly"""
        service = SpotifyService()

        self.assertEqual(service.client_id, 'test_client_id')
        self.assertEqual(service.client_secret, 'test_client_secret')
        self.assertEqual(service.redirect_uri, 'http://localhost:8888/callback')
        mock_load_tokens.assert_called_once()

    def test_token_load_valid_tokens(self):
        """Test loading valid tokens from disk"""
        # Create a valid token file
        token_data = {
            'access_token': 'test_access_token',
            'refresh_token': 'test_refresh_token',
            'expires_at': (datetime.now() + timedelta(hours=1)).isoformat()
        }

        self.test_token_file.parent.mkdir(parents=True, exist_ok=True)
        with open(self.test_token_file, 'w') as f:
            json.dump(token_data, f)

        # Mock the BASE_DIR to point to our test location
        with patch('src.spotify.service.BASE_DIR', project_root):
            service = SpotifyService()
            # Override the instance's token_file path after initialization
            service.token_file = self.test_token_file
            service._load_tokens()

            self.assertEqual(service.access_token, 'test_access_token')
            self.assertEqual(service.refresh_token, 'test_refresh_token')
            self.assertIsNotNone(service.token_expires_at)

    def test_token_load_corrupted_file(self):
        """Test handling of corrupted token file"""
        # Create a corrupted token file
        self.test_token_file.parent.mkdir(parents=True, exist_ok=True)
        with open(self.test_token_file, 'w') as f:
            f.write("invalid json {{{")

        with patch('src.spotify.service.BASE_DIR', project_root):
            service = SpotifyService()
            # Override the instance's token_file path after initialization
            service.token_file = self.test_token_file
            service._load_tokens()

            # Should handle corruption gracefully
            self.assertIsNone(service.access_token)
            self.assertIsNone(service.refresh_token)
            self.assertIsNone(service.token_expires_at)

    def test_token_save(self):
        """Test saving tokens to disk"""
        with patch('src.spotify.service.BASE_DIR', project_root):
            service = SpotifyService()
            service.token_file = self.test_token_file

            # Set tokens
            service.access_token = 'new_access_token'
            service.refresh_token = 'new_refresh_token'
            service.token_expires_at = datetime.now() + timedelta(hours=1)

            # Save tokens
            service._save_tokens()

            # Verify file exists and contains correct data
            self.assertTrue(self.test_token_file.exists())

            with open(self.test_token_file, 'r') as f:
                data = json.load(f)

            self.assertEqual(data['access_token'], 'new_access_token')
            self.assertEqual(data['refresh_token'], 'new_refresh_token')
            self.assertIsNotNone(data['expires_at'])

    def test_is_authenticated_no_tokens(self):
        """Test authentication check with no tokens"""
        with patch('src.spotify.service.BASE_DIR', project_root):
            service = SpotifyService()
            service.access_token = None
            service.refresh_token = None

            self.assertFalse(service.is_authenticated())

    def test_is_authenticated_missing_expiry(self):
        """Test authentication check with missing expiry time"""
        with patch('src.spotify.service.BASE_DIR', project_root):
            service = SpotifyService()
            service.access_token = 'test_token'
            service.refresh_token = 'test_refresh'
            service.token_expires_at = None

            self.assertFalse(service.is_authenticated())

    def test_is_authenticated_valid_token(self):
        """Test authentication check with valid token"""
        with patch('src.spotify.service.BASE_DIR', project_root):
            service = SpotifyService()
            service.access_token = 'test_token'
            service.refresh_token = 'test_refresh'
            service.token_expires_at = datetime.now() + timedelta(hours=1)

            # Should be authenticated with valid token
            self.assertTrue(service.is_authenticated())

    @patch('src.spotify.service.requests.post')
    def test_token_refresh_success(self, mock_post):
        """Test successful token refresh"""
        # Mock successful refresh response
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            'access_token': 'new_access_token',
            'expires_in': 3600
        }
        mock_post.return_value = mock_response

        with patch('src.spotify.service.BASE_DIR', project_root):
            service = SpotifyService()
            service.token_file = self.test_token_file
            service.access_token = 'old_token'
            service.refresh_token = 'refresh_token'
            service.token_expires_at = datetime.now() - timedelta(minutes=1)  # Expired

            result = service._refresh_access_token()

            self.assertTrue(result)
            self.assertEqual(service.access_token, 'new_access_token')
            mock_post.assert_called_once()

    @patch('src.spotify.service.requests.post')
    def test_token_refresh_failure_with_retry(self, mock_post):
        """Test token refresh failure with exponential backoff retry"""
        # Mock failed refresh response
        mock_response = Mock()
        mock_response.status_code = 401
        mock_response.text = 'Invalid refresh token'
        mock_response.raise_for_status.side_effect = Exception('Refresh failed')

        # Create a mock response object for requests.exceptions.RequestException
        from requests.exceptions import RequestException
        mock_exception = RequestException('Refresh failed')
        mock_exception.response = mock_response
        mock_response.raise_for_status.side_effect = mock_exception
        mock_post.return_value = mock_response

        with patch('src.spotify.service.BASE_DIR', project_root):
            with patch('src.spotify.service.time.sleep') as mock_sleep:  # Speed up test
                service = SpotifyService()
                service.token_file = self.test_token_file
                service.access_token = 'old_token'
                service.refresh_token = 'invalid_refresh_token'
                service.token_expires_at = datetime.now() - timedelta(minutes=1)

                result = service._refresh_access_token(max_retries=2)

                self.assertFalse(result)
                self.assertIsNone(service.access_token)
                self.assertIsNone(service.refresh_token)
                # Should have retried 3 times total (initial + 2 retries)
                self.assertEqual(mock_post.call_count, 3)

    def test_ensure_valid_token_near_expiry(self):
        """Test that token is refreshed when near expiry"""
        with patch('src.spotify.service.BASE_DIR', project_root):
            service = SpotifyService()
            service.access_token = 'old_token'
            service.refresh_token = 'refresh_token'
            service.token_expires_at = datetime.now() + timedelta(minutes=3)  # Near expiry

            with patch.object(service, '_refresh_access_token', return_value=True) as mock_refresh:
                result = service._ensure_valid_token()

                self.assertTrue(result)
                mock_refresh.assert_called_once()

    def test_ensure_valid_token_still_valid(self):
        """Test that token is not refreshed when still valid"""
        with patch('src.spotify.service.BASE_DIR', project_root):
            service = SpotifyService()
            service.access_token = 'valid_token'
            service.refresh_token = 'refresh_token'
            service.token_expires_at = datetime.now() + timedelta(hours=1)  # Still valid

            with patch.object(service, '_refresh_access_token') as mock_refresh:
                result = service._ensure_valid_token()

                self.assertTrue(result)
                mock_refresh.assert_not_called()

    def test_clear_tokens(self):
        """Test clearing all tokens"""
        # Create token files
        self.test_token_file.parent.mkdir(parents=True, exist_ok=True)
        with open(self.test_token_file, 'w') as f:
            json.dump({'access_token': 'test'}, f)

        self.test_cache_file.touch()

        with patch('src.spotify.service.BASE_DIR', project_root):
            service = SpotifyService()
            service.token_file = self.test_token_file
            service.spotipy_cache_file = self.test_cache_file
            service.access_token = 'test_token'
            service.refresh_token = 'test_refresh'
            service.token_expires_at = datetime.now()

            service.clear_tokens()

            # Verify all tokens cleared
            self.assertIsNone(service.access_token)
            self.assertIsNone(service.refresh_token)
            self.assertIsNone(service.token_expires_at)

            # Verify files deleted
            self.assertFalse(self.test_token_file.exists())
            self.assertFalse(self.test_cache_file.exists())

    @patch('src.spotify.service.requests.get')
    def test_api_request_unauthenticated(self, mock_get):
        """Test API request when not authenticated"""
        with patch('src.spotify.service.BASE_DIR', project_root):
            service = SpotifyService()
            service.access_token = None

            result = service._make_api_request('me/player/currently-playing')

            self.assertIsNone(result)
            mock_get.assert_not_called()

    @patch('src.spotify.service.requests.get')
    def test_api_request_success(self, mock_get):
        """Test successful API request"""
        # Mock successful API response
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {'item': {'name': 'Test Track'}}
        mock_get.return_value = mock_response

        with patch('src.spotify.service.BASE_DIR', project_root):
            service = SpotifyService()
            service.access_token = 'valid_token'
            service.refresh_token = 'refresh_token'
            service.token_expires_at = datetime.now() + timedelta(hours=1)

            result = service._make_api_request('me/player/currently-playing')

            self.assertIsNotNone(result)
            self.assertEqual(result['item']['name'], 'Test Track')
            mock_get.assert_called_once()


class TestOrchestratorIntegration(unittest.TestCase):
    """Test orchestrator integration with authentication"""

    def setUp(self):
        """Set up test environment"""
        self.env_patcher = patch.dict(os.environ, {
            'SPOTIFY_CLIENT_ID': 'test_client_id',
            'SPOTIFY_CLIENT_SECRET': 'test_client_secret',
            'SPOTIFY_REDIRECT_URI': 'http://localhost:8888/callback'
        })
        self.env_patcher.start()

    def tearDown(self):
        """Clean up"""
        self.env_patcher.stop()

    def test_orchestrator_skip_when_not_authenticated(self):
        """Test that orchestrator skips cycle when not authenticated"""
        # Import here to avoid module-level import issues
        import sys
        sys.path.insert(0, str(project_root / 'src'))

        from orchestrator import Orchestrator
        from utils import Config

        # Mock all the dependencies
        with patch('orchestrator.SpotifyService') as mock_spotify_service, \
             patch('orchestrator.SongArchivist') as mock_archivist, \
             patch('orchestrator.AudioController') as mock_audio, \
             patch('orchestrator.EQGenerator') as mock_generator:

            # Configure mock spotify service
            mock_service_instance = Mock()
            mock_service_instance.is_authenticated.return_value = False
            mock_spotify_service.return_value = mock_service_instance

            config = Config()
            orchestrator = Orchestrator(config)

            # Run a step - should skip without errors
            orchestrator.run_step()

            # Verify is_authenticated was called
            mock_service_instance.is_authenticated.assert_called()

            # Should not raise any exceptions
            self.assertIsNotNone(orchestrator)


def run_manual_auth_test():
    """
    Manual test for full authentication flow.
    This requires user interaction and should be run separately.
    """
    print("\n" + "=" * 80)
    print("MANUAL AUTHENTICATION FLOW TEST")
    print("=" * 80 + "\n")

    print("This test will open a browser window for Spotify authentication.")
    print("You will need to authorize the application.\n")

    # Load environment variables from project root
    from dotenv import load_dotenv
    env_file = project_root / ".env"

    if not env_file.exists():
        print(f"ERROR: .env file not found at {env_file}")
        print("\nPlease create a .env file in the project root with:")
        print("  SPOTIFY_CLIENT_ID=your_client_id")
        print("  SPOTIFY_CLIENT_SECRET=your_client_secret")
        print("  SPOTIFY_REDIRECT_URI=http://127.0.0.1:8888/callback")
        return

    load_dotenv(env_file)

    # Verify environment variables are loaded
    if not os.getenv('SPOTIFY_CLIENT_ID') or not os.getenv('SPOTIFY_CLIENT_SECRET'):
        print("ERROR: Spotify credentials not found in .env file")
        print(f"Checked file: {env_file}")
        print("\nPlease ensure your .env file contains:")
        print("  SPOTIFY_CLIENT_ID=your_client_id")
        print("  SPOTIFY_CLIENT_SECRET=your_client_secret")
        print("  SPOTIFY_REDIRECT_URI=http://127.0.0.1:8888/callback")
        return

    service = SpotifyService()

    print("1. Testing initial authentication...")
    if not service.is_authenticated():
        print("   Not authenticated. Starting auth flow...")
        if service.authenticate():
            print("   [OK] Authentication successful!")
        else:
            print("   [FAIL] Authentication failed!")
            return
    else:
        print("   Already authenticated with valid tokens")

    print("\n2. Testing is_authenticated() after successful auth...")
    if service.is_authenticated():
        print("   [OK] is_authenticated() returns True")
    else:
        print("   [FAIL] is_authenticated() returns False (UNEXPECTED!)")
        return

    print("\n3. Testing API request (get current track)...")
    track = service.get_current_track()
    if track:
        print(f"   [OK] Successfully retrieved track: {track.get('name', 'Unknown')}")
    else:
        print("   [WARN] No track currently playing (or not authenticated)")

    print("\n4. Testing token persistence...")
    print("   Creating new service instance to test token reload...")
    service2 = SpotifyService()
    if service2.is_authenticated():
        print("   [OK] Tokens persisted and loaded successfully")
    else:
        print("   [FAIL] Tokens did not persist (ISSUE FOUND!)")

    print("\n" + "=" * 80)
    print("MANUAL TEST COMPLETE")
    print("=" * 80 + "\n")


if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description='Test Spotify authentication')
    parser.add_argument('--manual', action='store_true',
                        help='Run manual authentication test (requires user interaction)')
    parser.add_argument('--unit', action='store_true',
                        help='Run unit tests')

    args = parser.parse_args()

    if args.manual:
        run_manual_auth_test()
    elif args.unit:
        # Run unit tests
        unittest.main(argv=[''], verbosity=2)
    else:
        print("Usage:")
        print("  --unit    Run automated unit tests")
        print("  --manual  Run manual authentication flow test (requires user interaction)")
