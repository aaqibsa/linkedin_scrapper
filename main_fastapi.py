from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
import asyncio
import json
import os
import sys
from dotenv import load_dotenv

# Import existing modules
from google_linkedin_scraper import GoogleResearcherAgent
from comprehensive_linkedin_scraper import extract_company_data, setup_driver
from agents.apolo_researcher import ApoloResearcherAgent
from main_apolo_only import research_company

# Load environment variables
load_dotenv()

app = FastAPI(
    title="Company Data Scraper API",
    description="A comprehensive API for scraping company data from LinkedIn and Apollo",
    version="1.0.0"
)

# Enable CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Pydantic Models
class CompanyDomainRequest(BaseModel):
    domain: str

class LinkedInURLRequest(BaseModel):
    Linkedin_urls: List[str]

class ApolloRequest(BaseModel):
    company_domain: str

class CompanyDataResponse(BaseModel):
    success: bool
    data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None

class LinkedInURLsResponse(BaseModel):
    success: bool
    urls: Optional[List[str]] = None
    error: Optional[str] = None

# Endpoint 1: Google LinkedIn Scraper
@app.post("/api/URL_scraper", response_model=LinkedInURLsResponse)
async def URLS_scraper(request: CompanyDomainRequest):
    """
    Find LinkedIn company URLs using Google Custom Search API
    """
    try:
        # Initialize Google researcher agent
        agent = GoogleResearcherAgent()
        
        # Search for LinkedIn links
        links = agent.search_linkedin_links(request.domain)
        
        if links:
            return LinkedInURLsResponse(
                success=True,
                urls=links
            )
        else:
            return LinkedInURLsResponse(
                success=True,
                urls=[],
                error="No LinkedIn company links found for the given domain"
            )
            
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error in Google LinkedIn scraper: {str(e)}")

# Endpoint 2:  LinkedIn Scraper
@app.post("/api/linkedin_scraper", response_model=CompanyDataResponse)
async def linkedin_scraper(request: LinkedInURLRequest):
    """
    Extract comprehensive company data from LinkedIn URLs
    """
    try:
        results = []
        driver = None
        
        try:
            # Setup driver once for all URLs
            driver = setup_driver()
            
            for url in request.Linkedin_urls:
                try:
                    # Extract company data
                    company_data = extract_company_data(driver, url)
                    
                    if company_data:
                        results.append({
                            "url": url,
                            "data": company_data,
                            "status": "success"
                        })
                    else:
                        results.append({
                            "url": url,
                            "data": None,
                            "status": "failed",
                            "error": "No data extracted"
                        })
                        
                except Exception as e:
                    results.append({
                        "url": url,
                        "data": None,
                        "status": "error",
                        "error": str(e)
                    })
                    
        finally:
            # Always close the driver
            if driver:
                driver.quit()
        
        return CompanyDataResponse(
            success=True,
            data={
                "total_urls": len(request.Linkedin_urls),
                "successful_extractions": len([r for r in results if r["status"] == "success"]),
                "failed_extractions": len([r for r in results if r["status"] != "success"]),
                "results": results
            }
        )
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error in comprehensive LinkedIn scraper: {str(e)}")

# Endpoint 3: Apollo Scraper
@app.post("/api/apollo-scraper", response_model=CompanyDataResponse)
async def apollo_scraper(request: ApolloRequest):
    """
    Extract company data using Apollo API
    """
    try:
        # Use the existing research_company function
        result = await research_company(request.company_domain)
        
        if result.status == "completed":
            return CompanyDataResponse(
                success=True,
                data=result.dict()
            )
        else:
            return CompanyDataResponse(
                success=False,
                error=f"Failed to research company: {result.status}"
            )
            
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error in Apollo scraper: {str(e)}")


# Root endpoint
@app.get("/")
async def root():
    return {
        "message": "Company Data Scraper API",
        "version": "1.0.0",
        "endpoints": {
            "google_linkedin_scraper": "/api/google-linkedin-scraper",
            "comprehensive_linkedin_scraper": "/api/comprehensive-linkedin-scraper", 
            "apollo_scraper": "/api/apollo-scraper"
        }
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000) 