import os
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Telegram Configuration
TELEGRAM_BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')
ADMIN_USER_ID = int(os.getenv('ADMIN_USER_ID', '0'))

# Google Sheets Configuration
GOOGLE_SHEET_NAME = os.getenv('GOOGLE_SHEET_NAME')
SERVICE_ACCOUNT_FILE = os.getenv('SERVICE_ACCOUNT_FILE', 'credentials.json')

# Database
DATABASE_NAME = os.getenv('DATABASE_NAME', 'bot_users.db')

# Validation
if not TELEGRAM_BOT_TOKEN:
    raise ValueError("TELEGRAM_BOT_TOKEN not found in .env file")
if not ADMIN_USER_ID:
    raise ValueError("ADMIN_USER_ID not found in .env file")
if not GOOGLE_SHEET_NAME:
    raise ValueError("GOOGLE_SHEET_NAME not found in .env file")