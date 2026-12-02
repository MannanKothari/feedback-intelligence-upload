"""Feedback Intelligence - teacher-facing feedback file analyser."""
from __future__ import annotations

import io
import re
from datetime import datetime
from collections import Counter

import pandas as pd
import plotly.express as px
import streamlit as st
import pdfplumber
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from xml.sax.saxutils import escape

APP_NAME = "Feedback Intelligence"
NAVY = "#1b2b6b"
SENTIMENT_COLORS = {"Positive": "#10b981", "Neutral": "#94a3b8", "Negative": "#ef4444"}
ANALYZER = SentimentIntensityAnalyzer()

st.set_page_config(page_title=APP_NAME, page_icon="🎓", layout="wide")
st.markdown("""
<style>
.stApp{background:#f7f8fc}.block-container{max-width:1180px;padding:2.1rem 2rem 3rem}
.hero{padding:2rem 2.2rem;border-radius:22px;background:linear-gradient(120deg,#182653,#37358a 58%,#7866dc);color:white;margin:.3rem 0 1.5rem;box-shadow:0 12px 30px #222a5e20}
.hero-kicker{color:#d9d8ff;font-size:.76rem;font-weight:700;letter-spacing:.16em;text-transform:uppercase}
.hero h1{color:white;margin:.45rem 0 .35rem;font-size:2.25rem;font-weight:800;letter-spacing:-.04em}.hero p{color:#e7e9ff;margin:0;font-size:1rem}
.section-label{color:#6558d3;font-size:.75rem;font-weight:800;letter-spacing:.12em;text-transform:uppercase;margin:.8rem 0 .25rem}
div[data-testid="stMetric"]{background:white;border:1px solid #e2e8f0;padding:1rem 1.1rem;border-radius:16px;box-shadow:0 3px 12px #0f172a09}
div[data-testid="stMetricLabel"]{color:#64748b;font-weight:600}div[data-testid="stMetricValue"]{color:#172554;font-weight:750}
.stTabs [data-baseweb="tab-list"]{gap:8px;border-bottom:1px solid #e5e7eb}.stTabs [data-baseweb="tab"]{padding:.7rem 1rem;border-radius:10px 10px 0 0}
.stButton>button,.stDownloadButton>button{border-radius:11px;font-weight:650;min-height:2.7rem}
.stSelectbox [data-baseweb="select"]>div,.stFileUploader section{border-radius:12px}
div[data-testid="stDataFrame"]{border:1px solid #e2e8f0;border-radius:12px;overflow:hidden}div[data-testid="stAlert"]{border-radius:12px}footer{visibility:hidden}
@media(max-width:700px){.block-container{padding:1rem .8rem 2rem}.hero{padding:1.35rem}.hero h1{font-size:1.7rem}}
</style>
""", unsafe_allow_html=True)


def clean_name(value):
    return re.sub(r"\s+", " ", str(value)).strip()


def read_excel(upload):
    sheets = pd.read_excel(upload, sheet_name=None)
    frames = []
    for sheet, frame in sheets.items():
        if frame is not None and not frame.empty:
            frame = frame.dropna(how="all").dropna(axis=1, how="all")
            if not frame.empty:
                frame.columns = [clean_name(c) or f"Column {i+1}" for i, c in enumerate(frame.columns)]
                frame["__source_sheet"] = str(sheet)
                frames.append(frame)
    if not frames:
        raise ValueError("No non-empty worksheet data was found in this Excel file.")
    return pd.concat(frames, ignore_index=True, sort=False), "Excel workbook"


