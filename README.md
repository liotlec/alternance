<img src="public/logo.svg" width="120" alt="Logo : un petit rat qui fait un clin d'œil, ses yeux forment l'invite de terminal &gt;_">

# liotlec alternative : trouve ton alternance

Moteur de recherche d'alternances installé au bureau d'un petit rat dev : thème sombre ou clair (selon ton système, ou bouton en haut à droite),
liste d'offres et **panneau de détail** côte à côte sur ordinateur, détail en feuille coulissante sur mobile.
Il **regroupe les offres de 11 sources** en une seule recherche :

- recherche par **mots-clés**, **ville / code postal** (autocomplétion) et **rayon** (de 10 à 500 km, ou **toute la France** avec les offres les plus proches en premier), bouton **« Autour de moi »** ;
- **uniquement les métiers de sortie de 42** : chaque offre, quelle que soit la source, doit avoir un titre de métier 42
  (développement web/logiciel/mobile, DevOps/cloud/réseaux, data & IA, cybersécurité, jeu vidéo & 3D, embarqué & bas niveau).
  Les faux amis (développeur commercial, agent de sécurité, community manager…) sont écartés.
  Règles dans `sources.py` (`PATTERNS_42`, `NOT_42`, `is_42`) ;
- filtres **domaine** (un des métiers 42 ci-dessus) et **type de contrat** (apprentissage / pro / les deux / + stages) ;
- **offres publiées** et **entreprises à contacter** (candidature spontanée) comptées à part, les offres toujours en premier ;
- **téléphone et mail du recruteur** quand ils sont publiés : appel en un clic, bouton copier ;
- **message de candidature prêt à relire**, adapté à chaque offre avec ton profil (voir plus bas) ;
- **espace International** : recherche par pays, en télétravail, avec des mots-clés « stage / alternance » dans la langue locale ;
- **espace Jeu vidéo** : les offres techniques de 23 studios (Ubisoft, Don't Nod, Voodoo, Larian, Epic, Riot…) et de l'AFJV,
  en France (ville + rayon) ou à l'étranger, avec des raccourcis par spécialité (gameplay, moteur, rendu, online, outils, QA…)
  et le nombre d'offres par type : alternance, + stages, tous postes ;
- source indiquée (**« via … »**) dans le détail de chaque offre, puces pour **masquer / afficher une source**, tri **faites pour toi / plus récentes / plus proches** ;
- **score « fait pour toi »** : avec un compte, chaque offre est comparée à ton profil (compétences, métier, ville, contrat), les meilleures d'abord, avec les raisons ;
- **alertes** : tes recherches relancées toutes les heures, avec une **notification Windows** quand une offre apparaît ;
- **doublons supprimés** entre sources, **favoris** (étoile), filtre **« Avec contact »**, URL partageable ;
- **traduction automatique en français** des descriptions étrangères, avec un bouton « Voir l'original » ;
- **suivi de candidatures** : « J'ai postulé » dans le détail d'une offre, puis les étapes (envoyée, relancée, entretien, réponse), tes notes, et un **rappel de relance au bout de 10 jours** avec un message déjà rédigé ;
- badge **« Nouveau »** et filtre « Nouvelles » sur les offres apparues depuis ta dernière visite ;
- **compte** (facultatif) : profil, **CV en PDF**, recherche enregistrée à relancer en un clic, favoris, et messages de candidature complétés avec tes infos ;
- raccourcis clavier : <kbd>/</kbd> pour chercher, <kbd>J</kbd> / <kbd>K</kbd> pour passer d'une offre à l'autre, <kbd>Échap</kbd> pour fermer.

## Lancer

Python 3.8+ suffit, sans `pip install`.

Sous Windows, double-clique sur `lancer.bat` : le site s'ouvre tout seul. Pour l'arrêter, ferme la fenêtre noire.
Après une modification de `server.py`, `sources.py`, `accounts.py`, `score.py`, `alerts.py`, `online.py` ou `.env`, ferme la fenêtre noire puis relance `lancer.bat`.

Ou en ligne de commande, puis ouvre http://localhost:8000 :

```powershell
python server.py
```

La console indique quelles sources sont actives.

## Les comptes

Le bouton en haut à droite permet de créer un compte. L'appli marche aussi sans compte.

- **Où sont les données ?** Sur ton PC seulement, dans `data/liotlec.db`. Le dossier `data/` est exclu de Git : aucun profil ni CV ne part sur GitHub. Ne l'ajoute jamais à la main.
- **Chacun son PC, chacun ses comptes.** Un compte créé sur un PC n'existe pas sur un autre. Pour changer de PC, copie le dossier `data/`.
- **Sécurité :** les mots de passe ne sont gardés que sous forme d'empreinte (scrypt), la session dure 30 jours, et 5 essais ratés bloquent la connexion une minute. Le fichier n'est pas chiffré : une personne qui utilise ta session Windows peut lire ton profil et ton CV.
- **CV :** un PDF de 5 Mo au maximum. Un lien mail ne peut pas joindre un fichier tout seul : télécharge ton CV depuis « Mon message », dans le détail d'une offre, puis joins-le.
- **Suivi et favoris :** sans compte, ils restent dans ton navigateur. À la connexion, ils rejoignent ton compte.
- **Mot de passe oublié :** `python accounts.py mot-de-passe ton@adresse.fr` dans ce dossier.
- **Supprimer un compte** (onglet « Compte ») efface aussi son profil, son CV, ses favoris, ses alertes et son suivi.

## Mettre le site en ligne

Par défaut, le serveur n'écoute que sur ton PC. Un mode en ligne **privé**, sur invitation, permet de l'utiliser à plusieurs et depuis un téléphone : voir [MISE-EN-LIGNE.md](MISE-EN-LIGNE.md).

## Score « fait pour toi »

- **Pour l'avoir :** un compte avec des compétences dans « Profil ». La ville, le rayon, le métier et le contrat viennent de l'onglet « Recherche ».
- **Le calcul :** compétences citées par l'annonce (45 points), métier (20), lieu (20), contrat (20), ramenés sur 100. Un critère que tu n'as pas rempli ne compte pas. Pas d'IA : les raisons sont écrites dans le détail de l'offre.
- **À savoir :** une annonce qui ne cite aucune techno reste dans la moyenne. Les entreprises à contacter n'ont pas de score. Le score ne dit pas si tu seras pris, seulement ce qui vaut le coup d'être lu en premier.
- **Modifier :** les poids sont dans `score.py` (`WEIGHTS`), les technos reconnues dans `public/technos.js`.

## Alertes

- **Créer :** lance une recherche en France ou en jeu vidéo France, puis « M'alerter ». 10 alertes au maximum par compte, à gérer dans l'onglet « Alertes ».
- **Quand :** toutes les heures, seulement si ton PC est allumé et que la fenêtre noire de `lancer.bat` est ouverte. Les offres parues entre-temps sont signalées au lancement suivant.
- **La première fois,** les offres déjà en ligne sont notées comme vues : tu n'es prévenu que des suivantes.
- **Démarrer avec Windows** (case à cocher, décochée par défaut) : ajoute `liotlec alternative.cmd` dans le dossier de démarrage de Windows. Décocher la case le supprime.
- **Rien ne sort de ton PC.** Sur Mac et Linux, pas de notification système : seulement la pastille dans l'appli.

## Message de candidature

- **Où :** bouton « Préparer mon message » (ou « Écrire » quand un mail est publié) dans le détail d'une offre.
- **Contenu :** ton profil, tes compétences citées dans l'annonce en premier, et ta « touche perso ». Le texte change selon l'offre : alternance, stage, autre contrat, candidature spontanée, étranger (anglais). Version courte ou complète.
- **Honnête :** il ne cite que les compétences de ton profil. Celles que l'annonce demande en plus sont seulement signalées.
- **Envoi :** rien ne part tout seul. Le message s'ouvre dans ta messagerie ou dans Gmail, ou se copie. Les brouillons modifiés restent dans ton navigateur.
- **Modifier les textes :** `liotlecCompose` dans `public/mail.js`. Pas d'IA pour l'instant.

## Suivi et nouvelles offres

- **Rappels de relance :** ils s'affichent dans l'appli (pastille rouge en haut, et accueil), pas en notification. Ils comptent 10 jours depuis l'envoi ou la dernière relance : `REMIND` dans `track.js`.
- **« Nouveau »** veut dire : publiée récemment et jamais affichée dans ce navigateur avant cette visite. Une nouvelle visite commence après 2 h sans recherche. Rien n'est nouveau à la toute première visite.

## Traduction des annonces étrangères

- **Automatique** pour l'anglais et l'allemand, dès qu'une annonce est ouverte. Pour le néerlandais, l'espagnol, l'italien, le polonais et le portugais : bouton « Traduire ».
- **Sans clé ni quota.** Le moteur ([Bergamot](https://github.com/browsermt/bergamot-translator), celui de Firefox) tourne dans le navigateur : le texte des annonces n'est envoyé à aucun traducteur en ligne.
- **Première fois :** téléchargement des dictionnaires publics de [Mozilla](https://github.com/mozilla/translations) (environ 26 Mo par langue, licence MPL-2.0), puis ils restent dans le navigateur. Leur empreinte est vérifiée.
- **À savoir :** c'est une traduction automatique, donc parfois maladroite. Le titre reste en langue d'origine. Une ligne dont un nombre, un lien ou un mail serait déformé n'est pas traduite.
- **Adresse :** utiliser `http://localhost:8000` (pas `127.0.0.1`). L'espace de Mozilla n'accepte que les pages locales. En ligne, le serveur garde sa propre copie des dictionnaires.

## Les sources

| Source | Espace | Clé | Ce qu'elle apporte |
|---|---|---|---|
| **France Travail** | France | `FT_CLIENT_ID` + `FT_CLIENT_SECRET` ([francetravail.io](https://francetravail.io)) | Offres d'apprentissage et de contrats pro, souvent avec **téléphone / mail**. Accès sur demande, réservé aux services déjà en ligne |
| **La bonne alternance** | France | `LBA_API_KEY` ([api.apprentissage.beta.gouv.fr](https://api.apprentissage.beta.gouv.fr/compte/profil)) | Offres d'alternance de plusieurs partenaires, plus des **entreprises qui recrutent en candidature spontanée** |
| **Entreprises** | France | aucune | Alternances et stages publiés par 175 employeurs sur leur page carrières : grands groupes (Airbus, Thales, Orange, EDF, Air France, Renault, Sanofi…), recherche (CEA, ASNR, CSTB), numérique et cyber (Sopra Steria, Atos, Criteo, Doctolib, Scaleway, Datadog…) |
| **Adzuna** | France + 13 pays | `ADZUNA_APP_ID` + `ADZUNA_APP_KEY` ([developer.adzuna.com](https://developer.adzuna.com)) | Agrégateur de nombreux sites d'emploi. **Payant** : 25 appels d'essai, puis abonnement |
| **Jooble** | France + pays avec une clé | `JOOBLE_KEY_FR`, `JOOBLE_KEY_DE`… (une clé par pays) | Autre grand agrégateur |
| **Arbeitnow** | Allemagne surtout, Europe + télétravail | aucune | Werkstudent, Praktikum, Ausbildung… |
| **Himalayas** | 14 pays + télétravail | aucune | Stages et postes débutants à distance, pays par pays |
| **Jobicy** | Télétravail | aucune | Une centaine d'offres à distance, surtout visibles avec « Tous postes » |
| **Remotive** | Télétravail | aucune | Offres 100 % à distance (seulement une dizaine dans l'API gratuite) |
| **Studios** | Jeu vidéo | aucune | Offres publiées par 23 studios sur leur page carrières (SmartRecruiters, Greenhouse, Lever, Ashby) |
| **AFJV** | Jeu vidéo | aucune | Site d'emploi du jeu vidéo : studios français et belges, beaucoup de **stages** |

Dans l'espace Jeu vidéo, les sources de l'espace France sont aussi interrogées quand la recherche porte sur la France.

Copie `.env.example` en `.env`, remplis les clés des sources voulues, puis relance le serveur.
L'appli n'affiche **que de vraies offres** : si aucune source configurée ne couvre une recherche (par exemple un pays sans clé Adzuna ni Jooble), elle l'indique et dit quelle clé ajouter. Le bouton « Sources » de l'appli montre l'état de chacune.
Si une source tombe en panne, les autres continuent : elle apparaît alors en rouge « indisponible » au-dessus des résultats.

### Règles d'utilisation à respecter

- **La bonne alternance :** usage gratuit pour les candidats uniquement, et la clé ne doit jamais être partagée.
- **Remotive :** citer Remotive, renvoyer vers l'offre sur Remotive, et ne pas dépasser environ 4 appels par jour. L'appli télécharge la liste une fois toutes les 6 h.
- **Himalayas :** garder le lien vers l'annonce tel quel, citer Himalayas, et ne pas transmettre ses offres à un autre site d'emploi. Sans clé, le nombre d'appels est vite limité : les réponses sont gardées 6 h.
- **Jobicy :** citer Jobicy et renvoyer vers l'annonce sur Jobicy.
- **Jooble :** 100 requêtes par jour et par clé. Les résultats sont mis en cache 15 min.
- **Arbeitnow :** mettre un lien vers le site (présent en pied de page et sur chaque offre).
- **AFJV :** l'appli lit son flux RSS public, au plus une fois par heure, pour ton usage personnel. Ses [conditions d'utilisation](https://afjv.com/a_propos.php) interdisent de réutiliser ses contenus sans autorisation, notamment sur un autre site : la source est donc coupée en ligne, sauf avec leur accord (`LIOTLEC_AFJV=1`).
- **Studios et entreprises :** leurs listes d'offres sont publiques. L'appli les lit au plus une fois par heure (studios) ou toutes les 6 h (entreprises) et renvoie toujours vers l'annonce d'origine.
  Avant d'ajouter un site `wd` ou `sf`, ouvre son `/robots.txt` : si la page des offres y est interdite, ne l'ajoute pas. C'est le cas de Thales, Kering et Criteo, volontairement absents.

### Ajouter un studio ou une entreprise

Dans `sources.py`, ajoute une ligne à la liste `STUDIOS` (nom affiché, outil de recrutement, identifiant, recrute en France ou non) ou à la liste `COMPANIES` (nom affiché, outil, identifiant).
L'outil et l'identifiant se lisent dans l'adresse de la page carrières du studio :

| Adresse de la page carrières | Outil | Identifiant |
|---|---|---|
| `jobs.smartrecruiters.com/Ubisoft2` | `sr` | `Ubisoft2` |
| `boards.greenhouse.io/riotgames` ou `job-boards.greenhouse.io/riotgames` | `gh` | `riotgames` |
| `jobs.lever.co/larian` | `lever` | `larian` |
| `jobs.ashbyhq.com/voodoo` | `ashby` | `voodoo` |
| `almond.teamtailor.com` (parfois caché derrière une adresse comme `careers.almond.eu`) | `tt` | `almond` |
| `ag.wd3.myworkdayjobs.com/Airbus` | `wd` | `ag.wd3/Airbus` |
| `jobs.atos.net/search/` (SuccessFactors) | `sf` | `jobs.atos.net` |
| `www.emploi.cea.fr` (Talentsoft, avec une page « Tous les flux RSS ») | `ts` | `www.emploi.cea.fr?Rss_Contract=579` (site, puis flux séparés par `;`) |

### Grands rayons

Certaines API limitent le rayon de recherche : 200 km pour La bonne alternance, 80 km pour Jooble. France Travail ne documente pas de maximum.
Au-delà de ces limites, l'appli fait une recherche nationale puis garde les offres situées dans ton rayon.
Jooble, qui ne fournit pas de coordonnées, reste plafonné à 80 km autour de la ville.
Avec « Toute la France », chaque source fait une recherche nationale. Seule La bonne alternance trie l'ensemble de ses offres par distance. Pour les autres, le tri par distance ne porte que sur les offres déjà chargées, choisies par l'API dans l'ordre qui est le sien.

### Comment La bonne alternance est interrogée

L'API renvoie au maximum 150 entreprises par recherche. L'appli fait donc plusieurs recherches, par métier (développeur, systèmes et réseaux…) et autour de 24 points en France, puis réunit le tout.
Cette liste se charge en arrière-plan en 1 à 2 minutes au démarrage, puis toutes les 12 h, sans dépasser la limite de 60 requêtes par minute. Pendant ce temps, l'appli marche déjà et indique « chargement en cours ».

### Points non vérifiés

Sans clés, je n'ai pas pu tester les vraies réponses de France Travail, Adzuna et Jooble. Leur traitement a été vérifié avec des réponses simulées, construites d'après leur documentation. Les autres sources ont été testées en vrai.

Pour Jooble, l'adresse à utiliser pour chaque pays (`fr.jooble.org`…) n'est pas documentée. Si tu obtiens une erreur 404, ajoute par exemple `JOOBLE_HOST_FR=jooble.org` dans `.env`.

## Structure

```
server.py                   serveur HTTP + agrégation des sources (en parallèle, dédoublonnage)
sources.py                  une classe par source + référentiels (domaines, pays, mots-clés)
accounts.py                 comptes : inscription, connexion, profil, CV, favoris, suivi (SQLite)
online.py                   mode en ligne : adresse, invitation, limites, en-têtes de sécurité
data/                       données des comptes, créé tout seul, jamais publié
public/index.html           page
public/style.css            structure des pages (clair / sombre, responsive)
public/bureau.css           habillage « bureau du rat » : couleurs du logo, décor, animations
public/bureau.js            réactions du rat et de la lampe
public/app.js               recherche, autocomplétion, filtres, favoris, panneau de détail, rendu
public/track.js             suivi des candidatures et nouvelles offres
public/logo.svg, logo.png    logo (icone.svg : version simplifiée pour l'onglet)
public/mail.js              message de candidature et de relance
public/translate.js         traduction des descriptions étrangères
public/confidentialite.html page « Tes données » du site en ligne
public/vendor/bergamot/     moteur de traduction de Mozilla, copié sans modification
public/account.js           fenêtre « Mon compte »
```

Pour ajouter une source, crée une classe dans `sources.py` qui hérite de `Source` (méthodes `enabled`, `covers`, `search`), puis ajoute-la à la liste `SOURCES`.

## Bon à savoir

- **Jeu vidéo :** les studios publient peu d'alternances, mais des stages toute l'année. L'appli ne garde que les postes techniques (ni graphisme, ni game design) : règles `GAME_TECH` et `GAME_NOT_TECH` dans `sources.py`.
- **Contacts :** seule France Travail fournit souvent téléphone et mail. Pour les autres sources, l'appli récupère ceux écrits dans le texte de l'offre ; sinon le bouton « Voir l'offre / Postuler » mène à l'annonce d'origine.
- **RGPD :** n'ajoute pas de scraping de mails (LinkedIn, etc.). Utilise uniquement les contacts publiés par les entreprises.
- **À l'étranger :** un contrat d'alternance français se signe avec un employeur en France. Il peut inclure une mobilité à l'étranger d'un an au maximum.

## Feuille de route

Déjà fait : les comptes, avec profil, préférences et CV préenregistré, et le suivi des candidatures. Prévu plus tard, pas encore commencé :

1. **App mobile avec notifications** à chaque nouvelle offre. Le mode en ligne en est la base : il surveille déjà les offres quand le PC est éteint, mais n'envoie pas encore de notification.
2. **Lettre de motivation préparée par IA** à partir du CV et de l'annonce, sans inventer d'expérience.
3. **Mail personnalisé** avec le CV et la lettre joints, relu et validé avant chaque envoi. Beaucoup d'offres n'ont pas de mail publié : dans ce cas, l'appli prépare le texte à coller sur le site de l'entreprise.

Autres idées :

- Une carte (Leaflet + OpenStreetMap) à côté des résultats.
- Des alertes mail sur les nouvelles offres et les relances à faire.
- Un déploiement gratuit (Render, Fly.io…) pour l'utiliser depuis ton téléphone. Avant de mettre l'appli en ligne, relis les règles de chaque source ci-dessus, surtout celles de l'AFJV et de La bonne alternance.
