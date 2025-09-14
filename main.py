import os
import asyncio
import logging
import json
import re
import random
import googleapiclient.discovery
from googleapiclient.errors import HttpError
from datetime import datetime, timedelta
import pytz
from telegram import Update, ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes, CallbackQueryHandler
import subprocess
import threading
import time
import concurrent.futures

# Configurare logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Token bot (setează-l în Railway Environment Variables)
BOT_TOKEN = os.getenv('BOT_TOKEN')  

# ADĂUGAT: OpenAI API Key pentru generarea comentariilor
OPENAI_API_KEY = os.getenv('OPENAI_API_KEY')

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

class AICommentTester:
    """Clasă pentru testarea conexiunii și funcționalității OpenAI"""
    
    def __init__(self, api_key):
        self.api_key = api_key
    
    def test_connection(self):
        """Testează conexiunea la OpenAI API"""
        if not self.api_key:
            return False, "Cheia API OpenAI nu este setată"
        
        try:
            import requests
            
            headers = {
                'Authorization': f'Bearer {self.api_key}',
                'Content-Type': 'application/json'
            }
            
            data = {
                'model': 'gpt-3.5-turbo',
                'messages': [
                    {'role': 'user', 'content': 'Test connection'}
                ],
                'max_tokens': 5
            }
            
            response = requests.post(
                'https://api.openai.com/v1/chat/completions',
                headers=headers,
                json=data,
                timeout=10
            )
            
            if response.status_code == 200:
                return True, "Conexiune OpenAI OK"
            else:
                return False, f"Eroare OpenAI: {response.status_code}"
                
        except Exception as e:
            return False, f"Eroare test OpenAI: {str(e)}"

class YouTubeAPIManager:
    def __init__(self, api_keys):
        self.api_keys = api_keys
        self.current_key_index = 0
        self.youtube = self.build_youtube_client()
        
    def build_youtube_client(self):
        """Construiește clientul YouTube cu cheia curentă"""
        current_key = self.api_keys[self.current_key_index]
        return googleapiclient.discovery.build('youtube', 'v3', developerKey=current_key)
    
    def rotate_api_key(self):
        """Rotește la următoarea cheie API"""
        old_key = self.api_keys[self.current_key_index]
        self.current_key_index = (self.current_key_index + 1) % len(self.api_keys)
        self.youtube = self.build_youtube_client()
        new_key = self.api_keys[self.current_key_index]
        
        logger.warning(f"🔄 Cheie API rotită: {old_key[-10:]} -> {new_key[-10:]}")
        return f"🔄 Cheie API {old_key[-10:]} expirata/limitată. Folosesc {new_key[-10:]}"
    
    def get_current_key_info(self):
        """Returnează informații despre cheia curentă"""
        current_key = self.api_keys[self.current_key_index]
        return f"Cheie curentă: {current_key[-10:]} ({self.current_key_index + 1}/{len(self.api_keys)})"

class CommentChecker:
    def __init__(self, api_manager):
        self.api_manager = api_manager

    def extract_video_id(self, url):
        """Extrage ID-ul video din URL-ul YouTube"""
        patterns = [
            r"(?:v=|\/)([a-zA-Z0-9_-]{11})",
            r"(?:youtu\.be\/)([a-zA-Z0-9_-]{11})",
            r"(?:shorts\/)([a-zA-Z0-9_-]{11})"
        ]
        for pattern in patterns:
            match = re.search(pattern, url)
            if match:
                return match.group(1)
        return None

    def get_comments_with_ids(self, video_id, order, max_results=100):
        """Obține comentariile pentru un video cu ID-urile lor"""
        comments = []
        max_retries = len(YOUTUBE_API_KEYS)
        
        for retry in range(max_retries):
            try:
                request = self.api_manager.youtube.commentThreads().list(
                    part="snippet",
                    videoId=video_id,
                    maxResults=max_results,
                    textFormat="plainText",
                    order=order
                )
                response = request.execute()
                
                for item in response.get('items', []):
                    snippet = item['snippet']['topLevelComment']['snippet']
                    comments.append({
                        'text': snippet['textDisplay'],
                        'id': item['snippet']['topLevelComment']['id'],
                        'author': snippet['authorDisplayName'],
                        'likes': snippet.get('likeCount', 0)
                    })
                break
                
            except HttpError as e:
                if e.resp.status in [403, 429]:  # Quota exceeded sau rate limit
                    rotate_msg = self.api_manager.rotate_api_key()
                    logger.warning(f"Eroare quota pentru video {video_id}: {e}. {rotate_msg}")
                    if retry == max_retries - 1:
                        logger.error(f"Toate cheile API epuizate pentru video {video_id}")
                        break
                    continue
                else:
                    logger.error(f"Eroare pentru video {video_id}: {e}")
                    break
        
        return comments

    def find_comments_with_keywords(self, comments, keywords):
        """Găsește comentariile care conțin oricare din cuvintele cheie"""
        if isinstance(keywords, str):
            keywords = [keywords]
    
        found_comments = []
        for comment in comments:
            comment_text = comment['text'].lower()
            for keyword in keywords:
                if keyword.lower() in comment_text:
                    found_comments.append(comment)
                    break  # Nu adăuga același comentariu de mai multe ori
    
        return found_comments

    def generate_comment_link(self, video_url, comment_id):
        """Generează linkul direct către comentariu"""
        return f"{video_url}&lc={comment_id}"

    def extract_urls_from_file_content(self, content):
        """Extrage URL-urile YouTube din conținutul unui fișier"""
        youtube_patterns = [
            r'https?://(?:www\.)?youtube\.com/watch\?v=[a-zA-Z0-9_-]{11}(?:[^\s]*)?',
            r'https?://youtu\.be/[a-zA-Z0-9_-]{11}(?:[^\s]*)?',
            r'https?://(?:www\.)?youtube\.com/shorts/[a-zA-Z0-9_-]{11}(?:[^\s]*)?'
        ]
        
        urls = []
        for pattern in youtube_patterns:
            matches = re.findall(pattern, content)
            urls.extend(matches)
        
        cleaned_urls = []
        for url in urls:
            url = re.sub(r'[,;"\'\s]+$', '', url)
            if 'watch?v=' in url:
                video_id = self.extract_video_id(url)
                if video_id:
                    clean_url = f"https://www.youtube.com/watch?v={video_id}"
                    if clean_url not in cleaned_urls:
                        cleaned_urls.append(clean_url)
            elif 'youtu.be/' in url or 'shorts/' in url:
                video_id = self.extract_video_id(url)
                if video_id:
                    clean_url = f"https://www.youtube.com/watch?v={video_id}"
                    if clean_url not in cleaned_urls:
                        cleaned_urls.append(clean_url)
        
        return cleaned_urls

    def process_videos_for_comments(self, video_urls, keyword="mevolaxy"):
        """Procesează video-urile pentru găsirea comentariilor cu keyword-ul specificat"""
        all_links = []
        videos_without_comments = []
        videos_with_comments = []
        
        count_popular = 0
        count_recent = 0
        count_none = 0
        count_processed = 0
        count_invalid = 0

        logger.info(f"Căutare comentarii cu cuvântul cheie: '{keyword}'")
        logger.info(f"Procesez {len(video_urls)} video-uri...")

        for i, video_url in enumerate(video_urls, 1):
            logger.info(f"[{i}/{len(video_urls)}] Procesez: {video_url[:60]}...")
            
            video_id = self.extract_video_id(video_url)
            if not video_id:
                logger.error(f"URL invalid: {video_url}")
                count_invalid += 1
                continue

            count_processed += 1
            video_links = []
            found_comment = False

            # 1️⃣ Căutare în "Cele mai populare" (relevance)
            comments_best = self.get_comments_with_ids(video_id, 'relevance')
            matches_best = self.find_comments_with_keyword(comments_best, keyword)

            if matches_best:
                selected_from_best = matches_best[:3]
                for comment in selected_from_best:
                    link = self.generate_comment_link(video_url, comment['id'])
                    video_links.append(link)
                    count_popular += 1
                    found_comment = True
                logger.info(f"Găsite {len(selected_from_best)} în 'Cele mai bune'")

            # 2️⃣ Căutare în "Cele mai recente" (time)
            remaining_slots = 3 - len(video_links)
            if remaining_slots > 0:
                comments_latest = self.get_comments_with_ids(video_id, 'time')
                matches_latest = self.find_comments_with_keyword(comments_latest, keyword)

                best_comment_ids = [c['id'] for c in matches_best] if matches_best else []
                matches_latest_new = [c for c in matches_latest if c['id'] not in best_comment_ids]

                if matches_latest_new:
                    selected_count = min(remaining_slots, len(matches_latest_new))
                    selected_from_latest = random.sample(matches_latest_new, selected_count)
                    
                    for comment in selected_from_latest:
                        link = self.generate_comment_link(video_url, comment['id'])
                        video_links.append(link)
                        count_recent += 1
                        found_comment = True
                    logger.info(f"Găsite {len(selected_from_latest)} în 'Cele mai noi'")

            if video_links:
                all_links.extend(video_links)
                videos_with_comments.append(video_url)
            else:
                count_none += 1
                videos_without_comments.append(video_url)

        return {
            'all_links': all_links,
            'videos_with_comments': videos_with_comments,
            'videos_without_comments': videos_without_comments,
            'stats': {
                'count_popular': count_popular,
                'count_recent': count_recent,
                'count_none': count_none,
                'count_processed': count_processed,
                'count_invalid': count_invalid
            }
        }

