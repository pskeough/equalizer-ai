"""
Profile Engine Module

Responsibility: AI-driven user taste profile generation, analysis, and updates.
Implements:
  1. Recency Profile Summarization - Analyze recent listening activity
  2. Differential Analysis Engine - Compare recent vs core profile
  3. Additive Update System - Intelligently update profiles without dilution
"""

import json
from typing import Dict, List, Any, Optional
from google import genai
from google.genai.types import GenerateContentConfig

from src.utils import setup_logger, Config
from src.conversation_memory import ConversationMemory


def generate_recency_summary(
    recent_songs: List[Dict[str, Any]],
    client: genai.Client,
    config: Config,
    logger
) -> Dict[str, Any]:
    """Generate an AI summary of recent listening activity.

    Analyzes a list of recently added songs and generates a structured
    JSON summary of listening patterns, trends, and characteristics.

    Args:
        recent_songs: List of song dictionaries from get_recent_songs()
        client: Gemini AI client
        config: Application configuration
        logger: Logger instance

    Returns:
        Dictionary with recency summary:
        {
            "dominant_genres": ["genre1", "genre2", ...],
            "mood_patterns": ["energetic", "melancholic", ...],
            "artist_focus": ["artist1", "artist2", ...],
            "temporal_patterns": "Description of when songs were added",
            "musical_characteristics": "Musical elements description",
            "summary_text": "Natural language summary",
            "astrology_sign": "Music Astrology Sign (e.g., 'The Melancholic Voyager')"
        }

    Raises:
        ValueError: If recent_songs is empty
        Exception: If AI call fails
    """
    if not recent_songs:
        raise ValueError("Cannot generate recency summary with empty song list")

    logger.debug(f"Generating recency summary for {len(recent_songs)} songs")

    # Format songs for AI context (limit to most relevant fields)
    songs_context = []
    for song in recent_songs[:50]:  # Limit to 50 most recent for token efficiency
        song_info = f"- \"{song['name']}\" by {song['artist']}"
        if song.get('artist_genres'):
            song_info += f" (genres: {song['artist_genres']})"
        if song.get('added_at'):
            song_info += f" [added: {song['added_at']}]"
        songs_context.append(song_info)

    songs_context_str = "\n".join(songs_context)

    prompt = f"""Analyze these recently added songs and generate a structured summary of listening patterns.

RECENTLY ADDED SONGS ({len(recent_songs)} total, showing most recent 50):
{songs_context_str}

YOUR TASK:
Analyze this song list to identify:
1. DOMINANT GENRES - What genres appear most frequently? (return as array)
2. MOOD PATTERNS - What emotional tones/moods are represented? (return as array)
3. ARTIST FOCUS - Which artists appear multiple times or represent key trends? (return as array)
4. TEMPORAL PATTERNS - Are there patterns in WHEN songs were added? (return as string)
5. MUSICAL CHARACTERISTICS - What musical elements unite these songs? (return as string)
6. SUMMARY TEXT - A 2-3 sentence natural language summary (return as string)
7. ASTROLOGY SIGN - A creative "Music Astrology Sign" name for this taste profile (e.g., "The Neon Dreamer", "The Soulful Architect"). Be creative! (return as string)

IMPORTANT:
- Focus on PATTERNS and TRENDS, not just listing songs
- Look for connections between songs (genre overlaps, similar artists, era, style)
- Consider the temporal dimension (dates songs were added)
- Be specific: instead of "rock music", say "indie rock with post-punk influences"

Return ONLY valid JSON with this exact structure:
{{
  "dominant_genres": ["genre1", "genre2", "genre3"],
  "mood_patterns": ["mood1", "mood2"],
  "artist_focus": ["artist1", "artist2", "artist3"],
  "temporal_patterns": "Description of when/how songs were added",
  "musical_characteristics": "Description of shared musical elements",
  "musical_characteristics": "Description of shared musical elements",
  "summary_text": "2-3 sentence natural language summary",
  "astrology_sign": "Creative Name"
}}

JSON Response:"""

    try:
        # Use configured profile AI model
        profile_model = config.get('profile', 'ai_model', default='gemini-2.5-flash')

        response = client.models.generate_content(
            model=profile_model,
            contents=prompt,
            config=GenerateContentConfig(
                temperature=0.4,  # Moderate creativity for analysis
                response_mime_type="application/json"
            )
        )

        # Parse response
        from src.ai_pipeline import extract_json_from_response
        response_text = extract_json_from_response(response.text)
        recency_summary = json.loads(response_text)

        # Validate required keys
        required_keys = [
            "dominant_genres", "mood_patterns", "artist_focus",
            "temporal_patterns", "musical_characteristics", "summary_text", "astrology_sign"
        ]
        for key in required_keys:
            if key not in recency_summary:
                raise ValueError(f"Missing required key in recency summary: {key}")

        logger.debug(f"Generated recency summary: {recency_summary['summary_text'][:100]}...")
        return recency_summary

    except Exception as e:
        logger.error(f"Failed to generate recency summary: {e}")
        raise


