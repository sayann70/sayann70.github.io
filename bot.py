import telebot
from github import Github, InputGitTreeElement
from PIL import Image
from PIL.ExifTags import TAGS, GPSTAGS
from geopy.geocoders import Nominatim, Photon
from geopy.exc import GeocoderTimedOut, GeocoderServiceError
import io
import json
import logging
import base64
import time
import random
from datetime import datetime

# --- CONFIGURATION ---
TELEGRAM_TOKEN = 'TELEGRAM_BOT_TOKEN'
GITHUB_TOKEN = 'GITHUB_TOKEN'

REPO_NAME = 'sayann70/sayann70.github.io'
BRANCH_NAME = 'main'
IMAGE_PATH = 'assets/photography/'
JSON_PATH = 'gallery-data.json'
WEBSITE_URL = 'https://raw.githubusercontent.com/sayann70/sayann70.github.io/main/'

ALLOWED_USER_IDS = [123456789]  

# LOGGING SETUP
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)

# INITIALIZATION
try:
    bot = telebot.TeleBot(TELEGRAM_TOKEN)
    g = Github(GITHUB_TOKEN)
    repo = g.get_repo(REPO_NAME)

    # Initialize BOTH geocoders
    ua_suffix = random.randint(1000, 9999)
    geo_nominatim = Nominatim(user_agent=f"sayan_bot_primary_{ua_suffix}")
    geo_photon = Photon(user_agent=f"sayan_bot_backup_{ua_suffix}")

    user_states = {}
    logger.info("✅ Bot initialized successfully.")
except Exception as e:
    logger.critical(f"❌ Failed to initialize bot: {e}")
    exit(1)

# AUTH DECORATOR
def auth_required(func):
    def wrapper(message, *args, **kwargs):
        user_id = message.from_user.id
        if user_id not in ALLOWED_USER_IDS:
            logger.warning(f"⛔ Unauthorized access attempt from User ID: {user_id}")
            bot.reply_to(message, "⛔ **Access Denied.**")
            return
        return func(message, *args, **kwargs)
    return wrapper

# GPS HELPER FUNCTIONS
def get_decimal_from_dms(dms, ref):
    try:
        degrees = float(dms[0])
        minutes = float(dms[1])
        seconds = float(dms[2])
        decimal = degrees + (minutes / 60.0) + (seconds / 3600.0)
        if ref in ['S', 'W']:
            decimal = -decimal
        return decimal
    except Exception as e:
        logger.error(f"Error converting DMS to decimal: {e}")
        return 0.0

def get_coordinates(image):
    try:
        exif_data = image._getexif()
        if not exif_data:
            return None

        gps_info = exif_data.get(34853)
        if not gps_info:
            return None

        gps_data = {}
        for t, value in gps_info.items():
            sub_decoded = GPSTAGS.get(t, t)
            gps_data[sub_decoded] = value

        if 'GPSLatitude' in gps_data and 'GPSLongitude' in gps_data:
            lat = get_decimal_from_dms(gps_data['GPSLatitude'], gps_data['GPSLatitudeRef'])
            lon = get_decimal_from_dms(gps_data['GPSLongitude'], gps_data['GPSLongitudeRef'])
            logger.info(f"GPS Raw Found: Lat {lat}, Lon {lon}")
            return (lat, lon)
    except Exception as e:
        logger.error(f"Error parsing GPS data: {e}")
    return None

