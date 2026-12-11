#!/usr/bin/env python3
"""
Rig Control Bot - Discord bot for HAOS
Manages PC wake/sleep and Discord server administration
"""

import os
import logging
import asyncio
import json
from datetime import datetime, timedelta
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands, tasks
import aiohttp

# Configuration from environment
DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
HA_URL = os.getenv("HA_URL", "http://homeassistant:8123")
HA_TOKEN = os.getenv("HA_TOKEN")
PC_MAC = os.getenv("PC_MAC")
ADMIN_USER_ID = os.getenv("ADMIN_USER_ID")
IDLE_TIMEOUT_MINUTES = int(os.getenv("IDLE_TIMEOUT_MINUTES", "0"))  # 0 = disabled
NOTIFY_BEFORE_SLEEP_MINUTES = int(os.getenv("NOTIFY_BEFORE_SLEEP_MINUTES", "5"))

# Logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Discord bot setup
intents = discord.Intents.default()
intents.message_content = True
intents.members = True

bot = commands.Bot(command_prefix="!", intents=intents)
tree = bot.tree


class HomeAssistantClient:
    """Home Assistant API client"""
    
    def __init__(self, url: str, token: str):
        self.url = url.rstrip('/')
        self.token = token
        self.headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json"
        }
    
    async def call_service(self, domain: str, service: str, data: dict = None):
        """Call a Home Assistant service"""
        url = f"{self.url}/api/services/{domain}/{service}"
        async with aiohttp.ClientSession() as session:
            async with session.post(url, json=data or {}, headers=self.headers) as resp:
                if resp.status == 200:
                    return await resp.json()
                else:
                    error = await resp.text()
                    logger.error(f"HA API error {resp.status}: {error}")
                    raise Exception(f"HA API error: {resp.status}")
    
    async def wake_pc(self):
        """Wake PC via Wake-on-LAN"""
        if not PC_MAC:
            raise ValueError("PC_MAC not configured")
        
        return await self.call_service("wake_on_lan", "send_magic_packet", {
            "mac": PC_MAC
        })
    
    async def shutdown_pc(self):
        """Shutdown PC via mini-service HTTP"""
        # Call the Python shutdown service running on the PC
        url = "http://10.0.0.33:5000/shutdown"
        headers = {"Authorization": "***"}
        async with aiohttp.ClientSession() as session:
            async with session.post(url, headers=headers) as resp:
                if resp.status == 200:
                    return await resp.json()
                else:
                    raise Exception(f"Shutdown service returned {resp.status}")
    
    async def get_pc_status(self) -> str:
        """Check if PC is online (ping or sensor)"""
        # Try to get status from a ping sensor or device tracker
        # Adjust entity_id based on your HA setup
        url = f"{self.url}/api/states/device_tracker.pc_rig"
        async with aiohttp.ClientSession() as session:
            async with session.get(url, headers=self.headers) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data.get("state", "unknown")
                else:
                    return "unknown"


class PCStateManager:
    """Manages PC state and idle timeout"""
    
    def __init__(self, ha_client: HomeAssistantClient):
        self.ha = ha_client
        self.last_activity: Optional[datetime] = None
        self.sleep_notified = False
        self.pending_sleep_task: Optional[asyncio.Task] = None
    
    def update_activity(self):
        """Update last activity timestamp"""
        self.last_activity = datetime.now()
        self.sleep_notified = False
        
        # Cancel pending sleep if exists
        if self.pending_sleep_task and not self.pending_sleep_task.done():
            self.pending_sleep_task.cancel()
            logger.info("Cancelled pending sleep task")
    
    async def check_idle_timeout(self):
        """Check if PC should enter sleep mode"""
        # Auto-sleep disabled - only manual /sleep command
        return
        
        if not self.last_activity:
            return
        
        idle_time = datetime.now() - self.last_activity
        idle_minutes = idle_time.total_seconds() / 60
        
        # Notify before sleep
        notify_threshold = IDLE_TIMEOUT_MINUTES - NOTIFY_BEFORE_SLEEP_MINUTES
        if idle_minutes >= notify_threshold and not self.sleep_notified:
            self.sleep_notified = True
            await self.send_sleep_notification()
        
        # Auto-sleep after timeout (but wait for user confirmation)
        # In this version, we just notify and wait for /cancel_sleep or activity
    
    async def send_sleep_notification(self):
        """Send notification to Discord about pending sleep"""
        if not bot.is_ready():
            return
        
        # Find the configured channel or use first available
        channel = None
        for guild in bot.guilds:
            # Try to find a specific channel, fallback to first text channel
            channel = discord.utils.get(guild.text_channels, name="rig-control")
            if not channel:
                channel = guild.text_channels[0]
            break
        
        if channel:
            embed = discord.Embed(
                title="💤 PC va s'éteindre",
                description=f"Inactivité détectée ({IDLE_TIMEOUT_MINUTES} min).\n"
                           f"Le PC s'éteindra automatiquement.\n\n"
                           f"**Pour annuler:** `/cancel_sleep` ou envoyez une requête",
                color=discord.Color.orange()
            )
            embed.set_footer(text=f"Timeout: {IDLE_TIMEOUT_MINUTES}min | Notification: {NOTIFY_BEFORE_SLEEP_MINUTES}min avant")
            
            try:
                await channel.send(embed=embed)
                logger.info("Sent sleep notification")
            except Exception as e:
                logger.error(f"Failed to send notification: {e}")


