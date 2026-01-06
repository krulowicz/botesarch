import discord
from discord import app_commands
from discord.ext import commands
from datetime import datetime, timedelta
import io
from mcstatus import JavaServer
import base64
import json
import zipfile
import requests
import os
import socket
import time
from discord.errors import HTTPException
import asyncio
import qrcode
from io import BytesIO
import aiohttp

# Stałe
TOKEN = "MTM5MTEzNTU0ODc1NTY3NzE4NA.GJE1zC.C1E76VcrOCIXBlsuC78MfBnQV5LanBLG1KFLvA"
SEARCH_DELAY = 10  # cooldown w sekundach
EMBED_COLOR = discord.Color.orange()
NOT_FOUND_COLOR = discord.Color.yellow()
RESULT_COLOR = discord.Color.orange()
CHANNEL_ID = 1391514086608736297  # <- zamień na własne ID kanału
KANAL_DOCELOWY_ID = 1391513741752795308  # <-- Podstaw swój
KANAL_DOCELOWY_ID_2 = 1393608196156817408
KANAL_DOCELOWY_ID_3 = 1398198207091183696
ALLOWED_CHANNEL_ID = 1398198207091183696  # <- ID kanału, na którym można użyć komendy
REQUIRED_ROLE_ID = 1391517075520098405  # <- ID roli wymaganej do użycia komendy

intents = discord.Intents.all()
client = commands.Bot(command_prefix="!", intents=intents)
tree = client.tree

user_cooldowns = {}

USAGE_FILE = "usage_data.json"

class QRView(discord.ui.View):
    def __init__(self, file_url: str):
        super().__init__(timeout=None)
        button = discord.ui.Button(
            label="🔗 Pobierz QR",
            url=file_url,
            style=discord.ButtonStyle.link
        )
        self.add_item(button)

def get_user_badges(public_flags: discord.PublicUserFlags) -> str:
    badge_emojis = {
        "staff": "🛡️ Discord Staff",
        "partner": "🏆 Partner",
        "hypesquad": "🎉 HypeSquad",
        "hypesquad_bravery": "🦁 Bravery",
        "hypesquad_brilliance": "🧠 Brilliance",
        "hypesquad_balance": "⚖️ Balance",
        "bug_hunter": "🪲 Bug Hunter",
        "bug_hunter_level_2": "🐞 Bug Hunter Level 2",
        "early_supporter": "🕓 Early Supporter",
        "verified_bot": "🤖 Zweryfikowany Bot",
        "verified_bot_developer": "👨‍💻 Verified Bot Developer",
        "active_developer": "🛠️ Active Developer",
        "system": "📢 System",
        "discord_certified_moderator": "🧑‍⚖️ Moderator",
    }

    badges = []
    for flag_name, label in badge_emojis.items():
        if getattr(public_flags, flag_name, False):
            badges.append(label)

    return ", ".join(badges) if badges else "Brak"


# Funkcja do tworzenia zielonego embeda bez tytułu
def zielony_embed(opis: str):
    return discord.Embed(description=opis, color=discord.Color.green())

def load_usage():
    if not os.path.exists(USAGE_FILE):
        with open(USAGE_FILE, "w") as f:
            json.dump({"search_count": 0}, f)
    with open(USAGE_FILE, "r") as f:
        return json.load(f)

def increment_search_usage():
    data = load_usage()
    data["search_count"] += 1
    with open(USAGE_FILE, "w") as f:
        json.dump(data, f)

def get_search_usage():
    return load_usage()["search_count"]

# Ładujemy dane raz na start bota (z pliku zip, każda linia JSON)
def load_json_lines_from_zip(zip_path="wyciek.zip", json_filename="RAPY.json"):
    data = []
    try:
        with zipfile.ZipFile(zip_path, "r") as archive:
            with archive.open(json_filename) as file:
                for line_bytes in file:
                    line = line_bytes.decode('utf-8').strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                        data.append(obj)
                    except json.JSONDecodeError as e:
                        print(f"[BŁĄD] Podczas czytania wycieku: JSONDecodeError - {e}")
    except Exception as e:
        print(f"[BŁĄD] Podczas otwierania ZIPa lub pliku: {type(e).__name__} - {e}")
    return data

all_players_data = load_json_lines_from_zip()

