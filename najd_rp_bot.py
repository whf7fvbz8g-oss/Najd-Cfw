"""
NAJD ROLEPLAY — Discord-only RP city system
Python 3.10+ | discord.py 2.x | SQLite

Install: pip install -r requirements.txt
Run:     python najd_rp_bot.py

Environment variables:
  BOT_TOKEN  (required)
  GUILD_ID   (optional; Discord server ID for fast slash-command sync)

All characters, money, jobs, vehicles, and legal records are fictional game data.
Do not enter real personal, financial, or sensitive information.
"""

import os
import sqlite3
import random
import logging
from datetime import datetime, timezone

import discord
from discord import app_commands
from discord.ext import commands

TOKEN = os.getenv("BOT_TOKEN", "").strip()
GUILD_ID = os.getenv("GUILD_ID", "").strip()
DB_PATH = os.getenv("DB_PATH", "najd_roleplay.sqlite3")
BRAND = "NAJD ROLEPLAY | نجد للحياة الواقعية"
GOLD = discord.Color.from_rgb(177, 139, 65)

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("najd-rp")

JOBS = {
    "عاطل": 0,
    "موظف مدني": 500,
    "ميكانيكي": 800,
    "مسعف": 1000,
    "شرطي": 1200,
    "محامٍ": 1100,
    "تاجر": 900,
}
START_CASH = 1500
START_BANK = 5000

def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con

