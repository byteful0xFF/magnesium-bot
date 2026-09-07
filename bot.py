import discord
from discord import option
from discord.ext import tasks
import random
import asyncio
import os
import urllib.request
import urllib.parse
import json
import datetime
import re

# ── Config ────────────────────────────────────────────────────────────────────
BOT_TOKEN   = os.environ["BOT_TOKEN"]
WEBHOOK_URL = os.environ.get("WEBHOOK_URL")
OWNER_ID    = int(os.environ.get("OWNER_ID", "1312328209097949247"))  # Set this in Railway env vars!

# ── Bot setup ─────────────────────────────────────────────────────────────────
intents = discord.Intents.default()
bot = discord.Bot(intents=intents)

# Spam state: channel_id -> {"active": bool, "text": str, "task": asyncio.Task}
spam_tasks: dict[int, asyncio.Task] = {}

# ── Helpers ───────────────────────────────────────────────────────────────────
EVERYWHERE = dict(
    integration_types={discord.IntegrationType.guild_install, discord.IntegrationType.user_install},
    contexts={discord.InteractionContextType.guild, discord.InteractionContextType.bot_dm, discord.InteractionContextType.private_channel},
)
GUILD_ONLY = dict(
    integration_types={discord.IntegrationType.guild_install},
    contexts={discord.InteractionContextType.guild},
)

def is_owner(ctx) -> bool:
    return ctx.author.id == OWNER_ID

# ─────────────────────────────────────────────────────────────────────────────
# /code — mini scripting engine
# ─────────────────────────────────────────────────────────────────────────────
# Supported statements:
#   message.send("text")               — send a message
#   message.send("text", times: N)     — send N times (max 10, owner-only up to 20)
#   info.server(server.self.guildid)   — guild id
#   info.server(server.self.name)      — guild name
#   info.server(server.self.members)   — member count
#   info.user(user.self.name)          — your username
#   info.user(user.self.id)            — your user id
#   info.user(user.self.mention)       — your mention
#   bot.ping()                         — latency
#   math.add(a, b)                     — a + b
#   math.sub(a, b)                     — a - b
#   math.mul(a, b)                     — a * b
#   math.div(a, b)                     — a / b
#   random.number(min, max)            — random int
#   random.choice("a","b","c")         — pick one