# Funkcja do lookup IP
async def lookup_ip_info(ip: str) -> dict:
    if not ip or ip in ("Brak", "None", ""):
        return {"country":"Brak","isp":"Brak","city":"Brak","hostname":"Brak"}

    url = f"https://ipapi.co/{ip}/json/"
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=5) as resp:
                if resp.status != 200:
                    return {"country":"Brak","isp":"Brak","city":"Brak","hostname":"Brak"}
                j = await resp.json()
                return {
                    "country": j.get("country_name", "Brak"),
                    "isp": j.get("org", "Brak"),
                    "city": j.get("city", "Brak"),
                    "hostname": j.get("hostname", "Brak"),
                }
    except:
        return {"country":"Brak","isp":"Brak","city":"Brak","hostname":"Brak"}

# Funkcja do tworzenia embeda z danymi IP
async def create_ip_embed(ip: str) -> discord.Embed:
    info = await lookup_ip_info(ip)
    embed = discord.Embed(
        title=f"IP Lookup | {ip}",
        color=RESULT_COLOR
    )
    embed.add_field(name="```INFORMACJE:```", value=(
        f"- Kraj: `{info['country']}`\n"
        f"- Dostawca: `{info['isp']}`\n"
        f"- Miejscowość: `{info['city']}`\n"
        f"- Nazwa hosta: `{info['hostname']}`"
    ), inline=False)
    embed.set_footer(text="Searcher GG| Lookup IP")
    return embed

def find_player_data(nick: str):
    for entry in all_players_data:
        if entry.get("name", "").lower() == nick.lower():
            return entry
    return None

def create_result_embed(data: dict, nick: str):
    first_ip = data.get("authorization", {}).get("firstIP", "Brak")
    email = data.get("connectedAccounts", {}).get("discordEmail", "None")
    password = data.get("authorization", {}).get("password", "Brak")
    last_ip = data.get("authorization", {}).get("lastIP", "Brak")
    discord_id = data.get("authorization", {}).get("discordId", "Brak ID")

    embed = discord.Embed(
        title="SEARCHER GG | WYSZUKIWARKA",
        description=(
            f"- Nick: `{nick}`\n"
            f"- Discord email: `{email}`\n"
            f"- Discord ID: `{discord_id}`\n"
            f"- IP: `{first_ip}`\n"
            f"- IP2: `{last_ip}`\n"
            f"- Password: ||{password}||"
        ),
        color=RESULT_COLOR
    )
    embed.set_footer(text="Searcher GG. | BOT")
    return embed

# Slash command /search
@tree.command(name="search", description="Wyszukaj dane gracza po nicku")
@app_commands.describe(nick="Nick gracza do wyszukania")
async def search(interaction: discord.Interaction, nick: str):
    now = datetime.utcnow()
    cooldown = user_cooldowns.get(interaction.user.id)

    if cooldown and cooldown > now:
        retry_in = int((cooldown - now).total_seconds())
        await interaction.response.send_message(
            embed=discord.Embed(
                description=f"🕒 Użyj komendy za {retry_in} sek.",
                color=discord.Color.red(),
            ),
            ephemeral=True,
        )
        return

    user_cooldowns[interaction.user.id] = now + timedelta(seconds=SEARCH_DELAY)
    data = find_player_data(nick.strip())

    if data:
        embed = create_result_embed(data, nick.strip())
    else:
        embed = discord.Embed(
            title="Nie znaleziono gracza!",
            description=f"Nick `{nick.strip()}` nie istnieje w bazie danych.",
            color=NOT_FOUND_COLOR,
        )

    increment_search_usage()
    await interaction.response.send_message(embed=embed, ephemeral=True)

    # Publiczny embed z mentionem użytkownika, jeśli komenda użyta w wybranym kanale
    if interaction.channel.id == KANAL_DOCELOWY_ID:
        public_embed = zielony_embed(f"{interaction.user.mention} użył/a komendy **/search**...")
        await interaction.channel.send(embed=public_embed)

@tree.command(name="lookup", description="Sprawdź lokalizację IP")
@app_commands.describe(ip="Podaj adres IP do sprawdzenia")
async def lookup(interaction: discord.Interaction, ip: str):
    embed = await create_ip_embed(ip)
    await interaction.response.send_message(embed=embed, ephemeral=True)  # tylko użytkownik widzi

        # Slash command
