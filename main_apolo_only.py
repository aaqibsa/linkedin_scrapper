from fastapi import FastAPI, Request, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime
from agents.apolo_researcher import ApoloResearcherAgent
import asyncio
import re
from dotenv import load_dotenv

# Load .env variables
load_dotenv()

# ---------------------- Pydantic Models ---------------------- #

class CompanyResearch(BaseModel):
        company_name: str
        description: Optional[str] = None
        address: Optional[List[str]] = None
        state: Optional[str] = None
        postal_code: Optional[str] = None
        phone: Optional[List[str]] = None
        country: Optional[str] = None
        email: Optional[str] = None
        locations: Optional[List[str]]=None
        city : Optional[str]=None
        state: Optional[str]=None
        street: Optional[str]=None
        country_operation: Optional[int] = None
        revenue: Optional[float] = None
        employees: Optional[str] = None
        website: Optional[str] = None
        industry_type: Optional[str] = None
        status: str = "completed"

# ---------------------- Core Research Logic ---------------------- #

# Address and email extraction prompt for documentation or future use

async def research_company(company_name: str) -> CompanyResearch:
    try:
        apolo_agent = ApoloResearcherAgent()
        return await apolo_agent.research_company(company_name)
    except Exception as e:
        print(f"[Apollo Research Error] {company_name}: {e}")
        return CompanyResearch(company_name=company_name, status="error")

# ---------------------- Validation ---------------------- #

COMPANY_NAME_REGEX = re.compile(r'^[a-zA-Z0-9.-]+(\.[a-zA-Z]{2,})?$')

def is_valid_company_name(name: str) -> bool:
    return bool(COMPANY_NAME_REGEX.match(name))
