import os
import re
import sys
import asyncio
import aiohttp
import feedparser
import json
import argparse
from datetime import datetime, timedelta
from googleapiclient.discovery import build

# Lista de chei API YouTube (se vor roti automat)
YOUTUBE_API_KEYS = [
    'AIzaSyAftk9Ga4hH9vGD0jbRTptUJUX9WSzjgRQ',
    'AIzaSyCsmErrujXeeD5M9iDukBZf26dgSck0Mg0',
    'AIzaSyAwvZnkgNTcviz4lALpDwqBL8TN161lYuA',
    'AIzaSyDZidB3duGKKAngd9F_iUm2tTp2tFlAxqI',
    'AIzaSyACxpsF8Na9OHCgfB1V19afsk1ZDrG-Aio',
    'AIzaSyA3iLXCJwv4q9gTth9SW1l7gM3hVA_Nh1s',
    'AIzaSyD19yclbfSrRDXIunEJTSqNilIkLthNNMU',
    'AIzaSyCO4LP-JSgE7WTfoRWqRv1kCqUi53i22L8',
    'AIzaSyDahYvRZuvW7yMCWLCCJtm7WX9wiBe2ljU'
]

# Lista de canale YouTube (peste 600 canale - ADAUGĂ CANALELE TALE AICI)
def load_channels_from_file(filename='channel_ids.txt'):
    """Încarcă ID-urile canalelor din fișier"""
    try:
        with open(filename, 'r', encoding='utf-8') as f:
            channels = []
            for line in f:
                line = line.strip()
                # Ignoră liniile goale și comentariile
                if line and not line.startswith('#'):
                    channels.append(line)
        print(f"✅ Încărcate {len(channels)} canale din {filename}")
        return channels
    except FileNotFoundError:
        print(f"❌ EROARE: Fișierul {filename} nu a fost găsit!")
        print(f"Te rog creează fișierul {filename} cu ID-urile canalelor, câte unul pe linie.")
        return []
    except Exception as e:
        print(f"❌ Eroare la citirea fișierului {filename}: {e}")
        return []

class YouTubeAPIManager:
    def __init__(self, api_keys):
        self.api_keys = api_keys
        self.current_key_index = 0
        self.youtube = self.build_youtube_client()
        
    def build_youtube_client(self):
        """Construiește clientul YouTube cu cheia curentă"""
        current_key = self.api_keys[self.current_key_index]
        return build('youtube', 'v3', developerKey=current_key)
    
    def rotate_api_key(self):
        """Rotește la următoarea cheie API"""
        old_key = self.api_keys[self.current_key_index]
        self.current_key_index = (self.current_key_index + 1) % len(self.api_keys)
        self.youtube = self.build_youtube_client()
        new_key = self.api_keys[self.current_key_index]
        
        print(f"🔄 Cheie API rotită: {old_key[-10:]} -> {new_key[-10:]}")
        return f"Cheie API {old_key[-10:]} expirata/limitată. Folosesc {new_key[-10:]}"
    
    def get_current_key_info(self):
        """Returnează informații despre cheia curentă"""
        current_key = self.api_keys[self.current_key_index]
        return f"Cheie curentă: {current_key[-10:]} ({self.current_key_index + 1}/{len(self.api_keys)})"

def extract_video_id(url):
    """Extrage ID-ul video din URL YouTube"""
    match = re.search(r'(?:https?://)?(?:www\.)?(?:youtube\.com/(?:[^/]+/.+|(?:v|e|u)/|.*[?&]v=)|youtu\.be/)([a-zA-Z0-9_-]{11})', url)
    return match.group(1) if match else None

