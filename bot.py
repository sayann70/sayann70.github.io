import asyncio
import os
import telebot
from dotenv import load_dotenv
from telebot.async_telebot import AsyncTeleBot
from github import Github, InputGitTreeElement
from PIL import Image
from PIL.ExifTags import GPSTAGS
from geopy.geocoders import Nominatim, Photon
import io
import json
import logging
import base64
import time
import random
from datetime import datetime

load_dotenv()

# CONFIGURATION
TELEGRAM_TOKEN = os.getenv('TELEGRAM_TOKEN')
GITHUB_TOKEN = os.getenv('GITHUB_TOKEN')
ALLOWED_USER_IDS = [int(uid.strip()) for uid in os.getenv('ALLOWED_USER_IDS', '').split(',') if uid.strip()]
TELEGRAM_CHANNEL_ID = os.getenv('TELEGRAM_CHANNEL_ID')

# GITHUB REPO CONFIG
REPO_NAME = 'sayann70/sayann70.github.io'
BRANCH_NAME = 'main'
IMAGE_PATH = 'assets/photography/'
JSON_PATH = 'gallery-data.json'


# LOGGING CONFIGURATION 
logging.basicConfig(
    level=logging.DEBUG, 
    format='%(asctime)s - %(levelname)s - [%(funcName)s] - %(message)s'
)
logger = logging.getLogger(__name__)

# Reduce noise from third-party libraries
logging.getLogger("urllib3").setLevel(logging.WARNING)
logging.getLogger("github").setLevel(logging.WARNING)

try:
    bot = AsyncTeleBot(TELEGRAM_TOKEN)
    g = Github(GITHUB_TOKEN)
    repo = g.get_repo(REPO_NAME)

    ua_suffix = random.randint(1000, 9999)
    geo_nominatim = Nominatim(user_agent=f"sayan_bot_primary_{ua_suffix}")
    geo_photon = Photon(user_agent=f"sayan_bot_backup_{ua_suffix}")

    user_states = {}
    logger.info("Bot initialized successfully.")
except Exception as e:
    logger.critical(f"Failed to initialize bot: {e}")
    exit(1)

def auth_required(func):
    async def wrapper(message, *args, **kwargs):
        if message.from_user.id not in ALLOWED_USER_IDS:
            logger.warning(f"Unauthorized access attempt from User ID: {message.from_user.id}")
            await bot.reply_to(message, "Access Denied.")
            return
        return await func(message, *args, **kwargs)
    return wrapper

def get_decimal_from_dms(dms, ref):
    try:
        degrees, minutes, seconds = float(dms[0]), float(dms[1]), float(dms[2])
        decimal = degrees + (minutes / 60.0) + (seconds / 3600.0)
        if ref in ['S', 'W']:
            decimal = -decimal
        return decimal
    except Exception as e:
        logger.error(f"Error converting DMS: {e}")
        return 0.0

def get_coordinates(image):
    logger.debug("Attempting to extract EXIF coordinates...")
    try:
        exif_data = image._getexif()
        if not exif_data: 
            logger.debug("No EXIF data found in image.")
            return None
        
        gps_info = exif_data.get(34853)
        if not gps_info: 
            logger.debug("No GPS tags found in EXIF data.")
            return None

        gps_data = {GPSTAGS.get(t, t): value for t, value in gps_info.items()}

        if 'GPSLatitude' in gps_data and 'GPSLongitude' in gps_data:
            lat = get_decimal_from_dms(gps_data['GPSLatitude'], gps_data['GPSLatitudeRef'])
            lon = get_decimal_from_dms(gps_data['GPSLongitude'], gps_data['GPSLongitudeRef'])
            logger.debug(f"Coordinates found: {lat}, {lon}")
            return (lat, lon)
    except Exception as e:
        logger.error(f"Error parsing GPS data: {e}")
    return None

