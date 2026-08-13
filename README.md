# Data Analytics Automation Platform

A browser-based web application that lets you upload structured data files (CSV, Excel) and automatically generates interactive dashboards — no manual configuration required.

## Features

- **File Upload** — drag-and-drop or click-to-upload for CSV, XLSX, XLS (up to 100 MB)
- **Data Preview** — view the first 50 rows before generating charts
- **Auto Dashboard** — pandas-powered column type detection auto-selects bar, line, or pie charts
- **Chart Toggle** — switch any chart between bar / line / pie without re-uploading
- **Google Sheets** — OAuth 2.0 import (up to 100k rows) and export
- **AWS S3** — pull CSV/Excel from S3, push processed data back
- **Session Isolation** — each browser session is fully isolated; clearing wipes all temp files

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Backend | Python, FastAPI, uvicorn |
| Data | pandas, openpyxl, xlrd |
| Google | google-api-python-client, google-auth-oauthlib |
| AWS | boto3 |
| Frontend | Vanilla HTML/CSS/JS, Chart.js (CDN) |
| Sessions | In-memory UUID dict (Redis-ready) |

## Project Structure

```
├── main.py                  # FastAPI entry point
├── requirements.txt
├── .env.example             # Environment variable template
├── middleware/
│   └── error_handler.py     # Global error → structured JSON
├── routers/
│   ├── session.py
│   ├── upload.py
│   ├── dashboard.py
│   ├── sheets.py
│   └── s3.py
├── services/
│   ├── models.py            # Pydantic schemas
│   ├── session_manager.py
│   ├── file_upload.py
│   ├── chart_engine.py
│   ├── gsheets_connector.py
│   └── s3_connector.py
└── static/
    ├── index.html
    ├── styles.css
    └── app.js
```

## Quick Start

### 1. Clone and install

```bash
git clone https://github.com/Fakude/Data-analytics-Automation-.git
cd Data-analytics-Automation-
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
# Edit .env and fill in your credentials
```

### 3. Run

```bash
uvicorn main:app --reload --port 8000
```

Open **http://localhost:8000** in your browser.  
API docs are at **http://localhost:8000/api/docs**.

## Environment Variables

| Variable | Required | Description |
|----------|----------|-------------|
| `GOOGLE_CLIENT_ID` | For Sheets | OAuth 2.0 client ID from Google Cloud Console |
| `GOOGLE_CLIENT_SECRET` | For Sheets | OAuth 2.0 client secret |
| `GOOGLE_REDIRECT_URI` | For Sheets | Must match your OAuth consent screen (e.g. `http://localhost:8000/api/sheets/oauth/callback`) |
| `APP_SECRET_KEY` | Optional | Random secret for future signing use |
| `MAX_UPLOAD_SIZE_MB` | Optional | Default: `100` |
| `SESSION_TTL_SECONDS` | Optional | Default: `3600` |

## Google Sheets Setup

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a project → Enable **Google Sheets API**
3. Create **OAuth 2.0 Web Client** credentials
4. Add `http://localhost:8000/api/sheets/oauth/callback` as an authorised redirect URI
5. Copy Client ID and Secret into `.env`

## AWS S3 Setup

No server-side config needed. Enter your Access Key ID, Secret Access Key, bucket, and object key directly in the S3 tab of the UI.

Minimum IAM permissions required:
```json
{
  "Effect": "Allow",
  "Action": ["s3:GetObject", "s3:PutObject"],
  "Resource": "arn:aws:s3:::your-bucket/*"
}
```

## License

MIT
