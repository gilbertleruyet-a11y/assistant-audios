import re
import streamlit.components.v1 as components
import streamlit as st
from openai import OpenAI
from supabase import create_client

st.set_page_config(page_title="Assistant Audios", page_icon="🎙️", layout="centered")
st.title("🎙️ Explorer les transcriptions des audios et des vidéos d'Eric Tolone")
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

if "reset_id" not in st.session_state:
    st.session_state["reset_id"] = 0

if st.button("🔄 Nouvelle question"):
    st.session_state["reset_id"] += 1
    st.rerun()

rid = st.session_state.get("reset_id", 0)
mode_oral = False
audio_value = st.audio_input(
    "🎙️ Poser une question à voix haute",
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
            model="whisper-1",
            file=audio_value,
            language="fr"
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
            "match_threshold": 0.35,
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
                        "content": "Réponds uniquement à partir des extraits fournis. Ignore les extraits qui ne sont que des tables des matières ou des listes de questions sans réponse. Cite les sources utiles."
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
            if mode_oral:
                texte_oral = st.session_state["derniere_reponse"]
                texte_oral = re.sub(r'\\[[^\\]]+\]', '', texte_oral)
                texte_oral = re.sub(r'\\([^)]*(?:\.pdf|\.odt|\.docx?|\.txt|source)[^)]*\\)', '', texte_oral, flags=re.IGNORECASE)
                texte_oral = re.sub(r'(?is)\n\s*[\*\-#]*\s*sources?\s*:.*$', '', texte_oral)
                for src in sorted({p['source_name'] for p in passages}, key=len, reverse=True):
                    texte_oral = texte_oral.replace(src, '')
                texte_oral = re.sub(r'\s+', ' ', texte_oral).strip()
                audio_rep = openai_client.audio.speech.create(
                    model="tts-1",
                    voice="nova",
                    input=texte_oral[:4096]
                )
                st.session_state["dernier_audio"] = audio_rep.content
            else:
                st.session_state["dernier_audio"] = None
if "derniere_reponse" in st.session_state:
    with st.chat_message("user"):
        st.write(st.session_state["derniere_question"])

    with st.chat_message("assistant"):
        if st.session_state.get("dernier_audio"):
            st.audio(st.session_state["dernier_audio"], format="audio/mp3", autoplay=True)
        st.write(st.session_state["derniere_reponse"])

        with st.expander("Voir les passages sources"):
            for p in st.session_state.get("derniers_passages", []):
                st.markdown(f"**{p['source_name']}** ({p['similarity']:.0%})")
                st.caption(p["content"])

        col1, col2 = st.columns(2)
        with col1:
            components.html(
                """
                <button onclick="window.parent.print()" style="
                    padding: 8px 16px;
                    border-radius: 6px;
                    border: 1px solid #d0d7de;
                    background-color: #ffffff;
                    cursor: pointer;
                    font-size: 14px;
                ">🖨️ Imprimer la page</button>
                """,
                height=45,
            )
        with col2:
            st.download_button(
                label="📄 Télécharger la réponse (.txt)",
                data=st.session_state["derniere_reponse"],
                file_name="reponse.txt",
                mime="text/plain"
            )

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
                    supabase.table("feedback").insert({
                        "question": st.session_state["derniere_question"],
                        "reponse": st.session_state["derniere_reponse"],
                        "note": note
                    }).execute()
                    st.session_state["avis_envoye"] = True
                    st.rerun()
        else:
            st.success("Merci pour votre avis !")