def resolve_location_sync(lat, lon):
    coords_str = f"{lat}, {lon}"
    logger.debug(f"Resolving location for coordinates: {coords_str}")
    
    try:
        time.sleep(1) 
        location = geo_nominatim.reverse(coords_str, language='en', timeout=10)
        if location:
            address = location.raw.get('address', {})
            city = address.get('city') or address.get('town') or address.get('village') or address.get('county')
            country = address.get('country')
            if city and country: return f"{city}, {country}"
            if country: return country
    except Exception as e:
        logger.warning(f"Nominatim lookup failed: {e}")

    try:
        time.sleep(0.5)
        location = geo_photon.reverse(coords_str, language='en', timeout=10)
        if location:
            data = location.raw.get('properties', location.raw)
            city = data.get('city') or data.get('town') or data.get('village') or data.get('state')
            country = data.get('country')
            if city and country: return f"{city}, {country}"
            if country: return country
    except Exception as e:
        logger.warning(f"Photon lookup failed: {e}")

    return f"{lat:.2f}, {lon:.2f}"

def optimize_image_sync(file_data: bytes, max_dimension: int = 2400, quality: int = 85) -> bytes:
    logger.debug("Starting image optimization...")
    try:
        image = Image.open(io.BytesIO(file_data))
        if image.mode != 'RGB':
            image = image.convert('RGB')

        if max(image.size) > max_dimension:
            image.thumbnail((max_dimension, max_dimension), Image.LANCZOS)
            logger.debug(f"Image resized to {image.size}")

        output = io.BytesIO()
        image.save(output, format='JPEG', quality=quality, optimize=True, progressive=True, subsampling=2)
        logger.debug("Image optimization complete.")
        return output.getvalue()
    except Exception as e:
        logger.error(f"Image optimization failed: {e}")
        return file_data

