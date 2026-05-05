import requests
import json
import time

BASE_URL = "http://127.0.0.1:5000"

def test_log_play():
    print("\nTesting /api/log_play...")
    # Using a dummy track ID for testing
    track_id = "test_track_123"
    try:
        response = requests.post(f"{BASE_URL}/api/log_play", json={"track_id": track_id})
        if response.status_code == 200:
            print("✅ /api/log_play successful")
            print(response.json())
        else:
            print(f"❌ /api/log_play failed: {response.status_code}")
            print(response.text)
    except Exception as e:
        print(f"❌ Error connecting to server: {e}")

def test_user_input():
    print("\nTesting /api/profile/user_input...")
    data = {
        "bio": "I am a music lover testing the profile feature.",
        "music_taste": "I like electronic and rock."
    }
    try:
        response = requests.post(f"{BASE_URL}/api/profile/user_input", json=data)
        if response.status_code == 200:
            print("✅ /api/profile/user_input successful")
            print(response.json())
        else:
            print(f"❌ /api/profile/user_input failed: {response.status_code}")
            print(response.text)
    except Exception as e:
        print(f"❌ Error connecting to server: {e}")

def test_get_profile():
    print("\nTesting /api/profile...")
    try:
        response = requests.get(f"{BASE_URL}/api/profile")
        if response.status_code == 200:
            data = response.json()
            if data.get('success'):
                print("✅ /api/profile successful")
                profile = data.get('profile', {})
                print(f"  - Astrology Sign: {profile.get('ai_analysis', {}).get('astrology_sign')}")
                print(f"  - User Bio: {profile.get('user_input', {}).get('bio')}")
                print(f"  - Top Songs Count: {len(profile.get('stats', {}).get('top_songs', []))}")
            else:
                print("❌ /api/profile returned success=False")
                print(data)
        else:
            print(f"❌ /api/profile failed: {response.status_code}")
            print(response.text)
    except Exception as e:
        print(f"❌ Error connecting to server: {e}")

if __name__ == "__main__":
    print("Starting Backend Verification...")
    test_log_play()
    test_user_input()
    test_get_profile()
    print("\nVerification Complete.")
