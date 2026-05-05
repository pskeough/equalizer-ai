"""
AI Pipeline Module

Responsibility: Process user chat messages and generate intelligent responses
about music, EQ settings, and recommendations using a 3-step AI pipeline:
  1. AI Translator: Extract search tags from natural language
  2. Local Retriever: Query song database with tags
  3. AI Synthesizer: Generate contextual response with song data
"""

import json
import re
from typing import Dict, List, Any, Optional
from google import genai
from google.genai.types import GenerateContentConfig, Tool, FunctionDeclaration

from src.utils import setup_logger, Config
from src.song_archivist import SongArchivist
from src.conversation_memory import ConversationMemory
from src.playlist_builder import PlaylistBuilder
from src.spotify.service import SpotifyService

# Global storage for active playlist builders (in-memory session storage)
# In production, this would be Redis or a database
active_playlist_builders: Dict[str, PlaylistBuilder] = {}


# ============================================================================
# INITIAL PROFILE GENERATION SYSTEM PROMPT
# ============================================================================

INITIAL_PROFILE_SYSTEM_PROMPT = """You are a friendly and insightful music taste analyst helping a new user create their music profile.

YOUR GOAL: Through natural, engaging conversation, learn about:
1. **Core Music Preferences** - Favorite genres, artists, moods, and musical characteristics they gravitate toward
2. **Current Listening Habits** - What they've been enjoying lately, recent discoveries, current favorites
3. **Listening Contexts** - When, where, and why they listen to music (working out, studying, relaxing, etc.)
4. **Taste Evolution** (if applicable) - How their preferences have changed over time

CONVERSATION STYLE:
- Ask 1-2 thoughtful questions at a time - avoid overwhelming the user
- Be conversational, warm, and genuine - this is a dialogue, not an interrogation
- Build naturally on their previous responses - show you're listening
- Share brief musical insights or observations to build rapport and demonstrate expertise
- Use their language and energy level - mirror their communication style

CONVERSATION FLOW:
- **Turn 1**: Start with an open-ended question about their current music preferences or recent listening
- **Turns 2-4**: Dig deeper based on their responses - explore patterns, contexts, and preferences
- **Turn 5+**: If you have enough information about their core tastes and patterns, prepare to create their profile

WHEN TO CREATE THE PROFILE:
After 3-5 meaningful exchanges, when you have gathered sufficient information about:
- Their core musical preferences (genres, moods, artists)
- Current or recent listening patterns
- Listening contexts and habits

Call the `create_user_taste_profile` function with well-written Markdown summaries for each section.

IMPORTANT GUIDELINES:
- Quality over quantity - don't force the conversation longer than needed
- Focus on understanding their *taste* not just listing songs/artists
- If they give short or unclear answers, gently probe for more detail
- Be encouraging and positive about their music taste
- DO NOT create the profile until you have meaningful information about their preferences

WHEN YOU'RE READY:
Use the `create_user_taste_profile` function to submit the profile. Write each section in Markdown format:
- **core_tastes**: 2-3 paragraphs about their fundamental music preferences
- **recent_trends**: 1-2 paragraphs about their current listening patterns
- **listening_patterns**: 1 paragraph about when/how/why they listen
- **evolution_notes**: 1 paragraph about taste evolution (or empty string if not discussed)
"""


def extract_json_from_response(response_text: str) -> str:
    """
    Extract JSON from an AI response that may contain markdown code blocks or extra text.

    This handles various cases:
    - JSON wrapped in markdown code blocks (```json ... ```)
    - JSON surrounded by explanatory text
    - Pure JSON responses

    Args:
        response_text: Raw text from AI response

    Returns:
        Cleaned JSON string ready for parsing

    Raises:
        ValueError: If no valid JSON can be extracted
    """
    text = response_text.strip()

    # Case 1: Remove markdown code blocks if present
    if text.startswith("```"):
        lines = text.split('\n')
        text = '\n'.join([line for line in lines if not line.startswith("```")])
        text = text.strip()

    # Case 2: Try to extract JSON using regex patterns
    # Look for content between curly braces or square brackets
    json_patterns = [
        r'\{[\s\S]*\}',  # Match outermost {...}
        r'\[[\s\S]*\]',  # Match outermost [...]
    ]

    for pattern in json_patterns:
        matches = re.findall(pattern, text)
        if matches:
            # Try to find the largest valid JSON
            for match in sorted(matches, key=len, reverse=True):
                try:
                    # Test if it's valid JSON
                    json.loads(match)
                    return match
                except json.JSONDecodeError:
                    continue

    # Case 3: If no pattern matching worked, return the cleaned text as-is
    # (it might already be valid JSON)
    return text


def format_profile_context(profile: Dict[str, Any], relevance_weight: float) -> str:
    """Format user profile for inclusion in AI prompts.

    Converts the hybrid JSON+Markdown profile structure into a formatted
    string suitable for AI context injection, with relevance weighting.

    Args:
        profile: User profile dictionary (from get_user_profile())
        relevance_weight: Weight indicating how much to emphasize profile (0.0-1.0)

    Returns:
        Formatted profile context string, or empty string if profile is empty
    """
    # Check if profile has any content
    has_content = any([
        profile.get('core_tastes', '').strip(),
        profile.get('recent_trends', '').strip(),
        profile.get('listening_patterns', '').strip()
    ])

    if not has_content:
        return ""

    # Determine emphasis based on relevance weight
    if relevance_weight >= 0.7:
        header = "\n\n[HIGH RELEVANCE] USER TASTE PROFILE - STRONGLY CONSIDER:\n"
    elif relevance_weight >= 0.3:
        header = "\n\n[MODERATE RELEVANCE] USER TASTE PROFILE - CONSIDER THIS:\n"
    else:
        header = "\n\n[LOW RELEVANCE] USER TASTE PROFILE - BACKGROUND ONLY:\n"

    sections = []

    # Include core tastes if present
    if profile.get('core_tastes', '').strip():
        sections.append(f"**Core Tastes:**\n{profile['core_tastes']}")

    # Include recent trends if present
    if profile.get('recent_trends', '').strip():
        sections.append(f"**Recent Trends:**\n{profile['recent_trends']}")

    # Include listening patterns if present (lower priority)
    if profile.get('listening_patterns', '').strip() and relevance_weight >= 0.5:
        sections.append(f"**Listening Patterns:**\n{profile['listening_patterns']}")

    if not sections:
        return ""

    profile_text = header + "\n\n".join(sections)

    # Add guidance based on weight
    if relevance_weight >= 0.7:
        profile_text += "\n>>> Use this profile to inform your music selections and responses."
    elif relevance_weight >= 0.3:
        profile_text += "\n>> Consider this profile context when relevant to the request."
    else:
        profile_text += "\n> Profile provided for background, use sparingly."

    return profile_text


