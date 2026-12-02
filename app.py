"""Feedback Intelligence - teacher-facing feedback file analyser."""
from __future__ import annotations

import html
import io
import re
from collections import Counter
from datetime import datetime
from xml.sax.saxutils import escape

import pandas as pd
import plotly.express as px
import streamlit as st
import pdfplumber
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

APP_NAME = "Feedback Intelligence"
ALL_FACULTY = "All Faculty Overview"
NAVY = "#1b2b6b"
ACCENT = "#4338ca"
INK = "#1e293b"
SENTIMENT_COLORS = {"Positive": "#10b981", "Neutral": "#94a3b8", "Negative": "#ef4444"}
SENT_ORDER = ["Positive", "Neutral", "Negative"]
PRIORITY_COLORS = {"High": "#dc2626", "Medium": "#d97706", "Low": "#059669"}

# Classroom words VADER does not know about.
DOMAIN_LEXICON = {
    "rush": -1.2, "rushes": -1.6, "rushing": -1.6, "rushed": -1.6, "monotonous": -2.0,
    "unanswered": -1.6, "cancels": -1.4, "cancelled": -1.4, "canceled": -1.4, "late": -0.8,
    "confusing": -1.8, "unclear": -1.8, "hectic": -1.5, "wasted": -1.8, "delayed": -1.2,
    "approachable": 1.8, "engaging": 1.8, "interactive": 1.5, "knowledgeable": 1.8,
    "punctual": 1.2, "informative": 1.5,
}
ANALYZER = SentimentIntensityAnalyzer()
ANALYZER.lexicon.update(DOMAIN_LEXICON)

st.set_page_config(page_title=APP_NAME, page_icon="🎓", layout="wide")

