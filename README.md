# Rig Control - Add-on HAOS

Bot Discord pour contrôler le rig IA (wake/sleep) et gérer le serveur Discord.

## Fonctionnalités

### Contrôle du PC
- `/wake` - Réveille le PC via Wake-on-LAN
- `/sleep [oui]` - Éteint le PC (confirmation requise)
- `/status` - Vérifie l'état du PC
- `/cancel_sleep` - Annule l'extinction automatique

### Administration Discord (admin uniquement)
- `/admin_purge <count>` - Supprime N messages
- `/admin_create_channel <name> [category]` - Crée un salon
- `/admin_role_give <user> <role>` - Donne un rôle
- `/admin_role_remove <user> <role>` - Retire un rôle
- `/admin_ban <user> [reason]` - Bannit un utilisateur
- `/admin_kick <user> [reason]` - Expulse un utilisateur

### Timeout d'inactivité
- Notification avant extinction (configurable)
- Attente de confirmation utilisateur (`/cancel_sleep`)
- Pas d'extinction automatique sans validation

## Installation

### 1. Prérequis

- Home Assistant OS (HAOS)
- Intégration Wake-on-LAN configurée
- Shell command `shutdown_pc` configuré dans HA (voir ci-dessous)
- Bot Discord créé (2 tokens: un pour ce bot, un pour Hermes gateway)

### 2. Configurer le shutdown dans HA

**Option A: SSH (recommandé)**

1. Activer OpenSSH Server sur le PC Windows:
```powershell
Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0
Start-Service sshd
Set-Service sshd -StartupType Automatic
```

2. Créer une clé SSH depuis le Pi vers le PC:
```bash
ssh-keygen -t ed25519
ssh-copy-id user@192.168.x.x
```

3. Ajouter dans `configuration.yaml` de HA:
```yaml
shell_command:
  shutdown_pc: "ssh -o StrictHostKeyChecking=no user@192.168.x.x 'shutdown /s /t 0'"
```

**Option B: HTTP endpoint**

Créer un petit serveur sur le PC qui écoute les requêtes de shutdown (voir README complet).

### 3. Créer le bot Discord

1. Aller sur https://discord.com/developers/applications
2. "New Application" → nom: "Rig Control"
3. Onglet "Bot" → "Reset Token" → copier le token
4. Inviter le bot avec les permissions:
   - Manage Channels
   - Manage Roles
   - Kick/Ban Members
   - Purge Messages
   - Send Messages / Embed Links

URL d'invitation (remplacer CLIENT_ID):
```
https://discord.com/api/oauth2/authorize?client_id=CLIENT_ID&permissions=8&scope=bot%20applications.commands
```

### 4. Installer l'add-on

**Via repository GitHub:**

1. Créer un repo GitHub et pousser ce code
2. Dans HA: Paramètres → Apps → Repositories → Add
3. URL: `https://github.com/VOTRE_USERNAME/rig-control-haos`
4. Installer "Rig Control"

**Installation manuelle:**

1. Copier le dossier dans `/usr/share/hassio/addons/local/rig-control/`
2. Redémarrer HA

### 5. Configurer l'add-on

Dans les paramètres de l'add-on:

```yaml
discord_token: "VOTRE_TOKEN_DISCORD"
ha_url: "http://homeassistant:8123"
ha_token: "VOTRE_TOKEN_HA_LONG_LIVED"
pc_mac: "00:11:22:33:44:55"  # MAC du PC
admin_user_id: "VOT***@RI"  # Ton ID Discord utilisateur
idle_timeout_minutes: 30
notify_before_sleep_minutes: 5
```

### 6. Configurer le status du PC (optionnel)

Pour `/status`, créer un device tracker ou capteur ping dans HA:

```yaml
device_tracker:
  - platform: ping
    hosts:
      pc_rig: 192.168.x.x
    scanners:
      - ping
```

Ou utiliser une automation qui met à jour un `input_boolean`.

## Utilisation

Une fois l'add-on démarré:

1. **Réveiller le PC:** `/wake`
2. **Vérifier le status:** `/status`
3. **Éteindre le PC:** `/sleep oui`
4. **Annuler l'extinction auto:** `/cancel_sleep`

Les commandes admin nécessitent que ton ID Discord soit dans `admin_user_id`.

## Architecture

```
Pi (HAOS)
└── Rig Control Add-on
    ├── Bot Discord (discord.py)
    ├── Home Assistant API client
    └── Idle timeout manager

PC Windows (quand allumé)
└── Hermes Gateway (token Discord séparé)
    └── Modèles Strata locaux
```

## Sécurité

⚠️ **Ne jamais commiter les tokens dans le repo!**

Utiliser les options de l'add-on (stockées par le Supervisor, pas dans le git).

## Licence

MIT