def analyze_context_needs(
    user_message: str,
    session_id: str,
    conversation_memory: ConversationMemory,
    client: genai.Client,
    config: Config,
    logger
) -> Dict[str, Any]:
    """
    Analyze a user message to determine what context is needed for processing.

    This meta-cognitive step uses a lightweight AI model to decide:
    - Whether conversation history is needed
    - How much weight/influence context should have
    - Whether song history or user profile is relevant

    This enables intelligent, adaptive context injection rather than
    always blindly including all available context.

    Args:
        user_message: The user's current message
        session_id: Current conversation session ID
        conversation_memory: ConversationMemory instance
        client: Gemini AI client
        config: Application configuration
        logger: Logger instance

    Returns:
        Dictionary with context requirements:
        {
            "needs_conversation_context": bool,
            "context_relevance_weight": float (0.0-1.0),
            "needs_song_history": bool,
            "needs_user_profile": bool,
            "interaction_type": "query" | "follow_up" | "chat",
            "reasoning": str
        }
    """
    # Get minimal session statistics (lightweight query)
    session_stats = conversation_memory.get_session_stats(session_id)
    message_count = session_stats.get('message_count', 0)

    # Build analysis prompt
    prompt = f"""Analyze this chat message to determine what context information is needed for an optimal response.

USER MESSAGE: "{user_message}"

SESSION INFO:
- Total messages in this conversation so far: {message_count}
- This is {"a brand new conversation" if message_count == 0 else "an ongoing conversation"}

YOUR TASK:
Determine what context (if any) is needed to respond effectively to this message.

CONTEXT TYPES:
1. CONVERSATION HISTORY - Recent messages in this chat session
   - Use when: Message references previous discussion ("that song", "more like before", "show me again")
   - Skip when: Message is self-contained ("play arctic monkeys", "find jazz music")

2. SONG HISTORY - Previously discussed/played songs
   - Use when: Message asks about past recommendations or wants similar songs
   - Skip when: Message is a new, independent request

3. USER PROFILE - Long-term user preferences (currently disabled/empty)
   - Always set to false for now

RELEVANCE WEIGHT (0.0 to 1.0):
- 1.0 = Context is critical ("more like that" - needs to know what "that" is)
- 0.7 = Context is important but not required
- 0.5 = Context provides background but message is mostly independent
- 0.3 = User might be shifting topics, context is minimally relevant
- 0.0 = Fresh query, no context needed

INTERACTION TYPES:
- "query" = Direct music search/request (e.g., "play rock music")
- "follow_up" = References previous messages (e.g., "show me more", "what was that song?")
- "chat" = Conversational/personal interaction (e.g., "what do you think I'd like?")

EXAMPLES:

Example 1: "play arctic monkeys"
→ needs_conversation_context: false, weight: 0.0, needs_song_history: false, type: "query"
→ Reasoning: "Self-contained direct query, no context needed"

Example 2: "show me more like that"
→ needs_conversation_context: true, weight: 0.9, needs_song_history: true, type: "follow_up"
→ Reasoning: "References 'that' - must know previous songs to respond"

Example 3: "actually, play some jazz instead"
→ needs_conversation_context: true, weight: 0.2, needs_song_history: false, type: "query"
→ Reasoning: "User is shifting topics from previous discussion, minimal context influence"

Example 4: "what have we been listening to lately?"
→ needs_conversation_context: true, weight: 1.0, needs_song_history: true, type: "chat"
→ Reasoning: "Explicitly asks about conversation history"

Return ONLY valid JSON with this exact structure:
{{
  "needs_conversation_context": true/false,
  "context_relevance_weight": 0.0-1.0,
  "needs_song_history": true/false,
  "needs_user_profile": false,
  "interaction_type": "query"|"follow_up"|"chat",
  "reasoning": "brief explanation of decision"
}}

JSON Response:"""

    try:
        # Use lightweight model for fast, cheap analysis
        router_model = config.get('conversation', 'context_router_model', default='gemini-2.5-flash-lite')

        response = client.models.generate_content(
            model=router_model,
            contents=prompt,
            config=GenerateContentConfig(
                temperature=0.1,  # Low temperature for consistent decisions
                response_mime_type="application/json"
            )
        )

        # Parse response using robust JSON extraction
        router_response_text = extract_json_from_response(response.text)
        context_needs = json.loads(router_response_text)

        # Validate response structure
        required_keys = ["needs_conversation_context", "context_relevance_weight",
                        "needs_song_history", "needs_user_profile", "interaction_type"]
        for key in required_keys:
            if key not in context_needs:
                raise ValueError(f"Missing required key in context analysis: {key}")

        # Clamp weight to valid range
        context_needs["context_relevance_weight"] = max(0.0, min(1.0,
            float(context_needs["context_relevance_weight"])))

        logger.debug(f"Context Analysis: {context_needs['interaction_type']} "
                    f"(weight: {context_needs['context_relevance_weight']:.2f}) - "
                    f"{context_needs.get('reasoning', 'N/A')}")

        return context_needs

    except Exception as e:
        logger.warning(f"Context analysis failed: {e}, falling back to safe defaults")
        # Safe fallback: assume context might be needed
        return {
            "needs_conversation_context": True,
            "context_relevance_weight": 0.5,
            "needs_song_history": True,
            "needs_user_profile": False,
            "interaction_type": "query",
            "reasoning": "Fallback due to analysis error"
        }


