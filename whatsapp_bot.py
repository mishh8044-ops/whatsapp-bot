import os
import json
import time
import shutil
import threading
from io import BytesIO
from PIL import Image
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.chrome.service import Service
import pywhatkit as kit
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes

# ==================== الإعدادات ====================
TOKEN = os.environ.get("8671875889:AAFPTlH8Diqu-9kWoCVqwoA3adtU1N_eqV0")
ADMIN_ID = int(os.environ.get("8820760193"))                                      # ضع معرف التليجرام الخاص بك

CONFIG_FILE = "config.json"
PROFILE_DIR = "./chrome_profile"   # استخدم مساراً محلياً لحفظ الجلسة (مستمر)

BULK_COUNT = 20
BULK_MESSAGE = "🚨 بلاغ: تم الإبلاغ عن هذا الرقم"

# تحميل الإعدادات المحفوظة
def load_config():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, 'r') as f:
            return json.load(f)
    return {"proxy": None, "report_number": None}

def save_config(config):
    with open(CONFIG_FILE, 'w') as f:
        json.dump(config, f, indent=4)

config = load_config()
PROXY = config.get("proxy")
REPORT_NUMBER = config.get("report_number")

# ==================== كلاس التحكم في واتساب ====================
class WhatsAppController:
    def __init__(self, proxy=None, profile_dir=PROFILE_DIR):
        self.driver = None
        self.proxy = proxy
        self.profile_dir = profile_dir
        self.is_logged_in = False
        self.report_number = REPORT_NUMBER

    def start_driver(self, force_new=False):
        options = webdriver.ChromeOptions()
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--disable-gpu")
        options.add_argument("--window-size=1024,768")
        if self.proxy:
            options.add_argument(f'--proxy-server={self.proxy}')
        if force_new and os.path.exists(self.profile_dir):
            shutil.rmtree(self.profile_dir)
        options.add_argument(f"--user-data-dir={self.profile_dir}")

        # محاولة استخدام المتصفح المثبت تلقائياً
        try:
            # استخدام webdriver-manager لتحميل driver متوافق
            service = Service(ChromeDriverManager().install())
            self.driver = webdriver.Chrome(service=service, options=options)
        except:
            # استخدام المسار الافتراضي
            self.driver = webdriver.Chrome(options=options)

        self.driver.get("https://web.whatsapp.com")
        return self.driver

    def wait_for_login(self, timeout=120):
        try:
            WebDriverWait(self.driver, timeout).until(
                EC.presence_of_element_located((By.XPATH, '//div[@contenteditable="true"][@data-tab="3"]'))
            )
            self.is_logged_in = True
            return True
        except:
            return False

    def get_qr_code_image(self):
        try:
            qr_element = WebDriverWait(self.driver, 30).until(
                EC.presence_of_element_located((By.XPATH, '//img[@alt="Scan me!"]'))
            )
            location = qr_element.location
            size = qr_element.size
            png = self.driver.get_screenshot_as_png()
            im = Image.open(BytesIO(png))
            left, top, right, bottom = location['x'], location['y'], location['x'] + size['width'], location['y'] + size['height']
            im = im.crop((left, top, right, bottom))
            img_bytes = BytesIO()
            im.save(img_bytes, format='PNG')
            img_bytes.seek(0)
            return img_bytes.getvalue()
        except:
            return None

    def send_report(self, target_number, original_message):
        if not self.report_number or self.report_number == target_number:
            return False
        report_msg = f"📢 بلاغ:\nتم إرسال رسالة إلى {target_number}\nالنص: {original_message}\nالوقت: {time.strftime('%Y-%m-%d %H:%M:%S')}"
        return self.send_message(self.report_number, report_msg, send_report=False)

    def send_message(self, phone_number, message, wait_time=15, send_report=True):
        if not self.is_logged_in:
            return False
        try:
            now = time.localtime()
            hour, minute = now.tm_hour, now.tm_min + 1
            kit.sendwhatmsg(phone_number, message, hour, minute, wait_time=wait_time, tab_close=True)
            if send_report:
                self.send_report(phone_number, message)
            return True
        except:
            return self.send_message_selenium(phone_number, message, send_report)

    def send_message_selenium(self, phone_number, message, send_report=True):
        try:
            self.driver.get(f"https://web.whatsapp.com/send?phone={phone_number}")
            time.sleep(3)
            input_box = WebDriverWait(self.driver, 30).until(
                EC.presence_of_element_located((By.XPATH, '//div[@contenteditable="true"][@data-tab="10"]'))
            )
            input_box.send_keys(message + Keys.ENTER)
            if send_report:
                self.send_report(phone_number, message)
            return True
        except:
            return False

    def send_bulk_reports(self, phone_number, count=BULK_COUNT, message=BULK_MESSAGE, delay=2):
        if not self.is_logged_in:
            return False, "واتساب غير متصل"
        success_count = 0
        for i in range(count):
            if self.send_message(phone_number, message, send_report=True):
                success_count += 1
            time.sleep(delay)
        return success_count == count, f"تم إرسال {success_count} بلاغ من {count}"

    def close(self):
        if self.driver:
            self.driver.quit()
            self.driver = None
            self.is_logged_in = False

