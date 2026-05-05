"""
Real-Time Orchestrator Module (v2 with manual Spotify auth)

Responsibility: Central nervous system that continuously monitors Spotify
and applies pre-computed EQ settings instantly from the local database.
"""

import time
import os
from dotenv import load_dotenv
from typing import Optional, Dict

from src.audio_controller import AudioController
from src.song_archivist import SongArchivist
from src.utils import setup_logger, Config
from src.spotify.service import SpotifyService # <-- New import
from src.eq_generator import EQGenerator
from src.song_tagger import SongTagger

# Load environment variables from .env file
load_dotenv()

class Orchestrator:
    """Main daemon that orchestrates real-time EQ adjustments."""

    def __init__(self, config: Config):
        """Initialize orchestrator with configuration."""
        self.config = config
        self.logger = setup_logger(__name__, config.log_level)

        # Initialize the new Spotify service
        self.spotify_service = SpotifyService()

        # Initialize audio controller
        self.audio_controller = AudioController(
            config_path=config.equalizer_config_path,
            log_level=config.log_level
        )

        # Initialize song archivist (for database access)
        self.archivist = SongArchivist(
            client_id=os.getenv("SPOTIFY_CLIENT_ID"),
            client_secret=os.getenv("SPOTIFY_CLIENT_SECRET"),
            redirect_uri=config.spotify_redirect_uri, # Archivist can keep using spotipy for now
            database_path=config.database_path,
            log_level=config.log_level
        )

        # Add EQ generator and song tagger
        self.generator = EQGenerator(config)
        self.tagger = SongTagger(config)

        # State tracking
        self.current_track_id: Optional[str] = None
        self.polling_interval = config.polling_interval
        self.logger.info("Orchestrator (v2) initialized successfully")

    def run_step(self) -> None:
        """Runs a single check-and-update cycle."""
        try:
            # Check if Spotify service is authenticated
            if not self.spotify_service.is_authenticated():
                # Only log this warning once every 30 seconds to avoid spam
                if not hasattr(self, '_last_auth_warning_time'):
                    self._last_auth_warning_time = 0

                current_time = time.time()
                if current_time - self._last_auth_warning_time > 30:
                    self.logger.warning("Spotify service not authenticated. Skipping this cycle. Please re-authenticate via the UI.")
                    self._last_auth_warning_time = current_time
                return

            # Reset warning timer when authenticated
            if hasattr(self, '_last_auth_warning_time'):
                self._last_auth_warning_time = 0

            self._check_and_update_eq()
        except Exception as e:
            self.logger.error(f"An error occurred in the orchestrator loop: {e}", exc_info=True)

    def stop(self) -> None:
        """Gracefully stops the orchestrator and resets EQ."""
        self.logger.info("Orchestrator stopping...")
        self.audio_controller.reset_eq()
        self.logger.info("EQ reset to flat.")


    def _check_and_update_eq(self) -> None:
        """Check currently playing track and update EQ, processing on-demand if needed."""
        self.logger.debug("Checking for track updates...")
        current_track = self.spotify_service.get_current_track()

        if not current_track:
            self.logger.debug("No track information received from Spotify.")
            if self.current_track_id is not None:
                self.logger.info("Playback stopped (no track data).")
                self.audio_controller.reset_eq()
                self.current_track_id = None
            return

        if not current_track.get('is_playing'):
            self.logger.debug(f"Playback is paused. Current track: {current_track.get('name', 'Unknown')}")
            if self.current_track_id is not None:
                self.logger.info("Playback paused.")
                self.audio_controller.reset_eq()
                self.current_track_id = None
            return

        track_uri = current_track.get('track_uri', '')
        self.logger.debug(f"Current track URI: {track_uri}")

        if not track_uri:
            self.logger.warning("Track URI is missing from Spotify response.")
            return

        track_id = track_uri.split(':')[-1]

        if not track_id:
            self.logger.warning("Could not extract track ID from URI.")
            return

        if track_id == self.current_track_id:
            self.logger.debug(f"Still playing same track: {track_id}")
            return

        # New track detected
        self.current_track_id = track_id
        track_name = current_track.get('name', 'Unknown')
        artist_name = current_track.get('artist', 'Unknown')
        self.logger.info(f"♪ Now playing: {track_name} - {artist_name}")

        song_profile = self.archivist.get_song_profile(track_id)

        if song_profile and song_profile.get('processing_status') == 'complete':
            self.logger.info("Found pre-computed EQ profile.")
            eq_settings = {
                'bass': song_profile.get('eq_bass', 0.0),
                'low_mid': song_profile.get('eq_low_mid', 0.0),
                'mid': song_profile.get('eq_mid', 0.0),
                'high_mid': song_profile.get('eq_high_mid', 0.0),
                'treble': song_profile.get('eq_treble', 0.0)
            }
            # Use the new transition method
            self.audio_controller.transition_to_eq(eq_settings)
            # Display tags, genres, and EQ
            self._log_tags_and_genres(track_id)
            self._log_eq_settings(eq_settings)
        else:
            # On-demand processing workflow: Archive → EQ → Tags
            self.logger.warning(f"⚠ New song detected. Processing in real-time...")
            self.audio_controller.reset_eq() # Smoothly reset to flat while processing

            # Step 1: Archive the song
            if not song_profile:
                self.logger.info("  [1/3] Archiving song metadata...")
                archived = self.archivist.archive_single_track(track_id)
                if not archived:
                    self.logger.error("Failed to archive song, cannot process further.")
                    return
                self.logger.info("  ✓ Song archived successfully")
            else:
                self.logger.info("  [1/3] Song already archived")

            # Step 2: Generate the EQ
            self.logger.info("  [2/3] Generating AI-powered EQ profile...")
            new_eq_settings = self.generator.generate_eq_for_song(track_id)
            if new_eq_settings:
                self.logger.info("  ✓ EQ profile generated, applying now...")
                self.audio_controller.transition_to_eq(new_eq_settings)
                self._log_eq_settings(new_eq_settings)
            else:
                self.logger.error("  ✗ Failed to generate EQ on-demand. EQ remains flat.")

            # Step 3: Generate AI tags
            self.logger.info("  [3/3] Generating AI-powered tags...")
            new_tags = self.tagger.generate_tags_for_song(track_id)
            if new_tags:
                self.logger.info(f"  ✓ Generated {len(new_tags)} tags: {', '.join(new_tags[:5])}{'...' if len(new_tags) > 5 else ''}")
                # Update the display with tags
                self._log_tags_and_genres(track_id)
            else:
                self.logger.warning("  ⚠ Failed to generate tags, but song is still playable.")

    def _log_tags_and_genres(self, track_id: str) -> None:
        """Display genres and AI-generated tags for current track."""
        song_profile = self.archivist.get_song_profile(track_id)
        if not song_profile:
            return

        # Extract genres
        genres = []
        if song_profile.get('artist_genres'):
            genres.extend([g.strip() for g in song_profile['artist_genres'].split(',') if g.strip()])

        # Extract AI tags
        ai_tags = []
        if song_profile.get('tags'):
            ai_tags = [tag.strip() for tag in song_profile['tags'].split(',') if tag.strip()]

        # Display mixing and tags section
        print(f"\n  Mixing & Tags:")

        if genres:
            # Limit to first 5 genres for readability
            genre_display = ', '.join(genres[:5])
            if len(genres) > 5:
                genre_display += f" (+{len(genres)-5} more)"
            print(f"    Genres: {genre_display}")
        else:
            print(f"    Genres: (none)")

        if ai_tags:
            # Display tags in a wrapped format, max 8 tags per line
            tag_display = ', '.join(ai_tags[:8])
            if len(ai_tags) > 8:
                tag_display += f"\n            {', '.join(ai_tags[8:16])}"
            if len(ai_tags) > 16:
                tag_display += f" (+{len(ai_tags)-16} more)"
            print(f"    Tags:   {tag_display}")
        else:
            print(f"    Tags:   (generating...)")
        print()  # Add spacing before EQ section

    def _log_eq_settings(self, settings: Dict[str, float]) -> None:
        """Pretty-print EQ settings to console."""
        # This helper function can remain unchanged
        def _create_bar(value: float, width: int = 20) -> str:
            normalized = max(-1.0, min(1.0, value / 12.0))
            mid_point = width // 2
            if normalized >= 0:
                filled = int(normalized * mid_point)
                bar = ' ' * mid_point + '█' * filled + '░' * (mid_point - filled)
            else:
                filled = int(-normalized * mid_point)
                bar = '░' * (mid_point - filled) + '█' * filled + ' ' * mid_point
            return f"[{bar}]"

        print(f"  EQ Applied:")
        print(f"    Bass (60Hz):      {_create_bar(settings['bass'])} {settings['bass']:+.1f} dB")
        print(f"    Low-Mid (250Hz):  {_create_bar(settings['low_mid'])} {settings['low_mid']:+.1f} dB")
        print(f"    Mid (1kHz):       {_create_bar(settings['mid'])} {settings['mid']:+.1f} dB")
        print(f"    High-Mid (4kHz):  {_create_bar(settings['high_mid'])} {settings['high_mid']:+.1f} dB")
        print(f"    Treble (12kHz):   {_create_bar(settings['treble'])} {settings['treble']:+.1f} dB\n")


if __name__ == '__main__':
    from src.utils import Config
    from dotenv import load_dotenv
    import time

    load_dotenv()
    config = Config()
    orchestrator = Orchestrator(config)

    print("--- Real-Time EQ Orchestrator is now running ---")
    print("Listening for Spotify playback. Press Ctrl+C to stop.")

    try:
        # Main loop
        while True:
            orchestrator.run_step()
            time.sleep(orchestrator.polling_interval)
    except KeyboardInterrupt:
        print("\nShutting down orchestrator...")
        orchestrator.stop()
        print("Orchestrator stopped.")
