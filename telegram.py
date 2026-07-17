import datetime
import json
import socket
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

# --- CẤU HÌNH THÔNG TIN CHUẨN ---
TELEGRAM_TOKEN = "8973662126:AAGeREj9zH-K5sJJyIMFjo_5bCs-9_8FXZM"
CHAT_ID = "2108921410"
TEAMS_WEBHOOK_URL = "https://your-company.webhook.office.com/webhookb2/..."

MAX_RESULTS = 15
socket.setdefaulttimeout(15)


def escape_markdown(text):
    """Làm sạch các ký tự đặc biệt của Markdown."""
    if not text:
        return ""
    return (
        text.replace("_", " ")
        .replace("*", " ")
        .replace("`", " ")
        .replace("[", "(")
        .replace("]", ")")
    )


def is_english(text):
    """Hàm kiểm tra xem từ khóa đầu vào là tiếng Anh hay tiếng Việt."""
    try:
        # Nếu từ khóa có thể mã hóa thuần sang ascii thì khả năng cao là tiếng Anh (không dấu)
        text.encode("ascii")
        # Kiểm tra thêm một số từ khóa tiếng Việt không dấu phổ biến trong ngành của bạn để tránh nhầm
        vietnamese_keywords = [
            "thep",
            "hoa phat",
            "ton dong a",
            "hoa sen",
            "nam kim",
            "dau tu cong",
            "san bay",
            "cao toc",
        ]
        if any(kw in text.lower() for kw in vietnamese_keywords):
            return False
        return True
    except UnicodeEncodeError:
        # Nếu có ký tự UTF-8 (có dấu tiếng Việt) thì chắc chắn là tiếng Việt
        return False


def is_duplicate_title(new_title, existing_titles, threshold=0.45):
    """Thuật toán lọc trùng tiêu đề bài báo."""
    def get_words(text):
        cleaned = "".join(
            c.lower() for c in text if c.isalnum() or c.isspace()
        )
        return set(cleaned.split())

    new_words = get_words(new_title)
    if not new_words:
        return False

    for existing_title in existing_titles:
        existing_words = get_words(existing_title)
        if not existing_words:
            continue
        intersection = new_words.intersection(existing_words)
        union = new_words.union(existing_words)
        if len(union) == 0:
            continue
        similarity = len(intersection) / len(union)
        if similarity >= threshold:
            return True
    return False


def get_last_keyword_from_telegram():
    """Lên Telegram đọc tin nhắn gần nhất để lấy từ khóa."""
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/getUpdates?limit=10&offset=-1"
    try:
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req) as response:
            data = json.loads(response.read().decode())
            results = data.get("result", [])

            for update in reversed(results):
                message = update.get("message", {})
                text = message.get("text", "").strip()
                from_chat_id = str(message.get("chat", {}).get("id", ""))

                if text and from_chat_id == CHAT_ID:
                    return text
    except Exception as e:
        print(f"⚠️ Không lấy được lệnh từ Telegram: {e}")
    return None


def build_smart_query(user_input):
    """Tự động xử lý cụm tìm kiếm nâng cao ngành Thép nếu là tiếng Việt."""
    input_lower = user_input.lower()
    if "thép" in input_lower or any(
        m in input_lower for m in ["hpg", "gda", "hsg", "nkg"]
    ):
        return '(HPG OR "Hòa Phát" OR GDA OR "Tôn Đông Á" OR HSG OR "Hoa Sen" OR NKG OR "Nam Kim") "thép"'
    return user_input


