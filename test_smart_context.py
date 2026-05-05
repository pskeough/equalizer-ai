"""
Test script for Smart Context Router
"""
import sys
sys.path.insert(0, '.')

from src.ai_pipeline import process_chat_message
from src.utils import Config

def test_context_router():
    """Test the smart context router with various message types."""

    print("\n" + "=" * 80)
    print("SMART CONTEXT ROUTER TEST")
    print("=" * 80 + "\n")

    # Test 1: Direct query (should skip context)
    print("\n--- TEST 1: Direct Query (should skip context) ---")
    result1 = process_chat_message("play rock music")
    session_id = result1['session_id']

    print(f"\nInteraction Type: {result1['metadata']['context_analysis']['interaction_type']}")
    print(f"Relevance Weight: {result1['metadata']['context_analysis']['relevance_weight']}")
    print(f"Needs Context: {result1['metadata']['context_analysis']['needs_conversation_context']}")
    print(f"Reasoning: {result1['metadata']['context_analysis']['reasoning']}")
    print(f"\nResponse: {result1['response_text'][:100]}...")

    # Test 2: Follow-up (should use high-weight context)
    print("\n\n--- TEST 2: Follow-Up (should use high-weight context) ---")
    result2 = process_chat_message("show me more like that", session_id=session_id)

    print(f"\nInteraction Type: {result2['metadata']['context_analysis']['interaction_type']}")
    print(f"Relevance Weight: {result2['metadata']['context_analysis']['relevance_weight']}")
    print(f"Needs Context: {result2['metadata']['context_analysis']['needs_conversation_context']}")
    print(f"Needs Song History: {result2['metadata']['context_analysis']['needs_song_history']}")
    print(f"Reasoning: {result2['metadata']['context_analysis']['reasoning']}")
    print(f"\nResponse: {result2['response_text'][:100]}...")

    # Test 3: Topic shift (should use low-weight context)
    print("\n\n--- TEST 3: Topic Shift (should use low-weight context) ---")
    result3 = process_chat_message("actually, play jazz instead", session_id=session_id)

    print(f"\nInteraction Type: {result3['metadata']['context_analysis']['interaction_type']}")
    print(f"Relevance Weight: {result3['metadata']['context_analysis']['relevance_weight']}")
    print(f"Needs Context: {result3['metadata']['context_analysis']['needs_conversation_context']}")
    print(f"Reasoning: {result3['metadata']['context_analysis']['reasoning']}")
    print(f"\nResponse: {result3['response_text'][:100]}...")

    # Test 4: Conversational query
    print("\n\n--- TEST 4: Conversational Query ---")
    result4 = process_chat_message("what have we been listening to?", session_id=session_id)

    print(f"\nInteraction Type: {result4['metadata']['context_analysis']['interaction_type']}")
    print(f"Relevance Weight: {result4['metadata']['context_analysis']['relevance_weight']}")
    print(f"Needs Context: {result4['metadata']['context_analysis']['needs_conversation_context']}")
    print(f"Reasoning: {result4['metadata']['context_analysis']['reasoning']}")
    print(f"\nResponse: {result4['response_text'][:100]}...")

    print("\n\n" + "=" * 80)
    print("TEST COMPLETE")
    print("=" * 80 + "\n")

if __name__ == "__main__":
    # Temporarily reduce logging noise
    import logging
    logging.getLogger().setLevel(logging.WARNING)

    test_context_router()
