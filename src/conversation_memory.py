"""
Conversation Memory Module

Responsibility: Manage conversation history, context, and user profile
for maintaining coherent, contextual AI chat interactions.
"""

import sqlite3
import json
import uuid
from pathlib import Path
from typing import List, Dict, Optional, Any
from datetime import datetime
from src.utils import setup_logger


class ConversationMemory:
    """Manages conversation history and context for AI chat interactions."""

    def __init__(self, database_path: str, log_level: str = "INFO"):
        """Initialize conversation memory manager.

        Args:
            database_path: Path to SQLite database file
            log_level: Logging level
        """
        self.logger = setup_logger(__name__, log_level)
        self.db_path = Path(database_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

        # Initialize database schema
        self._init_conversation_tables()

        self.logger.info("Conversation Memory initialized successfully")

    def _init_conversation_tables(self) -> None:
        """Initialize database tables for conversation history and user profiles."""
        with sqlite3.connect(self.db_path) as conn:
            # Conversations table - stores individual message exchanges
            conn.execute("""
                CREATE TABLE IF NOT EXISTS conversations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    user_message TEXT NOT NULL,
                    ai_response TEXT,
                    extracted_tags TEXT,
                    retrieved_songs TEXT,
                    metadata TEXT
                )
            """)

            # Create index for faster session queries
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_session_id
                ON conversations(session_id, timestamp)
            """)

            # Check if old user_profiles schema exists (migration path)
            cursor = conn.execute("""
                SELECT COUNT(*) FROM sqlite_master
                WHERE type='table' AND name='user_profiles'
            """)
            table_exists = cursor.fetchone()[0] > 0

            if table_exists:
                # Check if old schema columns exist
                cursor = conn.execute("PRAGMA table_info(user_profiles)")
                columns = {row[1] for row in cursor.fetchall()}

                if 'preferences_json' in columns:
                    # Migrate old schema to new schema
                    self.logger.info("Migrating user_profiles table to new hybrid JSON+Markdown schema")

                    # Backup old data
                    cursor = conn.execute("SELECT * FROM user_profiles")
                    old_profiles = cursor.fetchall()

                    # Drop old table
                    conn.execute("DROP TABLE user_profiles")

                    # Create new schema
                    conn.execute("""
                        CREATE TABLE user_profiles (
                            user_id TEXT PRIMARY KEY,
                            profile_text TEXT,
                            last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                        )
                    """)

                    # Migrate old data to new format (if any existed)
                    for profile in old_profiles:
                        user_id = profile[0]
                        created_at = profile[6] if len(profile) > 6 else None

                        # Create empty hybrid profile structure
                        hybrid_profile = {
                            "core_tastes": "",
                            "recent_trends": "",
                            "listening_patterns": "",
                            "evolution_notes": "Profile migrated from legacy schema"
                        }

                        conn.execute("""
                            INSERT INTO user_profiles (user_id, profile_text, created_at)
                            VALUES (?, ?, ?)
                        """, (user_id, json.dumps(hybrid_profile), created_at))

                    self.logger.info(f"Migrated {len(old_profiles)} user profiles to new schema")
                else:
                    # New schema already exists, no migration needed
                    self.logger.debug("user_profiles table already uses new schema")
            else:
                # Create new schema from scratch
                conn.execute("""
                    CREATE TABLE user_profiles (
                        user_id TEXT PRIMARY KEY,
                        profile_text TEXT,
                        last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)

            conn.commit()

        self.logger.info("Conversation database tables initialized")

    def create_session(self) -> str:
        """Create a new conversation session.

        Returns:
            Unique session ID
        """
        session_id = str(uuid.uuid4())
        self.logger.info(f"Created new conversation session: {session_id}")
        return session_id

    def add_message(
        self,
        session_id: str,
        user_message: str,
        ai_response: Optional[str] = None,
        extracted_tags: Optional[List[str]] = None,
        retrieved_songs: Optional[List[Dict]] = None,
        metadata: Optional[Dict[str, Any]] = None
    ) -> int:
        """Add a message exchange to the conversation history.

        Args:
            session_id: Conversation session ID
            user_message: User's message text
            ai_response: AI's response text (optional, can be updated later)
            extracted_tags: Tags extracted from the message
            retrieved_songs: Songs retrieved for this message
            metadata: Additional metadata about this exchange

        Returns:
            Database record ID for this message
        """
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute("""
                INSERT INTO conversations (
                    session_id, user_message, ai_response,
                    extracted_tags, retrieved_songs, metadata
                ) VALUES (?, ?, ?, ?, ?, ?)
            """, (
                session_id,
                user_message,
                ai_response,
                json.dumps(extracted_tags) if extracted_tags else None,
                json.dumps(retrieved_songs, default=str) if retrieved_songs else None,
                json.dumps(metadata) if metadata else None
            ))
            conn.commit()
            record_id = cursor.lastrowid

        self.logger.debug(f"Added message to session {session_id[:8]}... (ID: {record_id})")
        return record_id

    def update_message_response(
        self,
        record_id: int,
        ai_response: str,
        extracted_tags: Optional[List[str]] = None,
        retrieved_songs: Optional[List[Dict]] = None
    ) -> None:
        """Update an existing message record with AI response and results.

        Args:
            record_id: Database record ID
            ai_response: AI's response text
            extracted_tags: Tags extracted from the message
            retrieved_songs: Songs retrieved for this message
        """
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                UPDATE conversations
                SET
                    ai_response = ?,
                    extracted_tags = ?,
                    retrieved_songs = ?
                WHERE id = ?
            """, (
                ai_response,
                json.dumps(extracted_tags) if extracted_tags else None,
                json.dumps(retrieved_songs, default=str) if retrieved_songs else None,
                record_id
            ))
            conn.commit()

    def get_conversation_history(
        self,
        session_id: str,
        limit: int = 10
    ) -> List[Dict[str, Any]]:
        """Retrieve conversation history for a session.

        Args:
            session_id: Conversation session ID
            limit: Maximum number of messages to retrieve (most recent)

        Returns:
            List of conversation message dictionaries, ordered chronologically
        """
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute("""
                SELECT
                    id, timestamp, user_message, ai_response,
                    extracted_tags, retrieved_songs, metadata
                FROM conversations
                WHERE session_id = ?
                ORDER BY timestamp DESC
                LIMIT ?
            """, (session_id, limit))

            rows = cursor.fetchall()

            # Reverse to get chronological order
            history = []
            for row in reversed(rows):
                history.append({
                    'id': row['id'],
                    'timestamp': row['timestamp'],
                    'user_message': row['user_message'],
                    'ai_response': row['ai_response'],
                    'extracted_tags': json.loads(row['extracted_tags']) if row['extracted_tags'] else [],
                    'retrieved_songs': json.loads(row['retrieved_songs']) if row['retrieved_songs'] else [],
                    'metadata': json.loads(row['metadata']) if row['metadata'] else {}
                })

            return history

    def get_previous_tags(self, session_id: str, limit: int = 5) -> List[str]:
        """Get all unique tags used in previous messages in this session.

        This helps maintain tag consistency across the conversation.

        Args:
            session_id: Conversation session ID
            limit: Number of recent messages to look at

        Returns:
            List of unique tags from previous messages, ordered by recency
        """
        history = self.get_conversation_history(session_id, limit=limit)

        # Collect all tags, maintaining order of first appearance
        seen_tags = set()
        ordered_tags = []

        for message in reversed(history):  # Most recent first
            for tag in message.get('extracted_tags', []):
                if tag and tag not in seen_tags:
                    seen_tags.add(tag)
                    ordered_tags.append(tag)

        return ordered_tags

    def get_previous_songs(self, session_id: str, limit: int = 3) -> List[Dict]:
        """Get songs discussed in previous messages in this session.

        Args:
            session_id: Conversation session ID
            limit: Number of recent messages to look at

        Returns:
            List of song dictionaries from previous messages
        """
        history = self.get_conversation_history(session_id, limit=limit)

        # Collect all songs, avoiding duplicates
        seen_tracks = set()
        songs = []

        for message in reversed(history):  # Most recent first
            for song in message.get('retrieved_songs', []):
                track_id = song.get('track_id')
                if track_id and track_id not in seen_tracks:
                    seen_tracks.add(track_id)
                    songs.append(song)

        return songs

    def format_conversation_context(
        self,
        session_id: str,
        limit: int = 5
    ) -> str:
        """Format conversation history as a string for AI context.

        Args:
            session_id: Conversation session ID
            limit: Number of recent messages to include

        Returns:
            Formatted conversation history string
        """
        history = self.get_conversation_history(session_id, limit=limit)

        if not history:
            return "(No previous conversation)"

        lines = []
        for msg in history:
            lines.append(f"User: {msg['user_message']}")
            if msg['ai_response']:
                # Truncate long responses
                response = msg['ai_response']
                if len(response) > 200:
                    response = response[:197] + "..."
                lines.append(f"Assistant: {response}")

        return "\n".join(lines)

    def get_user_profile(self, user_id: str = "default") -> Dict[str, Any]:
        """Retrieve user profile data in hybrid JSON+Markdown format.

        The profile uses a hybrid structure where the profile_text column stores
        a JSON object with Markdown string values for rich, human-readable content.

        Profile Structure:
        {
            "core_tastes": "Markdown description of fundamental music preferences",
            "recent_trends": "Markdown summary of recent listening patterns",
            "listening_patterns": "Markdown analysis of temporal/contextual patterns",
            "evolution_notes": "Markdown notes on taste evolution over time"
        }

        This format allows:
        - Rich, natural language descriptions (Markdown)
        - Easy AI generation and updates
        - Human-readable profile content
        - Structured storage (JSON)

        Args:
            user_id: User identifier (default: "default")

        Returns:
            User profile dictionary with Markdown string values
            Returns empty structure if profile doesn't exist
        """
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute("""
                SELECT
                    profile_text,
                    last_updated,
                    created_at
                FROM user_profiles
                WHERE user_id = ?
            """, (user_id,))

            row = cursor.fetchone()

        if row and row['profile_text']:
            try:
                profile = json.loads(row['profile_text'])
                # Add metadata
                profile['_metadata'] = {
                    'last_updated': row['last_updated'],
                    'created_at': row['created_at']
                }
                return profile
            except json.JSONDecodeError as e:
                self.logger.error(f"Failed to parse profile_text for user {user_id}: {e}")
                # Return empty profile on parse error
                return self._get_empty_profile_structure()
        else:
            # Return empty profile structure
            return self._get_empty_profile_structure()

    def _get_empty_profile_structure(self) -> Dict[str, Any]:
        """Return empty hybrid profile structure.

        Returns:
            Empty profile dictionary with Markdown string placeholders
        """
        return {
            "core_tastes": "",
            "recent_trends": "",
            "listening_patterns": "",
            "evolution_notes": "",
            "_metadata": {
                "last_updated": None,
                "created_at": None
            }
        }

    def create_or_update_user_profile(
        self,
        user_id: str = "default",
        profile_text: Optional[Dict[str, str]] = None
    ) -> None:
        """Create or update user profile in hybrid JSON+Markdown format.

        This method stores the user profile using the hybrid format where
        the profile_text is a JSON object containing Markdown strings.

        Expected profile_text structure:
        {
            "core_tastes": "Markdown string describing core music preferences",
            "recent_trends": "Markdown string with recent listening trends",
            "listening_patterns": "Markdown string analyzing listening patterns",
            "evolution_notes": "Markdown string tracking taste evolution"
        }

        Args:
            user_id: User identifier (default: "default")
            profile_text: Dictionary with Markdown string values for each profile section
                         If None, creates empty profile
        """
        if profile_text is None:
            profile_text = self._get_empty_profile_structure()

        # Remove metadata if present (shouldn't be stored)
        profile_to_store = {k: v for k, v in profile_text.items() if k != '_metadata'}

        # Check if profile already exists
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute("""
                SELECT created_at FROM user_profiles WHERE user_id = ?
            """, (user_id,))
            existing_profile = cursor.fetchone()

            if existing_profile:
                # Update existing profile, preserve created_at
                conn.execute("""
                    UPDATE user_profiles
                    SET profile_text = ?,
                        last_updated = CURRENT_TIMESTAMP
                    WHERE user_id = ?
                """, (json.dumps(profile_to_store), user_id))
                self.logger.info(f"Updated user profile for {user_id}")
            else:
                # Create new profile
                conn.execute("""
                    INSERT INTO user_profiles (user_id, profile_text)
                    VALUES (?, ?)
                """, (user_id, json.dumps(profile_to_store)))
                self.logger.info(f"Created new user profile for {user_id}")

            conn.commit()

    def get_recent_songs(
        self,
        timeframe_days: int = 180,
        limit: int = 100,
        user_id: str = "default"
    ) -> List[Dict[str, Any]]:
        """Query recent songs added within the specified timeframe.

        This method queries the songs table to retrieve songs added within
        the last N days, sorted by most recent first. Used for generating
        recency summaries and analyzing recent listening patterns.

        Args:
            timeframe_days: Number of days to look back (default: 180 = 6 months)
            limit: Maximum number of songs to return (default: 100)
            user_id: User identifier for future multi-user support (currently unused)

        Returns:
            List of song dictionaries with metadata, ordered by added_at DESC
        """
        # NOTE: Currently assumes single-user system. The user_id parameter
        # is included for future multi-user support when songs table gets
        # a user_id column.

        # Calculate the date threshold
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute("""
                SELECT
                    track_id,
                    name,
                    artist,
                    album,
                    duration_ms,
                    release_date,
                    popularity,
                    explicit,
                    artist_genres,
                    tags,
                    added_at
                FROM songs
                WHERE added_at >= datetime('now', '-' || ? || ' days')
                ORDER BY added_at DESC
                LIMIT ?
            """, (timeframe_days, limit))

            rows = cursor.fetchall()

        # Convert rows to dictionaries
        recent_songs = []
        for row in rows:
            song = {
                'track_id': row['track_id'],
                'name': row['name'],
                'artist': row['artist'],
                'album': row['album'],
                'duration_ms': row['duration_ms'],
                'release_date': row['release_date'],
                'popularity': row['popularity'],
                'explicit': bool(row['explicit']),
                'artist_genres': row['artist_genres'],
                'tags': row['tags'],
                'added_at': row['added_at']
            }
            recent_songs.append(song)

        self.logger.debug(f"Retrieved {len(recent_songs)} songs from last {timeframe_days} days")
        return recent_songs

    def clear_old_conversations(self, days: int = 30) -> int:
        """Clear conversation history older than specified days.

        Args:
            days: Number of days to retain

        Returns:
            Number of deleted records
        """
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute("""
                DELETE FROM conversations
                WHERE timestamp < datetime('now', '-' || ? || ' days')
            """, (days,))
            conn.commit()
            deleted_count = cursor.rowcount

        self.logger.info(f"Cleared {deleted_count} conversation records older than {days} days")
        return deleted_count

    def get_session_stats(self, session_id: str) -> Dict[str, Any]:
        """Get statistics for a conversation session.

        Args:
            session_id: Conversation session ID

        Returns:
            Dictionary with session statistics
        """
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute("""
                SELECT
                    COUNT(*) as message_count,
                    MIN(timestamp) as started_at,
                    MAX(timestamp) as last_message_at
                FROM conversations
                WHERE session_id = ?
            """, (session_id,))

            row = cursor.fetchone()

        return {
            'message_count': row[0] or 0,
            'started_at': row[1],
            'last_message_at': row[2]
        }