def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS characters(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER NOT NULL,
          slot INTEGER NOT NULL DEFAULT 1,
          first_name TEXT NOT NULL, second_name TEXT NOT NULL,
          family_name TEXT NOT NULL, age INTEGER NOT NULL,
          birth_date TEXT NOT NULL, nationality TEXT NOT NULL,
          gender TEXT NOT NULL, birthplace TEXT NOT NULL,
          job TEXT NOT NULL DEFAULT 'عاطل',
          bio TEXT NOT NULL DEFAULT '',
          cash INTEGER NOT NULL DEFAULT 1500,
          bank INTEGER NOT NULL DEFAULT 5000,
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          UNIQUE(user_id, slot)
        );
        CREATE TABLE IF NOT EXISTS transactions(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          character_id INTEGER NOT NULL,
          kind TEXT NOT NULL, amount INTEGER NOT NULL,
          note TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          FOREIGN KEY(character_id) REFERENCES characters(id)
        );
        CREATE TABLE IF NOT EXISTS vehicles(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          character_id INTEGER NOT NULL,
          model TEXT NOT NULL, plate TEXT NOT NULL UNIQUE,
          price INTEGER NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          FOREIGN KEY(character_id) REFERENCES characters(id)
        );
        CREATE TABLE IF NOT EXISTS fines(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          character_id INTEGER NOT NULL, reason TEXT NOT NULL,
          amount INTEGER NOT NULL, issuer_id INTEGER NOT NULL,
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          FOREIGN KEY(character_id) REFERENCES characters(id)
        );
        CREATE TABLE IF NOT EXISTS audit(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          actor_id INTEGER NOT NULL, action TEXT NOT NULL,
          details TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """)
        c.commit()

def audit(actor, action, details):
    with db() as c:
        c.execute("INSERT INTO audit(actor_id,action,details) VALUES(?,?,?)",
                  (actor, action, details))
        c.commit()

def embed(title, description=""):
    e = discord.Embed(title=title, description=description, color=GOLD)
    e.set_footer(text=BRAND + " • بيانات خيالية داخل الرول بلاي")
    e.timestamp = datetime.now(timezone.utc)
    return e

def get_character(user_id, slot=1):
    with db() as c:
        return c.execute("SELECT * FROM characters WHERE user_id=? AND slot=?",
                         (user_id, slot)).fetchone()

def get_character_by_id(cid):
    with db() as c:
        return c.execute("SELECT * FROM characters WHERE id=?", (cid,)).fetchone()

def staff_check():
    async def predicate(interaction: discord.Interaction):
        if not isinstance(interaction.user, discord.Member):
            raise app_commands.CheckFailure("هذا الأمر متاح داخل السيرفر فقط.")
        if not (interaction.user.guild_permissions.administrator or
                interaction.user.guild_permissions.manage_guild):
            raise app_commands.CheckFailure("هذا الأمر مخصص لإدارة المدينة.")
        return True
    return app_commands.check(predicate)

intents = discord.Intents.default()
bot = commands.Bot(command_prefix="!", intents=intents)

# ---------- Identity creation: two Discord modal screens ----------

class IdentityDetails(discord.ui.Modal, title="هوية نجد — المعلومات الإضافية"):
    nationality = discord.ui.TextInput(label="الجنسية للشخصية", placeholder="مثال: سعودي", max_length=40)
    gender = discord.ui.TextInput(label="الجنس للشخصية", placeholder="ذكر / أنثى", max_length=20)
    birthplace = discord.ui.TextInput(label="مكان الميلاد داخل عالم اللعبة", max_length=60)
    bio = discord.ui.TextInput(label="نبذة عن الشخصية", style=discord.TextStyle.paragraph,
                               required=False, max_length=250)

    def __init__(self, first):
        super().__init__()
        self.first = first

    async def on_submit(self, interaction: discord.Interaction):
        vals = {**self.first, "nationality": self.nationality.value.strip(),
                "gender": self.gender.value.strip(), "birthplace": self.birthplace.value.strip(),
                "bio": self.bio.value.strip()}
        with db() as c:
            slot = c.execute("SELECT COALESCE(MAX(slot),0)+1 AS n FROM characters WHERE user_id=?",
                             (interaction.user.id,)).fetchone()["n"]
            # One character per user by default; staff can raise the limit in a future version.
            if slot > 1:
                await interaction.response.send_message(
                    "لديك شخصية مسجلة بالفعل. استخدم /شخصيتي لعرضها.", ephemeral=True)
                return
            cur = c.execute("""INSERT INTO characters
              (user_id,slot,first_name,second_name,family_name,age,birth_date,nationality,
               gender,birthplace,bio,cash,bank)
              VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
              (interaction.user.id, slot, vals["first_name"], vals["second_name"],
               vals["family_name"], vals["age"], vals["birth_date"], vals["nationality"],
               vals["gender"], vals["birthplace"], vals["bio"], START_CASH, START_BANK))
            cid = cur.lastrowid
            c.commit()
        audit(interaction.user.id, "إنشاء شخصية", f"character_id={cid}")
        ch = get_character_by_id(cid)
        e = embed("🪪 تم إصدار هوية نجد", "أهلاً بك في مدينة نجد. تم إنشاء شخصيتك بنجاح.")
        e.add_field(name="رقم الهوية", value=f"NJ-{cid:06d}", inline=True)
        e.add_field(name="الاسم الكامل", value=f'{ch["first_name"]} {ch["second_name"]} {ch["family_name"]}', inline=True)
        e.add_field(name="العمر", value=str(ch["age"]), inline=True)
        e.add_field(name="الجنسية", value=ch["nationality"], inline=True)
        e.add_field(name="مكان الميلاد", value=ch["birthplace"], inline=True)
        e.add_field(name="الرصيد الابتدائي", value=f'نقداً: ${START_CASH:,}\nالبنك: ${START_BANK:,}', inline=False)
        await interaction.response.send_message(embed=e, ephemeral=True)

