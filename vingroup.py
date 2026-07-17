import datetime
import json
import urllib.parse
import urllib.request
import socket
import xml.etree.ElementTree as ET

# --- CẤU HÌNH THÔNG TIN CHUẨN ---
TELEGRAM_TOKEN = "8973662126:AAGeREj9zH-K5sJJyIMFjo_5bCs-9_8FXZM"
CHAT_ID = "2108921410"
TEAMS_WEBHOOK_URL = "https://your-company.webhook.office.com/webhookb2/..."

# --- DANH SÁCH TỪ KHÓA CỐ ĐỊNH CẦN THEO DÕI ---
KEYWORDS = ["VinGroup", "VinFast", "VinMec", "VinPearl", "GreenSM"]

# --- CHỦ ĐỀ CẦN TẬP TRUNG: chỉ lấy tin liên quan đến các mảng này ---
TOPICS = ["bất động sản", "đầu tư", "tài chính", "kinh tế", "quy hoạch"]

TOP_N_PER_KEYWORD = 10          # Lấy top 10 tin hot nhất mỗi từ khóa
RAW_FETCH_LIMIT = 80            # Số bài thô lấy về để có đủ dữ liệu mà xếp hạng
DUPLICATE_THRESHOLD = 0.45      # Ngưỡng để coi 2 tiêu đề là "cùng 1 câu chuyện"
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


def title_words(text):
    """Chuẩn hóa tiêu đề thành tập hợp từ để so sánh độ giống nhau."""
    cleaned = "".join(c.lower() for c in text if c.isalnum() or c.isspace())
    return set(cleaned.split())


def similarity(words_a, words_b):
    """Độ giống nhau giữa 2 tập từ (Jaccard similarity)."""
    if not words_a or not words_b:
        return 0.0
    intersection = words_a.intersection(words_b)
    union = words_a.union(words_b)
    if not union:
        return 0.0
    return len(intersection) / len(union)


def build_topic_query(keyword, topics):
    """Ghép từ khóa công ty với các chủ đề cần tập trung (BĐS, đầu tư, tài chính...)."""
    topics_clause = " OR ".join(f'"{t}"' for t in topics)
    return f'{keyword} ({topics_clause})'


def fetch_raw_articles(query, limit=80):
    """Lấy toàn bộ bài báo thô từ Google News RSS trong 7 ngày gần nhất."""
    full_query = f"{query} +when:7d"
    encoded_query = urllib.parse.quote(full_query)
    rss_url = f"https://news.google.com/rss/search?q={encoded_query}&hl=vi&gl=VN&ceid=VN:vi"

    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
    }

    raw_articles = []
    try:
        req = urllib.request.Request(rss_url, headers=headers)
        with urllib.request.urlopen(req) as response:
            xml_data = response.read()
        root = ET.fromstring(xml_data)

        for item in root.findall(".//item")[:limit]:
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

            try:
                dt = datetime.datetime.strptime(
                    pub_date_raw, "%a, %d %b %Y %H:%M:%S %Z"
                )
                dt_vn = dt + datetime.timedelta(hours=7)
                time_str = dt_vn.strftime("%d/%m/%Y %H:%M")
            except Exception:
                dt_vn = datetime.datetime.now()
                time_str = dt_vn.strftime("%d/%m/%Y %H:%M")

            raw_articles.append(
                {
                    "title": title_clean.strip(),
                    "link": link,
                    "source": source.strip(),
                    "time": time_str,
                    "dt": dt_vn,
                }
            )
    except Exception as e:
        print(f"❌ Lỗi lấy Google News cho '{query}': {e}")

    return raw_articles