class AutoMonitoringSystem:
    def __init__(self, bot_manager, api_manager):
        self.bot_manager = bot_manager
        self.api_manager = api_manager
        self.is_running = False
        self.monitoring_task = None
        self.total_hours = 0
        self.current_session_data = {
            'start_time': None,
            'videos_found': [],
            'videos_processed': [],
            'successful_orders': 0,
            'failed_orders': 0,
            'api_key_rotations': 0,
            'ai_comments_generated': 0
        }
        # ThreadPoolExecutor pentru subprocess-uri
        self.executor = concurrent.futures.ThreadPoolExecutor(max_workers=2)
        
    async def start_monitoring(self, context, chat_id, hours):
        """Pornește monitorizarea automată cu AI"""
        if self.is_running:
            await context.bot.send_message(chat_id, "❌ Monitorizarea este deja activă!")
            return
            
        self.is_running = True
        self.total_hours = hours
        self.current_session_data = {
            'start_time': datetime.now(),
            'videos_found': [],
            'videos_processed': [],
            'successful_orders': 0,
            'failed_orders': 0,
            'api_key_rotations': 0,
            'ai_comments_generated': 0
        }
        
        # Verifică OpenAI
        ai_tester = AICommentTester(OPENAI_API_KEY)
        ai_status, ai_message = ai_tester.test_connection()
        ai_indicator = "✅" if ai_status else "⚠️"
        
        await context.bot.send_message(
            chat_id, 
            f"🚀 **Monitorizare automată cu AI pornită!**\n\n"
            f"⏰ Durată: **{hours} ore**\n"
            f"🔄 Interval: **10 minute**\n"
            f"📊 {self.api_manager.get_current_key_info()}\n"
            f"🤖 AI Comments: {ai_indicator} {ai_message}\n\n"
            f"Bot-ul va căuta videouri din ultimele 10 minute și va genera comentarii AI automat.",
            parse_mode='Markdown'
        )
        
        # Pornește task-ul de monitorizare în event loop-ul curent
        self.monitoring_task = asyncio.create_task(
            self._monitoring_loop_async(context, chat_id)
        )
    
    async def _monitoring_loop_async(self, context, chat_id):
        """Loop-ul principal de monitorizare optimizat cu AI"""
        end_time = datetime.now() + timedelta(hours=self.total_hours)
        cycle_count = 0
        
        try:
            while self.is_running and datetime.now() < end_time:
                try:
                    cycle_count += 1
                    remaining_time = end_time - datetime.now()
                    
                    # Trimite mesaj de status
                    await context.bot.send_message(
                        chat_id,
                        f"🔍 **Ciclu AI #{cycle_count}** - Extrag videouri din ultimele 10 min...\n"
                        f"⏰ Timp rămas: {str(remaining_time).split('.')[0]}\n"
                        f"📊 {self.api_manager.get_current_key_info()}\n"
                        f"🤖 Comentarii AI generate până acum: {self.current_session_data['ai_comments_generated']}",
                        parse_mode='Markdown'
                    )
                    
                    # Extrage videouri din ultimele 10 minute
                    videos = await self._extract_recent_videos_async(10)  # 10 minute
                    
                    if videos:
                        self.current_session_data['videos_found'].extend(videos)
                        
                        await context.bot.send_message(
                            chat_id,
                            f"✅ Găsite **{len(videos)} videouri normale**!\n"
                            f"🤖 Încep generarea comentariilor AI...",
                            parse_mode='Markdown'
                        )
                        
                        # Procesează videurile și plasează comentarii AI
                        success_count, fail_count, ai_generated = await self._process_and_comment_videos_ai_async(videos)
                        
                        self.current_session_data['successful_orders'] += success_count
                        self.current_session_data['failed_orders'] += fail_count
                        self.current_session_data['videos_processed'].extend(videos)
                        self.current_session_data['ai_comments_generated'] += ai_generated
                        
                        await context.bot.send_message(
                            chat_id,
                            f"📊 **Ciclu AI #{cycle_count} complet:**\n"
                            f"✅ Succes: {success_count}\n"
                            f"❌ Eșecuri: {fail_count}\n"
                            f"🤖 Comentarii AI generate în acest ciclu: {ai_generated}\n"
                            f"🎬 Total videouri procesate: {len(self.current_session_data['videos_processed'])}\n"
                            f"💬 Total comenzi reușite: {self.current_session_data['successful_orders']}\n"
                            f"🤖 Total comentarii AI: {self.current_session_data['ai_comments_generated']}",
                            parse_mode='Markdown'
                        )
                    else:
                        await context.bot.send_message(
                            chat_id,
                            f"ℹ️ Ciclu #{cycle_count}: Nu s-au găsit videouri noi în ultimele 10 minute."
                        )
                    
                    # Așteaptă 10 minute pentru următorul ciclu
                    if self.is_running and datetime.now() < end_time:
                        await context.bot.send_message(
                            chat_id,
                            f"⏸️ Aștept 10 minute pentru următorul ciclu..."
                        )
                        
                        # Așteaptă în bucăți mici pentru a putea opri
                        for i in range(600):  # 600 secunde = 10 minute
                            if not self.is_running:
                                break
                            await asyncio.sleep(1)
                            
                except asyncio.CancelledError:
                    logger.info("Task-ul de monitorizare a fost anulat")
                    break
                except Exception as e:
                    logger.error(f"Eroare în loop-ul de monitorizare: {e}")
                    await context.bot.send_message(
                        chat_id,
                        f"⚠️ Eroare în ciclu #{cycle_count}: {str(e)[:200]}"
                    )
                    await asyncio.sleep(60)  # Așteaptă 1 minut în caz de eroare
            
        finally:
            # Monitorizarea s-a terminat
            self.is_running = False
            await self._send_final_ai_report(context, chat_id)
    
    async def _extract_recent_videos_async(self, minutes=10):
        """Extrage videouri din ultimele X minute folosind ThreadPoolExecutor"""
        try:
            logger.info(f"Încep extragerea videouri din ultimele {minutes} minute...")
            
            # Definim funcția care va rula în thread separat
            def run_extractor():
                try:
                    result = subprocess.run([
                        'python3', 'youtube_extractor.py', '--minutes', str(minutes)
                    ], capture_output=True, text=True, timeout=300, encoding='utf-8', errors='ignore')
                    
                    return {
                        'returncode': result.returncode,
                        'stdout': result.stdout,
                        'stderr': result.stderr
                    }
                except subprocess.TimeoutExpired:
                    return {
                        'returncode': -1,
                        'stdout': '',
                        'stderr': 'Process timeout'
                    }
                except Exception as e:
                    return {
                        'returncode': -1,
                        'stdout': '',
                        'stderr': str(e)
                    }
            
            # Rulează în thread pool
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(self.executor, run_extractor)
            
            if result['returncode'] != 0:
                logger.error(f"Eroare la extragere: {result['stderr']}")
                return []
            
            # Citește rezultatele
            try:
                with open('normal_videos.json', 'r', encoding='utf-8') as f:
                    videos = json.load(f)
                logger.info(f"Extrase cu succes {len(videos) if videos else 0} videouri")
                return videos if videos else []
            except FileNotFoundError:
                logger.warning("Fișierul normal_videos.json nu a fost generat")
                return []
            except json.JSONDecodeError as e:
                logger.error(f"Eroare la parsarea JSON: {e}")
                return []
                
        except Exception as e:
            logger.error(f"Eroare la extragerea videouri: {e}")
            return []
    
    async def _process_and_comment_videos_ai_async(self, videos):
        """Procesează videouri și plasează comentarii AI folosind ThreadPoolExecutor"""
        success_count = 0
        fail_count = 0
        ai_comments_generated = 0
        
        try:
            logger.info(f"Încep procesarea cu AI a {len(videos)} videouri...")
            
            # Creează fișierul pentru PHP processor
            with open('normal_videos.json', 'w', encoding='utf-8') as f:
                json.dump(videos, f, indent=2, ensure_ascii=False)
            
            # Creează flag pentru monitorizarea automată
            with open('auto_monitoring_flag.tmp', 'w') as f:
                f.write(str(datetime.now()))
            
            # Setează variabilele de mediu pentru PHP
            env = os.environ.copy()
            env['AUTO_MONITORING'] = '1'
            if OPENAI_API_KEY:
                env['OPENAI_API_KEY'] = OPENAI_API_KEY
            
            # Definim funcția care va rula în thread separat
            def run_ai_php():
                try:
                    result = subprocess.run([
                        'php', 'comment_processor_with_ai.php'  # Folosește versiunea cu AI
                    ], capture_output=True, text=True, timeout=600, 
                      encoding='utf-8', errors='ignore', env=env)
                    
                    return {
                        'returncode': result.returncode,
                        'stdout': result.stdout,
                        'stderr': result.stderr
                    }
                except subprocess.TimeoutExpired:
                    return {
                        'returncode': -1,
                        'stdout': '',
                        'stderr': 'PHP process timeout'
                    }
                except Exception as e:
                    return {
                        'returncode': -1,
                        'stdout': '',
                        'stderr': str(e)
                    }
            
            # Rulează PHP AI în thread pool
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(self.executor, run_ai_php)
            
            # Curăță flag-ul
            try:
                os.remove('auto_monitoring_flag.tmp')
            except:
                pass
            
            if "BALANTA_INSUFICIENTA" in result['stdout']:
                logger.warning("Balanță insuficientă!")
                return 0, len(videos), 0
            
            if result['returncode'] == 0:
                # Citește rezultatele procesării AI
                try:
                    with open('processed_results.json', 'r', encoding='utf-8') as f:
                        processed_results = json.load(f)
                    
                    for result_item in processed_results:
                        if result_item.get('success', False):
                            success_count += 1
                            # Calculează comentarii AI generate
                            if 'ai_comments_used' in result_item:
                                ai_comments_generated += len(result_item['ai_comments_used'])
                            else:
                                ai_comments_generated += 5  # Default 5 per video
                        else:
                            fail_count += 1
                            
                    logger.info(f"Procesare AI completă: {success_count} succese, {fail_count} eșecuri, {ai_comments_generated} comentarii AI")
                            
                except FileNotFoundError:
                    logger.warning("Fișierul processed_results.json nu a fost generat")
                    fail_count = len(videos)
                except json.JSONDecodeError as e:
                    logger.error(f"Eroare la parsarea rezultatelor: {e}")
                    fail_count = len(videos)
            else:
                logger.error(f"Eroare PHP: {result['stderr']}")
                fail_count = len(videos)
                
        except Exception as e:
            logger.error(f"Eroare la procesarea videouri: {e}")
            fail_count = len(videos)
        
        return success_count, fail_count, ai_comments_generated
    
    async def stop_monitoring(self, context, chat_id):
        """Oprește monitorizarea"""
        if not self.is_running:
            await context.bot.send_message(chat_id, "❌ Monitorizarea nu este activă!")
            return
            
        self.is_running = False
        
        # Anulează task-ul dacă există
        if self.monitoring_task and not self.monitoring_task.done():
            self.monitoring_task.cancel()
            try:
                await self.monitoring_task
            except asyncio.CancelledError:
                pass
        
        await context.bot.send_message(
            chat_id,
            "⏹️ **Monitorizarea AI oprită!**\n\n⏳ Generez raportul final cu statistici AI...",
            parse_mode='Markdown'
        )
        
        await self._send_final_ai_report(context, chat_id)
    
    async def _send_final_ai_report(self, context, chat_id):
        """Trimite raportul final cu statistici AI"""
        try:
            session_data = self.current_session_data
            start_time = session_data['start_time']
            end_time = datetime.now()
            duration = end_time - start_time if start_time else timedelta()
            
            # Creează raportul cu statistici AI
            timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            report_content = f"""=== RAPORT MONITORIZARE AUTOMATĂ CU AI ===
Început: {start_time.strftime('%Y-%m-%d %H:%M:%S') if start_time else 'N/A'}
Sfârșit: {end_time.strftime('%Y-%m-%d %H:%M:%S')}
Durată efectivă: {str(duration).split('.')[0]}
Durată programată: {self.total_hours} ore

=== STATISTICI GENERALE ===
Videouri găsite: {len(session_data['videos_found'])}
Videouri procesate: {len(session_data['videos_processed'])}
Comenzi reușite: {session_data['successful_orders']}
Comenzi eșuate: {session_data['failed_orders']}
Rata de succes: {round((session_data['successful_orders']/(session_data['successful_orders']+session_data['failed_orders'])*100), 1) if (session_data['successful_orders']+session_data['failed_orders']) > 0 else 0}%
Rotații chei API: {session_data['api_key_rotations']}

=== STATISTICI AI ===
Total comentarii AI generate: {session_data['ai_comments_generated']}
Comentarii AI per video: 5 (contextuale)
Model AI folosit: GPT-3.5-turbo
Tip comentarii: Bazate pe titlul video
Keyword principal: Mevolaxy (integrat natural)

=== VIDEOURI PROCESATE CU AI ===
"""
            
            for i, video in enumerate(session_data['videos_processed'], 1):
                if isinstance(video, dict):
                    url = video.get('url', str(video))
                else:
                    url = str(video)
                report_content += f"{i}. {url} [5 comentarii AI generate]\n"
            
            # Salvează raportul
            report_filename = f"raport_monitorizare_ai_{timestamp}.txt"
            with open(report_filename, 'w', encoding='utf-8') as f:
                f.write(report_content)
            
            # Trimite raportul
            await context.bot.send_message(
                chat_id,
                f"✅ **Monitorizare AI completă!**\n\n"
                f"📊 **Rezumat:**\n"
                f"🎬 Videouri găsite: **{len(session_data['videos_found'])}**\n"
                f"💬 Comenzi reușite: **{session_data['successful_orders']}**\n"
                f"❌ Comenzi eșuate: **{session_data['failed_orders']}**\n"
                f"🤖 Comentarii AI generate: **{session_data['ai_comments_generated']}**\n"
                f"⏱️ Durată: **{str(duration).split('.')[0]}**\n\n"
                f"📋 Trimit raportul detaliat cu statistici AI...",
                parse_mode='Markdown'
            )
            
            # Trimite fișierul
            with open(report_filename, 'rb') as f:
                await context.bot.send_document(
                    chat_id=chat_id,
                    document=f,
                    filename=report_filename,
                    caption=f"📋 Raport complet monitorizare AI - {datetime.now().strftime('%d.%m.%Y %H:%M')}"
                )
                
        except Exception as e:
            logger.error(f"Eroare la generarea raportului: {e}")
            await context.bot.send_message(
                chat_id,
                f"❌ Eroare la generarea raportului: {str(e)[:200]}"
            )
    
    def cleanup(self):
        """Curăță resursele"""
        if self.executor:
            self.executor.shutdown(wait=False)

