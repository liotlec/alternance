# Mettre liotlec alternative en ligne

Le site en ligne est **privé** : il faut un compte pour chercher, et un code d'invitation pour créer un compte. Rien ne change pour la version sur PC (`lancer.bat`).

## Quel hébergeur ?

Il faut un hébergeur qui garde les fichiers (la base des comptes est un fichier) et qui laisse le programme tourner. Vérifié sur leurs sites en décembre 2026 :

| Hébergeur | Convient ? | Pourquoi |
|---|---|---|
| **alwaysdata**, offre gratuite | Oui, sur le papier | Français, 0 € à vie, 1 Go de disque, 256 Mo de mémoire (l'appli en a utilisé 124 au plus). **Une carte bancaire est demandée** à l'inscription pour limiter les abus, sans être débitée |
| **Azure for Students** | Oui, plus technique | Sans carte : 100 $ de crédit et une petite machine, 12 mois renouvelables. Il faut administrer un serveur Linux et y installer un relais HTTPS (Caddy, par exemple) |
| Render, offre gratuite | Non | Les fichiers sont effacés à chaque redémarrage : comptes et CV perdus |
| PythonAnywhere, offre gratuite | Non | N'accède qu'à une liste fermée de sites : la plupart des sources seraient bloquées |

## Avec alwaysdata

> Ces étapes viennent de la documentation d'alwaysdata. Elles n'ont pas encore été essayées en vrai, et le nom exact d'un bouton peut changer.

1. **Compte.** Crée-le sur [alwaysdata.com](https://www.alwaysdata.com/fr/) avec l'offre gratuite. Le nom choisi donne l'adresse : `https://NOM.alwaysdata.net`.
2. **Connexion au serveur.** Dans « Accès distant > SSH », active un utilisateur avec un mot de passe, puis depuis PowerShell :

   ```powershell
   ssh NOM@ssh-NOM.alwaysdata.net
   ```

3. **Le code.** Une fois connecté :

   ```sh
   git clone https://github.com/liotlec/alternance.git
   cd alternance
   cp .env.example .env
   python online.py https://NOM.alwaysdata.net
   ```

   La dernière commande affiche deux lignes, `LIOTLEC_ONLINE` et `LIOTLEC_INVITE`.
4. **Les clés.** Ouvre `.env` avec `nano .env`, colle ces deux lignes à la fin, et remplis `LBA_API_KEY`. Puis protège le fichier : `chmod 600 .env`. Ce fichier ne quitte jamais le serveur.
5. **Le site.** Dans « Web > Sites », modifie le site existant :
   - type : **Programme utilisateur** ;
   - commande : `python server.py` ;
   - répertoire de travail : `/home/NOM/alternance` ;
   - avancé, temps d'inactivité : **0**, sinon le site s'arrête au bout de 30 minutes sans visite, et les alertes avec ;
   - SSL : coche **Forcer le HTTPS**.
6. **Les comptes.** Ouvre l'adresse, crée ton compte avec le code d'invitation, puis donne le code à ton ami.

L'hébergeur donne au programme l'adresse et le port à écouter (`IP` et `PORT`). En cas d'erreur, regarde d'abord les journaux dans « Web > Sites ».

**Mettre à jour :** `cd alternance && git pull`, puis redémarre le site dans « Web > Sites ».

**Mot de passe oublié :** `python accounts.py mot-de-passe adresse@exemple.fr`, dans le dossier `alternance`.

**Changer le code d'invitation :** modifie `LIOTLEC_INVITE` dans `.env`, puis redémarre le site. Les comptes existants restent.

**Reprendre les comptes de ton PC :** copie `data/liotlec.db` dans le dossier `data` du serveur, site arrêté, avant de créer un compte en ligne. Ce fichier contient ton CV : ne l'envoie que par `scp` ou SFTP.

## Ce que fait le mode en ligne

- Refuse de démarrer sans adresse en `https` ou sans code d'invitation d'au moins 16 caractères.
- Réserve les recherches et les dictionnaires de traduction aux comptes connectés.
- Limite les essais par adresse (20 connexions en 10 minutes, 10 inscriptions par heure) et les recherches (40 par minute et par compte).
- Demande aux moteurs de recherche de ne pas afficher le site.
- N'écrit pas les recherches dans le journal du serveur.
- Coupe l'**AFJV** : ses conditions interdisent la reprise sur un autre site. Avec leur accord écrit, ajoute `LIOTLEC_AFJV=1`.
- Pas de notification Windows : les nouvelles offres s'affichent sur la cloche.

## Avant de l'ouvrir à tout le monde

Ce mode est fait pour toi et quelques personnes que tu connais. Pour un site public, il manque encore la vérification des adresses mail, un mot de passe oublié automatique, des mentions légales complètes, et une relecture des conditions de chaque source.
