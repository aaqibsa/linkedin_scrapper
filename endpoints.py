from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, HttpUrl
from typing import Optional, List, Dict
from datetime import datetime
import uvicorn

# Import the scraping function from main.py
from linkedin_mainn import scrape_company_details

app = FastAPI(title="LinkedIn Company Scraper API", version="1.0.0")

# Enable CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Pydantic Models
class CompanyRequest(BaseModel):
    linkedin_url: HttpUrl

class Employee(BaseModel):
    name: Optional[str] = None
    title: Optional[str] = None
    profile_url: Optional[str] = None

class CompanyDetails(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    followers: Optional[int] = None
    associated_members: Optional[int] = None
    about_us: Optional[str] = None
    employees: Optional[List[Employee]] = None
    specialties: Optional[List[str]] = None
    website: Optional[str] = None
    industry: Optional[str] = None
    company_size: Optional[str] = None
    headquarters: Optional[str] = None
    founded: Optional[str] = None
    locations: Optional[List[str]] = None
    scraped_at: Optional[datetime] = None

# API Endpoints
@app.post("/scrape-company", response_model=CompanyDetails)
async def scrape_company(request: CompanyRequest):
    """Scrape company details from LinkedIn URL"""
    try:
        company_details = await scrape_company_details(str(request.linkedin_url))
        return company_details
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