def resolve_location(lat, lon):
    """Tries Nominatim first, falls back to Photon."""
    coords_str = f"{lat}, {lon}"

    # ATTEMPT 1: Nominatim (High Precision)
    try:
        time.sleep(1) # Respect API limits
        location = geo_nominatim.reverse(coords_str, language='en', timeout=10)
        if location:
            address = location.raw.get('address', {})
            city = address.get('city') or address.get('town') or address.get('village') or address.get('county')
            country = address.get('country')
            if city and country:
                logger.info(f"Nominatim found: {city}, {country}")
                return f"{city}, {country}"
            if country:
                return country
    except Exception as e:
        logger.warning(f"Nominatim failed ({e}), trying fallback...")

    # ATTEMPT 2: Photon (Backup)
    try:
        time.sleep(0.5)
        location = geo_photon.reverse(coords_str, language='en', timeout=10)
        if location:
            data = location.raw.get('properties', location.raw)

            city = data.get('city') or data.get('town') or data.get('village') or data.get('state')
            country = data.get('country')

            if city and country:
                logger.info(f"Photon found: {city}, {country}")
                return f"{city}, {country}"
            if country:
                return country
    except Exception as e:
        logger.error(f"Photon failed: {e}")

    # Fallback if both fail but we have coords
    return f"{lat:.2f}, {lon:.2f}"

def optimize_image(file_data: bytes, max_dimension: int = 2400, quality: int = 85) -> bytes:
    """
    Optimizes an image for web use while preserving visual quality.
    - Caps max resolution at `max_dimension` px on the longest side
    - Strips all EXIF/metadata (already extracted before this point)
    - Saves as progressive JPEG with smart compression
    """
    try:
        image = Image.open(io.BytesIO(file_data))

        # Convert to RGB (handles RGBA PNGs, CMYK, etc.)
        if image.mode != 'RGB':
            image = image.convert('RGB')

        # Resize only if larger than max_dimension, preserving aspect ratio
        original_size = image.size
        if max(image.size) > max_dimension:
            image.thumbnail((max_dimension, max_dimension), Image.LANCZOS)
            logger.info(f"🖼️  Resized: {original_size} → {image.size}")
        else:
            logger.info(f"🖼️  Size OK ({image.size}), skipping resize.")

        output = io.BytesIO()
        image.save(
            output,
            format='JPEG',
            quality=quality,    # 85 = visually lossless sweet spot
            optimize=True,      # Extra Huffman encoding pass for smaller file
            progressive=True,   # Progressive JPEG for faster perceived load
            subsampling=2       # 4:2:0 chroma subsampling — standard for web photos
        )

        optimized_bytes = output.getvalue()

        original_kb = len(file_data) / 1024
        optimized_kb = len(optimized_bytes) / 1024
        saved_pct = (1 - optimized_kb / original_kb) * 100
        logger.info(f"✅ Optimized: {original_kb:.1f} KB → {optimized_kb:.1f} KB ({saved_pct:.1f}% saved)")

        return optimized_bytes

    except Exception as e:
        logger.error(f"Image optimization failed, using original: {e}")
        return file_data  # Safe fallback — never block the upload


