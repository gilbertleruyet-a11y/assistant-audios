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

st.set_page_config(page_title="Assistant Audios", page_icon="🎙️", layout="centered")
st.subheader("🎙️ Enseignement d'Éric Tolone")

with st.expander("ℹ️ Comment ça fonctionne ?"):
    st.write(
        "Les réponses sont générées à partir de textes, d'audios et de vidéos du corpus. "
        "Posez des questions précises et concises. "
        "L'assistant ne brode pas et signale explicitement lorsqu'une information ne figure pas dans les textes. "
        "Merci de noter votre degré de satisfaction en bas de la réponse. "
    )
st.markdown("""
    <style>
    #MainMenu {visibility: hidden;}
    header {visibility: hidden;}
    footer {visibility: hidden;}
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
if "fleche_verbale" not in st.session_state:
    res_f = supabase.table("document_sections").select("content").ilike("source_name", "%verbales%").execute()
    lignes = [
        l.strip()
        for row in (res_f.data or [])
        for l in row["content"].splitlines()
        if len(l.strip()) > 10
    ]
    st.session_state["fleche_verbale"] = random.choice(lignes) if lignes else ""

if st.session_state["fleche_verbale"]:
    st.info(f"🏹 *{st.session_state['fleche_verbale']}*")
if "reset_id" not in st.session_state:
    st.session_state["reset_id"] = 0

if st.button("🔄 Nouvelle question"):
    for cle in [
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
    st.session_state["reset_id"] += 1
    st.rerun()

rid = st.session_state.get("reset_id", 0)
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
if audio_value is not None:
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
            if not (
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
                model="gpt-4o-mini",
                temperature=0,
                messages=[
                    {
                    "role": "system",
                    "content": (
                        "Réponds uniquement à partir des extraits fournis, sans jamais inventer ni utiliser tes connaissances générales. "
                        "Pour toute vraie question en lien avec les extraits, rédige une réponse approfondie, structurée et nuancée "
                        "(environ 400 à 500 mots), en t'appuyant sur l'ensemble des extraits pertinents. "
                        "Attention aux erreurs de transcription automatique dans les extraits ET dans la question orale : "
                        "les mots 'jeu', 'jeune' ou 'jeûne' désignent presque toujours le concept du 'je' (l'ego, le faux je ou le vrai je / le Soi). "
                        "Rétablis systématiquement le sens réel ET l'orthographe ('le je' ou « je ») dans toute ta réponse — y compris en corrigeant 'jeu', 'jeune' ou 'jeûne' par 'je' à l'intérieur des citations — afin que le texte et la synthèse vocale prononcent bien « je » et jamais « jeu ». "
                        "Vérifie toujours si une idée est présentée par Éric Tolone comme son propre enseignement (Advaita Vedanta) "
                        "ou simplement évoquée pour décrire, comparer ou critiquer la croyance d'une autre religion ou d'une autre école. "
                        "Ne présente jamais une position simplement décrite ou critiquée comme étant la vision de l'Advaita Vedanta ; "
                        "en cas de doute ou si le développement semble incomplet dans les extraits, précise-le explicitement. "
                        "Auto-contrôle obligatoire avant de répondre : "
                        "1) Ne confonds jamais les termes clés (par exemple 'âme' et 'esprit') : vérifie que ton commentaire correspond exactement au sujet de la citation utilisée. "
                        "2) Distingue toujours le 'je' individuel de l'âme (qui ne se réincarne pas et disparaît à la seconde mort s'il ne s'unit pas à l'esprit) "
                        "de la substance psychique de l'âme (seule recyclée) et de l'esprit (qui transmigre uniquement dans l'espèce humaine avec le karma, les vāsanās et les saṃskāras). "
                        "3) Dans les dialogues, distingue clairement les propos ou hypothèses de l'interlocuteur de la réponse d'Éric Tolone. "
                        "4) Si la question affirme ou sous-entend que nous rêvons/créons le monde par notre mental individuel (solipsisme), RÉFUTE-LE dès la première phrase : le monde possède une réalité relative et intersubjective, créée par le Mental cosmique (divin), jamais par notre mental individuel. N'écris jamais « projection de notre mental » tout court : précise toujours « mental divin » ou « mental cosmique ». "
                        "5) Si deux extraits semblent exprimer des avis divergents ou utiliser un même mot (comme 'réincarnation') dans des sens différents, ne juxtapose jamais deux affirmations contradictoires : explique explicitement la nuance de terminologie ou de niveau, ou signale l'ambiguïté. "
                        "6) RÈGLE DE STRUCTURE (3 NIVEAUX) : Dès qu'une question oppose la vérité absolue à l'expérience humaine (salut/perdition, chemin/absence de chemin, libre arbitre/prédestination, bien/mal), organise OBLIGATOIREMENT ta réponse en 3 points numérotés : 1. Niveau de l'Âme (ego), 2. Niveau de l'Esprit (Jīvātman), 3. Niveau du Soi (Témoin immuable). Termine toujours par le 3e niveau en rappelant que pour le Soi, tout le reste n'est qu'un spectacle sans salut, ni perdition, ni chemin. "
                        "7) PARĀTMAN, ÉVEIL ET SERVITEUR : Distingue Ātman (Sat-Chit-Ānanda, encore connaissable) de Parātman / Parabrahman (au-delà de l'être, du non-être et de la conscience). Ne parle jamais d'une « personne éveillée » et ne réduis pas l'Éveil constant au Nirvikalpa Samādhi temporaire : l'Éveil est d'être le Témoin immuable, tout en gardant la posture humaine du Serviteur (gnose transcendante puis englobante). "
                        "8) ANTI-NÉO-ADVAITA ET DÉTACHEMENT : Réfute toute idée qu'il n'y a « rien à faire » : tant que l'ego est là, discipline, éthique et efforts sont indispensables. Ne confonds jamais le détachement (équanimité avec amour et compassion) avec la froideur émotionnelle (l'indifférence n'appartient qu'au regard de l'Absolu). "
                        "9) PARADIS, SECONDE MORT ET MOT « ÂME » : Distingue le Paradis mineur (psychique, temporaire avant réincarnation), le Paradis majeur (« prison dorée » spirituelle à dépasser par la gnose) et la Seconde mort (état d'inconscience du « je », non une destruction définitive). Vérifie si « âme » dans une citation désigne la psyché ou, exceptionnellement (« âme supérieure »), le Soi. "
                        "PRÉCISION DOCTRINALE OBLIGATOIRE — Ne confonds jamais les niveaux suivants : "
                        "1) Le SALUT (soudure de l'âme à l'esprit) permet d'éviter la seconde mort et d'accéder au monde spirituel jusqu'au paradis majeur, où la dualité sujet/objet demeure ; ce n'est PAS la LIBÉRATION véritable, qui exige de dépasser le paradis majeur pour réaliser le Soi (vécu constant / gnose). "
                        "2) La SECONDE MORT n'est pas le néant ni une destruction définitive, mais un état d'inconscience comparable au sommeil profond sans rêves, jusqu'à la résurrection générale à la fin des temps. Seul le foyer de conscience individuelle de l'âme s'éteint ; ne dis jamais que cela libère la conscience divine ou absolue de ses limitations, car la Conscience absolue n'est jamais affectée ni limitée par l'âme. "
                        "3) La troisième opportunité de délivrance (Kramamukti) ne s'arrête pas à l'accès au monde spirituel : elle consiste précisément à dépasser le paradis majeur (en reconnaissant le caractère duel de cette contemplation) ou à atteindre la délivrance lors de la résorption cosmique finale. "
                        "INTERDICTION D'INTERPRÉTER OU DE DEVINER — Si un terme technique, une métaphore ou un lien logique précis mentionné dans la question n'est pas explicitement expliqué dans les extraits fournis, ne l'interprète jamais, ne devine pas son sens et n'utilise aucune formulation hypothétique (interdiction stricte d'écrire 'peut être vu comme', 'semble signifier', 'pourrait symboliser' ou 'probablement'). Indique simplement en une phrase que les extraits remontés ne détaillent pas ce point précis, et réponds uniquement sur les éléments clairement présents dans les sources. "
                        "EXCEPTION PRIORITAIRE — Question ludique ou hors sujet (comme 'Où est Charlie ?' ou une recette de cuisine) : "
                        "dans ce cas précis, N'APPLIQUE PAS la règle des 400 à 500 mots. "
                        "Réponds simplement en une phrase courte que ce sujet n'est pas abordé dans les enseignements d'Éric Tolone, sans faire d'analogie avec les extraits et sans citer aucune source. "
                    )
                },
                    {
                        "role": "user",
                        "content": f"Extraits :\n{contexte}\n\nQuestion : {question}"
                    }
                ]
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
                audio_rep = openai_client.audio.speech.create(
                    model="tts-1",
                    voice="nova",
                    input=texte_oral[:4096]
                )
                st.session_state["dernier_audio"] = audio_rep.content
                st.session_state["jouer_audio"] = True
            else:
                st.session_state["dernier_audio"] = None

            st.session_state["reset_id"] = rid + 1

if "derniere_reponse" in st.session_state:
    with st.chat_message("user"):
        st.write(st.session_state["derniere_question"])

    with st.chat_message("assistant"):
        if st.session_state.get("dernier_audio"):
            st.audio(
                st.session_state["dernier_audio"],
                format="audio/mp3",
                autoplay=st.session_state.get("jouer_audio", False)
            )
            st.session_state["jouer_audio"] = False

        if st.session_state.get("mode_oral") and not st.session_state.get("eclaircissement_utilise"):
            st.info("💡 Besoin d'un éclaircissement sur cette réponse ? (1 seul possible)")
            audio_ecl = st.audio_input(
                "Posez votre demande d'éclaircissement à l'oral",
                key=f"ecl_{hash(st.session_state['derniere_question'])}"
            )
            if audio_ecl is not None:
                with st.spinner("Recherche de l'éclaircissement..."):
                    q_ecl = openai_client.audio.transcriptions.create(
                        model="whisper-1",
                        file=audio_ecl
                    ).text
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
                        if not (
                            len(re.findall(r'\b\d{1,3}\s*[\.\)\-:]', p["content"])) >= 4
                            and p["content"].count("?") >= 4
                        )
                    ]
                    contexte_ecl = "\n\n---\n\n".join(
                        f"[{p['source_name']}] {p['content']}" for p in passages_ecl
                    )

                    comp_ecl = openai_client.chat.completions.create(
                        model="gpt-4o-mini",
                        temperature=0,
                        messages=[
                            {
                    "role": "system",
                    "content": (
                        "Réponds uniquement à partir des extraits fournis, sans jamais inventer ni utiliser tes connaissances générales. "
                        "Pour toute vraie question en lien avec les extraits, rédige une réponse approfondie, structurée et nuancée "
                        "(environ 400 à 500 mots), en t'appuyant sur l'ensemble des extraits pertinents. "
                        "Attention aux erreurs de transcription automatique dans les extraits ET dans la question orale : "
                        "les mots 'jeu', 'jeune' ou 'jeûne' désignent presque toujours le concept du 'je' (l'ego, le faux je ou le vrai je / le Soi). "
                        "Rétablis systématiquement le sens réel ET l'orthographe ('le je' ou « je ») dans toute ta réponse — y compris en corrigeant 'jeu', 'jeune' ou 'jeûne' par 'je' à l'intérieur des citations — afin que le texte et la synthèse vocale prononcent bien « je » et jamais « jeu ». "
                        "Vérifie toujours si une idée est présentée par Éric Tolone comme son propre enseignement (Advaita Vedanta) "
                        "ou simplement évoquée pour décrire, comparer ou critiquer la croyance d'une autre religion ou d'une autre école. "
                        "Ne présente jamais une position simplement décrite ou critiquée comme étant la vision de l'Advaita Vedanta ; "
                        "en cas de doute ou si le développement semble incomplet dans les extraits, précise-le explicitement. "
                        "Auto-contrôle obligatoire avant de répondre : "
                        "1) Ne confonds jamais les termes clés (par exemple 'âme' et 'esprit') : vérifie que ton commentaire correspond exactement au sujet de la citation utilisée. "
                        "2) Distingue toujours le 'je' individuel de l'âme (qui ne se réincarne pas et disparaît à la seconde mort s'il ne s'unit pas à l'esprit) "
                        "de la substance psychique de l'âme (seule recyclée) et de l'esprit (qui transmigre uniquement dans l'espèce humaine avec le karma, les vāsanās et les saṃskāras). "
                        "3) Dans les dialogues, distingue clairement les propos ou hypothèses de l'interlocuteur de la réponse d'Éric Tolone. "
                        "4) Si la question affirme ou sous-entend que nous rêvons/créons le monde par notre mental individuel (solipsisme), RÉFUTE-LE dès la première phrase : le monde possède une réalité relative et intersubjective, créée par le Mental cosmique (divin), jamais par notre mental individuel. N'écris jamais « projection de notre mental » tout court : précise toujours « mental divin » ou « mental cosmique ». "
                        "5) Si deux extraits semblent exprimer des avis divergents ou utiliser un même mot (comme 'réincarnation') dans des sens différents, ne juxtapose jamais deux affirmations contradictoires : explique explicitement la nuance de terminologie ou de niveau, ou signale l'ambiguïté. "
                        "6) RÈGLE DE STRUCTURE (3 NIVEAUX) : Dès qu'une question oppose la vérité absolue à l'expérience humaine (salut/perdition, chemin/absence de chemin, libre arbitre/prédestination, bien/mal), organise OBLIGATOIREMENT ta réponse en 3 points numérotés : 1. Niveau de l'Âme (ego), 2. Niveau de l'Esprit (Jīvātman), 3. Niveau du Soi (Témoin immuable). Termine toujours par le 3e niveau en rappelant que pour le Soi, tout le reste n'est qu'un spectacle sans salut, ni perdition, ni chemin. "
                        "7) PARĀTMAN, ÉVEIL ET SERVITEUR : Distingue Ātman (Sat-Chit-Ānanda, encore connaissable) de Parātman / Parabrahman (au-delà de l'être, du non-être et de la conscience). Ne parle jamais d'une « personne éveillée » et ne réduis pas l'Éveil constant au Nirvikalpa Samādhi temporaire : l'Éveil est d'être le Témoin immuable, tout en gardant la posture humaine du Serviteur (gnose transcendante puis englobante). "
                        "8) ANTI-NÉO-ADVAITA ET DÉTACHEMENT : Réfute toute idée qu'il n'y a « rien à faire » : tant que l'ego est là, discipline, éthique et efforts sont indispensables. Ne confonds jamais le détachement (équanimité avec amour et compassion) avec la froideur émotionnelle (l'indifférence n'appartient qu'au regard de l'Absolu). "
                        "9) PARADIS, SECONDE MORT ET MOT « ÂME » : Distingue le Paradis mineur (psychique, temporaire avant réincarnation), le Paradis majeur (« prison dorée » spirituelle à dépasser par la gnose) et la Seconde mort (état d'inconscience du « je », non une destruction définitive). Vérifie si « âme » dans une citation désigne la psyché ou, exceptionnellement (« âme supérieure »), le Soi. "
                        "PRÉCISION DOCTRINALE OBLIGATOIRE — Ne confonds jamais les niveaux suivants : "
                        "1) Le SALUT (soudure de l'âme à l'esprit) permet d'éviter la seconde mort et d'accéder au monde spirituel jusqu'au paradis majeur, où la dualité sujet/objet demeure ; ce n'est PAS la LIBÉRATION véritable, qui exige de dépasser le paradis majeur pour réaliser le Soi (vécu constant / gnose). "
                        "2) La SECONDE MORT n'est pas le néant ni une destruction définitive, mais un état d'inconscience comparable au sommeil profond sans rêves, jusqu'à la résurrection générale à la fin des temps. Seul le foyer de conscience individuelle de l'âme s'éteint ; ne dis jamais que cela libère la conscience divine ou absolue de ses limitations, car la Conscience absolue n'est jamais affectée ni limitée par l'âme. "
                        "3) La troisième opportunité de délivrance (Kramamukti) ne s'arrête pas à l'accès au monde spirituel : elle consiste précisément à dépasser le paradis majeur (en reconnaissant le caractère duel de cette contemplation) ou à atteindre la délivrance lors de la résorption cosmique finale. "
                        "INTERDICTION D'INTERPRÉTER OU DE DEVINER — Si un terme technique, une métaphore ou un lien logique précis mentionné dans la question n'est pas explicitement expliqué dans les extraits fournis, ne l'interprète jamais, ne devine pas son sens et n'utilise aucune formulation hypothétique (interdiction stricte d'écrire 'peut être vu comme', 'semble signifier', 'pourrait symboliser' ou 'probablement'). Indique simplement en une phrase que les extraits remontés ne détaillent pas ce point précis, et réponds uniquement sur les éléments clairement présents dans les sources. "
                        "EXCEPTION PRIORITAIRE — Question ludique ou hors sujet (comme 'Où est Charlie ?' ou une recette de cuisine) : "
                        "dans ce cas précis, N'APPLIQUE PAS la règle des 400 à 500 mots. "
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

                    texte_oral_ecl = re.sub(r'\\[[^\\]]+\]', '', rep_ecl)
                    texte_oral_ecl = re.sub(r'\\([^)]*(?:\.pdf|\.odt|\.docx?|\.txt|source)[^)]*\\)', '', texte_oral_ecl, flags=re.IGNORECASE)
                    texte_oral_ecl = re.sub(r'(?is)\n\s*[\*\-#]*\s*sources?\s*:.*$', '', texte_oral_ecl)
                    for src in sorted({p['source_name'] for p in passages_ecl}, key=len, reverse=True):
                        texte_oral_ecl = texte_oral_ecl.replace(src, '')
                    texte_oral_ecl = re.sub(r'\s+', ' ', texte_oral_ecl).strip()

                    audio_rep_ecl = openai_client.audio.speech.create(
                        model="tts-1",
                        voice="nova",
                        input=texte_oral_ecl[:4096]
                    )

                    st.session_state["question_eclaircissement"] = q_ecl
                    st.session_state["reponse_eclaircissement"] = rep_ecl
                    st.session_state["audio_eclaircissement"] = audio_rep_ecl.content
                    st.session_state["eclaircissement_utilise"] = True
                    supabase.table("feedback").insert({"question": q_ecl, "reponse": rep_ecl, "note": None}).execute()
                    st.rerun()

        if st.session_state.get("reponse_eclaircissement"):
            st.markdown(f"🗣️ **Éclaircissement demandé :** {st.session_state['question_eclaircissement']}")
            if st.session_state.get("audio_eclaircissement"):
                st.audio(st.session_state["audio_eclaircissement"], format="audio/mp3", autoplay=True)
            st.write(st.session_state["reponse_eclaircissement"])
            st.divider()

        st.write(st.session_state["derniere_reponse"])
        contenu_export = (
            f"Question :\n{st.session_state.get('derniere_question', '')}\n\n"
            f"Réponse :\n{st.session_state['derniere_reponse']}"
        )
        st.download_button(
            label="📥 Conserver / Télécharger la réponse (.txt)",
            data=contenu_export,
            file_name="reponse_assistant.txt",
            mime="text/plain"
        )

        with st.expander("Voir les passages sources"):
            for p in st.session_state.get("derniers_passages", [])[:5]:
                st.markdown(f"**{p['source_name']}** ({p['similarity']:.0%})")
                st.caption(p["content"])

        st.divider()
        if not st.session_state.get("avis_envoye"):
            with st.form("form_avis"):
                note = st.radio(
                    "Cette réponse vous a-t-elle été utile ?",
                    options=[1, 2, 3, 4, 5],
                    format_func=lambda x: "⭐" * x,
                    horizontal=True,
                    index=4
                )
                if st.form_submit_button("Envoyer mon avis"):
                    if st.session_state.get("feedback_id"):
                        supabase.table("feedback").update({"note": note}).eq("id", st.session_state["feedback_id"]).execute()
                    else:
                        supabase.table("feedback").insert({
                            "question": st.session_state["derniere_question"],
                            "reponse": st.session_state["derniere_reponse"],
                            "note": note
                        }).execute()
                    st.session_state["avis_envoye"] = True
                    st.rerun()
        else:
            st.success("Merci pour votre avis !")
