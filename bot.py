import os
import logging
import gspread
import pyotp
import re
import sqlite3
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes
from google.oauth2.service_account import Credentials
import html

# Import configuration
from config import *

# ========== DATABASE SETUP ==========
def init_database():
    conn = sqlite3.connect(DATABASE_NAME)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            last_name TEXT,
            is_approved INTEGER DEFAULT 0,
            registered_date TEXT,
            last_activity TEXT,
            total_requests INTEGER DEFAULT 0
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS request_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            email TEXT,
            request_time TEXT,
            approval_time TEXT,
            status TEXT,
            approved_by INTEGER
        )
    ''')
    conn.commit()
    conn.close()

def add_user(user_id, username, first_name, last_name):
    conn = sqlite3.connect(DATABASE_NAME)
    cursor = conn.cursor()
    cursor.execute('''
        INSERT OR REPLACE INTO users (user_id, username, first_name, last_name, registered_date)
        VALUES (?, ?, ?, ?, ?)
    ''', (user_id, username, first_name, last_name, datetime.now().strftime('%Y-%m-%d %H:%M:%S')))
    conn.commit()
    conn.close()

def approve_user(user_id):
    conn = sqlite3.connect(DATABASE_NAME)
    cursor = conn.cursor()
    cursor.execute('UPDATE users SET is_approved = 1 WHERE user_id = ?', (user_id,))
    conn.commit()
    conn.close()

def remove_user(user_id):
    conn = sqlite3.connect(DATABASE_NAME)
    cursor = conn.cursor()
    cursor.execute('DELETE FROM users WHERE user_id = ?', (user_id,))
    conn.commit()
    conn.close()

def is_user_approved(user_id):
    conn = sqlite3.connect(DATABASE_NAME)
    cursor = conn.cursor()
    cursor.execute('SELECT is_approved FROM users WHERE user_id = ?', (user_id,))
    result = cursor.fetchone()
    conn.close()
    return result and result[0] == 1

def get_all_users():
    conn = sqlite3.connect(DATABASE_NAME)
    cursor = conn.cursor()
    cursor.execute('SELECT user_id, username, first_name, last_name, is_approved, registered_date, total_requests FROM users ORDER BY registered_date DESC')
    users = cursor.fetchall()
    conn.close()
    return users

def update_user_activity(user_id):
    conn = sqlite3.connect(DATABASE_NAME)
    cursor = conn.cursor()
    cursor.execute('''
        UPDATE users 
        SET last_activity = ?, total_requests = total_requests + 1 
        WHERE user_id = ?
    ''', (datetime.now().strftime('%Y-%m-%d %H:%M:%S'), user_id))
    conn.commit()
    conn.close()

def log_request(user_id, email, status, approved_by=None):
    conn = sqlite3.connect(DATABASE_NAME)
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO request_logs (user_id, email, request_time, status, approved_by)
        VALUES (?, ?, ?, ?, ?)
    ''', (user_id, email, datetime.now().strftime('%Y-%m-%d %H:%M:%S'), status, approved_by))
    conn.commit()
    conn.close()

# ========== GOOGLE SHEETS SETUP ==========
scope = ["https://spreadsheets.google.com/feeds", "https://www.googleapis.com/auth/drive"]
creds = Credentials.from_service_account_file(SERVICE_ACCOUNT_FILE, scopes=scope)
client = gspread.authorize(creds)
sheet = client.open(GOOGLE_SHEET_NAME).sheet1

# ========== TELEGRAM BOT SETUP ==========
logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
application = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
init_database()
pending_requests = {}

