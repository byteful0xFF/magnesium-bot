import discord
from discord import option
import random
import asyncio
import os
import urllib.request
import urllib.parse
import json
import aiohttp

# ── Config (set these in Railway's environment variables) ─────────────────────
BOT_TOKEN   = os.environ["BOT_TOKEN"]
WEBHOOK_URL = os.environ.get("WEBHOOK_URL")   # optional — only used by /report

# ── Bot setup ─────────────────────────────────────────────────────────────────
intents = discord.Intents.default()
intents.message_content = True
bot = discord.Bot(intents=intents)

# ─────────────────────────────────────────────────────────────────────────────
# Fun / Silly
# ─────────────────────────────────────────────────────────────────────────────

@bot.slash_command(name="explosion", description="💥 BOOM!")
async def explosion(ctx):
    await ctx.respond("💥" * random.randint(15, 40))


@bot.slash_command(name="hello", description="Say hello!")
async def hello(ctx):
    await ctx.respond(f"Hello, {ctx.author.mention}! 👋")


@bot.slash_command(name="echo", description="Make the bot repeat what you say.")
@option("text", description="What should the bot say?")
async def echo(ctx, text: str):
    await ctx.respond(text)


@bot.slash_command(name="translate", description="Translate text to another language.")
@option("text", description="Text to translate")
@option("language", description="Target language (e.g. Spanish, Japanese, French)")
async def translate(ctx, text: str, language: str):
    await ctx.defer()
    params = urllib.parse.urlencode({"q": text, "langpair": f"en|{language}"})
    url = f"https://api.mymemory.translated.net/get?{params}"
    try:
        with urllib.request.urlopen(url, timeout=8) as r:
            data = json.loads(r.read())
        translated = data["responseData"]["translatedText"]
        embed = discord.Embed(title="🌐 Translation", color=discord.Color.blurple())
        embed.add_field(name="Original", value=text, inline=False)
        embed.add_field(name=f"→ {language.title()}", value=translated, inline=False)
        await ctx.followup.send(embed=embed)
    except Exception as e:
        await ctx.followup.send(f"❌ Translation failed: `{e}`")


# ─────────────────────────────────────────────────────────────────────────────
# Info / Utility
# ─────────────────────────────────────────────────────────────────────────────

@bot.slash_command(name="ping", description="Check the bot's latency.")
async def ping(ctx):
    ms = round(bot.latency * 1000)
    color = discord.Color.green() if ms < 100 else discord.Color.orange() if ms < 250 else discord.Color.red()
    embed = discord.Embed(title="🏓 Pong!", description=f"**{ms} ms**", color=color)
    await ctx.respond(embed=embed)


@bot.slash_command(name="serverinfo", description="Show info about this server.")
async def serverinfo(ctx):
    g = ctx.guild
    embed = discord.Embed(title=g.name, color=discord.Color.blurple())
    embed.set_thumbnail(url=g.icon.url if g.icon else None)
    embed.add_field(name="👑 Owner", value=g.owner.mention if g.owner else "?")
    embed.add_field(name="👥 Members", value=g.member_count)
    embed.add_field(name="📅 Created", value=g.created_at.strftime("%b %d, %Y"))
    embed.add_field(name="💬 Channels", value=len(g.channels))
    embed.add_field(name="🎭 Roles", value=len(g.roles))
    await ctx.respond(embed=embed)


@bot.slash_command(name="userinfo", description="Show info about a user.")
@option("user", description="Which user? (defaults to you)", required=False)
async def userinfo(ctx, user: discord.Member = None):
    user = user or ctx.author
    embed = discord.Embed(title=str(user), color=user.color)
    embed.set_thumbnail(url=user.display_avatar.url)
    embed.add_field(name="🆔 ID", value=user.id, inline=False)
    embed.add_field(name="📅 Account created", value=user.created_at.strftime("%b %d, %Y"))
    embed.add_field(name="📥 Joined server", value=user.joined_at.strftime("%b %d, %Y") if user.joined_at else "?")
    embed.add_field(name="🎭 Top Role", value=user.top_role.mention)
    await ctx.respond(embed=embed)


