from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel,HttpUrl
from typing import Optional, List, Dict, Any
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, HttpUrl
from typing import Optional, List
import os
from utils import map_location_to_known_state
from known_states import KNOWN_STATES
from utils import map_location_to_known_city
from known_cities import KNOWN_CITIES
from utils import map_location_to_known_country
from known_countries import KNOWN_COUNTRIES
from linkedin_mainn import (
    # Core scraping functions
    scrape_company_details,
    
    # Data models
    CompanyDetails,
    AddressDetails,
    Employee,
    CompanyRequest,
)


from dotenv import load_dotenv
from datetime import datetime
import uvicorn



# Import existing modules
from google_linkedin_scraper import GoogleResearcherAgent

from main_apolo_only import research_company

# Load environment variables
load_dotenv()

app = FastAPI(
    title="Company Data Scraper",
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

class CompanyRequest(BaseModel):
    linkedin_url: HttpUrl


class AddressRequest(BaseModel):
    linkedin_url: HttpUrl

class IndustryClassificationRequest(BaseModel):
    description: str
    about_us: Optional[str] = None
    specialties: Optional[List[str]] = None

# Response Models
class IndustryClassificationResponse(BaseModel):
    industry: str
    confidence: str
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
    specialties: Optional[List[str]] = None
    website: Optional[str] = None
    industry: Optional[str] = None
    industry_type: Optional[str] = None
    company_size: Optional[str] = None
    headquarters: Optional[str] = None
    founded: Optional[str] = None
    locations: Optional[List[str]] = None
    unique_countries_count: Optional[int] = None
    address: Optional[AddressDetails] = None
    scraped_at: Optional[datetime] = None

class AddressDetails(BaseModel):
    full_address: Optional[str] = None
    street: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None

# Endpoint 1: Google LinkedIn Scraper
@app.post("/api/fetch_linkedin_urls", response_model=LinkedInURLsResponse)
async def fetch_linkedin_urls(request: CompanyDomainRequest):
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
@app.post("/scrape-company", response_model=CompanyDetails)
async def scrape_company(request: CompanyRequest):
    """Scrape company details from LinkedIn URL"""
    try:
        company_details = await scrape_company_details(str(request.linkedin_url))
        return company_details
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error scraping company details: {str(e)}")

# Endpoint 3: Apollo Scraper
@app.post("/api/apollo-search", response_model=CompanyDataResponse)
async def get_company_data_using_apollo(request: ApolloRequest):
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

        
class Address(BaseModel):
    address_input: str
    street: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None
@app.post("/extract_address/", response_model=Address)
async def extract_address(address_input: str):
    location = address_input
    
    # Initialize extracted components
    extracted_city = None
    extracted_state = None
    extracted_country = None
    street_parts = [] # To store parts of the address not identified as city, state, or country

    # Try to extract country
    extracted_country = map_location_to_known_country(location, KNOWN_COUNTRIES)

    # Try to extract state
    extracted_state = map_location_to_known_state(location, KNOWN_STATES)

    # Try to extract city
    extracted_city = map_location_to_known_city(location, KNOWN_CITIES)

    # Simple approach for street - consider anything not identified as city, state, or country as street.
    # This is a very basic implementation and might need refinement for complex addresses.
    address_parts = [part.strip() for part in location.split(',')]
    for part in address_parts:
        is_city_or_state_or_country = False
        if extracted_city and extracted_city.lower() in part.lower():
            is_city_or_state_or_country = True
        if extracted_state and extracted_state.lower() in part.lower():
            is_city_or_state_or_country = True
        if extracted_country and (extracted_country.lower() in part.lower() or any(code.lower() == part.lower() for code in KNOWN_COUNTRIES if KNOWN_COUNTRIES[code] == extracted_country)):
            is_city_or_state_or_country = True
        
        if not is_city_or_state_or_country:
            street_parts.append(part)
    
    extracted_street = ", ".join(street_parts).strip() if street_parts else None

    return Address(
        address_input=address_input,
        street=extracted_street,
        city=extracted_city,
        state=extracted_state,
        country=extracted_country
    )


# Root endpoint
@app.get("/")
async def root():
    return {
        "message": "Company Data Searcher ",
        "version": "1.0.0"
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000) 