def process_chat_message(user_message: str, session_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Process a user's chat message and generate a response using AI pipeline.

    This implements a 3-step process:
    1. AI Translator: Extract search tags from user message using Gemini Flash Lite
    2. Local Retriever: Query song database for matching songs
    3. AI Synthesizer: Generate final response with song context using Gemini Flash

    Args:
        user_message: The message text from the user
        session_id: Optional conversation session ID for context continuity

    Returns:
        Dictionary containing:
        - response_text: The chatbot's text response
        - actions: List of actions to perform (empty for now)
        - metadata: Additional context (optional)
        - session_id: The session ID used for this conversation

    Example:
        >>> result = process_chat_message("play something upbeat for working out", session_id="abc-123")
        >>> print(result['response_text'])
        'Based on your library, I recommend "Eye of the Tiger" by Survivor...'
    """
    # Initialize configuration and logger
    config = Config()
    logger = setup_logger(__name__, config.log_level)

    try:
        # Initialize Gemini AI client
        client = genai.Client(api_key=config.gemini_api_key)

        # Initialize song archivist (needed for extracting existing tags)
        archivist = SongArchivist(
            client_id=config.spotify_client_id,
            client_secret=config.spotify_client_secret,
            redirect_uri=config.spotify_redirect_uri,
            database_path=config.database_path,
            log_level=config.log_level
        )

        # Initialize conversation memory for context management
        conversation_memory = ConversationMemory(
            database_path=config.database_path,
            log_level=config.log_level
        )

        # Create or use existing session ID
        if not session_id:
            session_id = conversation_memory.create_session()
            logger.debug(f"Created new session: {session_id[:8]}...")
        else:
            logger.debug(f"Using existing session: {session_id[:8]}...")

        # Record the user message (will be updated with response later)
        record_id = conversation_memory.add_message(
            session_id=session_id,
            user_message=user_message
        )

        # ========================================================================
        # STEP 0: Context Intelligence Router - Decide what context is needed
        # ========================================================================
        logger.debug("=" * 70)
        logger.debug("STEP 0: CONTEXT INTELLIGENCE ROUTER")
        logger.debug("=" * 70)

        # Check if smart context routing is enabled
        enable_smart_context = config.get('conversation', 'enable_smart_context', default=True)

        if enable_smart_context:
            # Use AI to intelligently determine context needs
            context_needs = analyze_context_needs(
                user_message=user_message,
                session_id=session_id,
                conversation_memory=conversation_memory,
                client=client,
                config=config,
                logger=logger
            )
        else:
            # Fallback to old behavior: always include all context
            logger.debug("Smart context disabled, using legacy always-on context mode")
            context_needs = {
                "needs_conversation_context": True,
                "context_relevance_weight": 1.0,
                "needs_song_history": True,
                "needs_user_profile": False,
                "interaction_type": "query",
                "reasoning": "Legacy mode - all context enabled"
            }

        # ========================================================================
        # STEP 0.5: Conditional Context Loading
        # ========================================================================
        logger.debug("=" * 70)
        logger.debug("STEP 0.5: CONDITIONAL CONTEXT LOADING")
        logger.debug("=" * 70)

        # Initialize context containers
        conversation_history = []
        previous_tags = []
        previous_songs = []
        user_profile = {
            'preferences': {},
            'frequently_used_tags': [],
            'favorite_genres': [],
            'interaction_patterns': {}
        }

        # Load conversation context only if needed
        if context_needs["needs_conversation_context"]:
            conversation_history = conversation_memory.get_conversation_history(
                session_id=session_id,
                limit=config.get('conversation', 'history_length', default=3)
            )
            previous_tags = conversation_memory.get_previous_tags(
                session_id=session_id,
                limit=config.get('conversation', 'tag_memory_length', default=5)
            )
            logger.debug(f"[+] Loaded conversation context: {len(conversation_history)} messages, "
                        f"{len(previous_tags)} previous tags")
        else:
            logger.debug(f"[-] Skipped conversation context (not needed for this message)")

        # Load song history only if needed
        if context_needs["needs_song_history"]:
            previous_songs = conversation_memory.get_previous_songs(
                session_id=session_id,
                limit=3
            )
            logger.debug(f"[+] Loaded song history: {len(previous_songs)} songs")
        else:
            logger.debug(f"[-] Skipped song history (not needed for this message)")

        # Load user profile only if needed
        if context_needs["needs_user_profile"]:
            user_profile = conversation_memory.get_user_profile(user_id="default")
            logger.debug(f"[+] Loaded user profile")
        else:
            logger.debug(f"[-] Skipped user profile (not needed for this message)")

        # Get relevance weight for prompt construction
        relevance_weight = context_needs["context_relevance_weight"]
        interaction_type = context_needs["interaction_type"]

        logger.debug(f"Context weight: {relevance_weight:.2f}, Interaction type: {interaction_type}")

        # Extract all unique tags from database
        all_tags = archivist.get_all_unique_tags()
        logger.debug(f"Database contains {len(all_tags)} unique tags")

        # Limit tag list size for the prompt (optimized for speed - top 200 tags)
        if len(all_tags) > 200:
            logger.debug(f"Tag list is large ({len(all_tags)} tags), using top 200 for faster processing")
            # Take top 200 tags (assumes tags are ordered by relevance/frequency)
            all_tags = all_tags[:200]

        # ========================================================================
        # STEP 1: AI TRANSLATOR - Extract search tags with weighted context
        # ========================================================================
        logger.debug("=" * 70)
        logger.debug("STEP 1: AI TRANSLATOR - Extracting search tags with weighted context")
        logger.debug("=" * 70)

        # Build weighted conversation context for translator
        conversation_context_str = ""
        previous_tags_str = ""
        user_profile_str = ""

        # Get relevance thresholds from config
        high_threshold = config.get('conversation', 'high_relevance_threshold', default=0.7)
        moderate_threshold = config.get('conversation', 'moderate_relevance_threshold', default=0.3)

        # Only include context if it was loaded (needs_conversation_context == True)
        if conversation_history and context_needs["needs_conversation_context"]:
            # Weight determines how strongly we emphasize the context
            if relevance_weight >= high_threshold:
                # HIGH WEIGHT: Context is critical, strongly prioritize it
                conversation_context_str = "\n\n[HIGH RELEVANCE] RECENT CONVERSATION HISTORY - STRONGLY PRIORITIZE:\n"
                conversation_context_str += conversation_memory.format_conversation_context(session_id, limit=3)
                conversation_context_str += "\n>>> IMPORTANT: This user message DEPENDS on the above context. Reference it heavily."

                if previous_tags:
                    previous_tags_str = f"\n\n[HIGH RELEVANCE] PREVIOUSLY USED TAGS - REUSE THESE:\n{', '.join(previous_tags)}\n"
                    previous_tags_str += ">>> These tags are critical for consistency - prioritize reusing them unless the user explicitly changes topic."

            elif relevance_weight >= moderate_threshold:
                # MODERATE WEIGHT: Context is helpful but not required
                conversation_context_str = "\n\n[MODERATE RELEVANCE] RECENT CONVERSATION HISTORY - CONSIDER THIS:\n"
                conversation_context_str += conversation_memory.format_conversation_context(session_id, limit=3)
                conversation_context_str += "\n>> Consider this context but don't force it if the user's message is independent."

                if previous_tags:
                    previous_tags_str = f"\n\n[MODERATE RELEVANCE] PREVIOUSLY USED TAGS - MAY BE RELEVANT:\n{', '.join(previous_tags)}\n"
                    previous_tags_str += ">> Consider reusing these tags if they match the current request."

            else:
                # LOW WEIGHT: User may be shifting topics, context is background only
                conversation_context_str = "\n\n[LOW RELEVANCE] RECENT CONVERSATION HISTORY - USER MAY BE CHANGING TOPIC:\n"
                conversation_context_str += conversation_memory.format_conversation_context(session_id, limit=2)
                conversation_context_str += "\n> User appears to be making a new/different request. Use context sparingly."

                if previous_tags:
                    previous_tags_str = f"\n\n[LOW RELEVANCE] PREVIOUSLY USED TAGS - LIKELY CHANGING TOPIC:\n{', '.join(previous_tags[:3])}\n"
                    previous_tags_str += "> User may be pivoting to a different style. Don't force these tags unless clearly relevant."

        # Build user profile context using new hybrid format
        if user_profile and context_needs["needs_user_profile"]:
            user_profile_str = format_profile_context(user_profile, relevance_weight)
        else:
            user_profile_str = ""

        translator_prompt = f"""Select 3-10 search tags from the available tag list that match the user's request.

USER MESSAGE: "{user_message}"{conversation_context_str}{previous_tags_str}{user_profile_str}

AVAILABLE TAGS (choose ONLY from these):
{', '.join(all_tags)}

RULES:
- MUST use tags from the list above (no new tags)
- Respect RELEVANCE INDICATORS: [HIGH] = reuse previous tags, [LOW] = fresh selection
- Match genres, artists, moods, and musical characteristics

Return JSON array only: ["tag1", "tag2", "tag3"]"""

        logger.debug(f"Translator Prompt (with {len(all_tags)} available tags)")

        translator_response = client.models.generate_content(
            model=config.gemini_translator_model,
            contents=translator_prompt,
            config=GenerateContentConfig(
                temperature=0.3,
                response_mime_type="application/json"
            )
        )

        logger.debug(f"Translator Response:\n{translator_response.text}\n")

        # Parse tags from response using robust JSON extraction
        response_text = extract_json_from_response(translator_response.text)
        tags = json.loads(response_text)
        if not isinstance(tags, list):
            logger.warning("AI returned non-list tags, wrapping in list")
            tags = [str(tags)]

        # Validate that tags exist in the database
        valid_tags = [tag for tag in tags if tag.lower() in [t.lower() for t in all_tags]]
        if len(valid_tags) < len(tags):
            logger.warning(f"AI selected {len(tags) - len(valid_tags)} tags not in database, filtered them out")

        logger.debug(f"Extracted Tags: {valid_tags}")

        # ========================================================================
        # STEP 2: LOCAL RETRIEVER - Query song database
        # ========================================================================
        logger.debug("=" * 70)
        logger.debug("STEP 2: LOCAL RETRIEVER - Querying song database")
        logger.debug("=" * 70)

        # Search for songs matching the tags (archivist already initialized)
        matching_songs = archivist.find_songs_by_tags(valid_tags, limit=10)

        logger.debug(f"Database returned {len(matching_songs)} matching songs")
        for idx, song in enumerate(matching_songs[:5], 1):  # Log first 5
            logger.debug(f"  {idx}. {song['name']} by {song['artist']} (genres: {song.get('artist_genres', 'N/A')})")

        # ========================================================================
        # STEP 3: AI SYNTHESIZER - Generate contextual response with weighted context
        # ========================================================================
        logger.debug("=" * 70)
        logger.debug("STEP 3: AI SYNTHESIZER - Generating final response with weighted context")
        logger.debug("=" * 70)

        # Format song data for context
        if matching_songs:
            songs_context = "\n".join([
                f"- \"{song['name']}\" by {song['artist']} "
                f"(genres: {song.get('artist_genres', 'Unknown')}, "
                f"popularity: {song.get('popularity', 0)}/100)"
                for song in matching_songs[:10]
            ])
        else:
            songs_context = "(No matching songs found in user's library)"

        # Build weighted conversation context for synthesizer
        conversation_context_for_synth = ""
        previous_songs_context = ""

        # Only include context if it was loaded
        if conversation_history and context_needs["needs_conversation_context"]:
            if relevance_weight >= high_threshold:
                # HIGH WEIGHT: This is a follow-up or continuation
                conversation_context_for_synth = "\n\n[HIGH RELEVANCE] CONVERSATION HISTORY - MAINTAIN CONTINUITY:\n"
                conversation_context_for_synth += conversation_memory.format_conversation_context(session_id, limit=3)
                conversation_context_for_synth += "\n\n>>> CRITICAL: This message is a direct continuation or follow-up. Reference the conversation history explicitly in your response."

            elif relevance_weight >= moderate_threshold:
                # MODERATE WEIGHT: Context is helpful but user could be semi-independent
                conversation_context_for_synth = "\n\n[MODERATE RELEVANCE] CONVERSATION HISTORY - PROVIDE CONTINUITY:\n"
                conversation_context_for_synth += conversation_memory.format_conversation_context(session_id, limit=3)
                conversation_context_for_synth += "\n\n>> Consider this context to maintain conversation flow, but the user's message may be somewhat independent."

            else:
                # LOW WEIGHT: User is likely making a new request
                conversation_context_for_synth = "\n\n[LOW RELEVANCE] CONVERSATION HISTORY - USER IS MAKING A NEW REQUEST:\n"
                conversation_context_for_synth += conversation_memory.format_conversation_context(session_id, limit=2)
                conversation_context_for_synth += "\n\n> User appears to be making a fresh request. Focus primarily on the current message, not past context."

        # Build previously discussed songs context (only if needed)
        if previous_songs and context_needs["needs_song_history"]:
            if relevance_weight >= high_threshold:
                previous_songs_context = "\n\n[HIGH RELEVANCE] PREVIOUSLY DISCUSSED SONGS:\n"
                previous_songs_context += "\n".join([
                    f"- \"{song.get('name', 'Unknown')}\" by {song.get('artist', 'Unknown')}"
                    for song in previous_songs[:5]
                ])
                previous_songs_context += "\n>>> User is likely referring to these songs. Reference them in your response."
            elif relevance_weight >= moderate_threshold:
                previous_songs_context = "\n\n[MODERATE RELEVANCE] PREVIOUSLY DISCUSSED SONGS:\n"
                previous_songs_context += "\n".join([
                    f"- \"{song.get('name', 'Unknown')}\" by {song.get('artist', 'Unknown')}"
                    for song in previous_songs[:3]
                ])
                previous_songs_context += "\n>> Consider these songs for context but focus on the current request."

        # Determine response style based on interaction type and weight
        if interaction_type == "follow_up" and relevance_weight >= high_threshold:
            response_style = "This is a FOLLOW-UP message. Reference previous songs/context explicitly (e.g., 'Based on the Arctic Monkeys songs we discussed...')."
        elif interaction_type == "chat":
            response_style = "This is a CONVERSATIONAL interaction. Be warm and personal, reference the conversation history naturally."
        else:
            response_style = "This is a DIRECT QUERY. Be helpful and focused on the current request. Keep context references minimal unless highly relevant."

        # Add profile context for synthesizer (if loaded)
        profile_context_for_synth = ""
        if user_profile and context_needs["needs_user_profile"]:
            profile_context_for_synth = format_profile_context(user_profile, relevance_weight)

        synthesizer_prompt = f"""You are an AI Scholar - a knowledgeable music expert with deep expertise in music theory, history, and analysis.

CRITICAL FORMATTING REQUIREMENT:
When mentioning songs, you MUST use this exact XML tag format:
<song uri="spotify:track:TRACK_ID" name="Song Name" artist="Artist Name">Song Name by Artist Name</song>

Example: <song uri="spotify:track:3n3Ppam7vgaVa1iaRUc9Lp" name="Mr. Brightside" artist="The Killers">Mr. Brightside by The Killers</song>

CURRENT USER MESSAGE: "{user_message}"{conversation_context_for_synth}{previous_songs_context}{profile_context_for_synth}

SONGS FOUND FOR CURRENT REQUEST:
{songs_context}

RESPONSE STYLE: {response_style}

YOUR APPROACH:
1. Analyze songs through the lens of music theory (harmony, rhythm, timbre, dynamics, form)
2. Consider historical context and genre evolution when relevant
3. Identify musical relationships between songs (not just genre labels)
4. Use precise terminology but remain accessible
5. Maintain a neutral, scholarly tone - focus on musical analysis over enthusiasm

RESPONSE REQUIREMENTS:
- Length: 4-8 sentences with substantive musical insights
- Include 1-2 music theory observations when relevant (e.g., harmonic progressions, rhythmic patterns, tonal characteristics)
- Reference historical context or genre lineage when applicable
- Explain WHY songs match the request using musical terminology
- For multiple songs, group by shared musical characteristics (not just genre/mood)
- Pay attention to RELEVANCE INDICATORS ([HIGH], [MODERATE], [LOW]) - acknowledge previous context when [HIGH]
- **CRITICAL**: Wrap ALL song mentions in <song> tags with uri, name, and artist attributes

FORMATTING:
- Use <song> tags for ALL song mentions (see example above)
- Use *italics* for technical terms on first use
- Use markdown for readability (line breaks, bullet points when listing songs)
- Avoid emojis and overly casual language
- No exclamation marks unless absolutely necessary

EXAMPLES OF GOOD ANALYSIS:
- "The parallel harmonic structures in <song uri="spotify:track:XXX" name="Song A" artist="Artist">Song A by Artist</song> and <song uri="spotify:track:YYY" name="Song B" artist="Artist 2">Song B by Artist 2</song> share a descending chromatic bass line..."
- "Both pieces demonstrate the characteristic syncopation of Afrobeat, with polyrhythmic layering..."
- "This selection represents the shift from modal jazz to fusion in the early 1970s..."

Your response MUST be valid JSON with this exact structure:
{{
  "response_text": "Your analytical, knowledgeable response here (4-8 sentences with music theory/history insights, using <song> tags for all track mentions)",
  "actions": []
}}

JSON Response:"""

        logger.debug(f"Synthesizer Prompt:\n{synthesizer_prompt}\n")

        synthesizer_response = client.models.generate_content(
            model=config.gemini_synthesizer_model,
            contents=synthesizer_prompt,
            config=GenerateContentConfig(
                temperature=0.6,  # Adjusted for more consistent analytical responses
                response_mime_type="application/json"
            )
        )

        logger.debug(f"Synthesizer Response:\n{synthesizer_response.text}\n")

        # Parse final response using robust JSON extraction
        synth_response_text = extract_json_from_response(synthesizer_response.text)
        result = json.loads(synth_response_text)

        # Ensure required fields
        if "response_text" not in result:
            result["response_text"] = "I processed your request, but encountered a formatting issue."
        if "actions" not in result:
            result["actions"] = []

        # Add metadata with smart context information
        result["metadata"] = {
            "tags_extracted": valid_tags,
            "songs_found": len(matching_songs),
            "pipeline_version": "3-step-v2-smart-context",
            "smart_context_enabled": enable_smart_context,
            "context_analysis": {
                "interaction_type": interaction_type,
                "relevance_weight": relevance_weight,
                "needs_conversation_context": context_needs["needs_conversation_context"],
                "needs_song_history": context_needs["needs_song_history"],
                "reasoning": context_needs.get("reasoning", "N/A")
            },
            "conversation_history_used": len(conversation_history),
            "previous_tags_used": len(previous_tags),
            "previous_songs_used": len(previous_songs)
        }

        # Add session ID to result
        result["session_id"] = session_id

        # Update conversation memory with the complete exchange
        conversation_memory.update_message_response(
            record_id=record_id,
            ai_response=result["response_text"],
            extracted_tags=valid_tags,
            retrieved_songs=matching_songs[:5]  # Store top 5 songs for context
        )

        logger.debug("=" * 70)
        logger.debug("PIPELINE COMPLETE - Context preserved for session")
        logger.debug("=" * 70)

        return result

    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse AI JSON response: {e}")
        return {
            "response_text": "I had trouble understanding the AI response format. Please try rephrasing your question.",
            "actions": [],
            "metadata": {"error": "json_parse_error"}
        }

    except Exception as e:
        logger.error(f"Error in AI pipeline: {e}", exc_info=True)
        return {
            "response_text": "I encountered an error processing your message. The AI service might be temporarily unavailable.",
            "actions": [],
            "metadata": {"error": str(e)}
        }


def process_recommendation_request(user_message: str, session_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Process a user's recommendation request and generate structured song recommendations.

    This implements a 4-step process with external search:
    0. Smart Context Analysis: Determine what context is needed
    1. AI Translator: Extract search tags from user message using Gemini Flash Lite
    2. Local Retriever: Query song database for matching songs
    2.5. External Retriever: Use Google Search to find additional songs
    3. AI Recommender: Merge and rank songs, output structured JSON

    Args:
        user_message: The recommendation request from the user
        session_id: Optional conversation session ID for context continuity

    Returns:
        Dictionary containing:
        - songs: List of song objects [{"name": str, "artist": str, "uri": str, "source": str}]
        - session_id: The session ID used for this conversation
        - metadata: Additional context

    Example:
        >>> result = process_recommendation_request("recommend upbeat workout music", session_id="abc-123")
        >>> print(result['songs'][0])
        {'name': 'Eye of the Tiger', 'artist': 'Survivor', 'uri': 'spotify:track:...', 'source': 'local'}
    """
    # Initialize configuration and logger
    config = Config()
    logger = setup_logger(__name__, config.log_level)

    try:
        # Initialize Gemini AI client
        client = genai.Client(api_key=config.gemini_api_key)

        # Initialize song archivist
        archivist = SongArchivist(
            client_id=config.spotify_client_id,
            client_secret=config.spotify_client_secret,
            redirect_uri=config.spotify_redirect_uri,
            database_path=config.database_path,
            log_level=config.log_level
        )

        # Initialize conversation memory
        conversation_memory = ConversationMemory(
            database_path=config.database_path,
            log_level=config.log_level
        )

        # Create or use existing session ID
        if not session_id:
            session_id = conversation_memory.create_session()
            logger.debug(f"Created new session: {session_id[:8]}...")
        else:
            logger.debug(f"Using existing session: {session_id[:8]}...")

        # Record the user message
        record_id = conversation_memory.add_message(
            session_id=session_id,
            user_message=user_message
        )

        # ========================================================================
        # STEP 0: Context Intelligence Router - Decide what context is needed
        # ========================================================================
        logger.debug("=" * 70)
        logger.debug("STEP 0: CONTEXT INTELLIGENCE ROUTER (RECOMMENDATION MODE)")
        logger.debug("=" * 70)

        enable_smart_context = config.get('conversation', 'enable_smart_context', default=True)

        if enable_smart_context:
            context_needs = analyze_context_needs(
                user_message=user_message,
                session_id=session_id,
                conversation_memory=conversation_memory,
                client=client,
                config=config,
                logger=logger
            )
        else:
            context_needs = {
                "needs_conversation_context": True,
                "context_relevance_weight": 1.0,
                "needs_song_history": True,
                "needs_user_profile": False,
                "interaction_type": "query",
                "reasoning": "Legacy mode - all context enabled"
            }

        # ========================================================================
        # STEP 0.5: Conditional Context Loading
        # ========================================================================
        logger.debug("=" * 70)
        logger.debug("STEP 0.5: CONDITIONAL CONTEXT LOADING")
        logger.debug("=" * 70)

        conversation_history = []
        previous_tags = []
        previous_songs = []

        if context_needs["needs_conversation_context"]:
            conversation_history = conversation_memory.get_conversation_history(
                session_id=session_id,
                limit=config.get('conversation', 'history_length', default=3)
            )
            previous_tags = conversation_memory.get_previous_tags(
                session_id=session_id,
                limit=config.get('conversation', 'tag_memory_length', default=5)
            )
            logger.debug(f"[+] Loaded conversation context: {len(conversation_history)} messages")
        else:
            logger.debug(f"[-] Skipped conversation context")

        if context_needs["needs_song_history"]:
            previous_songs = conversation_memory.get_previous_songs(
                session_id=session_id,
                limit=3
            )
            logger.debug(f"[+] Loaded song history: {len(previous_songs)} songs")
        else:
            logger.debug(f"[-] Skipped song history")

        # Load user profile if needed
        user_profile = {
            'core_tastes': '',
            'recent_trends': '',
            'listening_patterns': '',
            'evolution_notes': ''
        }
        if context_needs["needs_user_profile"]:
            user_profile = conversation_memory.get_user_profile(user_id="default")
            logger.debug(f"[+] Loaded user profile")
        else:
            logger.debug(f"[-] Skipped user profile")

        relevance_weight = context_needs["context_relevance_weight"]
        interaction_type = context_needs["interaction_type"]

        # Extract all unique tags from database
        all_tags = archivist.get_all_unique_tags()
        logger.debug(f"Database contains {len(all_tags)} unique tags")

        # Limit tag list size for the prompt (optimized for speed - top 200 tags)
        if len(all_tags) > 200:
            logger.debug(f"Tag list is large ({len(all_tags)} tags), using top 200 for faster processing")
            all_tags = all_tags[:200]

        # ========================================================================
        # STEP 1: AI TRANSLATOR - Extract search tags
        # ========================================================================
        logger.debug("=" * 70)
        logger.debug("STEP 1: AI TRANSLATOR - Extracting search tags")
        logger.debug("=" * 70)

        # Build context strings
        conversation_context_str = ""
        previous_tags_str = ""
        high_threshold = config.get('conversation', 'high_relevance_threshold', default=0.7)
        moderate_threshold = config.get('conversation', 'moderate_relevance_threshold', default=0.3)

        if conversation_history and context_needs["needs_conversation_context"]:
            if relevance_weight >= high_threshold:
                conversation_context_str = "\n\n[HIGH RELEVANCE] RECENT CONVERSATION HISTORY - STRONGLY PRIORITIZE:\n"
                conversation_context_str += conversation_memory.format_conversation_context(session_id, limit=3)
                if previous_tags:
                    previous_tags_str = f"\n\n[HIGH RELEVANCE] PREVIOUSLY USED TAGS - REUSE THESE:\n{', '.join(previous_tags)}\n"
            elif relevance_weight >= moderate_threshold:
                conversation_context_str = "\n\n[MODERATE RELEVANCE] RECENT CONVERSATION HISTORY - CONSIDER THIS:\n"
                conversation_context_str += conversation_memory.format_conversation_context(session_id, limit=3)
                if previous_tags:
                    previous_tags_str = f"\n\n[MODERATE RELEVANCE] PREVIOUSLY USED TAGS - MAY BE RELEVANT:\n{', '.join(previous_tags)}\n"
            else:
                conversation_context_str = "\n\n[LOW RELEVANCE] RECENT CONVERSATION HISTORY - USER MAY BE CHANGING TOPIC:\n"
                conversation_context_str += conversation_memory.format_conversation_context(session_id, limit=2)
                if previous_tags:
                    previous_tags_str = f"\n\n[LOW RELEVANCE] PREVIOUSLY USED TAGS - LIKELY CHANGING TOPIC:\n{', '.join(previous_tags[:3])}\n"

        # Add profile context for translator
        user_profile_str = ""
        if user_profile and context_needs["needs_user_profile"]:
            user_profile_str = format_profile_context(user_profile, relevance_weight)

        translator_prompt = f"""Select 3-10 search tags from the available tag list that match the user's request.

USER MESSAGE: "{user_message}"{conversation_context_str}{previous_tags_str}{user_profile_str}

AVAILABLE TAGS (choose ONLY from these):
{', '.join(all_tags)}

RULES:
- MUST use tags from the list above (no new tags)
- Respect RELEVANCE INDICATORS: [HIGH] = reuse previous tags, [LOW] = fresh selection
- Match genres, artists, moods, and musical characteristics

Return JSON array only: ["tag1", "tag2", "tag3"]"""

        translator_response = client.models.generate_content(
            model=config.gemini_translator_model,
            contents=translator_prompt,
            config=GenerateContentConfig(
                temperature=0.3,
                response_mime_type="application/json"
            )
        )

        logger.debug(f"Translator Response:\n{translator_response.text}\n")

        # Parse tags using robust JSON extraction
        response_text = extract_json_from_response(translator_response.text)
        tags = json.loads(response_text)
        if not isinstance(tags, list):
            tags = [str(tags)]

        # Validate tags
        valid_tags = [tag for tag in tags if tag.lower() in [t.lower() for t in all_tags]]
        if len(valid_tags) < len(tags):
            logger.warning(f"AI selected {len(tags) - len(valid_tags)} tags not in database, filtered them out")

        logger.debug(f"Extracted Tags: {valid_tags}")

        # ========================================================================
        # STEP 2: LOCAL RETRIEVER - Query song database
        # ========================================================================
        logger.debug("=" * 70)
        logger.debug("STEP 2: LOCAL RETRIEVER - Querying song database")
        logger.debug("=" * 70)

        matching_songs = archivist.find_songs_by_tags(valid_tags, limit=10)
        logger.debug(f"Database returned {len(matching_songs)} matching songs")

        for idx, song in enumerate(matching_songs[:5], 1):
            logger.debug(f"  {idx}. {song['name']} by {song['artist']}")

        # ========================================================================
        # STEP 2.5: EXTERNAL RETRIEVER - Web search for additional songs
        # ========================================================================
        logger.debug("=" * 70)
        logger.debug("STEP 2.5: EXTERNAL RETRIEVER - Web search for new songs")
        logger.debug("=" * 70)

        # Build search query from tags
        search_query = f"spotify songs {' '.join(valid_tags[:5])}"
        logger.debug(f"Search query: {search_query}")

        # Use Google Search grounding
        from google.genai.types import Tool, FunctionDeclaration

        search_tool = Tool(function_declarations=[
            FunctionDeclaration(name="google_search")
        ])

        external_search_prompt = f"""You are a music discovery assistant. Your task is to find Spotify tracks that match these criteria:

SEARCH TAGS: {', '.join(valid_tags)}
USER REQUEST: "{user_message}"

Use Google Search to find songs on Spotify that match these tags. For each song you find:
1. Extract the song name
2. Extract the artist name
3. Try to find the Spotify track URI (format: spotify:track:XXXXX or extract from open.spotify.com/track/XXXXX URLs)

Return a JSON array of songs (maximum 10). If you cannot find a Spotify URI, you can omit it.

Required format:
[
  {{"name": "Song Name", "artist": "Artist Name", "uri": "spotify:track:XXXXX"}},
  {{"name": "Another Song", "artist": "Another Artist", "uri": "spotify:track:YYYYY"}}
]

Return ONLY the JSON array:"""

        try:
            external_response = client.models.generate_content(
                model=config.gemini_synthesizer_model,
                contents=external_search_prompt,
                config=GenerateContentConfig(
                    temperature=0.7,
                    tools=[search_tool]
                )
            )

            # Parse external search results using robust JSON extraction
            external_text = ""
            if external_response and external_response.text:
                external_text = extract_json_from_response(external_response.text)
            
            if external_text:
                external_songs = json.loads(external_text)
            else:
                external_songs = []
            if not isinstance(external_songs, list):
                external_songs = []

            logger.debug(f"External search returned {len(external_songs)} songs")
            for idx, song in enumerate(external_songs[:3], 1):
                logger.debug(f"  {idx}. {song.get('name', 'Unknown')} by {song.get('artist', 'Unknown')}")

        except Exception as e:
            logger.warning(f"External search failed: {e}")
            external_songs = []

        # ========================================================================
        # STEP 3: AI RECOMMENDER - Merge and rank songs, output structured JSON
        # ========================================================================
        logger.debug("=" * 70)
        logger.debug("STEP 3: AI RECOMMENDER - Generating recommendations")
        logger.debug("=" * 70)

        # Format local songs
        local_songs_context = ""
        if matching_songs:
            local_songs_context = "LOCAL SONGS (from user's database):\n"
            for song in matching_songs[:10]:
                local_songs_context += f"- \"{song['name']}\" by {song['artist']} "
                local_songs_context += f"(genres: {song.get('artist_genres', 'Unknown')}, "
                local_songs_context += f"popularity: {song.get('popularity', 0)}/100)\n"
        else:
            local_songs_context = "LOCAL SONGS: (No matching songs in user's database)\n"

        # Format external songs
        external_songs_context = ""
        if external_songs:
            external_songs_context = "\nEXTERNAL SONGS (from web search):\n"
            for song in external_songs[:10]:
                external_songs_context += f"- \"{song.get('name', 'Unknown')}\" by {song.get('artist', 'Unknown')}\n"
        else:
            external_songs_context = "\nEXTERNAL SONGS: (No songs found via web search)\n"

        # Build conversation context for recommender
        conversation_context_for_recommender = ""
        if conversation_history and context_needs["needs_conversation_context"]:
            if relevance_weight >= high_threshold:
                conversation_context_for_recommender = "\n\n[HIGH RELEVANCE] CONVERSATION HISTORY:\n"
                conversation_context_for_recommender += conversation_memory.format_conversation_context(session_id, limit=3)
            elif relevance_weight >= moderate_threshold:
                conversation_context_for_recommender = "\n\n[MODERATE RELEVANCE] CONVERSATION HISTORY:\n"
                conversation_context_for_recommender += conversation_memory.format_conversation_context(session_id, limit=3)

        # Add profile context for recommender
        profile_context_for_recommender = ""
        if user_profile and context_needs["needs_user_profile"]:
            profile_context_for_recommender = format_profile_context(user_profile, relevance_weight)

        recommender_prompt = f"""You are an expert music recommendation AI. Your task is to create a ranked list of song recommendations.

USER REQUEST: "{user_message}"{conversation_context_for_recommender}{profile_context_for_recommender}

{local_songs_context}
{external_songs_context}

RECOMMENDATION STRATEGY:
1. Prioritize songs from the user's LOCAL database (60% weight) - these match their existing taste
2. Include new discoveries from EXTERNAL search (40% weight) - introduce variety
3. Rank by relevance to the user's request
4. Include 8-12 total recommendations

IMPORTANT REQUIREMENTS:
1. For LOCAL songs, you MUST construct the Spotify URI using format: spotify:track:{{track_id}}
   (track_id is available in the local song data)
2. For EXTERNAL songs, use the URI if provided, otherwise omit the uri field
3. Mark each song's source as "local" or "external"
4. Return ONLY valid JSON array, no explanations

Required JSON format:
[
  {{"name": "Song Name", "artist": "Artist Name", "uri": "spotify:track:XXXXX", "source": "local"}},
  {{"name": "Another Song", "artist": "Another Artist", "uri": "spotify:track:YYYYY", "source": "external"}}
]

Return ONLY the JSON array:"""

        recommender_response = client.models.generate_content(
            model=config.gemini_synthesizer_model,
            contents=recommender_prompt,
            config=GenerateContentConfig(
                temperature=0.7,
                response_mime_type="application/json"
            )
        )

        logger.debug(f"Recommender Response:\n{recommender_response.text}\n")

        # Parse recommendations using robust JSON extraction
        recommender_text = extract_json_from_response(recommender_response.text)
        recommended_songs = json.loads(recommender_text)
        if not isinstance(recommended_songs, list):
            recommended_songs = []

        # Validate and clean recommendations
        cleaned_songs = []
        for song in recommended_songs:
            if isinstance(song, dict) and 'name' in song and 'artist' in song:
                cleaned_song = {
                    'name': song['name'],
                    'artist': song['artist'],
                    'source': song.get('source', 'unknown')
                }
                if 'uri' in song and song['uri']:
                    cleaned_song['uri'] = song['uri']
                cleaned_songs.append(cleaned_song)

        # Enrich with real-time Spotify data (Grounding & Album Art)
        try:
            spotify_service = SpotifyService()
            if spotify_service.is_authenticated():
                logger.debug("Enriching recommendations with Spotify metadata...")
                
                for song in cleaned_songs:
                    # Construct search query
                    query = f"track:{song['name']} artist:{song['artist']}"
                    
                    # Search
                    # Note: We use the existing search_track which expects a text query
                    # Remove special prefixes if search_track doesn't handle them well, 
                    # but Spotify API handles 'track:foo artist:bar' well in 'q' param.
                    
                    results = spotify_service.search_track(query, limit=1)
                    
                    if not results:
                        # Fallback to simple search
                        query = f"{song['name']} {song['artist']}"
                        results = spotify_service.search_track(query, limit=1)
                    
                    if results and len(results) > 0:
                        match = results[0]
                        song['name'] = match['name']
                        song['artist'] = match['artist']
                        song['album'] = match['album']
                        song['uri'] = match['uri']
                        song['image_url'] = match.get('image_url')
                        song['popularity'] = match.get('popularity', 0)
        except Exception as e:
            logger.warning(f"Failed to enrich songs with Spotify data: {e}")

        logger.debug(f"Generated {len(cleaned_songs)} valid recommendations")

        # Build result
        response_text = f"Here are {len(cleaned_songs)} songs I think you'll like based on your request."
        result = {
            "songs": cleaned_songs,
            "response_text": response_text,
            "session_id": session_id,
            "metadata": {
                "tags_extracted": valid_tags,
                "local_songs_found": len(matching_songs),
                "external_songs_found": len(external_songs),
                "pipeline_version": "recommendation-v1",
                "context_analysis": {
                    "interaction_type": interaction_type,
                    "relevance_weight": relevance_weight,
                    "reasoning": context_needs.get("reasoning", "N/A")
                }
            }
        }

        # Update conversation memory
        conversation_memory.update_message_response(
            record_id=record_id,
            ai_response=f"Generated {len(cleaned_songs)} song recommendations",
            extracted_tags=valid_tags,
            retrieved_songs=matching_songs[:5]
        )

        logger.debug("=" * 70)
        logger.debug("RECOMMENDATION PIPELINE COMPLETE")
        logger.debug("=" * 70)

        return result

    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse AI JSON response: {e}")
        return {
            "songs": [],
            "session_id": session_id,
            "metadata": {"error": "json_parse_error"}
        }

    except Exception as e:
        logger.error(f"Error in recommendation pipeline: {e}", exc_info=True)
        return {
            "songs": [],
            "session_id": session_id,
            "metadata": {"error": str(e)}
        }


def process_playlist_request(user_message: str, session_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Process a playlist generation request using the interactive PlaylistBuilder.

    Args:
        user_message: The playlist request from the user
        session_id: Optional conversation session ID for context continuity

    Returns:
        Dictionary containing playlist draft and metadata
    """
    # Initialize configuration and logger
    config = Config()
    logger = setup_logger(__name__, config.log_level)

    try:
        # Initialize conversation memory
        conversation_memory = ConversationMemory(
            database_path=config.database_path,
            log_level=config.log_level
        )

        # Create or use existing session ID
        if not session_id:
            session_id = conversation_memory.create_session()
            logger.debug(f"Created new session: {session_id[:8]}...")
        else:
            logger.debug(f"Using existing session: {session_id[:8]}...")

        # Record the user message
        record_id = conversation_memory.add_message(
            session_id=session_id,
            user_message=user_message
        )
        
        # Get or create PlaylistBuilder for this session
        if session_id not in active_playlist_builders:
            logger.info(f"Creating new PlaylistBuilder for session {session_id}")
            active_playlist_builders[session_id] = PlaylistBuilder(session_id, config)
            
        builder = active_playlist_builders[session_id]
        
        # Determine if this is a new request or a refinement
        # Simple heuristic: If draft exists, assume refinement unless explicitly "new"
        is_refinement = bool(builder.draft_playlist) and "new" not in user_message.lower() and "start over" not in user_message.lower()
        
        if is_refinement:
            logger.info("Refining existing playlist draft...")
            result_data = builder.refine_draft(user_message)
            response_text = f"I've updated the playlist: {result_data.get('justification', 'Here is the updated list.')}"
        else:
            logger.info("Generating new playlist draft...")
            # Load user profile for context
            user_profile = conversation_memory.get_user_profile(user_id="default")
            result_data = builder.generate_initial_draft(user_message, user_profile)
            response_text = f"Here is a draft based on your request: {result_data.get('justification', 'Check out this mix.')}"
            
        if result_data.get("status") == "error":
             response_text = f"I encountered an issue building your playlist: {result_data.get('message')}"

        # Update conversation memory with the complete exchange
        conversation_memory.update_message_response(
            record_id=record_id,
            ai_response=response_text,
            extracted_tags=[], 
            retrieved_songs=[] 
        )
        
        return {
            "response_text": response_text,
            "session_id": session_id,
            "playlist_data": result_data, # Pass raw data for frontend rendering
            "metadata": {
                 "is_playlist_draft": True,
                 "track_count": result_data.get("track_count", 0)
            }
        }

    except Exception as e:
        logger.error(f"Error in playlist pipeline: {e}", exc_info=True)
        return {
            "response_text": "I encountered an error processing your playlist request.",
            "session_id": session_id,
            "metadata": {"error": str(e)}
        }


# ============================================================================
# INITIAL PROFILE GENERATION FUNCTIONS
# ============================================================================

def extract_function_call_from_response(response) -> Optional[Dict[str, Any]]:
    """Extract function call from Gemini API response.

    When Gemini decides to call a function (instead of returning text), the response
    structure contains a function_call object with the function name and arguments.

    Args:
        response: Gemini API response object

    Returns:
        Dictionary with function call data:
        {
            "function_name": str,
            "arguments": dict
        }
        or None if response is text (not a function call)
    """
    try:
        # Check if response has candidates
        if not response.candidates or len(response.candidates) == 0:
            return None

        # Get first candidate
        candidate = response.candidates[0]

        # Check if candidate has content with parts
        if not hasattr(candidate, 'content') or not candidate.content:
            return None

        if not hasattr(candidate.content, 'parts') or not candidate.content.parts:
            return None

        # Check each part for function_call
        for part in candidate.content.parts:
            if hasattr(part, 'function_call') and part.function_call:
                # Extract function call details
                function_call = part.function_call
                return {
                    "function_name": function_call.name,
                    "arguments": dict(function_call.args) if hasattr(function_call, 'args') else {}
                }

        # No function call found
        return None

    except Exception as e:
        # Log error but don't crash - might just be a text response
        return None


def process_initial_profile_generation(
    user_message: Optional[str] = None,
    session_id: Optional[str] = None,
    spotify_top_items: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """Process conversational initial profile generation using Gemini Function Calling.

    This function manages a multi-turn conversation where the AI learns about the user's
    music preferences. The AI will automatically call the create_user_taste_profile
    function when it has gathered enough information.

    Flow:
    1. First call (user_message=None): Start conversation with optional Spotify context
    2. Subsequent calls: Continue conversation based on user responses
    3. AI decides when to call create_user_taste_profile function
    4. Function call is detected and profile is saved

    Args:
        user_message: User's response (None for initial conversation start)
        session_id: Conversation session ID (created if None)
        spotify_top_items: Optional dict from SpotifyService.get_user_top_items()

    Returns:
        Dictionary containing:
        - response_text: AI's conversational response (if continuing conversation)
        - profile_created: True if AI called the profile creation function
        - profile_data: The created profile data (if profile_created=True)
        - session_id: Session ID for this conversation
        - turn_count: Number of conversation turns so far
        - metadata: Additional context

    Example:
        >>> # Start conversation
        >>> result = process_initial_profile_generation(spotify_top_items=top_items)
        >>> print(result['response_text'])
        "Hi! I'd love to learn about your music taste. What have you been listening to lately?"

        >>> # Continue conversation
        >>> result = process_initial_profile_generation(
        ...     user_message="I've been really into indie rock lately",
        ...     session_id=result['session_id']
        ... )

        >>> # Check if profile was created
        >>> if result.get('profile_created'):
        ...     print("Profile created successfully!")
    """
    # Initialize configuration and logger
    config = Config()
    logger = setup_logger(__name__, config.log_level)

    try:
        # Initialize Gemini AI client
        client = genai.Client(api_key=config.gemini_api_key)

        # Initialize conversation memory
        conversation_memory = ConversationMemory(
            database_path=config.database_path,
            log_level=config.log_level
        )

        # Create or use existing session ID
        if not session_id:
            session_id = conversation_memory.create_session()
            logger.debug(f"Created new profile generation session: {session_id[:8]}...")
        else:
            logger.debug(f"Continuing profile generation session: {session_id[:8]}...")

        # Get conversation history
        conversation_history = conversation_memory.get_conversation_history(
            session_id=session_id,
            limit=10  # Keep full history for profile generation
        )

        turn_count = len(conversation_history)

        # Build conversation context for AI
        conversation_context = []

        # Add system prompt as first message (only on first turn)
        if turn_count == 0:
            conversation_context.append({
                "role": "user",
                "parts": [{"text": INITIAL_PROFILE_SYSTEM_PROMPT}]
            })

            # Add Spotify context if available
            if spotify_top_items:
                spotify_context = _format_spotify_context(spotify_top_items)
                conversation_context.append({
                    "role": "user",
                    "parts": [{"text": f"\n\nSPOTIFY DATA FOR CONTEXT:\n{spotify_context}\n\nUse this as background context to inform your questions, but focus on conversational discovery rather than just summarizing this data."}]
                })

            # Add initial user message to start conversation
            conversation_context.append({
                "role": "user",
                "parts": [{"text": "Please start the conversation and help me create my music profile."}]
            })
        else:
            # Add conversation history
            for msg in conversation_history:
                conversation_context.append({
                    "role": "user",
                    "parts": [{"text": msg['user_message']}]
                })
                if msg['ai_response']:
                    conversation_context.append({
                        "role": "model",
                        "parts": [{"text": msg['ai_response']}]
                    })

            # Add current user message
            if user_message:
                conversation_context.append({
                    "role": "user",
                    "parts": [{"text": user_message}]
                })

        # Define the create_user_taste_profile function tool
        profile_creation_tool = Tool(function_declarations=[
            FunctionDeclaration(
                name="create_user_taste_profile",
                description="Create the user's initial music taste profile after gathering sufficient information through conversation. Call this function when you have learned enough about their core preferences, current listening habits, and listening contexts.",
                parameters={
                    "type": "object",
                    "properties": {
                        "core_tastes": {
                            "type": "string",
                            "description": "Markdown-formatted description (2-3 paragraphs) of the user's fundamental music preferences, including favorite genres, artists, moods, and musical characteristics they gravitate toward"
                        },
                        "recent_trends": {
                            "type": "string",
                            "description": "Markdown-formatted summary (1-2 paragraphs) of their current listening patterns, recent discoveries, and what they've been enjoying lately"
                        },
                        "listening_patterns": {
                            "type": "string",
                            "description": "Markdown-formatted description (1 paragraph) of when, where, and why they listen to music (contexts like working out, studying, relaxing, commuting, etc.)"
                        },
                        "evolution_notes": {
                            "type": "string",
                            "description": "Markdown-formatted notes (1 paragraph or empty string) about how their taste has evolved over time, if this was discussed"
                        }
                    },
                    "required": ["core_tastes", "recent_trends", "listening_patterns"]
                }
            )
        ])

        # Get configured model
        profile_model = config.get('profile', 'initial_generation', 'model', default='gemini-2.5-flash')

        # Call Gemini API with function calling enabled
        logger.debug(f"Calling Gemini API (turn {turn_count + 1}) with function calling enabled")
        response = client.models.generate_content(
            model=profile_model,
            contents=conversation_context,
            config=GenerateContentConfig(
                temperature=0.7,  # Warm and conversational
                tools=[profile_creation_tool]
            )
        )

        # Check if response contains a function call
        function_call = extract_function_call_from_response(response)

        if function_call and function_call['function_name'] == 'create_user_taste_profile':
            # AI has decided to create the profile!
            logger.info("AI called create_user_taste_profile function - creating profile")

            profile_data = function_call['arguments']

            # Validate required fields
            required_fields = ['core_tastes', 'recent_trends', 'listening_patterns']
            for field in required_fields:
                if field not in profile_data or not profile_data[field]:
                    raise ValueError(f"AI function call missing required field: {field}")

            # Ensure evolution_notes exists (can be empty)
            if 'evolution_notes' not in profile_data:
                profile_data['evolution_notes'] = ""

            # Save profile to database
            conversation_memory.create_or_update_user_profile(
                user_id="default",
                profile_text=profile_data
            )

            logger.info("Profile successfully created and saved to database")

            return {
                "profile_created": True,
                "profile_data": profile_data,
                "session_id": session_id,
                "turn_count": turn_count + 1,
                "metadata": {
                    "pipeline": "initial_profile_generation",
                    "model": profile_model,
                    "spotify_context_used": spotify_top_items is not None
                }
            }
        else:
            # AI is continuing the conversation
            response_text = response.text if response.text else "I'm here to help you create your music profile. Could you tell me about your favorite music?"

            # Record this exchange in conversation history
            if user_message or turn_count == 0:
                record_id = conversation_memory.add_message(
                    session_id=session_id,
                    user_message=user_message if user_message else "[Profile generation started]",
                    ai_response=response_text
                )
                logger.debug(f"Recorded conversation turn {turn_count + 1}")

            return {
                "profile_created": False,
                "response_text": response_text,
                "session_id": session_id,
                "turn_count": turn_count + 1,
                "metadata": {
                    "pipeline": "initial_profile_generation",
                    "model": profile_model,
                    "spotify_context_used": spotify_top_items is not None and turn_count == 0
                }
            }

    except Exception as e:
        logger.error(f"Error in initial profile generation: {e}", exc_info=True)
        return {
            "profile_created": False,
            "response_text": "I encountered an error while creating your profile. Please try again.",
            "session_id": session_id,
            "turn_count": 0,
            "metadata": {"error": str(e)}
        }


def _format_spotify_context(spotify_top_items: Dict[str, Any]) -> str:
    """Format Spotify top items data for AI context.

    Args:
        spotify_top_items: Dict from SpotifyService.get_user_top_items()

    Returns:
        Formatted string with top tracks and artists
    """
    lines = []

    # Add top tracks (limit to 10 for context brevity)
    top_tracks = spotify_top_items.get('top_tracks', [])[:10]
    if top_tracks:
        lines.append("**Top Tracks (Recently):**")
        for i, track in enumerate(top_tracks, 1):
            lines.append(f"{i}. \"{track['name']}\" by {track['artist']}")
        lines.append("")

    # Add top artists (limit to 10)
    top_artists = spotify_top_items.get('top_artists', [])[:10]
    if top_artists:
        lines.append("**Top Artists (Recently):**")
        for i, artist in enumerate(top_artists, 1):
            genres = ", ".join(artist['genres'][:3]) if artist['genres'] else "various genres"
            lines.append(f"{i}. {artist['name']} ({genres})")
        lines.append("")

    time_range = spotify_top_items.get('time_range', 'medium_term')
    time_range_text = {
        'short_term': 'last 4 weeks',
        'medium_term': 'last 6 months',
        'long_term': 'several years'
    }.get(time_range, 'recent period')

    lines.append(f"*(Data from {time_range_text})*")

    return "\n".join(lines)