@bot.slash_command(name="avatar", description="Get someone's avatar.")
@option("user", description="Who? (defaults to you)", required=False)
async def avatar(ctx, user: discord.Member = None):
    user = user or ctx.author
    embed = discord.Embed(title=f"{user.display_name}'s Avatar", color=discord.Color.blurple())
    embed.set_image(url=user.display_avatar.url)
    await ctx.respond(embed=embed)


# ─────────────────────────────────────────────────────────────────────────────
# Fun / Random
# ─────────────────────────────────────────────────────────────────────────────

@bot.slash_command(name="coinflip", description="Flip a coin.")
async def coinflip(ctx):
    result = random.choice(["Heads 🪙", "Tails 🪙"])
    await ctx.respond(f"The coin landed on... **{result}**!")


@bot.slash_command(name="roll", description="Roll a dice.")
@option("sides", description="Number of sides (default 6)", required=False, min_value=2, max_value=1000)
async def roll(ctx, sides: int = 6):
    result = random.randint(1, sides)
    await ctx.respond(f"🎲 You rolled a **{result}** (d{sides})")


@bot.slash_command(name="8ball", description="Ask the magic 8-ball a question.")
@option("question", description="Your yes/no question")
async def eightball(ctx, question: str):
    answers = [
        "✅ It is certain.", "✅ Without a doubt.", "✅ Yes, definitely.",
        "✅ Most likely.", "✅ Outlook good.", "✅ Signs point to yes.",
        "🔮 Reply hazy, try again.", "🔮 Ask again later.", "🔮 Cannot predict now.",
        "❌ Don't count on it.", "❌ My reply is no.", "❌ Outlook not so good.",
        "❌ Very doubtful.", "❌ My sources say no.",
    ]
    embed = discord.Embed(title="🎱 Magic 8-Ball", color=discord.Color.dark_purple())
    embed.add_field(name="Question", value=question, inline=False)
    embed.add_field(name="Answer", value=random.choice(answers), inline=False)
    await ctx.respond(embed=embed)


@bot.slash_command(name="choose", description="Can't decide? Let the bot pick for you.")
@option("options", description="Options separated by commas (e.g. pizza, sushi, tacos)")
async def choose(ctx, options: str):
    choices = [o.strip() for o in options.split(",") if o.strip()]
    if len(choices) < 2:
        await ctx.respond("❌ Give me at least 2 options separated by commas.")
        return
    picked = random.choice(choices)
    await ctx.respond(f"🤔 I choose... **{picked}**!")


@bot.slash_command(name="rate", description="Rate something out of 10.")
@option("thing", description="What to rate")
async def rate(ctx, thing: str):
    score = random.randint(0, 10)
    bar = "█" * score + "░" * (10 - score)
    await ctx.respond(f"**{thing}**: `{bar}` **{score}/10**")


