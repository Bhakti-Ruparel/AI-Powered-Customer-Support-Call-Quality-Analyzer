"""
streamlit_app.py
Multi-page Streamlit dashboard for call center analytics.

Run with:
    streamlit run dashboard/streamlit_app.py
"""

import os
import sys
import re
import warnings
warnings.filterwarnings("ignore")

import pandas as pd
import numpy as np
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))

# ── Config ────────────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Call Center Analytics",
    page_icon="📞",
    layout="wide",
)

RAW_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "raw",
                        "call_center_labelled_2500.csv")


# ── Data loader ───────────────────────────────────────────────────────────────
@st.cache_data(ttl=60)
def load_data() -> pd.DataFrame:
    """Load from PostgreSQL; fall back to CSV if DB is unavailable."""
    try:
        sys.path.append(os.path.join(os.path.dirname(__file__), ".."))
        from src.database.db_queries import load_calls_df
        df = load_calls_df()
    except Exception as e:
        st.warning(f"DB unavailable ({e}), loading from CSV fallback.")
        df = pd.read_csv(RAW_PATH, low_memory=False)
        num_cols = ["totalDurationSeconds", "agentSeconds", "holdSeconds",
                    "ACWSeconds", "inQueueSeconds", "quality_score", "holdCount"]
        for c in num_cols:
            if c in df.columns:
                df[c] = pd.to_numeric(df[c], errors="coerce")
        if "contactStart" in df.columns:
            df["contactStart"] = pd.to_datetime(df["contactStart"], utc=True, errors="coerce")

    if "contactStart" in df.columns:
        df["hour"] = df["contactStart"].dt.hour
        df["dow"]  = df["contactStart"].dt.day_name()
        df["date"] = df["contactStart"].dt.date
    if "agent_word_count" not in df.columns:
        df["agent_word_count"] = 0
    df["dur_min"] = df["totalDurationSeconds"] / 60
    return df


df = load_data()

# ── Sidebar ───────────────────────────────────────────────────────────────────
st.sidebar.title("📞 Call Center Analytics")
page = st.sidebar.radio("Navigate", [
    "Overview",
    "Quality Analysis",
    "Operations",
    "Agent Performance",
    "Skill Queue Breakdown",
    "Predict Quality",
])

label_colors = {"GOOD": "#5cb85c", "PARTIAL": "#f0ad4e", "BAD": "#d9534f"}

# ── Sidebar filters ───────────────────────────────────────────────────────────
st.sidebar.markdown("---")
st.sidebar.subheader("Filters")
selected_labels = st.sidebar.multiselect(
    "Quality Label", options=["GOOD", "PARTIAL", "BAD"],
    default=["GOOD", "PARTIAL", "BAD"]
)
if "skillName" in df.columns:
    skills = ["All"] + sorted(df["skillName"].dropna().unique().tolist())
    selected_skill = st.sidebar.selectbox("Skill Queue", skills)
else:
    selected_skill = "All"

# Apply filters
filtered = df[df["quality_label"].isin(selected_labels)] if "quality_label" in df.columns else df
if selected_skill != "All" and "skillName" in df.columns:
    filtered = filtered[filtered["skillName"] == selected_skill]


# ══════════════════════════════════════════════════════════════════════════════
# PAGE: Overview
# ══════════════════════════════════════════════════════════════════════════════
if page == "Overview":
    st.title("📊 Call Center Overview")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Calls",       f"{len(filtered):,}")
    c2.metric("Avg Duration",      f"{filtered['dur_min'].mean():.1f} min")
    c3.metric("Avg Quality Score", f"{filtered['quality_score'].mean():.1f}")
    c4.metric("Calls with Hold",   f"{(filtered['holdSeconds']>0).sum():,}")

    col1, col2 = st.columns(2)

    with col1:
        label_counts = filtered["quality_label"].value_counts().reset_index()
        label_counts.columns = ["label", "count"]
        fig = px.pie(label_counts, names="label", values="count",
                     color="label", color_discrete_map=label_colors,
                     title="Quality Label Distribution")
        st.plotly_chart(fig, use_container_width=True)

    with col2:
        fig = px.histogram(filtered, x="quality_score", nbins=30,
                           title="Quality Score Distribution",
                           color_discrete_sequence=["steelblue"])
        fig.add_vline(x=filtered["quality_score"].mean(), line_dash="dash",
                      line_color="red", annotation_text="Mean")
        st.plotly_chart(fig, use_container_width=True)

    if "date" in filtered.columns:
        daily = filtered.groupby("date").size().reset_index(name="calls")
        fig = px.line(daily, x="date", y="calls", title="Daily Call Volume",
                      markers=True)
        st.plotly_chart(fig, use_container_width=True)


