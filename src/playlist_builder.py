"""
Interactive Playlist Builder Module

Responsibility: Manages the stateful, multi-turn process of creating a playlist.
Acts as a session manager that holds the "Draft Playlist" and evolves it
based on user feedback.
"""

import json
from datetime import datetime
from typing import Dict, List, Optional, Any
from google import genai
from google.genai.types import Tool, FunctionDeclaration, GenerateContentConfig

from src.utils import setup_logger, Config

from src.song_archivist import SongArchivist
from src.spotify.service import SpotifyService


class PlaylistBuilder:
    """
    Manages interactive playlist creation sessions.
    
    Attributes:
        session_id: Unique identifier for the conversation session
        draft_playlist: Current state of the playlist being built
        user_profile: The user's taste profile (if available)
    """

    def __init__(self, session_id: str, config: Config = None):
        """Initialize the playlist builder.
        
        Args:
            session_id: Conversation session ID
            config: Application configuration
        """
        self.session_id = session_id
        self.config = config or Config()
        self.logger = setup_logger(__name__, self.config.log_level)
        
        # Initialize services
        self.client = genai.Client(api_key=self.config.gemini_api_key)
        self.spotify = SpotifyService()
        self.archivist = SongArchivist(
            client_id=self.config.spotify_client_id,
            client_secret=self.config.spotify_client_secret,
            redirect_uri=self.config.spotify_redirect_uri,
            database_path=self.config.database_path,
            log_level=self.config.log_level
        )
        
        # State storage (In a real production app, this might be in Redis or DB)
        self.draft_playlist: List[Dict[str, Any]] = []
        self.draft_name: str = f"New Playlist {datetime.now().strftime('%Y-%m-%d')}"
        self.draft_description: str = "Created with Equalizer AI"
        self.last_justification: str = ""

    def generate_initial_draft(self, user_request: str, user_profile: Dict[str, Any] = None) -> Dict[str, Any]:
        """
        Generates the first draft of a playlist based on user request and data.
        
        Args:
            user_request: The user's prompt (e.g., "high energy workout")
            user_profile: Optional user taste profile
            
        Returns:
            Dictionary with draft details and metadata
        """
        self.logger.info(f"Generating initial playlist draft for request: {user_request}")
        
        # 1. Gather Context Data
        # User's Top Tracks (Short Term - last 4 weeks)
        top_tracks_data = self.spotify.get_user_top_items(time_range='short_term', limit=50)
        top_tracks = top_tracks_data.get('top_tracks', []) if top_tracks_data else []
        
        # User's Local Favorites (Most played in app)
        local_favorites = self.archivist.get_top_local_songs(limit=20)
        
        # 2. Format Context for AI
        context_str = self._format_data_context(top_tracks, local_favorites, user_profile)
        
        # 3. Setup Google Search Tool for discovery (Built-in Grounding)
        from google.genai.types import GoogleSearch
        search_tool = Tool(
            google_search=GoogleSearch()
        )
        
        # 4. Prompt Engineering (AGGRESSIVE CONTEXT REDUCTION)
        # We aggressively label context as "Background" and warn the model to ignore it.
        
        system_prompt = f"""You are an expert music curator and DJ. Your goal is to build a PERFECT playlist for the user.
        
        === USER REQUEST (THE LAW) ===
        "{user_request}"
        =============================
        
        === OPTIONAL HISTORY (IGNORE IF MISMATCH) ===
        HISTORY SUMMARY:
        {context_str}
        =============================================
        
        YOUR MISSION:
        1. **EXECUTE THE USER REQUEST**: The user's request is the ONLY thing that matters.
           - If User asks for 'Techno' and History is 'Country', you MUST provide TECHNO. Context is IRRELEVANT.
        
        2. **STRICT SOURCING RULES**:
           - **IF** the request matches the history (e.g. user asks for "More of my usual"), THEN use the history.
           - **IF** the request is NEW/DIFFERENT (e.g. user asks for a specific genre), THEN:
             - Use Google Search to find 80-100% NEW TRACKS.
             - Do NOT force 'Anchors' from history if they don't fit the vibe perfectly.
        
        3. **OUTPUT**:
           - 12-18 Songs.
           - Valid Spotify URIs (use Google Search to find them).
           - "Justification": Explain WHY you chose these songs for the *Specific Request*.
        
        Return JSON structure:
        {{
            "playlist_name": "Creative Title",
            "description": "Short description",
            "tracks": [
                {{ "name": "Title", "artist": "Artist", "uri": "spotify:track:...", "reason": "Anchor/Discovery" }}
            ],
            "justification": "Explanation..."
        }}
        """
        
        self.logger.debug(f"FULL SYSTEM PROMPT:\n{system_prompt}")
        
        try:
            # 5. Call AI
            response = self.client.models.generate_content(
                model="gemini-3-flash-preview", # Use latest preview model
                contents=system_prompt,
                config=GenerateContentConfig(
                    temperature=0.7,
                    tools=[search_tool],
                    response_mime_type="application/json"
                )
            )
            
            self.logger.debug(f"RAW AI RESPONSE:\n{response.text}") # Log raw output for debugging
            
            # 6. Parse & Update State
            result_json = Extract_json_from_response(response.text)
            data = json.loads(result_json)
            
            self.draft_playlist = data.get('tracks', [])
            self.draft_name = data.get('playlist_name', self.draft_name)
            self.draft_description = data.get('description', self.draft_description)
            self.last_justification = data.get('justification', "")
            
            self.logger.info(f"Draft generated with {len(self.draft_playlist)} tracks")
            
            return {
                "status": "draft_created",
                "playlist_name": self.draft_name,
                "tracks": self.draft_playlist,
                "justification": self.last_justification,
                "track_count": len(self.draft_playlist)
            }
            
        except Exception as e:
            self.logger.error(f"Failed to generate draft: {e}", exc_info=True)
            return {"status": "error", "message": str(e)}

    def refine_draft(self, user_feedback: str) -> Dict[str, Any]:
        """
        Updates the current draft based on user feedback.
        
        Args:
            user_feedback: User's critique (e.g., "remove the slow songs")
            
        Returns:
            Updated draft state
        """
        self.logger.info(f"Refining draft with feedback: {user_feedback}")
        
        if not self.draft_playlist:
            return {"status": "error", "message": "No active draft to refine."}
            
        # Serialize current draft
        current_list = "\n".join([f"{i+1}. {t['name']} - {t['artist']}" for i, t in enumerate(self.draft_playlist)])
        
        # Setup Search Tool (Refinement might need new songs)
        # Setup Search Tool (Refinement might need new songs)
        from google.genai.types import GoogleSearch
        search_tool = Tool(
            google_search=GoogleSearch()
        )
        
        prompt = f"""We are refining a playlist draft.
        
        CURRENT DRAFT:
        {current_list}
        
        USER FEEDBACK: "{user_feedback}"
        
        TASK:
        Modify the list to address the feedback. You can reorder, remove, or add songs.
        If adding songs, use Google Search to find them and their URIs.
        Keep the list size reasonable (10-20 songs).
        
        Return JSON structure:
        {{
            "tracks": [
                {{ "name": "Title", "artist": "Artist", "uri": "spotify:track:...", "reason": "Kept/Added" }}
            ],
            "justification": "I removed the ballads and added more high-tempo tracks..."
        }}
        """
        
        try:
            response = self.client.models.generate_content(
                model="gemini-3-flash-preview",
                contents=prompt,
                config=GenerateContentConfig(
                    temperature=0.7,
                    tools=[search_tool],
                    response_mime_type="application/json"
                )
            )
            
            result_json = Extract_json_from_response(response.text)
            data = json.loads(result_json)
            
            self.draft_playlist = data.get('tracks', [])
            self.last_justification = data.get('justification', "")
            
            self.logger.info(f"Draft refined. New count: {len(self.draft_playlist)}")
            
            return {
                "status": "draft_updated",
                "tracks": self.draft_playlist,
                "justification": self.last_justification,
                "track_count": len(self.draft_playlist)
            }
            
        except Exception as e:
            self.logger.error(f"Failed to refine draft: {e}", exc_info=True)
            return {"status": "error", "message": str(e)}

    def save_playlist_to_spotify(self) -> Dict[str, Any]:
        """
        Finalizes the draft and saves it to the user's Spotify account.
        """
        self.logger.info(f"Saving playlist '{self.draft_name}' to Spotify...")
        
        if not self.draft_playlist:
            return {"status": "error", "message": "No tracks in draft."}
            
        # 1. Create Empty Playlist
        user_id = self.spotify._make_api_request("me", method="GET").get("id")
        if not user_id:
             return {"status": "error", "message": "Could not get Spotify User ID."}
             
        create_payload = {
            "name": self.draft_name,
            "description": self.draft_description + " (Generated by Equalizer AI)",
            "public": False
        }
        
        playlist_resp = self.spotify._make_api_request(
            f"users/{user_id}/playlists", 
            method="POST", 
            data=create_payload
        )
        
        if not playlist_resp or 'id' not in playlist_resp:
            return {"status": "error", "message": "Failed to create playlist on Spotify."}
            
        playlist_id = playlist_resp['id']
        playlist_url = playlist_resp.get('external_urls', {}).get('spotify', '')
        
        # 2. Add Tracks
        uris = [t['uri'] for t in self.draft_playlist if 'uri' in t and 'spotify:track:' in t['uri']]
        
        # Spotify allows max 100 items per request, we are well within that
        if uris:
            add_resp = self.spotify._make_api_request(
                f"playlists/{playlist_id}/tracks",
                method="POST",
                data={"uris": uris}
            )
            if not add_resp:
                self.logger.warning("Created playlist but failed to add tracks.")
        
        return {
            "status": "success",
            "playlist_id": playlist_id,
            "playlist_url": playlist_url,
            "track_count": len(uris)
        }

    def _format_data_context(self, top_tracks: List[Dict], local_favorites: List[Dict], user_profile: Dict) -> str:
        """Helper to format user data into a readable prompt context context."""
        
        context_parts = []
        
        # Profile
        if user_profile:
            context_parts.append("USER TASTE PROFILE:")
            if user_profile.get('core_tastes'):
                context_parts.append(f"- Core Tastes: {user_profile['core_tastes']}")
            if user_profile.get('recent_trends'):
                context_parts.append(f"- Recent Trends: {user_profile['recent_trends']}")
        
        # Top Tracks
        if top_tracks:
            context_parts.append("\nGlobal Top Tracks (Recent):")
            for t in top_tracks[:10]:
                context_parts.append(f"- {t['name']} by {t['artist']} ({t['track_uri']})")
                
        # Local Favorites
        if local_favorites:
            context_parts.append("\nLocal App Favorites:")
            for t in local_favorites[:10]:
                # Assuming local favorites might not have URI in the simple dict, check schema
                # Archivist returns 'track_id' which corresponds to spotify URI essentially
                uri = f"spotify:track:{t['track_id']}" if 'track_id' in t else "Unknown"
                context_parts.append(f"- {t['name']} by {t['artist']} ({uri})")
                
        return "\n".join(context_parts)

# Helper for resolving the circular import issue with extract_json_from_response
# In a real refactor, this util should be moved to a common `src/utils.py`
def Extract_json_from_response(text: str) -> str:
    """Extracts JSON string from text that might contain code blocks."""
    if not text:
        return "{}"
    if "```json" in text:
        match = re.search(r"```json\s*(\{.*?\})\s*```", text, re.DOTALL)
        if match: return match.group(1)
    if "```" in text:
        match = re.search(r"```\s*(\{.*?\})\s*```", text, re.DOTALL)
        if match: return match.group(1)
    # Return as-is if no blocks (simple generic cleanup could happen here)
    return text.strip()
