
import sys
import os
import logging
from unittest.mock import MagicMock, patch

# Add src to path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from src.playlist_builder import PlaylistBuilder
from src.utils import Config

# Mock logging
logging.basicConfig(level=logging.INFO)

def test_playlist_builder_flow():
    print("--- Starting Playlist Builder Verification ---")
    
    # Mock Config
    mock_config = MagicMock(spec=Config)
    mock_config.log_level = 'INFO'
    mock_config.gemini_api_key = "test_key"
    mock_config.spotify_client_id = "test_id"
    mock_config.spotify_client_secret = "test_secret"
    mock_config.spotify_redirect_uri = "test_uri"
    mock_config.database_path = "test.db"

    # Mock Dependencies
    with patch('src.playlist_builder.genai.Client') as MockGenAI, \
         patch('src.playlist_builder.SpotifyService') as MockSpotify, \
         patch('src.playlist_builder.SongArchivist') as MockArchivist:
        
        # Setup GenAI Mock Response
        mock_client = MockGenAI.return_value
        mock_model = mock_client.models
        
        # Mock Response 1: Initial Draft
        mock_response_1 = MagicMock()
        mock_response_1.text = """
        ```json
        {
            "playlist_name": "Workout Mix",
            "description": "High energy tracks",
            "tracks": [
                {"name": "Eye of the Tiger", "artist": "Survivor", "uri": "spotify:track:1", "reason": "Classic"},
                {"name": "Power", "artist": "Kanye West", "uri": "spotify:track:2", "reason": "Hype"}
            ],
            "justification": "Here is a high energy mix for you."
        }
        ```
        """
        
        # Mock Response 2: Refinement
        mock_response_2 = MagicMock()
        mock_response_2.text = """
        ```json
        {
            "tracks": [
                {"name": "Eye of the Tiger", "artist": "Survivor", "uri": "spotify:track:1", "reason": "Kept"},
                {"name": "Stronger", "artist": "Kanye West", "uri": "spotify:track:3", "reason": "Added"}
            ],
            "justification": "Swapped Power for Stronger per request."
        }
        ```
        """
        
        mock_model.generate_content.side_effect = [mock_response_1, mock_response_2]
        
        # Setup Spotify Mock
        mock_spotify = MockSpotify.return_value
        mock_spotify.get_user_top_items.return_value = {'top_tracks': []}
        
        # Setup Archivist Mock
        mock_archivist = MockArchivist.return_value
        mock_archivist.get_top_local_songs.return_value = []

        # --- Test Execution ---
        
        # 1. Initialize
        builder = PlaylistBuilder("test_session_123", mock_config)
        print("✓ Initialization successful")
        
        # 2. Generate Draft
        print("Testing generate_initial_draft...")
        draft_result = builder.generate_initial_draft("Make a workout playlist", user_profile={})
        
        assert draft_result['status'] == 'draft_created'
        assert len(draft_result['tracks']) == 2
        assert draft_result['playlist_name'] == "Workout Mix"
        print("✓ Draft generation successful")
        
        # 3. Refine Draft
        print("Testing refine_draft...")
        refine_result = builder.refine_draft("Change the second song")
        
        assert refine_result['status'] == 'draft_updated'
        assert len(refine_result['tracks']) == 2
        assert refine_result['tracks'][1]['name'] == "Stronger"
        print("✓ Draft refinement successful")
        
        # 4. Save to Spotify (Mocked)
        print("Testing save_playlist_to_spotify...")
        # Mock API calls for save
        mock_spotify._make_api_request.side_effect = [
            {"id": "user_123"}, # Get User
            {"id": "playlist_456", "external_urls": {"spotify": "http://link"}}, # Create Playlist
            {"snapshot_id": "abc"} # Add Tracks
        ]
        
        save_result = builder.save_playlist_to_spotify()
        assert save_result['status'] == 'success'
        assert save_result['playlist_id'] == 'playlist_456'
        print("✓ Save to Spotify successful")
        
    print("--- Verification Complete: All Tests Passed ---")

if __name__ == "__main__":
    try:
        test_playlist_builder_flow()
    except AssertionError as e:
        print(f"FAILED: Assertion Error")
        sys.exit(1)
    except Exception as e:
        print(f"FAILED: {e}")
        sys.exit(1)