# ============================================================================
# STYLE  (light palette, explicit text colours everywhere so nothing depends on
# the viewer's light/dark mode; see also .streamlit/config.toml)
# ============================================================================
CSS = """
<style>
:root{color-scheme:light}
html,body,.stApp,[data-testid="stAppViewContainer"],[data-testid="stMain"]{background:#f4f6fb!important;color:#1e293b}
[data-testid="stHeader"]{background:rgba(244,246,251,.92)!important}
[data-testid="stHeader"] *{color:#334155!important}
.block-container{max-width:1160px!important;margin:0 auto!important;padding:1.6rem 1.5rem 3rem!important}
footer{visibility:hidden}

/* text */
h1,h2,h3,h4,h5,h6,[data-testid="stHeading"],[data-testid="stHeading"] *{color:#0f172a!important;letter-spacing:-.015em}
h3{font-size:1.45rem!important;margin:.1rem 0 .2rem!important;padding:0!important}
h4{font-size:1.08rem!important;margin:.1rem 0 .5rem!important;padding:0!important}
p,li,strong,[data-testid="stMarkdownContainer"] p,[data-testid="stMarkdownContainer"] li{color:#1e293b}
[data-testid="stCaptionContainer"],[data-testid="stCaptionContainer"] *{color:#475569!important}
label,[data-testid="stWidgetLabel"],[data-testid="stWidgetLabel"] *{color:#1e293b!important;font-weight:600!important}
[data-testid="stSpinner"] *{color:#1e293b!important}

/* hero */
.hero{padding:2rem 2.2rem;border-radius:22px;background:linear-gradient(120deg,#182653,#37358a 58%,#7866dc);margin:.2rem 0 1.4rem;box-shadow:0 12px 30px #222a5e20}
.hero .hero-kicker{color:#dcdbff!important;font-size:.76rem;font-weight:700;letter-spacing:.16em;text-transform:uppercase}
.hero h1{color:#fff!important;margin:.45rem 0 .35rem;font-size:2.25rem;font-weight:800;letter-spacing:-.04em;padding:0}
.hero p{color:#eef0ff!important;margin:0;font-size:1rem}
.sec-label{color:#4338ca;font-size:.76rem;font-weight:800;letter-spacing:.12em;text-transform:uppercase;margin:1.6rem 0 .3rem}

/* cards */
.kpi-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));grid-auto-rows:1fr;gap:14px;margin:.4rem 0 1rem}
.kpi{background:#fff;border:1px solid #e2e8f0;border-radius:16px;padding:1rem 1.15rem;box-shadow:0 3px 12px #0f172a0a;min-height:116px;display:flex;flex-direction:column;justify-content:center}
.kpi-label{color:#475569!important;font-size:.82rem;font-weight:700;letter-spacing:.02em}
.kpi-value{color:#0f172a!important;font-size:1.55rem;font-weight:800;line-height:1.25;margin:.15rem 0;overflow-wrap:anywhere}
.kpi-note{color:#475569!important;font-size:.82rem;overflow-wrap:anywhere}
.step-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));grid-auto-rows:1fr;gap:14px;margin:.2rem 0 1rem}
.step{background:#fff;border:1px solid #e2e8f0;border-radius:16px;padding:1rem 1.1rem}
.step .num{display:inline-flex;align-items:center;justify-content:center;width:28px;height:28px;border-radius:50%;background:#4338ca;color:#fff!important;font-weight:800;font-size:.85rem;margin-bottom:.45rem}
.step b{display:block;color:#0f172a!important;margin-bottom:.15rem}
.step span{color:#475569!important;font-size:.88rem}
.callout{border-radius:12px;padding:.8rem 1rem;margin:.5rem 0 .9rem;border:1px solid;color:#1e293b!important}
.callout *{color:#1e293b!important}
.callout.info{background:#eef2ff;border-color:#c7d2fe}.callout.ok{background:#ecfdf5;border-color:#a7f3d0}
.callout.warn{background:#fffbeb;border-color:#fde68a}.callout.err{background:#fef2f2;border-color:#fecaca}
.rec{border-left:5px solid;border-radius:12px;padding:.8rem 1rem;margin-bottom:.7rem;background:#fff;border-top:1px solid #e2e8f0;border-right:1px solid #e2e8f0;border-bottom:1px solid #e2e8f0}
.rec .tag{font-size:.7rem;font-weight:800;letter-spacing:.05em;padding:2px 9px;border-radius:999px;color:#fff!important;margin-right:.5rem}
.rec .area{font-weight:700;color:#0f172a!important}
.rec .ev{color:#475569!important;font-size:.88rem;margin:.3rem 0}
.rec .act{color:#1e293b!important}

/* containers */
[data-testid="stVerticalBlockBorderWrapper"]{background:#fff!important;border:1px solid #e2e8f0!important;border-radius:16px!important}
[data-testid="stHorizontalBlock"]{align-items:stretch}
[data-testid="stExpander"]{background:#fff!important;border:1px solid #e2e8f0!important;border-radius:14px!important}
[data-testid="stExpander"] details,[data-testid="stExpander"] summary{background:#fff!important}
[data-testid="stExpander"] summary *{color:#1e293b!important;font-weight:600}
div[data-testid="stDataFrame"]{border:1px solid #e2e8f0;border-radius:12px;overflow:hidden}

/* dropdowns */
[data-baseweb="select"]>div{background:#fff!important;border:1px solid #cbd5e1!important;border-radius:12px!important;min-height:2.9rem}
[data-baseweb="select"] *{color:#1e293b!important}
[data-baseweb="select"] svg{fill:#475569!important}
[data-baseweb="popover"],[data-baseweb="popover"]>div,[data-baseweb="menu"],ul[role="listbox"]{background:#fff!important}
li[role="option"]{background:#fff!important}
li[role="option"],li[role="option"] *{color:#1e293b!important}
li[role="option"]:hover,li[role="option"][aria-selected="true"]{background:#eef2ff!important}

/* upload area */
[data-testid="stFileUploaderDropzone"]{background:#fff!important;border:2px dashed #818cf8!important;border-radius:16px!important;padding:1.6rem 1.2rem!important}
[data-testid="stFileUploaderDropzone"] *{color:#334155!important}
[data-testid="stFileUploaderDropzone"] button{background:#4338ca!important;border:0!important;border-radius:10px!important}
[data-testid="stFileUploaderDropzone"] button *{color:#fff!important}
[data-testid="stFileUploaderFile"],[data-testid="stFileUploaderFile"] *{color:#1e293b!important}

/* buttons */
.stButton>button,.stDownloadButton>button{background:#4338ca!important;border:0!important;border-radius:11px!important;font-weight:650;min-height:2.8rem}
.stButton>button *,.stDownloadButton>button *{color:#fff!important}
.stButton>button:hover,.stDownloadButton>button:hover{background:#3730a3!important}

/* tabs */
.stTabs [data-baseweb="tab-list"]{gap:6px;border-bottom:1px solid #cbd5e1;flex-wrap:wrap}
.stTabs [data-baseweb="tab"]{background:transparent!important;padding:.65rem 1rem;border-radius:10px 10px 0 0}
.stTabs [data-baseweb="tab"] *{color:#475569!important;font-weight:650}
.stTabs [aria-selected="true"] *{color:#4338ca!important}
.stTabs [data-baseweb="tab-highlight"]{background:#4338ca!important}

@media(max-width:700px){
.block-container{padding:1rem .8rem 2rem!important}.hero{padding:1.3rem}.hero h1{font-size:1.7rem}
.kpi-value{font-size:1.3rem}.kpi{min-height:96px}}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)


def esc(value):
    return html.escape(str(value))


def callout(kind, text):
    """Readable message box (kind: info / ok / warn / err). `text` is plain text."""
    st.markdown(f'<div class="callout {kind}">{esc(text)}</div>', unsafe_allow_html=True)


def cards(items):
    """Equal-size KPI cards. items = [(label, value, note)]."""
    body = "".join(f'<div class="kpi"><div class="kpi-label">{esc(l)}</div><div class="kpi-value">{esc(v)}</div>'
                   f'<div class="kpi-note">{esc(n)}</div></div>' for l, v, n in items)
    st.markdown(f'<div class="kpi-grid">{body}</div>', unsafe_allow_html=True)


def section(label, title, caption=None):
    st.markdown(f'<div class="sec-label">{esc(label)}</div>', unsafe_allow_html=True)
    st.markdown(f"### {title}")
    if caption:
        st.caption(caption)


# Streamlit renamed use_container_width -> width="stretch" in newer releases; support both.
def _st_version():
    try:
        return tuple(int(p) for p in re.findall(r"\d+", st.__version__)[:2])
    except Exception:
        return (1, 40)


NEW_WIDTH_API = _st_version() >= (1, 50)


def show_chart(fig):
    if NEW_WIDTH_API:
        try:
            return st.plotly_chart(fig, width="stretch", theme=None)
        except TypeError:
            pass
    return st.plotly_chart(fig, use_container_width=True, theme=None)


def show_table(df):
    if NEW_WIDTH_API:
        try:
            return st.dataframe(df, hide_index=True, width="stretch")
        except TypeError:
            pass
    return st.dataframe(df, hide_index=True, use_container_width=True)


def style_fig(fig, height=360):
    fig.update_layout(
        template="plotly_white", height=height, paper_bgcolor="#ffffff", plot_bgcolor="#ffffff", title=None,
        font=dict(color=INK, size=13, family="Inter, Segoe UI, system-ui, sans-serif"),
        margin=dict(l=10, r=20, t=20, b=10), legend=dict(font=dict(color=INK), title_text=""))
    axis = dict(tickfont=dict(color="#334155"), title_font=dict(color="#334155"), gridcolor="#e2e8f0",
                linecolor="#cbd5e1", automargin=True)
    fig.update_xaxes(**axis)
    fig.update_yaxes(**axis)
    return fig


# ============================================================================
# FILE READING
# ============================================================================
def clean_name(value):
    return re.sub(r"\s+", " ", str(value)).strip()


def norm(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value).lower()).strip()


def to_num(series):
    """Numbers from numbers or text such as '4', ' 5 ', '4/5'. Anything else becomes NaN."""
    text = series.astype(str).str.strip().str.replace(r"\s*/\s*\d+$", "", regex=True)
    return pd.to_numeric(text, errors="coerce")


def unique_cols(names):
    seen, out = Counter(), []
    for i, n in enumerate(names):
        n = n if n and n.lower() not in ("nan", "none") else f"Column {i + 1}"
        seen[n] += 1
        out.append(n if seen[n] == 1 else f"{n} ({seen[n]})")
    return out


def promote_header(raw):
    """Turn a header-less grid into a DataFrame, finding the real header row (skips title rows)."""
    raw = raw.dropna(how="all").dropna(axis=1, how="all").reset_index(drop=True)
    if raw.shape[0] < 2 or raw.shape[1] < 2:
        return None

    def text_cells(row):
        return sum(1 for v in row if isinstance(v, str) and v.strip() and len(v) <= 90
                   and not re.fullmatch(r"[\d.\s/%-]+", v.strip()))

    limit = min(len(raw), 10)
    scores = [text_cells(raw.iloc[i]) for i in range(limit)]
    if not scores or max(scores) < 2:
        return None
    top = max(scores)
    head = next(i for i, s in enumerate(scores) if s >= max(2, 0.8 * top))
    names = [clean_name(v) if pd.notna(v) else "" for v in raw.iloc[head]]
    body = raw.iloc[head + 1:].copy()
    body.columns = unique_cols(names)
    body = body.dropna(how="all").dropna(axis=1, how="all").reset_index(drop=True)
    return body.infer_objects() if len(body) else None


def structure_score(frame):
    r, c, _, _ = identify_columns(frame)
    return len(r) * 10 + len(c) * 5 + min(len(frame), 5000) / 5000


def read_excel(data):
    sheets = pd.read_excel(io.BytesIO(data), sheet_name=None, header=None)
    frames = [f for f in (promote_header(raw) for raw in sheets.values() if raw is not None and not raw.empty)
              if f is not None]
    if not frames:
        raise ValueError("No data table was found in this Excel file.")
    best = max(frames, key=structure_score)  # a 'Read Me' or notes sheet never wins
    key = {norm(c) for c in best.columns}
    same = [f for f in frames if len(key & {norm(c) for c in f.columns}) >= 0.7 * len(key)]
    return pd.concat(same, ignore_index=True, sort=False), "Excel workbook"


def read_pdf(data):
    tables, text_chunks = [], []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            if text.strip():
                text_chunks.append(text)
            for table in page.extract_tables() or []:
                if table and len(table) >= 2:
                    tables.append([[clean_name(c) if c is not None else "" for c in row] for row in table])
    frames, main_cols = [], None
    for rows in tables:
        width = max(map(len, rows))
        rows = [r + [""] * (width - len(r)) for r in rows]
        grid = pd.DataFrame(rows).replace("", pd.NA)
        if main_cols is not None and width == len(main_cols):
            first = [norm(v) for v in rows[0]]
            # continuation page: repeated header row is dropped, a header-less table is all data
            body = grid.iloc[1:] if first == [norm(c) for c in main_cols] else grid
            body = body.copy()
            body.columns = main_cols
            frames.append(body.dropna(how="all"))
            continue
        frame = promote_header(grid)
        if frame is not None:
            if main_cols is None:
                main_cols = list(frame.columns)
            frames.append(frame)
    if frames:
        frames = [f for f in frames if len(f.columns) == len(frames[0].columns)] or frames
        out = pd.concat(frames, ignore_index=True, sort=False)
        return out.infer_objects(), "PDF tables"
    if text_chunks:  # text-only export without ruled tables
        lines = [re.split(r"\s{2,}|\t", ln.strip()) for blk in text_chunks for ln in blk.splitlines() if ln.strip()]
        lines = [r for r in lines if len(r) >= 2]
        if len(lines) >= 2:
            width = max(len(r) for r in lines)
            lines = [r + [""] * (width - len(r)) for r in lines]
            return (pd.DataFrame(lines[1:], columns=unique_cols([clean_name(x) for x in lines[0]])),
                    "PDF text")
        comments = [ln.strip() for blk in text_chunks for ln in blk.splitlines() if len(ln.strip()) > 8]
        if comments:
            return pd.DataFrame({"Feedback comment": comments}), "PDF text comments"
    raise ValueError("No readable text or tables were found. This may be a scanned/image-only PDF; "
                     "OCR is not enabled in this version.")


def read_upload(name, data):
    lower = name.lower()
    if lower.endswith((".xlsx", ".xls")):
        return read_excel(data)
    if lower.endswith(".pdf"):
        return read_pdf(data)
    raise ValueError("Unsupported file type. Please upload an .xlsx, .xls or .pdf file.")


# ============================================================================
# AUTOMATIC COLUMN DETECTION
# ============================================================================
COMMENT_HINTS = ("comment", "feedback", "remark", "suggestion", "response", "review", "opinion")
TEACHER_HINTS = ("teacher", "faculty", "lecturer", "instructor", "professor", "staff", "tutor", "mentor",
                 "handled by", "taught by", "incharge", "in charge")
SUBJECT_HINTS = ("subject", "course", "module", "paper")
ID_LIKE = re.compile(r"\b(id|usn|roll|reg|regno|serial|sl|sno|phone|mobile|contact|semester|sem|year|batch|"
                     r"section|age|number|no)\b")
TITLE_RX = re.compile(r"^(dr|prof|professor|mr|mrs|ms|miss|er|shri|smt|sir|madam)\b\.?", re.I)
NOT_NAMES = {"nan", "none", "null", "n/a", "na", "-", "--"}


def faculty_score(name, series):
    """How likely a text column is to hold faculty names. Numeric-looking columns always score 0."""
    vals = series.dropna().map(clean_name)
    vals = vals[vals.ne("")]
    n = len(vals)
    if n == 0 or to_num(vals).notna().mean() >= 0.3:
        return 0
    if vals.str.contains(r"[A-Za-z]").mean() < 0.9 or vals.str.len().mean() > 45:
        return 0
    label = norm(name)
    if "student" in label:
        return 0
    score = 0
    if any(h in label for h in TEACHER_HINTS):
        score += 5
    title = vals.str.match(TITLE_RX).mean()
    score += 4 if title >= 0.5 else 2 if title > 0.2 else 0
    if 1 < vals.nunique() <= max(2, 0.6 * n):
        score += 1
    if 1 <= vals.str.split().str.len().median() <= 5:
        score += 1
    if any(h in label for h in SUBJECT_HINTS) and not any(h in label for h in TEACHER_HINTS):
        score -= 3
    return score


def identify_columns(df):
    """Returns (rating_cols, comment_cols, faculty_cols, subject_cols); faculty/subject hold at most one."""
    cols = [c for c in df.columns if not str(c).startswith("__")]
    ratings, texts = [], {}
    for c in cols:
        s = df[c].dropna()
        s = s[s.astype(str).str.strip().ne("")]
        if s.empty:
            continue
        nums = to_num(s)
        share, valid, label = nums.notna().mean(), nums.dropna(), norm(c)
        if share >= 0.8 and len(valid):
            is_rating = valid.between(1, 5).mean() >= 0.95 and not ID_LIKE.search(label)
            hinted = any(x in label for x in ("rating", "rate", "score", "satisfaction"))
            sequential = len(valid) >= 6 and valid.nunique() == len(valid) and valid.is_monotonic_increasing
            if is_rating and (hinted or valid.nunique() > 1) and not sequential:
                ratings.append(c)
        elif share < 0.5:
            texts[c] = s.astype(str).map(clean_name)

    scores = {c: faculty_score(c, df[c]) for c in texts}
    faculty = max(scores, key=scores.get) if scores and max(scores.values()) >= 5 else None

    subject = None
    for c, s in texts.items():
        label = norm(c)
        if c != faculty and any(h in label for h in SUBJECT_HINTS) and s.str.len().mean() <= 60:
            subject = c
            break

    comments = []
    for c, s in texts.items():
        if c in (faculty, subject) or ID_LIKE.search(norm(c)):
            continue
        median_len = s.str.len().median()
        hinted = any(h in norm(c) for h in COMMENT_HINTS)
        if median_len >= 25 or (hinted and median_len >= 12 and s.nunique() > 3):
            comments.append(c)
    return ratings, comments, ([faculty] if faculty else []), ([subject] if subject else [])


def normalise_faculty(series):
    """Clean faculty names; merge spelling/case variants; blank or numeric-only entries become NaN."""
    cleaned = series.map(lambda v: clean_name(v) if pd.notna(v) else "")
    valid = cleaned.map(lambda s: bool(re.search(r"[A-Za-z]", s)) and s.casefold() not in NOT_NAMES)
    keys = cleaned.str.casefold()
    display = {k: g.value_counts().index[0] for k, g in cleaned[valid].groupby(keys[valid])}
    return keys.map(display)


# ============================================================================
# ANALYSIS
# ============================================================================
def sentiment_frame(df, comment_cols):
    out = df.copy()
    if comment_cols:
        joined = out[comment_cols].fillna("").astype(str).agg(" | ".join, axis=1)
        out["__comment"] = joined.str.strip(" |").map(clean_name)
    else:
        out["__comment"] = ""
    out["__comment"] = out["__comment"].apply(
        lambda x: re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+|https?://\S+", "[removed]", x))
    out["__compound"] = out["__comment"].apply(lambda x: ANALYZER.polarity_scores(x)["compound"] if x else 0.0)
    out["__sentiment"] = [("Positive" if c >= .05 else "Negative" if c <= -.05 else "Neutral") if t else ""
                          for t, c in zip(out["__comment"], out["__compound"])]
    return out


@st.cache_data(show_spinner=False, max_entries=8)
def prepare(name, data):
    raw, source = read_upload(name, data)
    raw = raw.dropna(how="all").reset_index(drop=True)
    if raw.empty:
        raise ValueError("The uploaded file contains no usable records.")
    ratings, comments, faculty, subject = identify_columns(raw)
    for c in ratings:
        raw[c] = to_num(raw[c])
    df = sentiment_frame(raw, comments)
    return df, source, {"ratings": ratings, "comments": comments,
                        "faculty": faculty[0] if faculty else None, "subject": subject[0] if subject else None}


THEMES = {
    "Teaching pace": r"\b(fast|slow|rush|pace|speed)\w*\b",
    "Clarity of explanation": r"\b(clear|clarity|explain|confus|understand)\w*\b",
    "Examples and practicals": r"\b(example|practical|demo|lab|hands.on|project|coding)\w*\b",
    "Doubt support": r"\b(doubt|question|query|response|reply|support)\w*\b",
    "Study material": r"\b(notes?|slides?|material|resource|recording)\b",
    "Engagement": r"\b(interact|engag|boring|interesting|discussion|quiz)\w*\b",
    "Assignments and workload": r"\b(assignment|homework|workload|deadline|syllabus|grading)\w*\b",
    "Punctuality and scheduling": r"\b(late|punctual|cancel|schedule|timing|attendance)\w*\b",
}
CONCERN_RX = re.compile(r"\b(should|need|needs|please|more|too|not|never|delay\w*|late|fast|rush\w*|confus\w*|"
                        r"poor|lack\w*|difficult|boring|wish|improve\w*)\b", re.I)
THEME_ADVICE = {
    "Teaching pace": "Slow down explanations, pause after key concepts and recap at the end of each class.",
    "Clarity of explanation": "Use step-by-step explanations, diagrams and analogies, and check understanding with quick questions.",
    "Examples and practicals": "Add real-world examples, worked problems and hands-on or lab demonstrations for each major topic.",
    "Doubt support": "Keep a Q&A slot in every class, publish office hours and answer online doubts within a set time.",
    "Study material": "Share structured notes and slides before each unit and upload them on time.",
    "Engagement": "Add polls, quizzes and short group discussions to break up long lectures.",
    "Assignments and workload": "Spread assignments across the semester, publish deadlines early and share grading rubrics.",
    "Punctuality and scheduling": "Start and end on time, announce cancellations in advance and schedule make-up classes.",
}
RATING_ADVICE = [
    (("clarity", "explain"), "Break complex topics into smaller steps, use diagrams and analogies, and recap key points."),
    (("knowledge",), "Support lectures with current references, industry examples and worked case studies."),
    (("method", "approach"), "Mix lecturing with quizzes, group problem-solving and live demos instead of slide-only teaching."),
    (("doubt", "support", "query"), "Reserve time for questions in every class and offer fixed office hours or an online doubt channel."),
]
DEFAULT_ADVICE = "Discuss this area with students and set one concrete improvement to try over the next few weeks."


def theme_table(comments, sentiments):
    """Per theme: all mentions, and mentions inside concern/suggestion-style comments."""
    rows = []
    for theme, pattern in THEMES.items():
        mentions = concerns = 0
        for text, sent in zip(comments, sentiments):
            if text and re.search(pattern, text, re.I):
                mentions += 1
                if sent == "Negative" or CONCERN_RX.search(text):
                    concerns += 1
        if mentions:
            rows.append({"Theme": theme, "Mentions": mentions, "Raised as concern": concerns})
    cols = ["Theme", "Mentions", "Raised as concern"]
    return (pd.DataFrame(rows).sort_values("Mentions", ascending=False) if rows else pd.DataFrame(columns=cols))


def short_label(c):
    return re.sub(r"\s*(rating|score)\s*$", "", str(c), flags=re.I).strip() or str(c)


def build_actions(means, themes, n_comments):
    recs = []
    for c, v in means.items():
        if v < 3.8:
            advice = next((a for keys, a in RATING_ADVICE if any(k in norm(c) for k in keys)), DEFAULT_ADVICE)
            recs.append({"priority": "High" if v < 3.0 else "Medium" if v < 3.5 else "Low", "area": short_label(c),
                         "evidence": f"Average rating is {v:.2f}/5.", "action": advice, "_k": v})
    for r in themes.itertuples(index=False):
        if r[2] >= 2:
            share = r[2] / max(1, n_comments)
            recs.append({"priority": "High" if share >= .25 else "Medium" if share >= .12 else "Low",
                         "area": r[0], "evidence": f"{r[2]} of {n_comments} comments raised this as a concern.",
                         "action": THEME_ADVICE[r[0]], "_k": 5 - share * 10})
    rank = {"High": 0, "Medium": 1, "Low": 2}
    recs.sort(key=lambda x: (rank[x["priority"]], x["_k"]))
    return recs or [{"priority": "Low", "area": "Maintain current standard",
                     "evidence": "No significant weaknesses were detected in this selection.",
                     "action": "Continue current teaching practices and keep collecting feedback every semester.",
                     "_k": 0}]


def faculty_table(df, ratings):
    rows = []
    for name, g in df.groupby("__faculty"):
        row = {"Faculty": name, "Responses": len(g)}
        for c in ratings:
            row[short_label(c)] = round(g[c].mean(), 2) if g[c].notna().any() else None
        if ratings:
            vals = [g[c].mean() for c in ratings if g[c].notna().any()]
            row["Overall"] = round(sum(vals) / len(vals), 2) if vals else None
        has_c = g["__comment"].str.len() > 0
        row["Positive comments"] = f"{(g['__sentiment'] == 'Positive').sum() / has_c.sum():.0%}" if has_c.any() else "-"
        rows.append(row)
    out = pd.DataFrame(rows)
    return out.sort_values("Overall", ascending=False) if "Overall" in out else out


def render_actions(recs):
    for r in recs:
        col = PRIORITY_COLORS[r["priority"]]
        st.markdown(f'<div class="rec" style="border-left-color:{col}"><span class="tag" style="background:{col}">'
                    f'{r["priority"].upper()}</span><span class="area">{esc(r["area"])}</span>'
                    f'<div class="ev">{esc(r["evidence"])}</div><div class="act">{esc(r["action"])}</div></div>',
                    unsafe_allow_html=True)


# ============================================================================
# PDF REPORT
# ============================================================================
def build_pdf(filename, scope, df, means, results, themes, findings, actions):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, rightMargin=1.6 * cm, leftMargin=1.6 * cm, topMargin=1.6 * cm,
                            bottomMargin=1.6 * cm)
    styles = getSampleStyleSheet()
    body = styles["BodyText"]
    story = [Paragraph("Feedback Intelligence", styles["Title"]),
             Paragraph("Student Feedback Analysis Report", styles["Heading2"]),
             Paragraph(f"Source file: {escape(filename)}<br/>Scope: {escape(scope)}<br/>"
                       f"Generated: {datetime.now():%d %b %Y, %H:%M}<br/>Records analysed: {len(df)}", body),
             Spacer(1, 12), Paragraph("Key findings", styles["Heading2"])]
    story += [Paragraph("• " + escape(f), body) for f in findings] or [Paragraph("No findings available.", body)]
    if means:
        story += [Spacer(1, 10), Paragraph("Rating analysis", styles["Heading2"])]
        data = [["Rating question", "Average", "Responses"]] + [
            [str(c)[:55], f"{v:.2f}/5", str(int(df[c].notna().sum()))] for c, v in means.items()]
        t = Table(data, repeatRows=1, colWidths=[9 * cm, 3.5 * cm, 3 * cm])
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(NAVY)),
                               ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                               ("GRID", (0, 0), (-1, -1), .4, colors.lightgrey),
                               ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f1f5f9")]),
                               ("PADDING", (0, 0), (-1, -1), 6)]))
        story.append(t)
    story += [Spacer(1, 10), Paragraph("Sentiment analysis", styles["Heading2"])]
    sent = results[results["__sentiment"] != ""]["__sentiment"].value_counts()
    story.append(Paragraph(" · ".join(f"{k}: {v} ({v / sent.sum():.0%})" for k, v in sent.items())
                           if len(sent) else "No written comments found.", body))
    if not themes.empty:
        story += [Spacer(1, 10), Paragraph("Recurring themes", styles["Heading2"])]
        story += [Paragraph(f"• {escape(r[0])}: {r[1]} comment(s), {r[2]} raised as a concern", body)
                  for r in themes.itertuples(index=False)]
    story += [Spacer(1, 10), Paragraph("Suggested actions", styles["Heading2"])]
    for r in actions:
        story.append(Paragraph(f"<b>[{r['priority']}] {escape(r['area'])}</b> - {escape(r['evidence'])} "
                               f"{escape(r['action'])}", body))
    story += [Spacer(1, 10), Paragraph("Written feedback samples", styles["Heading2"])]
    shown = results[results["__comment"].str.len() > 0][["__sentiment", "__comment"]].head(12)
    if shown.empty:
        story.append(Paragraph("No written comments were detected.", body))
    for r in shown.itertuples(index=False):
        story.append(Paragraph(f"<b>{escape(r[0])}:</b> {escape(str(r[1])[:450])}", body))
    doc.build(story)
    return buf.getvalue()


# ============================================================================
# PAGE
# ============================================================================
def main():
    st.markdown('<div class="hero"><div class="hero-kicker">Faculty analytics workspace</div>'
                '<h1>Feedback Intelligence</h1><p>Turn college feedback exports into clear, actionable teaching '
                'insights.</p></div>', unsafe_allow_html=True)

    # ---- 01 upload -------------------------------------------------------
    section("01 · Upload data", "Start with your college feedback export",
            "Upload an Excel workbook or a text-based PDF. Your file is analysed in this session and is not saved.")
    st.markdown('<div class="step-grid">'
                '<div class="step"><div class="num">1</div><b>Upload</b><span>Excel (.xlsx, .xls) or text-based PDF</span></div>'
                '<div class="step"><div class="num">2</div><b>Auto-detect</b><span>Faculty, ratings, comments and subjects are found for you</span></div>'
                '<div class="step"><div class="num">3</div><b>Pick a faculty member</b><span>See only that teacher\'s results</span></div>'
                '<div class="step"><div class="num">4</div><b>Download report</b><span>Findings, actions and charts as a PDF</span></div>'
                '</div>', unsafe_allow_html=True)
    upload = st.file_uploader("Choose a feedback file", type=["xlsx", "xls", "pdf"])
    if not upload:
        callout("info", "Choose an Excel or PDF export to generate your dashboard.")
        return
    data = upload.getvalue()
    sig = f"{upload.name}_{len(data)}"
    try:
        with st.spinner("Reading your file and preparing the analysis..."):
            df, source_type, det = prepare(upload.name, data)
    except Exception as exc:
        callout("err", f"We couldn't analyse this file: {exc}")
        callout("info", "Try exporting the portal data as .xlsx, or upload a text-based PDF with selectable text.")
        return

    ratings, comments, subject = det["ratings"], det["comments"], det["subject"]
    faculty_col = det["faculty"]

    # ---- 02 data confirmation (automatic, read-only) ---------------------
    section("02 · Data confirmation", "Here is what we found in your file")
    # Unsure about the faculty column? Offer only text columns, never rating numbers.
    if faculty_col is None:
        options = [c for c in df.columns if not str(c).startswith("__") and c not in ratings + comments
                   and to_num(df[c].dropna()).notna().mean() < 0.3 and df[c].nunique() >= 1]
        if options:
            with st.expander("Faculty names not detected automatically? Choose the column that holds them"):
                pick = st.selectbox("Column with faculty names", ["None of these"] + options, key=f"fac_pick_{sig}")
                if pick != "None of these" and faculty_score(pick, df[pick]) >= 1:
                    faculty_col = pick
                elif pick != "None of these":
                    st.caption("That column doesn't look like a list of names, so it was not used.")

    df = df.copy()
    n_excluded = 0
    if faculty_col:
        df["__faculty"] = normalise_faculty(df[faculty_col])
        n_excluded = int(df["__faculty"].isna().sum())
        df = df[df["__faculty"].notna()].reset_index(drop=True)
        if df.empty:
            faculty_col = None
    names = sorted(df["__faculty"].unique(), key=str.casefold) if faculty_col else []
    if not names:
        faculty_col = None

    cards([("Source", source_type, f"{upload.name} · {len(df):,} records"),
           ("Faculty", f"{len(names)} found" if names else "Not found",
            "Names read from “" + faculty_col + "”" if names else "Individual analysis unavailable"),
           ("Rating questions", len(ratings), ", ".join(short_label(c) for c in ratings[:4]) +
            ("…" if len(ratings) > 4 else "") if ratings else "None detected"),
           ("Comment fields", len(comments), ", ".join(comments[:2]) if comments else "None detected"),
           ("Subject", subject or "Not detected", "Used for subject-wise ratings" if subject else "Optional")])
    if n_excluded:
        st.caption(f"{n_excluded} row(s) without a valid faculty name were left out.")

    # ---- 03 choose view --------------------------------------------------
    selected = ALL_FACULTY
    if names:
        section("03 · Choose your view", "Whose feedback would you like to analyse?",
                "Choose your own name to see only your ratings, comments, sentiment and recommendations.")
        selected = st.selectbox("Select faculty member", [ALL_FACULTY] + names, key=f"faculty_{sig}")
    else:
        section("03 · Choose your view", "Individual faculty analysis is unavailable")
        callout("warn", "This file has no faculty-name column, so results cannot be split by teacher. "
                        "Showing combined results for all records.")
    view = df if selected == ALL_FACULTY else df[df["__faculty"] == selected]
    if view.empty:
        callout("warn", "No feedback records were found for that selection.")
        return

    means = {c: view[c].mean() for c in ratings if view[c].notna().any()}
    sent = view["__sentiment"].value_counts().reindex(SENT_ORDER, fill_value=0)
    comment_count = int((view["__comment"].str.len() > 0).sum())
    avg = sum(means.values()) / len(means) if means else None
    themes = theme_table(view["__comment"].tolist(), view["__sentiment"].tolist())

    # ---- 04 analytics ----------------------------------------------------
    section("04 · Analytics", selected if selected != ALL_FACULTY else "All faculty")
    st.caption(f"Showing only feedback for {selected}. Other faculty are excluded from every figure below."
               if selected != ALL_FACULTY else "Combined results across all faculty in the uploaded file.")
    cards([("Feedback responses", f"{len(view):,}", "records in this view"),
           ("Rating questions", len(means), "with scores"),
           ("Written comments", f"{comment_count:,}", "analysed for sentiment"),
           ("Average rating", f"{avg:.2f} / 5" if avg is not None else "—", "across rating questions")])
    if len(view) < 3:
        callout("warn", f"This view is based on only {len(view)} response(s); treat the results with caution.")
    if not ratings and not comments:
        callout("warn", "No rating or comment fields were detected in this file, so there is little to analyse.")
    elif not ratings:
        callout("info", "No rating columns detected. This view focuses on written comments.")
    elif not comments:
        callout("info", "No written-comment columns detected. This view focuses on ratings.")

    t1, t2, t3, t4 = st.tabs(["Overview", "Rating breakdown", "Comments & themes", "Data preview"])
    height = max(340, 46 * len(means) + 90)
    with t1:
        left, right = st.columns(2, gap="large")
        with left, st.container(border=True):
            st.markdown("#### Average rating by question")
            if means:
                d = pd.DataFrame({"Question": [short_label(c) for c in means], "Average": list(means.values())})
                fig = px.bar(d, y="Question", x="Average", orientation="h", text="Average", range_x=[0, 5.6])
                fig.update_traces(marker_color="#6558d3", texttemplate="%{x:.2f}", textposition="outside",
                                  cliponaxis=False, textfont=dict(color=INK))
                fig.update_yaxes(autorange="reversed", title=None)
                fig.update_xaxes(title=None, tickvals=[0, 1, 2, 3, 4, 5])
                show_chart(style_fig(fig, height))
            else:
                callout("info", "No rating data available.")
        with right, st.container(border=True):
            st.markdown("#### Comment sentiment")
            if comment_count:
                sd = sent.rename_axis("Sentiment").reset_index(name="Comments")
                fig = px.pie(sd, names="Sentiment", values="Comments", hole=.58, color="Sentiment",
                             color_discrete_map=SENTIMENT_COLORS)
                fig.update_traces(textfont=dict(color="#0f172a", size=14), textinfo="percent+value")
                show_chart(style_fig(fig, height))
            else:
                callout("info", "No written comments available.")
        if selected == ALL_FACULTY and len(names) > 1:
            with st.container(border=True):
                st.markdown("#### Faculty comparison")
                ft = faculty_table(view, ratings)
                if "Overall" in ft:
                    fig = px.bar(ft, x="Faculty", y="Overall", text="Overall", range_y=[0, 5.6])
                    fig.update_traces(marker_color="#6558d3", texttemplate="%{y:.2f}", textposition="outside",
                                      cliponaxis=False, textfont=dict(color=INK))
                    fig.update_xaxes(title=None)
                    fig.update_yaxes(title="Average rating", tickvals=[0, 1, 2, 3, 4, 5])
                    show_chart(style_fig(fig, 340))
                show_table(ft)
        if subject and means and view[subject].nunique() > 1:
            with st.container(border=True):
                st.markdown("#### Subject-wise average rating")
                sub = view.assign(__avg=view[list(means)].mean(axis=1)).groupby(subject).agg(
                    Average=("__avg", "mean"), Responses=("__avg", "size")).reset_index().sort_values("Average")
                fig = px.bar(sub, y=subject, x="Average", orientation="h", text="Average", range_x=[0, 5.6],
                             hover_data=["Responses"])
                fig.update_traces(marker_color="#8b80e8", texttemplate="%{x:.2f}", textposition="outside",
                                  cliponaxis=False, textfont=dict(color=INK))
                fig.update_yaxes(title=None)
                fig.update_xaxes(title=None, tickvals=[0, 1, 2, 3, 4, 5])
                show_chart(style_fig(fig, max(280, 52 * len(sub) + 90)))
    with t2:
        if means:
            show_table(pd.DataFrame([{"Rating question": k, "Average score": round(v, 2),
                                      "Responses": int(view[k].notna().sum())} for k, v in means.items()]))
            grid = st.columns(2, gap="large")
            for i, c in enumerate(means):
                dist = view[c].round().value_counts().reindex([1, 2, 3, 4, 5], fill_value=0)
                dist = dist.rename_axis("Rating").reset_index(name="Responses")
                with grid[i % 2], st.container(border=True):
                    st.markdown(f"#### {esc(short_label(c))}")
                    fig = px.bar(dist, x="Rating", y="Responses", text="Responses")
                    fig.update_traces(marker_color="#8b80e8", textposition="outside", cliponaxis=False,
                                      textfont=dict(color=INK))
                    fig.update_xaxes(dtick=1, title="Rating (1 = poor, 5 = excellent)")
                    show_chart(style_fig(fig, 300))
        else:
            callout("info", "No rating columns detected.")
    with t3:
        if comment_count:
            cards([(s, f"{int(sent[s])}", f"{sent[s] / max(1, comment_count):.0%} of comments") for s in SENT_ORDER])
            if not themes.empty:
                with st.container(border=True):
                    st.markdown("#### Recurring feedback themes")
                    m = themes.melt(id_vars="Theme", var_name="Type", value_name="Comments")
                    fig = px.bar(m, y="Theme", x="Comments", color="Type", barmode="group", orientation="h",
                                 color_discrete_map={"Mentions": "#6558d3", "Raised as concern": "#ef4444"})
                    fig.update_yaxes(autorange="reversed", title=None)
                    fig.update_xaxes(dtick=1, title=None)
                    show_chart(style_fig(fig, max(320, 70 * len(themes) + 80)))
            st.markdown("#### Written comments")
            written = view[view["__comment"].str.len() > 0][["__sentiment", "__comment"]].head(50)
            show_table(written.rename(columns={"__sentiment": "Sentiment", "__comment": "Comment"}))
        else:
            callout("info", "No written comments detected.")
    with t4:
        st.caption("Preview of the records included in the current view.")
        show_table(view[[c for c in view.columns if not str(c).startswith("__")]].head(100))

    # ---- 05 findings and report -------------------------------------------
    section("05 · Findings and report", "Key findings & suggested actions")
    findings = []
    if means:
        best, worst = max(means, key=means.get), min(means, key=means.get)
        findings += [f"Highest-rated area: {short_label(best)} ({means[best]:.2f}/5).",
                     f"Lowest-rated area: {short_label(worst)} ({means[worst]:.2f}/5)."]
        if means[worst] < 3.5:
            findings.append(f"Review {short_label(worst)}: its average score is below 3.5/5.")
    if comment_count:
        pos, neu, neg = (int(sent[k]) for k in SENT_ORDER)
        findings.append(f"Written comments: {pos} positive, {neu} neutral and {neg} negative.")
        if neg > pos:
            findings.append("Negative comments outnumber positive comments; review recurring concerns first.")
    if not themes.empty:
        top = themes.iloc[0]
        findings.append(f"Most frequently mentioned theme: {top['Theme']} ({int(top['Mentions'])} comments).")
    actions = build_actions(means, themes, comment_count)
    left, right = st.columns(2, gap="large")
    with left, st.container(border=True):
        st.markdown("#### Key findings")
        if findings:
            for item in findings:
                st.markdown(f"- {item}")
        else:
            callout("info", "No rating or comment data was available to summarise.")
    with right:
        st.markdown("#### Suggested actions")
        render_actions(actions)

    scope = selected if selected != ALL_FACULTY else "All faculty"
    try:
        pdf = build_pdf(upload.name, scope, view, means, view, themes, findings, actions)
    except Exception as exc:  # keep the dashboard alive if report generation fails
        callout("err", f"Could not build the PDF report: {exc}")
        return
    st.download_button("Download PDF analysis report", pdf, mime="application/pdf",
                       file_name=f"feedback_analysis_{re.sub(r'[^A-Za-z0-9_-]+', '_', scope)}_{datetime.now():%Y%m%d_%H%M}.pdf")


if __name__ == "__main__":
    main()
