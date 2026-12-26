import os, sqlite3, hashlib, secrets, json, random
from datetime import datetime, timezone, timedelta
from fastapi import FastAPI, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from google import genai
from google.genai import types

app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))
DB_FILE = "lingo.db"
TW_TZ = timezone(timedelta(hours=8))

SCENARIOS = [
    "在咖啡廳點冰美式與甜點", "在機場櫃檯辦理行李託運", "在飯店詢問早餐時間與Wi-Fi密碼",
    "在捷運站詢問怎麼轉車", "在便利商店結帳與加熱食物", "在餐廳請服務生推薦招牌菜並結帳",
    "在服飾店詢問是否有其他尺寸或顏色", "在藥局向藥師描述頭痛或感冒症狀", "在辦公室向同事借用文具",
    "在銀行櫃檯辦理外幣兌換", "在超市尋找牛奶、麵包與生鮮區", "在計程車上告訴司機目的地",
    "在電影院購買兩張晚場電影票", "在郵局寄送國際包裹", "向路人詢問附近的洗手間或提款機"
]

def get_today(): return datetime.now(TW_TZ).strftime("%Y-%m-%d")
def get_yesterday(): return (datetime.now(TW_TZ) - timedelta(days=1)).strftime("%Y-%m-%d")
def hash_pwd(p): return hashlib.sha256(p.encode()).hexdigest()

def init_db():
    conn = sqlite3.connect(DB_FILE)
    conn.execute("CREATE TABLE IF NOT EXISTS users (username TEXT PRIMARY KEY, password_hash TEXT, token TEXT, energy INT DEFAULT 10, xp INT DEFAULT 0, streak INT DEFAULT 0, last_date TEXT DEFAULT '', history TEXT DEFAULT '')")
    conn.commit()
    conn.close()

init_db()

class AuthReq(BaseModel): username: str; password: str
class QuizReq(BaseModel): language: str
class AnsReq(BaseModel): correct: bool; combo: int