# Global instances
ha_client: Optional[HomeAssistantClient] = None
pc_state: Optional[PCStateManager] = None


@bot.event
async def on_ready():
    """Bot ready event"""
    global ha_client, pc_state
    
    logger.info(f"Bot connected as {bot.user}")
    
    # Initialize HA client
    ha_client = HomeAssistantClient(HA_URL, HA_TOKEN)
    pc_state = PCStateManager(ha_client)
    
    # Sync slash commands to specific guild (Jeremy's server)
    try:
        guild_id = 1571994989808849019  # Jeremy's server ID
        guild = discord.Object(id=guild_id)
        
        # Copy global commands to this guild
        tree.copy_global_to(guild=guild)
        
        # Sync to this guild (instant, not global)
        synced = await tree.sync(guild=guild)
        logger.info(f"Synced {len(synced)} command(s) to guild {guild_id}")
    except Exception as e:
        logger.error(f"Failed to sync commands: {e}")
    
    # Start idle check task
    if not pc_state.check_idle.is_running():
        pc_state.check_idle.start()


@tasks.loop(minutes=1)
async def check_idle_task(self):
    """Periodic idle check"""
    await self.check_idle_timeout()

# Attach the loop to PCStateManager
PCStateManager.check_idle = check_idle_task


@tree.command(name="wake", description="Réveille le PC rig IA")
async def wake_pc(interaction: discord.Interaction):
    """Wake PC command"""
    await interaction.response.defer()
    
    try:
        await ha_client.wake_pc()
        pc_state.update_activity()
        
        embed = discord.Embed(
            title="✅ Rig IA en cours de réveil",
            description="Le PC démarre...\nUtilisez `/status` pour vérifier l'état.",
            color=discord.Color.green()
        )
        await interaction.followup.send(embed=embed)
        logger.info("PC wake command executed")
        
    except Exception as e:
        logger.error(f"Wake failed: {e}")
        embed = discord.Embed(
            title="❌ Erreur de réveil",
            description=str(e),
            color=discord.Color.red()
        )
        await interaction.followup.send(embed=embed)


@tree.command(name="sleep", description="Éteint le PC rig IA")
@app_commands.describe(confirm="Confirmer l'extinction (oui/non)")
async def sleep_pc(interaction: discord.Interaction, confirm: str = "non"):
    """Sleep PC command with confirmation"""
    if confirm.lower() != "oui":
        embed = discord.Embed(
            title="⚠️ Confirmation requise",
            description="Tapez `/sleep oui` pour confirmer l'extinction du PC.",
            color=discord.Color.orange()
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)
        return
    
    await interaction.response.defer()
    
    try:
        await ha_client.shutdown_pc()
        
        embed = discord.Embed(
            title="✅ Arrêt du rig IA lancé",
            description="Le PC s'éteindra dans quelques secondes.",
            color=discord.Color.green()
        )
        await interaction.followup.send(embed=embed)
        logger.info("PC shutdown command executed")
        
    except Exception as e:
        logger.error(f"Shutdown failed: {e}")
        embed = discord.Embed(
            title="❌ Erreur d'arrêt",
            description=str(e),
            color=discord.Color.red()
        )
        await interaction.followup.send(embed=embed)


