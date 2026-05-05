"""
Automated Test for Initial Profile Generation

This script runs an automated test with pre-defined user responses
to verify the full conversational flow works correctly.

Usage:
    python test_profile_automated.py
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
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%H:%M:%S'
)

def test_automated_profile_generation():
    """Test the profile generation with pre-defined responses."""
    print("\n" + "="*70)
    print("AUTOMATED PROFILE GENERATION TEST")
    print("="*70 + "\n")

    # Pre-defined conversation
    user_responses = [
        "I've been really into indie rock lately, especially Arctic Monkeys and The Strokes.",
        "I love the energy and guitar riffs. The vocals are really unique too. I mostly listen when working out or driving.",
        "I also enjoy some electronic music like Tycho and Bonobo when I'm studying or need to focus.",
        "My taste has evolved from mainstream pop to more indie and alternative stuff over the past few years. I like discovering new artists.",
    ]

    # Start conversation
    print("Starting conversation...\n")
    result = process_initial_profile_generation(
        user_message=None,
        session_id=None,
        spotify_top_items=None
    )

    session_id = result['session_id']
    print(f"Session ID: {session_id[:12]}...")
    print(f"\n[Turn {result['turn_count']}]")
    print(f"AI: {result['response_text']}\n")
    print("-" * 70 + "\n")

    # Conversation loop
    for i, user_response in enumerate(user_responses, 1):
        print(f"[Turn {i + 1}]")
        print(f"User: {user_response}\n")

        # Process response
        result = process_initial_profile_generation(
            user_message=user_response,
            session_id=session_id,
            spotify_top_items=None
        )

        # Check if profile was created
        if result.get('profile_created'):
            print("\n" + "="*70)
            print("PROFILE CREATED SUCCESSFULLY!")
            print("="*70 + "\n")

            profile_data = result['profile_data']

            print("PROFILE CONTENT:\n")
            print("CORE TASTES:")
            print(profile_data.get('core_tastes', ''))
            print("\n" + "-"*70 + "\n")

            print("RECENT TRENDS:")
            print(profile_data.get('recent_trends', ''))
            print("\n" + "-"*70 + "\n")

            print("LISTENING PATTERNS:")
            print(profile_data.get('listening_patterns', ''))

            if profile_data.get('evolution_notes'):
                print("\n" + "-"*70 + "\n")
                print("EVOLUTION NOTES:")
                print(profile_data['evolution_notes'])

            print("\n" + "="*70)
            print("Profile saved to database")
            print("="*70 + "\n")

            # Verify profile was saved
            config = Config()
            memory = ConversationMemory(
                database_path=config.database_path,
                log_level=config.log_level
            )
            saved_profile = memory.get_user_profile(user_id="default")

            print("Verification:")
            if saved_profile.get('core_tastes'):
                print(f"  [OK] Profile retrieved from database successfully")
                print(f"  [OK] Last updated: {saved_profile.get('_metadata', {}).get('last_updated')}")
                print(f"  [OK] Core tastes length: {len(saved_profile['core_tastes'])} characters")
                print(f"  [OK] Recent trends length: {len(saved_profile['recent_trends'])} characters")
                print(f"  [OK] Listening patterns length: {len(saved_profile['listening_patterns'])} characters")
            else:
                print("  [ERROR] Profile not found in database")
                return False

            print("\n" + "="*70)
            print("ALL TESTS PASSED!")
            print("="*70 + "\n")
            return True

        else:
            # Conversation continues
            print(f"AI: {result['response_text']}\n")
            print("-" * 70 + "\n")

    # If we got here, profile wasn't created after all responses
    print("\n" + "="*70)
    print("WARNING: Profile not created after all responses")
    print("="*70 + "\n")
    print("This may indicate the AI needs more turns to gather information.")
    print("Try adding more detailed responses or extending the conversation.\n")
    return False


if __name__ == "__main__":
    try:
        success = test_automated_profile_generation()
        sys.exit(0 if success else 1)
    except Exception as e:
        print(f"\n\n[ERROR]: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