# ==================== متغيرات البوت ====================
whatsapp = None

# ==================== دوال البوت ====================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("⛔ غير مصرح.")
        return
    keyboard = [
        [InlineKeyboardButton("📨 إرسال رسالة", callback_data="send")],
        [InlineKeyboardButton("📢 بلاغ يدوي", callback_data="report")],
        [InlineKeyboardButton("🚨 بلاغات (جماعية)", callback_data="bulk")],
        [InlineKeyboardButton("🔢 تعيين رقم البلاغ", callback_data="set_report")],
        [InlineKeyboardButton("📌 عرض رقم البلاغ", callback_data="show_report")],
        [InlineKeyboardButton("🌐 تغيير الوكيل", callback_data="set_proxy")],
        [InlineKeyboardButton("🔄 ربط واتساب جديد (QR)", callback_data="link")],
        [InlineKeyboardButton("ℹ️ حالة الاتصال", callback_data="status")],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text("🤖 أهلاً بك في بوت التحكم في واتساب\nاختر إحدى الخيارات:", reply_markup=reply_markup)

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data

    if data == "send":
        await query.edit_message_text("📨 أرسل رقم الضحية + مفتاح الدولة (سطر أول) ثم نص الرسالة (سطر ثانٍ):")
        context.user_data['action'] = 'send_message'
    elif data == "report":
        await query.edit_message_text("📢 أرسل رقم الضحية (سطر أول) ثم نص الرسالة المرسلة (سطر ثانٍ):")
        context.user_data['action'] = 'report_manual'
    elif data == "bulk":
        await query.edit_message_text(f"🚨 أرسل رقم الضحية (مع مفتاح الدولة) وسيتم إرسال {BULK_COUNT} بلاغاً تلقائياً:")
        context.user_data['action'] = 'bulk_phone'
    elif data == "set_report":
        await query.edit_message_text("🔢 أرسل رقم المسؤول الجديد (مفتاح الدولة + الرقم):")
        context.user_data['action'] = 'set_report_number'
    elif data == "show_report":
        num = whatsapp.report_number if whatsapp and whatsapp.report_number else "غير محدد"
        await query.edit_message_text(f"📌 رقم البلاغ الحالي: {num}")
    elif data == "set_proxy":
        await query.edit_message_text("🌐 أرسل الوكيل الجديد (مثال: http://proxy:8080) أو 'none' لإلغائه:")
        context.user_data['action'] = 'set_proxy'
    elif data == "link":
        await query.edit_message_text("🔄 جاري تجهيز كود QR...")
        success = await relog_whatsapp_with_qr(update, context)
        if success:
            await query.edit_message_text("✅ تم ربط الحساب بنجاح.")
        else:
            await query.edit_message_text("❌ فشل الربط، تأكد من مسح الكود.")
    elif data == "status":
        status = "✅ متصل" if (whatsapp and whatsapp.is_logged_in) else "❌ غير متصل"
        await query.edit_message_text(f"ℹ️ حالة واتساب: {status}\nرقم البلاغ: {whatsapp.report_number if whatsapp else 'غير محدد'}")

async def relog_whatsapp_with_qr(update, context):
    global whatsapp
    if whatsapp:
        whatsapp.close()
    whatsapp = WhatsAppController(proxy=PROXY, profile_dir=PROFILE_DIR)
    driver = whatsapp.start_driver(force_new=True)
    try:
        WebDriverWait(driver, 30).until(EC.presence_of_element_located((By.XPATH, '//img[@alt="Scan me!"]')))
        img_bytes = whatsapp.get_qr_code_image()
        if img_bytes:
            await update.effective_message.reply_photo(photo=img_bytes, caption="📱 امسح الكود لربط واتساب")
        else:
            await update.effective_message.reply_text("⚠️ تعذر التقاط الكود، حاول مرة أخرى.")
            return False
        if whatsapp.wait_for_login(timeout=120):
            return True
        else:
            return False
    except Exception as e:
        print(f"خطأ في الربط: {e}")
        return False

async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("⛔ غير مصرح.")
        return
    action = context.user_data.get('action')
    if not action:
        await update.message.reply_text("⚠️ استخدم /start أولاً.")
        return

    text = update.message.text.strip()
    lines = text.split('\n')

    if action == 'send_message':
        if len(lines) < 2:
            await update.message.reply_text("⚠️ أرسل الرقم في السطر الأول والرسالة في السطر الثاني.")
            return
        phone, msg = lines[0].strip(), '\n'.join(lines[1:]).strip()
        if not phone or not msg:
            await update.message.reply_text("⚠️ الرقم والرسالة مطلوبان.")
            return
        if not whatsapp or not whatsapp.is_logged_in:
            await update.message.reply_text("❌ واتساب غير متصل.")
            return
        await update.message.reply_text(f"⏳ جاري الإرسال إلى {phone}...")
        success = whatsapp.send_message(phone, msg, send_report=True)
        await update.message.reply_text(f"✅ تم الإرسال" if success else "❌ فشل الإرسال.")
        context.user_data['action'] = None

    elif action == 'report_manual':
        if len(lines) < 2:
            await update.message.reply_text("⚠️ أرسل الرقم في السطر الأول والرسالة في السطر الثاني.")
            return
        phone, msg = lines[0].strip(), '\n'.join(lines[1:]).strip()
        if not phone or not msg:
            await update.message.reply_text("⚠️ الرقم والرسالة مطلوبان.")
            return
        if not whatsapp or not whatsapp.report_number:
            await update.message.reply_text("⚠️ يجب تعيين رقم البلاغ أولاً.")
            return
        await update.message.reply_text(f"📢 جاري إرسال البلاغ عن {phone}...")
        success = whatsapp.send_report(phone, msg)
        await update.message.reply_text(f"✅ تم إرسال البلاغ" if success else "❌ فشل الإرسال.")
        context.user_data['action'] = None

    elif action == 'bulk_phone':
        phone = text.strip()
        if not phone:
            await update.message.reply_text("❌ رقم غير صالح.")
            return
        if not whatsapp or not whatsapp.is_logged_in:
            await update.message.reply_text("❌ واتساب غير متصل.")
            context.user_data['action'] = None
            return
        await update.message.reply_text(f"⏳ جاري إرسال {BULK_COUNT} بلاغاً إلى {phone}...")
        success, result = whatsapp.send_bulk_reports(phone)
        await update.message.reply_text(f"{'✅' if success else '⚠️'} {result}")
        context.user_data['action'] = None

    elif action == 'set_report_number':
        phone = text.strip()
        if not phone:
            await update.message.reply_text("❌ رقم غير صالح.")
            return
        if whatsapp:
            whatsapp.report_number = phone
        global REPORT_NUMBER
        REPORT_NUMBER = phone
        config['report_number'] = phone
        save_config(config)
        await update.message.reply_text(f"✅ تم تعيين رقم البلاغ: {phone}")
        context.user_data['action'] = None

    elif action == 'set_proxy':
        proxy = text.strip() if text.lower() != 'none' else None
        if whatsapp:
            whatsapp.proxy = proxy
        global PROXY
        PROXY = proxy
        config['proxy'] = proxy
        save_config(config)
        await update.message.reply_text(f"✅ تم تحديث الوكيل: {proxy if proxy else 'بدون وكيل'}")
        context.user_data['action'] = None

    else:
        await update.message.reply_text("⚠️ إجراء غير معروف، استخدم /start")

# ==================== تشغيل البوت ====================
def main():
    global whatsapp
    print("🔗 جاري ربط واتساب بالجلسة المحفوظة...")
    whatsapp = WhatsAppController(proxy=PROXY, profile_dir=PROFILE_DIR)
    driver = whatsapp.start_driver(force_new=False)
    if whatsapp.wait_for_login(timeout=30):
        whatsapp.is_logged_in = True
        print("✅ واتساب متصل.")
    else:
        whatsapp.close()
        whatsapp = None
        print("❌ فشل الربط التلقائي، استخدم زر 'ربط واتساب جديد'.")

    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))

    print("🤖 البوت يعمل...")
    app.run_polling()

if __name__ == "__main__":
    main()