def get_video_details(video_ids, api_manager):
    """Obține detaliile videoclipurilor de la YouTube API cu rotația cheilor"""
    if not video_ids:
        return []

    def chunked_list(lst, size):
        for i in range(0, len(lst), size):
            yield lst[i:i + size]

    all_videos = []
    max_retries = len(YOUTUBE_API_KEYS)

    try:
        for video_chunk in chunked_list(video_ids, 50):
            for retry in range(max_retries):
                try:
                    request = api_manager.youtube.videos().list(
                        part='id,snippet,contentDetails,status,statistics', 
                        id=','.join(video_chunk)
                    )
                    response = request.execute()
                    all_videos.extend(response['items'])
                    break
                    
                except Exception as e:
                    if 'quotaExceeded' in str(e) or 'forbidden' in str(e).lower():
                        rotate_msg = api_manager.rotate_api_key()
                        print(f"Eroare quota pentru chunk: {e}. {rotate_msg}")
                        if retry == max_retries - 1:
                            print("❌ Toate cheile API epuizate!")
                            break
                        continue
                    else:
                        print(f"Eroare la obținerea detaliilor video: {e}")
                        break

    except Exception as e:
        print(f"Eroare generală la obținerea detaliilor video: {e}")
        return []

    return all_videos

def parse_duration(duration):
    """Parsează durata din format ISO 8601 în secunde"""
    total_seconds = 0
    match = re.match(r'PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?', duration)

    if match:
        hours, minutes, seconds = match.groups()
        if hours:
            total_seconds += int(hours) * 3600
        if minutes:
            total_seconds += int(minutes) * 60
        if seconds:
            total_seconds += int(seconds)

    return total_seconds

def categorize_videos(video_details):
    """Categorizează videoclipurile în normale, scurte și live"""
    categorized = {'short': [], 'stream': [], 'normal': []}

    for video in video_details:
        is_live = video['snippet']['liveBroadcastContent']
        video_id = video['id']
        full_url = f"https://www.youtube.com/watch?v={video_id}"
        title = video['snippet'].get('title', '')

        duration = video['contentDetails'].get('duration') if 'contentDetails' in video else None
        description = video['snippet'].get('description', '').lower()
        
        # ===== VERIFICĂRI NOI PENTRU RESTRICȚII =====
        
        # 1. Verifică restricția de vârstă
        content_rating = video.get('contentDetails', {}).get('contentRating', {})
        has_age_restriction = bool(content_rating.get('ytRating') == 'ytAgeRestricted' or 
                                  content_rating.get('mpaaRating') or
                                  content_rating.get('fskRating'))
        
        # 2. Verifică dacă comentariile sunt dezactivate
        # Această informație nu este direct disponibilă în API, dar putem verifica alte indicii
        status = video.get('status', {})
        privacy_status = status.get('privacyStatus', 'public')
        made_for_kids = status.get('madeForKids', False)
        self_declared_made_for_kids = status.get('selfDeclaredMadeForKids', False)
        
        # 3. Verifică dacă video-ul este pentru copii (are comentariile automat dezactivate)
        is_kids_content = made_for_kids or self_declared_made_for_kids
        
        # 4. Verifică dacă este privat sau nu este disponibil public
        is_not_public = privacy_status != 'public'
        
        # EXCLUDE video-urile cu restricții
        if has_age_restriction:
            categorized['stream'].append({
                'url': full_url,
                'title': title,
                'type': 'age_restricted',
                'reason': 'Restricție de vârstă'
            })
            continue
            
        if is_kids_content:
            categorized['stream'].append({
                'url': full_url,
                'title': title,
                'type': 'kids_content',
                'reason': 'Conținut pentru copii - comentarii dezactivate'
            })
            continue
            
        if is_not_public:
            categorized['stream'].append({
                'url': full_url,
                'title': title,
                'type': 'not_public',
                'reason': f'Nu este public - status: {privacy_status}'
            })
            continue
        
        # ===== SFÂRȘIT VERIFICĂRI NOI =====

        # Verifică dacă este live sau stream
        if is_live in ['live', 'upcoming']:
            categorized['stream'].append({
                'url': full_url,
                'title': title,
                'type': 'live'
            })
        elif is_live == 'completed' or 'live' in description or 'stream' in description:
            categorized['stream'].append({
                'url': full_url,
                'title': title,
                'type': 'completed_live'
            })
        else:
            # Verifică durata pentru videoclipuri normale
            if duration:
                total_seconds = parse_duration(duration)

                # Shorts (sub 60 secunde)
                if total_seconds < 60:
                    categorized['short'].append({
                        'url': full_url,
                        'title': title,
                        'duration': total_seconds,
                        'type': 'short'
                    })
                # Videoclipuri foarte lungi (probabil live-uri)
                elif total_seconds > 3600:  # Mai mult de 1 oră
                    categorized['stream'].append({
                        'url': full_url,
                        'title': title,
                        'duration': total_seconds,
                        'type': 'long_video'
                    })
                else:
                    # Videoclipuri normale
                    categorized['normal'].append({
                        'url': full_url,
                        'title': title,
                        'duration': total_seconds,
                        'type': 'normal'
                    })

    return categorized