async def run_code(ctx, code: str) -> list[str]:
    """Parse and execute CyanScript code, return list of output lines."""
    output = []
    lines = [l.strip() for l in code.strip().splitlines() if l.strip()]

    def resolve_string(raw: str) -> str:
        """Strip surrounding quotes from a string literal."""
        raw = raw.strip()
        if (raw.startswith('"') and raw.endswith('"')) or \
           (raw.startswith("'") and raw.endswith("'")):
            return raw[1:-1]
        return raw

    for line in lines:
        try:
            # ── message.send ──────────────────────────────────────────────
            m = re.match(r'^message\.send\((.+)\)$', line, re.IGNORECASE)
            if m:
                args_raw = m.group(1)
                # Check for times: N keyword
                times_match = re.search(r',\s*times\s*:\s*(\d+)', args_raw)
                times = 1
                if times_match:
                    times = int(times_match.group(1))
                    args_raw = args_raw[:times_match.start()].strip()
                    max_times = 100 if is_owner(ctx) else 10
                    times = min(times, max_times)
                text = resolve_string(args_raw)
                for _ in range(times):
                    await ctx.channel.send(text)
                output.append(f"✅ sent `{text}`" + (f" × {times}" if times > 1 else ""))
                continue

            # ── info.server ───────────────────────────────────────────────
            m = re.match(r'^info\.server\((.+)\)$', line, re.IGNORECASE)
            if m:
                arg = m.group(1).strip().lower()
                g = ctx.guild
                if g is None:
                    output.append("❌ info.server requires a guild context")
                elif arg == "server.self.guildid":
                    output.append(f"🆔 Guild ID: `{g.id}`")
                elif arg == "server.self.name":
                    output.append(f"🏠 Server name: `{g.name}`")
                elif arg == "server.self.members":
                    output.append(f"👥 Members: `{g.member_count}`")
                else:
                    output.append(f"❌ Unknown property: `{arg}`")
                continue

            # ── info.user ─────────────────────────────────────────────────
            m = re.match(r'^info\.user\((.+)\)$', line, re.IGNORECASE)
            if m:
                arg = m.group(1).strip().lower()
                u = ctx.author
                if arg == "user.self.name":
                    output.append(f"👤 Username: `{u.name}`")
                elif arg == "user.self.id":
                    output.append(f"🆔 User ID: `{u.id}`")
                elif arg == "user.self.mention":
                    output.append(f"📣 Mention: {u.mention}")
                else:
                    output.append(f"❌ Unknown property: `{arg}`")
                continue

            # ── bot.ping ──────────────────────────────────────────────────
            m = re.match(r'^bot\.ping\(\)$', line, re.IGNORECASE)
            if m:
                ms = round(bot.latency * 1000)
                output.append(f"🏓 Ping: `{ms}ms`")
                continue

            # ── math ──────────────────────────────────────────────────────
            m = re.match(r'^math\.(add|sub|mul|div)\((.+),(.+)\)$', line, re.IGNORECASE)
            if m:
                op, a, b = m.group(1).lower(), float(m.group(2)), float(m.group(3))
                if op == "add":   result = a + b
                elif op == "sub": result = a - b
                elif op == "mul": result = a * b
                elif op == "div":
                    if b == 0:
                        output.append("❌ Division by zero"); continue
                    result = a / b
                result = int(result) if result == int(result) else round(result, 6)
                output.append(f"🔢 Result: `{result}`")
                continue

            # ── random.number ─────────────────────────────────────────────
            m = re.match(r'^random\.number\((\d+),\s*(\d+)\)$', line, re.IGNORECASE)
            if m:
                lo, hi = int(m.group(1)), int(m.group(2))
                output.append(f"🎲 Random: `{random.randint(lo, hi)}`")
                continue

            # ── random.choice ─────────────────────────────────────────────
            m = re.match(r'^random\.choice\((.+)\)$', line, re.IGNORECASE)
            if m:
                parts = [resolve_string(p.strip()) for p in m.group(1).split(",")]
                output.append(f"🎯 Chose: `{random.choice(parts)}`")
                continue

            output.append(f"❓ Unknown statement: `{line}`")

        except Exception as e:
            output.append(f"❌ Error on `{line}`: {e}")

    return output or ["(no output)"]


@bot.slash_command(name="code", description="Run CyanScript — a simple bot scripting language.", **EVERYWHERE)
@option("script", description='e.g. message.send("hi") or info.server(server.self.guildid)')
async def code_cmd(ctx, script: str):
    await ctx.defer()
    results = await run_code(ctx, script)
    embed = discord.Embed(title="⌨️ CyanScript Output", color=discord.Color.blurple())
    embed.description = "\n".join(results)
    embed.set_footer(text="Use /codehelp to see all statements")
    await ctx.followup.send(embed=embed)


@bot.slash_command(name="codehelp", description="Show CyanScript language reference.", **EVERYWHERE)
async def codehelp(ctx):
    embed = discord.Embed(title="⌨️ CyanScript Reference", color=discord.Color.blurple())
    embed.add_field(name="📨 Messages", value=(
        '`message.send("text")` — send a message\n'
        '`message.send("text", times: 5)` — send N times (max 10, owner: 20)'
    ), inline=False)
    embed.add_field(name="🏠 Server Info", value=(
        '`info.server(server.self.guildid)` — guild ID\n'
        '`info.server(server.self.name)` — server name\n'
        '`info.server(server.self.members)` — member count'
    ), inline=False)
    embed.add_field(name="👤 User Info", value=(
        '`info.user(user.self.name)` — your username\n'
        '`info.user(user.self.id)` — your user ID\n'
        '`info.user(user.self.mention)` — your mention'
    ), inline=False)
    embed.add_field(name="🤖 Bot", value=(
        '`bot.ping()` — bot latency'
    ), inline=False)
    embed.add_field(name="🔢 Math", value=(
        '`math.add(5, 3)` → 8\n'
        '`math.sub(10, 4)` → 6\n'
        '`math.mul(3, 7)` → 21\n'
        '`math.div(10, 2)` → 5'
    ), inline=False)
    embed.add_field(name="🎲 Random", value=(
        '`random.number(1, 100)` — random int\n'
        '`random.choice("a","b","c")` — pick one'
    ), inline=False)
    embed.add_field(name="💡 Multi-line tip", value=(
        'Discord slash commands are single-line, so use `;` to separate statements:\n'
        '`message.send("hi"); info.server(server.self.name); bot.ping()`'
    ), inline=False)
    await ctx.respond(embed=embed)

