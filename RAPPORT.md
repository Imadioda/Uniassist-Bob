# UniAssist · Bilan de la démo Bob

La démo couvre 201 fiches de Paris Cité, du post-bac au doctorat. Les changements restent dans `uniassist-demo-bob`. Le moteur et les données de `uniassist-10` restent inchangés.

## Corrections prioritaires

| Problème observé | Comportement corrigé |
| --- | --- |
| Les frais renvoyaient les crédits ECTS et les horaires de BU renvoyaient l’adresse du campus. | Bob traite ces questions avant de consulter la fiche du diplôme. Il renvoie vers les [tarifs](https://u-paris.fr/droits-dinscription-tarifs-exonerations/) et les [horaires des BU](https://u-paris.fr/bibliotheques/consulter-les-horaires/). |
| « Et en L2 ? » effaçait la sélection. | Bob conserve le parcours. Il signale les semestres absents et propose de développer les listes abrégées. |
| Des demandes de bourse et de logement restaient sans réponse utile. | Le menu Vie étudiante oriente vers le [DSE](https://dossier-social.etudiant.gouv.fr/), le [logement](https://u-paris.fr/trouver-un-logement/), la [restauration](https://u-paris.fr/se-restaurer/), le [pôle handicap](https://u-paris.fr/etudes-et-handicap/vos-interlocuteurs-du-pole-handicap-etudiant/) et la [mobilité internationale](https://u-paris.fr/etudiants-en-mobilite-individuelle/). |
| La démo pouvait transmettre un identifiant à un service externe. | Une option permet de traiter les questions localement. Un filtre bloque plusieurs formats courants de coordonnées et d’identifiants. Il ne garantit pas l’anonymat. |
| Des sessions restaient ouvertes sans limite de temps. | Expiration après 30 minutes d’inactivité, vérifiée à la prochaine requête de conversation. Le serveur borne les connexions simultanées et limite le rythme des avis. |
| Un relais indisponible pouvait empêcher le lancement. | Repli sur le catalogue local. Les réponses sans source du relais sont écartées. |

## Vérifications et limites

- La suite vérifie le dialogue, les démarches, l’isolation des sessions, les requêtes invalides, les avis en base temporaire, la confidentialité et les pannes simulées. Un contrôle par intitulé vérifie que chaque lien renvoyé correspond à celui du catalogue local. Il ne mesure pas la disponibilité en ligne des 201 pages.
- Parcours vérifiés sous Chrome en 375 et 1 440 pixels. Le choix du traitement local, le rejet d’une adresse électronique fictive et la conservation du brouillon ont aussi été testés.
- Les données sont un instantané. Certaines maquettes sont incomplètes, notamment en L2 droit. La première recherche peut encore attendre le chargement du moteur. La qualité des formulations de Gemini sur des questions libres reste à évaluer avec des étudiants.
- Avant déploiement public, prévoir un hébergement adapté, une politique de conservation et de suppression des avis, une actualisation contrôlée des données, une revue de confidentialité et des essais de charge. Le serveur actuel est réservé à la démonstration locale.