def read_pdf(upload):
    frames = []
    text_chunks = []
    with pdfplumber.open(upload) as pdf:
        for page_no, page in enumerate(pdf.pages, start=1):
            text = page.extract_text() or ""
            if text.strip():
                text_chunks.append(text)
            for table in page.extract_tables() or []:
                if table and len(table) >= 2:
                    rows = [[clean_name(c) if c is not None else "" for c in row] for row in table]
                    width = max(map(len, rows))
                    rows = [r + [""] * (width-len(r)) for r in rows]
                    header = rows[0]
                    if not any(header):
                        header = [f"Column {i+1}" for i in range(width)]
                    # Make duplicate/blank headings safe.
                    seen, cols = Counter(), []
                    for i, h in enumerate(header):
                        name = h or f"Column {i+1}"
                        seen[name] += 1
                        cols.append(name if seen[name] == 1 else f"{name}_{seen[name]}")
                    body = rows[1:]
                    if body:
                        frame = pd.DataFrame(body, columns=cols).replace("", pd.NA).dropna(how="all")
                        if not frame.empty:
                            frame["__source_page"] = page_no
                            frames.append(frame)
    if frames:
        return pd.concat(frames, ignore_index=True, sort=False), "PDF tables"
    # Some portal PDFs are text exports without detected table borders.
    if text_chunks:
        lines = [re.split(r"\s{2,}|\t", line.strip()) for block in text_chunks for line in block.splitlines() if line.strip()]
        lines = [r for r in lines if len(r) >= 2]
        if len(lines) >= 2:
            width = max(len(r) for r in lines)
            lines = [r + [""] * (width-len(r)) for r in lines]
            return pd.DataFrame(lines[1:], columns=[x or f"Column {i+1}" for i, x in enumerate(lines[0])]), "PDF text"
        # Treat each non-empty line as a comment if no table-like structure exists.
        comments = [line.strip() for block in text_chunks for line in block.splitlines() if len(line.strip()) > 8]
        if comments:
            return pd.DataFrame({"Feedback comment": comments}), "PDF text comments"
    raise ValueError("No readable text or tables were found. This may be a scanned/image-only PDF; OCR is not enabled in this version.")


def read_upload(upload):
    name = upload.name.lower()
    if name.endswith((".xlsx", ".xls")):
        return read_excel(upload)
    if name.endswith(".pdf"):
        return read_pdf(upload)
    raise ValueError("Unsupported file type. Please upload an .xlsx, .xls or .pdf file.")


def norm(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value).lower()).strip()


def identify_columns(df):
    cols = list(df.columns)
    comment_hints = ("comment", "feedback", "remark", "suggestion", "response", "review", "opinion")
    teacher_hints = ("teacher", "faculty", "lecturer", "staff", "instructor", "name of")
    subject_hints = ("subject", "course", "module", "paper", "class")
    comment_cols = [c for c in cols if any(h in norm(c) for h in comment_hints)]
    teacher_cols = [c for c in cols if any(h in norm(c) for h in teacher_hints)]
    subject_cols = [c for c in cols if any(h in norm(c) for h in subject_hints)]
    rating_cols = []
    for c in cols:
        series = pd.to_numeric(df[c], errors="coerce")
        valid = series.dropna()
        name = norm(c)
        name_suggests_rating = any(x in name for x in ("rating", "rate", "score", "satisfaction", "level", "q ", "question"))
        if len(valid) and valid.between(1, 5).mean() >= .75 and (name_suggests_rating or valid.nunique() > 1):
            rating_cols.append(c)
    # Exclude obvious identifiers and semester/year columns from rating candidates.
    rating_cols = [c for c in rating_cols if not any(x in norm(c) for x in ("id", "phone", "usn", "semester", "year", "number"))]
    if not comment_cols:
        # Find free-text columns with meaningful text values.
        for c in cols:
            if c in teacher_cols or c in subject_cols or c in rating_cols:
                continue
            vals = df[c].dropna().astype(str)
            if len(vals) and vals.str.len().median() >= 18:
                comment_cols.append(c)
    return rating_cols, comment_cols, teacher_cols, subject_cols