@tree.command(name="search-discord", description="Skanuj dane użytkownika Discorda po ID")
@app_commands.describe(query="ID użytkownika (np. 123456789012345678)")
async def search_discord(interaction: discord.Interaction, query: str):
    now = datetime.utcnow()
    cooldown = user_cooldowns.get(interaction.user.id)


    if cooldown and cooldown > now:
        retry_in = int((cooldown - now).total_seconds())
        await interaction.response.send_message(
            embed=discord.Embed(
                description=f"🕒 Użyj komendy za {retry_in} sek.",
                color=discord.Color.red(),
            ),
            ephemeral=True,
        )
        return

    user_cooldowns[interaction.user.id] = now + timedelta(seconds=SEARCH_DELAY)

    # Sprawdzanie czy query to ID
    if not query.isdigit():
        await interaction.response.send_message(
            embed=discord.Embed(
                title="`❌` Nieprawidłowy format",
                description="Wpisz poprawne ID użytkownika (same cyfry).",
                color=discord.Color.orange()
            ),
            ephemeral=True
        )
        return

    try:
        user = await interaction.client.fetch_user(int(query))
    except discord.NotFound:
        embed = discord.Embed(
            title="`❌` Nie znaleziono!",
            description=f"Nie znaleziono użytkownika Discord o ID `{query}`.",
            color=NOT_FOUND_COLOR,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)
        return
    except Exception as e:
        await interaction.response.send_message(
            embed=discord.Embed(
                title="`❌` Błąd",
                description=f"Wystąpił problem podczas pobierania użytkownika:\n```{str(e)}```",
                color=discord.Color.red()
            ),
            ephemeral=True
        )
        return

    embed = discord.Embed(
        title=f"`🔍` Użytkownik Discord: {user.name}",
        color=user.accent_color or discord.Color.blurple()
    )

    embed.set_thumbnail(url=user.display_avatar.url)

    embed.set_author(
        name=f"{user.name} ({user.id})",
        icon_url=user.display_avatar.url,
        url=f"https://discord.com/users/{user.id}"
    )

    embed.add_field(name="ID", value=str(user.id), inline=True)
    embed.add_field(name="Nazwa", value=user.name, inline=True)
    embed.add_field(name="Pseudonim globalny", value=user.global_name or "Brak", inline=True)

    if user.discriminator != "0":
        embed.add_field(name="Hasztag", value=f"#{user.discriminator}", inline=True)


    embed.add_field(name="Bot", value="✅" if user.bot else "❌", inline=True)
    badges = get_user_badges(user.public_flags)
    embed.add_field(name="Odznaki", value=badges, inline=False)
    embed.add_field(name="Utworzono konto", value=user.created_at.strftime('%d.%m.%Y %H:%M'), inline=False)

    if user.banner:
        embed.set_image(url=user.banner.url)
    else:
        embed.add_field(name="Banner", value="Brak", inline=True)

    embed.set_footer(
        text=f"Wyszukane przez: {interaction.user} ({interaction.user.id})",
        icon_url=interaction.user.display_avatar.url
    )

    await interaction.response.send_message(embed=embed, ephemeral=True)

        # Publiczny embed z mentionem użytkownika, jeśli komenda użyta w wybranym kanale
    if interaction.channel.id == KANAL_DOCELOWY_ID_2:
        public_embed = zielony_embed(f"{interaction.user.mention} użył/a komendy **/search-discord**...")
        await interaction.channel.send(embed=public_embed)


@tree.command(name="check", description="Sprawdź informacje o użytkowniku (tylko administratorzy)")
@app_commands.describe(user="Użytkownik do sprawdzenia")
@app_commands.checks.has_permissions(administrator=True)
async def check(interaction: discord.Interaction, user: discord.Member):
    embed = discord.Embed(
        title=f"{user.name}",
        description=(
            f"**🆔 ID:** `{user.id}`\n"
            f"**📅 Konto utworzone:** {discord.utils.format_dt(user.created_at, style='F')}\n"
            f"**🚪 Dołączył na serwer:** {discord.utils.format_dt(user.joined_at, style='F')}"
        ),
        color=discord.Color.orange(),
    )
    embed.set_thumbnail(url=user.display_avatar.url)
    embed.set_footer(text="Searcher GG | Check")

    await interaction.response.send_message(embed=embed, ephemeral=True)

