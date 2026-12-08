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
        st.info(f"🗣️ **Question comprise :** {question}")
elif question_ecrite:
    question = question_ecrite
if question:
    with st.chat_message("user"):
        st.write(question)

    with st.chat_message("assistant"):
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
    "match_threshold": 0.25,
    "match_count": 15
}).execute()

            passages = res.data
            passages = [p for p in res.data if p["similarity"] >= 0.25]
            if not passages:
                st.warning("Aucun passage correspondant n'a été trouvé.")
            else:
                contexte = "\n\n".join(
                    [f"[Source : {p['source_name']}]\n{p['content']}" for p in passages]
                )

                # 3. Générer la réponse
                completion = openai_client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {
                            "role": "system",
                            "content": "Réponds uniquement à partir des extraits fournis. Cite les sources si utile."
                        },
                        {
                            "role": "user",
                            "content": f"Extraits :\n{contexte}\n\nQuestion : {question}"
                        }
                    ]
                )

                reponse = completion.choices.message.content
             st.write(reponse)

                with st.expander("Voir les passages sources"):
                    reponse = completion.choices.message.content
                st.write(reponse)

                with st.expander("Voir les passages sources"):
                    for p in passages:
                        st.markdown(f"**{p['source_name']}** ({p['similarity']:.0%})")
                        st.caption(p["content"])

                # <-- COLLEZ LE BLOC CI-DESSOUS ICI (aligné exactement sous "with st.expander")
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
                        data=reponse,
                        file_name="reponse.txt",
                        mime="text/plain"
                    )
                    for p in passages:
                        st.markdown(f"**{p['source_name']}** ({p['similarity']:.0%})")
                        st.caption(p["content"])