def sentiment_frame(df, comment_cols):
    out = df.copy()
    if comment_cols:
        out["__comment"] = out[comment_cols].fillna("").astype(str).agg(" | ".join, axis=1).str.strip(" |")
    else:
        out["__comment"] = ""
    out["__comment"] = out["__comment"].apply(lambda x: re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+|https?://\S+", "[removed]", x))
    out["__compound"] = out["__comment"].apply(lambda x: ANALYZER.polarity_scores(x)["compound"] if x else 0.0)
    out["__sentiment"] = [(("Positive" if c >= .05 else "Negative" if c <= -.05 else "Neutral") if str(t).strip() else "") for t, c in zip(out["__comment"], out["__compound"])]
    return out


def theme_counts(comments):
    patterns = {
        "Teaching pace": r"\b(fast|slow|rush|pace|speed)\w*\b",
        "Clarity of explanation": r"\b(clear|clarity|explain|confus|understand)\w*\b",
        "Examples and practicals": r"\b(example|practical|demo|lab|hands.on|project|coding)\w*\b",
        "Doubt support": r"\b(doubt|question|query|response|reply|support)\w*\b",
        "Study material": r"\b(notes?|slides?|material|resource|recording)\b",
        "Engagement": r"\b(interact|engag|boring|interesting|discussion|quiz)\w*\b",
        "Assignments and workload": r"\b(assignment|homework|workload|deadline|syllabus|grading)\w*\b",
        "Punctuality and scheduling": r"\b(late|punctual|cancel|schedule|timing|attendance)\w*\b",
    }
    rows=[]
    for theme, pattern in patterns.items():
        count=sum(bool(re.search(pattern, str(c), re.I)) for c in comments if str(c).strip())
        if count:
            rows.append({"Theme":theme,"Comments mentioning theme":count})
    return pd.DataFrame(rows).sort_values("Comments mentioning theme", ascending=False) if rows else pd.DataFrame(columns=["Theme","Comments mentioning theme"])


def build_pdf(filename, df, ratings, comments, results, themes, summary):
    buf=io.BytesIO(); doc=SimpleDocTemplate(buf,pagesize=A4,rightMargin=1.6*cm,leftMargin=1.6*cm,topMargin=1.6*cm,bottomMargin=1.6*cm)
    styles=getSampleStyleSheet(); story=[]
    story.append(Paragraph("Feedback Intelligence",styles["Title"]))
    story.append(Paragraph("Student Feedback Analysis Report",styles["Heading2"]))
    story.append(Paragraph(f"Source file: {escape(filename)}<br/>Generated: {datetime.now():%d %b %Y, %H:%M}<br/>Records analysed: {len(df)}",styles["BodyText"]))
    story.append(Spacer(1,12)); story.append(Paragraph("Executive summary",styles["Heading2"]))
    story.append(Paragraph(escape(summary),styles["BodyText"]))
    if ratings:
        story.append(Spacer(1,10)); story.append(Paragraph("Rating analysis",styles["Heading2"]))
        data=[["Rating field","Average","Responses"]]
        for c in ratings:
            vals=pd.to_numeric(df[c],errors="coerce").dropna()
            data.append([str(c)[:55],f"{vals.mean():.2f}/5",str(len(vals))])
        t=Table(data,repeatRows=1,colWidths=[9*cm,3.5*cm,3*cm]); t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor(NAVY)),("TEXTCOLOR",(0,0),(-1,0),colors.white),("GRID",(0,0),(-1,-1),.4,colors.lightgrey),("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#f1f5f9")]),("PADDING",(0,0),(-1,-1),6)])); story.append(t)
    story.append(Spacer(1,10)); story.append(Paragraph("Sentiment analysis",styles["Heading2"]))
    sent=results["__sentiment"].value_counts()
    story.append(Paragraph(" · ".join(f"{k}: {v} ({v/len(results):.0%})" for k,v in sent.items()) if len(results) else "No written comments found.",styles["BodyText"]))
    if not themes.empty:
        story.append(Spacer(1,10)); story.append(Paragraph("Recurring themes",styles["Heading2"]))
        for r in themes.itertuples(index=False): story.append(Paragraph(f"• {escape(r[0])}: {r[1]} record(s)",styles["BodyText"]))
    story.append(Spacer(1,10)); story.append(Paragraph("Written feedback samples",styles["Heading2"]))
    shown=results[results["__comment"].str.len()>0][["__sentiment","__comment"]].head(12)
    if shown.empty: story.append(Paragraph("No written comments were detected.",styles["BodyText"]))
    else:
        for r in shown.itertuples(index=False): story.append(Paragraph(f"<b>{escape(r[0])}:</b> {escape(str(r[1])[:450])}",styles["BodyText"]))
        story.append(Spacer(1,4))
    doc.build(story); return buf.getvalue()