HTML = """<!DOCTYPE html><html lang="zh-TW"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"><title>AI 能量語言學習</title>
<style>body{font-family:sans-serif;max-width:520px;margin:20px auto;padding:0 15px;background:#f0f4f8;color:#333}.card{background:#fff;padding:22px;border-radius:16px;box-shadow:0 4px 12px rgba(0,0,0,.08)}.hidden{display:none!important}input,select{width:100%;box-sizing:border-box;padding:12px;margin:8px 0;border:2px solid #e2e8f0;border-radius:10px;font-size:16px}button{width:100%;padding:12px;margin-top:10px;border:none;border-radius:12px;font-size:16px;font-weight:bold;cursor:pointer}.g{background:#58cc02;color:#fff}.b{background:#1cb0f6;color:#fff}.y{background:#ffc800;color:#444}.bar{display:flex;justify-content:space-between;background:#fff;padding:12px 16px;border-radius:14px;margin-bottom:15px;font-weight:bold}.badge{display:inline-block;background:#e0f2fe;color:#0284c7;padding:4px 12px;border-radius:20px;font-size:13px;font-weight:bold;margin-bottom:10px}.opt{background:#fff;color:#333;border:2px solid #e2e8f0;text-align:left;padding:12px;margin-top:8px}.ok{background:#d7ffb8!important;border-color:#58cc02!important}.no{background:#ffdfe0!important;border-color:#ff4b4b!important}</style></head><body>
<div id="auth" class="card" style="text-align:center;margin-top:40px"><h2>🦉 AI 能量語言學習站</h2><input id="un" placeholder="輸入學員帳號"><input id="pw" type="password" placeholder="輸入密碼"><button class="g" onclick="auth('/login')">登入學習</button><button class="b" onclick="auth('/register')">建立新帳號</button><p id="err" style="color:red"></p></div>
<div id="app" class="hidden"><div class="bar"><span style="color:#ff9600">🔥 連勝 <span id="st">0</span> 天</span><span style="color:#1cb0f6">⚡ 能量 <span id="en">10</span>/10</span><span style="color:#58cc02">🏆 <span id="xp">0</span> XP</span></div>
<div class="card"><div style="display:flex;justify-content:space-between;align-items:center"><b>學員：<span id="me"></span></b><button onclick="logout()" style="width:auto;padding:5px 12px;margin:0;background:#94a3b8;color:#fff;font-size:13px">登出</button></div>
<select id="lang"><option value="英文">🇺🇸 實用英文</option><option value="日文">🇯🇵 旅遊日文</option><option value="韓文">🇰🇷 生活韓文</option></select>
<button id="qbtn" class="g" onclick="getQuiz()">⚡ 消耗 1 能量開始出題</button><button class="y" onclick="exEn()">🔄 兌換能量（30 XP 換 +5 能量）</button>
<div id="qbox" class="hidden" style="margin-top:18px;border-top:2px dashed #e2e8f0;padding-top:15px"><div id="qtop" class="badge"></div><div style="font-size:18px;font-weight:bold"><span id="qt"></span> <button onclick="spk()" style="width:auto;padding:4px 12px;margin:0;background:#1cb0f6;color:#fff;border-radius:15px;font-size:13px">🔊 發音</button></div><div id="qp" style="font-size:21px;color:#1cb0f6;font-weight:bold;margin:10px 0"></div><div id="opts"></div><div id="fb" style="margin-top:12px;font-weight:bold"></div></div></div></div>
<script>
let word="",ans=0,combo=0,done=false;
window.onload=()=>{if(localStorage.getItem("lt"))sync()};
function ui(u){document.getElementById("auth").classList.add("hidden");document.getElementById("app").classList.remove("hidden");document.getElementById("me").innerText=u.username;document.getElementById("st").innerText=u.streak;document.getElementById("en").innerText=u.energy;document.getElementById("xp").innerText=u.xp}
function logout(){localStorage.removeItem("lt");location.reload()}
async function auth(p){const username=document.getElementById("un").value.trim(),password=document.getElementById("pw").value.trim();if(!username||!password)return;const r=await fetch(p,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({username,password})});const d=await r.json();if(!r.ok){document.getElementById("err").innerText=d.detail;return}localStorage.setItem("lt",d.token);ui(d)}
async function sync(){const r=await fetch("/me",{headers:{"Authorization":localStorage.getItem("lt")}});if(!r.ok)logout();else ui(await r.json())}
async function getQuiz(){const b=document.getElementById("qbtn");b.disabled=true;b.innerText="AI 老師出題中...";document.getElementById("fb").innerText="";const r=await fetch("/quiz",{method:"POST",headers:{"Content-Type":"application/json","Authorization":localStorage.getItem("lt")},body:JSON.stringify({language:document.getElementById("lang").value})});const d=await r.json();b.disabled=false;b.innerText="⚡ 消耗 1 能量下一題";if(!r.ok){alert(d.detail);return}ui(d.user);done=false;word=d.quiz.target_phrase;ans=d.quiz.answer_index;document.getElementById("qbox").classList.remove("hidden");document.getElementById("qtop").innerText="🎯 場景："+d.quiz.topic;document.getElementById("qt").innerText=d.quiz.question;document.getElementById("qp").innerText=word;const ob=document.getElementById("opts");ob.innerHTML="";d.quiz.options.forEach((o,i)=>{const btn=document.createElement("button");btn.className="opt";btn.innerText=(i+1)+". "+o;btn.onclick=()=>chk(i,btn,d.quiz.explanation);ob.appendChild(btn)});spk()}
async function chk(i,el,exp){if(done)return;done=true;const ok=(i===ans),fb=document.getElementById("fb");if(ok){el.classList.add("ok");combo++;fb.style.color="#46a302";fb.innerText="🎉 答對了！+15 XP"+(combo%3===0?"（🔥 3連擊 +1 能量！）":"")+" ｜ "+exp}else{el.classList.add("no");combo=0;fb.style.color="#ea2b2b";fb.innerText="❌ 答錯囉！正確答案是第 "+(ans+1)+" 項 ｜ "+exp}const r=await fetch("/answer",{method:"POST",headers:{"Content-Type":"application/json","Authorization":localStorage.getItem("lt")},body:JSON.stringify({correct:ok,combo})});if(r.ok)ui(await r.json())}
async function exEn(){const r=await fetch("/exchange",{method:"POST",headers:{"Authorization":localStorage.getItem("lt")}});const d=await r.json();if(!r.ok)alert(d.detail);else{alert("⚡ 兌換成功 +5 能量！");ui(d)}}
function spk(){if(!word)return;const u=new SpeechSynthesisUtterance(word),l=document.getElementById("lang").value;u.lang=l==="日文"?"ja-JP":(l==="韓文"?"ko-KR":"en-US");speechSynthesis.speak(u)}
</script></body></html>"""
def get_u(t):
    if not t: raise HTTPException(401, "請先登入")
    conn = sqlite3.connect(DB_FILE)
    row = conn.execute("SELECT username,energy,xp,streak,last_date,history FROM users WHERE token=?", (t,)).fetchone()
    conn.close()
    if not row: raise HTTPException(401, "請重新登入")
    return {"username": row[0], "energy": row[1], "xp": row[2], "streak": row[3], "last_date": row[4], "history": row[5] or ""}

@app.get("/", response_class=HTMLResponse)
def home(): return HTML

