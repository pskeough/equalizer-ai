"""
Test Script for Initial Profile Generation

This script tests the conversational profile generation flow without needing
the full Flask app running. It simulates the API calls directly.

Usage:
    python test_profile_generation.py
"""

import sys
import os

# Add src to path
sys.path.insert(0, './src')

from ai_pipeline import process_initial_profile_generation
from conversation_memory import ConversationMemory
from utils import Config
import logging

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
    datefmt='%H:%M:%S'
)

def test_profile_generation():
    """Test the initial profile generation conversational flow."""
    print("\n" + "="*70)
    print("INITIAL PROFILE GENERATION TEST")
    print("="*70 + "\n")

    print("This test simulates a conversational profile generation session.")
    print("The AI will ask you questions about your music preferences.")
    print("Answer naturally, and the AI will autonomously decide when to create your profile.\n")

    # Start the conversation (without Spotify data for simplicity)
    print("Starting conversation...")
    result = process_initial_profile_generation(
        user_message=None,
        session_id=None,
        spotify_top_items=None
    )

    session_id = result['session_id']
    print(f"\n[Session ID: {session_id[:8]}...]")
    print(f"[Turn {result['turn_count']}]")
    print(f"\nAI: {result['response_text']}\n")

    # Conversation loop
    max_turns = 10  # Safety limit
    turn = 1

    while turn < max_turns:
        # Get user input
        user_input = input("You: ").strip()

        if not user_input:
            print("(Empty input, please try again)")
            continue

        if user_input.lower() in ['quit', 'exit', 'q']:
            print("\nEnding conversation.")
            break

        # Process user response
        result = process_initial_profile_generation(
            user_message=user_input,
            session_id=session_id,
            spotify_top_items=None
        )

        print(f"\n[Turn {result['turn_count']}]")

        # Check if profile was created
        if result.get('profile_created'):
            print("\n" + "="*70)
            print("PROFILE CREATED SUCCESSFULLY!")
            print("="*70 + "\n")

            profile_data = result['profile_data']

            print("CORE TASTES:")
            print(profile_data.get('core_tastes', ''))
            print("\nRECENT TRENDS:")
            print(profile_data.get('recent_trends', ''))
            print("\nLISTENING PATTERNS:")
            print(profile_data.get('listening_patterns', ''))

            if profile_data.get('evolution_notes'):
                print("\nEVOLUTION NOTES:")
                print(profile_data['evolution_notes'])

            print("\n" + "="*70)
            print("Profile saved to database!")
            print("="*70 + "\n")

            # Verify profile was saved
            config = Config()
            memory = ConversationMemory(
                database_path=config.database_path,
                log_level=config.log_level
            )
            saved_profile = memory.get_user_profile(user_id="default")

            print("\nVerifying profile in database...")
            if saved_profile.get('core_tastes'):
                print("✓ Profile successfully retrieved from database")
                print(f"✓ Last updated: {saved_profile.get('_metadata', {}).get('last_updated')}")
            else:
                print("✗ Profile not found in database (unexpected error)")

            break
        else:
            # Conversation continues
            print(f"\nAI: {result['response_text']}\n")
            turn += 1

    if turn >= max_turns:
        print(f"\n[Reached maximum turn limit of {max_turns}]")
        print("Profile generation incomplete. You can restart the conversation.")

    print("\nTest complete!\n")


if __name__ == "__main__":
    try:
        test_profile_generation()
    except KeyboardInterrupt:
        print("\n\nTest interrupted by user.")
    except Exception as e:
        print(f"\n\nERROR: {e}")
        import traceback
        traceback.print_exc()