def get_account_info(email: str):
    try:
        records = sheet.get_all_records()
        for row in records:
            if row.get("Email", "").strip().lower() == email.strip().lower():
                password = row.get("Password", "")
                secret_key = row.get("SecretKey", "").strip().upper()
                if not secret_key:
                    return password, "ERROR: No 2FA secret key found"
                try:
                    totp = pyotp.TOTP(secret_key)
                    current_code = totp.now()
                    return password, current_code
                except Exception as e:
                    return password, f"2FA error: {str(e)}"
        return None, None
    except Exception as e:
        print(f"Error reading sheet: {e}")
        return None, None

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    username = update.effective_user.username or "No username"
    first_name = update.effective_user.first_name or ""
    last_name = update.effective_user.last_name or ""
    
    add_user(user_id, username, first_name, last_name)
    
    if user_id == ADMIN_USER_ID:
        await update.message.reply_text(
            "✅ <b>Manager Bot Active</b>\n\n"
            "Commands:\n"
            "/getUsers - View all registered users\n"
            "/remove &lt;user_id&gt; - Remove a user\n"
            "/approve &lt;user_id&gt; - Approve a user\n"
            "/stats - View bot statistics\n\n"
            "You can send any email to get credentials instantly.\n"
            "Drivers need your approval before using the bot.",
            parse_mode="HTML"
        )
    else:
        if is_user_approved(user_id):
            await update.message.reply_text(
                "✅ <b>Access Granted</b>\n\n"
                "Send me your email address to request RingCentral login credentials.\n"
                "Your request will be sent to the manager for approval.",
                parse_mode="HTML"
            )
        else:
            keyboard = [[InlineKeyboardButton("✅ Approve User", callback_data=f"approve_user_{user_id}")]]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await context.bot.send_message(
                chat_id=ADMIN_USER_ID,
                text=f"🔔 <b>New User Registration Request</b>\n\n"
                     f"👤 <b>User ID:</b> <code>{user_id}</code>\n"
                     f"📝 <b>Name:</b> {first_name} {last_name}\n"
                     f"🆔 <b>Username:</b> @{username}\n"
                     f"🕐 <b>Requested:</b> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
                parse_mode="HTML",
                reply_markup=reply_markup
            )
            await update.message.reply_text(
                "⏳ <b>Access Request Sent</b>\n\n"
                "Your request has been sent to the manager.\n"
                "You will be notified once your access is approved.",
                parse_mode="HTML"
            )

