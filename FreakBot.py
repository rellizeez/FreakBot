import os
import re
import time
import json
import asyncio
import discord
from discord import app_commands
from discord.ext import commands
from discord.ui import View, button

intents = discord.Intents.default()
intents.message_content = True
intents.members = True
intents.guilds = True
intents.guild_messages = True

bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)


def get_channel_by_setting(guild, channel_id_env, channel_name_env=None):
    channel_id = os.getenv(channel_id_env)
    if channel_id:
        channel = guild.get_channel(int(channel_id))
        if channel:
            return channel

    if channel_name_env:
        channel_name = os.getenv(channel_name_env)
        if channel_name:
            return discord.utils.get(guild.text_channels, name=channel_name)

    return None


async def send_log_message(guild, title, description, color=discord.Color.blurple()):
    channel = get_channel_by_setting(guild, "DISCORD_LOG_CHANNEL_ID", "DISCORD_LOG_CHANNEL_NAME")
    if channel is None:
        return

    embed = discord.Embed(title=title, description=description, color=color)
    embed.set_footer(text="Freak Bot")
    await channel.send(embed=embed)


CONFIG_PATH = os.path.join(os.path.dirname(__file__), "autorole_config.json")


def load_autorole_config():
    if not os.path.exists(CONFIG_PATH):
        return {}

    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_autorole_config(config):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(config, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def get_autorole_role_ids(guild_id: int):
    config = load_autorole_config()
    return config.get(str(guild_id), [])


def add_autorole_role_id(guild_id: int, role_id: int):
    config = load_autorole_config()
    role_ids = set(config.get(str(guild_id), []))
    role_ids.add(role_id)
    config[str(guild_id)] = list(role_ids)
    save_autorole_config(config)


def remove_autorole_role_id(guild_id: int, role_id: int):
    config = load_autorole_config()
    role_ids = set(config.get(str(guild_id), []))
    if role_id in role_ids:
        role_ids.remove(role_id)
        if role_ids:
            config[str(guild_id)] = list(role_ids)
        else:
            del config[str(guild_id)]
        save_autorole_config(config)


def clear_autorole_role_ids(guild_id: int):
    config = load_autorole_config()
    if str(guild_id) in config:
        del config[str(guild_id)]
        save_autorole_config(config)


TIMED_ROLE_CONFIG_PATH = os.path.join(os.path.dirname(__file__), "timed_roles.json")


def load_timed_roles():
    if not os.path.exists(TIMED_ROLE_CONFIG_PATH):
        return {}

    try:
        with open(TIMED_ROLE_CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_timed_roles(config):
    try:
        with open(TIMED_ROLE_CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(config, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def get_timed_roles(guild_id: int):
    config = load_timed_roles()
    return config.get(str(guild_id), [])


def set_timed_roles(guild_id: int, entries):
    config = load_timed_roles()
    config[str(guild_id)] = entries
    save_timed_roles(config)


def add_timed_role(guild_id: int, member_id: int, role_id: int, expire_at: int):
    entries = get_timed_roles(guild_id)
    entries = [entry for entry in entries if not (entry["member_id"] == member_id and entry["role_id"] == role_id)]
    entries.append({"member_id": member_id, "role_id": role_id, "expire_at": expire_at})
    set_timed_roles(guild_id, entries)


def remove_timed_role(guild_id: int, member_id: int, role_id: int):
    entries = get_timed_roles(guild_id)
    entries = [entry for entry in entries if not (entry["member_id"] == member_id and entry["role_id"] == role_id)]
    set_timed_roles(guild_id, entries)


def clear_timed_roles(guild_id: int):
    config = load_timed_roles()
    if str(guild_id) in config:
        del config[str(guild_id)]
        save_timed_roles(config)


def parse_duration(duration: str) -> int:
    duration = duration.strip().lower()
    match = re.fullmatch(r"(\d+)([dhms])", duration)
    if not match:
        raise ValueError("Неверный формат. Пример: 15d, 1h, 30m, 10s")

    value = int(match.group(1))
    unit = match.group(2)
    multipliers = {"d": 86400, "h": 3600, "m": 60, "s": 1}
    seconds = value * multipliers[unit]
    if seconds <= 0 or seconds > 60 * 86400:
        raise ValueError("Длительность должна быть от 1 секунды до 60 дней")

    return seconds


def get_expired_timed_roles():
    now = int(time.time())
    config = load_timed_roles()
    expired = []
    updated = False

    for guild_id, entries in config.items():
        remaining = []
        for entry in entries:
            if entry.get("expire_at", 0) <= now:
                expired.append((int(guild_id), entry))
            else:
                remaining.append(entry)

        if len(remaining) != len(entries):
            config[guild_id] = remaining
            updated = True

    if updated:
        save_timed_roles(config)

    return expired


async def give_auto_role(member):
    role_ids = get_autorole_role_ids(member.guild.id)
    roles = []

    if role_ids:
        for role_id in role_ids:
            role = member.guild.get_role(int(role_id))
            if role:
                roles.append(role)
    else:
        role_id = os.getenv("DISCORD_AUTO_ROLE_ID")
        role_name = os.getenv("DISCORD_AUTO_ROLE_NAME")

        if role_id:
            role = member.guild.get_role(int(role_id))
            if role:
                roles.append(role)
        elif role_name:
            role = discord.utils.get(member.guild.roles, name=role_name)
            if role:
                roles.append(role)

    if roles:
        try:
            await member.add_roles(*roles, reason="Авто-роль")
        except Exception:
            pass


temporary_channels = {}


def is_gateway_channel(channel_name: str) -> bool:
    """Проверяет, является ли канал переходным"""
    if channel_name is None:
        return False
    name_lower = channel_name.lower().strip()
    return any(gateway in name_lower for gateway in ["создать комнату", "создать войс", "➕"])


async def cleanup_empty_voice_channel(channel: discord.VoiceChannel):
    """Удаляет пустую временную комнату при любых обстоятельствах"""
    try:
        await asyncio.sleep(1)
        
        if channel and channel.id in temporary_channels:
            if len(channel.members) == 0:
                await channel.delete()
                del temporary_channels[channel.id]
                print(f"[OK] Udalena pustaya komnata: {channel.name}")
    except Exception as e:
        print(f"[ERROR] Pri udalenii komnaty: {e}")


@bot.event
async def on_voice_state_update(member, before, after):
    """Obrabatyvает все izmeneniya golosovykh kanalov"""
    
    guild = member.guild
    
    try:
        if before.channel != after.channel:
            before_channel = before.channel
            after_channel = after.channel
            
            if after_channel is not None and is_gateway_channel(after_channel.name):
                print(f"[*] Polzovatel {member.name} voshel v gateway: {after_channel.name}")
                try:
                    category = after_channel.category
                    room_name = f"room {member.name}"
                    
                    new_channel = await guild.create_voice_channel(
                        room_name,
                        category=category,
                        user_limit=2
                    )
                    
                    temporary_channels[new_channel.id] = member.id
                    print(f"[OK] Sozdana komnata: {new_channel.name}")
                    
                    await asyncio.sleep(0.5)
                    await member.move_to(new_channel)
                    print(f"[OK] Polzovatel {member.name} perenesen v {new_channel.name}")
                    
                    await send_log_message(
                        guild,
                        "[VOICE] Room created",
                        f"{member.mention} created room {new_channel.mention}",
                        discord.Color.teal()
                    )
                except Exception as e:
                    print(f"[ERROR] Pri sozdanii komnaty: {e}")
            
            if before_channel is not None and before_channel.id in temporary_channels:
                print(f"[*] Proverka pustoty kanala: {before_channel.name}")
                await cleanup_empty_voice_channel(before_channel)
    
    except Exception as e:
        print(f"[ERROR] V on_voice_state_update: {e}")


@bot.event
async def on_ready():
    print(f"Бот запущен как {bot.user} (ID: {bot.user.id})")
    print("Готов к модерации сервера!")

    try:
        guild_id = os.getenv("DISCORD_GUILD_ID")
        if guild_id:
            guild = discord.Object(id=int(guild_id))
            synced = await bot.tree.sync(guild=guild)
        else:
            synced = await bot.tree.sync()
        print(f"Зарегистрировано slash-команд: {len(synced)}")
    except Exception as error:
        print(f"Не удалось синхронизировать команды: {error}")

    async def timed_role_cleaner():
        await bot.wait_until_ready()
        while not bot.is_closed():
            expired = get_expired_timed_roles()
            for guild_id, entry in expired:
                guild = bot.get_guild(guild_id)
                if not guild:
                    continue

                member = guild.get_member(entry["member_id"])
                role = guild.get_role(entry["role_id"])
                if member and role:
                    try:
                        await member.remove_roles(role, reason="Тайм-роль истекла")
                    except Exception:
                        pass

            await asyncio.sleep(60)

    bot.loop.create_task(timed_role_cleaner())


@bot.event
async def on_member_join(member):
    welcome_channel = get_channel_by_setting(member.guild, "DISCORD_WELCOME_CHANNEL_ID", "DISCORD_WELCOME_CHANNEL_NAME")
    if welcome_channel is not None:
        embed = discord.Embed(title="👋 Добро пожаловать!", description=f"{member.mention}, добро пожаловать на сервер {member.guild.name}!", color=discord.Color.green())
        embed.set_thumbnail(url=member.display_avatar.url)
        await welcome_channel.send(embed=embed)

    await give_auto_role(member)
    await send_log_message(member.guild, "📥 Новый участник", f"{member.mention} присоединился к серверу.", discord.Color.green())


@bot.event
async def on_member_remove(member):
    await send_log_message(member.guild, "📤 Участник ушёл", f"{member.mention} покинул сервер.", discord.Color.orange())


@bot.hybrid_command(name="автороль", description="Настроить роль(и), выдаваемые при входе на сервер")
@app_commands.describe(role="Роль, которую выдать при входе")
@app_commands.describe(action="add, remove, list, clear")
@commands.has_permissions(manage_guild=True)
async def autorole(ctx, action: str = None, role: discord.Role = None):
    if ctx.guild is None:
        await ctx.send("Команду можно использовать только на сервере.")
        return

    action = (action or "list").lower()

    if action == "clear":
        clear_autorole_role_ids(ctx.guild.id)
        await ctx.send("✅ Все авто-роли удалены.")
        return

    if action == "list":
        role_ids = get_autorole_role_ids(ctx.guild.id)
        if not role_ids:
            await ctx.send("Авто-роли не настроены. Используйте `/автороль add @Роль`.")
            return

        roles = [ctx.guild.get_role(int(rid)) for rid in role_ids]
        roles = [r for r in roles if r is not None]

        if not roles:
            await ctx.send("Авто-роли не найдены. Возможно, роли были удалены на сервере.")
            return

        mentions = ", ".join(r.mention for r in roles)
        await ctx.send(f"Текущие авто-роли: {mentions}")
        return

    if action == "add":
        if role is None:
            await ctx.send("Укажите роль, которую нужно добавить: `/автороль add @Роль`.")
            return

        add_autorole_role_id(ctx.guild.id, role.id)
        await ctx.send(f"✅ Роль добавлена к авто-ролям: {role.mention}")
        return

    if action == "remove":
        if role is None:
            await ctx.send("Укажите роль, которую нужно удалить: `/автороль remove @Роль`.")
            return

        remove_autorole_role_id(ctx.guild.id, role.id)
        await ctx.send(f"✅ Роль удалена из авто-ролей: {role.mention}")
        return

    await ctx.send("Неправильное действие. Доступные: add, remove, list, clear.")


@bot.hybrid_command(name="таймроль", description="Выдать роль на время")
@app_commands.describe(member="Пользователь, которому выдать роль")
@app_commands.describe(role="Роль для выдачи")
@app_commands.describe(duration="Время действия: 15d, 1h, 30m")
@commands.has_permissions(manage_roles=True)
async def timerole(ctx, member: discord.Member, role: discord.Role, duration: str):
    if ctx.guild is None:
        await ctx.send("Команду можно использовать только на сервере.")
        return

    try:
        seconds = parse_duration(duration)
    except ValueError as e:
        await ctx.send(f"❌ {e}")
        return

    expire_at = int(time.time()) + seconds
    try:
        await member.add_roles(role, reason=f"Тайм-роль на {duration}")
        add_timed_role(ctx.guild.id, member.id, role.id, expire_at)
        await ctx.send(f"✅ Роль {role.mention} выдана {member.mention} на {duration}.")
    except Exception as e:
        await ctx.send(f"❌ Не удалось выдать роль: {e}")


@bot.hybrid_command(name="таймроль-remove", description="Удалить тайм-роль у пользователя")
@app_commands.describe(member="Пользователь")
@app_commands.describe(role="Роль для удаления")
@commands.has_permissions(manage_roles=True)
async def timerole_remove(ctx, member: discord.Member, role: discord.Role):
    if ctx.guild is None:
        await ctx.send("Команду можно использовать только на сервере.")
        return

    remove_timed_role(ctx.guild.id, member.id, role.id)
    try:
        await member.remove_roles(role, reason="Удаление тайм-роли")
        await ctx.send(f"✅ Тайм-роль {role.mention} удалена у {member.mention}.")
    except Exception as e:
        await ctx.send(f"❌ Не удалось убрать роль: {e}")


@bot.hybrid_command(name="пинг", description="Проверить задержку бота")
async def ping(ctx):
    await ctx.send(f"Pong! {round(bot.latency * 1000)}ms")


@app_commands.default_permissions(manage_messages=True)
@bot.hybrid_command(name="очистить", description="Удалить сообщения в канале")
@commands.has_permissions(manage_messages=True)
@app_commands.describe(amount="Сколько сообщений удалить")
async def clear_messages(ctx, amount: int = 5):
    if amount < 1 or amount > 100:
        await ctx.send("Укажите число от 1 до 100.")
        return

    await ctx.channel.purge(limit=amount + 1)
    await ctx.send(f"Удалено {amount} сообщений.", delete_after=3)
    await send_log_message(ctx.guild, "🧹 Очистка", f"{ctx.author.mention} очистил {amount} сообщений в {ctx.channel.mention}.", discord.Color.orange())


@clear_messages.error
async def clear_messages_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("У вас нет прав для удаления сообщений.")
    elif isinstance(error, commands.BadArgument):
        await ctx.send("Используйте: /очистить <количество>")
    else:
        await ctx.send(f"Ошибка: {error}")


@app_commands.default_permissions(kick_members=True)
@bot.hybrid_command(name="кик", description="Выгнать пользователя с сервера")
@commands.has_permissions(kick_members=True)
@app_commands.describe(member="Пользователь, которого нужно выгнать")
@app_commands.describe(reason="Причина исключения")
async def kick_member(ctx, member: discord.Member, *, reason: str = "Причина не указана"):
    if member == ctx.author:
        await ctx.send("Вы не можете выгнать сами себя.")
        return

    if member.top_role >= ctx.author.top_role and ctx.guild.owner != ctx.author:
        await ctx.send("Вы не можете выгнать этого пользователя.")
        return

    await member.kick(reason=reason)
    await ctx.send(f"Пользователь {member.mention} был выгнан. Причина: {reason}")
    await send_log_message(ctx.guild, "👢 Кик", f"{ctx.author.mention} выгнал {member.mention}. Причина: {reason}", discord.Color.red())


@kick_member.error
async def kick_member_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("У вас нет прав для исключения пользователей.")
    elif isinstance(error, commands.BadArgument):
        await ctx.send("Используйте: /кик <@пользователь> [причина]")
    else:
        await ctx.send(f"Ошибка: {error}")


@app_commands.default_permissions(ban_members=True)
@bot.hybrid_command(name="бан", description="Забанить пользователя")
@commands.has_permissions(ban_members=True)
@app_commands.describe(member="Пользователь, которого нужно забанить")
@app_commands.describe(reason="Причина бана")
async def ban_user(ctx, member: discord.User, *, reason: str = "Причина не указана"):
    if member == ctx.author:
        await ctx.send("Вы не можете забанить сами себя.")
        return

    await ctx.guild.ban(member, reason=reason)
    await ctx.send(f"Пользователь {member.mention} был забанен. Причина: {reason}")
    await send_log_message(ctx.guild, "🔨 Бан", f"{ctx.author.mention} забанил {member.mention}. Причина: {reason}", discord.Color.red())


@ban_user.error
async def ban_user_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("У вас нет прав для банов.")
    elif isinstance(error, commands.BadArgument):
        await ctx.send("Используйте: /бан <@пользователь> [причина]")
    else:
        await ctx.send(f"Ошибка: {error}")


@app_commands.default_permissions(ban_members=True)
@bot.hybrid_command(name="разбан", description="Разбанить пользователя")
@commands.has_permissions(ban_members=True)
@app_commands.describe(user="Пользователь, которого нужно разбанить")
@app_commands.describe(reason="Причина разбана")
async def unban_user(ctx, user: discord.User, *, reason: str = "Причина не указана"):
    await ctx.guild.unban(user, reason=reason)
    await ctx.send(f"Пользователь {user.mention} был разбанен. Причина: {reason}")
    await send_log_message(ctx.guild, "🔓 Разбан", f"{ctx.author.mention} разбанил {user.mention}. Причина: {reason}", discord.Color.green())


@unban_user.error
async def unban_user_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("У вас нет прав для разбана.")
    elif isinstance(error, commands.BadArgument):
        await ctx.send("Используйте: /разбан <@пользователь> [причина]")
    else:
        await ctx.send(f"Ошибка: {error}")


class TicketView(View):
    def __init__(self, channel: discord.TextChannel, owner_id: int):
        super().__init__(timeout=None)
        self.channel = channel
        self.owner_id = owner_id

    @button(label="Закрыть тикет", style=discord.ButtonStyle.red, emoji="🔒")
    async def close_ticket(self, interaction: discord.Interaction, button):
        if interaction.user.id != self.owner_id and not interaction.user.guild_permissions.manage_channels:
            await interaction.response.send_message("Только владелец тикета или модератор могут закрыть его.", ephemeral=True)
            return

        await self.channel.set_permissions(interaction.guild.default_role, send_messages=False, view_channel=False)
        await self.channel.send("🔒 Тикет закрыт. Модераторы могут продолжить работу здесь.")
        await interaction.response.send_message("Тикет закрыт.", ephemeral=True)

    @button(label="Удалить тикет", style=discord.ButtonStyle.grey, emoji="🗑")
    async def delete_ticket(self, interaction: discord.Interaction, button):
        if interaction.user.id != self.owner_id and not interaction.user.guild_permissions.manage_channels:
            await interaction.response.send_message("Только владелец тикета или модератор могут удалить его.", ephemeral=True)
            return

        await interaction.response.send_message("Тикет удаляется...", ephemeral=True)
        await self.channel.delete()


class InvitePanelView(View):
    def __init__(self, guild: discord.Guild):
        super().__init__(timeout=None)
        self.guild = guild

    @button(label="Получить инвайт", style=discord.ButtonStyle.green, emoji="✉️")
    async def get_invite(self, interaction: discord.Interaction, button):
        try:
            invite = await interaction.channel.create_invite(max_uses=1, unique=True)
            await interaction.response.send_message(f"Вот ваша одноразовая ссылка: {invite.url}", ephemeral=True)
        except Exception as error:
            await interaction.response.send_message(f"Не удалось создать ссылку: {error}", ephemeral=True)


class TicketPanelView(View):
    def __init__(self, guild: discord.Guild):
        super().__init__(timeout=None)
        self.guild = guild

    @button(label="Создать тикет", style=discord.ButtonStyle.blurple, emoji="🎫")
    async def create_ticket_button(self, interaction: discord.Interaction, button):
        await interaction.response.defer(ephemeral=True)
        
        category = discord.utils.get(self.guild.categories, name="🎫 Тикеты")
        if category is None:
            category = await self.guild.create_category("🎫 Тикеты")

        existing_channel = discord.utils.get(category.text_channels, topic=f"owner:{interaction.user.id}")
        if existing_channel is not None:
            await interaction.followup.send(f"У вас уже есть активный тикет: {existing_channel.mention}", ephemeral=True)
            return

        channel_name = f"ticket-{interaction.user.name.lower()}-{interaction.user.discriminator}"
        overwrites = {
            self.guild.default_role: discord.PermissionOverwrite(view_channel=False, send_messages=False),
            interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
        }

        for role in self.guild.roles:
            if role.permissions.manage_messages or role.permissions.manage_channels or role.permissions.kick_members or role.permissions.ban_members:
                overwrites[role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)

        channel = await self.guild.create_text_channel(channel_name, category=category, overwrites=overwrites, topic=f"owner:{interaction.user.id}")
        view = TicketView(channel, interaction.user.id)

        embed = discord.Embed(title="🎫 Тикет создан", color=discord.Color.blurple())
        embed.add_field(name="Пользователь", value=interaction.user.mention, inline=False)
        embed.add_field(name="ID тикета", value=f"#{channel_name.split('-')[-1]}", inline=False)
        embed.set_footer(text="Используйте кнопки ниже для управления тикетом")

        await channel.send(content=interaction.user.mention, embed=embed, view=view)
        await interaction.followup.send(f"✅ Тикет создан: {channel.mention}", ephemeral=True)
        await send_log_message(self.guild, "🎫 Тикет", f"{interaction.user.mention} создал тикет через панель", discord.Color.blurple())


class EmbedBuilderModal(discord.ui.Modal):
    def __init__(self, embed_data: dict = None):
        super().__init__(title="Чат-редактор эмбеда", timeout=900)
        self.embed_data = embed_data or {
            "title": "",
            "description": "",
            "color": "0x7289da",
            "author": "",
            "image": "",
            "footer": ""
        }

        self.title_input = discord.ui.TextInput(
            label="Заголовок",
            placeholder="Название эмбеда",
            default=self.embed_data.get("title", ""),
            max_length=256,
            required=False
        )

        self.description_input = discord.ui.TextInput(
            label="Описание",
            placeholder="Основной текст эмбеда",
            default=self.embed_data.get("description", ""),
            style=discord.TextStyle.paragraph,
            max_length=4000,
            required=False
        )

        self.color_input = discord.ui.TextInput(
            label="Цвет (HEX или name)",
            placeholder="Пример: 0xFF0000 или red",
            default=self.embed_data.get("color", "0x7289da"),
            max_length=20,
            required=False
        )

        self.author_input = discord.ui.TextInput(
            label="Автор",
            placeholder="Имя автора",
            default=self.embed_data.get("author", ""),
            max_length=256,
            required=False
        )

        self.image_input = discord.ui.TextInput(
            label="URL изображения",
            placeholder="https://...",
            default=self.embed_data.get("image", ""),
            max_length=256,
            required=False
        )

        self.add_item(self.title_input)
        self.add_item(self.description_input)
        self.add_item(self.color_input)
        self.add_item(self.author_input)
        self.add_item(self.image_input)

    async def on_submit(self, interaction: discord.Interaction):
        color_str = (self.color_input.value or "0x7289da").strip()
        try:
            if color_str.startswith(("0x", "0X")):
                color = discord.Color(int(color_str, 16))
            elif color_str.isdigit():
                color = discord.Color(int(color_str))
            else:
                color_func = getattr(discord.Color, color_str.lower(), None)
                color = color_func() if callable(color_func) else discord.Color.blurple()
        except Exception:
            color = discord.Color.blurple()

        embed = discord.Embed(
            title=self.title_input.value or None,
            description=self.description_input.value or None,
            color=color
        )

        if self.author_input.value:
            embed.set_author(name=self.author_input.value)

        if self.image_input.value:
            embed.set_image(url=self.image_input.value)

        view = EmbedBuilderView(embed, {
            "title": self.title_input.value,
            "description": self.description_input.value,
            "color": color_str,
            "author": self.author_input.value,
            "image": self.image_input.value
        })

        await interaction.response.defer(ephemeral=True)
        await interaction.followup.send(embed=embed, view=view, ephemeral=True)


class EmbedBuilderView(View):
    def __init__(self, embed: discord.Embed, embed_data: dict):
        super().__init__(timeout=None)
        self.embed = embed
        self.embed_data = embed_data

    @button(label="Редактировать", style=discord.ButtonStyle.primary, emoji="✏️")
    async def edit_embed(self, interaction: discord.Interaction, button):
        modal = EmbedBuilderModal(self.embed_data)
        await interaction.response.send_modal(modal)

    @button(label="Отправить", style=discord.ButtonStyle.success, emoji="✅")
    async def send_embed(self, interaction: discord.Interaction, button):
        await interaction.response.defer(ephemeral=True)
        await interaction.channel.send(embed=self.embed)
        await interaction.followup.send("✅ Эмбед отправлен в канал!", ephemeral=True)

    @button(label="Удалить", style=discord.ButtonStyle.danger, emoji="🗑️")
    async def delete_embed(self, interaction: discord.Interaction, button):
        await interaction.response.defer(ephemeral=True)
        await interaction.message.delete()


class VoiceRoomSizeModal(discord.ui.Modal):
    def __init__(self, channel: discord.VoiceChannel, guild: discord.Guild, user_id: int):
        super().__init__(title="Редактор размера комнаты", timeout=300)
        self.channel = channel
        self.guild = guild
        self.user_id = user_id
        self.size_input = discord.ui.TextInput(
            label="Количество мест (1-99)",
            placeholder="Введите число",
            min_length=1,
            max_length=2,
            required=True
        )
        self.add_item(self.size_input)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            size = int(self.size_input.value)
            if size < 1 or size > 99:
                await interaction.response.send_message("❌ Укажите число от 1 до 99!", ephemeral=True)
                return

            await self.channel.edit(user_limit=size)
            await interaction.response.send_message(f"✅ Лимит установлен на **{size}** человек", ephemeral=True)
            await send_log_message(self.guild, "[VOICE] Limit", f"Пользователь установил лимит на {size} человек", discord.Color.teal())
        except ValueError:
            await interaction.response.send_message("❌ Введите корректное число!", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"❌ Ошибка: {e}", ephemeral=True)


class VoiceRoomEditorView(View):
    def __init__(self, guild: discord.Guild):
        super().__init__(timeout=None)
        self.guild = guild

    @button(label="Изменить размер", style=discord.ButtonStyle.primary, emoji="📏")
    async def edit_room_size(self, interaction: discord.Interaction, button):
        if interaction.user.voice is None or interaction.user.voice.channel is None:
            await interaction.response.send_message("❌ Вы не в голосовой комнате!", ephemeral=True)
            return

        channel = interaction.user.voice.channel
        
        if channel.id not in temporary_channels:
            await interaction.response.send_message("❌ Это не временная комната!", ephemeral=True)
            return

        if temporary_channels[channel.id] != interaction.user.id:
            await interaction.response.send_message("❌ Только создатель может редактировать размер комнаты!", ephemeral=True)
            return

        modal = VoiceRoomSizeModal(channel, self.guild, interaction.user.id)
        await interaction.response.send_modal(modal)


@bot.hybrid_command(name="тикет", description="Создать тикет поддержки")
@app_commands.describe(reason="Кратко опишите проблему")
async def create_ticket(ctx, reason: str = "Без описания"):
    if ctx.guild is None:
        await ctx.send("Команду можно использовать только на сервере.")
        return

    category = discord.utils.get(ctx.guild.categories, name="🎫 Тикеты")
    if category is None:
        category = await ctx.guild.create_category("🎫 Тикеты")

    existing_channel = discord.utils.get(category.text_channels, topic=f"owner:{ctx.author.id}")
    if existing_channel is not None:
        await ctx.send(f"У вас уже есть активный тикет: {existing_channel.mention}")
        return

    channel_name = f"ticket-{ctx.author.name.lower()}-{ctx.author.discriminator}"
    overwrites = {
        ctx.guild.default_role: discord.PermissionOverwrite(view_channel=False, send_messages=False),
        ctx.author: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
    }

    for role in ctx.guild.roles:
        if role.permissions.manage_messages or role.permissions.manage_channels or role.permissions.kick_members or role.permissions.ban_members:
            overwrites[role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)

    channel = await ctx.guild.create_text_channel(channel_name, category=category, overwrites=overwrites, topic=f"owner:{ctx.author.id}")
    view = TicketView(channel, ctx.author.id)

    embed = discord.Embed(title="🎫 Тикет создан", color=discord.Color.blurple())
    embed.add_field(name="Пользователь", value=ctx.author.mention, inline=False)
    embed.add_field(name="Причина", value=reason, inline=False)
    embed.set_footer(text="Используйте кнопки ниже для управления тикетом")

    await channel.send(content=ctx.author.mention, embed=embed, view=view)
    await ctx.send(f"Тикет создан: {channel.mention}")
    await send_log_message(ctx.guild, "🎫 Тикет", f"{ctx.author.mention} открыл тикет: {reason}", discord.Color.blurple())


@bot.hybrid_command(name="комната", description="Создать голосовую комнату")
@app_commands.describe(name="Название комнаты")
async def create_voice_room(ctx, name: str = "Комната"):
    if ctx.guild is None:
        await ctx.send("Команду можно использовать только на сервере.")
        return

    category = discord.utils.get(ctx.guild.categories, name="🎤 Голосовые комнаты")
    if category is None:
        category = await ctx.guild.create_category("🎤 Голосовые комнаты")

    safe_name = "".join(ch for ch in name if ch.isalnum() or ch in " -_") or "Комната"
    safe_name = safe_name[:30]
    channel_name = f"{safe_name}-{ctx.author.name}"[:100]

    channel = await ctx.guild.create_voice_channel(channel_name, category=category)
    await ctx.send(f"Голосовая комната создана: {channel.mention}")
    await send_log_message(ctx.guild, "🎤 Голосовая комната", f"{ctx.author.mention} создал комнату {channel.mention}.", discord.Color.teal())


@bot.hybrid_command(name="войс-переход", description="Создать войс-канал для автоматического переброса в личные комнаты")
@commands.has_permissions(manage_channels=True)
async def create_voice_gateway(ctx):
    if ctx.guild is None:
        await ctx.send("Команду можно использовать только на сервере.")
        return

    category = discord.utils.get(ctx.guild.categories, name="🎤 Голосовые комнаты")
    if category is None:
        category = await ctx.guild.create_category("🎤 Голосовые комнаты")

    gateway_channel = await ctx.guild.create_voice_channel("➕ создать комнату", category=category)
    
    embed = discord.Embed(
        title="🎤 Переходной канал создан",
        description=f"Когда кто-то войдет в канал {gateway_channel.mention}, ему будет создана личная комната с лимитом 2 человека.",
        color=discord.Color.teal()
    )
    await ctx.send(embed=embed)
    await send_log_message(ctx.guild, "🎤 Переходной канал", f"{ctx.author.mention} создал переходной канал {gateway_channel.mention}.", discord.Color.teal())


@bot.hybrid_command(name="переименовать", description="Переименовать текущую голосовую комнату")
@app_commands.describe(name="Новое название комнаты")
async def rename_voice_channel(ctx, *, name: str):
    if ctx.author.voice is None or ctx.author.voice.channel is None:
        await ctx.send("❌ Вы не в голосовой комнате!")
        return

    channel = ctx.author.voice.channel
    
    if channel.id not in temporary_channels:
        await ctx.send("❌ Эта комната не является временной и не может быть переименована!")
        return

    if temporary_channels[channel.id] != ctx.author.id:
        await ctx.send("❌ Вы не создавали эту комнату! Только создатель может переименовать.")
        return

    safe_name = "".join(ch for ch in name if ch.isalnum() or ch in " -_") or "Комната"
    safe_name = safe_name[:30]
    new_name = f"🎮 {safe_name}"

    try:
        await channel.edit(name=new_name)
        await ctx.send(f"✅ Комната переименована в: **{new_name}**")
        await send_log_message(ctx.guild, "🔤 Переименование комнаты", f"{ctx.author.mention} переименовал комнату в **{new_name}**", discord.Color.teal())
    except Exception as e:
        await ctx.send(f"❌ Ошибка при переименовании: {e}")


@bot.hybrid_command(name="название-комнаты", description="Изменить название голосовой комнаты")
@app_commands.describe(name="Новое название комнаты")
async def set_voice_name(ctx, *, name: str):
    if ctx.author.voice is None or ctx.author.voice.channel is None:
        await ctx.send("Vyi ne v golosovoj komnate!")
        return

    channel = ctx.author.voice.channel
    
    if channel.id not in temporary_channels:
        await ctx.send("Eta komnata ne vremennaya!")
        return

    if temporary_channels[channel.id] != ctx.author.id:
        await ctx.send("Tolko sozdatel komnaty mozhet izmenit nazvanie!")
        return

    safe_name = "".join(ch for ch in name if ch.isalnum() or ch in " -_") or "Room"
    safe_name = safe_name[:30]
    new_name = f"room {safe_name}"

    try:
        await channel.edit(name=new_name)
        await ctx.send(f"[OK] Komnata pereimenovana v: **{new_name}**")
    except Exception as e:
        await ctx.send(f"[ERROR] Oshibka: {e}")


@bot.hybrid_command(name="размер-комнаты", description="Изменить максимальное количество участников")
@app_commands.describe(size="Количество людей (1-99)")
async def set_voice_limit(ctx, size: int):
    if ctx.author.voice is None or ctx.author.voice.channel is None:
        await ctx.send("Vyi ne v golosovoj komnate!")
        return

    channel = ctx.author.voice.channel
    
    if channel.id not in temporary_channels:
        await ctx.send("Eta komnata ne vremennaya!")
        return

    if temporary_channels[channel.id] != ctx.author.id:
        await ctx.send("Tolko sozdatel komnaty mozhet izmenit razmer!")
        return

    if size < 1 or size > 99:
        await ctx.send("Ukazhite chislo ot 1 do 99!")
        return

    try:
        await channel.edit(user_limit=size)
        await ctx.send(f"[OK] Limit ustanavlen na: **{size}** chelovek")
        await send_log_message(ctx.guild, "[VOICE] Limit", f"{ctx.author.mention} postavil limit na {size} chelovek", discord.Color.teal())
    except Exception as e:
        await ctx.send(f"[ERROR] Oshibka: {e}")


@bot.hybrid_command(name="панель", description="Создать панель с кнопкой для инвайта")
@commands.has_permissions(manage_channels=True)
async def create_invite_panel(ctx):
    if ctx.guild is None:
        await ctx.send("Команду можно использовать только на сервере.")
        return

    embed = discord.Embed(title="🎉 Получи инвайт на сервер", color=discord.Color.gold())
    embed.description = "Нажми кнопку ниже, чтобы получить одноразовую ссылку на сервер."
    embed.set_footer(text="Ссылка действительна 1 раз")

    view = InvitePanelView(ctx.guild)
    await ctx.send(embed=embed, view=view)
    await send_log_message(ctx.guild, "🪪 Панель инвайтов", f"{ctx.author.mention} создал панель инвайтов.", discord.Color.gold())


@bot.hybrid_command(name="панель-тикет", description="Создать панель для тикетов с кастомным названием")
@commands.has_permissions(manage_channels=True)
@app_commands.describe(title="Название панели")
@app_commands.describe(description="Описание панели (что она делает)")
async def create_ticket_panel(ctx, title: str, *, description: str = "Нажмите кнопку ниже, чтобы создать тикет поддержки"):
    if ctx.guild is None:
        await ctx.send("Команду можно использовать только на сервере.")
        return

    embed = discord.Embed(title=title, color=discord.Color.blurple())
    embed.description = description
    embed.set_footer(text="Поддержка | Нажми кнопку ниже")

    view = TicketPanelView(ctx.guild)
    await ctx.send(embed=embed, view=view)
    await send_log_message(ctx.guild, "🎫 Панель тикетов", f"{ctx.author.mention} создал панель тикетов: {title}", discord.Color.blurple())
    await ctx.send("✅ Панель создана!", delete_after=5)


@bot.hybrid_command(name="панель-редактор", description="Создать панель для редактирования голосовой комнаты")
@commands.has_permissions(manage_channels=True)
async def create_voice_editor_panel(ctx):
    if ctx.guild is None:
        await ctx.send("Команду можно использовать только на сервере.")
        return

    embed = discord.Embed(title="🎮 Редактор голосовой комнаты", color=discord.Color.blurple())
    embed.description = "Нажми кнопку ниже, чтобы изменить размер своей комнаты.\n\n**Требование:** Ты должен быть в голосовой комнате, которую создал."
    embed.set_footer(text="Доступно только для создателей комнат")

    view = VoiceRoomEditorView(ctx.guild)
    await ctx.send(embed=embed, view=view)
    await send_log_message(ctx.guild, "🎮 Панель редактора", f"{ctx.author.mention} создал панель редактора комнат.", discord.Color.blurple())
    await ctx.send("✅ Панель создана!", delete_after=5)


async def open_embed_builder(target):
    if getattr(target, "guild", None) is None:
        await target.send("Команду можно использовать только на сервере.")
        return

    modal = EmbedBuilderModal()
    if isinstance(target, discord.Interaction):
        await target.response.send_modal(modal)
    else:
        if getattr(target, "interaction", None) is not None:
            await target.interaction.response.send_modal(modal)
        else:
            await target.send("Откройте это через слэш-команду, чтобы использовать редактор эмбеда.")


@bot.command(name="эмбед")
async def embed_builder(ctx):
    await open_embed_builder(ctx)


@bot.tree.command(name="embed", description="Открыть чат-редактор эмбеда")
async def embed_builder_slash(interaction: discord.Interaction):
    await open_embed_builder(interaction)


@bot.command(name="эмбед-генератор")
async def embed_generator(ctx):
    await open_embed_builder(ctx)


@bot.tree.command(name="embed-generator", description="Открыть чат-редактор эмбеда")
async def embed_generator_slash(interaction: discord.Interaction):
    await open_embed_builder(interaction)


if __name__ == "__main__":
    print("=" * 50)
    print("[BOT] FREAK BOT - Zapusk")
    print("=" * 50)
    
    token = os.getenv("DISCORD_TOKEN")
    
    if not token:
        print("\n[WARNING] Token ne najden v okruzhenii.")
        print("Vvedite token bota:\n")
        token = input("Token: ").strip()
    
    if not token:
        print("\n[ERROR] Token ne vveden!")
        exit(1)
    
    print(f"\n[OK] Token polucen")
    print("[*] Zapusk bota...\n")
    
    try:
        bot.run(token)
    except Exception as e:
        print(f"\n[ERROR] Oshibka: {e}")
        exit(1)
