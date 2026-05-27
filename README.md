# Job Application Agent

An AI-powered job application assistant that helps you find, analyze, and apply to jobs more effectively. It automatically tailors your CV for each role and optimizes it for ATS (Applicant Tracking Systems).

## Features

- **Job Analysis**: Analyzes job descriptions against your CV and profile to calculate match scores
- **CV Tailoring**: Automatically tailors your CV for each specific role (without fabricating information)
- **ATS Optimization**: Optimizes your tailored CV for Applicant Tracking Systems
- **PDF Export**: Generate professional PDF versions of your CVs
- **Kanban Dashboard**: Track your applications across stages (New, Reviewed, Applied, Interview, Rejected)
- **Multiple Job Sources**: 
  - Manual URL submission (LinkedIn, Indeed, Greenhouse, etc.)
  - Career page scanning for target companies
  - SerpAPI job search (optional)

## Prerequisites

### Required

- **Python 3.10+**
- **Claude Code**: This application uses Claude Code CLI for AI capabilities
  - Download from [claude.ai/download](https://claude.ai/download)
  - Requires Claude Pro or Max subscription
  - Run `claude --version` to verify installation

### Optional

- **SerpAPI Key**: For automated job searching ([serpapi.com](https://serpapi.com))
- **WeasyPrint dependencies**: For PDF generation
  - macOS: `brew install pango glib`
  - Linux: `apt-get install libpango-1.0-0 libglib2.0-0`

## Quick Start

### 1. Clone and run setup

```bash
git clone https://github.com/yourusername/job-application-agent.git
cd job-application-agent
./setup.sh
```

The setup script will:
- Install system dependencies for PDF generation (pango, glib via Homebrew/apt)
- Create a Python virtual environment
- Install Python dependencies
- Copy example configuration files

### 2. Configure your profile

```bash
# Edit your CV (required)
nano cv/base_cv.md

# Edit your candidate profile (required)
nano config/candidate_profile.yaml

# (Optional) Add SerpAPI key for automated job search
nano .env
```

### 3. Start the application

```bash
source venv/bin/activate

# On macOS:
DYLD_LIBRARY_PATH="/opt/homebrew/lib" python3 -m uvicorn src.main:app --port 8080

# On Linux:
python3 -m uvicorn src.main:app --port 8080
```

### 4. Open in browser

Go to [http://localhost:8080](http://localhost:8080)

Visit [http://localhost:8080/settings](http://localhost:8080/settings) to verify all components are configured correctly.

### Manual Setup (Alternative)

If you prefer manual setup or the script doesn't work for your system:

<details>
<summary>Click to expand manual setup instructions</summary>

```bash
# Install system dependencies (for PDF generation)
# macOS:
brew install pango glib

# Linux (Debian/Ubuntu):
sudo apt-get install libpango-1.0-0 libpangocairo-1.0-0 libglib2.0-0

# Create virtual environment
python3 -m venv venv
source venv/bin/activate

# Install Python dependencies
pip install -r requirements.txt

# Copy configuration files
cp .env.example .env
cp cv/example_cv.md cv/base_cv.md
cp config/candidate_profile.example.yaml config/candidate_profile.yaml
```

</details>

## Configuration Files

### `cv/base_cv.md`

Your base CV in Markdown format. The AI will use this as the source of truth and never fabricate information - it only rephrases and reorganizes existing content.

### `config/candidate_profile.yaml`

Your career profile including:
- Professional summary and key strengths
- Target roles and levels
- Company preferences (what to seek vs. avoid)
- Deal breakers (auto-skip roles that match)

### `config/search_profiles.yaml`

Job search configuration:
- Search queries to use
- Locations to search
- Filters (minimum match score, exclude companies, max age)

### `config/target_companies.yaml`

Companies to directly scan career pages for (bypasses SerpAPI).

## Usage

### Adding Jobs Manually

1. Find a job listing on LinkedIn, Indeed, Greenhouse, or any job board
2. Copy the URL
3. Paste it in the "Submit URL" field on the dashboard
4. The agent will scrape, analyze, and (if match score is high enough) generate a tailored CV

### Running Job Search Pipeline

Click "Run Pipeline" to search for jobs using SerpAPI (requires API key) and process them automatically.

### Scanning Career Pages

Click "Scan Career Pages" to check your target companies' career pages for new roles. This doesn't use SerpAPI and is free.

### Exporting CVs

1. Click on a job card to open details
2. Go to "Tailored CV" or "ATS Optimized" tab
3. Click "Export PDF"

## Project Structure

```
job-application-agent/
├── cv/
│   └── base_cv.md           # Your CV (create from example)
├── config/
│   ├── candidate_profile.yaml  # Your profile (create from example)
│   ├── search_profiles.yaml    # Search configuration
│   ├── target_companies.yaml   # Career page targets
│   └── settings.py             # App settings
├── data/
│   ├── jobs.json              # Your job applications (auto-created)
│   └── cvs/                   # Generated PDFs (auto-created)
├── src/
│   ├── agents/                # AI agents for different tasks
│   ├── models/                # Data models
│   ├── storage/               # Local storage handling
│   ├── static/                # Web UI files
│   ├── utils/                 # Utilities (Claude client, PDF, etc.)
│   ├── main.py                # FastAPI application
│   └── pipeline.py            # Job processing pipeline
├── .env                       # Environment variables (create from example)
├── .env.example               # Example environment file
└── requirements.txt           # Python dependencies
```

## Security Notes

- Your CV and job data are stored locally - nothing is sent to external servers except:
  - Claude Code (for AI analysis) - uses your local Claude Code subscription
  - SerpAPI (for job search) - only if you configure it
  - Job board websites (when scraping job URLs you submit)
- Set `APP_PASSWORD` in `.env` to protect the web UI
- The `.gitignore` is configured to exclude personal data files

## Troubleshooting

### Claude Code not found

Make sure Claude Code is installed and in your PATH:
```bash
claude --version
```

If not found, download from [claude.ai/download](https://claude.ai/download) and ensure the CLI is accessible.

### PDF export fails

Run the setup script to install system dependencies:
```bash
./setup.sh
```

Or install manually:
```bash
# macOS
brew install pango glib

# Linux (Debian/Ubuntu)
sudo apt-get install libpango-1.0-0 libpangocairo-1.0-0 libglib2.0-0
```

Then restart the server with the library path (macOS only):
```bash
DYLD_LIBRARY_PATH="/opt/homebrew/lib" python3 -m uvicorn src.main:app --port 8080
```

### Job scraping fails

Some job sites block automated scraping. Try:
- Using a different job board URL for the same role
- Waiting a few minutes and retrying
- Checking if the site requires login

## License

MIT License - see LICENSE file for details.

## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.