class IdentityBasics(discord.ui.Modal, title="هوية نجد — المعلومات الأساسية"):
    first_name = discord.ui.TextInput(label="الاسم الأول للشخصية", max_length=30)
    second_name = discord.ui.TextInput(label="الاسم الثاني للشخصية", max_length=30)
    family_name = discord.ui.TextInput(label="اسم العائلة للشخصية", max_length=40)
    age = discord.ui.TextInput(label="عمر الشخصية", placeholder="مثال: 24", max_length=3)
    birth_date = discord.ui.TextInput(label="تاريخ ميلاد الشخصية", placeholder="2002/05/12", max_length=20)

    async def on_submit(self, interaction: discord.Interaction):
        age = self.age.value.strip()
        if not age.isdigit() or not 16 <= int(age) <= 100:
            await interaction.response.send_message("أدخل عمراً خيالياً بين 16 و100.", ephemeral=True)
            return
        first = {"first_name": self.first_name.value.strip(),
                 "second_name": self.second_name.value.strip(),
                 "family_name": self.family_name.value.strip(),
                 "age": int(age), "birth_date": self.birth_date.value.strip()}
        await interaction.response.send_modal(IdentityDetails(first))

class IdentityPanel(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="إنشاء هوية", emoji="🪪",
                       style=discord.ButtonStyle.success, custom_id="najd:identity:create")
    async def create_identity(self, interaction: discord.Interaction, button: discord.ui.Button):
        if get_character(interaction.user.id):
            await interaction.response.send_message(
                "لديك هوية بالفعل. استخدم /شخصيتي لعرضها.", ephemeral=True)
            return
        await interaction.response.send_modal(IdentityBasics())

# ---------- Startup and identity commands ----------

@bot.event
async def on_ready():
    init_db()
    if not getattr(bot, "commands_synced", False):
        try:
            if GUILD_ID.isdigit():
                guild = discord.Object(id=int(GUILD_ID))
                bot.tree.copy_global_to(guild=guild)
                await bot.tree.sync(guild=guild)
            else:
                await bot.tree.sync()
            bot.commands_synced = True
        except Exception:
            log.exception("Command sync failed")
    bot.add_view(IdentityPanel())
    log.info("Najd RP online as %s", bot.user)

@bot.tree.command(name="لوحة_الهويات", description="إرسال لوحة إنشاء هوية جديدة")
@staff_check()
async def identity_panel(interaction: discord.Interaction):
    e = embed("🏙️ نظام الهويات | نجد للحياة الواقعية",
              "اضغط زر إنشاء هوية وأكمل الأسئلة. استخدم بيانات خيالية للشخصية فقط.")
    await interaction.response.send_message(embed=e, view=IdentityPanel())

@bot.tree.command(name="شخصيتي", description="عرض بطاقة شخصيتك")
async def my_character(interaction: discord.Interaction):
    ch = get_character(interaction.user.id)
    if not ch:
        await interaction.response.send_message("لا توجد شخصية. اطلب من الإدارة لوحة الهويات.", ephemeral=True)
        return
    e = embed(f'🪪 بطاقة الهوية NJ-{ch["id"]:06d}')
    e.add_field(name="الاسم", value=f'{ch["first_name"]} {ch["second_name"]} {ch["family_name"]}', inline=False)
    for label, key in [("العمر","age"),("الميلاد","birth_date"),("الجنسية","nationality"),
                       ("الجنس","gender"),("مكان الميلاد","birthplace"),("الوظيفة","job")]:
        e.add_field(name=label, value=str(ch[key]), inline=True)
    e.add_field(name="النبذة", value=ch["bio"] or "—", inline=False)
    await interaction.response.send_message(embed=e, ephemeral=True)

# ---------- Economy ----------

@bot.tree.command(name="رصيدي", description="عرض أموالك النقدية والبنكية")
async def balance(interaction: discord.Interaction):
    ch = get_character(interaction.user.id)
    if not ch:
        await interaction.response.send_message("أنشئ هويتك أولاً.", ephemeral=True); return
    e = embed("💳 الحساب المالي")
    e.add_field(name="النقد", value=f'${ch["cash"]:,}')
    e.add_field(name="البنك", value=f'${ch["bank"]:,}')
    e.add_field(name="إجمالي الثروة", value=f'${ch["cash"]+ch["bank"]:,}')
    await interaction.response.send_message(embed=e, ephemeral=True)