async def handle_email(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user_name = update.effective_user.first_name
    username = update.effective_user.username or "No username"
    email = update.message.text.strip()
    
    # ========== ADMIN DIRECT ACCESS (NO APPROVAL NEEDED) ==========
    if user_id == ADMIN_USER_ID:
        await update.message.reply_text(f"🔍 Looking up: {email}")
        password, code = get_account_info(email)
        
        if password is None:
            await update.message.reply_text(f"❌ Email '{email}' not found in the sheet.")
            return
        
        response = f"📧 <b>Email:</b> {email}\n🔑 <b>Password:</b> <code>{password}</code>\n🔢 <b>2FA Code:</b> <code>{code}</code>\n\n⚠️ Code expires in 30 seconds."
        await update.message.reply_text(response, parse_mode="HTML")
        log_request(user_id, email, "approved_direct", user_id)
        return
    
    # ========== REGULAR USER FLOW ==========
    if not is_user_approved(user_id):
        await update.message.reply_text(
            "❌ <b>Access Denied</b>\n\n"
            "You are not authorized to use this bot.\n"
            "Please send /start to request access.",
            parse_mode="HTML"
        )
        return
    
    if not re.match(r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$', email):
        await update.message.reply_text("❌ Please send a valid email address.")
        return
    
    update_user_activity(user_id)
    password, code = get_account_info(email)
    
    if password is None:
        await update.message.reply_text(f"❌ Email '{email}' not found in our records.")
        log_request(user_id, email, "failed_email_not_found", None)
        return
    
    request_id = f"{user_id}_{datetime.now().timestamp()}"
    pending_requests[request_id] = {
        "user_id": user_id, "user_name": user_name, "username": username,
        "email": email, "password": password, "code": code, "timestamp": datetime.now()
    }
    
    await update.message.reply_text(
        f"📨 <b>Request Sent to Manager</b>\n\nYour request for {email} has been sent. Please wait for approval.",
        parse_mode="HTML"
    )
    log_request(user_id, email, "pending", None)
    
    keyboard = [[InlineKeyboardButton("✅ Approve", callback_data=f"approve_req_{request_id}"),
                 InlineKeyboardButton("❌ Deny", callback_data=f"deny_req_{request_id}")]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await context.bot.send_message(
        chat_id=ADMIN_USER_ID,
        text=f"🔔 <b>New Credential Request</b>\n\n👤 <b>Driver:</b> {user_name}\n📧 <b>Email:</b> {email}\n🕐 <b>Time:</b> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        parse_mode="HTML",
        reply_markup=reply_markup
    )

async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = update.effective_user.id
    
    if user_id != ADMIN_USER_ID:
        await query.edit_message_text("❌ Unauthorized.")
        return
    
    data = query.data
    
    if data.startswith("approve_user_"):
        new_user_id = int(data.split("_")[2])
        approve_user(new_user_id)
        await context.bot.send_message(chat_id=new_user_id, text="✅ <b>Access Approved!</b>\n\nYou can now send your email to request credentials.", parse_mode="HTML")
        await query.edit_message_text(f"✅ User {new_user_id} approved!")
    
    elif data.startswith("approve_req_"):
        request_id = data.replace("approve_req_", "")
        if request_id in pending_requests:
            req = pending_requests[request_id]
            await context.bot.send_message(
                chat_id=req['user_id'],
                text=f"✅ <b>Request Approved!</b>\n\n📧 {req['email']}\n🔑 <code>{req['password']}</code>\n🔢 <code>{req['code']}</code>\n\n⚠️ Code expires in 30 seconds.",
                parse_mode="HTML"
            )
            log_request(req['user_id'], req['email'], "approved", user_id)
            await query.edit_message_text(f"✅ Approved for {req['user_name']}")
            del pending_requests[request_id]
    
    elif data.startswith("deny_req_"):
        request_id = data.replace("deny_req_", "")
        if request_id in pending_requests:
            req = pending_requests[request_id]
            await context.bot.send_message(chat_id=req['user_id'], text=f"❌ <b>Request Denied</b>\n\nYour request for {req['email']} was denied.", parse_mode="HTML")
            log_request(req['user_id'], req['email'], "denied", user_id)
            await query.edit_message_text(f"❌ Denied for {req['user_name']}")
            del pending_requests[request_id]

async def get_users(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_USER_ID:
        await update.message.reply_text("❌ Unauthorized.")
        return
    users = get_all_users()
    if not users:
        await update.message.reply_text("No users registered.")
        return
    message = "<b>📋 Registered Users</b>\n\n"
    for u in users:
        message += f"🆔 <code>{u[0]}</code> | {u[2]} {u[3]} | {'✅' if u[4] else '⏳'} | Requests: {u[6]}\n"
    await update.message.reply_text(message, parse_mode="HTML")

async def remove_user_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_USER_ID:
        await update.message.reply_text("❌ Unauthorized.")
        return
    if not context.args:
        await update.message.reply_text("Usage: /remove <user_id>")
        return
    target = int(context.args[0])
    if target == ADMIN_USER_ID:
        await update.message.reply_text("Cannot remove admin.")
        return
    remove_user(target)
    await update.message.reply_text(f"✅ User {target} removed.")

async def approve_user_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_USER_ID:
        await update.message.reply_text("❌ Unauthorized.")
        return
    if not context.args:
        await update.message.reply_text("Usage: /approve <user_id>")
        return
    target = int(context.args[0])
    approve_user(target)
    await update.message.reply_text(f"✅ User {target} approved.")

async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_USER_ID:
        await update.message.reply_text("❌ Unauthorized.")
        return
    users = get_all_users()
    await update.message.reply_text(f"📊 Total users: {len(users)}\n✅ Approved: {sum(1 for u in users if u[4])}\n📨 Pending requests: {len(pending_requests)}")

# Add handlers
application.add_handler(CommandHandler("start", start))
application.add_handler(CommandHandler("getUsers", get_users))
application.add_handler(CommandHandler("remove", remove_user_command))
application.add_handler(CommandHandler("approve", approve_user_command))
application.add_handler(CommandHandler("stats", stats))
application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_email))
application.add_handler(CallbackQueryHandler(handle_callback))

if __name__ == "__main__":
    print("Bot running with environment variables... Press Ctrl+C to stop.")
    print(f"Admin ID: {ADMIN_USER_ID}")
    print("\nAs admin, you can send any email to get credentials instantly!")
    application.run_polling()