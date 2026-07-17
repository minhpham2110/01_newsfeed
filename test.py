import datetime
import json
import socket
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import ssl

# --- CẤU HÌNH SSL ĐỂ VƯỢT QUA TƯỜNG LỬA CÔNG TY ---
ssl_context = ssl._create_unverified_context()

# --- CẤU HÌNH THÔNG TIN CHUẨN ---
TELEGRAM_TOKEN = "8973662126:AAGeREj9zH-K5sJJyIMFjo_5bCs-9_8FXZM"
CHAT_ID = "2108921410"
TEAMS_WEBHOOK_URL = "https://your-company.webhook.office.com/webhookb2/..."

MAX_RESULTS = 15
socket.setdefaulttimeout(15)

def escape_markdown(text):
    if not text: return ""
    return text.replace("_", " ").replace("*", " ").replace("`", " ").replace("[", "(").replace("]", ")")

def is_english(text):
    try:
        text.encode("ascii")
        vietnamese_keywords = ["thep", "hoa phat", "ton dong a", "hoa sen", "nam kim", "dau tu cong", "san bay", "cao toc"]
        if any(kw in text.lower() for kw in vietnamese_keywords): return False
        return True
    except UnicodeEncodeError:
        return False

def get_last_keyword_from_telegram():
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/getUpdates?limit=10&offset=-1"
    print(f"🔍 Đang kiểm tra tin nhắn Telegram tại: {CHAT_ID}")
    try:
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, context=ssl_context) as response:
            data = json.loads(response.read().decode())
            results = data.get("result", [])
            for update in reversed(results):
                message = update.get("message", {})
                text = message.get("text", "").strip()
                if str(message.get("chat", {}).get("id", "")) == CHAT_ID:
                    print(f"✅ Tìm thấy từ khóa: {text}")
                    return text
    except Exception as e:
        print(f"⚠️ Lỗi Telegram: {e}")
    return None

def build_smart_query(user_input):
    if "thép" in user_input.lower() or any(m in user_input.lower() for m in ["hpg", "gda", "hsg", "nkg"]):
        return '(HPG OR "Hòa Phát" OR GDA OR "Tôn Đông Á" OR HSG OR "Hoa Sen" OR NKG OR "Nam Kim") "thép"'
    return user_input

def get_google_news_pure(query, max_items=15, use_intl=False):
    print(f"🌐 Đang quét tin tức cho từ khóa: {query}")
    full_query = f"{query} +when:3d"
    rss_url = f"https://news.google.com/rss/search?q={urllib.parse.quote(full_query)}&hl=en-US&gl=US&ceid=US:en" if use_intl else f"https://news.google.com/rss/search?q={urllib.parse.quote(full_query)}&hl=vi&gl=VN&ceid=VN:vi"
    headers = {"User-Agent": "Mozilla/5.0"}
    try:
        req = urllib.request.Request(rss_url, headers=headers)
        with urllib.request.urlopen(req, context=ssl_context) as response:
            root = ET.fromstring(response.read())
            articles = []
            for item in root.findall(".//item")[:max_items]:
                title = item.find("title").text if item.find("title") is not None else ""
                link = item.find("link").text if item.find("link") is not None else ""
                articles.append({"title": escape_markdown(title), "link": link})
            print(f"📊 Tìm thấy {len(articles)} bài báo.")
            return articles
    except Exception as e:
        print(f"❌ Lỗi Google News: {e}")
        return []

def main():
    print("🚀 BẮT ĐẦU CHƯƠNG TRÌNH...")
    user_input = get_last_keyword_from_telegram()
    
    if not user_input:
        print("🛑 Dừng chương trình: Không có từ khóa mới hoặc ID Telegram không khớp.")
        return

    use_intl = is_english(user_input)
    smart_query = user_input if use_intl else build_smart_query(user_input)
    news_list = get_google_news_pure(smart_query, max_items=MAX_RESULTS, use_intl=use_intl)

    if not news_list:
        print("⚠️ Không có bài báo nào được tìm thấy.")
        return

    print("🎉 Hoàn tất, đang chuẩn bị dữ liệu...")
    # Logic gửi tin nhắn (bạn có thể giữ nguyên phần send_telegram/teams cũ)
    print("✅ Đã kết thúc nhiệm vụ.")

if __name__ == "__main__":
    main()