"""Questions transversales prioritaires, indépendantes du diplôme sélectionné."""
import re

UPC = "https://u-paris.fr/"
DSE = "https://dossier-social.etudiant.gouv.fr/"
FAQ = "https://www.etudiant.gouv.fr/fr/faq-dossier-social-etudiant-dse-bourse-sur-criteres-sociaux-et-logement-crous-2238"
TOPICS = ["Bourse et DSE", "Logement", "Restauration", "Horaires des bibliothèques",
          "Handicap et aménagements", "Candidature internationale", "Frais d’inscription"]


def student_service(chat, t):
    def has(pattern):
        return re.search(r"\b(?:" + pattern + r")\b", t)

    def answer(text, *sources, choices=()):
        chat.metrics["route"] = "vie étudiante"
        return chat.say(text, choices, sources)

    if t in {"vie etudiante", "services etudiants", "crous", "aides etudiantes"}:
        return answer("Que cherches-tu pour ta vie étudiante ?", choices=TOPICS)
    if has("logements?|residences? (?:universitaires?|crous)|se loger|chambre (?:etudiante|crous)"):
        budget=re.search(r"\b(\d{2,4}) (?:euros?|eur)\b",t)
        intro=(f"Avec {budget[1]} € par mois, compare le loyer charges comprises et les frais de transport. Je ne peux pas confirmer une offre à ce prix. " if budget else "")
        return answer(intro+"Pour une résidence du Crous, consulte les étapes de la demande de logement et vérifie si tu dois constituer un dossier social étudiant (DSE). L’université recense aussi d’autres solutions. Je n’ai pas accès aux places disponibles en temps réel.",
                      UPC+"trouver-un-logement/", FAQ, choices=["Bourse et DSE", "Vie étudiante"])
    if has("bourses?|dse|dossier social etudiant"):
        if has("erasmus|mobilite|excellence|doctorale|recherche|these"):
            return answer("Le dossier social étudiant concerne la bourse sur critères sociaux. Pour un autre financement, précise le nom du dispositif et ton niveau d’études.", FAQ)
        return answer("Pour une bourse sur critères sociaux du Crous, ouvre le portail du dossier social étudiant (DSE). Vérifie le calendrier de la campagne, remplis ton dossier et ajoute les justificatifs demandés sur le portail. Les ressources, la fratrie et la distance entre le domicile familial et le lieu d’études entrent notamment dans le calcul. Je ne peux pas confirmer ton éligibilité.",
                      DSE, FAQ, choices=["Logement", "Vie étudiante"])
    if has("bu|bibliotheques?") and not has("metiers du livre|licence pro|module|ue"):
        return answer("Choisis ta bibliothèque sur la page des horaires de Paris Cité. Vérifie le jour souhaité et les fermetures exceptionnelles avant de te déplacer. Je n’ai pas les horaires en direct.",
                      UPC+"bibliotheques/consulter-les-horaires/", UPC+"bibliotheques/acceder-aux-bibliotheques/")
    if has("manger|dejeuner|restos? u|restaurants? universitaires?|cafeterias?|se restaurer|repas|restauration universitaire") or t == "restauration":
        if "grands moulins" in t:
            return answer("Sur le campus des Grands Moulins, tu peux regarder le restaurant universitaire de la Halle aux Farines. Vérifie les horaires du jour avant de te déplacer.", UPC+"se-restaurer/")
        return answer("La page « Se restaurer » de Paris Cité t’aide à repérer les restaurants et cafétérias près de ton campus. Vérifie les horaires du point de restauration avant d’y aller.",
                      UPC+"se-restaurer/")
    if has("amenagements? (?:d |des |pour les )?examens?|tiers temps|pole handicap|handicap et amenagements|situation de handicap"):
        return answer("Contacte le pôle handicap étudiant de ta faculté pour demander un aménagement des études ou des examens. La page ci-dessous donne les interlocuteurs. Garde tes documents médicaux pour le service concerné.",
                      UPC+"etudes-et-handicap/vos-interlocuteurs-du-pole-handicap-etudiant/")
    if has("candidature internationale|etudes en france|campus france|demande d admission prealable|etudiant(?:e)? (?:etranger(?:e)?|international(?:e)?)"):
        return answer("Pour une candidature internationale, la procédure dépend notamment du diplôme visé, du pays de résidence et de la nationalité. Consulte la rubrique « Mobilité individuelle » pour identifier la voie qui te concerne. Pour une première année de licence, vérifie aussi si la demande d’admission préalable s’applique.",
                      UPC+"etudiants-en-mobilite-individuelle/", UPC+"demande-dadmission-prealable/")
    if has("tarifs?|couts?|coute(?:nt)?|prix|frais (?:de scolarite|d inscription|universitaires?|de formation)|droits d inscription|exoneration|combien (?:payer|je dois payer)"):
        return answer("Le montant dépend du diplôme, de l’année universitaire et de ta situation. Consulte la grille des droits d’inscription de Paris Cité et la rubrique des exonérations. Je ne peux pas confirmer un montant pour ton dossier.",
                      UPC+"droits-dinscription-tarifs-exonerations/")
    if has("chances?|probabilite|pourcentage") and has("admis|admise|admission|entrer|accepte|acceptee|pris|prise|integrer"):
        return answer("Je ne peux pas estimer tes chances individuelles d’admission à partir d’une moyenne. Je peux t’aider à vérifier les critères publiés pour la formation qui t’intéresse.",
                      UPC+"candidater-a-universite-paris-cite/", choices=["Trouver une formation"])
    if has("quand|dates?|calendrier|delais?|deadline|jusqu a quand|cloture") and has("candidatures?|candidater|postuler|admissions?|inscriptions?|inscrire"):
        if has("inscription administrative|reinscription"):
            return answer("Je n’ai pas de date d’inscription administrative vérifiée pour ton dossier. Vérifie les instructions reçues après ton admission et la FAQ de l’université.", UPC+"faq-inscriptions/")
        platform = next((name for pattern,name in [
            ("m1|master 1","Mon Master"), ("m2|master 2|l2|l3","eCandidat"), ("l1","Parcoursup")
        ] if has(pattern)), None)
        hint = f" Vérifie le calendrier sur {platform} si tu relèves de la procédure générale." if platform else ""
        return answer("Je n’ai pas de date limite vérifiée pour cette campagne."+hint+
                      " La page des candidatures indique la procédure selon le niveau et le profil.",
                      UPC+"candidater-a-universite-paris-cite/")
    return None