# ══════════════════════════════════════════════════════════════════════════════
# PAGE: Quality Analysis
# ══════════════════════════════════════════════════════════════════════════════
elif page == "Quality Analysis":
    st.title("🎯 Quality Analysis")

    crit_cols = {
        "C1 Greeting":         "c1_greeting_pass",
        "C2 Authentication":   "c2_authentication_pass",
        "C3 Offer Assistance": "c3_offer_assistance_pass",
    }
    pass_rates = {}
    for label, col in crit_cols.items():
        if col in filtered.columns:
            pass_rates[label] = filtered[col].map(
                lambda x: str(x).lower() == "true"
            ).mean() * 100

    if pass_rates:
        fig = go.Figure(go.Bar(
            x=list(pass_rates.keys()),
            y=list(pass_rates.values()),
            marker_color=["#5cb85c", "#f0ad4e", "#d9534f"],
            text=[f"{v:.1f}%" for v in pass_rates.values()],
            textposition="outside",
        ))
        fig.update_layout(title="Quality Criteria Pass Rates", yaxis_range=[0, 115])
        st.plotly_chart(fig, use_container_width=True)

    col1, col2 = st.columns(2)
    with col1:
        if "agent_word_count" in filtered.columns:
            fig = px.box(filtered, x="quality_label", y="agent_word_count",
                         color="quality_label", color_discrete_map=label_colors,
                         title="Agent Word Count by Quality Label",
                         category_orders={"quality_label": ["GOOD", "PARTIAL", "BAD"]})
            st.plotly_chart(fig, use_container_width=True)
    with col2:
        if "skillName" in filtered.columns:
            skill_q = filtered.groupby("skillName")["quality_score"].mean().reset_index()
            skill_q.columns = ["skill", "avg_score"]
            skill_q["skill"] = skill_q["skill"].apply(lambda x: x.split(".")[0])
            skill_q = skill_q.sort_values("avg_score")
            fig = px.bar(skill_q, x="avg_score", y="skill", orientation="h",
                         title="Avg Quality Score by Skill Queue",
                         color="avg_score", color_continuous_scale="RdYlGn")
            st.plotly_chart(fig, use_container_width=True)


# ══════════════════════════════════════════════════════════════════════════════
# PAGE: Operations
# ══════════════════════════════════════════════════════════════════════════════
elif page == "Operations":
    st.title("⚙️ Operations")

    col1, col2 = st.columns(2)
    with col1:
        if "hour" in filtered.columns:
            hourly = filtered.groupby("hour").size().reset_index(name="calls")
            fig = px.bar(hourly, x="hour", y="calls",
                         title="Call Volume by Hour of Day",
                         color_discrete_sequence=["steelblue"])
            st.plotly_chart(fig, use_container_width=True)
    with col2:
        if "dow" in filtered.columns:
            dow_order = ["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"]
            dow_counts = filtered["dow"].value_counts().reindex(dow_order).reset_index()
            dow_counts.columns = ["day", "calls"]
            fig = px.bar(dow_counts, x="day", y="calls",
                         title="Call Volume by Day of Week",
                         color_discrete_sequence=["#5bc0de"])
            st.plotly_chart(fig, use_container_width=True)

    col3, col4 = st.columns(2)
    with col3:
        fig = px.histogram(filtered, x="dur_min", nbins=30,
                           title="Handle Time Distribution (minutes)",
                           color_discrete_sequence=["#f0ad4e"])
        fig.add_vline(x=filtered["dur_min"].mean(), line_dash="dash",
                      line_color="red", annotation_text=f"Mean={filtered['dur_min'].mean():.1f}m")
        st.plotly_chart(fig, use_container_width=True)
    with col4:
        hold_df = filtered[filtered["holdSeconds"] > 0]
        fig = px.histogram(hold_df, x="holdSeconds", nbins=25,
                           title=f"Hold Duration (n={len(hold_df)} calls with hold)",
                           color_discrete_sequence=["#d9534f"])
        st.plotly_chart(fig, use_container_width=True)


# ══════════════════════════════════════════════════════════════════════════════
# PAGE: Agent Performance
# ══════════════════════════════════════════════════════════════════════════════
elif page == "Agent Performance":
    st.title("🎧 Agent Performance")

    col1, col2 = st.columns(2)
    with col1:
        fig = px.histogram(filtered, x="agent_word_count", nbins=30,
                           title="Agent Word Count Distribution",
                           color_discrete_sequence=["steelblue"])
        for label, color in label_colors.items():
            mean_val = filtered[filtered["quality_label"] == label]["agent_word_count"].mean()
            if not np.isnan(mean_val):
                fig.add_vline(x=mean_val, line_dash="dash", line_color=color,
                              annotation_text=label)
        st.plotly_chart(fig, use_container_width=True)

    with col2:
        if "ACWSeconds" in filtered.columns:
            fig = px.histogram(filtered, x="ACWSeconds", nbins=25,
                               title="After Call Work (ACW) Duration",
                               color_discrete_sequence=["#9b59b6"])
            fig.add_vline(x=filtered["ACWSeconds"].mean(), line_dash="dash",
                          line_color="red",
                          annotation_text=f"Mean={filtered['ACWSeconds'].mean():.1f}s")
            st.plotly_chart(fig, use_container_width=True)

    if "skillName" in filtered.columns:
        skill_vol = filtered["skillName"].value_counts().reset_index()
        skill_vol.columns = ["skill", "calls"]
        skill_vol["skill"] = skill_vol["skill"].apply(lambda x: x.split(".")[0])
        fig = px.bar(skill_vol, x="skill", y="calls",
                     title="Call Volume by Skill Queue (Workload)",
                     color_discrete_sequence=["steelblue"])
        fig.update_xaxes(tickangle=30)
        st.plotly_chart(fig, use_container_width=True)


