"""
Offline Song Tagger Module

Responsibility: Batch-process songs from the database using AI to generate
and store descriptive tags (mood, genre details, instrumentation, artists, album)
for enhanced natural language searching.
"""

import sqlite3
import json
from google import genai
from google.genai.types import GenerateContentConfig
from pathlib import Path
from typing import List, Dict, Optional, Tuple
from src.utils import setup_logger, Config


class SongTagger:
    """Offline batch processor for generating AI-powered descriptive tags."""

    def __init__(self, config: Config):
        """Initialize song tagger.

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

        # Ensure tags column exists (migration)
        self._ensure_tags_column()

        # Initialize Gemini AI client
        self.client = genai.Client(api_key=config.gemini_api_key)
        self.logger.info(f"Using AI model: {config.gemini_model}")

        self.logger.info("Song Tagger initialized successfully")

    def _ensure_tags_column(self) -> None:
        """Ensure the tags column exists in the database (migration helper)."""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute("PRAGMA table_info(songs)")
            columns = [row[1] for row in cursor.fetchall()]

            if 'tags' not in columns:
                self.logger.info("Adding 'tags' column to database schema...")
                conn.execute("ALTER TABLE songs ADD COLUMN tags TEXT")
                conn.commit()
                self.logger.info("Tags column added successfully")

    def process_pending_songs(self, batch_size: int = 10) -> Tuple[int, int]:
        """Process all songs needing tags in batches.

        Args:
            batch_size: Number of songs to process in each AI call (default: 10)

        Returns:
            Tuple of (successfully_processed, failed_count)
        """
        # Get all songs needing tags
        pending_songs = self._get_pending_songs_for_tagging()
        total_songs = len(pending_songs)

        if total_songs == 0:
            self.logger.info("No songs pending tag generation!")
            return (0, 0)

        self.logger.info(f"Found {total_songs} songs pending tag generation")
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
                # Generate tags for batch
                tag_profiles = self._generate_batch_tags(batch)

                if tag_profiles:
                    # Update database with results
                    batch_success = self._update_database_with_tags(tag_profiles)
                    success_count += batch_success
                    fail_count += (len(batch) - batch_success)

                    self.logger.info(f"  [OK] Batch complete: {batch_success}/{len(batch)} songs tagged\n")
                else:
                    self.logger.warning(f"  [FAIL] Batch failed: AI returned no results\n")
                    fail_count += len(batch)

            except Exception as e:
                self.logger.error(f"  [ERROR] Batch failed: {e}\n")
                fail_count += len(batch)

        return (success_count, fail_count)

    def _get_pending_songs_for_tagging(self) -> List[Dict]:
        """Query database for songs without tags.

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
                WHERE tags IS NULL OR tags = ''
                ORDER BY popularity DESC
            """)

            rows = cursor.fetchall()
            return [dict(row) for row in rows]

    def _generate_batch_tags(self, songs: List[Dict]) -> Optional[Dict[str, List[str]]]:
        """Generate descriptive tags for a batch of songs using AI with web grounding.

        Args:
            songs: List of song dictionaries from database

        Returns:
            Dictionary mapping track_id to list of tags, or None if failed
            Format: {"track_id": ["tag1", "tag2", ...]}
        """
        try:
            # Construct batch prompt
            prompt = self._construct_batch_prompt(songs)

            # Query AI for tags (without web grounding to avoid multi-turn complexity)
            # Web grounding is requested in the prompt, but the model will use its knowledge
            self.logger.debug("Sending batch to AI model for tag generation...")
            response = self.client.models.generate_content(
                model=self.config.gemini_model,
                contents=prompt,
                config=GenerateContentConfig(
                    temperature=0.7,
                    top_p=0.95,
                    response_mime_type="application/json"
                )
            )

            # Parse and validate response
            tag_profiles = self._parse_batch_response(response.text, songs)

            return tag_profiles

        except Exception as e:
            self.logger.error(f"AI tag generation failed: {e}")
            return None

    def _construct_batch_prompt(self, songs: List[Dict]) -> str:
        """Construct batch prompt for AI tag generation with web grounding.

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
  Explicit: {'Yes' if song.get('explicit') else 'No'}
"""
            song_descriptions.append(desc)

        songs_text = "\n".join(song_descriptions)

        # Construct full prompt with emphasis on accuracy and detail
        prompt = f"""You are an expert music curator and analyst with deep knowledge of music history, genres, and artist styles. Your task is to generate highly descriptive and searchable tags for the following {len(songs)} songs to enable rich natural language searching.