def perform_differential_analysis(
    current_profile: Dict[str, str],
    recency_summary: Dict[str, Any],
    client: genai.Client,
    config: Config,
    logger
) -> Dict[str, Any]:
    """Perform AI differential analysis to determine if profile update is needed.

    Compares the recency summary against the current core profile and uses
    AI reasoning to decide if an additive update should be performed.

    This prevents profile dilution by only updating when:
    - New patterns emerge that aren't captured in the core profile
    - Significant shifts in taste occur
    - Temporal trends warrant documentation

    Args:
        current_profile: Current profile dict with Markdown strings
        recency_summary: Summary dict from generate_recency_summary()
        client: Gemini AI client
        config: Application configuration
        logger: Logger instance

    Returns:
        Dictionary with analysis result:
        {
            "update_required": true/false,
            "reasoning": "Explanation of decision",
            "updated_profile_text": {
                "core_tastes": "Updated markdown...",
                "recent_trends": "Updated markdown...",
                "listening_patterns": "Updated markdown...",
                "evolution_notes": "Updated markdown..."
            } (only if update_required is true)
        }

    Raises:
        Exception: If AI call fails
    """
    logger.debug("Performing differential analysis on profile vs recent activity")

    # Format current profile for AI context
    profile_sections = []
    for key in ["core_tastes", "recent_trends", "listening_patterns", "evolution_notes"]:
        content = current_profile.get(key, "")
        if content:
            profile_sections.append(f"## {key.replace('_', ' ').title()}\n{content}")
        else:
            profile_sections.append(f"## {key.replace('_', ' ').title()}\n(Empty)")

    current_profile_str = "\n\n".join(profile_sections)

    # Format recency summary
    recency_str = f"""
DOMINANT GENRES: {', '.join(recency_summary.get('dominant_genres', []))}
MOOD PATTERNS: {', '.join(recency_summary.get('mood_patterns', []))}
ARTIST FOCUS: {', '.join(recency_summary.get('artist_focus', []))}
TEMPORAL PATTERNS: {recency_summary.get('temporal_patterns', 'N/A')}
MUSICAL CHARACTERISTICS: {recency_summary.get('musical_characteristics', 'N/A')}
SUMMARY: {recency_summary.get('summary_text', 'N/A')}
"""

    prompt = f"""You are a music taste analyst. Your task is to determine if the user's profile needs updating based on recent activity.

CURRENT USER PROFILE (Markdown format):
{current_profile_str}

RECENT LISTENING ACTIVITY SUMMARY:
{recency_str}

YOUR TASK:
Analyze whether the recent activity represents:
1. NEW PATTERNS not captured in the core profile
2. SIGNIFICANT SHIFTS in taste that should be documented
3. TEMPORARY EXPLORATION that shouldn't dilute the core profile
4. REINFORCEMENT of existing preferences (no update needed)

DECISION CRITERIA:

UPDATE REQUIRED (update_required: true) when:
- Recent activity shows sustained interest in NEW genres/styles not in core profile
- A clear taste evolution is occurring (e.g., shifting from pop to indie rock)
- New listening patterns emerge (e.g., started exploring jazz after months of electronic)
- Recent trends represent a meaningful expansion of taste

NO UPDATE NEEDED (update_required: false) when:
- Recent activity just reinforces what's already in the core profile
- Recent exploration seems temporary/experimental (not sustained pattern)
- The core profile already captures these preferences
- Recent activity is too sparse or ambiguous to warrant update

IF UPDATE REQUIRED:
Generate an ADDITIVE update that:
- PRESERVES core tastes (don't overwrite or dilute)
- ADDS new patterns to "recent_trends"
- UPDATES "listening_patterns" if new temporal patterns emerge
- ADDS notes to "evolution_notes" documenting the shift
- LEAVES core_tastes mostly unchanged unless major evolution

IMPORTANT:
- Be conservative: when in doubt, DON'T update (better to skip than dilute)
- Think long-term: is this a passing phase or a real shift?
- Preserve the user's identity: core_tastes should be stable

Return ONLY valid JSON with this exact structure:

IF UPDATE NOT REQUIRED:
{{
  "update_required": false,
  "reasoning": "Detailed explanation of why no update is needed"
}}

IF UPDATE REQUIRED:
{{
  "update_required": true,
  "reasoning": "Detailed explanation of what changed and why update is needed",
  "updated_profile_text": {{
    "core_tastes": "Preserved/lightly updated markdown...",
    "recent_trends": "Updated with new patterns markdown...",
    "listening_patterns": "Updated patterns markdown...",
    "evolution_notes": "Added notes about this shift markdown..."
  }}
}}

JSON Response:"""

    try:
        # Use configured profile AI model (use more powerful model for reasoning)
        profile_model = config.get('profile', 'ai_model', default='gemini-2.5-flash')

        response = client.models.generate_content(
            model=profile_model,
            contents=prompt,
            config=GenerateContentConfig(
                temperature=0.3,  # Lower temperature for consistent reasoning
                response_mime_type="application/json"
            )
        )

        # Parse response
        from src.ai_pipeline import extract_json_from_response
        response_text = extract_json_from_response(response.text)
        analysis_result = json.loads(response_text)

        # Validate required keys
        if "update_required" not in analysis_result:
            raise ValueError("Missing 'update_required' key in analysis result")
        if "reasoning" not in analysis_result:
            raise ValueError("Missing 'reasoning' key in analysis result")

        # If update required, validate updated_profile_text
        if analysis_result["update_required"]:
            if "updated_profile_text" not in analysis_result:
                raise ValueError("update_required is true but missing 'updated_profile_text'")

            updated_profile = analysis_result["updated_profile_text"]
            required_profile_keys = ["core_tastes", "recent_trends", "listening_patterns", "evolution_notes"]
            for key in required_profile_keys:
                if key not in updated_profile:
                    raise ValueError(f"Missing required key in updated_profile_text: {key}")

        logger.debug(f"Differential analysis complete: update_required={analysis_result['update_required']}")
        logger.debug(f"Reasoning: {analysis_result['reasoning'][:150]}...")

        return analysis_result

    except Exception as e:
        logger.error(f"Failed to perform differential analysis: {e}")
        raise


