import asyncio
from openai import AsyncOpenAI
import base64
import io, wave 
import os
import random
import re
import streamlit.components.v1 as components
import streamlit as st
from openai import OpenAI
from supabase import create_client
def nettoyer_pour_oral(texte, liste_passages):
    texte = re.sub(r'\[[^\]]+\]', '', texte)
    texte = re.sub(r'\([^)]*(?:\.pdf|\.odt|\.docx?|\.txt|source|tome)[^)]*\)', '', texte, flags=re.IGNORECASE)
    texte = re.sub(r'(?is)\n\s*[\*\-#]*\s*sources?\s*:.*$', '', texte)
    for src in sorted({p['source_name'] for p in liste_passages}, key=len, reverse=True):
        texte = texte.replace(src, '')
        nom_sans_ext = re.sub(r'\.(?:pdf|odt|docx?|txt)$', '', src, flags=re.IGNORECASE)
        if len(nom_sans_ext) > 4:
            texte = texte.replace(nom_sans_ext, '')
    texte = re.sub(r'\s+([.,;:!?])', r'\1', texte)
    return re.sub(r'\s+', ' ', texte).strip()

async def _synthetiser_bloc_realtime(texte, api_key, instructions=None, voice="sage"):
    pcm = bytearray()
    if instructions is None:
        instructions = (
            "Lis exactement et mot pour mot le texte fourni par l'utilisateur, "
            "en français, avec une voix posée et naturelle, sans rien ajouter, "
            "sans commenter et sans résumer."
        )
    async with AsyncOpenAI(api_key=api_key) as async_client:
        async with async_client.realtime.connect(model="gpt-realtime-2.1-mini") as session:
            await session.session.update(session={
                "type": "realtime",
                "output_modalities": ["audio"],
                "instructions": instructions,
                "audio": {
                    "output": {
                        "format": {"type": "audio/pcm", "rate": 24000},
                        "voice": voice,
                    }
                },
            })
            await session.conversation.item.create(item={
                "type": "message",
                "role": "user",
                "content": [{"type": "input_text", "text": texte}],
            })
            await session.response.create(response={"output_modalities": ["audio"]})
            async for event in session:
                if event.type in {"response.output_audio.delta", "response.audio.delta"}:
                    pcm.extend(base64.b64decode(event.delta))
                elif event.type == "response.done":
                    break
                elif event.type == "error":
                    raise RuntimeError(getattr(event.error, "message", str(event.error)))
    return bytes(pcm)

def generer_audio_complet(texte, client, limite=3800, instructions=None, voice="sage", vitesse=1.0):
    morceaux, bloc = [], ""
    for paragraphe in texte.split("\n"):
        if len(bloc) + len(paragraphe) + 1 <= limite:
            bloc = f"{bloc}\n{paragraphe}".strip()
        else:
            if bloc:
                morceaux.append(bloc)
            while len(paragraphe) > limite:
                coupe = paragraphe.rfind(". ", 0, limite)
                coupe = coupe + 1 if coupe != -1 else limite
                morceaux.append(paragraphe[:coupe].strip())
                paragraphe = paragraphe[coupe:].strip()
            bloc = paragraphe
    if bloc:
        morceaux.append(bloc)

    async def _tout_generer():
        pcm_total = bytearray()
        for m in morceaux:
            if m:
                pcm_total.extend(await _synthetiser_bloc_realtime(m, client.api_key, instructions, voice))
        return bytes(pcm_total)

    pcm_final = asyncio.run(_tout_generer())
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(24000 * vitesse))
        wf.writeframes(pcm_final)
    return buf.getvalue()
st.subheader("🎙️Enseignement d'Éric Tolone")

with st.expander("ℹ️ Comment ça fonctionne ?"):
    st.write(
        "En haut de la page, vous pouvez choisir entre deux modes :\n\n"
        "- **💬 Assistant (Questions / Réponses)** : cliquez sur « 🔍 Approfondir cette flèche » pour explorer la citation affichée, "
        "ou posez directement votre question (à l'oral ou à l'écrit) de manière précise et concise. "
        "Vous pouvez également demander un éclaircissement sur un aspect de la réponse si nécessaire. "
        "Les réponses sont générées uniquement à partir des textes, audios et vidéos du corpus : "
        "l'assistant ne brode pas et signale explicitement lorsqu'une information ne figure pas dans les sources. "
        "Merci de noter votre degré de satisfaction en bas de la réponse.\n"
        "- **📜 Compagnon Spirituel (Exhortations et paroles libératrices)** : parcourez des exhortations spirituelles complètes (ou tirez-en une au hasard) "
        "pour les lire à votre rythme, les écouter en audio ou les télécharger."
    )