**CRITICAL INSTRUCTION**: For each artist, draw upon your comprehensive knowledge of their:
- Production style and signature sound
- Typical instrumentation and arrangements
- Vocal characteristics and delivery
- Musical influences and sub-genre positioning
- Mood and emotional tone of their music

Use your extensive music knowledge to create accurate, specific tags that reflect each artist's distinctive style.

SONGS TO ANALYZE:
{songs_text}

TAGGING GUIDELINES:

For each song, generate 10-15 highly descriptive tags covering:

**1. Mood & Emotion** (3-5 tags):
- Be specific about emotional qualities based on artist's known style
- Examples: energetic, melancholic, upbeat, chill, aggressive, dreamy, romantic, dark, happy, sad, nostalgic, euphoric, introspective, brooding, triumphant, wistful, anxious
- Search for reviews/descriptions of the artist's emotional palette

**2. Genre Specifics** (2-4 tags):
- Be VERY specific - go beyond basic genres using web research
- Examples: indie-rock, synth-pop, lo-fi-hip-hop, alt-metal, dream-pop, electro-house, singer-songwriter, punk-rock, midwest-emo, shoegaze, post-punk, garage-rock
- Include micro-genres and sub-styles associated with the artist

**3. Instrumentation** (2-5 tags):
- Research the artist's typical instrument choices and production techniques
- Examples: guitar-driven, piano, synth-heavy, drums, bass-heavy, strings, electronic, acoustic, orchestral, saxophone, violin, distorted-guitar, clean-guitar, drum-machine, 808s
- Be specific (e.g., "distorted-guitar" vs just "guitar")

**4. Vocal Characteristics** (1-3 tags if vocals present):
- Research the artist's vocal style via web search
- Examples: male-vocals, female-vocals, rap, singing, harmonies, choir, spoken-word, auto-tune, falsetto, raspy, smooth-vocals, layered-vocals, whispered, shouting
- Include delivery style, not just gender

**5. Tempo & Energy** (1-3 tags):
- Based on the artist's typical energy level and tempo
- Examples: fast-paced, slow, mid-tempo, driving, laid-back, intense, mellow, danceable, uptempo, downtempo, high-energy, low-key, rhythmic, groove-based

**6. Production Style & Era** (1-3 tags):
- Research production techniques and era markers
- Examples: lo-fi, hi-fi, reverb-heavy, compressed, raw, polished, retro, modern, 80s-style, vintage, contemporary, classic, experimental, minimalist, lush, sparse

**7. Musical Characteristics** (1-2 tags):
- Structural or textural elements
- Examples: repetitive, dynamic, layered, atmospheric, melodic, harmonic, dissonant, ambient, rhythmic, catchy

IMPORTANT INSTRUCTIONS:
1. Draw upon your comprehensive knowledge of each artist's style and history
2. All tags should be lowercase and use hyphens for multi-word tags (e.g., "indie-rock", "male-vocals")
3. Generate tags that users would naturally search for (e.g., "songs with piano", "something energetic", "chill vibes")
4. Be highly consistent with tag naming across songs (e.g., always "guitar-driven", never "guitar-heavy" in one place and "guitar-focused" elsewhere)
5. Each song should have 10-15 tags total (more is better for searchability)
6. Prioritize tags that are DISTINCTIVE and SEARCHABLE
7. Respond with ONLY valid JSON, no explanations or markdown

**Required JSON Format:**
{{
  "track_id_1": ["tag1", "tag2", "tag3", ...],
  "track_id_2": ["tag1", "tag2", "tag3", ...]
}}

