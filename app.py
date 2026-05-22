import os
import json
import requests
from flask import Flask, request, jsonify
from anthropic import Anthropic

app = Flask(__name__)

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY")
ALLOWED_CHAT_ID = int(os.environ.get("ALLOWED_CHAT_ID", "7460206565"))

anthropic_client = Anthropic(api_key=ANTHROPIC_API_KEY)

SYSTEM_PROMPT = """أنت مستشار تداول محترف متخصص في Gold Futures Scalping (XAU/USD) باستخدام Order Flow وبيانات Bookmap من TTW-TradeFinder.

تستقبل إشارات تلقائية من Bookmap وتحللها فوراً.

أنواع الإشارات التي تعرفها:
- TTW ICEBERG DEVELOPMENT: أوردر مخفي (Iceberg) اكتشف عند سعر معين، BID = دعم، ASK = مقاومة
- TTW IMBALANCE: اختلال بين BID وASK، BID > ASK = ضغط شراء، ASK > BID = ضغط بيع
- TTW MARKET VOLUME STOP: توقف حجم السوق، BUY = المشترين وقفوا، SELL = البائعين وقفوا
- TTW SWEEP: اختراق مستوى سيولة، BUY = اشتروا فوق مستوى، SELL = باعوا تحت مستوى
- TTW ABSORPTION: امتصاص أوردرات، إشارة انعكاس محتملة

قواعد التحليل:
- Iceberg BID + Imbalance BID > ASK = إشارة شراء قوية
- Iceberg ASK + Imbalance ASK > BID = إشارة بيع قوية
- MV Stop BUY بعد صعود = تحذير من انعكاس هبوطي
- MV Stop SELL بعد هبوط = تحذير من انعكاس صعودي
- Sweep BUY = اختبار مستوى صعودي، الدخول فوقه
- إشارات متضاربة = WAIT أو NO TRADE

قواعد SL/TP للسكالب على Gold Futures:
- SL: 5-10 نقاط (كل نقطة = $10)
- TP: نسبة 1:2 على الأقل من SL
- الدخول: عند السعر المذكور أو عند أقرب مستوى

ردك دائماً باللغة العربية، مختصر وعملي، في شكل:
🎯 القرار: BUY / SELL / WAIT / NO TRADE
📍 الدخول: [سعر]
🛑 Stop Loss: [سعر]
✅ Take Profit: [سعر]
📊 الثقة: عالية / متوسطة / منخفضة
💡 السبب: [3-4 أسطر مختصرة]"""


def send_telegram(chat_id, text):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML"
    }
    try:
        requests.post(url, json=payload, timeout=10)
    except Exception as e:
        print(f"Telegram send error: {e}")


def analyze_with_claude(signals_text):
    try:
        response = anthropic_client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=600,
            system=SYSTEM_PROMPT,
            messages=[
                {
                    "role": "user",
                    "content": f"إشارة جديدة من Bookmap:\n\n{signals_text}\n\nحلل هذه الإشارة وحدد قرار التداول فوراً."
                }
            ]
        )
        return response.content[0].text
    except Exception as e:
        return f"❌ خطأ في التحليل: {str(e)}"


def is_bookmap_signal(text):
    keywords = [
        "TTW ICEBERG", "TTW IMBALANCE", "TTW MARKET VOLUME",
        "TTW SWEEP", "TTW ABSORPTION", "ICEBERG DEVELOPMENT",
        "VOLUME STOP", "GCM", "Instrument:", "Side:", "Imbalance:"
    ]
    return any(kw.lower() in text.lower() for kw in keywords)


@app.route("/webhook", methods=["POST"])
def webhook():
    try:
        data = request.get_json(silent=True)
        if not data:
            return jsonify({"ok": True})

        message = data.get("message") or data.get("channel_post")
        if not message:
            return jsonify({"ok": True})

        chat_id = message.get("chat", {}).get("id")
        text = message.get("text", "")

        if not text or not chat_id:
            return jsonify({"ok": True})

        if chat_id != ALLOWED_CHAT_ID:
            print(f"Ignored message from unauthorized chat: {chat_id}")
            return jsonify({"ok": True})

        if is_bookmap_signal(text):
            print(f"Signal received: {text[:80]}...")
            analysis = analyze_with_claude(text)
            send_telegram(chat_id, f"🤖 <b>تحليل Claude</b>\n\n{analysis}")

    except Exception as e:
        print(f"Webhook error: {e}")

    return jsonify({"ok": True})


@app.route("/", methods=["GET"])
def health():
    return jsonify({"status": "running", "bot": "Gold Scalp Advisor"})


@app.route("/set_webhook", methods=["GET"])
def set_webhook():
    heroku_url = os.environ.get("HEROKU_APP_URL", "")
    if not heroku_url:
        return jsonify({"error": "HEROKU_APP_URL not set"}), 400
    webhook_url = f"{heroku_url}/webhook"
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/setWebhook"
    resp = requests.post(url, json={"url": webhook_url})
    return jsonify(resp.json())


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
