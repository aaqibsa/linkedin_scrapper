# Company Data Scraper

## Overview

Company Data Scraper is a comprehensive toolset and API for extracting structured company information from LinkedIn and Apollo.io. It provides both command-line utilities and a FastAPI-based web API for automating the discovery and extraction of company data, including company profiles, contact details, employee counts, revenue, and more.

The project is designed for researchers, sales teams, and data professionals who need to gather reliable company information at scale.

---

## Features

- Google LinkedIn Scraper: Finds LinkedIn company URLs using the Google Custom Search API.
-  LinkedIn Scraper: Extracts all available company information from LinkedIn company pages using Playwright.
- Apollo Scraper: Extracts structured company profiles from Apollo.io, following strict data extraction rules for accuracy.
- REST API: Exposes all scraping functionality via a FastAPI web server.
- Command-Line Utilities: Each scraper can also be run as a standalone script.

---

## Directory Structure

```
agents/
  apolo_researcher.py      # Apollo.io company profile extraction agent
google_linkedin_scraper.py # Finds LinkedIn URLs via Google Custom Search
linkedin_mainn.py         # LinkedIn company data scraper (Playwright)
main_apolo_only.py        # Standalone Apollo scraper logic
main.py                   # FastAPI server exposing all scrapers as API endpoints
requirements.txt          # Python dependencies
```

---

## Installation


. Install dependencies:
   ```
   pip install -r requirements.txt
   ```

. Set up environment variables:

   Create a `.env` file in the project root with the following variables:
   ```
   GOOGLE_API_KEY=your_google_api_key
   GOOGLE_CSE_ID=your_google_cse_id
   OPENAI_API_KEY=.......
   ```

   For Apollo.io scraping, ensure you have any required credentials or cookies set up as needed by your implementation.

---

## Usage

### 1. FastAPI Web Server

Start the API server:
```
python main.py
```

The API will be available at `http://localhost:8000/`.

#### API Endpoints

- POST `/api/URL_scraper`  
  Find LinkedIn company URLs using Google Custom Search.  
  Request Body:  
  ```json
  { "domain": "example.com" }
  ```
  Response:  
  ```json
  { "success": true, "urls": ["https://linkedin.com/company/example"] }
  ```

- POST `/api/linkedin_scraper`  
  Extract company data from LinkedIn URLs.  
  Request Body:  
  ```json
  { "Linkedin_urls": ["https://linkedin.com/company/example"] }
  ```
  Response:  
  ```json
  { "success": true, "data": { ...company info... } }
  ```

- POST `/api/apollo-scraper`  
  Extract company data from Apollo.io by domain.  
  Request Body:  
  ```json
  { "company_domain": "example.com" }
  ```
  Response:  
  ```json
  { "success": true, "data": { ...company info... } }
  ```

---

### 2. Command-Line Utilities

- Google LinkedIn Scraper:
  ```
  python google_linkedin_scraper.py
  ```
  Enter the company domain when prompted.

- Comprehensive LinkedIn Scraper:
  ```
  python comprehensive_linkedin_scraper.py
  ```
  Enter the LinkedIn company URL when prompted.

- Apollo Scraper:
  ```
  python main_apolo_only.py
  ```
  Enter the company name when prompted.

---

## Data Extraction Rules

The Apollo scraper follows strict rules for extracting and formatting company data, including:
- Only visible, verifiable data is returned.
- Email is constructed from the primary domain.
- Employee counts, revenue, and other fields are never estimated or generated.
- All address components are combined and formatted.
- "N/A" is returned for any missing or unverifiable data.

---

## Dependencies

See `requirements.txt` for the full list. Key dependencies include:
-fastapi==0.116.1
uvicorn==0.35.0
pydantic==2.11.7
python-dotenv==1.1.1
requests==2.32.4
httpx==0.28.1
crewai==0.157.0
python-multipart==0.0.20
playwright==1.54.0

---

## Notes

- For LinkedIn scraping, Chrome and ChromeDriver are required.
- Google Custom Search API requires an API key and a custom search engine ID.
- Apollo.io scraping may require authentication or cookies, depending on your implementation.