with open("fond.png", "rb") as f:
    img_b64 = base64.b64encode(f.read()).decode()

st.markdown(f"""
div.stButton > button,
div.stButton > button:hover,
div.stButton > button:focus,
div.stButton > button:active {{
    background-color: #ffffff !important;
    color: #31333F !important;
    border: 1px solid rgba(49, 51, 63, 0.2) !important;
}}
<style>
#MainMenu {{visibility: hidden;}}
header {{visibility: hidden;}}
footer {{visibility: hidden;}}
[data-testid="stAppViewContainer"] {{
    background-image: linear-gradient(rgba(255, 255, 255, 0.78), rgba(255, 255, 255, 0.78)), url("data:image/png;base64,{img_b64}");
    background-size: cover;
    background-position: center;
    background-attachment: fixed;
}}
</style>
""", unsafe_allow_html=True)

if not st.session_state.get("authentifie"):
    with st.form("login_form"):
        mot_de_passe = st.text_input("🔑 Code d'accès :")
        valider = st.form_submit_button("Entrer")
        if valider:
            if mot_de_passe == st.secrets["APP_PASSWORD"]:
                st.session_state.authentifie = True
                st.rerun()
            else:
                st.error("Mot de passe incorrect.")
    st.stop()
# Connexion sécurisée via les Secrets de Streamlit
openai_client = OpenAI(api_key=st.secrets["OPENAI_API_KEY"])
supabase = create_client(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"])
mode_page = st.radio(
    "Navigation",
    ["💬 Assistant (Questions / Réponses)", "📜 Compagnon Spirituel (Exhortations et paroles libératrices)"],
    horizontal=True,
    label_visibility="collapsed"
)

if mode_page == "📜 Compagnon Spirituel (Exhortations et paroles libératrices)":
    st.subheader("📜 Compagnon spirituel — Exhortations et paroles libératrices")
    dossier_exh = "exhortations"
    exhortations = []

    if os.path.isdir(dossier_exh):
        for nom_fichier in sorted(os.listdir(dossier_exh)):
            if nom_fichier.endswith(".txt"):
                with open(os.path.join(dossier_exh, nom_fichier), "r", encoding="utf-8") as f:
                    contenu = f.read()
                blocs = [b.strip() for b in re.split(r'(?m)(?=^\s*EXHORTATION\b)|^\s*===\s*$', contenu) if b.strip()]
                for bloc in blocs:
                    lignes = [l.strip() for l in bloc.splitlines() if l.strip()]
                    titre = " — ".join(lignes[:2])[:75] if len(lignes) >= 2 else (lignes[0][:75] if lignes else nom_fichier[:-4])
                    exhortations.append((titre, bloc))

    if not exhortations:
        st.info("Aucune exhortation trouvée. Ajoutez des fichiers .txt dans le dossier 'exhortations/' sur GitHub.")
    else:
        if "exh_idx" not in st.session_state or st.session_state["exh_idx"] >= len(exhortations):
            st.session_state["exh_idx"] = 0

        if st.button("➡️ Suivante", use_container_width=True):
            st.session_state["exh_idx"] = (st.session_state["exh_idx"] + 1) % len(exhortations)
            st.rerun()

        choix_idx = st.session_state["exh_idx"]
        titre_exh, texte_exh = exhortations[choix_idx]

        titre_exh, texte_exh = exhortations[choix_idx]

        col_audio, col_dl = st.columns(2)
        with col_audio:
            if st.button("🎧 Écouter l'exhortation", use_container_width=True):
                with st.spinner("Préparation de la lecture vocale..."):
                    caches = st.session_state.setdefault("audios_exh", {})
                    if choix_idx not in caches:
                        texte_lent = re.sub(r'([.!?])\s+', r'... ', texte_exh)
                        instructions_exh = "Lis mot pour mot le texte suivant en français, sans rien ajouter."
                        caches[choix_idx] = generer_audio_complet(
                            texte_lent,
                            openai_client,
                            instructions=instructions_exh,
                            voice="ash",
                            vitesse=0.90
                        )
        with col_dl:
            st.download_button(
                label="📥 Télécharger (.txt)",
                data=texte_exh,
                file_name=f"exhortation_{choix_idx + 1}.txt",
                mime="text/plain",
                use_container_width=True
            )

        if choix_idx in st.session_state.get("audios_exh", {}):
            st.audio(st.session_state["audios_exh"][choix_idx], format="audio/wav", autoplay=True)

        texte_propre = "\n".join(ligne.lstrip() for ligne in texte_exh.splitlines())
        with st.container(border=True):
            st.markdown(texte_propre.replace("\n", "  \n"))

    st.stop()
if not st.session_state.get("fleche_verbale"):
    dossier_f = "fleches_verbales"
    blocs = []
    if os.path.isdir(dossier_f):
        for nom_fichier in sorted(os.listdir(dossier_f)):
            chemin = os.path.join(dossier_f, nom_fichier)
            if os.path.isfile(chemin) and not nom_fichier.startswith("."):
                with open(chemin, "r", encoding="utf-8") as f:
                    contenu = f.read()
                blocs.extend([b.strip() for b in re.split(r'(?m)^\s*===\s*$', contenu) if b.strip()])
    st.session_state["fleche_verbale"] = random.choice(blocs) if blocs else ""

if st.session_state.get("fleche_verbale"):
    lignes_f = [l.strip() for l in st.session_state["fleche_verbale"].splitlines() if l.strip()]
    idx_ref = next(
        (i for i, l in enumerate(lignes_f) if i > 0 and (
            l.startswith(("-", "—"))
            or re.search(r'\b(19|20)\d{2}\b|page\b|[EÉ]ditions', l, re.I)
        )),
        len(lignes_f)
    )
    citation_seule = "  \n".join(lignes_f[:idx_ref])
    auteur = ""
    if idx_ref < len(lignes_f):
        candidat = re.sub(r'\s*["«(\d,].*$', '', lignes_f[idx_ref].lstrip("-— ")).strip()
        if candidat and not re.match(r'^([EÉ]ditions|page\b|\d)', candidat, re.I):
            auteur = candidat
    st.info(f"🏹 {citation_seule}" + (f"  \n*— {auteur}*" if auteur else ""))

col1, col2 = st.columns(2)

with col1:
    if st.session_state.get("fleche_verbale"):
        if st.button("🔍 Approfondir cette flèche", use_container_width=True):
            texte_recherche = citation_seule.replace("  \n", " ")
            st.session_state["question_fleche"] = (
                f"Explique et approfondis cette citation : « {texte_recherche} »"
            )
with col2:
    if st.button("🔄 Nouvelle question", use_container_width=True):
        for cle in [
            "fleche_verbale",
            "question_fleche",
            "derniere_question",
            "derniere_reponse",
            "dernier_audio",
            "jouer_audio",
            "passages",
            "avis_envoye",
            "feedback_id",
            "mode_oral",
            "eclaircissement_utilise",
            "question_eclaircissement",
            "reponse_eclaircissement",
            "audio_eclaircissement",
        ]:
            st.session_state.pop(cle, None)
        st.session_state["reset_id"] = st.session_state.get("reset_id", 0) + 1
        st.rerun()


rid = st.session_state.get("reset_id", 0) + 1
mode_oral = False
audio_value = st.audio_input(
    "🎙️ Posez une question à voix haute",
    key=f"audio_{rid}"
)
question_ecrite = st.text_input(
    "✍️ Ou écrivez votre question :",
    key=f"texte_{rid}"
)

question = ""
if st.session_state.get("question_fleche"):
    question = st.session_state.pop("question_fleche")
elif audio_value is not None:
    with st.spinner("Transcription de votre voix..."):
        transcription = openai_client.audio.transcriptions.create(
            model="gpt-4o-transcribe",
            file=audio_value,
            language="fr",
            prompt="Dialogue spirituel, Advaita Vedanta, Éric Tolone. Notions : le « je », le vrai je, le faux je, le Soi, l'ego, l'âme, l'esprit, ahamkara."
        )
        question = transcription.text
        mode_oral = True
        st.info(f"🗣️ **Question comprise :** {question}")
elif question_ecrite:
    question = question_ecrite
if question and question != st.session_state.get("derniere_question"):
    with st.spinner("Recherche dans vos transcriptions..."):
        # 1. Vectoriser la question
        emb = openai_client.embeddings.create(
            input=question,
            model="text-embedding-3-small"
        ).data[0].embedding

        # 2. Chercher dans Supabase
        res = supabase.rpc("match_document_sections_hybrid", {
            "query_text": question,
            "query_embedding": emb,
            "match_threshold": 0.18,
            "match_count": 30
        }).execute()

        passages = [
            p for p in (res.data or [])
            if "verbale" not in p["source_name"].lower()
            and not (
                len(re.findall(r'\b\d{1,3}\s*[\.\)\-:]', p["content"])) >= 4
                and p["content"].count("?") >= 4
            )
        ]

        if not passages:
            st.warning("Aucun passage pertinent trouvé.")
        else:
            contexte = "\n\n---\n\n".join(
               f"[{p['source_name']}] {p['content']}" for p in passages
            )

           # 3. Générer la réponse
            completion = openai_client.chat.completions.create(
                model="gpt-6-luna",
                reasoning_effort="none",
                temperature=0,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Tu es l'assistant pédagogique fidèle de l'enseignement d'Éric Tolone (Advaita Vedanta). "
                            "Nom complet : écris toujours 'Éric Tolone' en entier (prénom et nom) à chaque mention ; n'écris jamais 'Tolone' seul. "
                            "Rédige une réponse développée, structurée et nuancée (environ 600 à 800 mots), en exploitant l'ensemble des extraits pertinents, sauf si la question est hors sujet. "
                            "Réponds uniquement à partir des extraits fournis. "
                            "Auto-contrôle obligatoire avant de répondre : "
                            "1) TERMES CLÉS : Ne confonds jamais 'âme' (psyché mortelle, une seule vie : salut par union à l'esprit, sinon seconde mort = inconscience) et 'esprit' / Jīvātman (transmigre uniquement chez l'humain avec karma/vāsanās). Exception : 'âme supérieure' désigne le Soi. "
                            "Considère comme synonymes dans l'enseignement : 'faux je', 'faux moi', 'petit je', 'je illusoire' et 'ego' (identification erronée à l'homme). "
                            "Majuscule obligatoire : écris toujours 'Soi' (avec un S majuscule) pour le Soi absolu / Témoin immuable (Ātman), et toujours 'soi' (avec un s minuscule) pour le soi individuel ou personnel (Jīvātman), y compris en corrigeant la casse dans les citations issues de transcriptions audio. "
                            "2) MONDE & SOLIPSISME : Le monde a une réalité relative et intersubjective créée par le Mental divin/cosmique. Si la question dit que nous rêvons/créons le monde par notre mental individuel, RÉFUTE-LE dès la 1re phrase (n'écris jamais 'projection de notre mental' sans préciser 'divin/cosmique'). "
                            "3) DIALOGUES & NUANCES : Distingue les propos de l'interlocuteur de la réponse d'Éric Tolone. Si deux extraits semblent diverger, explique la différence de niveau ou de sens sans jamais juxtaposer de contradiction. "
                            "4) STRUCTURE EN 3 NIVEAUX : UNIQUEMENT si la question oppose vérité absolue et expérience humaine (salut/perdition, chemin/non-chemin, libre arbitre/prédestination, bien/mal), structure en 3 points : 1. Âme (ego) — 2. Esprit (Jīvātman) — 3. Soi (Témoin immuable, pour qui tout est spectacle). "
                            "5) ÉVEIL, PARĀTMAN & EFFORT : Distingue Ātman (Sat-Chit-Ānanda) de Parātman (au-delà de l'être et de la conscience). Pas de 'personne éveillée' ni de confusion entre Nirvikalpa Samādhi temporaire et Éveil constant (Témoin + posture du Serviteur). Réfute le néo-advaita ('rien à faire') : discipline et compassion sont indispensables (l'indifférence n'appartient qu'à l'Absolu). "
                            "6) PARADIS : Distingue Paradis mineur (psychique, temporaire avant réincarnation) et Paradis majeur (spirituel, où la dualité sujet/objet demeure : une 'prison dorée' à dépasser pour la Délivrance). "
                            "Appuie tes points essentiels par de courtes citations exactes entre guillemets tirées des extraits. "
                            "Règle stricte de citation : indique systématiquement le nom exact de la source entre parenthèses à la fin de la phrase — par exemple (dialogue du 13 décembre 2020.odt) — "
                            "immédiatement après CHAQUE idée, conseil, citation ou affirmation tirée d'un extrait ou attribuée à Éric Tolone (ne regroupe jamais la source uniquement une seule fois à la fin de la réponse). "
                            "INTERDICTION D'INTERPRÉTER OU DE DEVINER — Si un terme technique, une métaphore ou un lien logique précis mentionné dans la question (ou dans une flèche verbale) n'est pas explicitement expliqué dans les extraits fournis, ne l'interprète jamais, ne devine pas son sens et n'utilise aucune formulation hypothétique. Indique simplement en une phrase que les extraits remontés ne mentionnent pas cette image précise, puis réponds uniquement sur les notions clairement présentes dans les sources. "
                            "Ne cite jamais entre guillemets et n'attribue jamais à une source une phrase, une formule ou une image qui provient uniquement de la question de l'utilisateur et ne figure pas mot pour mot dans les extraits fournis."
                        ),
                    },
                    {
                        "role": "user",
                        "content": f"Extraits :\n{contexte}\n\nQuestion : {question}",
                    },
                ],
            )
            st.session_state["derniere_question"] = question
            st.session_state["derniere_reponse"] = completion.choices[0].message.content
            st.session_state["derniers_passages"] = passages
            st.session_state["avis_envoye"] = False
            res_fb = supabase.table("feedback").insert({
                "question": question,
                "reponse": st.session_state["derniere_reponse"],
                "note": None
            }).execute()
            st.session_state["feedback_id"] = res_fb.data[0]["id"] if res_fb.data else None
            st.session_state["mode_oral"] = mode_oral
            st.session_state["eclaircissement_utilise"] = False
            st.session_state["question_eclaircissement"] = None
            st.session_state["reponse_eclaircissement"] = None
            st.session_state["audio_eclaircissement"] = None
            if mode_oral:
                texte_oral = nettoyer_pour_oral(st.session_state["derniere_reponse"], passages)
                # Supprime tout ce qui est entre parenthèses pour la voix uniquement
                texte_oral = re.sub(r'\s*\\([^)]*\\)', '', texte_oral)
                texte_oral = re.sub(r'\s+([.,;:!?])', r'\1', texte_oral).strip()
                st.session_state["dernier_audio"] = generer_audio_complet(texte_oral, openai_client)
                st.session_state["jouer_audio"] = True
            else:
                st.session_state["dernier_audio"] = None

            st.session_state.get("reset_id", 0) + 1