@tree.command(name="status", description="Vérifie le status du rig IA")
async def status_pc(interaction: discord.Interaction):
    """Check PC status"""
    await interaction.response.defer()
    
    try:
        state = await ha_client.get_pc_status()
        
        if state == "home":
            embed = discord.Embed(
                title="🟢 Rig IA: EN LIGNE",
                description="Le PC est allumé et accessible.",
                color=discord.Color.green()
            )
        elif state == "not_home":
            embed = discord.Embed(
                title="🔴 Rig IA: HORS LIGNE",
                description="Le PC est éteint ou inaccessible.",
                color=discord.Color.red()
            )
        else:
            embed = discord.Embed(
                title="⚪ Rig IA: STATUS INCONNU",
                description=f"État: {state}",
                color=discord.Color.greyple()
            )
        
        await interaction.followup.send(embed=embed)
        
    except Exception as e:
        logger.error(f"Status check failed: {e}")
        embed = discord.Embed(
            title="❌ Erreur de vérification",
            description=str(e),
            color=discord.Color.red()
        )
        await interaction.followup.send(embed=embed)


@tree.command(name="cancel_sleep", description="Annule l'extinction automatique")
async def cancel_sleep(interaction: discord.Interaction):
    """Cancel pending sleep"""
    pc_state.update_activity()
    
    embed = discord.Embed(
        title="✅ Extinction annulée",
        description="Le PC restera allumé.",
        color=discord.Color.green()
    )
    await interaction.response.send_message(embed=embed, ephemeral=True)
    logger.info("Sleep cancelled by user")


# Admin commands (restricted to ADMIN_USER_ID)
def is_admin():
    """Check if user is admin"""
    async def predicate(interaction: discord.Interaction) -> bool:
        return str(interaction.user.id) == ADMIN_USER_ID
    return app_commands.check(predicate)


@tree.command(name="admin_purge", description="[Admin] Supprime N messages")
@app_commands.describe(count="Nombre de messages à supprimer (1-100)")
@is_admin()
async def admin_purge(interaction: discord.Interaction, count: app_commands.Range[int, 1, 100]):
    """Purge messages"""
    await interaction.response.defer(ephemeral=True)
    
    try:
        deleted = await interaction.channel.purge(limit=count)
        embed = discord.Embed(
            title="✅ Messages supprimés",
            description=f"{len(deleted)} message(s) supprimé(s).",
            color=discord.Color.green()
        )
        await interaction.followup.send(embed=embed, ephemeral=True)
        logger.info(f"Admin {interaction.user.id} purged {len(deleted)} messages")
        
    except Exception as e:
        logger.error(f"Purge failed: {e}")
        embed = discord.Embed(
            title="❌ Erreur de suppression",
            description=str(e),
            color=discord.Color.red()
        )
        await interaction.followup.send(embed=embed, ephemeral=True)


@tree.command(name="admin_create_channel", description="[Admin] Crée un salon textuel")
@app_commands.describe(name="Nom du salon", category="Catégorie (optionnel)")
@is_admin()
async def admin_create_channel(interaction: discord.Interaction, name: str, category: str = None):
    """Create text channel"""
    await interaction.response.defer(ephemeral=True)
    
    try:
        guild = interaction.guild
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True)
        }
        
        # Add admin permissions
        if ADMIN_USER_ID:
            admin_user = guild.get_member(int(ADMIN_USER_ID))
            if admin_user:
                overwrites[admin_user] = discord.PermissionOverwrite(view_channel=True, send_messages=True)
        
        channel = await guild.create_text_channel(name, overwrites=overwrites)
        
        embed = discord.Embed(
            title="✅ Salon créé",
            description=f"Salon #{channel.name} créé avec succès.",
            color=discord.Color.green()
        )
        await interaction.followup.send(embed=embed, ephemeral=True)
        logger.info(f"Admin {interaction.user.id} created channel #{name}")
        
    except Exception as e:
        logger.error(f"Channel creation failed: {e}")
        embed = discord.Embed(
            title="❌ Erreur de création",
            description=str(e),
            color=discord.Color.red()
        )
        await interaction.followup.send(embed=embed, ephemeral=True)