# ─────────────────────────────────────────────────────────────────────────────
# Spam commands (owner-only for E spam, open for custom spam)
# ─────────────────────────────────────────────────────────────────────────────

async def _spam_loop(channel, text: str):
    while True:
        await channel.send(text)
        await asyncio.sleep(2)

@bot.slash_command(name="estart", description="[Owner only] Start sending E every 2 seconds.", **EVERYWHERE)
async def estart(ctx):
    if not is_owner(ctx):
        await ctx.respond("❌ Only the bot owner can use this.", ephemeral=True)
        return
    if ctx.channel_id in spam_tasks:
        await ctx.respond("⚠️ Already spamming in this channel. Use `/estop` first.", ephemeral=True)
        return
    task = asyncio.create_task(_spam_loop(ctx.channel, "E"))
    spam_tasks[ctx.channel_id] = task
    await ctx.respond("E", ephemeral=True)

@bot.slash_command(name="estop", description="[Owner only] Stop the E spam in this channel.", **EVERYWHERE)
async def estop(ctx):
    if not is_owner(ctx):
        await ctx.respond("❌ Only the bot owner can use this.", ephemeral=True)
        return
    task = spam_tasks.pop(ctx.channel_id, None)
    if task:
        task.cancel()
        await ctx.respond("✅ E stopped.", ephemeral=True)
    else:
        await ctx.respond("❌ No spam running in this channel.", ephemeral=True)

@bot.slash_command(name="spam", description="[Owner only] Spam any text every 2 seconds.", **EVERYWHERE)
@option("text", description="What to spam")
@option("interval", description="Seconds between messages (default 2, min 1)", required=False, min_value=1, max_value=60)
async def spam(ctx, text: str, interval: int = 2):
    if not is_owner(ctx):
        await ctx.respond("❌ Only the bot owner can use this.", ephemeral=True)
        return
    if ctx.channel_id in spam_tasks:
        await ctx.respond("⚠️ Already spamming here. Use `/spamstop` first.", ephemeral=True)
        return
    async def _loop():
        while True:
            await ctx.channel.send(text)
            await asyncio.sleep(interval)
    task = asyncio.create_task(_loop())
    spam_tasks[ctx.channel_id] = task
    await ctx.respond(f"✅ Spamming `{text}` every {interval}s. Use `/spamstop` to stop.", ephemeral=True)

@bot.slash_command(name="spamstop", description="[Owner only] Stop any spam in this channel.", **EVERYWHERE)
async def spamstop(ctx):
    if not is_owner(ctx):
        await ctx.respond("❌ Only the bot owner can use this.", ephemeral=True)
        return
    task = spam_tasks.pop(ctx.channel_id, None)
    if task:
        task.cancel()
        await ctx.respond("✅ Spam stopped.", ephemeral=True)
    else:
        await ctx.respond("❌ No spam running in this channel.", ephemeral=True)

# ─────────────────────────────────────────────────────────────────────────────
# Fun / Silly
# ─────────────────────────────────────────────────────────────────────────────

@bot.slash_command(name="explosion", description="💥 BOOM!", **EVERYWHERE)
async def explosion(ctx):
    await ctx.respond("💥" * random.randint(15, 40))

@bot.slash_command(name="raidwithsettings", description="Raid server with settings", **EVERYWHERE)
@option("text", description="What should the bot say?")
@option("amount", description="How much times should it say it")
async def raid(ctx, text: str, amount: int):
    await ctx.respond("# " + ((text + " ") * amount))

@bot.slash_command(name="hello", description="Say hello!", **EVERYWHERE)
async def hello(ctx):
    await ctx.respond(f"Hello, {ctx.author.mention}! 👋")

