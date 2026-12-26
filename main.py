import os, sqlite3, hashlib, secrets, json, random
from datetime import datetime, timezone, timedelta
from fastapi import FastAPI, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from google import genai
from google.genai import types

app = FastAPI(title="AI Lingo")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin1234")
DB_FILE = "lingo.db"
TW_TZ = timezone(timedelta(hours=8))

TOPICS = [
    "咖啡廳與餐廳點餐", "機場報到與海關詢問", "飯店入住與客房服務", "問路與搭乘大眾運輸",
    "超商與百貨購物結帳", "天氣與季節聊天", "興趣愛好與週末計畫", "職場辦公室日常對話",
    "醫院掛號與身體不適表達", "緊急求助與遺失物品", "時間、日期與約會安排", "情緒感受與讚美他人",
    "銀行換匯與郵局寄件", "網路科技與手機操作", "文化習俗與節日祝福"
]

def get_now_str():
    return datetime.now(TW_TZ).strftime("%Y-%m-%d %H:%M:%S")

def get_today_str():
    return datetime.now(TW_TZ).strftime("%Y-%m-%d")

def get_yesterday_str():
    return (datetime.now(TW_TZ) - timedelta(days=1)).strftime("%Y-%m-%d")

def init_db():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS users (
        username TEXT PRIMARY KEY,
        password_hash TEXT,
        token TEXT,
        energy INTEGER DEFAULT 10,
        xp INTEGER DEFAULT 0,
        streak INTEGER DEFAULT 0,
        last_active_date TEXT DEFAULT '',
        history TEXT DEFAULT '',
        created_at TEXT
    )""")
    try:
        c.execute("ALTER TABLE users ADD COLUMN history TEXT DEFAULT ''")
    except Exception:
        pass
    conn.commit()
    conn.close()

init_db()

def hash_password(p: str) -> str:
    return hashlib.sha256(p.encode("utf-8")).hexdigest()

class AuthReq(BaseModel):
    username: str
    password: str

class QuizReq(BaseModel):
    language: str

class AnswerReq(BaseModel):
    correct: bool
    combo: int

class ExchangeReq(BaseModel):
    cost_xp: int
    gain_energy: int

HTML_PAGE = """<!DOCTYPE html>
<html lang="zh-TW">
<head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>AI 能量語言闖關</title>
<style>
body { font-family: 'Segoe UI', sans-serif; max-width: 550px; margin: 20px auto; padding: 0 15px; background: #f0f4f8; color: #333; }
.card { background: white; padding: 25px; border-radius: 16px; box-shadow: 0 4px 15px rgba(0,0,0,0.08); }
.hidden { display: none !important; }
input, select { width: 100%; box-sizing: border-box; padding: 12px; margin: 8px 0; border: 2px solid #e2e8f0; border-radius: 10px; font-size: 16px; }
button { width: 100%; padding: 12px; margin-top: 10px; border: none; border-radius: 12px; font-size: 16px; font-weight: bold; cursor: pointer; transition: 0.2s; }
.btn-green { background: #58cc02; color: white; box-shadow: 0 4px 0 #46a302; }
.btn-blue { background: #1cb0f6; color: white; box-shadow: 0 4px 0 #1899d6; }
.btn-yellow { background: #ffc800; color: #4b4b4b; box-shadow: 0 4px 0 #e5b400; }
.stats-bar { display: flex; justify-content: space-between; background: white; padding: 12px 16px; border-radius: 14px; margin-bottom: 16px; box-shadow: 0 2px 8px rgba(0,0,0,0.06); font-weight: bold; font-size: 15px; }
.stat-streak { color: #ff9600; } .stat-energy { color: #1cb0f6; } .stat-xp { color: #58cc02; }
.topic-badge { display: inline-block; background: #e0f2fe; color: #0284c7; padding: 4px 10px; border-radius: 20px; font-size: 13px; font-weight: bold; margin-bottom: 8px; }
.opt-btn { background: #fff; color: #333; border: 2px solid #e2e8f0; box-shadow: 0 3px 0 #e2e8f0; text-align: left; padding: 14px; margin-top: 10px; }
.opt-correct { background: #d7ffb8 !important; border-color: #58cc02 !important; color: #46a302 !important; }
.opt-wrong { background: #ffdfe0 !important; border-color: #ff4b4b !important; color: #ea2b2b !important; }
.speak-btn { width: auto; padding: 6px 14px; background: #1cb0f6; color: white; border-radius: 20px; font-size: 14px; margin-left: 8px; }
</style>
</head>
<body>
<div id="auth-box" class="card" style="text-align:center; margin-top:50px;">
    <h2>🦉 AI 能量語言學習站</h2>
    <p style="color:#666; font-size:14px;">登入累積連勝天數與能量！</p>
    <input type="text" id="u-name" placeholder="請輸入學員帳號">
    <input type="password" id="u-pass" placeholder="請輸入密碼">
    <button class="btn-green" onclick="auth('/login')">開始學習（登入）</button>
    <button class="btn-blue" onclick="auth('/register')">建立新學員帳號</button>
    <p id="auth-err" style="color:#ff4b4b; font-size:14px;"></p>
</div>
<div id="app-box" class="hidden">
    <div class="stats-bar">
        <span class="stat-streak">🔥 連勝 <span id="s-streak">0</span> 天</span>
        <span class="stat-energy">⚡ 能量 <span id="s-energy">10</span>/10</span>
        <span class="stat-xp">🏆 <span id="s-xp">0</span> XP</span>
    </div>
    <div class="card">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
            <span style="font-weight:bold;">學員：<span id="s-user"></span></span>
            <button onclick="logout()" style="width:auto; padding:5px 12px; margin:0; background:#94a3b8; color:white; font-size:13px;">登出</button>
        </div>
        <label style="font-size:14px; color:#666;">選擇學習語言：</label>
        <select id="lang-select">
            <option value="英文">🇺🇸 實用英文</option>
            <option value="日文">🇯🇵 旅遊日文</option>
            <option value="韓文">🇰🇷 生活韓文</option>
        </select>
        <button id="next-btn" class="btn-green" onclick="loadQuestion()">⚡ 消耗 1 能量開始出題</button>
        <button class="btn-yellow" onclick="exchangeEnergy()">🔄 兌換能量（花費 30 XP 換 +5 能量）</button>
        <div id="quiz-area" class="hidden" style="margin-top:20px; border-top:2px dashed #e2e8f0; padding-top:15px;">
            <div id="q-topic" class="topic-badge">情境主題</div>
            <div style="font-size:18px; font-weight:bold; margin-bottom:10px;">
                <span id="q-text">題目載入中...</span>
                <button class="speak-btn" onclick="speakWord()">🔊 發音</button>
            </div>
            <div id="q-target" style="font-size:22px; color:#1cb0f6; font-weight:bold; margin-bottom:12px;"></div>
            <div id="options-box"></div>
            <div id="feedback-box" style="margin-top:15px; font-weight:bold; font-size:15px;"></div>
        </div>
    </div>
</div>
<script>
let currentWord = "", correctIndex = 0, comboCount = 0, answered = false;
window.onload = () => { if (localStorage.getItem("lingo_token")) syncProfile(); };
function updateUI(u) {
    document.getElementById("auth-box").classList.add("hidden");
    document.getElementById("app-box").classList.remove("hidden");
    document.getElementById("s-user").innerText = u.username;
    document.getElementById("s-streak").innerText = u.streak;
    document.getElementById("s-energy").innerText = u.energy;
    document.getElementById("s-xp").innerText = u.xp;
}
function logout() { localStorage.removeItem("lingo_token"); document.getElementById("app-box").classList.add("hidden"); document.getElementById("auth-box").classList.remove("hidden"); }
async function auth(ep) {
    const username = document.getElementById("u-name").value.trim(), password = document.getElementById("u-pass").value.trim(), err = document.getElementById("auth-err");
    if (!username || !password) { err.innerText = "請輸入帳號與密碼"; return; }
    err.innerText = "連線中...";
    const res = await fetch(ep, { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify({username, password}) });
    const data = await res.json();
    if (!res.ok) { err.innerText = data.detail || "失敗"; return; }
    localStorage.setItem("lingo_token", data.token); updateUI(data);
}
async function syncProfile() {
    const res = await fetch("/me", { headers: {"Authorization": localStorage.getItem("lingo_token")} });
    if (!res.ok) { logout(); return; }
    updateUI(await res.json());
}
async function loadQuestion() {
    const btn = document.getElementById("next-btn"); btn.disabled = true; btn.innerText = "AI 老師出新題中...";
    document.getElementById("feedback-box").innerText = "";
    const res = await fetch("/quiz", { method: "POST", headers: {"Content-Type":"application/json", "Authorization": localStorage.getItem("lingo_token")}, body: JSON.stringify({ language: document.getElementById("lang-select").value }) });
    const data = await res.json();
    btn.disabled = false; btn.innerText = "⚡ 消耗 1 能量下一題";
    if (res.status === 401) { alert("你已被管理員踢出！"); logout(); return; }
    if (!res.ok) { alert(data.detail); return; }
    updateUI(data.user); answered = false; currentWord = data.quiz.target_phrase; correctIndex = data.quiz.answer_index;
    document.getElementById("quiz-area").classList.remove("hidden");
    document.getElementById("q-topic").innerText = "🎯 主題：" + data.quiz.topic;
    document.getElementById("q-text").innerText = data.quiz.question;
    document.getElementById("q-target").innerText = currentWord;
    const optBox = document.getElementById("options-box"); optBox.innerHTML = "";
    data.quiz.options.forEach((opt, idx) => {
        const b = document.createElement("button"); b.className = "opt-btn"; b.innerText = (idx + 1) + ". " + opt;
        b.onclick = () => checkAnswer(idx, b, data.quiz.explanation); optBox.appendChild(b);
    });
    speakWord();
}
async function checkAnswer(idx, btnElement, explanation) {
    if (answered) return; answered = true;
    const isCorrect = (idx === correctIndex), fb = document.getElementById("feedback-box");
    if (isCorrect) {
        btnElement.classList.add("opt-correct"); comboCount++; fb.style.color = "#46a302";
        fb.innerText = "🎉 答對了！+15 XP" + (comboCount % 3 === 0 ? "（🔥 3連擊獎勵：+1 能量！）" : "") + " ｜ " + explanation;
    } else {
        btnElement.classList.add("opt-wrong"); comboCount = 0; fb.style.color = "#ea2b2b";

def get_user_by_token(token: str):
    if not token:
        raise HTTPException(status_code=401, detail="請先登入")
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("SELECT username, energy, xp, streak, last_active_date, history FROM users WHERE token = ?", (token,))
    row = c.fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=401, detail="帳號無效或已被踢出")
    return {"username": row[0], "energy": row[1], "xp": row[2], "streak": row[3], "last_active_date": row[4], "history": row[5] or ""}

@app.get("/", response_class=HTMLResponse)
async def home():
    return HTML_PAGE

@app.post("/register")
async def register(req: AuthReq):
    if len(req.username.strip()) < 2 or len(req.password.strip()) < 4:
        raise HTTPException(status_code=400, detail="帳號至少2字，密碼至少4字")
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("SELECT username FROM users WHERE username = ?", (req.username,))
    if c.fetchone():
        conn.close()
        raise HTTPException(status_code=400, detail="帳號已存在")
    token = secrets.token_hex(16)
    c.execute("INSERT INTO users (username, password_hash, token, energy, xp, streak, last_active_date, history, created_at) VALUES (?, ?, ?, 10, 0, 1, ?, '', ?)",
              (req.username, hash_password(req.password), token, get_today_str(), get_now_str()))
    conn.commit()
    conn.close()
    return {"username": req.username, "token": token, "energy": 10, "xp": 0, "streak": 1}

@app.post("/login")
async def login(req: AuthReq):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("SELECT password_hash, energy, xp, streak FROM users WHERE username = ?", (req.username,))
    row = c.fetchone()
    if not row or row[0] != hash_password(req.password):
        conn.close()
        raise HTTPException(status_code=401, detail="帳號或密碼錯誤")
    token = secrets.token_hex(16)
    c.execute("UPDATE users SET token = ? WHERE username = ?", (token, req.username))
    conn.commit()
    conn.close()
    return {"username": req.username, "token": token, "energy": row[1], "xp": row[2], "streak": row[3]}

@app.get("/me")
async def me(authorization: str = Header(None)):
    return get_user_by_token(authorization)

@app.post("/quiz")
async def generate_quiz(req: QuizReq, authorization: str = Header(None)):
    user = get_user_by_token(authorization)
    if user["energy"] <= 0:
        raise HTTPException(status_code=400, detail="⚡ 能量已耗盡！請使用 XP 兌換能量後繼續闖關。")

    topic = random.choice(TOPICS)
    past_items = [x for x in user["history"].split("|") if x]
    avoid_text = f"絕對禁止出現以下考過的句子：{', '.join(past_items)}" if past_items else ""

    prompt = f"""你是一位專業外語老師。請針對情境主題「{topic}」，出一題實用的「{req.language}」生活對話短句選擇題。
嚴格規定：
1. 絕對禁止出「謝謝、不客氣、你好、再見、Thank you、Hello」這類打招呼或感謝用語！必須是具體的動作、詢問、點餐、買東西或解決問題的實用句子。
2. {avoid_text}
3. 嚴格只回傳純 JSON 格式（不要 markdown 標記）：
{{"question": "請選出這句話的正確中文意思：", "target_phrase": "外語短句", "correct_answer": "正確中文翻譯", "wrong_answers": ["錯誤選項1", "錯誤選項2", "錯誤選項3"], "explanation": "簡短中文解析"}}"""

    try:
        res = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt,
            config=types.GenerateContentConfig(temperature=1.2)
        )
        raw = res.text.strip().replace("```json", "").replace("```", "").strip()
        raw_data = json.loads(raw)

        all_opts = [raw_data["correct_answer"]] + raw_data["wrong_answers"][:3]
        random.shuffle(all_opts)
        ans_idx = all_opts.index(raw_data["correct_answer"])

        quiz_data = {
            "topic": topic,
            "question": raw_data["question"],
            "target_phrase": raw_data["target_phrase"],
            "options": all_opts,
            "answer_index": ans_idx,
            "explanation": raw_data["explanation"]
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"AI 出題失敗，請重試 ({str(e)})")

    past_items.append(quiz_data["target_phrase"])
    new_history = "|".join(past_items[-20:])
    new_energy = user["energy"] - 1

    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("UPDATE users SET energy = ?, history = ? WHERE username = ?", (new_energy, new_history, user["username"]))
    conn.commit()
    conn.close()
    user["energy"] = new_energy
    return {"quiz": quiz_data, "user": user}

@app.post("/answer")
async def submit_answer(req: AnswerReq, authorization: str = Header(None)):
    user = get_user_by_token(authorization)
    today = get_today_str()
    yesterday = get_yesterday_str()
    streak = user["streak"]
    if user["last_active_date"] == yesterday:
        streak += 1
    elif user["last_active_date"] != today:
        streak = 1
    xp = user["xp"] + (15 if req.correct else 0)
    energy = user["energy"]
    if req.correct and req.combo > 0 and req.combo % 3 == 0:
        energy = min(10, energy + 1)
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("UPDATE users SET xp = ?, energy = ?, streak = ?, last_active_date = ? WHERE username = ?",
              (xp, energy, streak, today, user["username"]))
    conn.commit()
    conn.close()
    user.update({"xp": xp, "energy": energy, "streak": streak})
    return user

@app.post("/exchange")
async def exchange_energy(req: ExchangeReq, authorization: str = Header(None)):
    user = get_user_by_token(authorization)
    if user["xp"] < req.cost_xp:
        raise HTTPException(status_code=400, detail="🏆 XP 積分不足（需要 30 XP 才能兌換能量）！")
    if user["energy"] >= 10:
        raise HTTPException(status_code=400, detail="⚡ 能量目前已經是滿的（10/10）囉！")
    new_xp = user["xp"] - req.cost_xp
    new_energy = min(10, user["energy"] + req.gain_energy)
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("UPDATE users SET xp = ?, energy = ? WHERE username = ?", (new_xp, new_energy, user["username"]))
    conn.commit()
    conn.close()
    user.update({"xp": new_xp, "energy": new_energy})
    return user