@bot.tree.command(name="إيداع", description="إيداع أموال نقدية في البنك")
@app_commands.describe(المبلغ="المبلغ المراد إيداعه")
async def deposit(interaction: discord.Interaction, المبلغ: app_commands.Range[int, 1, 1000000]):
    ch = get_character(interaction.user.id)
    if not ch:
        await interaction.response.send_message("أنشئ هويتك أولاً.", ephemeral=True); return
    if ch["cash"] < المبلغ:
        await interaction.response.send_message("رصيدك النقدي لا يكفي.", ephemeral=True); return
    with db() as c:
        c.execute("UPDATE characters SET cash=cash-?, bank=bank+? WHERE id=?",
                  (المبلغ, المبلغ, ch["id"]))
        c.execute("INSERT INTO transactions(character_id,kind,amount,note) VALUES(?,?,?,?)",
                  (ch["id"], "إيداع", المبلغ, "إيداع نقدي"))
        c.commit()
    await interaction.response.send_message(f"تم إيداع ${المبلغ:,} في حسابك البنكي.", ephemeral=True)

@bot.tree.command(name="سحب", description="سحب أموال من البنك")
@app_commands.describe(المبلغ="المبلغ المراد سحبه")
async def withdraw(interaction: discord.Interaction, المبلغ: app_commands.Range[int, 1, 1000000]):
    ch = get_character(interaction.user.id)
    if not ch:
        await interaction.response.send_message("أنشئ هويتك أولاً.", ephemeral=True); return
    if ch["bank"] < المبلغ:
        await interaction.response.send_message("رصيد البنك لا يكفي.", ephemeral=True); return
    with db() as c:
        c.execute("UPDATE characters SET cash=cash+?, bank=bank-? WHERE id=?",
                  (المبلغ, المبلغ, ch["id"]))
        c.execute("INSERT INTO transactions(character_id,kind,amount,note) VALUES(?,?,?,?)",
                  (ch["id"], "سحب", المبلغ, "سحب نقدي"))
        c.commit()
    await interaction.response.send_message(f"تم سحب ${المبلغ:,}.", ephemeral=True)

@bot.tree.command(name="تحويل", description="تحويل أموال إلى لاعب آخر")
@app_commands.describe(المستلم="الشخص المستلم", المبلغ="قيمة التحويل")
async def transfer(interaction: discord.Interaction, المستلم: discord.Member,
                   المبلغ: app_commands.Range[int, 1, 100000]):
    if المستلم.id == interaction.user.id or المستلم.bot:
        await interaction.response.send_message("اختر لاعباً آخر.", ephemeral=True); return
    sender, receiver = get_character(interaction.user.id), get_character(المستلم.id)
    if not sender or not receiver:
        await interaction.response.send_message("يجب أن يمتلك الطرفان هوية.", ephemeral=True); return
    if sender["cash"] < المبلغ:
        await interaction.response.send_message("لا تملك المبلغ نقداً.", ephemeral=True); return
    with db() as c:
        c.execute("UPDATE characters SET cash=cash-? WHERE id=?", (المبلغ, sender["id"]))
        c.execute("UPDATE characters SET cash=cash+? WHERE id=?", (المبلغ, receiver["id"]))
        c.execute("INSERT INTO transactions(character_id,kind,amount,note) VALUES(?,?,?,?)",
                  (sender["id"], "تحويل صادر", المبلغ, f"إلى {المستلم.id}"))
        c.execute("INSERT INTO transactions(character_id,kind,amount,note) VALUES(?,?,?,?)",
                  (receiver["id"], "تحويل وارد", المبلغ, f"من {interaction.user.id}"))
        c.commit()
    await interaction.response.send_message(f"تم تحويل ${المبلغ:,} إلى {المستلم.mention}.")

# ---------- Jobs, salary and admin tools ----------

@bot.tree.command(name="الوظائف", description="عرض الوظائف المتاحة ورواتبها")
async def jobs(interaction: discord.Interaction):
    e = embed("💼 وظائف مدينة نجد")
    e.description = "\n".join(f"**{name}** — راتب ${salary:,}" for name, salary in JOBS.items())
    await interaction.response.send_message(embed=e, ephemeral=True)

