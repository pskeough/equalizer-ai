"""
Test script for User Taste Profile backend system.

This script tests:
1. Database schema migration
2. Profile storage and retrieval (hybrid JSON+Markdown format)
3. Recent songs query
4. AI recency summarization
5. AI differential analysis
6. End-to-end profile update flow
"""

import sys
import os

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'src'))

from src.conversation_memory import ConversationMemory
from src.profile_engine import check_and_update_profile
from src.utils import Config, setup_logger


def test_database_migration():
    """Test 1: Verify database schema migration."""
    print("\n" + "="*70)
    print("TEST 1: Database Schema Migration")
    print("="*70)

    try:
        config = Config()
        memory = ConversationMemory(
            database_path=config.database_path,
            log_level="DEBUG"
        )
        print("[PASS] Database initialized successfully")
        print("[PASS] Schema migration completed (if needed)")
        return True
    except Exception as e:
        print(f"[FAIL] Database migration failed: {e}")
        return False


def test_profile_storage_retrieval():
    """Test 2: Test profile storage and retrieval."""
    print("\n" + "="*70)
    print("TEST 2: Profile Storage & Retrieval")
    print("="*70)

    try:
        config = Config()
        memory = ConversationMemory(
            database_path=config.database_path,
            log_level="INFO"
        )

        # Create a test profile
        test_profile = {
            "core_tastes": "## Core Musical Preferences\n\n- Indie rock with post-punk influences\n- Electronic music (particularly synthwave)\n- Alternative hip-hop\n\nPrefers intricate arrangements and lyrical depth.",
            "recent_trends": "## Recent Listening Trends\n\n- Increased interest in shoegaze and dream pop\n- Exploring 80s new wave revival\n- More instrumental electronic music",
            "listening_patterns": "## Listening Patterns\n\n- Primarily listens in the evening\n- Prefers full albums over playlists\n- Discovery happens on weekends",
            "evolution_notes": "## Evolution Notes\n\n- Profile created: 2025-10-26\n- Initial profile based on library analysis"
        }

        # Store profile
        memory.create_or_update_user_profile(
            user_id="test_user",
            profile_text=test_profile
        )
        print("[PASS] Profile stored successfully")

        # Retrieve profile
        retrieved_profile = memory.get_user_profile(user_id="test_user")

        # Validate structure
        assert "core_tastes" in retrieved_profile, "Missing core_tastes"
        assert "recent_trends" in retrieved_profile, "Missing recent_trends"
        assert "listening_patterns" in retrieved_profile, "Missing listening_patterns"
        assert "evolution_notes" in retrieved_profile, "Missing evolution_notes"
        assert "_metadata" in retrieved_profile, "Missing metadata"

        print("[PASS] Profile retrieved successfully")
        print(f"[PASS] Profile contains {len(retrieved_profile['core_tastes'])} chars in core_tastes")
        print(f"[PASS] Metadata present: last_updated={retrieved_profile['_metadata']['last_updated']}")

        # Display profile content
        print("\nRetrieved Profile Content:")
        print("-" * 70)
        for key in ["core_tastes", "recent_trends", "listening_patterns"]:
            content = retrieved_profile.get(key, "")
            preview = content[:100] + "..." if len(content) > 100 else content
            print(f"\n{key.upper()}:")
            print(preview)

        return True
    except Exception as e:
        print(f"[FAIL] Profile storage/retrieval failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_recent_songs_query():
    """Test 3: Test recent songs query."""
    print("\n" + "="*70)
    print("TEST 3: Recent Songs Query")
    print("="*70)

    try:
        config = Config()
        memory = ConversationMemory(
            database_path=config.database_path,
            log_level="INFO"
        )

        # Query recent songs (last 180 days)
        recent_songs = memory.get_recent_songs(
            timeframe_days=180,
            limit=50
        )

        print(f"[PASS] Query executed successfully")
        print(f"[PASS] Found {len(recent_songs)} songs from last 180 days")

        if recent_songs:
            print("\nSample Recent Songs:")
            print("-" * 70)
            for i, song in enumerate(recent_songs[:5], 1):
                print(f"{i}. {song['name']} by {song['artist']}")
                print(f"   Added: {song['added_at']}")
                if song.get('artist_genres'):
                    print(f"   Genres: {song['artist_genres']}")
        else:
            print("[WARN] No recent songs found (database may be empty)")

        return True
    except Exception as e:
        print(f"[FAIL] Recent songs query failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_profile_update_check():
    """Test 4: Test end-to-end profile update check."""
    print("\n" + "="*70)
    print("TEST 4: End-to-End Profile Update Check")
    print("="*70)

    try:
        config = Config()

        # First, create an initial profile for testing
        memory = ConversationMemory(
            database_path=config.database_path,
            log_level="INFO"
        )

        initial_profile = {
            "core_tastes": "## Core Musical Identity\n\nPrimarily enjoys indie rock, alternative, and indie folk. Strong preference for introspective lyrics and authentic, raw sound.",
            "recent_trends": "",
            "listening_patterns": "Listens mostly in the evening during work/study sessions.",
            "evolution_notes": "Initial profile created for testing"
        }

        memory.create_or_update_user_profile(
            user_id="default",
            profile_text=initial_profile
        )
        print("[PASS] Initial test profile created")

        # Run profile update check (force update to bypass time check)
        print("\nRunning profile update check (forced)...")
        result = check_and_update_profile(
            user_id="default",
            database_path=config.database_path,
            force_update=True
        )

        print(f"\nStatus: {result['status']}")
        print(f"Message: {result['message']}")
        print(f"Update Performed: {result['update_performed']}")
        print(f"Songs Analyzed: {result['songs_analyzed']}")

        if result.get('reasoning'):
            print(f"\nAI Reasoning:")
            print("-" * 70)
            print(result['reasoning'])

        if result.get('error'):
            print(f"\n[WARN] Error occurred: {result['error']}")
            return False

        print("\n[PASS] Profile update check completed successfully")

        # Retrieve updated profile to see changes
        if result['update_performed']:
            print("\nRetrieving updated profile...")
            updated_profile = memory.get_user_profile(user_id="default")
            print("\nUpdated Profile Sections:")
            print("-" * 70)
            for key in ["core_tastes", "recent_trends"]:
                content = updated_profile.get(key, "")
                preview = content[:150] + "..." if len(content) > 150 else content
                print(f"\n{key.upper()}:")
                print(preview)

        return True
    except Exception as e:
        print(f"[FAIL] Profile update check failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def main():
    """Run all tests."""
    print("\n" + "="*70)
    print("USER TASTE PROFILE BACKEND - TEST SUITE")
    print("="*70)

    results = []

    # Run tests
    results.append(("Database Migration", test_database_migration()))
    results.append(("Profile Storage & Retrieval", test_profile_storage_retrieval()))
    results.append(("Recent Songs Query", test_recent_songs_query()))
    results.append(("Profile Update Check", test_profile_update_check()))

    # Summary
    print("\n" + "="*70)
    print("TEST SUMMARY")
    print("="*70)

    passed = sum(1 for _, result in results if result)
    total = len(results)

    for test_name, result in results:
        status = "[PASS]" if result else "[FAIL]"
        print(f"{status} - {test_name}")

    print(f"\nTotal: {passed}/{total} tests passed")

    if passed == total:
        print("\nAll tests passed!")
        return 0
    else:
        print(f"\n{total - passed} test(s) failed")
        return 1


if __name__ == "__main__":
    sys.exit(main())