@app.post("/register")
def reg(r: AuthReq):
    if len(r.username.strip()) < 2 or len(r.password.strip()) < 4: raise HTTPException(400, "帳號至少2字，密碼至少4字")
    conn = sqlite3.connect(DB_FILE)
    if conn.execute("SELECT 1 FROM users WHERE username=?", (r.username,)).fetchone(): conn.close(); raise HTTPException(400, "帳號已存在")
    tk = secrets.token_hex(16)
    conn.execute("INSERT INTO users VALUES (?,?,?,10,0,1,?,'')", (r.username, hash_pwd(r.password), tk, get_today()))
    conn.commit(); conn.close()
    return {"username": r.username, "token": tk, "energy": 10, "xp": 0, "streak": 1}

@app.post("/login")
def login(r: AuthReq):
    conn = sqlite3.connect(DB_FILE)
    row = conn.execute("SELECT password_hash,energy,xp,streak FROM users WHERE username=?", (r.username,)).fetchone()
    if not row or row[0] != hash_pwd(r.password): conn.close(); raise HTTPException(401, "帳號或密碼錯誤")
    tk = secrets.token_hex(16)
    conn.execute("UPDATE users SET token=? WHERE username=?", (tk, r.username))
    conn.commit(); conn.close()
    return {"username": r.username, "token": tk, "energy": row[1], "xp": row[2], "streak": row[3]}

@app.get("/me")
def me(authorization: str = Header(None)): return get_u(authorization)

@app.post("/quiz")
def quiz(r: QuizReq, authorization: str = Header(None)):
    u = get_u(authorization)
    if u["energy"] <= 0: raise HTTPException(400, "⚡ 能量已耗盡！請按下方按鈕用 30 XP 兌換能量。")
    sc = random.choice(SCENARIOS)
    past = [x for x in u["history"].split("|") if x]
    avoid = f"禁止出這些句子：{','.join(past)}" if past else ""
    prompt = f"[編號:{random.randint(1000,9999)}] 針對場景「{sc}」出一題「{r.language}」實用對話選擇題。嚴禁出現Thank you、Hello、你好、謝謝等招呼語！{avoid}。只回傳JSON含欄位: question, target_phrase, correct_answer, wrong_answers(3個字串陣列), explanation"
    try:
        res = client.models.generate_content(model="gemini-3.5-flash-lite", contents=prompt, config=types.GenerateContentConfig(temperature=1.3, response_mime_type="application/json"))
        d = json.loads(res.text.strip())
        opts = [d["correct_answer"]] + d["wrong_answers"][:3]
        random.shuffle(opts)
        q = {"topic": sc, "question": d.get("question", "請選出正確中文意思："), "target_phrase": d["target_phrase"], "options": opts, "answer_index": opts.index(d["correct_answer"]), "explanation": d.get("explanation", "")}
    except Exception as e:
        raise HTTPException(500, f"AI出題失敗，請重試: {str(e)}")
    past.append(q["target_phrase"])
    conn = sqlite3.connect(DB_FILE)
    conn.execute("UPDATE users SET energy=?, history=? WHERE username=?", (u["energy"] - 1, "|".join(past[-20:]), u["username"]))
    conn.commit(); conn.close()
    u["energy"] -= 1
    return {"quiz": q, "user": u}

@app.post("/answer")
def ans(r: AnsReq, authorization: str = Header(None)):
    u = get_u(authorization)
    td, yd, st = get_today(), get_yesterday(), u["streak"]
    st = st + 1 if u["last_date"] == yd else (1 if u["last_date"] != td else st)
    xp = u["xp"] + (15 if r.correct else 0)
    en = min(10, u["energy"] + 1) if (r.correct and r.combo > 0 and r.combo % 3 == 0) else u["energy"]
    conn = sqlite3.connect(DB_FILE)
    conn.execute("UPDATE users SET xp=?, energy=?, streak=?, last_date=? WHERE username=?", (xp, en, st, td, u["username"]))
    conn.commit(); conn.close()
    u.update({"xp": xp, "energy": en, "streak": st})
    return u

@app.post("/exchange")
def ex(authorization: str = Header(None)):
    u = get_u(authorization)
    if u["xp"] < 30: raise HTTPException(400, "🏆 XP 不足 30 點，無法兌換！")
    if u["energy"] >= 10: raise HTTPException(400, "⚡ 能量已經是滿格 10/10 囉！")
    conn = sqlite3.connect(DB_FILE)
    conn.execute("UPDATE users SET xp=?, energy=? WHERE username=?", (u["xp"] - 30, min(10, u["energy"] + 5), u["username"]))
    conn.commit(); conn.close()
    u.update({"xp": u["xp"] - 30, "energy": min(10, u["energy"] + 5)})
    return u