@tree.command(name="sprawdz-usage", description="Pokaż ile razy użyto komendy /search")
@app_commands.checks.has_permissions(administrator=True)
async def sprawdz_usage(interaction: discord.Interaction):
    count = get_search_usage()
    embed = discord.Embed(
        description=f"`🔍` Statystyka używania __/search__ >>> **{count}** ",
        color=discord.Color.orange()
    )
    embed.set_footer(text="Statystyki • Searcher GG")
    await interaction.response.send_message(embed=embed, ephemeral=True)

@tree.command(name="generuj-qr", description="Generuje kod QR z podanego linku")
@app_commands.describe(link="Link zaczynający się od http:// lub https://")
async def generuj_qr(interaction: discord.Interaction, link: str):
    if interaction.channel_id != ALLOWED_CHANNEL_ID:
        return await interaction.response.send_message(
            embed=discord.Embed(
                title="⛔ Nieodpowiedni kanał!",
                description=f"Możesz używać tej komendy tylko na <#{ALLOWED_CHANNEL_ID}>.",
                color=discord.Color.red()
            ),
            ephemeral=True
        )

    has_role = any(role.id == REQUIRED_ROLE_ID for role in interaction.user.roles)
    if not has_role:
        return await interaction.response.send_message(
            embed=discord.Embed(
                title="🔒 Brak wymaganej rangi!",
                description="Nie posiadasz roli <@&1397578435123085362> która posiada uprawnienia do używania tej funkcji.",
                color=discord.Color.red()
            ),
            ephemeral=True
        )

    if not (link.startswith("http://") or link.startswith("https://")):
        return await interaction.response.send_message(
            embed=discord.Embed(
                title="❌ Nieprawidłowy link!",
                description="Link musi zaczynać się od `http://` lub `https://`.",
                color=discord.Color.red()
            ),
            ephemeral=True
        )

    # Generuj QR kod
    qr_img = qrcode.make(link)
    buffered = io.BytesIO()
    qr_img.save(buffered, format="PNG")
    buffered.seek(0)

    file = discord.File(fp=buffered, filename="qr.png")
    # CDN link nie istnieje zanim nie wyślemy wiadomości, więc zrobimy sztuczkę:
    # Wysyłamy jako ephemeral z przyciskiem URL do załącznika (ten sam plik)
    embed = discord.Embed(
        title="Wygenerowany kod QR:",
        description=(
        f"`🔗` **Przeprowadzi do:** {link}\n\n"
        "`✅` Aby pobrać grafike **KODU QR** należy na discordzie **kliknąć prawym**, potem **Otwórz Link**, i "
        "kliknąć prawym w przeglądarce na grafikę oraz wybrać **Zapisz grafikę** lub **Kopiuj grafikę**!"
        ),
        color=discord.Color.blurple()
    )
    embed.set_image(url="attachment://qr.png")
    embed.set_footer(text=f"Searcher GG | Kod QR | {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

# Wysyłanie wiadomości z embedem + plikiem
    await interaction.response.send_message(embed=embed, file=file, ephemeral=True)

# Pobranie wiadomości i URL do pliku
    msg = await interaction.original_response()
    attachment_url = msg.attachments[0].url

# Utworzenie i dodanie przycisku
    view = QRView(file_url=attachment_url)
    await msg.edit(view=view)

            # Publiczny embed z mentionem użytkownika, jeśli komenda użyta w wybranym kanale
    if interaction.channel.id == KANAL_DOCELOWY_ID_3:
        public_embed = zielony_embed(f"{interaction.user.mention} użył/a komendy **/generuj-qr**...")
        await interaction.channel.send(embed=public_embed)

@client.event
async def on_ready():
    await tree.sync()
    await client.change_presence(
        status=discord.Status.dnd,
        activity=discord.Game(name="Wyszukiwanie...")
    )
    print(f"{client.user} jest gotowy!")

@client.event
async def on_member_join(member):
    channel = client.get_channel(CHANNEL_ID)
    if channel:
        await channel.send(f"Witaj na serwerze, {member.mention}! Skorzystaj z naszych usług.")

@client.event
async def on_member_remove(member):
    channel = client.get_channel(CHANNEL_ID)
    if channel:
        await channel.send(f"{member.mention} opuścił nasz serwer. Żegnaj 😢")


client.run(TOKEN)