import asyncio
import aiohttp
from datetime import datetime, timedelta, timezone
import isodate  # pip install isodate

API_KEY = "AIzaSyCO4LP-JSgE7WTfoRWqRv1kCqUi53i22L8"

def load_channels_from_file(filename='channel_ids.txt'):
    """Încarcă ID-urile canalelor din fișier"""
    try:
        with open(filename, 'r', encoding='utf-8') as f:
            channels = []
            for line in f:
                line = line.strip()
                if line and not line.startswith('#'):
                    channels.append(line)
        print(f"✅ Încărcate {len(channels)} canale din {filename}")
        return channels
    except FileNotFoundError:
        print(f"❌ EROARE: Fișierul {filename} nu a fost găsit!")
        return []
    except Exception as e:
        print(f"❌ Eroare la citirea fișierului: {e}")
        return []

BASE_URL = "https://www.googleapis.com/youtube/v3"
VIDEO_BASE_URL = "https://www.youtube.com/watch?v="

now = datetime.now(timezone.utc)
two_hours_ago = now - timedelta(hours=2)

async def fetch_json(session, url, params):
    async with session.get(url, params=params) as response:
        return await response.json()

async def check_channel(session, channel_id):
    # Obține playlist-ul uploads
    channel_url = f"{BASE_URL}/channels"
    channel_params = {
        "part": "contentDetails",
        "id": channel_id,
        "key": API_KEY
    }
    channel_data = await fetch_json(session, channel_url, channel_params)

    if 'items' not in channel_data or len(channel_data['items']) == 0:
        return []

    uploads_playlist_id = channel_data['items'][0]['contentDetails']['relatedPlaylists']['uploads']

    # Obține ultimele videouri din playlist
    playlist_url = f"{BASE_URL}/playlistItems"
    playlist_params = {
        "part": "snippet,contentDetails",
        "playlistId": uploads_playlist_id,
        "maxResults": 50,
        "key": API_KEY
    }
    playlist_data = await fetch_json(session, playlist_url, playlist_params)

    video_ids = [item['contentDetails']['videoId'] for item in playlist_data.get('items', [])]

    if not video_ids:
        return []

    # Obține detalii video pentru a exclude live și shorts
    videos_url = f"{BASE_URL}/videos"
    videos_params = {
        "part": "contentDetails,snippet,liveStreamingDetails",
        "id": ",".join(video_ids),
        "key": API_KEY
    }
    videos_data = await fetch_json(session, videos_url, videos_params)

    video_links = []
    for item in videos_data.get('items', []):
        # Exclude live
        if item.get('liveStreamingDetails'):
            continue

        # Exclude shorts (<60 sec)
        duration_seconds = isodate.parse_duration(item['contentDetails']['duration']).total_seconds()
        if duration_seconds < 60:
            continue

        # Verifică timpul publicării
        published_at = item['snippet']['publishedAt']
        published_time = datetime.fromisoformat(published_at.replace("Z", "+00:00"))
        if published_time > two_hours_ago:
            video_links.append(VIDEO_BASE_URL + item['id'])

    return video_links

async def main():
    # Încarcă canalele din fișier
    CHANNEL_IDS = load_channels_from_file('channel_ids.txt')
    if not CHANNEL_IDS:
        print("❌ Nu s-au putut încărca canalele!")
        return
    
    print(f"✅ Încărcate {len(CHANNEL_IDS)} canale")
    
    # PARTEA CARE LIPSEA - procesarea efectivă a canalelor
    async with aiohttp.ClientSession() as session:
        tasks = [check_channel(session, cid) for cid in CHANNEL_IDS]
        results = await asyncio.gather(*tasks)

        all_links = [link for sublist in results for link in sublist]
        for link in all_links:
            print(link)

        print(f"\nTotal videouri normale în ultimele 2 ore: {len(all_links)}")

if __name__ == '__main__':
    asyncio.run(main())