Respond with ONLY the JSON object containing all track IDs and their tag arrays:"""

        return prompt

    def _parse_batch_response(self, response_text: str, songs: List[Dict]) -> Optional[Dict[str, List[str]]]:
        """Parse and validate AI batch response for tags.

        Args:
            response_text: Raw text response from AI
            songs: Original song list for validation

        Returns:
            Dictionary mapping track_id to list of tags, or None if invalid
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
            tag_profiles = json.loads(response_text.strip())

            if not isinstance(tag_profiles, dict):
                self.logger.error("AI response is not a dictionary")
                return None

            # Validate and clean each profile
            valid_profiles = {}

            for song in songs:
                track_id = song['track_id']

                if track_id not in tag_profiles:
                    self.logger.warning(f"Missing tags for track {track_id} ({song['name']})")
                    continue

                tags = tag_profiles[track_id]

                # Validate structure
                if not isinstance(tags, list):
                    self.logger.warning(f"Invalid tags format for {track_id} (expected list)")
                    continue

                # Validate all tags are strings and clean them
                cleaned_tags = []
                for tag in tags:
                    if isinstance(tag, str):
                        # Normalize: lowercase, strip whitespace
                        cleaned_tag = tag.lower().strip()
                        if cleaned_tag:
                            cleaned_tags.append(cleaned_tag)

                if not cleaned_tags:
                    self.logger.warning(f"No valid tags for {track_id}")
                    continue

                valid_profiles[track_id] = cleaned_tags
                self.logger.debug(f"  [OK] {song['name']}: {len(cleaned_tags)} tags")

            if not valid_profiles:
                self.logger.error("No valid tag profiles in AI response")
                return None

            return valid_profiles

        except json.JSONDecodeError as e:
            self.logger.error(f"Failed to parse AI response as JSON: {e}")
            self.logger.debug(f"Response was: {response_text[:500]}")
            return None
        except Exception as e:
            self.logger.error(f"Error parsing batch response: {e}")
            return None

    def _update_database_with_tags(self, tag_profiles: Dict[str, List[str]]) -> int:
        """Update database with generated tags.

        Args:
            tag_profiles: Dictionary mapping track_id to list of tags

        Returns:
            Number of successfully updated records
        """
        success_count = 0

        with sqlite3.connect(self.db_path) as conn:
            for track_id, tags in tag_profiles.items():
                try:
                    # Convert tag list to comma-separated string
                    tags_string = ', '.join(tags)

                    conn.execute("""
                        UPDATE songs
                        SET
                            tags = ?,
                            last_updated = CURRENT_TIMESTAMP
                        WHERE track_id = ?
                    """, (
                        tags_string,
                        track_id
                    ))
                    success_count += 1

                except Exception as e:
                    self.logger.error(f"Failed to update database for {track_id}: {e}")

            conn.commit()

        return success_count

    def generate_tags_for_song(self, track_id: str) -> Optional[List[str]]:
        """Generates and stores tags for a single song on-demand.

        Args:
            track_id: Spotify track ID

        Returns:
            List of generated tags, or None if failed
        """
        self.logger.info(f"Generating on-demand tags for track: {track_id}")

        # 1. Get song data from DB
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute("SELECT * FROM songs WHERE track_id = ?", (track_id,))
            song_data = cursor.fetchone()

        if not song_data:
            self.logger.error(f"No data found for track {track_id}")
            return None

        # 2. Generate tags
        tag_profiles = self._generate_batch_tags([dict(song_data)])

        if not tag_profiles or track_id not in tag_profiles:
            self.logger.error(f"AI failed to generate tags for {track_id}")
            return None

        # 3. Update database and return tags
        tags = tag_profiles[track_id]
        self._update_database_with_tags({track_id: tags})
        self.logger.info(f"Successfully generated and stored {len(tags)} tags for {track_id}")
        return tags

    def get_tagging_stats(self) -> Dict:
        """Get statistics about tag generation status.

        Returns:
            Dictionary with tagging statistics
        """
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute("""
                SELECT
                    COUNT(*) as total_songs,
                    SUM(CASE WHEN tags IS NOT NULL AND tags != '' THEN 1 ELSE 0 END) as tagged,
                    SUM(CASE WHEN tags IS NULL OR tags = '' THEN 1 ELSE 0 END) as pending
                FROM songs
            """)
            row = cursor.fetchone()

            return {
                'total_songs': row[0] or 0,
                'tagged': row[1] or 0,
                'pending': row[2] or 0
            }

    def run_tagging(self) -> Tuple[int, int]:
        """Wrapper to process pending songs and return results."""
        self.logger.info("Starting batch tag generation...")
        success, failed = self.process_pending_songs(batch_size=10)
        self.logger.info(f"Tag generation complete. Success: {success}, Failed: {failed}")
        return (success, failed)


if __name__ == '__main__':
    from src.utils import Config
    from dotenv import load_dotenv

    load_dotenv()
    config = Config()

    tagger = SongTagger(config)

    # Show stats first
    stats = tagger.get_tagging_stats()
    print("\n" + "=" * 70)
    print("SONG TAGGING STATISTICS")
    print("=" * 70)
    print(f"Total Songs: {stats['total_songs']}")
    print(f"Tagged: {stats['tagged']}")
    print(f"Pending: {stats['pending']}")
    print("=" * 70 + "\n")

    if stats['pending'] > 0:
        response = input(f"Generate tags for {stats['pending']} songs? (y/n): ")
        if response.lower() == 'y':
            success, failed = tagger.run_tagging()
            print("\n" + "=" * 70)
            print("TAGGING RESULTS")
            print("=" * 70)
            print(f"Successfully tagged: {success}")
            print(f"Failed: {failed}")
            print("=" * 70)
        else:
            print("Tagging cancelled.")
    else:
        print("All songs already have tags!")
