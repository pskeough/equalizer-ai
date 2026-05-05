"""
Song Intelligence Archivist Module

Responsibility: Pre-emptively gather and store rich data about songs.
Creates comprehensive profiles using Spotify's API and stores in local SQLite database.
"""

import sqlite3
import spotipy
from spotipy.oauth2 import SpotifyOAuth
from pathlib import Path
from typing import List, Dict, Optional
from src.utils import setup_logger


class SongArchivist:
    """Fetches and stores comprehensive song data from Spotify."""

    def __init__(self, client_id: str, client_secret: str, redirect_uri: str,
                 database_path: str, log_level: str = "INFO"):
        """Initialize song archivist.

        Args:
            client_id: Spotify API client ID
            client_secret: Spotify API client secret
            redirect_uri: OAuth redirect URI
            database_path: Path to SQLite database file
            log_level: Logging level
        """
        self.logger = setup_logger(__name__, log_level)
        self.db_path = Path(database_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

        # Initialize Spotify client with required scopes
        scope = "user-library-read playlist-read-private user-top-read"
        self.sp = spotipy.Spotify(auth_manager=SpotifyOAuth(
            client_id=client_id,
            client_secret=client_secret,
            redirect_uri=redirect_uri,
            scope=scope,
            cache_path=".spotify_cache"
        ))

        self._init_database()

    def _init_database(self) -> None:
        """Initialize SQLite database schema with rich metadata structure."""
        with sqlite3.connect(self.db_path) as conn:
            # Check if old schema exists and drop it
            cursor = conn.execute("""
                SELECT name FROM sqlite_master
                WHERE type='table' AND name='songs'
            """)
            if cursor.fetchone():
                # Check if table has old schema (check for deprecated columns)
                cursor = conn.execute("PRAGMA table_info(songs)")
                columns = [row[1] for row in cursor.fetchall()]
                if 'avg_timbre_1' in columns or 'danceability' in columns:
                    self.logger.warning("Detected old database schema. Dropping and recreating with new metadata schema...")
                    conn.execute("DROP TABLE songs")
                    conn.commit()
                # Check if tags column is missing and add it
                elif 'tags' not in columns:
                    self.logger.info("Adding 'tags' column to existing database schema...")
                    conn.execute("ALTER TABLE songs ADD COLUMN tags TEXT")
                    conn.commit()
                    self.logger.info("Tags column added successfully")
                
                # Check for local playback columns
                if 'local_play_count' not in columns:
                    self.logger.info("Adding local playback tracking columns...")
                    conn.execute("ALTER TABLE songs ADD COLUMN local_play_count INTEGER DEFAULT 0")
                    conn.execute("ALTER TABLE songs ADD COLUMN last_played_at TIMESTAMP")
                    conn.commit()
                    self.logger.info("Local playback columns added successfully")

            conn.execute("""
                CREATE TABLE IF NOT EXISTS songs (
                    track_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    artist TEXT NOT NULL,
                    album TEXT,
                    duration_ms INTEGER,

                    -- Rich Metadata
                    release_date TEXT,
                    popularity INTEGER,
                    explicit INTEGER,

                    -- Artist Information
                    artist_genres TEXT,
                    artist_top_tracks_avg_popularity REAL,

                    -- Related Artists Data
                    related_artists_genres TEXT,

                    -- EQ Profile Storage (to be populated by AI processor)
                    processing_status TEXT,
                    eq_bass REAL,
                    eq_low_mid REAL,
                    eq_mid REAL,
                    eq_high_mid REAL,
                    eq_treble REAL,

                    -- AI-Generated Tags (to be populated by song tagger)
                    tags TEXT,

                    -- Timestamps
                    added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    
                    -- Local Playback Stats
                    local_play_count INTEGER DEFAULT 0,
                    last_played_at TIMESTAMP
                )
            """)
            conn.commit()
        self.logger.info(f"Database initialized at {self.db_path}")

    def archive_saved_tracks(self, limit: int = 50) -> int:
        """Archive user's saved/liked tracks.

        Args:
            limit: Maximum number of tracks to fetch (None for all)

        Returns:
            Number of tracks archived
        """
        self.logger.info("Fetching saved tracks from Spotify...")
        archived_count = 0
        offset = 0
        batch_size = 50

        while True:
            results = self.sp.current_user_saved_tracks(limit=batch_size, offset=offset)
            if not results['items']:
                break

            tracks = [item['track'] for item in results['items']]
            archived_count += self._archive_tracks(tracks)

            offset += batch_size
            if limit and offset >= limit:
                break
            if not results['next']:
                break

        self.logger.info(f"Archived {archived_count} saved tracks")
        return archived_count

    def archive_playlist(self, playlist_id: str) -> int:
        """Archive all tracks from a specific playlist.

        Args:
            playlist_id: Spotify playlist ID or URI

        Returns:
            Number of tracks archived
        """
        self.logger.info(f"Fetching playlist {playlist_id}...")
        archived_count = 0
        offset = 0

        while True:
            results = self.sp.playlist_tracks(playlist_id, offset=offset)
            if not results['items']:
                break

            tracks = [item['track'] for item in results['items'] if item['track']]
            archived_count += self._archive_tracks(tracks)

            offset += len(results['items'])
            if not results['next']:
                break

        self.logger.info(f"Archived {archived_count} tracks from playlist")
        return archived_count

    def archive_top_tracks(self, time_range: str = "medium_term", limit: int = 50) -> int:
        """Archive user's top tracks.

        Args:
            time_range: 'short_term' (4 weeks), 'medium_term' (6 months), or 'long_term' (years)
            limit: Number of top tracks to fetch (max 50)

        Returns:
            Number of tracks archived
        """
        self.logger.info(f"Fetching top tracks ({time_range})...")
        results = self.sp.current_user_top_tracks(time_range=time_range, limit=limit)
        tracks = results['items']
        archived_count = self._archive_tracks(tracks)
        self.logger.info(f"Archived {archived_count} top tracks")
        return archived_count

    def _archive_tracks(self, tracks: List[Dict]) -> int:
        """Archive a batch of tracks with rich metadata from multiple Spotify endpoints.

        This method implements a 5-step metadata gathering process:
        1. Extract track basic info (already in tracks parameter)
        2. Fetch album details for release dates
        3. Fetch artist details for genres
        4. Fetch artist top tracks for popularity metrics
        5. Fetch related artists for genre expansion

        Args:
            tracks: List of track objects from Spotify API

        Returns:
            Number of tracks successfully archived
        """
        if not tracks:
            return 0

        # Filter valid tracks
        valid_tracks = [track for track in tracks if track and track.get('id')]
        if not valid_tracks:
            return 0

        self.logger.info(f"Processing {len(valid_tracks)} tracks for metadata archival...")

        # Step 1: Collect unique album IDs
        album_ids = list(set(
            track['album']['id'] for track in valid_tracks
            if track.get('album') and track['album'].get('id')
        ))

        # Step 2: Batch fetch album details (release dates)
        albums_info = {}
        if album_ids:
            self.logger.debug(f"Fetching {len(album_ids)} album details...")
            for i in range(0, len(album_ids), 20):  # Albums endpoint: max 20 per request
                batch = album_ids[i:i + 20]
                try:
                    albums = self.sp.albums(batch)['albums']
                    for album in albums:
                        if album:
                            albums_info[album['id']] = {
                                'release_date': album.get('release_date', '')
                            }
                except Exception as e:
                    self.logger.warning(f"Failed to fetch album batch: {e}")

        # Step 3: Collect unique artist IDs and batch fetch artist details
        artist_ids = list(set(
            artist['id'] for track in valid_tracks
            for artist in track.get('artists', [])
            if artist and artist.get('id')
        ))

        artists_info = {}
        if artist_ids:
            self.logger.debug(f"Fetching {len(artist_ids)} artist details...")
            for i in range(0, len(artist_ids), 50):  # Artists endpoint: max 50 per request
                batch = artist_ids[i:i + 50]
                try:
                    artists = self.sp.artists(batch)['artists']
                    for artist in artists:
                        if artist:
                            artists_info[artist['id']] = {
                                'genres': artist.get('genres', [])
                            }
                except Exception as e:
                    self.logger.warning(f"Failed to fetch artist batch: {e}")

        # Step 4: Fetch top tracks for each artist (compute avg popularity)
        self.logger.debug(f"Fetching top tracks for {len(artist_ids)} artists...")
        for artist_id in artist_ids:
            if artist_id not in artists_info:
                continue
            try:
                top_tracks = self.sp.artist_top_tracks(artist_id)['tracks']
                if top_tracks:
                    avg_popularity = sum(t.get('popularity', 0) for t in top_tracks) / len(top_tracks)
                    artists_info[artist_id]['top_tracks_avg_popularity'] = avg_popularity
                else:
                    artists_info[artist_id]['top_tracks_avg_popularity'] = 0
            except Exception as e:
                self.logger.warning(f"Failed to fetch top tracks for artist {artist_id}: {e}")
                artists_info[artist_id]['top_tracks_avg_popularity'] = 0

        # Step 5: Fetch related artists for each artist (aggregate genres)
        self.logger.debug(f"Fetching related artists for {len(artist_ids)} artists...")
        for artist_id in artist_ids:
            if artist_id not in artists_info:
                continue
            try:
                related = self.sp.artist_related_artists(artist_id)['artists'][:10]  # Limit to top 10
                related_genres = []
                for related_artist in related:
                    related_genres.extend(related_artist.get('genres', []))
                # Remove duplicates while preserving order
                artists_info[artist_id]['related_genres'] = list(dict.fromkeys(related_genres))
            except Exception as e:
                self.logger.warning(f"Failed to fetch related artists for {artist_id}: {e}")
                artists_info[artist_id]['related_genres'] = []

        # Store in database
        archived_count = 0
        with sqlite3.connect(self.db_path) as conn:
            for track in valid_tracks:
                try:
                    # Extract track info
                    track_id = track['id']
                    track_name = track['name']
                    artist_name = ', '.join(artist['name'] for artist in track.get('artists', []))
                    album_name = track.get('album', {}).get('name', '')
                    duration_ms = track.get('duration_ms', 0)
                    popularity = track.get('popularity', 0)
                    explicit = 1 if track.get('explicit') else 0

                    # Get release date from album info
                    album_id = track.get('album', {}).get('id')
                    release_date = albums_info.get(album_id, {}).get('release_date', '') if album_id else ''

                    # Aggregate artist genres and compute avg top track popularity
                    primary_artist_id = track['artists'][0]['id'] if track.get('artists') else None
                    artist_genres = []
                    top_tracks_avg_pop = 0
                    related_genres = []

                    if primary_artist_id and primary_artist_id in artists_info:
                        artist_data = artists_info[primary_artist_id]
                        artist_genres = artist_data.get('genres', [])
                        top_tracks_avg_pop = artist_data.get('top_tracks_avg_popularity', 0)
                        related_genres = artist_data.get('related_genres', [])

                    # Insert into database
                    conn.execute("""
                        INSERT OR REPLACE INTO songs (
                            track_id, name, artist, album, duration_ms,
                            release_date, popularity, explicit,
                            artist_genres, artist_top_tracks_avg_popularity,
                            related_artists_genres,
                            processing_status,
                            tags,
                            last_updated
                        ) VALUES (
                            ?, ?, ?, ?, ?,
                            ?, ?, ?,
                            ?, ?,
                            ?,
                            ?,
                            ?,
                            CURRENT_TIMESTAMP
                        )
                    """, (
                        track_id,
                        track_name,
                        artist_name,
                        album_name,
                        duration_ms,
                        release_date,
                        popularity,
                        explicit,
                        ', '.join(artist_genres[:10]),  # Store top 10 artist genres
                        top_tracks_avg_pop,
                        ', '.join(related_genres[:20]),  # Store top 20 related artist genres
                        'pending',  # Default processing status
                        None  # Tags will be populated by song_tagger
                    ))
                    archived_count += 1

                except Exception as e:
                    self.logger.error(f"Failed to archive track {track.get('name', 'unknown')}: {e}")
                    continue

            conn.commit()

        self.logger.info(f"Successfully archived {archived_count} tracks to database")
        return archived_count

    def archive_single_track(self, track_id: str) -> bool:
        """Fetches and archives a single track by its ID."""
        self.logger.info(f"Archiving single track: {track_id}")
        try:
            track = self.sp.track(track_id)
            if not track:
                self.logger.error(f"Could not find track with ID: {track_id}")
                return False
            
            # _archive_tracks expects a list of tracks
            archived_count = self._archive_tracks([track])
            return archived_count > 0
        except Exception as e:
            self.logger.error(f"Failed to archive single track {track_id}: {e}")
            return False

    def get_song_profile(self, track_id: str) -> Optional[Dict]:
        """Retrieve comprehensive song profile from database.

        Args:
            track_id: Spotify track ID

        Returns:
            Dictionary containing song data, or None if not found
        """
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute(
                "SELECT * FROM songs WHERE track_id = ?",
                (track_id,)
            )
            row = cursor.fetchone()

            if row:
                return dict(row)
            return None

    def update_song_eq(self, track_id: str, eq_values: Dict) -> bool:
        """Update EQ settings for a specific track.

        Args:
            track_id: Spotify track ID
            eq_values: Dictionary with EQ band values (bass, low_mid, mid, high_mid, treble)

        Returns:
            True if update was successful, False otherwise
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.execute(
                    """
                    UPDATE songs
                    SET eq_bass = ?,
                        eq_low_mid = ?,
                        eq_mid = ?,
                        eq_high_mid = ?,
                        eq_treble = ?
                    WHERE track_id = ?
                    """,
                    (
                        eq_values.get('bass', 0.0),
                        eq_values.get('low_mid', 0.0),
                        eq_values.get('mid', 0.0),
                        eq_values.get('high_mid', 0.0),
                        eq_values.get('treble', 0.0),
                        track_id
                    )
                )
                conn.commit()

                if cursor.rowcount > 0:
                    self.logger.info(f"Updated EQ profile for track {track_id}")
                    return True
                else:
                    self.logger.warning(f"Track {track_id} not found in database for EQ update")
                    return False

        except Exception as e:
            self.logger.error(f"Failed to update EQ for track {track_id}: {e}")
            return False

    def get_database_stats(self) -> Dict:
        """Get statistics about the archived songs.

        Returns:
            Dictionary with database statistics
        """
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute("""
                SELECT
                    COUNT(*) as total_songs,
                    AVG(popularity) as avg_popularity,
                    AVG(duration_ms) as avg_duration_ms,
                    COUNT(DISTINCT artist) as unique_artists,
                    SUM(CASE WHEN processing_status = 'pending' THEN 1 ELSE 0 END) as pending_eq_processing
                FROM songs
            """)
            row = cursor.fetchone()

            return {
                'total_songs': row[0],
                'avg_popularity': row[1],
                'avg_duration_ms': row[2],
                'unique_artists': row[3],
                'pending_eq_processing': row[4]
            }

    def get_all_unique_tags(self) -> List[str]:
        """Extract all unique tags from the database.

        This includes unique values from:
        - Artist names
        - Song names (individual words)
        - Artist genres
        - Related artist genres
        - Album names

        Returns:
            Sorted list of unique tags found in the database
        """
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute("""
                SELECT
                    artist,
                    name,
                    artist_genres,
                    related_artists_genres,
                    album
                FROM songs
            """)
            rows = cursor.fetchall()

        tags_set = set()

        for row in rows:
            artist, name, artist_genres, related_genres, album = row

            # Add artist name
            if artist:
                tags_set.add(artist.lower())

            # Add individual words from song name
            if name:
                for word in name.lower().split():
                    # Remove common punctuation
                    word = word.strip('.,!?()[]{}"\':;')
                    if len(word) > 2:  # Skip very short words
                        tags_set.add(word)

            # Add genres from artist_genres (comma-separated)
            if artist_genres:
                for genre in artist_genres.split(','):
                    genre = genre.strip().lower()
                    if genre:
                        tags_set.add(genre)

            # Add genres from related_artists_genres
            if related_genres:
                for genre in related_genres.split(','):
                    genre = genre.strip().lower()
                    if genre:
                        tags_set.add(genre)

            # Add album name
            if album:
                tags_set.add(album.lower())

        # Convert to sorted list
        unique_tags = sorted(list(tags_set))

        self.logger.debug(f"Extracted {len(unique_tags)} unique tags from database")
        return unique_tags

    def find_songs_by_tags(self, tags: List[str], limit: int = 10) -> List[Dict]:
        """Search for songs matching any of the provided tags.

        Searches across artist name, song name, artist genres, related artist genres, and album.

        Args:
            tags: List of search terms/tags to match
            limit: Maximum number of songs to return

        Returns:
            List of song dictionaries with metadata, ordered by relevance (popularity)
        """
        if not tags:
            self.logger.debug("No tags provided for search")
            return []

        self.logger.debug(f"Searching for songs with tags: {tags}")

        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row

            # Build WHERE clause with OR conditions for each tag across multiple fields
            where_clauses = []
            params = []

            for tag in tags:
                tag_pattern = f"%{tag}%"
                where_clauses.append("""(
                    artist LIKE ? OR
                    name LIKE ? OR
                    artist_genres LIKE ? OR
                    related_artists_genres LIKE ? OR
                    album LIKE ? OR
                    tags LIKE ?
                )""")
                # Each tag needs to be added 6 times (one for each field)
                params.extend([tag_pattern] * 6)

            where_clause = " OR ".join(where_clauses)

            query = f"""
                SELECT
                    track_id, name, artist, album,
                    release_date, popularity, explicit,
                    artist_genres, related_artists_genres,
                    duration_ms,
                    eq_bass, eq_low_mid, eq_mid, eq_high_mid, eq_treble
                FROM songs
                WHERE {where_clause}
                ORDER BY popularity DESC
                LIMIT ?
            """
            params.append(limit)

            cursor = conn.execute(query, params)
            rows = cursor.fetchall()

            songs = [dict(row) for row in rows]
            self.logger.debug(f"Found {len(songs)} matching songs")

            return songs

    def _display_playlists(self) -> List[Dict]:
        """Fetch and display user's playlists in a numbered list.

        Returns:
            List of playlist dictionaries with 'id', 'name', and 'tracks' keys
        """
        self.logger.info("Fetching your Spotify playlists...")
        playlists = []
        offset = 0
        limit = 50

        # Fetch all user playlists
        while True:
            results = self.sp.current_user_playlists(limit=limit, offset=offset)
            if not results['items']:
                break

            for playlist in results['items']:
                if playlist:
                    playlists.append({
                        'id': playlist['id'],
                        'name': playlist['name'],
                        'tracks': playlist['tracks']['total']
                    })

            offset += limit
            if not results['next']:
                break

        if not playlists:
            print("\nNo playlists found in your Spotify account.")
            return []

        # Display playlists
        print("\n" + "=" * 70)
        print("YOUR SPOTIFY PLAYLISTS")
        print("=" * 70)
        print(f"{'#':<5} {'Playlist Name':<45} {'Tracks':<10}")
        print("-" * 70)

        for idx, playlist in enumerate(playlists, 1):
            name = playlist['name'][:43] + "..." if len(playlist['name']) > 45 else playlist['name']
            print(f"{idx:<5} {name:<45} {playlist['tracks']:<10}")

        print("=" * 70)
        return playlists

    def get_user_playlists(self) -> List[Dict]:
        """Fetches user's playlists without printing to console."""
        playlists = []
        offset = 0
        limit = 50
        while True:
            results = self.sp.current_user_playlists(limit=limit, offset=offset)
            if not results['items']:
                break
            for playlist in results['items']:
                if playlist:
                    playlists.append({
                        'id': playlist['id'],
                        'name': playlist['name'],
                        'tracks': playlist['tracks']['total']
                    })
            offset += limit
            if not results['next']:
                break
        return playlists

    def run_archive_playlist(self, playlist_id: str) -> int:
        """Wrapper to archive a playlist and return the count."""
        self.logger.info(f"Starting archival for playlist ID: {playlist_id}")
        count = self.archive_playlist(playlist_id)
        self.logger.info(f"Archival complete. Archived {count} tracks.")
        return count

    def log_song_play(self, track_id: str) -> bool:
        """Log a local playback of a song.

        Increments local_play_count and updates last_played_at.

        Args:
            track_id: Spotify track ID

        Returns:
            True if successful, False otherwise
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.execute(
                    """
                    UPDATE songs
                    SET local_play_count = COALESCE(local_play_count, 0) + 1,
                        last_played_at = CURRENT_TIMESTAMP
                    WHERE track_id = ?
                    """,
                    (track_id,)
                )
                conn.commit()

                if cursor.rowcount > 0:
                    self.logger.info(f"Logged play for track {track_id}")
                    return True
                else:
                    self.logger.warning(f"Track {track_id} not found in database for play logging")
                    return False

        except Exception as e:
            self.logger.error(f"Failed to log play for track {track_id}: {e}")
            return False

    def get_top_local_songs(self, limit: int = 5) -> List[Dict]:
        """Get top songs based on local playback count.

        Args:
            limit: Number of songs to return

        Returns:
            List of song dictionaries
        """
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute("""
                SELECT
                    track_id, name, artist, album,
                    local_play_count, last_played_at,
                    eq_bass, eq_low_mid, eq_mid, eq_high_mid, eq_treble
                FROM songs
                WHERE local_play_count > 0
                ORDER BY local_play_count DESC, last_played_at DESC
                LIMIT ?
            """, (limit,))
            
            return [dict(row) for row in cursor.fetchall()]

    def get_top_local_artists(self, limit: int = 5) -> List[Dict]:
        """Get top artists based on aggregated local playback counts.

        Args:
            limit: Number of artists to return

        Returns:
            List of dictionaries with 'artist' and 'total_plays'
        """
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute("""
                SELECT
                    artist,
                    SUM(local_play_count) as total_plays
                FROM songs
                WHERE local_play_count > 0
                GROUP BY artist
                ORDER BY total_plays DESC
                LIMIT ?
            """, (limit,))
            
            return [dict(row) for row in cursor.fetchall()]



if __name__ == '__main__':
    from src.utils import Config
    from dotenv import load_dotenv
    import os

    load_dotenv()
    config = Config()

    # Ensure environment variables are loaded
    client_id = os.getenv("SPOTIFY_CLIENT_ID")
    client_secret = os.getenv("SPOTIFY_CLIENT_SECRET")

    if not client_id or not client_secret:
        print("Error: SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET environment variables must be set.")
        print("Please create a .env file in the 'src' directory with these values.")
        exit(1)

    archivist = SongArchivist(
        client_id=client_id,
        client_secret=client_secret,
        redirect_uri=config.spotify_redirect_uri,
        database_path=config.database_path,
        log_level=config.log_level
    )

    def main_menu():
        while True:
            print("\n--- Song Archivist Menu ---")
            print("1. Archive My Saved Tracks")
            print("2. Archive a Playlist")
            print("3. Archive My Top Tracks")
            print("4. View Database Stats")
            print("5. Exit")
            choice = input("Enter your choice: ")

            if choice == '1':
                archivist.archive_saved_tracks()
            elif choice == '2':
                playlists = archivist._display_playlists()
                if playlists:
                    try:
                        p_choice = int(input("Enter the playlist number to archive: "))
                        if 1 <= p_choice <= len(playlists):
                            playlist_id = playlists[p_choice - 1]['id']
                            archivist.archive_playlist(playlist_id)
                        else:
                            print("Invalid playlist number.")
                    except ValueError:
                        print("Invalid input. Please enter a number.")
            elif choice == '3':
                print("Select time range for top tracks:")
                print("  a. Short Term (last 4 weeks)")
                print("  b. Medium Term (last 6 months)")
                print("  c. Long Term (several years)")
                t_choice = input("Enter choice (a/b/c): ").lower()
                time_ranges = {'a': 'short_term', 'b': 'medium_term', 'c': 'long_term'}
                if t_choice in time_ranges:
                    archivist.archive_top_tracks(time_range=time_ranges[t_choice])
                else:
                    print("Invalid choice.")
            elif choice == '4':
                stats = archivist.get_database_stats()
                print("\n--- Database Stats ---")
                for key, value in stats.items():
                    print(f"{key.replace('_', ' ').title()}: {value}")
                print("----------------------")
            elif choice == '5':
                print("Exiting Song Archivist.")
                break
            else:
                print("Invalid choice. Please try again.")

    main_menu()