async def update_progress(message, percent, text):
    bar_length = 10
    filled_length = int(bar_length * percent // 100)
    bar = '█' * filled_length + '░' * (bar_length - filled_length)
    try:
        await bot.edit_message_text(
            f"Status: {text}\n[{bar}] {percent}%",
            message.chat.id,
            message.message_id
        )
    except Exception:
        pass


@bot.message_handler(commands=['start'])
@auth_required
async def send_welcome(message):
    logger.info(f"Received /start command from User ID: {message.from_user.id}")
    await bot.reply_to(message, "Authenticated.\nSend a photo as a file to begin.\nType /cancel to abort an upload.")


@bot.message_handler(commands=['cancel'])
@auth_required
async def cancel_upload(message):
    logger.info(f"Received /cancel command from User ID: {message.from_user.id}")
    chat_id = message.chat.id
    if chat_id in user_states:
        del user_states[chat_id]
        logger.debug(f"Cleared state for chat_id: {chat_id}")
        await bot.reply_to(message, "Operation Cancelled.\nThe uploaded image has been discarded.")
    else:
        logger.debug(f"Cancel requested but no active state for chat_id: {chat_id}")
        await bot.reply_to(message, "Nothing to cancel. Send a photo to start.")


@bot.message_handler(content_types=['document'])
@auth_required
async def handle_docs(message):
    logger.info(f"Received a document from User ID: {message.from_user.id}")
    try:
        if not message.document.mime_type.startswith('image/'):
            logger.warning("Document rejected: Not an image.")
            return await bot.reply_to(message, "Please send an image file (JPG/PNG).")

        status_msg = await bot.reply_to(message, "Analyzing metadata...")

        logger.debug(f"Downloading file_id: {message.document.file_id}")
        file_info = await bot.get_file(message.document.file_id)
        downloaded_file = await bot.download_file(file_info.file_path)

        image = Image.open(io.BytesIO(downloaded_file))
        coords = get_coordinates(image)

        if coords:
            location_name = await asyncio.to_thread(resolve_location_sync, coords[0], coords[1])
            loc_msg = f"Detected Location: {location_name}"
        else:
            location_name = "Unknown Location"
            loc_msg = "No GPS Found. Check if Location was ON or metadata was stripped."

        filename = f"img_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg"

        try:
            await bot.edit_message_text("Optimizing image for web...", message.chat.id, status_msg.message_id)
        except Exception:
            pass
            
        optimized_file = await asyncio.to_thread(optimize_image_sync, downloaded_file)

        logger.debug(f"Saving state for chat_id: {message.chat.id} and awaiting caption.")
        user_states[message.chat.id] = {
            'file_data': optimized_file,
            'filename': filename,
            'location': location_name,
            'awaiting_caption': True
        }

        await bot.delete_message(message.chat.id, status_msg.message_id)
        await bot.send_message(message.chat.id, f"{loc_msg}\n\nReply with a caption to publish:\n(or /cancel to abort)")

    except Exception as e:
        logger.error(f"Error processing image document: {e}", exc_info=True)
        await bot.reply_to(message, f"Error: {e}")


@bot.message_handler(func=lambda m: m.chat.id in user_states and user_states[m.chat.id].get('awaiting_caption'))
@auth_required
async def process_upload(message):
    logger.info(f"Received caption text from User ID: {message.from_user.id}")
    chat_id = message.chat.id

    if message.text and message.text.lower() == '/cancel':
        return await cancel_upload(message)

    data = user_states[chat_id]
    data['awaiting_caption'] = False  
    caption = message.text

    progress_msg = await bot.send_message(chat_id, "Status: Preparing Files...\n[░░░░░░░░░░] 0%")

    try:
        await update_progress(progress_msg, 20, "Fetching Repo Data...")
        logger.debug("Starting GitHub sync operations...")

        def github_sync_operations():
            ref = repo.get_git_ref(f'heads/{BRANCH_NAME}')
            master_sha = ref.object.sha
            base_tree = repo.get_git_tree(master_sha)

            try:
                file_content = repo.get_contents(JSON_PATH, ref=BRANCH_NAME)
                json_data = json.loads(file_content.decoded_content.decode())
            except Exception:
                logger.warning("Could not parse existing JSON, creating new list.")
                json_data = []

            img_full_url = f"{IMAGE_PATH}{data['filename']}"
            upload_time = datetime.now().strftime("UPLOADED: %H:%M %d.%m.%y")

            new_entry = {
                "id": len(json_data) + 1,
                "url": img_full_url,
                "title": caption,
                "location": data['location'],
                "timestamp": upload_time,
                "category": "Random",
                "color": "text-yellow-400"
            }
            json_data.insert(0, new_entry)
            json_string = json.dumps(json_data, indent=4)

            image_base64 = base64.b64encode(data['file_data']).decode('utf-8')
            image_blob = repo.create_git_blob(image_base64, "base64")

            element_list = [
                InputGitTreeElement(
                    path=f"{IMAGE_PATH}{data['filename']}",
                    mode='100644',
                    type='blob',
                    sha=image_blob.sha
                ),
                InputGitTreeElement(
                    path=JSON_PATH,
                    mode='100644',
                    type='blob',
                    content=json_string
                )
            ]

            tree = repo.create_git_tree(element_list, base_tree)
            parent = repo.get_git_commit(master_sha)
            commit = repo.create_git_commit("[Automated] Add Photo & Update Gallery Data", tree, [parent])
            ref.edit(commit.sha)
            return commit, upload_time

        await update_progress(progress_msg, 50, "Building Git Tree...")
        commit, upload_time = await asyncio.to_thread(github_sync_operations)

        logger.info(f"Successfully pushed commit to GitHub: {commit.html_url}")
        await update_progress(progress_msg, 100, "Deployment Triggered!")

        if TELEGRAM_CHANNEL_ID:
            try:
                await bot.send_photo(TELEGRAM_CHANNEL_ID, io.BytesIO(data['file_data']), caption=caption)
                logger.info(f"Photo posted to channel: {TELEGRAM_CHANNEL_ID}")
            except Exception as e:
                logger.warning(f"Failed to post to channel: {e}")

        del user_states[chat_id]

        success_text = (
            f"✅ Published!\n\n"
            f"📝 Title: {caption}\n"
            f"🌍 Location: {data['location']}\n"
            f"⌚ Time: {upload_time}\n\n"
            f"🚀 Site is rebuilding... check in ~60s."
        )

        keyboard = telebot.types.InlineKeyboardMarkup()
        keyboard.add(telebot.types.InlineKeyboardButton("🔗 View Commit", url=commit.html_url))

        await bot.edit_message_text(success_text, chat_id, progress_msg.message_id, reply_markup=keyboard)

    except Exception as e:
        logger.error(f"GitHub Upload failed: {e}", exc_info=True)
        await bot.edit_message_text(f"Upload Failed:\n{str(e)}", chat_id, progress_msg.message_id)
        if chat_id in user_states:
            del user_states[chat_id]

if __name__ == "__main__":
    logger.info("Bot is starting polling...")
    asyncio.run(bot.polling(non_stop=True, request_timeout=90))