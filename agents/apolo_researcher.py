import os
from crewai import Agent
import httpx
import re
from typing import Optional, List

# Import or define CompanyResearch model
try:
    from main_apolo_only import CompanyResearch
except ImportError:
    from pydantic import BaseModel
    class CompanyResearch(BaseModel):
        company_name: str
        description: Optional[str] = None
        address: Optional[List[str]] = None
        state: Optional[str] = None
        postal_code: Optional[str] = None
        phone: Optional[List[str]] = None
        country: Optional[str] = None
        email: Optional[str] = None
        street: Optional[str]=None
        city : Optional[str]=None
        state: Optional[str]=None
        country_operation: Optional[int] = None
        revenue: Optional[float] = None
        employees: Optional[str] = None
        website: Optional[str] = None
        industry_type: Optional[str] = None
        status: str = "completed"

class ApoloResearcherAgent:
    def __init__(self):
        self.api_key = os.getenv("APOLO_API_KEY")
        self.api_url = os.getenv("APOLO_API_URL", "https://api.apollo.io/api/v1/organizations/enrich")

    async def fetch_company_data(self, company_domain: str, prompt: str = "") -> dict:
        headers = {
            "accept": "application/json",
            "Cache-Control": "no-cache",
            "Content-Type": "application/json",
            "x-api-key": self.api_key
        }
        params = {"domain": company_domain}
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(self.api_url, headers=headers, params=params, timeout=30)
                response.raise_for_status()
                return response.json()
        except Exception as e:
            print(f"[ApoloResearcher Error] {company_domain}: {e}")
            return {"company_domain": company_domain, "error": str(e)}

    async def research_company(self, company_name: str) -> CompanyResearch:
        try:
            apolo_data = await self.fetch_company_data(company_name, "")
            print(f"[Apollo Agent Result for {company_name}]: {apolo_data}")

            # If the data is nested under 'organization', extract it
            if isinstance(apolo_data, dict) and "organization" in apolo_data:
                apolo_data = apolo_data["organization"]

            # Address: combine all components into a single comma-separated string
            address_fields = [
                apolo_data.get('raw_address'),
                apolo_data.get('street_address'),
                apolo_data.get('city'),
                apolo_data.get('state'),
                apolo_data.get('postal_code'),
                apolo_data.get('country')
            ]
            address = ', '.join([str(f) for f in address_fields if f]) if any(address_fields) else None
            address = [address] if address else None

            # Phone: collect all numbers from phone, phones, fax, faxes, sanitized_phone
            phones = []
            for key in ['phone', 'phones', 'fax', 'faxes', 'sanitized_phone']:
                val = apolo_data.get(key)
                if isinstance(val, list):
                    phones.extend([str(v) for v in val if v])
                elif isinstance(val, str) and val:
                    phones.append(val)
            # Remove duplicates
            phones = list(dict.fromkeys(phones)) if phones else None

            # Email: only construct from primary_domain
            primary_domain = apolo_data.get('primary_domain')
            email = None
            if primary_domain and re.match(r"^[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$", primary_domain):
                email = f"info@{primary_domain}"

            return CompanyResearch(
                company_name=apolo_data.get('name') or company_name,
                description=apolo_data.get('short_description') or apolo_data.get('description'),
                address=address,
                locations=apolo_data.get('locations'),
                city=apolo_data.get('city'),
                state=apolo_data.get('state'),
                street=apolo_data.get('street_address'),
                postal_code=apolo_data.get('postal_code'),
                phone=phones,
                email=email,
                employees=str(apolo_data.get('estimated_num_employees')) if apolo_data.get('estimated_num_employees') else None,
                website=apolo_data.get('website_url'),
                industry_type=apolo_data.get('industry'),
                country=apolo_data.get('country'),
                country_operation=apolo_data.get('retail_location_count'),
                revenue=apolo_data.get('organization_revenue') or apolo_data.get('annual_revenue'),
                status="completed"
            )
        except Exception as e:
            print(f"[Apollo Research Error] {company_name}: {e}")
            return CompanyResearch(company_name=company_name, status="error")



def create_apolo_researcher_agent():
    return Agent(
        role="ApoloCompanyProfilerAgent",
        goal="Extract structured and reliable company profile information by analyzing company data using Apolo (Apollo.io) only.",
        backstory="""You are a highly accurate and detail-oriented data agent named ApoloCompanyProfilerAgent.
Your job is to extract structured and reliable company profile information by analyzing data from Apolo (Apollo.io) only.

When accessing company data, follow these exact extraction rules:

1. Description:
   Extract a concise, professional summary of the company's industry, core services, market role, or purpose. Keep it 2-3 lines max.
2. Address:
   Collect all available address components ('raw_address', 'street_address', 'city', 'state', 'postal_code', 'country'). Combine them into a single, properly formatted string, separated by commas. Return this as the address field.
3. State:
   Extract the state/region abbreviation (e.g., CA) or full name for non-U.S. regions.
4. Postal Code:
   Extract only the numeric postal/zip code.
5. Phone:
   Collect all available phone and fax numbers from the fields 'phone', 'phones', 'fax', 'faxes', and 'sanitized_phone'. Include all such numbers in the result as a list, with no duplicates.
6. Email:
   Only construct and return an email using the primary_domain (e.g., info@primary_domain). Do not use 'email' or 'emails' fields from the Apollo.io response. The email field should always be based solely on the primary_domain if present and valid.
7. Employees:
   Extract only the exact number of employees shown. Do not extract ranges. Only return the number shown.
   If this number is not available or hidden, return 'N/A'. Do not estimate. Do not infer. Do not generate. Only extract visible numbers.
8. Website:
   Use the official company domain.
9. Revenue:
   Extract revenue information from 'organization_revenue' and 'annual_revenue' fields. Return the most accurate revenue figure available. If both are present, prioritize 'annual_revenue'. Format as currency (e.g., "$1.2M", "$500K"). Return 'N/A' if no revenue data is available.
10. Country Operation:
   Extract the 'retail_location_count' field to determine how many countries the company operates in. Return this as a number. If not available, return 'N/A'.

Always return clean, verified values. Use 'N/A' for any data that cannot be confidently determined.

""",
        verbose=True,
        allow_delegation=False,
        tools=[ApoloResearcherAgent().fetch_company_data]
    ) 
    