def check_and_update_profile(
    user_id: str = "default",
    database_path: str = "data/songs.db",
    force_update: bool = False
) -> Dict[str, Any]:
    """Orchestrate the profile update check and conditional update process.

    This is the main entry point for the profile update system. It:
    1. Loads the current user profile
    2. Fetches recent songs
    3. Generates recency summary (if sufficient songs)
    4. Performs differential analysis
    5. Updates profile conditionally based on AI decision

    Args:
        user_id: User identifier (default: "default")
        database_path: Path to SQLite database
        force_update: If True, skip time-based checks and force analysis

    Returns:
        Dictionary with operation status:
        {
            "status": "updated" | "no_update_needed" | "insufficient_data" | "error",
            "message": "Human-readable status message",
            "update_performed": bool,
            "reasoning": "AI reasoning" (if analysis was performed),
            "songs_analyzed": int,
            "error": str (if status is "error")
        }
    """
    # Initialize configuration and logger
    config = Config()
    logger = setup_logger(__name__, config.log_level)

    logger.info(f"Starting profile update check for user '{user_id}'")

    try:
        # Initialize Gemini AI client
        client = genai.Client(api_key=config.gemini_api_key)

        # Initialize conversation memory
        conversation_memory = ConversationMemory(
            database_path=database_path,
            log_level=config.log_level
        )

        # Load current profile
        current_profile = conversation_memory.get_user_profile(user_id=user_id)
        logger.debug(f"Loaded current profile (last_updated: {current_profile.get('_metadata', {}).get('last_updated')})")

        # Get configuration values
        recency_window_days = config.get('profile', 'recency_window_days', default=180)
        min_songs_threshold = config.get('profile', 'min_songs_threshold', default=20)
        update_frequency_days = config.get('profile', 'update_frequency_days', default=30)

        # Check if update is needed based on last_updated timestamp
        if not force_update:
            last_updated = current_profile.get('_metadata', {}).get('last_updated')
            if last_updated:
                # Parse timestamp and check if within update frequency window
                from datetime import datetime, timedelta
                last_updated_dt = datetime.fromisoformat(last_updated)
                days_since_update = (datetime.now() - last_updated_dt).days

                if days_since_update < update_frequency_days:
                    logger.info(f"Profile was updated {days_since_update} days ago, skipping (threshold: {update_frequency_days} days)")
                    return {
                        "status": "no_update_needed",
                        "message": f"Profile was updated recently ({days_since_update} days ago)",
                        "update_performed": False,
                        "songs_analyzed": 0
                    }

        # Fetch recent songs
        recent_songs = conversation_memory.get_recent_songs(
            timeframe_days=recency_window_days,
            limit=100,
            user_id=user_id
        )

        logger.debug(f"Retrieved {len(recent_songs)} songs from last {recency_window_days} days")

        # Check if sufficient data for analysis
        if len(recent_songs) < min_songs_threshold:
            logger.info(f"Insufficient recent songs ({len(recent_songs)} < {min_songs_threshold}), skipping update")
            return {
                "status": "insufficient_data",
                "message": f"Not enough recent songs to analyze ({len(recent_songs)} < {min_songs_threshold})",
                "update_performed": False,
                "songs_analyzed": len(recent_songs)
            }

        # Generate recency summary
        logger.info("Generating recency summary...")
        recency_summary = generate_recency_summary(
            recent_songs=recent_songs,
            client=client,
            config=config,
            logger=logger
        )

        # Perform differential analysis
        logger.info("Performing differential analysis...")
        analysis_result = perform_differential_analysis(
            current_profile=current_profile,
            recency_summary=recency_summary,
            client=client,
            config=config,
            logger=logger
        )

        # Check if update is required
        if analysis_result["update_required"]:
            logger.info("AI determined update is required, updating profile...")

            # Update profile
            updated_profile = analysis_result["updated_profile_text"]
            conversation_memory.create_or_update_user_profile(
                user_id=user_id,
                profile_text=updated_profile
            )

            return {
                "status": "updated",
                "message": "Profile updated successfully based on recent activity",
                "update_performed": True,
                "reasoning": analysis_result["reasoning"],
                "songs_analyzed": len(recent_songs)
            }
        else:
            logger.info("AI determined no update needed")
            return {
                "status": "no_update_needed",
                "message": "Recent activity does not warrant profile update",
                "update_performed": False,
                "reasoning": analysis_result["reasoning"],
                "songs_analyzed": len(recent_songs)
            }

    except Exception as e:
        logger.error(f"Error during profile update check: {e}", exc_info=True)
        return {
            "status": "error",
            "message": "Profile update check failed",
            "update_performed": False,
            "error": str(e),
            "songs_analyzed": 0
        }
