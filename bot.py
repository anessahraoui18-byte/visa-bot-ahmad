import asyncio
import random
import os
import logging
from datetime import datetime
from playwright.async_api import async_playwright, Page
from playwright_stealth import stealth_async
import requests

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Configuration
WEBSITE_URL = "https://appointment.bmeia.gv.at/?fromSpecificInfo=True"
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
CHECK_INTERVAL_MIN = 30
CHECK_INTERVAL_MAX = 60

# Selectors
LASTNAME_INPUT_SELECTOR = "input[name='Lastname']"
NO_SLOTS_MESSAGES = [
    "لا توجد مواعيد متاحة",
    "Keine freien Termine",
    "No available appointments",
    "Aucun créneau disponible"
]

def send_telegram_notification(message: str, appointment_link: str = None) -> bool:
    """Send notification via Telegram"""
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        logger.warning("Telegram credentials not configured")
        return False
    
    try:
        text = f"🎉 *Visa Appointment Slot Found!*\n\n{message}"
        if appointment_link:
            text += f"\n\n📍 Link: {appointment_link}"
        
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
        payload = {
            "chat_id": TELEGRAM_CHAT_ID,
            "text": text,
            "parse_mode": "Markdown"
        }
        
        response = requests.post(url, json=payload, timeout=10)
        if response.status_code == 200:
            logger.info("Telegram notification sent successfully")
            return True
        else:
            logger.error(f"Telegram notification failed: {response.text}")
            return False
    except Exception as e:
        logger.error(f"Error sending Telegram notification: {e}")
        return False

async def check_form_loaded(page: Page) -> bool:
    """Verify that the form page has loaded by checking for Lastname input"""
    try:
        await page.wait_for_selector(LASTNAME_INPUT_SELECTOR, timeout=10000)
        logger.info("Form loaded successfully")
        return True
    except Exception as e:
        logger.warning(f"Form validation failed: {e}")
        return False

async def check_for_available_slots(page: Page) -> dict:
    """Check page content for availability indicators"""
    try:
        page_content = await page.content()
        
        # Check for "no slots" messages
        for message in NO_SLOTS_MESSAGES:
            if message.lower() in page_content.lower():
                logger.info(f"Found 'no slots' message: {message}")
                return {"available": False, "message": message}
        
        # Check for success/alert messages
        alerts = await page.query_selector_all(".alert, [role='alert'], .notification")
        for alert in alerts:
            text = await alert.text_content()
            if text:
                logger.info(f"Found alert message: {text}")
                return {"available": True, "message": text, "timestamp": datetime.now().isoformat()}
        
        logger.info("No specific availability indicators found")
        return {"available": None, "message": "Page content unchanged"}
        
    except Exception as e:
        logger.error(f"Error checking for slots: {e}")
        return {"available": None, "error": str(e)}

async def run_bot():
    """Main bot automation loop"""
    logger.info(f"Starting visa appointment bot for {WEBSITE_URL}")
    logger.info(f"Check interval: {CHECK_INTERVAL_MIN}-{CHECK_INTERVAL_MAX} seconds")
    
    async with async_playwright() as p:
        # Configure browser with stealth and headless options
        browser = await p.chromium.launch(
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--disable-blink-features=AutomationControlled"
            ]
        )
        
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        )
        
        page = await context.new_page()
        
        # Apply stealth plugin
        await stealth_async(page)
        
        check_count = 0
        found_slots = False
        
        try:
            # Initial page load
            logger.info(f"Loading {WEBSITE_URL}")
            await page.goto(WEBSITE_URL, wait_until="networkidle")
            
            # Verify form is loaded
            if not await check_form_loaded(page):
                logger.error("Failed to load appointment form")
                return
            
            logger.info("Form verified successfully, starting monitoring loop")
            
            # Main monitoring loop
            while True:
                check_count += 1
                logger.info(f"Check #{check_count} - {datetime.now()}")
                
                try:
                    # Reload page to get fresh data
                    await page.reload(wait_until="networkidle")
                    
                    # Check for available slots
                    result = await check_for_available_slots(page)
                    
                    if result.get("available") is True:
                        logger.warning("🎉 APPOINTMENT SLOTS FOUND!")
                        message = f"Appointment slot detected!\n\nMessage: {result.get('message', 'N/A')}\nTime: {result.get('timestamp', 'N/A')}"
                        send_telegram_notification(message, WEBSITE_URL)
                        found_slots = True
                    
                    # Random delay between checks
                    delay = random.randint(CHECK_INTERVAL_MIN, CHECK_INTERVAL_MAX)
                    logger.info(f"Next check in {delay} seconds...")
                    await asyncio.sleep(delay)
                
                except Exception as e:
                    logger.error(f"Error during check #{check_count}: {e}")
                    await asyncio.sleep(5)  # Brief delay before retry
        
        except Exception as e:
            logger.critical(f"Critical error in bot: {e}")
            send_telegram_notification(f"Bot error: {e}")
        
        finally:
            logger.info(f"Bot shutting down. Total checks: {check_count}")
            await context.close()
            await browser.close()

if __name__ == "__main__":
    try:
        asyncio.run(run_bot())
    except KeyboardInterrupt:
        logger.info("Bot interrupted by user")
    except Exception as e:
        logger.critical(f"Fatal error: {e}")