def main():
    st.markdown('<div class="hero"><div class="hero-kicker">Faculty analytics workspace</div><h1>Feedback Intelligence</h1><p>Turn college feedback exports into clear, actionable teaching insights.</p></div>', unsafe_allow_html=True)
    st.markdown('<div class="section-label">01 · Upload data</div>', unsafe_allow_html=True)
    st.markdown("### Start with your college feedback export")
    st.caption("Upload an Excel workbook or a text-based PDF. Your file is analysed in this session and is not saved permanently.")
    upload=st.file_uploader("Choose a feedback file",type=["xlsx","xls","pdf"],label_visibility="collapsed")
    if not upload:
        st.info("Choose an Excel or PDF export to generate your dashboard.")
        with st.expander("What can this app analyse?"):
            st.write("Rating questions, written comments, faculty names and subject/course fields. You can review and correct detected columns after uploading.")
        return
    try:
        with st.spinner("Reading your file and preparing the analysis..."):
            raw,source_type=read_upload(upload)
            raw=raw.dropna(how="all").reset_index(drop=True)
            if raw.empty: raise ValueError("The uploaded file contains no usable records.")
            detected_ratings,detected_comments,detected_teacher,detected_subject=identify_columns(raw)
    except Exception as exc:
        st.error(f"We couldn't analyse this file: {exc}")
        st.info("Try exporting the portal data as .xlsx, or upload a text-based PDF with selectable text.")
        return
    st.success(f"File processed · {source_type}")
    st.caption(f"{upload.name} · {len(raw):,} records · {len(raw.columns)} columns")
    st.markdown('<div class="section-label">02 · Confirm your data fields</div>',unsafe_allow_html=True)
    st.markdown("### Check the detected columns")
    st.caption("Correct these selections if your college portal uses different headings.")
    cols=list(raw.columns); opts=["Not available"]+cols
    with st.container(border=True):
        a,b=st.columns(2,gap="large")
        with a:
            ratings=st.multiselect("Rating columns (usually 1–5)",cols,default=[c for c in detected_ratings if c in cols],key="rating_cols")
            tindex=cols.index(detected_teacher[0])+1 if detected_teacher and detected_teacher[0] in cols else 0
            teacher_choice=st.selectbox("Faculty / teacher name column",opts,index=tindex,key="teacher_column")
        with b:
            comments=st.multiselect("Written comment columns",cols,default=[c for c in detected_comments if c in cols],key="comment_cols")
            sindex=cols.index(detected_subject[0])+1 if detected_subject and detected_subject[0] in cols else 0
            subject_choice=st.selectbox("Subject / course column (optional)",opts,index=sindex,key="subject_column")
    selected_teacher="All faculty overview"; view=raw.copy()
    if teacher_choice!="Not available":
        names=sorted(raw[teacher_choice].dropna().astype(str).map(clean_name).loc[lambda x:x.ne("")].unique(),key=str.casefold)
        if names:
            st.markdown('<div class="section-label">03 · Choose your view</div>',unsafe_allow_html=True)
            st.markdown("### Whose feedback would you like to analyse?")
            selected_teacher=st.selectbox("Select faculty member",["All faculty overview"]+names,help="Choose your own name to see only feedback associated with you.",key="selected_teacher")
            if selected_teacher!="All faculty overview":
                view=raw[raw[teacher_choice].astype(str).map(clean_name)==selected_teacher].copy()
    else:
        st.warning("No faculty-name column is selected. Choose one above to enable individual teacher dashboards.")
    if view.empty:
        st.warning("No feedback records were found for that faculty selection."); return
    analysed=sentiment_frame(view,comments); themes=theme_counts(analysed["__comment"])
    means={}
    for c in ratings:
        vals=pd.to_numeric(view[c],errors="coerce").dropna()
        if len(vals): means[c]=vals.mean()
    sent=analysed["__sentiment"].value_counts().reindex(["Positive","Neutral","Negative"],fill_value=0)
    avg=sum(means.values())/len(means) if means else None
    comment_count=int((analysed["__comment"].str.len()>0).sum())
    st.markdown('<div class="section-label">04 · Your analytics</div>',unsafe_allow_html=True)
    st.markdown(f"### {selected_teacher if selected_teacher!='All faculty overview' else 'All faculty'}")
    st.caption(f"Showing only records matching {selected_teacher}. Other faculty feedback is excluded from these metrics and reports." if selected_teacher!="All faculty overview" else "Overview across all faculty represented in the uploaded file.")
    m=st.columns(4,gap="medium"); m[0].metric("Feedback responses",f"{len(view):,}"); m[1].metric("Rating questions",len(means)); m[2].metric("Written comments",f"{comment_count:,}"); m[3].metric("Average rating",f"{avg:.2f} / 5" if avg is not None else "—")
    if not ratings and not comments: st.warning("No rating or comment fields are selected. Review the field selections above.")
    elif not ratings: st.info("No rating columns detected. This view focuses on written comments.")
    elif not comments: st.info("No written-comment columns detected. This view focuses on ratings.")
    t1,t2,t3,t4=st.tabs(["Overview","Rating breakdown","Comments & themes","Data preview"])
    with t1:
        left,right=st.columns(2,gap="large")
        with left:
            st.markdown("#### Average rating by question")
            if means:
                chart=pd.DataFrame({"Question":list(means),"Average rating":list(means.values())}); fig=px.bar(chart,x="Question",y="Average rating",range_y=[0,5],text_auto=".2f")
                fig.update_traces(marker_color="#6558d3",textposition="outside",cliponaxis=False); fig.update_layout(margin=dict(l=10,r=10,t=20,b=75),xaxis_title=None,yaxis_title="Average / 5"); st.plotly_chart(fig,use_container_width=True)
            else: st.info("No rating data available.")
        with right:
            st.markdown("#### Comment sentiment")
            if comments and comment_count:
                sd=sent.rename_axis("Sentiment").reset_index(name="Comments"); fig=px.pie(sd,names="Sentiment",values="Comments",hole=.58,color="Sentiment",color_discrete_map=SENTIMENT_COLORS); fig.update_layout(margin=dict(l=5,r=5,t=20,b=10),legend_title=None); st.plotly_chart(fig,use_container_width=True)
            else: st.info("No written comments available.")
        if subject_choice!="Not available" and selected_teacher=="All faculty overview" and means:
            st.markdown("#### Subject-wise average ratings"); tmp=view.copy()
            for c in ratings: tmp[c]=pd.to_numeric(tmp[c],errors="coerce")
            st.dataframe(tmp.groupby(subject_choice,dropna=True)[ratings].mean().reset_index(),hide_index=True,use_container_width=True)
    with t2:
        if means:
            st.dataframe(pd.DataFrame([{"Rating question":k,"Average score":round(v,2),"Responses":int(pd.to_numeric(view[k],errors="coerce").notna().sum())} for k,v in means.items()]),hide_index=True,use_container_width=True)
            grid=st.columns(2,gap="large")
            for i,c in enumerate(ratings):
                vals=pd.to_numeric(view[c],errors="coerce").dropna()
                if len(vals):
                    dist=vals.value_counts().sort_index().rename_axis("Rating").reset_index(name="Responses"); fig=px.bar(dist,x="Rating",y="Responses",text="Responses",range_x=[.5,5.5]); fig.update_traces(marker_color="#8b80e8"); fig.update_layout(title=f"{c} · response distribution",margin=dict(l=8,r=8,t=45,b=10)); grid[i%2].plotly_chart(fig,use_container_width=True)
        else: st.info("No rating columns selected or detected.")
    with t3:
        if comments and comment_count:
            st.markdown("#### Sentiment split"); sc=st.columns(3)
            for col,label in zip(sc,["Positive","Neutral","Negative"]): col.metric(label,f"{int(sent[label])} · {sent[label]/max(1,comment_count):.0%}")
            if not themes.empty:
                st.markdown("#### Recurring feedback themes"); fig=px.bar(themes,x="Comments mentioning theme",y="Theme",orientation="h",text="Comments mentioning theme"); fig.update_traces(marker_color="#6558d3"); fig.update_layout(yaxis={"categoryorder":"total ascending"},margin=dict(l=8,r=8,t=20,b=10)); st.plotly_chart(fig,use_container_width=True)
            st.markdown("#### Written comments"); v=analysed[analysed["__comment"].str.len()>0][["__sentiment","__comment"]].head(50).rename(columns={"__sentiment":"Sentiment","__comment":"Comment"}); st.dataframe(v,hide_index=True,use_container_width=True)
        else: st.info("No written-comment columns selected or detected.")
    with t4:
        st.caption("Preview of the records included in the current view."); st.dataframe(view.head(100),hide_index=True,use_container_width=True)
    st.markdown('<div class="section-label">05 · Findings and report</div>',unsafe_allow_html=True); st.markdown("### Key findings & suggested actions")
    findings=[]
    if means:
        best=max(means,key=means.get); worst=min(means,key=means.get); findings += [f"Highest-rated area: {best} ({means[best]:.2f}/5).",f"Lowest-rated area: {worst} ({means[worst]:.2f}/5)."]
        if means[worst]<3.5: findings.append(f"Review {worst}: its average score is below 3.5/5.")
    if comments and comment_count:
        pos,neu,neg=(int(sent[k]) for k in ["Positive","Neutral","Negative"]); findings.append(f"Written comments: {pos} positive, {neu} neutral and {neg} negative.")
        if neg>pos: findings.append("Negative comments outnumber positive comments; review recurring concerns before deciding on changes.")
    if not themes.empty:
        top=themes.iloc[0]; findings.append(f"Most frequently detected theme: {top['Theme']} ({int(top['Comments mentioning theme'])} records).")
    if findings:
        for item in findings: st.markdown(f"- {item}")
    else: st.info("Select rating or comment fields to generate findings.")
    summary=" ".join(findings) if findings else "The uploaded file was read, but no rating or comment fields were selected for analysis."
    report_name=selected_teacher if selected_teacher!="All faculty overview" else "All faculty overview"
    pdf=build_pdf(upload.name,view,ratings,comments,analysed,themes,summary)
    st.download_button("Download PDF analysis report",pdf,file_name=f"feedback_analysis_{re.sub(r'[^A-Za-z0-9_-]+','_',report_name)}_{datetime.now():%Y%m%d_%H%M}.pdf",mime="application/pdf",type="primary")


if __name__ == "__main__":
    main()