class YouTubeBotManager:
    def __init__(self):
        self.channels = load_channels_from_file('channel_ids.txt')
        self.user_states = {}
        self.processed_videos = []
        self.pending_extraction_hours = {}
        self.api_manager = YouTubeAPIManager(YOUTUBE_API_KEYS)
        self.comment_checker = CommentChecker(self.api_manager)
        self.monitoring_system = AutoMonitoringSystem(self, self.api_manager)

    def safe_read_json(self, filename):
        """Citește un fișier JSON cu gestionare sigură a encoding-ului"""
        try:
            with open(filename, 'r', encoding='utf-8') as f:
                return json.load(f)
        except UnicodeDecodeError:
            try:
                with open(filename, 'r', encoding='utf-8', errors='ignore') as f:
                    return json.load(f)
            except:
                try:
                    with open(filename, 'r', encoding='latin-1') as f:
                        return json.load(f)
                except:
                    logger.error(f"Nu s-a putut citi fișierul {filename}")
                    return None

    def safe_write_text(self, filename, content):
        """Scrie text într-un fișier cu gestionare sigură a encoding-ului"""
        try:
            clean_content = content.encode('utf-8', errors='ignore').decode('utf-8')
            with open(filename, 'w', encoding='utf-8') as f:
                f.write(clean_content)
            return True
        except Exception as e:
            logger.error(f"Eroare la scrierea fișierului {filename}: {e}")
            return False

    def clean_text(self, text):
        """Curăță textul de caractere problematice"""
        if not text:
            return ""
        try:
            if not isinstance(text, str):
                text = str(text)
            
            text = text.encode('utf-8', errors='ignore').decode('utf-8')
            import re
            text = re.sub(r'[\x00-\x1f\x7f-\x9f]', '', text)
            
            return text
        except:
            return "Text problematic (curățat)"

    async def show_menu(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Afișează meniul principal cu integrare AI"""
        keyboard = [
            [KeyboardButton("🚀 Pornește procesarea AI")],
            [KeyboardButton("🤖 Monitorizare automată AI")],
            [KeyboardButton("🔍 Verificare comentarii")],
            [KeyboardButton("⏹️ Oprește monitorizarea")],
            [KeyboardButton("📊 Status AI"), KeyboardButton("📋 Raport ultimul")]
        ]
        reply_markup = ReplyKeyboardMarkup(keyboard, resize_keyboard=True, one_time_keyboard=False)

        # Verifică statusul OpenAI
        ai_tester = AICommentTester(OPENAI_API_KEY)
        ai_status, ai_message = ai_tester.test_connection()
        ai_indicator = "✅" if ai_status else "❌"

        await update.message.reply_text(
            f"🤖 **Bot YouTube Comments Automation cu AI**\n\n"
            f"🔗 **Status OpenAI:** {ai_indicator} {ai_message}\n\n"
            f"Selectează o opțiune:\n"
            f"🚀 **Pornește procesarea AI** - Extrage videouri și generează comentarii cu AI\n"
            f"🤖 **Monitorizare automată AI** - Monitorizare continuă cu comentarii AI\n"
            f"🔍 **Verificare comentarii** - Caută comentarii cu keyword în videouri\n"
            f"⏹️ **Oprește monitorizarea** - Oprește monitorizarea automată\n"
            f"📊 **Status AI** - Vezi statusul sistemului și AI\n"
            f"📋 **Raport ultimul** - Descarcă ultimul raport\n\n"
            f"💡 **Nou:** Toate comentariile sunt generate automat de AI bazat pe titlul video!",
            reply_markup=reply_markup,
            parse_mode='Markdown'
        )

    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await self.show_menu(update, context)

    async def handle_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        text = update.message.text
        user_id = update.effective_user.id
        chat_id = update.message.chat_id

        if text == "🚀 Pornește procesarea AI":
            await self.start_ai_processing(update, context)
        elif text == "🤖 Monitorizare automată AI":
            await self.start_ai_auto_monitoring(update, context)
        elif text == "🔍 Verificare comentarii":
            await self.start_comment_check(update, context)
        elif text == "⏹️ Oprește monitorizarea":
            await self.monitoring_system.stop_monitoring(context, chat_id)
        elif text == "📊 Status AI":
            await self.show_ai_status(update, context)
        elif text == "📋 Raport ultimul":
            await self.show_last_report(update, context)
        elif user_id in self.user_states:
            if self.user_states[user_id] == "waiting_company_name":
                await self.process_company_name_input(update, context)
            elif self.user_states[user_id] == "waiting_hours":
                await self.process_hours_input(update, context)
            elif self.user_states[user_id] == "waiting_monitoring_hours":
                await self.process_monitoring_hours_input(update, context)
            elif self.user_states[user_id] == "waiting_keywords":
                await self.process_keywords_input(update, context)
        else:
            keyboard = [
                [KeyboardButton("🚀 Pornește procesarea AI")],
                [KeyboardButton("🤖 Monitorizare automată AI")],
                [KeyboardButton("🔍 Verificare comentarii")],
                [KeyboardButton("⏹️ Oprește monitorizarea")],
                [KeyboardButton("📊 Status AI"), KeyboardButton("📋 Raport ultimul")]
            ]
            reply_markup = ReplyKeyboardMarkup(keyboard, resize_keyboard=True, one_time_keyboard=False)
            
            await update.message.reply_text(
                "Nu am înțeles comanda. Te rog selectează o opțiune din meniu:",
                reply_markup=reply_markup
            )

    async def start_ai_processing(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Începe procesarea cu AI comments"""
        if self.monitoring_system.is_running:
            await update.message.reply_text(
                "**Monitorizarea automată este activă!**\n\n"
                "Te rog oprește mai întâi monitorizarea pentru a folosi procesarea manuală.",
                parse_mode='Markdown'
            )
            return
        
        # Verifică OpenAI
        ai_tester = AICommentTester(OPENAI_API_KEY)
        ai_status, ai_message = ai_tester.test_connection()
    
        if not ai_status:
            await update.message.reply_text(
                f"**OpenAI API nu este disponibil!**\n\n"
                f"Eroare: {ai_message}\n\n"
                f"Te rog verifică cheia OPENAI_API_KEY în environment variables.",
                parse_mode='Markdown'
            )
            return
        
        self.user_states[update.effective_user.id] = "waiting_company_name"
        await update.message.reply_text(
            "**🏢 Configurare Companie pentru AI**\n\n"
            "Te rog introdu numele companiei pentru care să generez comentarii:\n\n"
            "**Exemple:**\n"
            "• `Mevolaxy`\n"
            "• `Mevollaxy`\n"
            "• `CryptoBot`\n"
            "• `TradingAI`\n\n"
            "AI-ul va integra natural acest nume în comentariile contextuale.",
            parse_mode='Markdown'
        )
    async def process_company_name_input(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Procesează numele companiei"""
        company_name = update.message.text.strip()
        user_id = update.effective_user.id
    
        if len(company_name) < 2:
            await update.message.reply_text("❌ Numele companiei trebuie să aibă cel puțin 2 caractere.")
            return
    
        context.user_data['company_name'] = company_name
        self.user_states[user_id] = "waiting_hours"
    
        await update.message.reply_text(
            f"✅ **Companie setată: `{company_name}`**\n\n"
            f"Din câte ore să extrag videouri?\n"
            f"Introdu un număr între 1 și 24:\n\n"
            f"**Funcții AI activate:**\n"
            f"• Generare automată comentarii bazate pe titlu\n"
            f"• 5 comentarii unice per video cu `{company_name}`\n"
            f"• Integrare naturală și contextuală",
            parse_mode='Markdown'
        )
    async def start_ai_auto_monitoring(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Începe monitorizarea automată cu AI"""
        if self.monitoring_system.is_running:
            await update.message.reply_text(
                "**Monitorizarea este deja activă!**\n\n"
                "Folosește 'Oprește monitorizarea' pentru a o opri mai întâi.",
                parse_mode='Markdown'
            )
            return

        # Verifică OpenAI
        ai_tester = AICommentTester(OPENAI_API_KEY)
        ai_status, ai_message = ai_tester.test_connection()
        
        if not ai_status:
            await update.message.reply_text(
                f"**OpenAI API nu este disponibil!**\n\n"
                f"Eroare: {ai_message}\n\n"
                f"Monitorizarea va folosi comentarii de rezervă.",
                parse_mode='Markdown'
            )
            
        user_id = update.effective_user.id
        self.user_states[user_id] = "waiting_monitoring_hours"
        
        await update.message.reply_text(
            "**Configurare Monitorizare Automată cu AI**\n\n"
            "Pentru câte ore să ruleze monitorizarea automată?\n"
            "Introdu un număr între 1 și 12 ore:\n\n"
            "**Ce va face cu AI:**\n"
            "• La fiecare 10 minute: extrage videouri din ultimele 10 minute\n"
            "• Filtrează doar videoclipurile normale (nu shorts/live)\n"
            "• Generează automat 5 comentarii AI unice per video\n"
            "• Comentariile sunt contextuale bazate pe titlu\n"
            "• Plasează comentariile prin SMM API\n"
            "• Trimite raport la final",
            parse_mode='Markdown'
        )

    async def process_monitoring_hours_input(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Procesează input-ul pentru orele de monitorizare AI"""
        try:
            hours = int(update.message.text)
            if not 1 <= hours <= 12:
                await update.message.reply_text(
                    "❌ Te rog introdu un număr între 1 și 12 ore."
                )
                return

            user_id = update.effective_user.id
            chat_id = update.message.chat_id
            
            if user_id in self.user_states:
                del self.user_states[user_id]

            # Pornește monitorizarea cu AI
            await self.monitoring_system.start_monitoring(context, chat_id, hours)

        except ValueError:
            await update.message.reply_text(
                "❌ Te rog introdu un număr valid între 1 și 12."
            )

    async def show_ai_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Afișează statusul cu informații AI"""
        files_status = []

        check_files = [
            ('normal_videos.json', 'Videouri extrase'),
            ('processed_results.json', 'Rezultate procesare AI'),
            ('last_report.txt', 'Ultimul raport')
        ]

        for filename, description in check_files:
            if os.path.exists(filename):
                mod_time = datetime.fromtimestamp(os.path.getmtime(filename))
                files_status.append(f"✅ {description}: {mod_time.strftime('%d.%m %H:%M')}")
            else:
                files_status.append(f"❌ {description}: Nu există")

        # Testează OpenAI
        ai_tester = AICommentTester(OPENAI_API_KEY)
        ai_status, ai_message = ai_tester.test_connection()
        ai_indicator = "🟢" if ai_status else "🔴"

        monitoring_status = "🟢 Activă" if self.monitoring_system.is_running else "🔴 Oprită"
        
        status_text = f"**Status sistem cu AI:**\n\n" + "\n".join(files_status)
        status_text += f"\n\n**Monitorizare automată:** {monitoring_status}\n"
        status_text += f"**OpenAI API:** {ai_indicator} {ai_message}\n"
        status_text += f"**{self.api_manager.get_current_key_info()}**\n\n"
        status_text += f"**Generare comentarii:** {'AI automată' if ai_status else 'Fallback'}"
        
        await update.message.reply_text(status_text, parse_mode='Markdown')

    async def handle_document(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Gestionează fișierele încărcate pentru verificarea comentariilor"""
        user_id = update.effective_user.id
        
        if user_id in self.user_states and self.user_states[user_id] == "waiting_file":
            await self.process_uploaded_file(update, context)
        else:
            await update.message.reply_text(
                "Te rog selectează mai întâi opțiunea 'Verificare comentarii' din meniu."
            )

    async def start_comment_check(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Începe procesul de verificare comentarii"""
        user_id = update.effective_user.id
        self.user_states[user_id] = "waiting_keywords"
    
        await update.message.reply_text(
            "🔍 **Verificare Comentarii - Multiple Keywords**\n\n"
            "Te rog introdu cuvintele cheie pe care să le caut în comentarii.\n\n"
            "**Format:** Separă cuvintele cu SPAȚIU\n"
            "**Exemplu:** `mevolaxy mevstake cryptobot`\n\n"
            "Bot-ul va căuta comentarii care conțin **oricare** din aceste cuvinte.",
            parse_mode='Markdown'
        )

    async def process_keywords_input(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Procesează multiple keywords separate cu spațiu"""
        keywords_text = update.message.text.strip()
        user_id = update.effective_user.id
    
        if len(keywords_text) < 2:
            await update.message.reply_text("❌ Cuvintele cheie trebuie să aibă cel puțin 2 caractere.")
            return
    
        # Împarte cuvintele după spațiu și elimină spațiile goale
        keywords = [kw.strip() for kw in keywords_text.split() if kw.strip()]
    
        if not keywords:
            await update.message.reply_text("❌ Te rog introdu cel puțin un cuvânt cheie valid.")
            return
    
        context.user_data['keywords'] = keywords
        self.user_states[user_id] = "waiting_file"
    
        keywords_display = "`, `".join(keywords)
    
        await update.message.reply_text(
            f"✅ **Cuvinte cheie setate: `{keywords_display}`**\n\n"
            f"📁 Acum te rog trimite fișierul care conține linkurile video.\n\n"
            f"**Fișierul poate fi:**\n"
            f"• Raport generat anterior (.txt)\n"
            f"• Fișier cu linkuri YouTube\n"
            f"• Orice fișier text care conține URL-uri YouTube\n\n"
            f"Bot-ul va căuta comentarii care conțin **oricare** din cuvintele: `{keywords_display}`",
            parse_mode='Markdown'
        )

    async def process_uploaded_file(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Procesează fișierul încărcat și caută comentarii"""
        try:
            user_id = update.effective_user.id
            keyword = context.user_data.get('keyword', 'mevolaxy')
            
            file = await context.bot.get_file(update.message.document.file_id)
            file_content = await file.download_as_bytearray()
            
            try:
                content = file_content.decode('utf-8')
            except UnicodeDecodeError:
                content = file_content.decode('utf-8', errors='ignore')
            
            await update.message.reply_text(
                f"📄 **Fișier primit: `{update.message.document.file_name}`**\n\n"
                f"🔍 Caut URL-uri YouTube în fișier...",
                parse_mode='Markdown'
            )
            
            video_urls = self.comment_checker.extract_urls_from_file_content(content)
            
            if not video_urls:
                await update.message.reply_text(
                    "❌ Nu am găsit URL-uri YouTube valide în fișier.\n\n"
                    "Te rog verifică că fișierul conține linkuri în format:\n"
                    "• https://www.youtube.com/watch?v=...\n"
                    "• https://youtu.be/..."
                )
                if user_id in self.user_states:
                    del self.user_states[user_id]
                return
            
            await update.message.reply_text(
                f"✅ **Găsite {len(video_urls)} URL-uri video**\n\n"
                f"🔍 Încep căutarea comentariilor cu keyword-ul: `{keyword}`\n\n"
                f"📊 {self.api_manager.get_current_key_info()}\n\n"
                f"⏳ Acest proces poate dura câteva minute...\n"
                f"Te rog așteaptă...",
                parse_mode='Markdown'
            )
            
            results = self.comment_checker.process_videos_for_comments(video_urls, keyword)
            
            await self.generate_comment_report(update, context, results, keyword, len(video_urls))
            
            if user_id in self.user_states:
                del self.user_states[user_id]
                
        except Exception as e:
            error_msg = self.clean_text(str(e))
            await update.message.reply_text(f"❌ Eroare la procesarea fișierului: {error_msg}")
            
            user_id = update.effective_user.id
            if user_id in self.user_states:
                del self.user_states[user_id]

    async def generate_comment_report(self, update: Update, context: ContextTypes.DEFAULT_TYPE, results, keyword, total_videos):
        """Generează și trimite raportul pentru verificarea comentariilor"""
        try:
            timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            
            stats = results['stats']
            all_links = results['all_links']
            videos_with_comments = results['videos_with_comments']
            videos_without_comments = results['videos_without_comments']
            
            success_rate = (len(videos_with_comments) / stats['count_processed'] * 100) if stats['count_processed'] > 0 else 0
            
            links_content = f"=== LINKURI COMENTARII - {keyword.upper()} ===\n"
            links_content += f"Data: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            links_content += f"Keyword căutat: {keyword}\n"
            links_content += f"Total video-uri procesate: {total_videos}\n"
            links_content += f"Video-uri cu comentarii: {len(videos_with_comments)}\n"
            links_content += f"Total linkuri generate: {len(all_links)}\n"
            links_content += f"Rata de succes: {success_rate:.1f}%\n"
            links_content += f"API Key folosită: {self.api_manager.get_current_key_info()}\n\n"
            links_content += "=== LINKURI PENTRU COMENZI ===\n"
            
            for link in all_links:
                links_content += f"14187|{link}|30\n"
            
            links_filename = f"comentarii_{keyword}_{timestamp}.txt"
            
            if self.safe_write_text(links_filename, links_content):
                with open(links_filename, 'rb') as f:
                    await update.message.reply_document(
                        document=f,
                        filename=links_filename,
                        caption=f"🔗 Linkuri comentarii - {len(all_links)} găsite"
                    )
            
            detailed_report = f"=== RAPORT VERIFICARE COMENTARII ===\n"
            detailed_report += f"Data: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            detailed_report += f"Keyword căutat: {keyword}\n"
            detailed_report += f"Total video-uri în fișier: {total_videos}\n"
            detailed_report += f"API Key folosită: {self.api_manager.get_current_key_info()}\n\n"
            
            detailed_report += f"=== STATISTICI ===\n"
            detailed_report += f"🏆 Comentarii din 'Cele mai bune': {stats['count_popular']}\n"
            detailed_report += f"🆕 Comentarii din 'Cele mai noi': {stats['count_recent']}\n"
            detailed_report += f"❌ Video-uri fără comentarii: {stats['count_none']}\n"
            detailed_report += f"🔢 Video-uri procesate: {stats['count_processed']}\n"
            detailed_report += f"❌ URL-uri invalide: {stats['count_invalid']}\n"
            detailed_report += f"📊 Total linkuri generate: {len(all_links)}\n"
            detailed_report += f"🎥 Video-uri cu comentarii: {len(videos_with_comments)}\n"
            detailed_report += f"✅ Rata de succes: {success_rate:.1f}%\n\n"
            
            if videos_with_comments:
                detailed_report += f"=== VIDEO-URI CU COMENTARII GĂSITE ({len(videos_with_comments)}) ===\n"
                for video_url in videos_with_comments:
                    detailed_report += f"{video_url}\n"
                detailed_report += "\n"
            
            if videos_without_comments:
                detailed_report += f"=== VIDEO-URI FĂRĂ COMENTARII ({len(videos_without_comments)}) ===\n"
                for video_url in videos_without_comments:
                    detailed_report += f"{video_url}\n"
            
            detailed_filename = f"raport_comentarii_{keyword}_{timestamp}.txt"
            
            if self.safe_write_text(detailed_filename, detailed_report):
                with open(detailed_filename, 'rb') as f:
                    await update.message.reply_document(
                        document=f,
                        filename=detailed_filename,
                        caption=f"📋 Raport detaliat verificare comentarii"
                    )
            
            await update.message.reply_text(
                f"✅ **Verificare completă!**\n\n"
                f"📊 **Rezultate:**\n"
                f"• Video-uri procesate: **{stats['count_processed']}**\n"
                f"• Comentarii găsite: **{len(all_links)}**\n"
                f"• Video-uri cu succes: **{len(videos_with_comments)}**\n"
                f"• Rata de succes: **{success_rate:.1f}%**\n\n"
                f"🔍 Keyword: `{keyword}`\n"
                f"🔑 {self.api_manager.get_current_key_info()}\n"
                f"📁 Am trimis 2 fișiere:\n"
                f"• Linkuri pentru comenzi (format 14187|link|30)\n"
                f"• Raport detaliat cu statistici",
                parse_mode='Markdown'
            )
            
        except Exception as e:
            error_msg = self.clean_text(str(e))
            await update.message.reply_text(f"❌ Eroare la generarea raportului: {error_msg}")

    async def run_ai_php_processor_async(self, query, context: ContextTypes.DEFAULT_TYPE, hours: int):
        """Rulează PHP processor cu AI folosind ThreadPoolExecutor"""
        try:
            videos = self.safe_read_json('normal_videos.json')
            if not videos:
                await query.edit_message_text(
                    "❌ Fișierul cu videouri nu mai există. Te rog reîncepe extragerea."
                )
                return

            await query.edit_message_text("💬 **Verific balanța și testez AI pentru comentarii...**")

            # Definim funcția care va rula în thread separat
            def run_ai_php():
                try:
                    # Setează variabila de mediu pentru cheia OpenAI
                    env = os.environ.copy()
                    if OPENAI_API_KEY:
                        env['OPENAI_API_KEY'] = OPENAI_API_KEY
                    
                    # Rulează PHP-ul cu AI
                    result = subprocess.run([
                        'php', 'comment_processor_with_ai.php'  # Folosește versiunea cu AI
                    ], capture_output=True, text=True, timeout=600, 
                      encoding='utf-8', errors='ignore', env=env)
                    
                    return {
                        'returncode': result.returncode,
                        'stdout': result.stdout,
                        'stderr': result.stderr
                    }
                except subprocess.TimeoutExpired:
                    return {
                        'returncode': -1,
                        'stdout': '',
                        'stderr': 'Process timeout'
                    }
                except Exception as e:
                    return {
                        'returncode': -1,
                        'stdout': '',
                        'stderr': str(e)
                    }

            # Rulează în thread pool
            loop = asyncio.get_event_loop()
            php_result = await loop.run_in_executor(
                self.monitoring_system.executor, 
                run_ai_php
            )

            stdout_clean = self.clean_text(php_result['stdout'])
            stderr_clean = self.clean_text(php_result['stderr'])

            if "BALANTA_INSUFICIENTA" in stdout_clean:
                await query.edit_message_text(
                    "💳 **Balanță insuficientă!**\n\n"
                    "❌ Nu ai suficiente credite în contul SMM pentru a plasa toate comenzile.\n\n"
                    "Te rog reîncarcă contul și încearcă din nou.",
                    parse_mode='Markdown'
                )
                return

            if php_result['returncode'] != 0:
                await query.edit_message_text(
                    f"❌ **Eroare la plasarea comenzilor AI:**\n\n"
                    f"```\n{stderr_clean[:500]}```",
                    parse_mode='Markdown'
                )
                return

            await self.generate_ai_report(query, context, hours, videos)

        except Exception as e:
            error_msg = self.clean_text(str(e))
            await query.edit_message_text(f"❌ Eroare neașteptată: {error_msg}")

    async def generate_ai_report(self, query, context: ContextTypes.DEFAULT_TYPE, hours: int, videos: list):
        """Generează raport cu informații AI"""
        user_id = query.from_user.id
        timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        
        processed_results = self.safe_read_json('processed_results.json') or []

        successful_orders = sum(1 for result in processed_results if result.get('success', False))

        # Calculează comentarii AI generate
        ai_comments_generated = successful_orders * 5

        report_content = f"""=== RAPORT PROCESARE YOUTUBE COMMENTS CU AI ===
Data: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
Ore verificate: ultimele {hours} ore
Videouri găsite: {len(videos)}
Comenzi plasate cu succes: {successful_orders}/{len(videos)}
Comentarii AI generate: {ai_comments_generated}
API Key folosită: {self.api_manager.get_current_key_info()}
Generator: OpenAI GPT-3.5-turbo pentru comentarii contextuale

=== LINKURI PROCESATE CU AI ===
"""
        for video in videos:
            if isinstance(video, dict):
                url = video.get('url', video)
            else:
                url = video
            
            url = self.clean_text(str(url))
            
            status = "❌ Eșuat"
            ai_comments_info = ""
            for result in processed_results:
                if result.get('video_url') == url and result.get('success', False):
                    order_id = self.clean_text(str(result.get('order_id', 'N/A')))
                    status = f"✅ Succes (ID: {order_id})"
                    # Adaugă informații despre comentariile AI
                    if 'ai_comments_used' in result:
                        ai_comments_info = f" - {len(result['ai_comments_used'])} comentarii AI"
                    break
            
            report_content += f"'{url}', - {status}{ai_comments_info}\n"

        # Adaugă statistici AI
        report_content += f"""

=== STATISTICI AI ===
Total comentarii generate de AI: {ai_comments_generated}
Comentarii per video: 5 (toate generate contextual)
Model AI folosit: GPT-3.5-turbo
Tipul comentariilor: Contextuale bazate pe titlul video
Keyword principal: Mevolaxy (integrat natural)
"""
            
        report_filename = f"raport_ai_complet_{timestamp}.txt"
        
        if self.safe_write_text(report_filename, report_content):
            self.safe_write_text('last_report.txt', report_content)
        else:
            await query.edit_message_text("❌ Eroare la crearea raportului.")
            return

        if user_id in self.pending_extraction_hours:
            del self.pending_extraction_hours[user_id]

        await query.edit_message_text(
            f"✅ **Procesare AI completă!**\n\n"
            f"📊 **Statistici:**\n"
            f"• Videouri găsite: **{len(videos)}**\n"
            f"• Comenzi reușite: **{successful_orders}**\n"
            f"• Comentarii AI: **{ai_comments_generated}**\n"
            f"• Rata de succes: **{round((successful_orders/len(videos))*100, 1) if videos else 0}%**\n"
            f"• Timp verificat: **{hours} ore**\n"
            f"• {self.api_manager.get_current_key_info()}\n\n"
            f"📋 Trimit raportul AI complet...",
            parse_mode='Markdown'
        )

        try:
            with open(report_filename, 'rb') as f:
                await context.bot.send_document(
                    chat_id=query.message.chat_id,
                    document=f,
                    filename=report_filename,
                    caption=f"📋 Raport AI complet - {datetime.now().strftime('%d.%m.%Y %H:%M')}"
                )
        except Exception as e:
            error_msg = self.clean_text(str(e))
            await context.bot.send_message(
                chat_id=query.message.chat_id,
                text=f"❌ Eroare la trimiterea raportului: {error_msg}"
            )

    async def start_processing(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Redirecționează către procesarea AI"""
        await self.start_ai_processing(update, context)

    async def start_auto_monitoring(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Redirecționează către monitorizarea AI"""
        await self.start_ai_auto_monitoring(update, context)

    async def show_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Redirecționează către status AI"""
        await self.show_ai_status(update, context)

    async def show_last_report(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            with open('last_report.txt', 'rb') as f:
                await update.message.reply_document(
                    document=f,
                    filename='ultimul_raport_ai.txt',
                    caption="📋 Ultimul raport generat cu AI"
                )
        except FileNotFoundError:
            await update.message.reply_text("❌ Nu există niciun raport generat încă.")

    async def handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        user_id = query.from_user.id
        
        await query.answer()
        
        if query.data == "continue_ai_ordering":
            hours = self.pending_extraction_hours.get(user_id, 6)
            await query.edit_message_text(
                "💬 **Încep plasarea comenzilor cu AI...**\n\n"
                "Te rog așteaptă...",
                parse_mode='Markdown'
            )
            await self.run_ai_php_processor_async(query, context, hours)
            
        elif query.data == "stop_processing":
            if user_id in self.pending_extraction_hours:
                del self.pending_extraction_hours[user_id]
            await query.edit_message_text(
                "⏹️ **Procesul a fost oprit**\n\n"
                "Videoclipurile au fost extrase dar nu s-au plasat comenzi.\n"
                "Poți folosi linkurile din fișierul trimis.",
                parse_mode='Markdown'
            )

    async def process_hours_input(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            hours = int(update.message.text)
            if not 1 <= hours <= 24:
                await update.message.reply_text("❌ Te rog introdu un număr între 1 și 24.")
                return

            user_id = update.effective_user.id
            if user_id in self.user_states:
                del self.user_states[user_id]
            
            self.pending_extraction_hours[user_id] = hours

            await update.message.reply_text(
                f"🔄 **Extragere începută cu AI!**\n\n"
                f"⏰ Extrag videouri din ultimele {hours} ore...\n"
                f"📥 Voi filtra doar videouri normale...\n"
                f"🔑 {self.api_manager.get_current_key_info()}\n"
                f"🤖 Comentarii vor fi generate automat de AI\n\n"
                f"Te rog așteaptă...",
                parse_mode='Markdown'
            )

            await self.run_extraction_only(update, context, hours)

        except ValueError:
            await update.message.reply_text("❌ Te rog introdu un număr valid.")

    async def run_extraction_only(self, update: Update, context: ContextTypes.DEFAULT_TYPE, hours: int):
        """Rulează extragerea folosind ThreadPoolExecutor"""
        try:
            await update.message.reply_text("📥 **Extrag videouri din YouTube...**")

            self.cleanup_files()

            # Definim funcția care va rula în thread separat
            def run_extractor():
                try:
                    result = subprocess.run([
                        'python3', 'youtube_extractor.py', str(hours)
                    ], capture_output=True, text=True, timeout=300, encoding='utf-8', errors='ignore')
                    
                    return {
                        'returncode': result.returncode,
                        'stdout': result.stdout,
                        'stderr': result.stderr
                    }
                except subprocess.TimeoutExpired:
                    return {
                        'returncode': -1,
                        'stdout': '',
                        'stderr': 'Process timeout'
                    }
                except Exception as e:
                    return {
                        'returncode': -1,
                        'stdout': '',
                        'stderr': str(e)
                    }

            # Rulează în thread pool
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(
                self.monitoring_system.executor, 
                run_extractor
            )

            if result['returncode'] != 0:
                error_msg = self.clean_text(result['stderr'])
                await update.message.reply_text(f"❌ Eroare la extragerea videouri: {error_msg}")
                return

            videos = self.safe_read_json('normal_videos.json')
            if not videos:
                await update.message.reply_text("ℹ️ Nu au fost găsite videouri normale în perioada specificată.")
                return

            await update.message.reply_text(f"✅ **Extragere completă!**\n\n📊 **{len(videos)} videouri găsite!**")

            await self.create_and_send_ai_links_file(update, context, videos, hours)

        except Exception as e:
            error_msg = self.clean_text(str(e))
            await update.message.reply_text(f"❌ Eroare neașteptată: {error_msg}")

    def cleanup_files(self):
        """Curăță fișierele problematice înainte de procesare"""
        files_to_clean = [
            'normal_videos.json',
            'processed_results.json',
            'all_categorized_videos.json',
            'extraction_stats.json'
        ]
        
        for filename in files_to_clean:
            if os.path.exists(filename):
                try:
                    os.remove(filename)
                    logger.info(f"Fișier curățat: {filename}")
                except:
                    pass

    async def create_and_send_ai_links_file(self, update: Update, context: ContextTypes.DEFAULT_TYPE, videos: list, hours: int):
        try:
            timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            links_filename = f"linkuri_extrase_ai_{timestamp}.txt"
            
            file_content = f"""=== LINKURI VIDEOURI PENTRU AI COMMENTS ===
Data: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
Ore verificate: ultimele {hours} ore
Total videouri găsite: {len(videos)}
API Key folosită: {self.api_manager.get_current_key_info()}
Generator comentarii: OpenAI GPT-3.5-turbo

=== INFORMAȚII AI ===
Comentarii per video: 5 (generate automat)
Tip comentarii: Contextuale bazate pe titlul video
Keyword principal: Mevolaxy (integrat natural)
Model AI: GPT-3.5-turbo cu temperature 0.8

=== LISTA LINKURILOR ===
"""
            for video in videos:
                if isinstance(video, dict):
                    url = video.get('url', video)
                    url = self.clean_text(str(url))
                else:
                    url = self.clean_text(str(video))
                file_content += f"'{url}',\n"
                
            if self.safe_write_text(links_filename, file_content):
                with open(links_filename, 'rb') as f:
                    await update.message.reply_document(
                        document=f,
                        filename=links_filename,
                        caption=f"📋 Linkuri pentru AI comments - {len(videos)} videouri"
                    )
            else:
                await update.message.reply_text("❌ Eroare la crearea fișierului cu linkuri.")
                return

            keyboard = [
                [InlineKeyboardButton("✅ DA, plasează comenzi AI", callback_data="continue_ai_ordering")],
                [InlineKeyboardButton("❌ NU, oprește aici", callback_data="stop_processing")]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)

            # Verifică statusul OpenAI
            ai_tester = AICommentTester(OPENAI_API_KEY)
            ai_status, ai_message = ai_tester.test_connection()
            ai_indicator = "✅" if ai_status else "⚠️"

            await update.message.reply_text(
                f"🤔 **Vrei să continui cu plasarea comenzilor AI?**\n\n"
                f"📊 **Detalii:**\n"
                f"• Videouri găsite: **{len(videos)}**\n"
                f"• Comentarii per video: **5 (AI generate)**\n"
                f"• Total comentarii de plasat: **{len(videos) * 5}**\n"
                f"• Generator AI: {ai_indicator} {ai_message}\n\n"
                f"⚠️ **Atenție:** Acest lucru va costa credite din contul tău SMM.\n\n"
                f"🤖 **Nou:** Toate comentariile vor fi generate automat de AI bazat pe titlul fiecărui video!",
                reply_markup=reply_markup,
                parse_mode='Markdown'
            )

        except Exception as e:
            error_msg = self.clean_text(str(e))
            await update.message.reply_text(f"❌ Eroare la crearea fișierului: {error_msg}")

    def __del__(self):
        """Destructor pentru curățarea resurselor"""
        try:
            if hasattr(self, 'monitoring_system'):
                self.monitoring_system.cleanup()
        except:
            pass


def main():
    if not BOT_TOKEN:
        print("❌ EROARE: Token bot nu este setat în Environment Variables!")
        return

    if not OPENAI_API_KEY:
        print("⚠️ ATENȚIE: OPENAI_API_KEY nu este setată în Environment Variables!")
        print("Bot-ul va folosi comentarii de rezervă în loc de AI.")
    else:
        print("✅ OpenAI API key configurată - generare AI activă")

    bot_manager = YouTubeBotManager()

    application = Application.builder().token(BOT_TOKEN).build()

    application.add_handler(CommandHandler("start", bot_manager.start))
    application.add_handler(CommandHandler("menu", bot_manager.show_menu))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, bot_manager.handle_message))
    application.add_handler(MessageHandler(filters.Document.ALL, bot_manager.handle_document))
    application.add_handler(CallbackQueryHandler(bot_manager.handle_callback))

    print("🤖 Bot pornit cu integrare OpenAI pentru comentarii! Apasă Ctrl+C pentru a opri.")
    print(f"🔑 {len(YOUTUBE_API_KEYS)} chei API YouTube configurate pentru rotație")
    print(f"🤖 OpenAI: {'✅ Configurată' if OPENAI_API_KEY else '❌ Nu este configurată'}")
    
    try:
        application.run_polling(allowed_updates=Update.ALL_TYPES)
    except KeyboardInterrupt:
        print("\n⏹️ Bot oprit de utilizator")
    finally:
        # Curăță resursele
        try:
            bot_manager.monitoring_system.cleanup()
        except:
            pass

if __name__ == '__main__':
    main()