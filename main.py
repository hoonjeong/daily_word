#!/usr/bin/env python3
"""
문해력 훈련 — 오늘의 단어
매일 09:00 KST 자동 실행 (GitHub Actions)
이미지 생성 → 10초 정지 영상 변환 → Instagram 릴스 자동 게시
"""

import anthropic
import json
import os
import subprocess
import hashlib
import time
import requests
from datetime import datetime
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")


# ═══════════════════════════════════════════
# 설정
# ═══════════════════════════════════════════

DB_PATH = "words_db.json"
THEME_COUNT = 3
MAX_RETRY = 3

# 폰트 (GitHub Actions Ubuntu + fonts-noto-cjk)
FONTS = {
    "serif_bold":   "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc",
    "serif_medium": "/usr/share/fonts/opentype/noto/NotoSerifCJK-Medium.ttc",
    "sans_regular": "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "sans_bold":    "/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc",
    "sans_medium":  "/usr/share/fonts/opentype/noto/NotoSansCJK-Medium.ttc",
    "sans_light":   "/usr/share/fonts/opentype/noto/NotoSansCJK-Light.ttc",
}
KR = 1  # .ttc 파일 내 한국어 폰트 인덱스

W, H = 1080, 1080


# ═══════════════════════════════════════════
# DB 관리
# ═══════════════════════════════════════════

def load_db():
    if os.path.exists(DB_PATH):
        with open(DB_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"counter": 0, "next_theme": 0, "used_words": []}

def save_db(db):
    with open(DB_PATH, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)

def is_duplicate(db, word):
    return any(w["word"] == word for w in db["used_words"])

def get_recent_words(db, n=200):
    return [w["word"] for w in db["used_words"][-n:]]


# ═══════════════════════════════════════════
# 1단계: Claude API — 단어 생성
# ═══════════════════════════════════════════

PROMPT = """당신은 한국어 문해력 교육 전문가입니다.
오늘의 단어 1개를 생성해주세요.

## 조건
- 카테고리: 사자성어 또는 고급 어휘를 번갈아 선택
- 난이도: 중학생~성인이 배울 만한 수준
- 실생활에서 활용 가능한 단어 우선

## 중복 금지 (아래 단어는 이미 사용됨)
{used_words}

## 출력 형식 (아래 JSON만 출력, 다른 텍스트 절대 금지)
{{
  "word": "한글 단어",
  "hanja": "漢字 (없으면 빈 문자열)",
  "category": "사자성어 또는 고급어휘",
  "meaning": "뜻풀이 (2줄 이내)",
  "origin": "유래 또는 배경 (3줄 이내)",
  "example": "일상 예문 1개",
  "synonyms": "유의어 1~2개 (없으면 빈 문자열)",
  "difficulty": "★☆☆ 또는 ★★☆ 또는 ★★★",
  "hashtags": "#문해력 #오늘의단어 #국어 ... (10개)"
}}"""


def generate_word(db):
    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    recent = get_recent_words(db)

    for attempt in range(MAX_RETRY):
        msg = client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=800,
            messages=[{"role": "user",
                       "content": PROMPT.format(
                           used_words=json.dumps(recent, ensure_ascii=False)
                       )}],
        )
        text = msg.content[0].text.strip()
        if "```json" in text:
            text = text.split("```json")[1].split("```")[0]
        elif "```" in text:
            text = text.split("```")[1].split("```")[0]

        data = json.loads(text.strip())
        if not is_duplicate(db, data["word"]):
            return data
        print(f"  ⚠️ 중복: {data['word']} → 재생성 ({attempt+1}/{MAX_RETRY})")

    raise Exception(f"중복 해소 실패 ({MAX_RETRY}회)")


# ═══════════════════════════════════════════
# 2단계: 이미지 생성 — 3가지 테마
# ═══════════════════════════════════════════

def hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))

def draw_rounded_rect(draw, xy, radius, fill):
    x0, y0, x1, y1 = xy
    draw.rectangle([x0+radius, y0, x1-radius, y1], fill=fill)
    draw.rectangle([x0, y0+radius, x1, y1-radius], fill=fill)
    draw.pieslice([x0, y0, x0+2*radius, y0+2*radius], 180, 270, fill=fill)
    draw.pieslice([x1-2*radius, y0, x1, y0+2*radius], 270, 360, fill=fill)
    draw.pieslice([x0, y1-2*radius, x0+2*radius, y1], 90, 180, fill=fill)
    draw.pieslice([x1-2*radius, y1-2*radius, x1, y1], 0, 90, fill=fill)