def update_progress(message, percent, text):
    bar_length = 10
    filled_length = int(bar_length * percent // 100)
    bar = '█' * filled_length + '░' * (bar_length - filled_length)
    try:
        bot.edit_message_text(
            f"**Status:** {text}\n`[{bar}] {percent}%`",
            message.chat.id,
            message.message_id,
            parse_mode='Markdown'
        )
    except Exception as e:
        logger.debug(f"Skipping frame: {e}")

# BOT HANDLERS

@bot.message_handler(commands=['start'])
@auth_required
def send_welcome(message):
    logger.info(f"User {message.from_user.id} started the bot.")
    bot.reply_to(message, "*Hey,how is your day going?*\n\nAuthenticated ✅\nSend me a photo (as a **FILE**) to begin.\n\nType /cancel to abort an upload.")

@bot.message_handler(commands=['cancel'])
@auth_required
def cancel_upload(message):
    chat_id = message.chat.id
    if chat_id in user_states:
        del user_states[chat_id]
        logger.info(f"User {chat_id} cancelled the operation.")
        bot.reply_to(message, "🚫 **Operation Cancelled.**\nThe uploaded image has been discarded.")
        bot.clear_step_handler_by_chat_id(chat_id)
    else:
        bot.reply_to(message, "⚠️ Nothing to cancel. Send a photo to start.")

@bot.message_handler(content_types=['document'])
@auth_required
def handle_docs(message):
    try:
        if not message.document.mime_type.startswith('image/'):
            return bot.reply_to(message, "⚠️ Please send an image file (JPG/PNG).")

        logger.info(f"Receiving image from {message.from_user.id}...")
        status_msg = bot.reply_to(message, "⏳ **Analyzing metadata...**")

        file_info = bot.get_file(message.document.file_id)
        downloaded_file = bot.download_file(file_info.file_path)

        image = Image.open(io.BytesIO(downloaded_file))
        coords = get_coordinates(image)

        if coords:
            location_name = resolve_location(coords[0], coords[1])
            loc_msg = f"📍 Detected: **{location_name}**"
        else:
            location_name = "Unknown Location"
            logger.info("No GPS data found in EXIF.")
            loc_msg = "⚠️ **No GPS Found.** Check if Location was ON or if metadata was stripped."

        filename = f"img_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg"

        # Optimize image for web before upload (resize + compress, no quality loss)
        try:
            bot.edit_message_text("⚙️ **Optimizing image for web...**", message.chat.id, status_msg.message_id, parse_mode='Markdown')
        except Exception:
            pass
        optimized_file = optimize_image(downloaded_file)

        user_states[message.chat.id] = {
            'file_data': optimized_file,
            'filename': filename,
            'location': location_name
        }

        bot.delete_message(message.chat.id, status_msg.message_id)
        msg = bot.send_message(message.chat.id, f"{loc_msg}\n\n✍️ **Reply with a caption** to publish:\n(or /cancel to abort)")
        bot.register_next_step_handler(msg, process_upload)

    except Exception as e:
        logger.error(f"Error processing image: {e}")
        bot.reply_to(message, f"❌ Error: {e}")

def process_upload(message):
    chat_id = message.chat.id

    # Check for cancel command inside the step handler
    if message.text and message.text.lower() == '/cancel':
        return cancel_upload(message)

    if chat_id not in user_states:
        return bot.reply_to(message, "❌ Session expired. Send photo again.")

    data = user_states[chat_id]
    caption = message.text

    progress_msg = bot.send_message(chat_id, "**Status:** Preparing Files...\n`[░░░░░░░░░░] 0%`", parse_mode='Markdown')
    logger.info(f"Starting batched upload for: {data['filename']}")

    try:
        update_progress(progress_msg, 20, "Fetching Repo Data...")

        try:
            ref = repo.get_git_ref(f'heads/{BRANCH_NAME}')
            master_sha = ref.object.sha
            base_tree = repo.get_git_tree(master_sha)
        except Exception as e:
            raise Exception("Could not find branch. Check BRANCH_NAME config.")

        try:
            file_content = repo.get_contents(JSON_PATH, ref=BRANCH_NAME)
            json_data = json.loads(file_content.decoded_content.decode())
        except:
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

        update_progress(progress_msg, 50, "Building Git Tree...")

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

        update_progress(progress_msg, 80, "Pushing Commit...")
        parent = repo.get_git_commit(master_sha)
        commit_message = f"[Automated] Add Photo & Update Gallery Data"
        commit = repo.create_git_commit(commit_message, tree, [parent])

        ref.edit(commit.sha)

        update_progress(progress_msg, 100, "Deployment Triggered!")
        del user_states[chat_id]

        success_text = (
            f"✅ **Published!**\n\n"
            f"📝 **Title:** {caption}\n"
            f"🌍 **Location:** {data['location']}\n"
            f"⌚ **Time:** {upload_time}\n\n"
            f"🔗 **Commit Details:**\n"
            f"[View Commit]({commit.html_url})\n\n"
            f"🚀 _Site is rebuilding... check in ~60s._"
        )

        bot.edit_message_text(success_text, chat_id, progress_msg.message_id, parse_mode='Markdown', disable_web_page_preview=True)

    except Exception as e:
        logger.error(f"Upload failed: {e}")
        bot.edit_message_text(f"❌ **Upload Failed:**\n{str(e)}", chat_id, progress_msg.message_id)

if __name__ == "__main__":
    logger.info("🤖 Bot is starting polling...")
    bot.polling()