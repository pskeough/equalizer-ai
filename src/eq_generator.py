"""
Offline EQ Profile Generator Module

Responsibility: Batch-process songs from the database using web-grounded AI
to generate and store optimal EQ profiles for instant real-time application.
"""

import sqlite3
import json
from google import genai
# Import the new configuration classes
from google.genai.types import (
    GenerateContentConfig,
    Tool,
    FunctionDeclaration,
    ToolConfig,
    FunctionCallingConfig
)
from pathlib import Path
from typing import List, Dict, Optional, Tuple
from src.utils import setup_logger, Config


class EQGenerator:
    """Offline batch processor for generating AI-powered EQ profiles."""

    def __init__(self, config: Config):
        """Initialize EQ generator.

        Args:
            config: Configuration object
        """
        self.config = config
        self.logger = setup_logger(__name__, config.log_level)
        self.db_path = Path(config.database_path)

        if not self.db_path.exists():
            raise FileNotFoundError(
                f"Database not found: {self.db_path}\n"
                f"Please run song_archivist.py first to build your music library."
            )

        # Initialize Gemini AI client
        self.client = genai.Client(api_key=config.gemini_api_key)
        self.logger.info(f"Using AI model: {config.gemini_model}")

        self.logger.info("EQ Generator initialized successfully")

    def process_pending_songs(self, batch_size: int = 5) -> Tuple[int, int]:
        """Process all pending songs in batches.

        Args:
            batch_size: Number of songs to process in each AI call (default: 5)

        Returns:
            Tuple of (successfully_processed, failed_count)
        """
        # Get all pending songs
        pending_songs = self._get_pending_songs()
        total_songs = len(pending_songs)

        if total_songs == 0:
            self.logger.info("No pending songs to process!")
            return (0, 0)

        self.logger.info(f"Found {total_songs} songs pending EQ processing")
        self.logger.info(f"Processing in batches of {batch_size}...\n")

        success_count = 0
        fail_count = 0

        # Process in batches
        for i in range(0, total_songs, batch_size):
            batch = pending_songs[i:i + batch_size]
            batch_num = (i // batch_size) + 1
            total_batches = (total_songs + batch_size - 1) // batch_size

            self.logger.info(f"Processing batch {batch_num}/{total_batches} ({len(batch)} songs)...")

            try:
                # Generate EQ profiles for batch
                eq_profiles = self._generate_batch_eq(batch)

                if eq_profiles:
                    # Update database with results
                    batch_success = self._update_database(eq_profiles)
                    success_count += batch_success
                    fail_count += (len(batch) - batch_success)

                    self.logger.info(f"  ✓ Batch complete: {batch_success}/{len(batch)} songs processed\n")
                else:
                    self.logger.warning(f"  ✗ Batch failed: AI returned no results\n")
                    fail_count += len(batch)

            except Exception as e:
                self.logger.error(f"  ✗ Batch failed: {e}\n")
                fail_count += len(batch)

        return (success_count, fail_count)

    def _get_pending_songs(self) -> List[Dict]:
        """Query database for songs with pending EQ processing.

        Returns:
            List of song dictionaries with metadata
        """
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute("""
                SELECT
                    track_id, name, artist, album,
                    release_date, popularity, explicit,
                    artist_genres, artist_top_tracks_avg_popularity,
                    related_artists_genres,
                    duration_ms
                FROM songs
                WHERE processing_status = 'pending'
                ORDER BY popularity DESC
            """)

            rows = cursor.fetchall()
            return [dict(row) for row in rows]

    def _generate_batch_eq(self, songs: List[Dict]) -> Optional[Dict[str, Dict[str, float]]]:
        """Generate EQ profiles for a batch of songs using web-grounded AI.

        Args:
            songs: List of song dictionaries from database

        Returns:
            Dictionary mapping track_id to EQ settings, or None if failed
            Format: {"track_id": {"bass": X, "low_mid": Y, "mid": Z, "high_mid": W, "treble": V}}
        """
        try:
            # Construct batch prompt
            prompt = self._construct_batch_prompt(songs)

            # Formally declare the built-in Google Search tool
            search_tool = Tool(function_declarations=[
                FunctionDeclaration(name="google_search")
            ])

            # Query AI with web grounding
            self.logger.debug("Sending batch to AI model...")
            response = self.client.models.generate_content(
                model=self.config.gemini_model,
                contents=prompt,
                config=GenerateContentConfig(
                    temperature=0.7,
                    top_p=0.95,
                    # Add this line to enforce JSON output
                    response_mime_type="application/json",
                )
            )

            # Parse and validate response
            eq_profiles = self._parse_batch_response(response.text, songs)

            return eq_profiles

        except Exception as e:
            self.logger.error(f"AI generation failed: {e}")
            return None

    def _construct_batch_prompt(self, songs: List[Dict]) -> str:
        """Construct web-grounded batch prompt for AI.

        Args:
            songs: List of song dictionaries

        Returns:
            Formatted prompt string
        """
        # Build song descriptions
        song_descriptions = []
        for idx, song in enumerate(songs, 1):
            # Extract genre information
            artist_genres = song.get('artist_genres', '') or 'Unknown'
            related_genres = song.get('related_artists_genres', '') or ''
            all_genres = artist_genres
            if related_genres:
                all_genres += f", {related_genres}"

            # Format song info
            desc = f"""
Song {idx}:
  Track ID: {song['track_id']}
  Title: {song['name']}
  Artist: {song['artist']}
  Album: {song.get('album', 'Unknown')}
  Release Date: {song.get('release_date', 'Unknown')}
  Genres: {all_genres[:200]}
  Popularity: {song.get('popularity', 0)}/100
  Duration: {song.get('duration_ms', 0) / 1000 / 60:.1f} minutes
  Artist Avg Track Popularity: {song.get('artist_top_tracks_avg_popularity', 0):.1f}/100
  Explicit: {'Yes' if song.get('explicit') else 'No'}
"""
            song_descriptions.append(desc)

        songs_text = "\n".join(song_descriptions)

        # Construct full prompt with web grounding hints
        prompt = f"""You are an expert audio engineer and music producer. Your primary task is to recommend optimal equalizer settings for the following {len(songs)} songs.

**CRITICAL INSTRUCTION**: For each artist, you **MUST** use your web search tool to find specific details about their production style, recording techniques, and signature sound. Do not rely solely on your internal knowledge. Base your EQ decisions on the data you find.

For each song, analyze the following, prioritizing your web search results:
1. **Artist-Specific Production Style**: What are the known recording and mixing techniques of this artist? (e.g., "Steely Dan's pristine high-end," "Daft Punk's heavy use of compression," "Billie Eilish's prominent sub-bass").
2. **Genre Characteristics**: How does the specific sub-genre typically sound?
3. **Era and Release Date**: What were the production trends for that time period?
4. **Balance and Musicality**: Your EQ should enhance, not dramatically alter, the original mix.

SONGS TO ANALYZE:
{songs_text}

EQUALIZATION GUIDELINES:

**Frequency Band Descriptions:**
- **bass (60 Hz)**: Deep low-end, sub-bass, kick drum fundamental
  - Boost for EDM, hip-hop, modern pop (+2 to +4 dB)
  - Reduce for vocal-focused, acoustic, classical (-1 to -2 dB)

- **low_mid (250 Hz)**: Warmth, body, lower harmonics
  - Boost for warm, full sound (+1 to +3 dB)
  - Reduce if muddy or boomy (-2 to -3 dB)

- **mid (1000 Hz)**: Presence, clarity, vocal fundamentals
  - Boost for vocal clarity and presence (+1 to +2 dB)
  - Reduce if nasal or harsh (-1 to -2 dB)

- **high_mid (4000 Hz)**: Definition, articulation, consonants
  - Boost for clarity and detail (+1 to +3 dB)
  - Reduce if harsh or sibilant (-2 to -3 dB)

- **treble (12000 Hz)**: Air, sparkle, brilliance
  - Boost for brightness and air (+2 to +4 dB)
  - Reduce if too bright or fatiguing (-1 to -2 dB)

**Genre-Specific Recommendations:**
- **Electronic/EDM**: Strong bass boost (+3 to +5), scooped mids (-1 to -2), enhanced treble (+2 to +4)
- **Hip-Hop/Rap**: Deep bass boost (+3 to +4), enhanced presence for vocals (mid +1 to +2)
- **Rock/Metal**: Balanced with slight mid scoop, boosted bass and treble for power
- **Pop**: Commercially balanced, slight bass and treble lift for consumer appeal
- **Jazz/Classical**: Subtle corrections, preserve natural balance (-1 to +1 across spectrum)
- **Acoustic/Folk**: Warmth in low-mid (+1 to +2), clarity in high-mid (+1 to +2)
- **R&B/Soul**: Warmth (low-mid +2), vocal presence (mid +1 to +2)

**Production Era Considerations:**
- **Pre-2000s**: Often needs treble boost (+2 to +3) for modern playback systems
- **2000s**: Loudness war era, may need mid-scoop and bass boost
- **2010s-present**: Generally well-mastered, subtle corrections only

**IMPORTANT INSTRUCTIONS:**
1. All EQ values must be between -6.0 and +6.0 dB
2. Most adjustments should be in the -3 to +3 dB range for musicality
3. Consider genre, artist style, and release date when making decisions
4. Respond with ONLY valid JSON, no explanations or markdown
5. Use the exact track_id values provided above as keys

**Required JSON Format:**
{{
  "track_id_1": {{"bass": 0.0, "low_mid": 0.0, "mid": 0.0, "high_mid": 0.0, "treble": 0.0}},
  "track_id_2": {{"bass": 0.0, "low_mid": 0.0, "mid": 0.0, "high_mid": 0.0, "treble": 0.0}}
}}

Respond with ONLY the JSON object:"""

        return prompt

    def _parse_batch_response(self, response_text: str, songs: List[Dict]) -> Optional[Dict[str, Dict[str, float]]]:
        """Parse and validate AI batch response.

        Args:
            response_text: Raw text response from AI
            songs: Original song list for validation

        Returns:
            Dictionary mapping track_id to EQ settings, or None if invalid
        """
        try:
            # Clean response (remove markdown if present)
            response_text = response_text.strip()
            if '```json' in response_text:
                # Extract JSON from markdown code block
                start = response_text.find('```json') + 7
                end = response_text.find('```', start)
                response_text = response_text[start:end].strip()
            elif '```' in response_text:
                # Generic code block
                lines = response_text.split('\n')
                response_text = '\n'.join(
                    line for line in lines
                    if not line.strip().startswith('```')
                )

            # Parse JSON
            eq_profiles = json.loads(response_text.strip())

            if not isinstance(eq_profiles, dict):
                self.logger.error("AI response is not a dictionary")
                return None

            # Validate and clean each profile
            valid_profiles = {}
            required_keys = ['bass', 'low_mid', 'mid', 'high_mid', 'treble']

            for song in songs:
                track_id = song['track_id']

                if track_id not in eq_profiles:
                    self.logger.warning(f"Missing EQ profile for track {track_id} ({song['name']})")
                    continue

                profile = eq_profiles[track_id]

                # Validate structure
                if not isinstance(profile, dict):
                    self.logger.warning(f"Invalid profile format for {track_id}")
                    continue

                # Validate all keys present
                if not all(key in profile for key in required_keys):
                    self.logger.warning(f"Missing EQ keys for {track_id}")
                    continue

                # Clamp values to safe range
                clamped_profile = {}
                for key in required_keys:
                    value = float(profile[key])
                    clamped_value = max(-12.0, min(12.0, value))
                    clamped_profile[key] = clamped_value

                    if abs(value - clamped_value) > 0.01:
                        self.logger.debug(f"Clamped {key} from {value} to {clamped_value} for {track_id}")

                valid_profiles[track_id] = clamped_profile
                self.logger.debug(f"  ✓ {song['name']}: {clamped_profile}")

            if not valid_profiles:
                self.logger.error("No valid profiles in AI response")
                return None

            return valid_profiles

        except json.JSONDecodeError as e:
            self.logger.error(f"Failed to parse AI response as JSON: {e}")
            self.logger.debug(f"Response was: {response_text[:500]}")
            return None
        except Exception as e:
            self.logger.error(f"Error parsing batch response: {e}")
            return None

    def _update_database(self, eq_profiles: Dict[str, Dict[str, float]]) -> int:
        """Update database with generated EQ profiles.

        Args:
            eq_profiles: Dictionary mapping track_id to EQ settings

        Returns:
            Number of successfully updated records
        """
        success_count = 0

        with sqlite3.connect(self.db_path) as conn:
            for track_id, eq_settings in eq_profiles.items():
                try:
                    conn.execute("""
                        UPDATE songs
                        SET
                            eq_bass = ?,
                            eq_low_mid = ?,
                            eq_mid = ?,
                            eq_high_mid = ?,
                            eq_treble = ?,
                            processing_status = 'complete',
                            last_updated = CURRENT_TIMESTAMP
                        WHERE track_id = ?
                    """, (
                        eq_settings['bass'],
                        eq_settings['low_mid'],
                        eq_settings['mid'],
                        eq_settings['high_mid'],
                        eq_settings['treble'],
                        track_id
                    ))
                    success_count += 1

                except Exception as e:
                    self.logger.error(f"Failed to update database for {track_id}: {e}")

            conn.commit()

        return success_count

    def generate_eq_for_song(self, track_id: str) -> Optional[Dict[str, float]]:
        """Generates and stores an EQ profile for a single song."""
        self.logger.info(f"Generating on-demand EQ for track: {track_id}")

        # 1. Get song data from DB
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute("SELECT * FROM songs WHERE track_id = ?", (track_id,))
            song_data = cursor.fetchone()

        if not song_data:
            self.logger.error(f"No data found for track {track_id} to generate EQ.")
            return None

        # 2. Generate EQ
        eq_profiles = self._generate_batch_eq([dict(song_data)])

        if not eq_profiles or track_id not in eq_profiles:
            self.logger.error(f"AI failed to generate EQ for {track_id}")
            return None

        # 3. Update database and return profile
        eq_settings = eq_profiles[track_id]
        self._update_database({track_id: eq_settings})
        self.logger.info(f"Successfully generated and stored EQ for {track_id}")
        return eq_settings

    def regenerate_different_eq_for_song(self, track_id: str, current_eq: Dict[str, float]) -> Optional[Dict[str, float]]:
        """Regenerate EQ with distinctly different values when user dislikes current mix.

        Args:
            track_id: Spotify track ID
            current_eq: Current EQ values user doesn't like

        Returns:
            New EQ profile dictionary or None if generation fails
        """
        self.logger.info(f"Regenerating different EQ for {track_id} - user disliked current mix")

        # 1. Get song metadata
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute("SELECT * FROM songs WHERE track_id = ?", (track_id,))
            song_data = cursor.fetchone()

        if not song_data:
            self.logger.error(f"No metadata found for {track_id}")
            return None

        song_dict = dict(song_data)

        # 2. Construct modified prompt with current EQ context
        prompt = self._construct_regenerate_prompt(song_dict, current_eq)

        # 3. Call AI
        try:
            response = self.client.models.generate_content(
                model=self.config.gemini_model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.7,
                    max_output_tokens=2048,
                )
            )

            raw_json = response.text.strip()
            if raw_json.startswith("```"):
                raw_json = raw_json.split("```")[1].replace("json", "").strip()

            eq_profiles = json.loads(raw_json)

            if track_id not in eq_profiles:
                self.logger.error(f"AI didn't return EQ for {track_id}")
                return None

            eq_settings = eq_profiles[track_id]

            # Validate and clamp
            for band in ['bass', 'low_mid', 'mid', 'high_mid', 'treble']:
                if band not in eq_settings:
                    self.logger.error(f"Missing band {band} in AI response")
                    return None
                eq_settings[band] = max(-12.0, min(12.0, float(eq_settings[band])))

            # 4. Update database
            self._update_database({track_id: eq_settings})
            self.logger.info(f"Successfully regenerated EQ for {track_id}")
            return eq_settings

        except Exception as e:
            self.logger.error(f"Failed to regenerate EQ: {e}")
            return None

    def _construct_regenerate_prompt(self, song: Dict, current_eq: Dict[str, float]) -> str:
        """Construct prompt for regenerating different EQ when user dislikes current mix."""

        # Extract genre information
        artist_genres = song.get('artist_genres', '') or 'Unknown'
        related_genres = song.get('related_artists_genres', '') or ''
        all_genres = artist_genres
        if related_genres:
            all_genres += f", {related_genres}"

        # Format current EQ
        current_eq_str = f"""
CURRENT EQ (User DISLIKES this):
  Bass (60Hz): {current_eq.get('bass', 0.0):+.1f} dB
  Low-Mid (250Hz): {current_eq.get('low_mid', 0.0):+.1f} dB
  Mid (1kHz): {current_eq.get('mid', 0.0):+.1f} dB
  High-Mid (4kHz): {current_eq.get('high_mid', 0.0):+.1f} dB
  Treble (12kHz): {current_eq.get('treble', 0.0):+.1f} dB
"""

        prompt = f"""You are an expert audio engineer and music producer. The user is listening to this song with the current EQ settings shown below, but they DON'T LIKE how it sounds.

**CRITICAL TASK**: Generate a NEW EQ profile that is DISTINCTLY DIFFERENT from the current one, while still being optimized for this song's characteristics. The new EQ should maintain musicality but provide a noticeably different sonic character.

SONG INFORMATION:
  Track ID: {song['track_id']}
  Title: {song['name']}
  Artist: {song['artist']}
  Album: {song.get('album', 'Unknown')}
  Release Date: {song.get('release_date', 'Unknown')}
  Genres: {all_genres[:200]}
  Popularity: {song.get('popularity', 0)}/100
  Duration: {song.get('duration_ms', 0) / 1000 / 60:.1f} minutes
  Artist Avg Track Popularity: {song.get('artist_top_tracks_avg_popularity', 0):.1f}/100
  Explicit: {'Yes' if song.get('explicit') else 'No'}

{current_eq_str}

**INSTRUCTIONS:**
1. Use web search to research this artist's production style and typical EQ approaches
2. Create an EQ profile that is DIFFERENT from the current one (shift the tonal balance)
3. If current EQ is bass-heavy, try a more balanced or treble-focused approach
4. If current EQ is bright, try a warmer, more mid-focused sound
5. Ensure the new profile still suits the genre and artist style
6. All values must be between -6.0 and +6.0 dB
7. The new EQ should sound noticeably different but still musical

**Frequency Band Descriptions:**
- **bass (60 Hz)**: Deep low-end, sub-bass, kick drum fundamental
- **low_mid (250 Hz)**: Warmth, body, lower harmonics
- **mid (1000 Hz)**: Presence, clarity, vocal fundamentals
- **high_mid (4000 Hz)**: Definition, articulation, consonants
- **treble (12000 Hz)**: Air, sparkle, brilliance

**Required JSON Format:**
{{
  "{song['track_id']}": {{"bass": 0.0, "low_mid": 0.0, "mid": 0.0, "high_mid": 0.0, "treble": 0.0}}
}}

Respond with ONLY the JSON object:"""

        return prompt

    def get_processing_stats(self) -> Dict:
        """Get statistics about EQ processing status.

        Returns:
            Dictionary with processing statistics
        """
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute("""
                SELECT
                    COUNT(*) as total_songs,
                    SUM(CASE WHEN processing_status = 'complete' THEN 1 ELSE 0 END) as complete,
                    SUM(CASE WHEN processing_status = 'pending' THEN 1 ELSE 0 END) as pending,
                    AVG(CASE WHEN processing_status = 'complete' THEN eq_bass END) as avg_bass,
                    AVG(CASE WHEN processing_status = 'complete' THEN eq_treble END) as avg_treble
                FROM songs
            """)
            row = cursor.fetchone()

            return {
                'total_songs': row[0] or 0,
                'complete': row[1] or 0,
                'pending': row[2] or 0,
                'avg_bass_boost': row[3] or 0.0,
                'avg_treble_boost': row[4] or 0.0
            }

    def run_processing(self) -> Tuple[int, int]:
        """Wrapper to process pending songs and return results."""
        self.logger.info("Starting batch EQ generation...")
        success, failed = self.process_pending_songs(batch_size=5)
        self.logger.info(f"Processing complete. Success: {success}, Failed: {failed}")
        return (success, failed)



if __name__ == '__main__':
    from src.utils import Config
    from dotenv import load_dotenv

    load_dotenv()
    config = Config()
    
    generator = EQGenerator(config)
    generator.run_processing()