# ══════════════════════════════════════════════════════════════════════════════
# PAGE: Skill Queue Breakdown
# ══════════════════════════════════════════════════════════════════════════════
elif page == "Skill Queue Breakdown":
    st.title("📋 Skill Queue Breakdown")

    if "skillName" in filtered.columns and "quality_label" in filtered.columns:
        breakdown = (
            filtered.groupby(["skillName", "quality_label"])
            .size()
            .unstack(fill_value=0)
            .reset_index()
        )
        breakdown["skillName"] = breakdown["skillName"].apply(lambda x: x.split(".")[0])
        st.dataframe(breakdown, use_container_width=True)

        fig = px.bar(
            filtered.assign(skill=filtered["skillName"].apply(lambda x: x.split(".")[0])),
            x="skill", color="quality_label",
            color_discrete_map=label_colors,
            barmode="stack",
            title="Quality Label Stack by Skill Queue",
            category_orders={"quality_label": ["GOOD", "PARTIAL", "BAD"]},
        )
        fig.update_xaxes(tickangle=30)
        st.plotly_chart(fig, use_container_width=True)


# ══════════════════════════════════════════════════════════════════════════════
# PAGE: Predict Quality
# ══════════════════════════════════════════════════════════════════════════════
elif page == "Predict Quality":
    st.title("🤖 Predict Call Quality")
    st.info("Enter call features below to get a quality prediction from the trained model.")

    with st.form("predict_form"):
        col1, col2, col3 = st.columns(3)
        agent_wc    = col1.number_input("Agent Word Count",    min_value=0, value=70)
        cust_wc     = col2.number_input("Customer Word Count", min_value=0, value=25)
        has_greeting = col3.selectbox("Has Greeting?", [1, 0])

        col4, col5, col6 = st.columns(3)
        has_auth    = col4.selectbox("Has Authentication?", [1, 0])
        has_closing = col5.selectbox("Has Closing?",        [1, 0])
        hold_sec    = col6.number_input("Hold Seconds", min_value=0.0, value=0.0)

        col7, col8 = st.columns(2)
        total_dur   = col7.number_input("Total Duration (sec)", min_value=0.0, value=900.0)
        queue_sec   = col8.number_input("Queue Seconds",        min_value=0.0, value=30.0)

        submitted = st.form_submit_button("Predict")

    if submitted:
        total_words = agent_wc + cust_wc
        talk_ratio  = agent_wc / total_words if total_words > 0 else 0.0
        agent_sec   = total_dur * 0.93
        hold_ratio  = hold_sec / agent_sec if agent_sec > 0 else 0.0

        record = {
            "agent_word_count":    agent_wc,
            "customer_word_count": cust_wc,
            "talk_ratio":          talk_ratio,
            "has_greeting":        has_greeting,
            "has_closing":         has_closing,
            "has_authentication":  has_auth,
            "silence_count":       0,
            "hold_ratio":          hold_ratio,
            "acw_ratio":           0.01,
            "queue_total":         queue_sec,
            "hour_of_day":         9,
            "day_of_week":         0,
            "is_weekend":          0,
            "totalDurationSeconds": total_dur,
            "holdSeconds":         hold_sec,
            "ACWSeconds":          15.0,
            "inQueueSeconds":      queue_sec,
        }

        model_path = os.path.join(os.path.dirname(__file__), "..", "src", "ml", "models", "quality_model.pkl")
        if not os.path.exists(model_path):
            st.warning("No trained model found. Run `python src/ml/train_model.py` first.")
        else:
            from src.ml.predict import QualityPredictor
            predictor = QualityPredictor(model_path)
            result    = predictor.predict_single(record)
            color     = label_colors.get(result["label"], "grey")
            st.markdown(f"### Predicted Label: :{color.replace('#','')}[{result['label']}]")
            st.metric("Predicted Score", f"{result['score']:.1f} / 100")
            st.metric("Confidence",      f"{result['confidence']:.1%}")