@bot.tree.command(name="توظيف", description="تعيين وظيفة لشخصية لاعب")
@staff_check()
@app_commands.describe(اللاعب="اللاعب", الوظيفة="المسمى الوظيفي")
async def set_job(interaction: discord.Interaction, اللاعب: discord.Member,
                  الوظيفة: app_commands.Choice[str]):
    ch = get_character(اللاعب.id)
    if not ch:
        await interaction.response.send_message("اللاعب لا يملك هوية.", ephemeral=True); return
    with db() as c:
        c.execute("UPDATE characters SET job=? WHERE id=?", (الوظيفة.value, ch["id"]))
        c.commit()
    audit(interaction.user.id, "تعيين وظيفة", f"{اللاعب.id}:{الوظيفة.value}")
    await interaction.response.send_message(f"تم تعيين {اللاعب.mention} بوظيفة **{الوظيفة.value}**.")

@set_job.autocomplete("الوظيفة")
async def job_autocomplete(interaction: discord.Interaction, current: str):
    return [app_commands.Choice(name=j, value=j) for j in JOBS if current.lower() in j.lower()][:25]

@bot.tree.command(name="صرف_راتب", description="صرف راتب الوظيفة لشخصيتك")
async def salary(interaction: discord.Interaction):
    ch = get_character(interaction.user.id)
    if not ch:
        await interaction.response.send_message("أنشئ هويتك أولاً.", ephemeral=True); return
    amount = JOBS.get(ch["job"], 0)
    if amount <= 0:
        await interaction.response.send_message("لا تملك وظيفة براتب حالياً.", ephemeral=True); return
    with db() as c:
        c.execute("UPDATE characters SET bank=bank+? WHERE id=?", (amount, ch["id"]))
        c.execute("INSERT INTO transactions(character_id,kind,amount,note) VALUES(?,?,?,?)",
                  (ch["id"], "راتب", amount, ch["job"]))
        c.commit()
    await interaction.response.send_message(f"تم إيداع راتبك: **${amount:,}** في البنك.")

# ---------- Vehicles ----------

@bot.tree.command(name="شراء_مركبة", description="شراء مركبة خيالية من معرض المدينة")
@app_commands.describe(الموديل="اسم المركبة داخل اللعبة", السعر="سعرها بالدولار داخل اللعبة")
async def buy_vehicle(interaction: discord.Interaction, الموديل: str,
                      السعر: app_commands.Range[int, 100, 1000000]):
    ch = get_character(interaction.user.id)
    if not ch:
        await interaction.response.send_message("أنشئ هويتك أولاً.", ephemeral=True); return
    if ch["bank"] < السعر:
        await interaction.response.send_message("رصيد البنك لا يكفي.", ephemeral=True); return
    plate = "NJD-" + str(random.randint(1000, 9999))
    with db() as c:
        c.execute("UPDATE characters SET bank=bank-? WHERE id=?", (السعر, ch["id"]))
        c.execute("INSERT INTO vehicles(character_id,model,plate,price) VALUES(?,?,?,?)",
                  (ch["id"], الموديل[:60], plate, السعر))
        c.execute("INSERT INTO transactions(character_id,kind,amount,note) VALUES(?,?,?,?)",
                  (ch["id"], "شراء مركبة", السعر, الموديل[:60]))
        c.commit()
    await interaction.response.send_message(f"تم شراء **{الموديل}** بنجاح. لوحة المركبة: `{plate}`")

@bot.tree.command(name="مركباتي", description="عرض المركبات المسجلة باسم شخصيتك")
async def my_vehicles(interaction: discord.Interaction):
    ch = get_character(interaction.user.id)
    if not ch:
        await interaction.response.send_message("أنشئ هويتك أولاً.", ephemeral=True); return
    with db() as c:
        rows = c.execute("SELECT model,plate,price FROM vehicles WHERE character_id=? ORDER BY id DESC",
                         (ch["id"],)).fetchall()
    e = embed("🚘 مركباتي")
    e.description = "\n".join(f"**{r['model']}** | `{r['plate']}` | ${r['price']:,}" for r in rows) or "لا توجد مركبات مسجلة."
    await interaction.response.send_message(embed=e, ephemeral=True)