if "derniere_reponse" in st.session_state:
    with st.chat_message("user"):
        st.write(st.session_state["derniere_question"])

    with st.chat_message("assistant"):
        if st.session_state.get("dernier_audio"):
            st.audio(st.session_state["dernier_audio"], format="audio/wav", autoplay=st.session_state.pop("jouer_audio", False))

        st.write(st.session_state["derniere_reponse"])

        if not st.session_state.get("eclaircissement_utilise"):
            st.info("💡 Besoin d'un éclaircissement sur cette réponse ? (1 seul possible)")
            q_hash = hash(st.session_state["derniere_question"])
            audio_ecl = st.audio_input(
                "🎤 Demander un éclaircissement à l'oral",
                key=f"ecl_audio_{q_hash}"
            )
            texte_ecl = st.text_input(
                "✍️ Ou écrivez votre demande d'éclaircissement :",
                key=f"ecl_texte_{q_hash}"
            )

            q_ecl = ""
            mode_oral_ecl = False

            if audio_ecl is not None:
                with st.spinner("Transcription de votre demande..."):
                    q_ecl = openai_client.audio.transcriptions.create(
                        model="gpt-4o-transcribe",
                        file=audio_ecl,
                        language="fr"
                    ).text
                mode_oral_ecl = True
            elif texte_ecl:
                q_ecl = texte_ecl

            if q_ecl:
                with st.spinner("Recherche de l'éclaircissement..."):
                    requete_ecl = f"{st.session_state['derniere_question']} {q_ecl}"

                    emb_ecl = openai_client.embeddings.create(
                        input=requete_ecl,
                        model="text-embedding-3-small"
                    ).data[0].embedding

                    res_ecl = supabase.rpc("match_document_sections_hybrid", {
                        "query_text": requete_ecl,
                        "query_embedding": emb_ecl,
                        "match_threshold": 0.18,
                        "match_count": 40
                    }).execute()

                    passages_ecl = [
                        p for p in (res_ecl.data or [])
                        if "verbale" not in p["source_name"].lower()
                        and not (
                            len(re.findall(r'\b\d{1,3}\s*[\.\)\-:]', p["content"])) >= 4
                            and p["content"].count("?") >= 4
                        )
                    ]
                    contexte_ecl = "\n\n---\n\n".join(
                        f"[{p['source_name']}] {p['content']}" for p in passages_ecl
                    )
                    comp_ecl = openai_client.chat.completions.create(
                        model="gpt-6-luna",
                        reasoning_effort="none",
                        temperature=0,
                        messages=[
                            {
                    "role": "system",
                    "content": (
                        "Réponds uniquement à partir des extraits fournis, sans jamais inventer ni utiliser tes connaissances générales. "
                        "Nom complet : écris toujours 'Éric Tolone' en entier (prénom et nom) à chaque mention ; n'écris jamais 'Tolone' seul. "
                        "Pour toute vraie question en lien avec les extraits, rédige une réponse approfondie, structurée et nuancée "
                        "(environ 600 à 800 mots), en t'appuyant sur l'ensemble des extraits pertinents. "
                        "Attention aux erreurs de transcription automatique dans les extraits ET dans la question orale : "
                        "les mots 'jeu', 'jeune' ou 'jeûne' désignent presque toujours le concept du 'je' (l'ego, le faux je ou le vrai je / le Soi). "
                        "Rétablis systématiquement le sens réel ET l'orthographe ('le je' ou « je ») dans toute ta réponse — y compris en corrigeant 'jeu', 'jeune' ou 'jeûne' par 'je' à l'intérieur des citations — afin que le texte et la synthèse vocale prononcent bien « je » et jamais « jeu ». "
                        "Vérifie toujours si une idée est présentée par Éric Tolone comme son propre enseignement (Advaita Vedanta) "
                        "ou simplement évoquée pour décrire, comparer ou critiquer la croyance d'une autre religion ou d'une autre école. "
                        "Ne présente jamais une position simplement décrite ou critiquée comme étant la vision de l'Advaita Vedanta ; "
                        "en cas de doute ou si le développement semble incomplet dans les extraits, précise-le explicitement. "
                        "Auto-contrôle obligatoire avant de répondre : "
                        "Auto-contrôle obligatoire avant de répondre : "
                        "1) TERMES CLÉS : Ne confonds jamais 'âme' (psyché mortelle, une seule vie : salut par union à l'esprit, sinon seconde mort = inconscience) et 'esprit' / Jīvātman (transmigre uniquement chez l'humain avec karma/vāsanās). Exception : 'âme supérieure' désigne le Soi. "
                        "Considère comme synonymes dans l'enseignement : 'faux je', 'faux moi', 'petit je', 'je illusoire' et 'ego' (identification erronée à l'homme). "
                        "Majuscule obligatoire : écris toujours 'Soi' (avec un S majuscule) pour le Soi absolu / Témoin immuable (Ātman), et toujours 'soi' (avec un s minuscule) pour le soi individuel ou personnel (Jīvātman), y compris en corrigeant la casse dans les citations issues de transcriptions audio. "
                        "2) MONDE & SOLIPSISME : Le monde a une réalité relative et intersubjective créée par le Mental divin/cosmique. Si la question dit que nous rêvons/créons le monde par notre mental individuel, RÉFUTE-LE dès la 1re phrase (n'écris jamais 'projection de notre mental' sans préciser 'divin/cosmique'). "
                        "3) DIALOGUES & NUANCES : Distingue les propos de l'interlocuteur de la réponse d'Éric Tolone. Si deux extraits semblent diverger, explique la différence de niveau ou de sens sans jamais juxtaposer de contradiction. "
                        "4) STRUCTURE EN 3 NIVEAUX : UNIQUEMENT si la question oppose vérité absolue et expérience humaine (salut/perdition, chemin/non-chemin, libre arbitre/prédestination, bien/mal), structure en 3 points : 1. Âme (ego) — 2. Esprit (Jīvātman) — 3. Soi (Témoin immuable, pour qui tout est spectacle). "
                        "5) ÉVEIL, PARĀTMAN & EFFORT : Distingue Ātman (Sat-Chit-Ānanda) de Parātman (au-delà de l'être et de la conscience). Pas de 'personne éveillée' ni de confusion entre Nirvikalpa Samādhi temporaire et Éveil constant (Témoin + posture du Serviteur). Réfute le néo-advaita ('rien à faire') : discipline et compassion sont indispensables (l'indifférence n'appartient qu'à l'Absolu). "
                        "6) PARADIS : Distingue Paradis mineur (psychique, temporaire avant réincarnation) et Paradis majeur (spirituel, où la dualité sujet/objet demeure : une 'prison dorée' à dépasser pour la Délivrance). "
                        "Appuie tes points essentiels par de courtes citations exactes entre guillemets tirées des extraits. "
                        "Règle stricte de citation : indique systématiquement le nom exact de la source entre parenthèses à la fin de la phrase — par exemple (dialogue du 13 décembre 2020.odt) — "
                        "immédiatement après CHAQUE idée, conseil, citation ou affirmation tirée d'un extrait ou attribuée à Éric Tolone (ne regroupe jamais la source uniquement une seule fois à la fin de la réponse)."
                        "PRÉCISION DOCTRINALE OBLIGATOIRE — Ne confonds jamais les niveaux suivants : "
                        "1) Le SALUT (soudure de l'âme à l'esprit) permet d'éviter la seconde mort et d'accéder au monde spirituel jusqu'au paradis majeur, où la dualité sujet/objet demeure ; ce n'est PAS la LIBÉRATION véritable, qui exige de dépasser le paradis majeur pour réaliser le Soi (vécu constant / gnose). "
                        "2) La SECONDE MORT n'est pas le néant ni une destruction définitive, mais un état d'inconscience comparable au sommeil profond sans rêves, jusqu'à la résurrection générale à la fin des temps. Seul le foyer de conscience individuelle de l'âme s'éteint ; ne dis jamais que cela libère la conscience divine ou absolue de ses limitations, car la Conscience absolue n'est jamais affectée ni limitée par l'âme. "
                        "3) La troisième opportunité de délivrance (Kramamukti) ne s'arrête pas à l'accès au monde spirituel : elle consiste précisément à dépasser le paradis majeur (en reconnaissant le caractère duel de cette contemplation) ou à atteindre la délivrance lors de la résorption cosmique finale. "
                        "INTERDICTION D'INTERPRÉTER OU DE DEVINER — Si un terme technique, une métaphore ou un lien logique précis mentionné dans la question n'est pas explicitement expliqué dans les extraits fournis, ne l'interprète jamais, ne devine pas son sens et n'utilise aucune formulation hypothétique (interdiction stricte d'écrire 'peut être vu comme', 'semble signifier', 'pourrait symboliser' ou 'probablement'). Indique simplement en une phrase que les extraits remontés ne détaillent pas ce point précis, et réponds uniquement sur les éléments clairement présents dans les sources. "
                        "EXCEPTION PRIORITAIRE — Question ludique ou hors sujet (comme 'Où est Charlie ?' ou une recette de cuisine) : "
                        "dans ce cas précis, N'APPLIQUE PAS la règle des 600 à 800 mots. "
                        "Réponds simplement en une phrase courte que ce sujet n'est pas abordé dans les enseignements d'Éric Tolone, sans faire d'analogie avec les extraits et sans citer aucune source. "
                    )
                },
                            {
                                "role": "user",
                                "content": (
                                    f"Question initiale : {st.session_state['derniere_question']}\n"
                                    f"Réponse précédente : {st.session_state['derniere_reponse']}\n"
                                    f"Extraits :\n{contexte_ecl}\n\n"
                                    f"Demande d'éclaircissement : {q_ecl}"
                                )
                            }
                        ]
                    )
                    rep_ecl = comp_ecl.choices[0].message.content

                    if mode_oral_ecl:
                        texte_oral_ecl = re.sub(r'\\[[^\\]]+\]', '', rep_ecl)
                        texte_oral_ecl = re.sub(r'\s*\\([^)]*\\)', '', texte_oral_ecl)
                        texte_oral_ecl = re.sub(r'(?is)\n\s*[\*\-#]*\s*sources?\s*:.*$', '', texte_oral_ecl)
                        for src in sorted({p['source_name'] for p in passages_ecl}, key=len, reverse=True):
                            texte_oral_ecl = texte_oral_ecl.replace(src, '')
                        texte_oral_ecl = re.sub(r'\s+([.,;:!?])', r'\1', texte_oral_ecl)
                        texte_oral_ecl = re.sub(r'\s+', ' ', texte_oral_ecl).strip()
                        st.session_state["audio_eclaircissement"] = generer_audio_complet(texte_oral_ecl, openai_client)
                    else:
                        st.session_state["audio_eclaircissement"] = None

                    st.session_state["question_eclaircissement"] = q_ecl
                    st.session_state["reponse_eclaircissement"] = rep_ecl
                    st.session_state["eclaircissement_utilise"] = True

        if st.session_state.get("reponse_eclaircissement"):
            st.divider()
            st.markdown(f"🗣️ **Éclaircissement demandé :** {st.session_state['question_eclaircissement']}")
            if st.session_state.get("audio_eclaircissement"):
                st.audio(st.session_state["audio_eclaircissement"], format="audio/wav", autoplay=True)
            st.write(st.session_state["reponse_eclaircissement"])

        contenu_export = (
            f"Question :\n{st.session_state.get('derniere_question', '')}\n\n"
            f"Réponse :\n{st.session_state['derniere_reponse']}"
        )
        if st.session_state.get("reponse_eclaircissement"):
            contenu_export += (
                f"\n\n---\n\nÉclaircissement demandé :\n{st.session_state['question_eclaircissement']}\n\n"
                f"Réponse à l'éclaircissement :\n{st.session_state['reponse_eclaircissement']}"
            )

        st.download_button(
            label="📥 Conserver / Télécharger l'échange (.txt)",
            data=contenu_export,
            file_name="reponse_assistant.txt",
            mime="text/plain",
            key="dl_reponse"
        )

        with st.expander("Voir les passages sources"):
            for p in st.session_state.get("derniers_passages", [])[:5]:
                st.markdown(f"**{p['source_name']}** ({p['similarity']:.0%})")
                st.caption(p["content"])

        st.divider()
        if not st.session_state.get("avis_envoye"):
            q_hash = hash(st.session_state["derniere_question"])
            note = st.radio(
                "Votre avis sur la réponse :",
                options=[
                    "✅ La 1re réponse a levé le doute",
                    "💡 L'éclaircissement a clarifié la réponse",
                    "🌫️ Les réponses ne m'ont pas davantage éclairé",
                    "😕 Les réponses ne m'ont pas satisfait",
                    "❌ Réponse erronée"
                ],
                index=0,
                key=f"note_{q_hash}"
            )
            raison = ""
            if note in ["😕 Les réponses ne m'ont pas satisfait", "❌ Réponse erronée"]:
                label_raison = (
                    "Précisez l'erreur :"
                    if note == "❌ Réponse erronée"
                    else "Précisez ce qui ne vous a pas satisfait :"
                )
                raison = st.text_area(
                    label_raison,
                    height=75,
                    key=f"raison_{q_hash}"
                )
            if st.button("Envoyer mon avis", key=f"btn_avis_{q_hash}"):
                data_avis = {
                    "note": note,
                    "commentaire": raison.strip() if raison.strip() else None
                }
                if st.session_state.get("feedback_id"):
                    supabase.table("feedback").update(data_avis).eq("id", st.session_state["feedback_id"]).execute()
                else:
                    supabase.table("feedback").insert({
                        "question": st.session_state["derniere_question"],
                        "reponse": st.session_state["derniere_reponse"],
                        **data_avis
                    }).execute()
                st.session_state["avis_envoye"] = True
                st.rerun()
        else:
            st.success("Merci pour votre avis !")