@bot.slash_command(name="echo", description="Make the bot repeat what you say.", **EVERYWHERE)
@option("text", description="What should the bot say?")
async def echo(ctx, text: str):
    await ctx.respond(text)

@bot.slash_command(name="translate", description="Translate text to another language.", **EVERYWHERE)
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

@bot.slash_command(name="coinflip", description="Flip a coin.", **EVERYWHERE)
async def coinflip(ctx):
    result = random.choice(["Heads 🪙", "Tails 🪙"])
    await ctx.respond(f"The coin landed on... **{result}**!")

@bot.slash_command(name="roll", description="Roll a dice.", **EVERYWHERE)
@option("sides", description="Number of sides (default 6)", required=False, min_value=2, max_value=1000)
async def roll(ctx, sides: int = 6):
    await ctx.respond(f"🎲 You rolled a **{random.randint(1, sides)}** (d{sides})")

@bot.slash_command(name="8ball", description="Ask the magic 8-ball a question.", **EVERYWHERE)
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

@bot.slash_command(name="choose", description="Can't decide? Let the bot pick for you.", **EVERYWHERE)
@option("options", description="Options separated by commas (e.g. pizza, sushi, tacos)")
async def choose(ctx, options: str):
    choices = [o.strip() for o in options.split(",") if o.strip()]
    if len(choices) < 2:
        await ctx.respond("❌ Give me at least 2 options separated by commas.")
        return
    await ctx.respond(f"🤔 I choose... **{random.choice(choices)}**!")

@bot.slash_command(name="rate", description="Rate something out of 10.", **EVERYWHERE)
@option("thing", description="What to rate")
async def rate(ctx, thing: str):
    score = random.randint(0, 10)
    bar = "█" * score + "░" * (10 - score)
    await ctx.respond(f"**{thing}**: `{bar}` **{score}/10**")