# ---------- Legal RP records ----------

@bot.tree.command(name="مخالفة", description="تسجيل مخالفة رول بلاي لشخصية")
@app_commands.describe(اللاعب="صاحب الشخصية", السبب="سبب المخالفة", المبلغ="قيمة الغرامة")
@staff_check()
async def fine(interaction: discord.Interaction, اللاعب: discord.Member, السبب: str,
               المبلغ: app_commands.Range[int, 1, 100000]):
    ch = get_character(اللاعب.id)
    if not ch:
        await interaction.response.send_message("اللاعب لا يملك هوية.", ephemeral=True); return
    if ch["bank"] < المبلغ:
        await interaction.response.send_message("رصيد البنك لا يكفي لتسديد الغرامة.", ephemeral=True); return
    with db() as c:
        c.execute("UPDATE characters SET bank=bank-? WHERE id=?", (المبلغ, ch["id"]))
        c.execute("INSERT INTO fines(character_id,reason,amount,issuer_id) VALUES(?,?,?,?)",
                  (ch["id"], السبب[:250], المبلغ, interaction.user.id))
        c.commit()
    audit(interaction.user.id, "تسجيل مخالفة", f"{ch['id']}:{المبلغ}:{السبب[:100]}")
    await interaction.response.send_message(f"تم تسجيل مخالفة على {اللاعب.mention} بقيمة ${المبلغ:,}.")

@bot.tree.command(name="سجل_مخالفاتي", description="عرض مخالفات شخصيتك")
async def my_fines(interaction: discord.Interaction):
    ch = get_character(interaction.user.id)
    if not ch:
        await interaction.response.send_message("أنشئ هويتك أولاً.", ephemeral=True); return
    with db() as c:
        rows = c.execute("SELECT reason,amount,created_at FROM fines WHERE character_id=? ORDER BY id DESC LIMIT 10",
                         (ch["id"],)).fetchall()
    e = embed("📄 سجل المخالفات")
    e.description = "\n".join(f"${r['amount']:,} — {r['reason']} ({r['created_at']})" for r in rows) or "لا توجد مخالفات."
    await interaction.response.send_message(embed=e, ephemeral=True)

# ---------- Admin overview and errors ----------

@bot.tree.command(name="إحصائيات_المدينة", description="عرض إحصائيات مدينة نجد")
@staff_check()
async def city_stats(interaction: discord.Interaction):
    with db() as c:
        chars = c.execute("SELECT COUNT(*) n FROM characters").fetchone()["n"]
        cars = c.execute("SELECT COUNT(*) n FROM vehicles").fetchone()["n"]
        cash = c.execute("SELECT COALESCE(SUM(cash+bank),0) n FROM characters").fetchone()["n"]
    e = embed("📊 إحصائيات مدينة نجد")
    e.add_field(name="الشخصيات", value=str(chars))
    e.add_field(name="المركبات", value=str(cars))
    e.add_field(name="إجمالي الأموال", value=f"${cash:,}")
    await interaction.response.send_message(embed=e, ephemeral=True)

@bot.tree.error
async def command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    if isinstance(error, app_commands.CheckFailure):
        msg = str(error) or "لا تملك الصلاحية."
    else:
        log.exception("Command error", exc_info=error)
        msg = "حدث خطأ أثناء تنفيذ الأمر. راجع سجلات الاستضافة."
    if interaction.response.is_done():
        await interaction.followup.send(msg, ephemeral=True)
    else:
        await interaction.response.send_message(msg, ephemeral=True)

if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("ضع BOT_TOKEN في متغيرات البيئة في الاستضافة.")
    init_db()
    bot.run(TOKEN)
