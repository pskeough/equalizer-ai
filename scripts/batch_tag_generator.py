"""
Batch Tag Generator Script

This script processes all songs in the database that are missing AI-generated tags.
It uses the SongTagger with web grounding to generate high-quality, searchable tags.

Usage:
    python scripts/batch_tag_generator.py [--sample N] [--batch-size N]

Options:
    --sample N        Process only N songs (for testing)
    --batch-size N    Number of songs per batch (default: 10)
"""

import sys
import os
import argparse
import time
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from dotenv import load_dotenv
from src.song_tagger import SongTagger
from src.utils import Config, setup_logger

def print_progress_bar(current: int, total: int, prefix: str = '', suffix: str = '', length: int = 50):
    """Print a progress bar to the console (Windows-compatible)."""
    percent = 100 * (current / float(total))
    filled_length = int(length * current // total)
    bar = '#' * filled_length + '-' * (length - filled_length)
    print(f'\r{prefix} [{bar}] {percent:.1f}% {suffix}', end='', flush=True)
    if current == total:
        print()  # New line when complete


def main():
    """Main execution function."""
    parser = argparse.ArgumentParser(description='Batch process songs to generate AI tags')
    parser.add_argument('--sample', type=int, help='Process only N songs (for testing)')
    parser.add_argument('--batch-size', type=int, default=10, help='Number of songs per batch')
    parser.add_argument('--dry-run', action='store_true', help='Show what would be processed without actually running')
    args = parser.parse_args()

    # Load environment and configuration
    load_dotenv()
    config = Config()
    logger = setup_logger(__name__, config.log_level)

    print("\n" + "=" * 70)
    print("BATCH TAG GENERATOR")
    print("=" * 70)

    # Initialize song tagger
    print("\nInitializing Song Tagger with web grounding...")
    try:
        tagger = SongTagger(config)
        print("[OK] Song Tagger initialized successfully")
    except Exception as e:
        print(f"[ERROR] Failed to initialize Song Tagger: {e}")
        return 1

    # Get statistics
    print("\nFetching database statistics...")
    stats = tagger.get_tagging_stats()

    print("\n" + "-" * 70)
    print("DATABASE STATISTICS")
    print("-" * 70)
    print(f"Total Songs:       {stats['total_songs']}")
    print(f"Already Tagged:    {stats['tagged']}")
    print(f"Pending Tags:      {stats['pending']}")
    print("-" * 70)

    if stats['pending'] == 0:
        print("\n[OK] All songs already have tags! Nothing to do.")
        return 0

    # Determine how many songs to process
    songs_to_process = stats['pending']
    if args.sample:
        songs_to_process = min(args.sample, stats['pending'])
        print(f"\n[SAMPLE MODE] Processing only {songs_to_process} songs")

    # Calculate estimated time and cost
    batch_size = args.batch_size
    num_batches = (songs_to_process + batch_size - 1) // batch_size
    estimated_time_minutes = num_batches * 0.5  # ~30 seconds per batch
    estimated_cost = num_batches * 0.0002  # Rough estimate: $0.0002 per batch

    print(f"\nPROCESSING PLAN:")
    print(f"  Songs to process:  {songs_to_process}")
    print(f"  Batch size:        {batch_size}")
    print(f"  Number of batches: {num_batches}")
    print(f"  Estimated time:    {estimated_time_minutes:.1f} minutes")
    print(f"  Estimated cost:    ${estimated_cost:.4f} (Gemini API)")

    if args.dry_run:
        print("\n[DRY RUN] No changes will be made.")
        return 0

    # Confirmation prompt
    print("\n" + "=" * 70)
    response = input("Proceed with tag generation? (y/n): ").strip().lower()
    if response != 'y':
        print("Cancelled by user.")
        return 0

    # Process songs
    print("\n" + "=" * 70)
    print("PROCESSING SONGS")
    print("=" * 70)

    start_time = time.time()

    if args.sample:
        # For sample mode, we need to manually handle the limit
        # Get pending songs and slice them
        import sqlite3
        with sqlite3.connect(config.database_path) as conn:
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
                LIMIT ?
            """, (args.sample,))
            rows = cursor.fetchall()
            pending_songs = [dict(row) for row in rows]

        # Process in batches manually
        success_count = 0
        fail_count = 0

        for i in range(0, len(pending_songs), batch_size):
            batch = pending_songs[i:i + batch_size]
            batch_num = (i // batch_size) + 1
            total_batches = (len(pending_songs) + batch_size - 1) // batch_size

            print_progress_bar(
                batch_num - 1,
                total_batches,
                prefix=f'Batch {batch_num}/{total_batches}',
                suffix=f'{success_count}/{len(pending_songs)} tagged'
            )

            try:
                # Generate tags for batch
                tag_profiles = tagger._generate_batch_tags(batch)

                if tag_profiles:
                    # Update database
                    batch_success = tagger._update_database_with_tags(tag_profiles)
                    success_count += batch_success
                    fail_count += (len(batch) - batch_success)
                else:
                    fail_count += len(batch)

            except Exception as e:
                logger.error(f"Batch {batch_num} failed: {e}")
                fail_count += len(batch)

        # Complete progress bar
        print_progress_bar(
            total_batches,
            total_batches,
            prefix=f'Complete       ',
            suffix=f'{success_count}/{len(pending_songs)} tagged'
        )
    else:
        # Use the built-in processing method
        success_count, fail_count = tagger.process_pending_songs(batch_size=batch_size)

    end_time = time.time()
    elapsed_time = end_time - start_time

    # Display results
    print("\n" + "=" * 70)
    print("RESULTS")
    print("=" * 70)
    print(f"Successfully tagged: {success_count}")
    print(f"Failed:              {fail_count}")
    print(f"Total time:          {elapsed_time / 60:.1f} minutes")
    print(f"Average per batch:   {elapsed_time / num_batches:.1f} seconds")
    print("=" * 70)

    if success_count > 0:
        print("\n[OK] Tag generation complete!")
        print("\nYou can now use natural language queries in the AI Chat to find songs:")
        print("  - 'play something chill with piano'")
        print("  - 'find energetic indie rock songs'")
        print("  - 'show me melancholic tracks with guitar'")

    if fail_count > 0:
        print(f"\n[WARNING] {fail_count} songs failed to process.")
        print("Check the logs for details and consider re-running for failed songs.")

    return 0 if fail_count == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