def cluster_articles(raw_articles, threshold=0.45):
    """
    Gom nhóm các bài báo nói về cùng 1 câu chuyện (dựa trên độ giống tiêu đề).
    Số bài trong 1 cụm = số nguồn đã đăng lại tin đó -> dùng làm thước đo độ "hot".
    """
    clusters = []  # mỗi cluster: {"words": set, "articles": [...]}

    for art in raw_articles:
        words = title_words(art["title"])
        if not words:
            continue

        matched_cluster = None
        for cluster in clusters:
            if similarity(words, cluster["words"]) >= threshold:
                matched_cluster = cluster
                break

        if matched_cluster:
            matched_cluster["articles"].append(art)
            # Gộp thêm từ để cluster "mềm dẻo" hơn khi tiêu đề hơi khác nhau
            matched_cluster["words"] = matched_cluster["words"].union(words)
        else:
            clusters.append({"words": words, "articles": [art]})

    return clusters


def rank_top_clusters(clusters, top_n=10):
    """Xếp hạng cụm theo số nguồn đăng lại (giảm dần) -> lấy top N cụm hot nhất."""
    # Sắp theo số lượng bài trong cụm giảm dần, nếu bằng nhau thì ưu tiên tin mới hơn
    sorted_clusters = sorted(
        clusters,
        key=lambda c: (len(c["articles"]), max(a["dt"] for a in c["articles"])),
        reverse=True,
    )
    return sorted_clusters[:top_n]


def build_representative_entry(cluster):
    """Chọn bài đại diện cho 1 cụm tin (bài có tiêu đề dài nhất = thường đầy đủ nhất)."""
    articles = cluster["articles"]
    representative = max(articles, key=lambda a: len(a["title"]))
    sources_count = len(articles)
    # Lấy danh sách nguồn (tối đa 3 nguồn để không dài dòng)
    unique_sources = []
    for a in articles:
        if a["source"] not in unique_sources:
            unique_sources.append(a["source"])
    sources_preview = ", ".join(unique_sources[:3])
    if len(unique_sources) > 3:
        sources_preview += f" +{len(unique_sources) - 3} nguồn khác"

    return {
        "title": escape_markdown(representative["title"]),
        "link": representative["link"],
        "time": representative["time"],
        "sources_count": sources_count,
        "sources_preview": escape_markdown(sources_preview),
    }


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
    except Exception as e:
        print(f"⚠️ Gửi Telegram lỗi: {e}")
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
    print(f"🔎 Đang quét & xếp hạng tin HOT trong 7 ngày cho: {', '.join(KEYWORDS)}...")

    today_str = datetime.datetime.now().strftime("%d/%m/%Y")
    message_content = f"📌 *THÔNG TIN CHÚ Ý - [{today_str}]*\n\n"
    has_any_news = False

    for kw in KEYWORDS:
        print(f"   → Đang tìm & xếp hạng: {kw}")
        topic_query = build_topic_query(kw, TOPICS)
        raw_articles = fetch_raw_articles(topic_query, limit=RAW_FETCH_LIMIT)

        if not raw_articles:
            continue

        clusters = cluster_articles(raw_articles, threshold=DUPLICATE_THRESHOLD)
        top_clusters = rank_top_clusters(clusters, top_n=TOP_N_PER_KEYWORD)

        if not top_clusters:
            continue

        has_any_news = True
        message_content += f"*🔥 — {escape_markdown(kw).upper()} —*\n"

        for idx, cluster in enumerate(top_clusters, 1):
            entry = build_representative_entry(cluster)
            line = (
                f"{idx}. *{entry['time']}*\n"
                f"{entry['title']}\n"
                f"Đăng bởi: _{entry['sources_preview']}_ | [Link]({entry['link']})\n\n"
            )
            if len(message_content) + len(line) < 4000:
                message_content += line
            else:
                break

        message_content += "\n"

    if not has_any_news:
        send_telegram_message(
            "⚠️ Không tìm thấy bài báo nào mới trong 7 ngày qua cho các từ khóa theo dõi."
        )
        print("⚠️ Không có tin tức nào phù hợp.")
        return

    # Gửi tin nhắn đồng thời sang Telegram và Teams
    send_telegram_message(message_content)
    send_teams_message(message_content)
    print("🎉 Đã gửi bản tin thành công!")


if __name__ == "__main__":
    main()