@tree.command(name="admin_role_give", description="[Admin] Donne un rôle à un utilisateur")
@app_commands.describe(user="Utilisateur", role="Rôle à attribuer")
@is_admin()
async def admin_role_give(interaction: discord.Interaction, user: discord.Member, role: discord.Role):
    """Give role to user"""
    await interaction.response.defer(ephemeral=True)
    
    try:
        await user.add_roles(role)
        
        embed = discord.Embed(
            title="✅ Rôle attribué",
            description=f"{user.mention} a reçu le rôle {role.name}.",
            color=discord.Color.green()
        )
        await interaction.followup.send(embed=embed, ephemeral=True)
        logger.info(f"Admin gave role {role.name} to {user.id}")
        
    except Exception as e:
        logger.error(f"Role give failed: {e}")
        embed = discord.Embed(
            title="❌ Erreur d'attribution",
            description=str(e),
            color=discord.Color.red()
        )
        await interaction.followup.send(embed=embed, ephemeral=True)


@tree.command(name="admin_role_remove", description="[Admin] Retire un rôle à un utilisateur")
@app_commands.describe(user="Utilisateur", role="Rôle à retirer")
@is_admin()
async def admin_role_remove(interaction: discord.Interaction, user: discord.Member, role: discord.Role):
    """Remove role from user"""
    await interaction.response.defer(ephemeral=True)
    
    try:
        await user.remove_roles(role)
        
        embed = discord.Embed(
            title="✅ Rôle retiré",
            description=f"{user.mention} a perdu le rôle {role.name}.",
            color=discord.Color.green()
        )
        await interaction.followup.send(embed=embed, ephemeral=True)
        logger.info(f"Admin removed role {role.name} from {user.id}")
        
    except Exception as e:
        logger.error(f"Role remove failed: {e}")
        embed = discord.Embed(
            title="❌ Erreur de retrait",
            description=str(e),
            color=discord.Color.red()
        )
        await interaction.followup.send(embed=embed, ephemeral=True)


@tree.command(name="admin_ban", description="[Admin] Bannit un utilisateur")
@app_commands.describe(user="Utilisateur à bannir", reason="Raison (optionnel)")
@is_admin()
async def admin_ban(interaction: discord.Interaction, user: discord.Member, reason: str = None):
    """Ban user"""
    await interaction.response.defer(ephemeral=True)
    
    try:
        await user.ban(reason=reason or f"Banned by {interaction.user}")
        
        embed = discord.Embed(
            title="✅ Utilisateur banni",
            description=f"{user.mention} a été banni.",
            color=discord.Color.green()
        )
        await interaction.followup.send(embed=embed, ephemeral=True)
        logger.info(f"Admin banned {user.id}")
        
    except Exception as e:
        logger.error(f"Ban failed: {e}")
        embed = discord.Embed(
            title="❌ Erreur de ban",
            description=str(e),
            color=discord.Color.red()
        )
        await interaction.followup.send(embed=embed, ephemeral=True)


@tree.command(name="admin_kick", description="[Admin] Expulse un utilisateur")
@app_commands.describe(user="Utilisateur à expulser", reason="Raison (optionnel)")
@is_admin()
async def admin_kick(interaction: discord.Interaction, user: discord.Member, reason: str = None):
    """Kick user"""
    await interaction.response.defer(ephemeral=True)
    
    try:
        await user.kick(reason=reason or f"Kicked by {interaction.user}")
        
        embed = discord.Embed(
            title="✅ Utilisateur expulsé",
            description=f"{user.mention} a été expulsé.",
            color=discord.Color.green()
        )
        await interaction.followup.send(embed=embed, ephemeral=True)
        logger.info(f"Admin kicked {user.id}")
        
    except Exception as e:
        logger.error(f"Kick failed: {e}")
        embed = discord.Embed(
            title="❌ Erreur d'expulsion",
            description=str(e),
            color=discord.Color.red()
        )
        await interaction.followup.send(embed=embed, ephemeral=True)


@bot.event
async def on_message(message: discord.Message):
    """Track activity for idle timeout"""
    # Ignore bot messages
    if message.author.bot:
        return
    
    # Update activity if user is admin or in a specific channel
    if str(message.author.id) == ADMIN_USER_ID:
        pc_state.update_activity()
    
    await bot.process_commands(message)


if __name__ == "__main__":
    if not DISCORD_TOKEN:
        logger.error("DISCORD_TOKEN not set")
        exit(1)
    
    if not HA_TOKEN:
        logger.error("HA_TOKEN not set")
        exit(1)
    
    bot.run(DISCORD_TOKEN)