def get_google_news_pure(query, max_items=15, use_intl=False):
    """Quét dữ liệu từ Google News RSS (Hỗ trợ nguồn VN và Quốc tế)."""
    full_query = f"{query} +when:3d"
    encoded_query = urllib.parse.quote(full_query)

    # ĐỔI URL THEO VÙNG: Nếu use_intl=True thì chuyển sang tiếng Anh (en) và thị trường Mỹ (US)
    if use_intl:
        rss_url = f"https://news.google.com/rss/search?q={encoded_query}&hl=en-US&gl=US&ceid=US:en"
    else:
        rss_url = f"https://news.google.com/rss/search?q={encoded_query}&hl=vi&gl=VN&ceid=VN:vi"

    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
    }

    try:
        req = urllib.request.Request(rss_url, headers=headers)
        with urllib.request.urlopen(req) as response:
            xml_data = response.read()
        root = ET.fromstring(xml_data)
        articles = []
        added_titles = []

        for item in root.findall(".//item")[:50]:
            if len(articles) >= max_items:
                break

            raw_title = (
                item.find("title").text if item.find("title") is not None else ""
            )
            link = item.find("link").text if item.find("link") is not None else ""
            pub_date_raw = (
                item.find("pubDate").text if item.find("pubDate") is not None else ""
            )

            source = "Google News"
            title_clean = raw_title
            if " - " in raw_title:
                parts = raw_title.rsplit(" - ", 1)
                title_clean = parts[0]
                source = parts[1]

            if is_duplicate_title(title_clean, added_titles, threshold=0.45):
                continue

            try:
                dt = datetime.datetime.strptime(
                    pub_date_raw, "%a, %d %b %Y %H:%M:%S %Z"
                )
                dt_vn = dt + datetime.timedelta(hours=7)
                time_str = dt_vn.strftime("%d/%m/%Y %H:%M")
            except Exception:
                time_str = datetime.datetime.now().strftime("%d/%m/%Y %H:%M")

            articles.append(
                {
                    "title": escape_markdown(title_clean),
                    "link": link,
                    "source": escape_markdown(source),
                    "time": time_str,
                }
            )
            added_titles.append(title_clean)

        return articles
    except Exception as e:
        print(f"❌ Lỗi lấy Google News: {e}")
        return []


def send_telegram_message(text):
    """Gửi bản tin về Telegram."""
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = urllib.parse.urlencode(
        {"chat_id": CHAT_ID, "text": text, "parse_mode": "Markdown"}
    ).encode("utf-8")
    req = urllib.request.Request(url, data=payload)
    try:
        with urllib.request.urlopen(req) as response:
            return response.status == 200
    except Exception:
        return False


def send_teams_message(text):
    """Gửi bản tin về MS Teams."""
    if not TEAMS_WEBHOOK_URL or "your-company" in TEAMS_WEBHOOK_URL:
        return False
    teams_text = text.replace("\n\n", "<br><br>").replace("\n", "<br>")
    payload = {
        "@type": "MessageCard",
        "@context": "http://schema.org/extensions",
        "themeColor": "0076D7",
        "summary": "Bản tin chứng khoán",
        "text": teams_text,
    }
    req = urllib.request.Request(
        TEAMS_WEBHOOK_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req) as response:
            return response.status in [200, 202]
    except Exception:
        return False


def main():
    print("📥 Đang kiểm tra từ khóa đầu vào...")
    user_input = get_last_keyword_from_telegram()

    if not user_input:
        print("⚠️ Bạn chưa nhắn từ khóa nào vào Telegram.")
        return

    # Tự động phát hiện ngôn ngữ của từ khóa
    use_intl = is_english(user_input)

    if use_intl:
        print(
            f"🌍 Từ khóa tiếng Anh phát hiện! Đang quét nguồn QUỐC TẾ cho cụm: '{user_input}'..."
        )
        smart_query = user_input
    else:
        print(
            f"🇻🇳 Từ khóa tiếng Việt phát hiện! Đang quét nguồn TRONG NƯỚC cho cụm: '{user_input}'..."
        )
        smart_query = build_smart_query(user_input)

    news_list = get_google_news_pure(
        smart_query, max_items=MAX_RESULTS, use_intl=use_intl
    )

    if not news_list:
        send_telegram_message(
            f"⚠️ Không tìm thấy bài báo nào mới cho từ khóa: *{escape_markdown(user_input)}*"
        )
        return

    today_str = datetime.datetime.now().strftime("%d/%m/%Y")
    region_str = "QUỐC TẾ" if use_intl else "TRONG NƯỚC"
    message_content = f"📌 *THÔNG TIN CHÚ Ý [{region_str}] - [{today_str}]*\n"
    message_content += f"Từ khóa/Danh mục: *{escape_markdown(user_input).upper()}*\n\n"

    for idx, news in enumerate(news_list, 1):
        line = f"{idx}. *{news['time']}*\n{news['title']}. Nguồn: _{news['source']}_ | [Link]({news['link']})\n\n"
        if len(message_content) + len(line) < 4000:
            message_content += line
        else:
            break

    # Gửi tin nhắn đồng thời sang Telegram và Teams
    url_tg = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload_tg = urllib.parse.urlencode(
        {"chat_id": CHAT_ID, "text": message_content, "parse_mode": "Markdown"}
    ).encode("utf-8")
    try:
        urllib.request.urlopen(urllib.request.Request(url_tg, data=payload_tg))
    except Exception:
        pass

    send_teams_message(message_content)
    print("🎉 Đã gửi bản tin thành công!")


if __name__ == "__main__":
    main()