@bot.slash_command(name="ship", description="Ship two people and check compatibility.", **EVERYWHERE)
@option("person1", description="First person's name")
@option("person2", description="Second person's name")
async def ship(ctx, person1: str, person2: str):
    score = random.randint(0, 100)
    heart = "❤️" if score >= 70 else "💔" if score < 30 else "💛"
    bar = "█" * (score // 10) + "░" * (10 - score // 10)
    await ctx.respond(f"{heart} **{person1}** x **{person2}** — `{bar}` **{score}%** compatible!")

@bot.slash_command(name="countdown", description="Count down from a number.", **EVERYWHERE)
@option("seconds", description="Seconds to count down from (1–10)", min_value=1, max_value=10)
async def countdown(ctx, seconds: int):
    await ctx.defer()
    msg = await ctx.followup.send(f"⏳ **{seconds}**...")
    for i in range(seconds - 1, 0, -1):
        await asyncio.sleep(1)
        await msg.edit(content=f"⏳ **{i}**...")
    await asyncio.sleep(1)
    await msg.edit(content="💥 **BOOM!**")

@bot.slash_command(name="rps", description="Play Rock Paper Scissors against the bot.", **EVERYWHERE)
@option("choice", description="Your move", choices=["Rock 🪨", "Paper 📄", "Scissors ✂️"])
async def rps(ctx, choice: str):
    moves = ["Rock 🪨", "Paper 📄", "Scissors ✂️"]
    bot_move = random.choice(moves)
    wins = {"Rock 🪨": "Scissors ✂️", "Paper 📄": "Rock 🪨", "Scissors ✂️": "Paper 📄"}
    if choice == bot_move:   result = "🤝 It's a tie!"
    elif wins[choice] == bot_move: result = "🏆 You win!"
    else:                    result = "💀 You lose!"
    await ctx.respond(f"You: **{choice}** vs Bot: **{bot_move}** — {result}")

@bot.slash_command(name="slots", description="Pull the slot machine!", **EVERYWHERE)
async def slots(ctx):
    symbols = ["🍒", "🍋", "🍊", "🍇", "⭐", "💎", "7️⃣"]
    reels = [random.choice(symbols) for _ in range(3)]
    if reels[0] == reels[1] == reels[2]:  outcome = "🎉 **JACKPOT!!!**"
    elif len(set(reels)) < 3:             outcome = "✨ **Two of a kind!**"
    else:                                  outcome = "💸 No match. Better luck next time!"
    await ctx.respond(f"[ {' | '.join(reels)} ]\n{outcome}")

@bot.slash_command(name="gradeslots", description="Pull the GRADE slot machine!", **EVERYWHERE)
async def gradeslots(ctx):
    symbols = ["A+", "A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+", "D", "D-", "F+", "F", "F-"]
    reels = [random.choice(symbols) for _ in range(3)]
    if reels[0] == reels[1] == reels[2]:  outcome = "🎉 **JACKPOT!!!**"
    elif len(set(reels)) < 3:             outcome = "✨ **Two of a kind!**"
    else:                                  outcome = "💸 No match. Better luck next time!"
    await ctx.respond(f"[ {' | '.join(reels)} ]\n{outcome}")

@bot.slash_command(name="joke", description="Tell a random joke.", **EVERYWHERE)
async def joke(ctx):
    jokes = [
        ("Why don't scientists trust atoms?", "Because they make up everything!"),
        ("Why did the scarecrow win an award?", "Because he was outstanding in his field!"),
        ("I told my wife she was drawing her eyebrows too high.", "She looked surprised."),
        ("Why can't you give Elsa a balloon?", "Because she'll let it go."),
        ("What do you call fake spaghetti?", "An impasta!"),
        ("Why did the math book look so sad?", "Because it had too many problems."),
        ("What do you call cheese that isn't yours?", "Nacho cheese!"),
        ("I'm reading a book about anti-gravity.", "It's impossible to put down."),
        ("Did you hear about the guy who invented Lifesavers?", "He made a mint."),
        ("Why don't eggs tell jokes?", "They'd crack each other up."),
    ]
    setup, punchline = random.choice(jokes)
    embed = discord.Embed(title="😂 Joke", color=discord.Color.yellow())
    embed.add_field(name=setup, value=f"||{punchline}||", inline=False)
    embed.set_footer(text="Click the spoiler to reveal the punchline!")
    await ctx.respond(embed=embed)

@bot.slash_command(name="fact", description="Get a random fun fact.", **EVERYWHERE)
async def fact(ctx):
    facts = [
        "Honey never spoils. Archaeologists have found 3000-year-old honey in Egyptian tombs that was still edible.",
        "A day on Venus is longer than a year on Venus.",
        "Octopuses have three hearts, nine brains, and blue blood.",
        "The shortest war in history was between Britain and Zanzibar in 1896 — it lasted 38 minutes.",
        "Cleopatra lived closer in time to the Moon landing than to the construction of the Great Pyramid.",
        "A group of flamingos is called a 'flamboyance'.",
        "Bananas are berries, but strawberries are not.",
        "The inventor of the Pringles can is buried in one.",
        "Nintendo was founded in 1889 — they originally made playing cards.",
        "There are more possible games of chess than atoms in the observable universe.",
        "Crows can recognize and remember human faces.",
    ]
    embed = discord.Embed(title="🧠 Fun Fact", description=random.choice(facts), color=discord.Color.teal())
    await ctx.respond(embed=embed)

@bot.slash_command(name="think", description="🤔 Hmm...", **EVERYWHERE)
@option("topic", description="What to think about")
async def think(ctx, topic: str): 
    thoughts = [ f"🤔 What if **{topic}** was actually just a simulation?", 
                f"🧠 I've been thinking about **{topic}** and honestly... same.", 
                f"💭 **{topic}**... the philosophers were right all along.", 
                f"🌀 If **{topic}** didn't exist, would we even exist?", 
                f"😔 **{topic}** keeps me up at night.", 
                f"✨ **{topic}** understood the assignment.", 
                f"🔬 Scientists HATE **{topic}**. Find out why.", 
                f"🧐 Have you ever really thought about **{topic}**?", 
                f"👁️ I don't trust **{topic}** anymore.", 
                f"📚 According to absolutely nobody, **{topic}** is important.", 
                f"🗿 **{topic}** has been real quiet since I asked this question.", 
                f"💀 Imagine explaining **{topic}** to someone from 500 years ago.", 
                f"🌎 Somewhere out there, someone is thinking about **{topic}** right now.", 
                f"🧩 **{topic}** is just one giant puzzle and I'm missing the instructions.", 
                f"🚨 Breaking news: **{topic}** has been caught being **{topic}**.", 
                f"🧪 I conducted a scientific experiment involving **{topic}**. Results: concerning.", 
                f"📡 I'm receiving strange signals from **{topic}**.", 
                f"🔮 I predict that **{topic}** will somehow become relevant later.",
                f"🌌 In another universe, **{topic}** probably makes perfect sense.", 
                f"⏳ What if **{topic}** existed before time itself?", 
                f"🎭 Maybe **{topic}** is just pretending to be **{topic}**.", 
                f"🧠 My brain has officially added **{topic}** to the list of things it refuses to understand.", 
                f"💭 **{topic}**... we need to talk.", 
                f"👀 Not gonna lie, **{topic}** is looking kinda suspicious.", 
                f"📈 The **{topic}** economy is absolutely booming.", 
                f"📉 Unfortunately, the **{topic}** market has crashed.", 
                f"⚠️ I have several questions about **{topic}**.", 
                f"🧍 Imagine being **{topic}**. Couldn't be me.", 
                f"🌚 **{topic}** knows what it did.", 
                f"☠️ **{topic}** was a mistake. A beautiful mistake.", 
                f"🛸 Aliens probably have an opinion about **{topic}**.", 
                f"🎲 Statistically speaking, **{topic}** was inevitable.", 
                f"💻 I asked my computer about **{topic}**. It refused to answer.", 
                f"🧃 **{topic}** has the same energy as drinking orange juice after brushing your teeth.", 
                f"🗣️ Nobody talks about the REAL problem with **{topic}**.", 
                f"📢 IMPORTANT: **{topic}**.", 
                f"🧙 The ancient prophecy mentioned **{topic}**.", 
                f"🏃 I would explain **{topic}**, but I need to run first.", 
                f"🎯 **{topic}** wasn't on my bingo card today.", 
                f"🧯 Somebody needs to put out the **{topic}** situation.", 
                f"🧠 Day 47 of pretending I understand **{topic}**.", 
                f"🌳 If **{topic}** were a tree, would it still be **{topic}**?", 
                f"🥸 What if **{topic}** has secretly been watching us this whole time?", 
                f"🔊 **{topic}** really said 'trust me bro.'", 
                f"🫥 I thought about **{topic}** for five seconds and immediately regretted it.",
                f"🎩 Ladies and gentlemen, I present to you: **{topic}**.", 
                f"💡 I just had a genius idea involving **{topic}**. Never mind.", 
                f"🧊 **{topic}** is simultaneously the problem and the solution.", 
                f"🌠 One day, humanity will understand **{topic}**. Probably.", 
                f"🕵️ I've been investigating **{topic}**. The evidence is not looking good.", 
             ] 
    await ctx.respond(random.choice(thoughts))


@bot.slash_command(name="poll", description="Create a quick yes/no poll.", **EVERYWHERE)
@option("question", description="What's the poll question?")
async def poll(ctx, question: str):
    embed = discord.Embed(title="📊 Poll", description=f"**{question}**", color=discord.Color.gold())
    embed.set_footer(text=f"Poll by {ctx.author.display_name}")
    await ctx.respond(embed=embed)
    m = await ctx.original_response()
    await m.add_reaction("✅")
    await m.add_reaction("❌")



# ─────────────────────────────────────────────────────────────────────────────
# Text fun
# ─────────────────────────────────────────────────────────────────────────────

@bot.slash_command(name="carbondevistuff", description="yo this is SO true", **EVERYWHERE)
async def mock(ctx):
    await ctx.respond("carbondev is so tuff")

@bot.slash_command(name="carbondev", description="the owner", **EVERYWHERE)
async def mock(ctx):
    await ctx.respond("carbondev")

@bot.slash_command(name="yoylecakejistuff", description="yo this is SO true", **EVERYWHERE)
async def mock(ctx):
    await ctx.respond("yoylecakej is so tuff")

@bot.slash_command(name="yoylecakej", description="yoylecakej", **EVERYWHERE)
async def mock(ctx):
    await ctx.respond("YoyleCakeJ")
    
@bot.slash_command(name="applebeans", description="abble", **EVERYWHERE)
async def mock(ctx):
    await ctx.respond("Apple beans!")

@bot.slash_command(name="bottlesofmilk", description="99 bottles of milk on the wall!")
async def milk(ctx, num: int):
    if num < 1:
        await ctx.send("you need at least 1 bottle of milk!")
        return

    lines = []

    while num > 1:
        current = "bottle" if num == 1 else "bottles"
        next_num = num - 1
        next_word = "bottle" if next_num == 1 else "bottles"

        lines.append(
            f"{num} {current} of milk on the wall, "
            f"{num} {current} of milk! "
            f"Take one down, pass it around, "
            f"{next_num} {next_word} of milk on the wall!"
        )

        num -= 1

    # final bottle
    lines.append("1 bottle of milk on the wall, 1 bottle of milk!")

    await ctx.respond("\n".join(lines))

@bot.slash_command(name="reverse", description="Reverse some text.", **EVERYWHERE)
@option("text", description="Text to reverse")
async def reverse(ctx, text: str): await ctx.respond(f"🔀 `{text[::-1]}`")

@bot.slash_command(name="mock", description="MoCk SoMeOnE LiKe ThIs.", **EVERYWHERE)
@option("text", description="Text to mock")
async def mock(ctx, text: str):
    await ctx.respond("🐔 " + "".join(c.upper() if i%2==0 else c.lower() for i,c in enumerate(text)))

@bot.slash_command(name="clap", description="Add 👏 claps 👏 between 👏 words.", **EVERYWHERE)
@option("text", description="Text to clappify")
async def clap(ctx, text: str): await ctx.respond(" 👏 ".join(text.split()) + " 👏")

@bot.slash_command(name="zalgo", description="M̷a̵k̶e̸ ̴t̷e̴x̵t̶ ̸c̷r̸e̴e̷p̵y̶.", **EVERYWHERE)
@option("text", description="Text to corrupt")
async def zalgo(ctx, text: str):
    combining = [chr(c) for c in range(0x0300, 0x036F)]
    result = "".join(ch + "".join(random.choice(combining) for _ in range(random.randint(2,6))) for ch in text)
    await ctx.respond(result[:500])

@bot.slash_command(name="emojify", description="Replace words with emojis where possible.", **EVERYWHERE)
@option("text", description="Text to emojify")
async def emojify(ctx, text: str):
    mapping = {
        "fire":"🔥","love":"❤️","heart":"❤️","star":"⭐","moon":"🌙","sun":"☀️",
        "water":"💧","tree":"🌳","pizza":"🍕","cat":"🐱","dog":"🐶","money":"💰",
        "happy":"😊","sad":"😢","angry":"😡","cool":"😎","snow":"❄️","music":"🎵",
        "party":"🎉","brain":"🧠","yes":"✅","no":"❌","ok":"👌","good":"👍",
        "bad":"👎","skull":"💀","ghost":"👻","rocket":"🚀","earth":"🌍","alien":"👽",
    }
    await ctx.respond(" ".join(mapping.get(w.lower(), w) for w in text.split()))

@bot.slash_command(name="ascii", description="Turn text into big block letters.", **EVERYWHERE)
@option("text", description="Text to convert (keep it short!)")
async def ascii_art(ctx, text: str):
    converted = " ".join(
        f":regional_indicator_{c}:" if c.isalpha() else ("🔢" if c.isdigit() else "➖")
        for c in text.lower()
    )
    if len(converted) > 2000:
        await ctx.respond("❌ Too long!"); return
    await ctx.respond(converted)

# ─────────────────────────────────────────────────────────────────────────────
# Utility
# ─────────────────────────────────────────────────────────────────────────────

@bot.slash_command(name="ping", description="Check the bot's latency.", **EVERYWHERE)
async def ping(ctx):
    ms = round(bot.latency * 1000)
    color = discord.Color.green() if ms < 100 else discord.Color.orange() if ms < 250 else discord.Color.red()
    await ctx.respond(embed=discord.Embed(title="🏓 Pong!", description=f"**{ms} ms**", color=color))

@bot.slash_command(name="uptime", description="How long has the bot been running?", **EVERYWHERE)
async def uptime(ctx):
    delta = datetime.datetime.utcnow() - bot.start_time
    h, r = divmod(int(delta.total_seconds()), 3600)
    m, s = divmod(r, 60)
    await ctx.respond(f"⏱️ Uptime: **{h}h {m}m {s}s**")

@bot.slash_command(name="serverinfo", description="Show info about this server.", **GUILD_ONLY)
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

@bot.slash_command(name="userinfo", description="Show info about a user.", **GUILD_ONLY)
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

@bot.slash_command(name="avatar", description="Get someone's avatar.", **EVERYWHERE)
@option("user", description="Who? (defaults to you)", required=False)
async def avatar(ctx, user: discord.Member = None):
    user = user or ctx.author
    embed = discord.Embed(title=f"{user.display_name}'s Avatar", color=discord.Color.blurple())
    embed.set_image(url=user.display_avatar.url)
    await ctx.respond(embed=embed)

@bot.slash_command(name="report", description="Report a user to the server staff.", **GUILD_ONLY)
@option("user", description="Who are you reporting?")
@option("reason", description="Why are you reporting them?")
async def report(ctx, user: discord.Member, reason: str):
    if not WEBHOOK_URL:
        await ctx.respond("❌ Reports are not configured on this bot.", ephemeral=True); return
    await ctx.defer(ephemeral=True)
    embed = discord.Embed(title="🚨 New Report", color=discord.Color.red())
    embed.add_field(name="Reported User", value=f"{user} (`{user.id}`)", inline=False)
    embed.add_field(name="Reported By", value=f"{ctx.author} (`{ctx.author.id}`)", inline=False)
    embed.add_field(name="Reason", value=reason, inline=False)
    embed.add_field(name="Server", value=ctx.guild.name, inline=False)
    embed.add_field(name="Channel", value=ctx.channel.mention, inline=False)
    payload = json.dumps({"embeds": [embed.to_dict()]}).encode()
    try:
        req = urllib.request.Request(WEBHOOK_URL, data=payload, headers={"Content-Type": "application/json"}, method="POST")
        urllib.request.urlopen(req, timeout=8)
        await ctx.followup.send("✅ Report submitted.", ephemeral=True)
    except Exception as e:
        await ctx.followup.send(f"❌ Failed: `{e}`", ephemeral=True)

# ─────────────────────────────────────────────────────────────────────────────
# Help
# ─────────────────────────────────────────────────────────────────────────────

@bot.slash_command(name="help", description="List all commands.", **EVERYWHERE)
async def help_cmd(ctx):
    embed = discord.Embed(title="📖 Commands", color=discord.Color.blurple())
    embed.add_field(name="💥 Fun", value="\n".join([
        "`/explosion` `/hello` `/echo` `/coinflip` `/roll`",
        "`/8ball` `/choose` `/rate` `/ship` `/countdown`",
        "`/rps` `/slots` `/joke` `/fact` `/think` `/poll`",
    ]), inline=False)
    embed.add_field(name="✏️ Text", value="`/reverse` `/mock` `/clap` `/zalgo` `/emojify` `/ascii`", inline=False)
    embed.add_field(name="🌐 Utility", value="`/translate` `/ping` `/uptime` `/serverinfo` `/userinfo` `/avatar` `/report`", inline=False)
    embed.add_field(name="⌨️ Scripting", value="`/code` — run CyanScript\n`/codehelp` — language reference", inline=False)
    embed.add_field(name="🅴 Spam [Owner only]", value="`/estart` `/estop` — E spam\n`/spam [text]` `/spamstop` — custom spam", inline=False)
    await ctx.respond(embed=embed)

# ─────────────────────────────────────────────────────────────────────────────
# Run
# ─────────────────────────────────────────────────────────────────────────────

@bot.event
async def on_ready():
    bot.start_time = datetime.datetime.utcnow()
    print(f"✅ Logged in as {bot.user} (ID: {bot.user.id})")
    await bot.sync_commands()
    await bot.change_presence(activity=discord.Game(name="magnesium"))
    print("✅ Ready!")

bot.run(BOT_TOKEN)