@bot.slash_command(name="ship", description="Ship two people and check compatibility.")
@option("person1", description="First person's name")
@option("person2", description="Second person's name")
async def ship(ctx, person1: str, person2: str):
    score = random.randint(0, 100)
    heart = "❤️" if score >= 70 else "💔" if score < 30 else "💛"
    bar = "█" * (score // 10) + "░" * (10 - score // 10)
    await ctx.respond(f"{heart} **{person1}** x **{person2}** — `{bar}` **{score}%** compatible!")


@bot.slash_command(name="countdown", description="Count down from a number.")
@option("seconds", description="Seconds to count down from (1–10)", min_value=1, max_value=10)
async def countdown(ctx, seconds: int):
    await ctx.defer()
    msg = await ctx.followup.send(f"⏳ **{seconds}**...")
    for i in range(seconds - 1, 0, -1):
        await asyncio.sleep(1)
        await msg.edit(content=f"⏳ **{i}**...")
    await asyncio.sleep(1)
    await msg.edit(content="💥 **BOOM!**")


# ─────────────────────────────────────────────────────────────────────────────
# Text fun
# ─────────────────────────────────────────────────────────────────────────────

@bot.slash_command(name="reverse", description="Reverse some text.")
@option("text", description="Text to reverse")
async def reverse(ctx, text: str):
    await ctx.respond(f"🔀 `{text[::-1]}`")


@bot.slash_command(name="mock", description="MoCk SoMeOnE LiKe ThIs.")
@option("text", description="Text to mock")
async def mock(ctx, text: str):
    mocked = "".join(c.upper() if i % 2 == 0 else c.lower() for i, c in enumerate(text))
    await ctx.respond(f"🐔 {mocked}")


@bot.slash_command(name="clap", description="Add 👏 claps 👏 between 👏 words.")
@option("text", description="Text to clappify")
async def clap(ctx, text: str):
    await ctx.respond(" 👏 ".join(text.split()) + " 👏")


# ─────────────────────────────────────────────────────────────────────────────
# Webhook report (optional — only works if WEBHOOK_URL is set)
# ─────────────────────────────────────────────────────────────────────────────

@bot.slash_command(name="report", description="Report a user to the server staff.")
@option("user", description="Who are you reporting?")
@option("reason", description="Why are you reporting them?")
async def report(ctx, user: discord.Member, reason: str):
    if not WEBHOOK_URL:
        await ctx.respond("❌ Reports are not configured on this bot.", ephemeral=True)
        return
    await ctx.defer(ephemeral=True)
    embed = discord.Embed(title="🚨 New Report", color=discord.Color.red())
    embed.add_field(name="Reported User", value=f"{user} (`{user.id}`)", inline=False)
    embed.add_field(name="Reported By", value=f"{ctx.author} (`{ctx.author.id}`)", inline=False)
    embed.add_field(name="Reason", value=reason, inline=False)
    embed.add_field(name="Server", value=ctx.guild.name, inline=False)
    embed.add_field(name="Channel", value=ctx.channel.mention, inline=False)
    payload = json.dumps({"embeds": [embed.to_dict()]}).encode()
    try:
        req = urllib.request.Request(
            WEBHOOK_URL,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=8)
        await ctx.followup.send("✅ Your report has been submitted to staff.", ephemeral=True)
    except Exception as e:
        await ctx.followup.send(f"❌ Failed to send report: `{e}`", ephemeral=True)


# ─────────────────────────────────────────────────────────────────────────────
# Help
# ─────────────────────────────────────────────────────────────────────────────

@bot.slash_command(name="help", description="List all commands.")
async def help_cmd(ctx):
    embed = discord.Embed(title="📖 Commands", color=discord.Color.blurple())
    sections = {
        "💥 Fun": [
            "`/explosion` — big boom",
            "`/hello` — say hi",
            "`/echo [text]` — bot repeats you",
            "`/coinflip` — heads or tails",
            "`/roll [sides]` — roll a dice",
            "`/8ball [question]` — magic 8-ball",
            "`/choose [a, b, c]` — pick for me",
            "`/rate [thing]` — rate anything",
            "`/ship [p1] [p2]` — compatibility meter",
            "`/countdown [n]` — count down",
        ],
        "🌐 Utility": [
            "`/translate [text] [lang]` — translate text",
            "`/ping` — latency",
            "`/serverinfo` — server details",
            "`/userinfo [user]` — user details",
            "`/avatar [user]` — show avatar",
            "`/report [user] [reason]` — report to staff",
        ],
        "✏️ Text": [
            "`/reverse [text]` — flip it",
            "`/mock [text]` — SpOnGeBoB",
            "`/clap [text]` — 👏 clap 👏",
        ],
    }
    for section, cmds in sections.items():
        embed.add_field(name=section, value="\n".join(cmds), inline=False)
    await ctx.respond(embed=embed)


# ─────────────────────────────────────────────────────────────────────────────
# Run
# ─────────────────────────────────────────────────────────────────────────────

@bot.event
async def on_ready():
    print(f"✅ Logged in as {bot.user} (ID: {bot.user.id})")
    await bot.sync_commands()
    await bot.change_presence(activity=discord.Game(name="Magnesium"))
    print("✅ Commands synced!")

bot.run(BOT_TOKEN)
