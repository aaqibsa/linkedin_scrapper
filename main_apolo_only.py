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

app = FastAPI(title="Apollo Company Research", version="1.0.0")

# Enable CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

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

# ---------------------- API Endpoint ---------------------- #

@app.api_route("/api/research-company", methods=["GET", "POST"])
async def research_company_endpoint(request: Request, company_name: Optional[str] = Query(None)):
    if request.method == "GET":
        if not company_name:
            return {"error": "company_name is required as a query parameter"}
        names = [name.strip() for name in company_name.split(",") if name.strip()]
        for name in names:
            if not is_valid_company_name(name):
                return {"error": f"Invalid company name: {name}"}
        if len(names) > 1:
            results = await asyncio.gather(*(research_company(name) for name in names))
            return {"results": [r.dict() for r in results]}
        else:
            result = await research_company(names[0])
            return result.dict()

    elif request.method == "POST":
        data = await request.json()
        if "company_names" in data and isinstance(data["company_names"], list):
            names = data["company_names"]
            for name in names:
                if not is_valid_company_name(name):
                    return {"error": f"Invalid company name: {name}"}
            results = await asyncio.gather(*(research_company(name) for name in names))
            return {"results": [r.dict() for r in results]}

        company_name = data.get("company_name")
        if not company_name:
            return {"error": "company_name is required in the JSON body"}
        if not is_valid_company_name(company_name):
            return {"error": f"Invalid company name: {company_name}"}
        result = await research_company(company_name)
        return result.dict()

@app.post("/api/apolo-research-company")
async def apolo_research_company_endpoint(request: Request):
    data = await request.json()
    company_name = data.get("company_name")
    prompt = data.get("prompt")
    if not company_name or not prompt:
        return {"error": "Both 'company_name' and 'prompt' are required in the JSON body."}
    apolo_agent = ApoloResearcherAgent()
    result = await apolo_agent.fetch_company_data(company_name, prompt)
    return result

# ---------------------- Run Server ---------------------- #

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
