from telegram import Update,Bot
import asyncio

class Telegram:
    telegram_token = '7889888774:AAENcwcj2wqR0xBtkr6bC-mISCv6de8CFhE'
    chat_id = '6585754999'
    
    def __init__(self, token=None, chat_id=None):
        self.bot = Bot(token=token or self.telegram_token)
        self.chat_id = chat_id or self.chat_id

    async def send_telegram_message(self, message,live_data= False):
        try:
            if live_data:
                await self.bot.send_message(chat_id=self.chat_id, text=message)
            print(f"✅ Sent: {message}")
        except Exception as e:
            print(f"❌ Error sending Telegram message: {e}")

   
# await send_telegram_message("🚀 Bot Started")
# asyncio.run(send_telegram_message("🚀 Bot Started"))