async def fetch_feed(session, channel_id):
    """Fetch RSS feed pentru un canal"""
    feed_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
    try:
        async with session.get(feed_url) as response:
            content = await response.text()
            return feedparser.parse(content)
    except Exception as e:
        print(f"Eroare la fetch feed pentru {channel_id}: {e}")
        return None

async def check_recent_videos(session, channel_id, time_delta):
    """Verifică videoclipurile recente pentru un canal"""
    feed = await fetch_feed(session, channel_id)

    if not feed:
        return []

    recent_videos = []
    cutoff_time = datetime.now() - time_delta

    for entry in feed.entries:
        try:
            published_time = datetime(*entry.published_parsed[:6])
            if published_time > cutoff_time:
                recent_videos.append(entry.link)
        except Exception as e:
            print(f"Eroare la parsarea datei pentru {entry.link}: {e}")
            continue

    return recent_videos

async def process_channels_concurrently(channels, time_delta):
    """Procesează toate canalele concurrent"""
    time_desc = f"{time_delta.total_seconds()/3600:.1f} ore" if time_delta.total_seconds() >= 3600 else f"{time_delta.total_seconds()/60:.0f} minute"
    print(f"Procesez {len(channels)} canale pentru ultimele {time_desc}...")

    async with aiohttp.ClientSession() as session:
        tasks = [check_recent_videos(session, channel_id, time_delta) for channel_id in channels]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        recent_videos_all = []
        successful_channels = 0

        for i, result in enumerate(results):
            if isinstance(result, Exception):
                print(f"Eroare la canalul {channels[i]}: {result}")
            else:
                if result:
                    recent_videos_all.extend(result)
                    successful_channels += 1

        print(f"Procesate cu succes {successful_channels}/{len(channels)} canale")
        print(f"Găsite {len(recent_videos_all)} videoclipuri în total")

        return recent_videos_all

def save_results(categorized_videos, api_manager):
    """Salvează rezultatele în fișiere JSON"""

    # Salvează doar URL-urile pentru videoclipurile normale (pentru compatibilitate cu PHP)
    normal_urls = [video['url'] for video in categorized_videos['normal']]

    # Salvează videoclipurile normale în format simplu pentru PHP
    with open('normal_videos.json', 'w', encoding='utf-8') as f:
        json.dump(normal_urls, f, indent=2, ensure_ascii=False)

    # Salvează toate categoriile pentru rapoarte
    with open('all_categorized_videos.json', 'w', encoding='utf-8') as f:
        json.dump(categorized_videos, f, indent=2, ensure_ascii=False)

    # Creează un fișier de statistici
    # Calculează statistici detaliate pentru restricții
    restricted_stats = {}
    for video in categorized_videos['stream']:
        if 'reason' in video:
            reason = video['reason']
            restricted_stats[reason] = restricted_stats.get(reason, 0) + 1

    stats = {
        'timestamp': datetime.now().isoformat(),
        'total_videos': sum(len(videos) for videos in categorized_videos.values()),
        'normal_videos': len(categorized_videos['normal']),
        'short_videos': len(categorized_videos['short']),
        'stream_videos': len(categorized_videos['stream']),
        'restricted_videos_details': restricted_stats,
        'total_restricted': sum(restricted_stats.values()),
        'api_key_used': api_manager.get_current_key_info()
    }

    with open('extraction_stats.json', 'w') as f:
        json.dump(stats, f, indent=2)

