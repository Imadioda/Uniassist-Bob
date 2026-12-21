# Bob · Démo UniAssist

Le [README en anglais](README.md#quick-start) décrit l’installation et les tests. Télécharge aussi le moteur et le catalogue dans l’archive `uniassist-10.zip` de la [version v0.1.0](https://github.com/Imadioda/Uniassist-Bob/releases/tag/v0.1.0). Vérifie son empreinte avec `runtime.sha256` avant de l’extraire.

Depuis ce dossier, avec Python 3.12 ou 3.13 et le dossier voisin `uniassist-10` présent, lance la démo locale.

    python3 lancer.py --local --diagnostic

Ouvre http://127.0.0.1:8765 si nécessaire. Ctrl+C arrête le serveur. Pour indiquer un autre emplacement du moteur, ajoute `--projet /chemin/vers/uniassist-10`.

## Choisir une API et un modèle

Double-clique sur **Lancer Bob.command** ou lance `python3 lancer.py` dans le terminal. Le raccourci Mac choisit un port libre et ouvre la page après validation.

1. Choisis Google Gemini (1), OpenAI (2), Anthropic Claude (3), Mistral AI (4) ou une API HTTPS compatible Chat Completions (5). Le choix 0 lance le catalogue local sans clé.
2. Tape ou colle ta clé sur la ligne vide. La saisie est visible, évite le partage d’écran. Bob retire les espaces et les caractères invisibles aux extrémités puis redemande la clé en cas d’espace au milieu. Si la variable d’environnement du fournisseur existe, Bob l’utilise. Pour une URL personnalisée saisie dans le menu, Bob demande toujours une nouvelle clé.
3. Pour Gemini, appuie sur **Entrée** ou tape **A** quand le menu propose **Auto Flash**. Bob teste les modèles proposés par Google dans l’ordre affiché jusqu’à obtenir une réponse avec une source valide. Pour garder un seul modèle, sélectionne son numéro ou saisis son nom exact. Tape `/mini` pour filtrer, `/` pour effacer le filtre, `+` ou `-` pour changer de page. Les commandes `K`, `R` et `0` permettent de changer de clé, de revenir aux fournisseurs ou de passer en mode local. Le test du modèle peut consommer du quota.

En mode Auto Flash, Bob peut essayer le modèle suivant si le premier est introuvable (404) ou temporairement indisponible (503) après une nouvelle tentative. Il effectue au maximum trois tentatives par génération pendant le chat. Si Google indique une limite atteinte (429), vérifie [les quotas de ton projet](https://ai.google.dev/gemini-api/docs/rate-limits). Vérifie aussi dans AI Studio si ton projet bénéficie de [l’offre gratuite](https://ai.google.dev/gemini-api/docs/pricing).

Pour changer de modèle une fois le serveur ouvert, arrête-le avec Ctrl+C et relance-le. Pour garder le même réglage, copie `config.example.toml` vers `config.toml` et lance `python3 lancer.py --config`. Le [README](README.md#choose-a-model) précise les variables d’environnement et les paramètres. Garde les clés hors des fichiers. Les questions, sélections et extraits pertinents peuvent être envoyés au fournisseur. Ne saisis aucune donnée personnelle.

Si une session connectée tourne déjà sur le port 8766, `python3 lancer.py --port 8767 --relais 8766` peut lui transmettre une question non résolue avec le nom du master sélectionné. Garde les deux serveurs ouverts dans ce mode.

## Architecture et limites

- `lancer.py` sert les fichiers de `web/` et l’API sur la boucle locale. Il conserve jusqu’à six conversations en mémoire et évince la plus ancienne inactive. Le serveur est destiné à une démo sur un ordinateur de confiance.
- `dialogue.py` complète le moteur de `uniassist-10/scripts/chat_catalogue.py`. Les échanges courants, le choix du domaine et les principales démarches passent par des règles locales. Le guide existant traite les masters et doubles masters. `orientation.py` complète cette navigation pour les licences, doubles licences, licences bidisciplinaires et professionnelles, BUT, PASS/LAS et doctorats. Les cours par semestre dépendent des maquettes disponibles. Les réponses aux questions libres dépendent de la qualité des fiches et peuvent rester incomplètes.
- `local_index.py` vérifie les empreintes des données, prépare les noms de formations et réutilise la recherche BM25 du moteur. SQLite reste sur un seul thread. Le cache conserve jusqu’à 1 024 passages. La première recherche peut encore attendre la fin du préchargement. Les fiches sont un instantané local. Vérifie les calendriers et conditions sur les sites officiels.
- Pour les tests, lance `python3 -m unittest -v`. Le test de recherche attend le préchargement avant de mesurer les requêtes HTTP. Les tests simulent les API et isolent les avis dans une base temporaire sans envoi de mail.

## Confidentialité et services étudiants

Dans le chat, coche **Questions en local** pour que les questions suivantes restent traitées sur cet ordinateur, même si une API est configurée. Le choix vaut pour la page ouverte. Vérifie-le après rechargement. Le formulaire de retour est indépendant de cette option. Le filtre de saisie repère certains numéros français, courriels, clés et identifiants. Il ne reconnaît pas toutes les données personnelles.

Les conversations inactives expirent après 30 minutes au prochain accès à l’API de conversation. Le navigateur conserve le texte affiché jusqu’à la réinitialisation ou au rechargement. Sur un poste partagé, démarre une nouvelle conversation avant de partir. Les avis n’expirent pas automatiquement. La base SQLite est créée avec des droits réservés au propriétaire. La limite de 10 tentatives par minute est partagée par la démo.

Le menu **Vie étudiante** utilise les liens de `services.py`. Les horaires, dates et tarifs doivent être vérifiés sur les sites indiqués. La liste du catalogue et ses liens sont vérifiés par la suite de tests à partir des données locales.

## Utilisation

Clique sur Bob pour discuter. Fais glisser sa bulle fermée à la souris ou au doigt. Au clavier, utilise Tab puis les flèches pour déplacer Bob et Entrée pour ouvrir. La position est mémorisée dans ce navigateur.

Le bouton sous la zone de saisie ouvre le formulaire. Les avis et signalements sont enregistrés dans uniassist-demo-bob/retours.sqlite3. Pour les consulter depuis uniassist-10 :

    sqlite3 -header -column ../uniassist-demo-bob/retours.sqlite3 'SELECT * FROM retours ORDER BY id DESC;'

Pour recevoir aussi une notification, définis ces variables dans le terminal avant de démarrer le serveur (SMTP avec TLS implicite). Remplace les valeurs par celles de ta messagerie :

    export BOB_SMTP_HOST="serveur SMTP"
    export BOB_SMTP_PORT=465
    export BOB_MAIL_TO="adresse de réception"
    export BOB_MAIL_FROM="adresse expéditrice autorisée"
    export BOB_SMTP_USER="identifiant SMTP"
    read -rs -p "Mot de passe SMTP : " BOB_SMTP_PASSWORD
    export BOB_SMTP_PASSWORD

La commande read ci-dessus est pour Bash. En Zsh utilise read -rs 'BOB_SMTP_PASSWORD?Mot de passe SMTP : ' puis export BOB_SMTP_PASSWORD.
Le message contient la catégorie et le commentaire. Si le mail échoue, le terminal signale l’échec et le commentaire reste dans la base. Il n’y a pas de réexpédition automatique.