def wrap_text(text, max_chars=28):
    lines, cur = [], ""
    for ch in text:
        cur += ch
        if len(cur) >= max_chars:
            sp = cur.rfind(" ")
            if sp > 0:
                lines.append(cur[:sp]); cur = cur[sp+1:]
            else:
                lines.append(cur); cur = ""
    if cur: lines.append(cur)
    return lines

def ft(name, size):
    return ImageFont.truetype(FONTS[name], size, index=KR)


# ─── 테마 0: 한지 ───────────────────────────

def theme_hanji(data, day):
    bg   = hex_to_rgb("#F5ECD7")
    txt  = hex_to_rgb("#2C2417")
    acc  = hex_to_rgb("#8B1A1A")
    sub  = hex_to_rgb("#5C4A32")
    box  = hex_to_rgb("#EDE3CB")

    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)

    for y in range(0, H, 3):
        o = 220 + (y % 7)
        d.line([(0,y),(W,y)], fill=(min(o,245), min(o-8,236), min(o-25,210)))

    d.rectangle([(60,55),(W-60,57)], fill=acc)
    d.rectangle([(60,62),(W-60,63)], fill=acc)
    d.text((W//2, 95), f"오늘의 단어  #{day}", font=ft("sans_medium",26), fill=acc, anchor="mm")
    d.text((W//2, 130), f"{data['difficulty']}  {data['category']}", font=ft("sans_regular",20), fill=sub, anchor="mm")

    if data.get("hanja"):
        d.text((W//2, 270), data["hanja"], font=ft("serif_bold",110), fill=txt, anchor="mm")
        d.text((W//2, 370), data["word"], font=ft("sans_bold",40), fill=acc, anchor="mm")
    else:
        d.text((W//2, 300), data["word"], font=ft("serif_bold",100), fill=txt, anchor="mm")

    d.rectangle([(200,415),(W-200,417)], fill=acc)
    for i, ln in enumerate(wrap_text(data["meaning"], 26)):
        d.text((W//2, 460+i*42), ln, font=ft("sans_regular",30), fill=txt, anchor="mm")

    draw_rounded_rect(d, (80,570,W-80,700), 15, box)
    d.text((110,590), "예문", font=ft("sans_bold",22), fill=acc)
    for i, ln in enumerate(wrap_text(data["example"], 30)):
        d.text((110, 625+i*35), ln, font=ft("sans_regular",25), fill=sub)

    draw_rounded_rect(d, (80,725,W-80,910), 15, box)
    d.text((110,745), "📖 유래", font=ft("sans_bold",22), fill=acc)
    for i, ln in enumerate(wrap_text(data["origin"], 30)):
        d.text((110, 785+i*35), ln, font=ft("sans_light",23), fill=sub)

    d.rectangle([(60,H-85),(W-60,H-83)], fill=acc)
    d.rectangle([(60,H-78),(W-60,H-77)], fill=acc)
    d.text((W//2, H-50), "오늘의 단어  ·  하루 한 장, 문해력 훈련", font=ft("sans_medium",22), fill=acc, anchor="mm")
    return img


# ─── 테마 1: 야간 ───────────────────────────

def theme_night(data, day):
    bg   = hex_to_rgb("#0D1B2A")
    txt  = hex_to_rgb("#E8E0D0")
    acc  = hex_to_rgb("#D4A54A")
    sub  = hex_to_rgb("#8899AA")
    box  = hex_to_rgb("#152238")

    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)

    d.rectangle([(100,60),(W-100,62)], fill=acc)
    d.text((W//2, 95), f"오 늘 의  단 어   #{day}", font=ft("sans_medium",24), fill=acc, anchor="mm")
    d.text((W//2, 130), f"{data['difficulty']}  {data['category']}", font=ft("sans_regular",20), fill=sub, anchor="mm")

    d.rectangle([(180,180),(W-180,400)], outline=acc, width=2)
    d.rectangle([(190,190),(W-190,390)], outline=acc, width=1)

    if data.get("hanja"):
        d.text((W//2, 260), data["word"], font=ft("serif_bold",90), fill=txt, anchor="mm")
        d.text((W//2, 350), data["hanja"], font=ft("serif_medium",36), fill=acc, anchor="mm")
    else:
        d.text((W//2, 290), data["word"], font=ft("serif_bold",95), fill=txt, anchor="mm")

    for i, ln in enumerate(wrap_text(data["meaning"], 28)):
        d.text((W//2, 450+i*42), ln, font=ft("sans_regular",30), fill=txt, anchor="mm")

    for x in range(150, W-150, 20):
        d.rectangle([(x,530),(x+10,531)], fill=acc)

    if data.get("synonyms"):
        d.text((W//2, 570), f"유의어: {data['synonyms']}", font=ft("sans_regular",26), fill=sub, anchor="mm")

    draw_rounded_rect(d, (80,630,W-80,790), 12, box)
    d.rectangle([(80,630),(86,790)], fill=acc)
    d.text((120,655), "예문", font=ft("sans_bold",22), fill=acc)
    for i, ln in enumerate(wrap_text(data["example"], 28)):
        d.text((120, 695+i*38), ln, font=ft("sans_light",25), fill=txt)

    draw_rounded_rect(d, (80,815,W-80,940), 12, box)
    d.rectangle([(80,815),(86,940)], fill=acc)
    d.text((120,830), "유래", font=ft("sans_bold",22), fill=acc)
    for i, ln in enumerate(wrap_text(data["origin"], 28)):
        d.text((120, 862+i*35), ln, font=ft("sans_light",22), fill=sub)

    d.rectangle([(100,H-85),(W-100,H-83)], fill=acc)
    d.text((W//2, H-50), "오늘의 단어  ·  하루 한 장, 문해력 훈련", font=ft("sans_medium",22), fill=acc, anchor="mm")
    return img


# ─── 테마 2: 모던 블랙 ──────────────────────

def theme_modern(data, day):
    bg   = hex_to_rgb("#0A0A0A")
    txt  = hex_to_rgb("#FAFAFA")
    acc  = hex_to_rgb("#FF3366")
    sub  = hex_to_rgb("#999999")

    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)

    d.rectangle([(0,0),(8,H)], fill=acc)
    d.text((W-80, -40), str(day), font=ft("sans_bold",300), fill=hex_to_rgb("#151515"), anchor="rt")
    d.text((60,60), "DAILY WORD", font=ft("sans_bold",18), fill=sub)
    d.text((60,88), f"#{day}", font=ft("sans_bold",18), fill=acc)

    if data.get("hanja") and len(data["hanja"]) == 4:
        for i, ch in enumerate(data["hanja"]):
            color = txt if i < 2 else acc
            d.text((60+i*140, 180), ch, font=ft("serif_bold",100), fill=color)
    elif data.get("hanja"):
        d.text((60,200), data["hanja"], font=ft("serif_bold",90), fill=txt)
    else:
        d.text((60,200), data["word"], font=ft("serif_bold",90), fill=txt)

    d.text((60,340), data["word"], font=ft("sans_bold",36), fill=txt)
    for i, ln in enumerate(wrap_text(data["meaning"], 26)):
        d.text((60, 420+i*40), ln, font=ft("sans_light",28), fill=sub)

    d.rectangle([(60,520),(400,523)], fill=acc)

    d.text((60,555), "예문", font=ft("sans_bold",22), fill=acc)
    for i, ln in enumerate(wrap_text(data["example"], 28)):
        d.text((60, 595+i*40), ln, font=ft("sans_regular",26), fill=txt)

    d.text((60,710), "유래", font=ft("sans_bold",22), fill=acc)
    for i, ln in enumerate(wrap_text(data["origin"], 30)):
        d.text((60, 750+i*38), ln, font=ft("sans_light",24), fill=sub)

    d.rectangle([(60,H-75),(W-60,H-73)], fill=hex_to_rgb("#222222"))
    d.text((60, H-50), "오늘의 단어", font=ft("sans_medium",20), fill=acc)
    d.text((W-60, H-50), "하루 한 장, 문해력 훈련", font=ft("sans_medium",20), fill=sub, anchor="ra")
    return img


# ─── 테마 라우터 ─────────────────────────────

THEMES = [theme_hanji, theme_night, theme_modern]
THEME_NAMES = ["한지", "야간", "모던"]

def create_image(data, day, theme_idx):
    img = THEMES[theme_idx](data, day)
    path = f"word_{datetime.now().strftime('%Y%m%d')}.png"
    img.save(path, quality=95)
    return path


# ═══════════════════════════════════════════
# 3단계: FFmpeg — 이미지 → 10초 정지 영상
# ═══════════════════════════════════════════

def image_to_video(image_path, duration=10):
    """PNG 이미지를 10초 MP4 정지 영상으로 변환."""
    video_path = image_path.replace(".png", ".mp4")
    subprocess.run([
        "ffmpeg",
        "-loop", "1",
        "-i", image_path,
        "-c:v", "libx264",
        "-t", str(duration),
        "-pix_fmt", "yuv420p",
        "-vf", "scale=1080:1080",
        "-r", "30",
        video_path,
        "-y",
    ], check=True, capture_output=True)
    return video_path


# ═══════════════════════════════════════════
# 4단계: Cloudinary — 영상 업로드
# ═══════════════════════════════════════════

def upload_video(video_path):
    """Cloudinary에 영상 업로드 후 public URL 반환."""
    cloud  = os.environ["CLOUDINARY_CLOUD_NAME"]
    key    = os.environ["CLOUDINARY_API_KEY"]
    secret = os.environ["CLOUDINARY_API_SECRET"]

    ts = str(int(datetime.now().timestamp()))
    sig = hashlib.sha1(f"timestamp={ts}{secret}".encode()).hexdigest()

    with open(video_path, "rb") as f:
        resp = requests.post(
            f"https://api.cloudinary.com/v1_1/{cloud}/video/upload",
            data={"timestamp": ts, "api_key": key, "signature": sig},
            files={"file": f},
        )
    result = resp.json()
    if "secure_url" not in result:
        raise Exception(f"Cloudinary 업로드 실패: {result}")
    return result["secure_url"]


# ═══════════════════════════════════════════
# 5단계: Instagram — 릴스 자동 게시
# ═══════════════════════════════════════════

def post_reels(video_url, caption):
    """Meta Graph API로 릴스(Reels) 게시."""
    token = os.environ["META_ACCESS_TOKEN"]
    ig_id = os.environ["INSTAGRAM_USER_ID"]

    # 1) 컨테이너 생성 (media_type=REELS)
    resp = requests.post(
        f"https://graph.facebook.com/v19.0/{ig_id}/media",
        data={
            "media_type": "REELS",
            "video_url": video_url,
            "caption": caption,
            "access_token": token,
        },
    )
    container = resp.json()
    if "id" not in container:
        raise Exception(f"릴스 컨테이너 생성 실패: {container}")
    container_id = container["id"]

    # 2) 영상 처리 대기 (Meta 서버가 인코딩하는 시간)
    for _ in range(30):
        status = requests.get(
            f"https://graph.facebook.com/v19.0/{container_id}",
            params={"fields": "status_code", "access_token": token},
        ).json()
        if status.get("status_code") == "FINISHED":
            break
        time.sleep(5)
    else:
        raise Exception("영상 처리 타임아웃 (150초 초과)")

    # 3) 게시 실행
    resp = requests.post(
        f"https://graph.facebook.com/v19.0/{ig_id}/media_publish",
        data={"creation_id": container_id, "access_token": token},
    )
    result = resp.json()
    if "id" not in result:
        raise Exception(f"릴스 게시 실패: {result}")
    return result["id"]


# ═══════════════════════════════════════════
# 6단계: Telegram 알림
# ═══════════════════════════════════════════

def notify(message, is_error=False):
    token   = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    prefix  = "❌" if is_error else "✅"
    full    = f"{prefix} [오늘의단어] {message}"
    if token and chat_id:
        requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data={"chat_id": chat_id, "text": full},
        )
    print(full)


# ═══════════════════════════════════════════
# 메인 실행
# ═══════════════════════════════════════════

def main():
    today = datetime.now().strftime("%Y-%m-%d %H:%M")

    try:
        db = load_db()
        day = db["counter"] + 1
        theme_idx = db["next_theme"]

        print(f"📋 #{day} | 테마: {THEME_NAMES[theme_idx]} | 누적: {len(db['used_words'])}개")

        # 1. 단어 생성
        print("📝 1. 단어 생성...")
        word = generate_word(db)
        print(f"   → {word['word']} ({word['category']})")

        # 2. 이미지 생성
        print("🎨 2. 이미지 생성...")
        img_path = create_image(word, day, theme_idx)

        # 3. 영상 변환
        print("🎬 3. 10초 영상 변환...")
        vid_path = image_to_video(img_path)
        print(f"   → {vid_path}")

        # 4. 업로드
        print("☁️  4. 영상 업로드...")
        vid_url = upload_video(vid_path)

        # 5. 릴스 게시
        print("📸 5. 릴스 게시...")
        caption = (
            f"#{day} 오늘의 단어: {word['word']}\n\n"
            f"뜻: {word['meaning']}\n\n"
            f"예문: {word['example']}\n\n"
            f"{word['hashtags']}"
        )
        post_id = post_reels(vid_url, caption)
        print(f"   → 게시 완료 (ID: {post_id})")

        # 6. DB 업데이트
        db["counter"] = day
        db["next_theme"] = (theme_idx + 1) % THEME_COUNT
        db["used_words"].append({
            "day": day,
            "date": datetime.now().strftime("%Y-%m-%d"),
            "theme": theme_idx,
            "word": word["word"],
            "hanja": word.get("hanja", ""),
            "category": word["category"],
        })
        save_db(db)

        # 7. 알림
        notify(f"{today}\n#{day} {word['word']}\n테마: {THEME_NAMES[theme_idx]}\n게시 완료 ✓")

    except Exception as e:
        notify(f"{today}\n에러: {str(e)}", is_error=True)
        raise


if __name__ == "__main__":
    main()