def main():
    """Funcția principală"""
    parser = argparse.ArgumentParser(description='YouTube Video Extractor cu suport pentru minute și ore')
    
    # Argumentele se exclud reciproc
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('hours', nargs='?', type=int, help='Numărul de ore (1-24)')
    group.add_argument('--minutes', type=int, help='Numărul de minute (1-1440)')
    
    # Parsează argumentele
    args = parser.parse_args()
    
    # Determină time_delta bazat pe argumentele primite
    if args.hours:
        if not 1 <= args.hours <= 24:
            print("Numărul de ore trebuie să fie între 1 și 24")
            sys.exit(1)
        time_delta = timedelta(hours=args.hours)
        time_desc = f"{args.hours} ore"
    elif args.minutes:
        if not 1 <= args.minutes <= 1440:  # Max 24 ore în minute
            print("Numărul de minute trebuie să fie între 1 și 1440 (24 ore)")
            sys.exit(1)
        time_delta = timedelta(minutes=args.minutes)
        time_desc = f"{args.minutes} minute"
    else:
        print("Eroare: Trebuie specificat fie ore fie minute")
        sys.exit(1)

    CHANNELS = load_channels_from_file('channel_ids.txt')
    if not CHANNELS:
        print("❌ EROARE: Nu s-au putut încărca canalele!")
        print("Te rog verifică că fișierul channel_ids.txt există și conține ID-uri valide.")
        sys.exit(1)

    # Inițializează API manager
    api_manager = YouTubeAPIManager(YOUTUBE_API_KEYS)
    
    print(f"Începe extragerea pentru ultimele {time_desc}...")
    print(f"Canale de verificat: {len(CHANNELS)}")
    print(f"🔑 {api_manager.get_current_key_info()}")

    # Rulează procesul de extragere
    recent_video_links = asyncio.run(process_channels_concurrently(CHANNELS, time_delta))

    if not recent_video_links:
        print(f"Nu au fost găsite videoclipuri în ultimele {time_desc}.")
        # Creează fișiere goale pentru a nu cauza erori
        with open('normal_videos.json', 'w') as f:
            json.dump([], f)
        sys.exit(0)

    print(f"Extrag ID-urile pentru {len(recent_video_links)} videoclipuri...")

    # Extrage ID-urile video
    video_ids = []
    for url in recent_video_links:
        video_id = extract_video_id(url)
        if video_id:
            video_ids.append(video_id)

    print(f"ID-uri valide găsite: {len(video_ids)}")

    if not video_ids:
        print("Nu s-au găsit ID-uri video valide.")
        with open('normal_videos.json', 'w') as f:
            json.dump([], f)
        sys.exit(0)

    # Obține detaliile videoclipurilor cu rotația cheilor API
    print("Obțin detaliile videoclipurilor de la YouTube API...")
    video_details = get_video_details(video_ids, api_manager)

    if not video_details:
        print("Nu s-au putut obține detaliile videoclipurilor.")
        sys.exit(1)

    print(f"Detalii obținute pentru {len(video_details)} videoclipuri")

    # Categorizează videoclipurile
    categorized_videos = categorize_videos(video_details)

    # Afișează statistici
    print(f"\n=== STATISTICI ===")
    print(f"Videoclipuri normale: {len(categorized_videos['normal'])}")
    print(f"Videoclipuri scurte: {len(categorized_videos['short'])}")
    print(f"Live/Stream/Restricții: {len(categorized_videos['stream'])}")

    # Afișează detalii despre restricțiile găsite
    restricted_videos = [v for v in categorized_videos['stream'] if 'reason' in v]
    if restricted_videos:
        print(f"\n📝 Videouri excluse din cauza restricțiilor:")
        restriction_counts = {}
        for video in restricted_videos:
            reason = video.get('reason', 'Necunoscut')
            restriction_counts[reason] = restriction_counts.get(reason, 0) + 1
    
        for reason, count in restriction_counts.items():
            print(f"  • {reason}: {count} videouri")
    
    print(f"🔑 {api_manager.get_current_key_info()}")

    # Salvează rezultatele
    save_results(categorized_videos, api_manager)

    print(f"\n✅ Procesare completă!")
    print(f"📁 Fișiere generate:")
    print(f"  • normal_videos.json - {len(categorized_videos['normal'])} videoclipuri normale")
    print(f"  • all_categorized_videos.json - toate categoriile")
    print(f"  • extraction_stats.json - statistici")

    if categorized_videos['normal']:
        print(f"\n📋 Primele 5 videoclipuri normale:")
        for i, video in enumerate(categorized_videos['normal'][:5], 1):
            print(f"  {i}. {video['title'][:50]}...")

if __name__ == '__main__':
    main()