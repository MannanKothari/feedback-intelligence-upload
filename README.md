# Feedback Intelligence

Teacher-facing feedback analysis app for Excel and text-based PDF exports from a college feedback portal.

## Run locally

1. Install Python 3.10 or newer.
2. Open a terminal in this project folder.
3. Create and activate a virtual environment (optional but recommended):
   - Windows: `py -m venv .venv` then `.venv\\Scripts\\activate`
4. Install dependencies: `pip install -r requirements.txt`
5. Start the app: `streamlit run app.py`
6. Open the local URL printed by Streamlit (usually http://localhost:8501).

## How to use

- Upload one `.xlsx`, `.xls`, or `.pdf` file at a time.
- Review the automatically detected rating and comment fields under **Review detected fields**. You can correct the selections if the portal uses unusual headings.
- Explore the Overview, Ratings, Comments & themes, and Data preview tabs.
- Download the PDF analysis report.

## File support and limitations

- Excel workbooks: non-empty sheets are combined for analysis.
- PDFs: embedded text and detectable tables are extracted.
- Scanned/image-only PDFs are not OCR-processed in this version. Export the portal data to Excel or upload a text-based PDF instead.
- Rating averages assume a 1–5 scale. The app does not invent missing values or conclusions.
- Sentiment uses the offline VADER model; recurring themes use keyword matching. Recommendations are simple data-based prompts, not generative-AI output.
- Uploaded files are processed in the current Streamlit session; the app does not save them to a permanent database.

## Deploy on Streamlit Community Cloud

1. Push `app.py`, `requirements.txt`, and `README.md` to your GitHub repository.
2. In Streamlit Community Cloud, deploy the repository's `main` branch with `app.py` as the main file, or reboot the existing app after pushing changes.
3. Streamlit Cloud installs packages listed in `requirements.txt` automatically.
