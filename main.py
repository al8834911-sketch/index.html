import os, json, asyncio, threading, secrets
from flask import (Flask, request, redirect, session, render_template,
                   send_from_directory, flash, abort)
from werkzeug.utils import secure_filename
import discord
from discord import app_commands

BASE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.join(BASE, "scripts")
CFG = os.path.join(BASE, "config.json")
os.makedirs(FILES, exist_ok=True)

ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
MAX_DISCORD_MB = 9


def load_cfg():
    try:
        with open(CFG) as f:
            return json.load(f)
    except Exception:
        return {}


def save_cfg(d):
    with open(CFG, "w") as f:
        json.dump(d, f)


cfg = load_cfg()
if "secret" not in cfg:
    cfg["secret"] = secrets.token_hex(32)
    save_cfg(cfg)


def list_files():
    return sorted(f for f in os.listdir(FILES)
                  if os.path.isfile(os.path.join(FILES, f)))


bot = {"client": None, "loop": None, "thread": None, "status": "متوقف"}


def make_client():
    client = discord.Client(intents=discord.Intents.default())
    tree = app_commands.CommandTree(client)

    async def ac(interaction: discord.Interaction, current: str):
        return [app_commands.Choice(name=f, value=f)
                for f in list_files() if current.lower() in f.lower()][:25]

    def is_owner(interaction: discord.Interaction) -> bool:
        return (interaction.guild is not None
                and interaction.user.id == interaction.guild.owner_id)

    @tree.command(name="تنزيل_سورسات", description="تنزيل السورسات من الموقع (لصاحب السيرفر فقط)")
    @app_commands.guild_only()
    @app_commands.autocomplete(name=ac)
    async def script(interaction: discord.Interaction, name: str):
        if not is_owner(interaction):
            return await interaction.response.send_message(
                "هذا الأمر لصاحب السيرفر فقط ❌", ephemeral=True)
        if name not in list_files():
            return await interaction.response.send_message(
                "الملف مو موجود", ephemeral=True)
        path = os.path.join(FILES, name)
        if os.path.getsize(path) > MAX_DISCORD_MB * 1024 * 1024:
            return await interaction.response.send_message(
                "الملف كبير على ديسكورد", ephemeral=True)
        await interaction.response.send_message(
            file=discord.File(path), ephemeral=True)

    @tree.command(name="scripts", description="عرض كل الملفات المتوفرة (لصاحب السيرفر)")
    @app_commands.guild_only()
    async def scripts(interaction: discord.Interaction):
        if not is_owner(interaction):
            return await interaction.response.send_message(
                "هذا الأمر لصاحب السيرفر فقط ❌", ephemeral=True)
        fl = list_files()
        text = "\n".join(f"• {f}" for f in fl) or "ما في ملفات بعد"
        await interaction.response.send_message(text[:1900], ephemeral=True)

    @client.event
    async def on_ready():
        await tree.sync()
        bot["status"] = f"شغال ✅ ({client.user})"

    return client


def run_bot(token):
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    c = make_client()
    bot.update(client=c, loop=loop, status="جاري التشغيل...")
    try:
        loop.run_until_complete(c.start(token))
    except discord.LoginFailure:
        bot["status"] = "التوكن غلط ❌"
    except Exception as e:
        bot["status"] = f"خطأ: {e}"
    else:
        bot["status"] = "متوقف"
    finally:
        loop.close()


def start_bot():
    token = cfg.get("token") or os.environ.get("DISCORD_TOKEN")
    if not token:
        return False
    stop_bot()
    t = threading.Thread(target=run_bot, args=(token,), daemon=True)
    bot["thread"] = t
    t.start()
    return True


def stop_bot():
    c, l, t = bot["client"], bot["loop"], bot["thread"]
    if c and l and not l.is_closed():
        try:
            asyncio.run_coroutine_threadsafe(c.close(), l).result(timeout=10)
        except Exception:
            pass
    if t:
        t.join(timeout=10)
    bot["status"] = "متوقف"


app = Flask(__name__)
app.secret_key = cfg["secret"]
app.config["MAX_CONTENT_LENGTH"] = 200 * 1024 * 1024


def logged():
    return (not ADMIN_PASSWORD) or session.get("ok") is True


def need_login():
    if not logged():
        abort(403)


@app.route("/")
def index():
    t = cfg.get("token")
    hint = f"••••{t[-4:]}" if t else "غير محدد"
    return render_template("index.html", logged=logged(), files=list_files(),
                           status=bot["status"], token_hint=hint,
                           has_pw=bool(ADMIN_PASSWORD))


@app.post("/login")
def login():
    if secrets.compare_digest(request.form.get("password", ""), ADMIN_PASSWORD):
        session["ok"] = True
    else:
        flash("كلمة المرور غلط")
    return redirect("/")


@app.post("/logout")
def logout():
    session.clear()
    return redirect("/")


@app.post("/token")
def set_token():
    need_login()
    cfg["token"] = request.form["token"].strip()
    save_cfg(cfg)
    flash("تم حفظ التوكن، اضغط تشغيل")
    return redirect("/")


@app.post("/upload")
def upload():
    need_login()
    n = 0
    for f in request.files.getlist("files"):
        name = secure_filename(f.filename or "")
        if name:
            f.save(os.path.join(FILES, name))
            n += 1
    flash(f"تم رفع {n} ملف")
    return redirect("/")


@app.post("/delete")
def delete():
    need_login()
    name = secure_filename(request.form["name"])
    p = os.path.join(FILES, name)
    if os.path.isfile(p):
        os.remove(p)
    return redirect("/")


@app.post("/bot/start")
def bot_start():
    need_login()
    if not start_bot():
        flash("حط التوكن أول")
    return redirect("/")


@app.post("/bot/stop")
def bot_stop():
    need_login()
    stop_bot()
    return redirect("/")


if cfg.get("token") or os.environ.get("DISCORD_TOKEN"):
    start_bot()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
