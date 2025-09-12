from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, HttpUrl
from typing import Optional, List, Dict, Any
import re
from playwright.async_api import async_playwright
import json
from datetime import datetime
import os
import builtins as _builtins
from utils import map_location_to_known_state
from known_states import KNOWN_STATES
from utils import map_location_to_known_country
from known_countries import KNOWN_COUNTRIES
from utils import map_location_to_known_city
from known_cities import KNOWN_CITIES

# Enable quiet mode by default; set DEBUG_SCRAPER=1 to see debug logs
DEBUG = os.getenv('DEBUG_SCRAPER', '1') == '1'

def print(*args, **kwargs):  # type: ignore[override]
    if DEBUG:
        _builtins.print(*args, **kwargs)


async def apply_network_optimizations(context):
    """Block non-essential resources to speed up page loads."""
    try:
        # Reduce default timeouts to fail fast on missing elements
        context.set_default_timeout(20000)

        async def route_handler(route):
            try:
                request = route.request
                resource_type = request.resource_type
                url = request.url

                # Block heavy or non-essential assets
                if resource_type in {"image", "media", "font", "stylesheet"}:
                    return await route.abort()

                # Block common analytics/ads/tracking
                block_hosts = [
                    'doubleclick.net', 'googletagmanager.com', 'google-analytics.com',
                    'facebook.net', 'adsystem.com', 'adservice.google.com',
                    'snap.licdn.com', 'bat.bing.com'
                ]
                if any(host in url for host in block_hosts):
                    return await route.abort()

                return await route.continue_()
            except Exception:
                # If anything goes wrong, allow the request to proceed
                try:
                    return await route.continue_()
                except Exception:
                    return

        await context.route("**/*", route_handler)
    except Exception:
        pass

app = FastAPI(title="LinkedIn Company Scraper API", version="1.0.0")

# Enable CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Helper to extract an integer from mixed text like "View all 1,203 employees" or "17.2K followers"
def extract_int_from_text(text: Optional[str]) -> Optional[int]:
    if not text:
        return None
    # Prefer plain integers with commas: pick the last occurrence
    numeric_groups = re.findall(r"(\d[\d,]*)", text)
    if numeric_groups:
        try:
            return int(numeric_groups[-1].replace(",", ""))
        except ValueError:
            pass
    # Handle compact notations like 1.2K, 3M
    compact_match = re.search(r"(\d+(?:\.\d+)?)\s*([KM])", text, flags=re.IGNORECASE)
    if compact_match:
        value = float(compact_match.group(1))
        suffix = compact_match.group(2).upper()
        multiplier = 1_000 if suffix == "K" else 1_000_000
        return int(value * multiplier)
    return None

# Helper to clean field labels from extracted text
def clean_field_text(text: Optional[str]) -> Optional[str]:
    if not text:
        return None
    
    # Common field labels to remove
    field_labels = [
        'industry', 'company size', 'headquarters', 'founded', 'website',
        'specialties', 'locations', 'about us', 'description'
    ]
    
    # Remove field labels (case insensitive)
    cleaned_text = text.strip()
    for label in field_labels:
        if cleaned_text.lower().startswith(label.lower()):
            # Remove the label and any following separators (newlines, colons, etc.)
            cleaned_text = re.sub(f'^{label}[\n:]*', '', cleaned_text, flags=re.IGNORECASE)
            break
    
    return cleaned_text.strip()

def map_industry_to_type(industry: str) -> str:
    """
    Map LinkedIn industry field directly to PCP industry type categories
    
    Args:
        industry: The industry field from LinkedIn (e.g., "Restaurants")
        
    Returns:
        str: Mapped PCP industry type or 'General' if no mapping found
    """
    if not industry or not isinstance(industry, str):
        return "General"
    
    industry = industry.strip().lower()
    
    # Direct industry mapping to PCP categories
    industry_mapping = {
        # Tourism and Hotel and Catering
        "restaurants": "Tourism and Hotel and Catering",
        "food and beverage services": "Tourism and Hotel and Catering",
        "food service": "Tourism and Hotel and Catering",
        "hospitality": "Tourism and Hotel and Catering",
        "hotels": "Tourism and Hotel and Catering",
        "travel": "Tourism and Hotel and Catering",
        "tourism": "Tourism and Hotel and Catering",
        "airlines": "Tourism and Hotel and Catering",
        "leisure": "Tourism and Hotel and Catering",
        "entertainment": "Tourism and Hotel and Catering",
        
        # Business and Marketing
        "real estate": "Business and Marketing",
        "commercial real estate": "Business and Marketing",
        "property management": "Business and Marketing",
        "marketing and advertising": "Business and Marketing",
        "management consulting": "Business and Marketing",
        "business services": "Business and Marketing",
        "human resources": "Business and Marketing",
        "staffing and recruiting": "Business and Marketing",
        "outsourcing/offshoring": "Business and Marketing",
        "public relations": "Business and Marketing",
        "market research": "Business and Marketing",
        "executive office": "Business and Marketing",
        
        # Software and IT
        "software development": "Software and IT",
        "information technology and services": "Software and IT",
        "computer software": "Software and IT",
        "it services": "Software and IT",
        "technology": "Software and IT",
        "internet": "Software and IT",
        "computer & network security": "Software and IT",
        "computer networking": "Software and IT",
        "information services": "Software and IT",
        
        # Telecommunications
        "telecommunications": "Telecommunications",
        "wireless": "Telecommunications",
        
        # Medical and Healthcare
        "hospital & health care": "Medical and Healthcare",
        "medical devices": "Medical and Healthcare",
        "pharmaceuticals": "Medical and Healthcare",
        "biotechnology": "Medical and Healthcare",
        "health, wellness and fitness": "Medical and Healthcare",
        "medical practice": "Medical and Healthcare",
        "veterinary": "Medical and Healthcare",
        "mental health care": "Medical and Healthcare",
        
        # Finance and Banking and Insurance
        "banking": "Finance and Banking and Insurance",
        "financial services": "Finance and Banking and Insurance",
        "insurance": "Finance and Banking and Insurance",
        "investment banking": "Finance and Banking and Insurance",
        "venture capital & private equity": "Finance and Banking and Insurance",
        "investment management": "Finance and Banking and Insurance",
        "accounting": "Finance and Banking and Insurance",
        "capital markets": "Finance and Banking and Insurance",
        
        # Automotive
        "automotive": "Automotive",
        "motor vehicle manufacturing": "Automotive",
        
        # Energy and Environment
        "oil & energy": "Energy and Environment",
        "renewables & environment": "Energy and Environment",
        "utilities": "Energy and Environment",
        "mining & metals": "Energy and Environment",
        "environmental services": "Energy and Environment",
        
        # Technical and Engineering
        "engineering": "Technical and Engineering",
        "construction": "Technical and Engineering",
        "architecture & planning": "Technical and Engineering",
        "civil engineering": "Technical and Engineering",
        "mechanical or industrial engineering": "Technical and Engineering",
        "electrical/electronic manufacturing": "Technical and Engineering",
        
        # Electronics and Home Appliance
        "consumer electronics": "Electronics and Home Appliance",
        "appliances, electrical, and electronics manufacturing": "Electronics and Home Appliance",
        "semiconductors": "Electronics and Home Appliance",
        
        # Ecommerce and Shipping
        "retail": "Ecommerce and Shipping",
        "logistics and supply chain": "Ecommerce and Shipping",
        "package/freight delivery": "Ecommerce and Shipping",
        "transportation/trucking/railroad": "Ecommerce and Shipping",
        "warehousing": "Ecommerce and Shipping",
        
        # Education and E-learning
        "education management": "Education and E-learning",
        "higher education": "Education and E-learning",
        "primary/secondary education": "Education and E-learning",
        "e-learning": "Education and E-learning",
        "research": "Education and E-learning",
        
        # Media and Entertainment
        "media production": "Media and Entertainment",
        "broadcast media": "Media and Entertainment",
        "publishing": "Media and Entertainment",
        "online media": "Media and Entertainment",
        "motion pictures and film": "Media and Entertainment",
        "music": "Media and Entertainment",
        
        # Gaming and Video Games
        "computer games": "Gaming and Video Games",
        "gaming": "Gaming and Video Games",
        
        # Government and NPO
        "government administration": "Government and NPO",
        "non-profit organization management": "Government and NPO",
        "civic & social organization": "Government and NPO",
        "political organization": "Government and NPO",
        "public policy": "Government and NPO",
        "military": "Government and NPO",
        
        # Legal and Contracts
        "law practice": "Legal and Contracts",
        "legal services": "Legal and Contracts",
        "law enforcement": "Legal and Contracts",
        
        # Chemical
        "chemicals": "Chemical",
        "petrochemicals": "Chemical",
        "plastics": "Chemical",
        
        # Literary and Art and History
        "museums and institutions": "Literary and Art and History",
        "fine art": "Literary and Art and History",
        "arts and crafts": "Literary and Art and History",
        "writing and editing": "Literary and Art and History",
        
        # Patent and Intellectual Property
        "intellectual property": "Patent and Intellectual Property",
        
        # Additional common industries
        "textiles": "Technical and Engineering",
        "furniture": "Technical and Engineering",
        "machinery": "Technical and Engineering",
        "paper & forest products": "Technical and Engineering",
        "sporting goods": "Ecommerce and Shipping",
        "luxury goods & jewelry": "Ecommerce and Shipping",
        "tobacco": "Chemical",
        "wine and spirits": "Tourism and Hotel and Catering",
        "dairy": "Chemical",
        "fishery": "Energy and Environment",
        "farming": "Energy and Environment",
        "ranching": "Energy and Environment",
        "food production": "Chemical"
    }
    
    # Check for exact match
    if industry in industry_mapping:
        return industry_mapping[industry]
    
    # Check for partial matches
    for key, value in industry_mapping.items():
        if key in industry or industry in key:
            return value
    
    # If no mapping found, return General
    return "General"

def validate_industry_type(industry_type: str) -> str:
    """
    Validate industry type and convert unknown types to 'General'
    
    Args:
        industry_type: The industry type to validate
        
    Returns:
        str: Valid industry type or 'General' if unknown
    """
    # Define all valid PCP industry categories
    valid_industry_types = {
        "Business and Marketing", "Automotive", "Finance and Banking and Insurance",
        "Chemical", "Electronics and Home Appliance", "Energy and Environment",
        "Tourism and Hotel and Catering", "Gaming and Video Games", "Medical and Healthcare",
        "Government and NPO", "Legal and Contracts", "Literary and Art and History",
        "Software and IT", "Telecommunications", "Ecommerce and Shipping",
        "Technical and Engineering", "Certificates", "Education and E-learning",
        "Patent and Intellectual Property", "Media and Entertainment", "General"
    }
    
    if not industry_type or not isinstance(industry_type, str):
        return "General"
    
    industry_type = industry_type.strip()
    
    # Check if it's a valid industry type (case-insensitive)
    for valid_type in valid_industry_types:
        if industry_type.lower() == valid_type.lower():
            return valid_type
    
    # If not found, return General
    print(f"Unknown industry type '{industry_type}' converted to 'General'")
    return "General"

def classify_industry_by_field(industry: str, description: str = None, about_us: str = None, specialties: List[str] = None) -> str:
    """
    Classify company industry type with priority on direct industry field mapping.
    Falls back to keyword analysis only if direct mapping fails.
    
    Args:
        industry: The industry field from LinkedIn (e.g., "Restaurants")
        description: Company description (fallback)
        about_us: About us text (fallback)
        specialties: List of specialties (fallback)
        
    Returns:
        str: PCP industry type category
    """
    # First try direct mapping from industry field
    if industry:
        mapped_type = map_industry_to_type(industry)
        if mapped_type != "General":
            print(f"Direct mapping: '{industry}' -> '{mapped_type}'")
            return validate_industry_type(mapped_type)
    
    # Fallback to keyword-based classification
    print(f"Using keyword-based classification for industry: '{industry}'")
    return classify_company_industry(description, about_us, specialties)

def classify_company_industry(description: str, about_us: str = None, specialties: List[str] = None) -> str:
    """
    Classify a company into one of the PCP industry categories based on description and other data using keyword matching.
    
    PCP Industry Categories:
    - Business and Marketing
    - Automotive
    - Finance and Banking and Insurance
    - Chemical
    - Electronics and Home Appliance
    - Energy and Environment
    - Tourism and Hotel and Catering
    - Gaming and Video Games
    - Medical and Healthcare
    - Government and NPO
    - Legal and Contracts
    - Literary and Art and History
    - Software and IT
    - Telecommunications
    - Ecommerce and Shipping
    - Technical and Engineering
    - Certificates
    - Education and E-learning
    - Patent and Intellectual Property
    - Media and Entertainment
    - General
    """
    
    # Combine all available text for analysis
    combined_text = ""
    if description:
        combined_text += description.lower() + " "
    if about_us:
        combined_text += about_us.lower() + " "
    if specialties:
        combined_text += " ".join(specialties).lower() + " "
    
    if not combined_text.strip():
        return "General"
    
    # Define keyword mappings for each industry category
    industry_keywords = {
        "Software and IT": [
            "software", "development", "programming", "coding", "web development", 
            "mobile app", "saas", "cloud", "cybersecurity", "artificial intelligence", 
            "machine learning", "data science", "analytics", "database", "api", 
            "technology", "tech", "it services", "computer", "digital", "platform", 
            "application", "system", "network", "security", "infrastructure", "devops", 
            "blockchain", "cryptocurrency", "fintech", "algorithm", "automation"
        ],
        "Medical and Healthcare": [
            "medical", "healthcare", "hospital", "pharmaceutical", "biotech", 
            "medicine", "clinical", "therapy", "treatment", "diagnosis", "patient", 
            "health", "wellness", "medical device", "drug", "vaccine", "surgery", 
            "dental", "veterinary", "nursing", "pharmacy", "biotechnology", 
            "life sciences", "research", "laboratory", "diagnostic"
        ],
        "Finance and Banking and Insurance": [
            "bank", "banking", "finance", "financial", "insurance", "investment", 
            "loan", "credit", "mortgage", "trading", "asset management", "wealth", 
            "capital", "fund", "portfolio", "risk management", "compliance", 
            "accounting", "audit", "tax", "payment", "fintech", "cryptocurrency", 
            "blockchain", "digital wallet", "securities", "equity", "bond"
        ],
        "Education and E-learning": [
            "education", "school", "university", "college", "learning", "training", 
            "course", "curriculum", "student", "teacher", "instructor", "academy", 
            "e-learning", "online learning", "educational", "study", "knowledge", 
            "skill development", "certification", "tutoring", "coaching", "workshop"
        ],
        "Ecommerce and Shipping": [
            "ecommerce", "e-commerce", "online retail", "shopping", "marketplace", 
            "shipping", "logistics", "delivery", "supply chain", "warehouse", 
            "fulfillment", "distribution", "transportation", "freight", "cargo", 
            "retail", "sales", "customer", "order", "inventory", "b2b", "b2c"
        ],
        "Business and Marketing": [
            "marketing", "advertising", "promotion", "brand", "campaign", "social media", 
            "seo", "content marketing", "digital marketing", "public relations", "pr", 
            "business", "consulting", "strategy", "management", "sales", "lead generation", 
            "crm", "customer service", "support", "outsourcing", "virtual assistant"
        ],
        "Media and Entertainment": [
            "media", "entertainment", "film", "movie", "television", "tv", "radio", 
            "music", "video", "streaming", "content", "production", "broadcasting", 
            "publishing", "journalism", "news", "magazine", "newspaper", "podcast", 
            "animation", "graphic design", "photography", "video editing"
        ],
        "Gaming and Video Games": [
            "gaming", "game", "video game", "mobile game", "console", "pc gaming", 
            "esports", "virtual reality", "vr", "augmented reality", "ar", 
            "game development", "indie game", "multiplayer", "online gaming", 
            "game engine", "unity", "unreal", "steam", "xbox", "playstation"
        ],
        "Automotive": [
            "automotive", "car", "vehicle", "automobile", "truck", "motorcycle", 
            "auto parts", "dealership", "repair", "maintenance", "garage", 
            "transportation", "electric vehicle", "ev", "tesla", "hybrid", 
            "autonomous", "self-driving", "automotive industry", "manufacturing"
        ],
        "Energy and Environment": [
            "energy", "renewable", "solar", "wind", "hydroelectric", "geothermal", 
            "oil", "gas", "petroleum", "coal", "nuclear", "electricity", "power", 
            "utility", "environmental", "sustainability", "green", "eco-friendly", 
            "carbon", "emission", "climate", "waste management", "recycling"
        ],
        "Technical and Engineering": [
            "engineering", "civil", "mechanical", "electrical", "chemical engineering", 
            "construction", "architecture", "design", "manufacturing", "industrial", 
            "technical", "consultant", "project management", "research", "development", 
            "innovation", "prototype", "testing", "quality assurance", "maintenance"
        ],
        "Telecommunications": [
            "telecommunications", "telecom", "mobile", "phone", "internet", "broadband", 
            "network", "communication", "wireless", "fiber", "5g", "4g", "satellite", 
            "voip", "messaging", "email", "data", "connectivity", "infrastructure"
        ],
        "Electronics and Home Appliance": [
            "electronics", "electronic", "appliance", "consumer electronics", "gadget", 
            "device", "smartphone", "tablet", "laptop", "computer", "television", 
            "audio", "speaker", "headphone", "camera", "smart home", "iot", 
            "wearable", "fitness tracker", "smartwatch", "home automation"
        ],
        "Tourism and Hotel and Catering": [
            "tourism", "travel", "hotel", "hospitality", "restaurant", "catering", 
            "food service", "accommodation", "booking", "reservation", "vacation", 
            "leisure", "recreation", "tour", "airline", "flight", "cruise", 
            "resort", "guest", "event planning"
        ],
        "Chemical": [
            "chemical", "chemistry", "pharmaceutical", "biotechnology", "laboratory", 
            "research", "development", "manufacturing", "industrial chemical", 
            "specialty chemical", "petrochemical", "polymer", "material science", 
            "coating", "adhesive", "fertilizer", "pesticide", "cleaning"
        ],
        "Government and NPO": [
            "government", "public sector", "municipal", "federal", "state", "local", 
            "non-profit", "ngo", "charity", "foundation", "community", "social service", 
            "public service", "civic", "political", "policy", "administration", 
            "public safety", "emergency", "military", "defense"
        ],
        "Legal and Contracts": [
            "legal", "law", "attorney", "lawyer", "court", "litigation", "contract", 
            "compliance", "regulatory", "intellectual property", "patent", "trademark", 
            "copyright", "legal services", "paralegal", "notary", "mediation", 
            "arbitration", "corporate law", "tax law", "immigration law"
        ],
        "Literary and Art and History": [
            "art", "artist", "creative", "design", "graphic design", "fine art", 
            "sculpture", "painting", "drawing", "illustration", "photography", 
            "museum", "gallery", "cultural", "history", "historical", "archaeology", 
            "literature", "writing", "author", "book", "publishing", "poetry"
        ],
        "Patent and Intellectual Property": [
            "patent", "intellectual property", "ip", "trademark", "copyright", 
            "licensing", "innovation", "invention", "research", "development", 
            "technology transfer", "legal", "attorney", "filing", "prosecution", 
            "portfolio management", "prior art", "claim", "application"
        ],
        "Certificates": [
            "certification", "certificate", "accreditation", "credential", "license", 
            "compliance", "audit", "inspection", "quality assurance", "standard", 
            "iso", "testing", "validation", "verification", "assessment", 
            "professional development", "training", "competency"
        ]
    }
    
    # Score each category based on keyword matches
    category_scores = {}
    
    for category, keywords in industry_keywords.items():
        score = 0
        for keyword in keywords:
            # Count occurrences of each keyword
            score += combined_text.count(keyword.lower())
        category_scores[category] = score
    
    # Find the category with the highest score
    if not category_scores:
        return "General"
    
    best_category = max(category_scores, key=category_scores.get)
    best_score = category_scores[best_category]
    
    # If no keywords matched, return General
    if best_score == 0:
        return "General"
    
    # Validate the result and return
    return validate_industry_type(best_category)

# Define AddressDetails class first
class AddressDetails(BaseModel):
    full_address: Optional[str] = None
    street: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None

# Helper to clean and validate location data

def universal_location_extractor(text: str) -> dict:
    """Universal extractor that finds city, state, country from ANY location text"""
    if not text:
        return {'city': None, 'state': None, 'country': None}
    
    # Filter out non-geographic terms first
    non_geographic_terms = ['large', 'noarchive', 'let', 'yfn', 'nfn', 'ignore', 'skip']
    words = text.split()
    filtered_words = [word for word in words if word.lower() not in non_geographic_terms]
    
    # If all words were filtered out, return empty result
    if not filtered_words:
        return {'city': None, 'state': None, 'country': None}
        
    # Use filtered text for processing
    if len(filtered_words) != len(words):
        text = ' '.join(filtered_words).strip()
    
    result = {'city': None, 'state': None, 'country': None}
    text_lower = text.lower()
    
    # Comprehensive global location database
    location_db = {
        # Pakistani locations - preserve PK code
        'lahore': ('Lahore', 'Punjab', 'PK'),
        'karachi': ('Karachi', 'Sindh', 'PK'), 
        'islamabad': ('Islamabad', 'Islamabad Capital Territory', 'PK'),
        'rawalpindi': ('Rawalpindi', 'Punjab', 'PK'),
        'faisalabad': ('Faisalabad', 'Punjab', 'PK'),
        'multan': ('Multan', 'Punjab', 'PK'),
        'peshawar': ('Peshawar', 'Khyber Pakhtunkhwa', 'PK'),
        'quetta': ('Quetta', 'Balochistan', 'PK'),
        'hyderabad': ('Hyderabad', 'Sindh', 'PK'),
        'punjab': ('Lahore', 'Punjab', 'PK'),  # State fallback
        'sindh': ('Karachi', 'Sindh', 'PK'),   # State fallback
        
        # Chinese locations - preserve CN code
        'beijing': ('Beijing', 'Beijing', 'CN'),
        'shanghai': ('Shanghai', 'Shanghai', 'CN'),
        'shenzhen': ('Shenzhen', 'Guangdong', 'CN'),
        'guangzhou': ('Guangzhou', 'Guangdong', 'CN'),
        'chaoyang': ('Beijing', 'Beijing', 'CN'),  # District
        'haidian': ('Beijing', 'Beijing', 'CN'),   # District
        'pudong': ('Shanghai', 'Shanghai', 'CN'),  # District
        'nanshan': ('Shenzhen', 'Guangdong', 'CN'), # District
        'district': ('Beijing', 'Beijing', 'CN'),  # Generic district fallback
        
        # US locations - preserve US code
        'new york': ('New York', 'New York', 'US'),
        'los angeles': ('Los Angeles', 'California', 'US'),
        'chicago': ('Chicago', 'Illinois', 'US'),
        'houston': ('Houston', 'Texas', 'US'),
        'california': ('Los Angeles', 'California', 'US'),
        'texas': ('Houston', 'Texas', 'US'),
        
        # Other major cities - preserve country codes
        'london': ('London', 'England', 'UK'),
        'paris': ('Paris', 'Île-de-France', 'FR'),
        'tokyo': ('Tokyo', 'Tokyo', 'JP'),
        'sydney': ('Sydney', 'New South Wales', 'AU'),
        'mumbai': ('Mumbai', 'Maharashtra', 'IN'),
        'delhi': ('Delhi', 'Delhi', 'IN'),
        'dubai': ('Dubai', 'Dubai', 'UAE'),
        'singapore': ('Singapore', 'Singapore', 'SG')
    }
    
    # Country code mappings
    country_codes = {
        'pk': 'Pakistan', 'cn': 'China', 'in': 'India',
        'us': 'United States', 'usa': 'United States',
        'uk': 'United Kingdom', 'jp': 'Japan', 'au': 'Australia',
        'ca': 'Canada', 'de': 'Germany', 'fr': 'France'
    }
    
    # First try to find location matches
    for location_key, (city_name, state_name, country_name) in location_db.items():
        if location_key in text_lower:
            result['city'] = city_name
            result['state'] = state_name 
            result['country'] = country_name
            break
    
    # Try to find country codes if country not found - preserve original format
    if not result['country']:
        # Look for 2-3 letter country codes and keep them as-is
        country_code_pattern = re.search(r'\b([A-Z]{2,3})\b', text)
        if country_code_pattern:
            potential_code = country_code_pattern.group(1)
            if potential_code in ['US', 'UK', 'CA', 'AU', 'DE', 'FR', 'IT', 'ES', 'NL', 'CH', 'CN', 'IN', 'JP', 'KR', 'SG', 'MY', 'PK', 'UAE', 'SA']:
                result['country'] = potential_code
    
    # Pattern-based extraction for structured addresses
    patterns = [
        r'([A-Za-z\s]+),\s*([A-Za-z\s]+)\s*(\d{5,6}),?\s*([A-Z]{2,3})',  # City, State Postal, Country
        r'([A-Za-z\s]+),\s*([A-Z]{2,3})',  # City, Country
        r'([A-Za-z\s]*District)',  # District pattern
    ]
    
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            groups = match.groups()
            if len(groups) >= 2:
                if not result['city'] and groups[0]:
                    potential_city = groups[0].strip()
                    # Don't use street addresses as city
                    if not any(street_word in potential_city.lower() for street_word in [
                        'road', 'street', 'avenue', 'building', 'tower', 'floor', 'room'
                    ]):
                        result['city'] = potential_city
                        
                if len(groups) >= 3 and groups[1] and not result['state']:
                    result['state'] = groups[1].strip()
                    
                if len(groups) >= 4 and groups[3] and not result['country']:
                    country_code = groups[3].strip().lower()
                    if country_code in country_codes:
                        result['country'] = country_codes[country_code]
            break
    
    return result

def extract_address_with_named_groups(text: str) -> Optional[dict]:
    """Extract city, state, country using the named groups regex pattern
    Pattern: ^(?P<city>[A-Za-z\s]+),\s*(?P<state>[A-Za-z\s]+),\s*(?P<country>[A-Za-z\s]+)$
    
    Returns:
        dict with keys: city, state, country, or None if no match
    """
    if not text or len(text.strip()) < 5:
        return None
    
    # User's named groups pattern
    pattern = r'^(?P<city>[A-Za-z\s]+),\s*(?P<state>[A-Za-z\s]+),\s*(?P<country>[A-Za-z\s]+)$'
    
    match = re.search(pattern, text.strip(), re.IGNORECASE)
    if match:
        groups = match.groupdict()
        
        city = groups.get('city', '').strip()
        state = groups.get('state', '').strip()
        country = groups.get('country', '').strip()
        
        if city and state and country:
            # Apply basic mappings
            state_mappings = {
                'ca': 'California', 'ny': 'New York', 'tx': 'Texas', 'fl': 'Florida'
            }
            
            country_mappings = {
                'us': 'United States', 'usa': 'United States',
                'uk': 'United Kingdom', 'ca': 'Canada', 'au': 'Australia'
            }
            
            # Apply mappings
            state_lower = state.lower()
            if state_lower in state_mappings:
                state = state_mappings[state_lower]
            else:
                state = state.title()
                
            country_lower = country.lower()
            if country_lower in country_mappings:
                country = country_mappings[country_lower]
            else:
                country = country.title()
            
            return {
                'city': city.title(),
                'state': state,
                'country': country
            }
    
    return None

def is_valid_location(text: str) -> bool:
    """Check if a location string contains meaningful geographic information
    Returns True if the location should be processed, False if it should be skipped"""
    if not text or len(text.strip()) < 2:
        return False
    
    # Extended list of non-geographic terms
    non_geographic_terms = [
        'large', 'noarchive', 'let', 'yfn', 'nfn', 'ignore', 'skip',
        'temp', 'temporary', 'pending', 'unknown', 'none',
        'error', 'missing', 'invalid', 'placeholder', 'test', 'na', 'n/a',
        'tbd', 'various', 'multiple', 'worldwide', 'global', 'international',
        'remote', 'virtual', 'online', 'see website', 'contact us'
    ]
    
    # Remove punctuation and split into words
    import string
    words = text.translate(str.maketrans('', '', string.punctuation)).lower().split()
    
    # Check if any meaningful words remain after filtering
    meaningful_words = [word for word in words if word not in non_geographic_terms and len(word) > 1]
    
    return len(meaningful_words) > 0

def process_secondary_location(location_text: str) -> Optional[dict]:
    """Process secondary location text to extract city, state, country"""
    if not location_text or len(location_text) < 3:
        return None
    
    result = {'city': None, 'state': None, 'country': None}
    
    # Simple patterns for secondary locations
    patterns = [
        r'([^,]+?)\s*,\s*([A-Z]{2,3})\s*$',  # City, Country
        r'([^,]+?)\s*,\s*([A-Za-z\s]+?)\s*,\s*([A-Z]{2,3})\s*$',  # City, State, Country
        r'([^,]+?)\s*,\s*([A-Za-z\s]+?)\s*(\d{5,6})\s*,\s*([A-Z]{2,3})\s*$'  # City, State, Postal, Country
    ]
    
    for pattern in patterns:
        match = re.search(pattern, location_text.strip())
        if match:
            groups = match.groups()
            
            if len(groups) >= 2:
                result['city'] = groups[0].strip()
                
                if len(groups) >= 3 and groups[2]:  # Has country
                    result['state'] = groups[1].strip()
                    # Keep country code as-is instead of mapping to full name
                    result['country'] = groups[2].strip().upper()
                elif len(groups) >= 2:  # Just city and country
                    # Keep country code as-is instead of mapping to full name
                    result['country'] = groups[1].strip().upper()
                
                break
    
    return result if any(result.values()) else None

def process_address_details(text: str) -> Optional[AddressDetails]:
    """Process address information into structured components using Python string processing
    Enhanced to handle locations from the locations array with international formats"""
    if not text or len(text) < 3:
        return None
        
    # Clean the input text
    text = text.strip()
    original_text = text
    
    # IMMEDIATE VALIDATION - Reject non-geographic inputs completely
    text_lower = text.lower().strip()
    
    # Extended list of non-geographic terms to completely ignore
    non_geographic_terms = [
        'large', 'noarchive', 'let', 'yfn', 'nfn', 'ignore', 'skip',
        'temp', 'temporary', 'pending', 'unknown', 'none',
        'error', 'missing', 'invalid', 'placeholder', 'test', 'na', 'n/a',
        'tbd', 'various', 'multiple', 'worldwide', 'global', 'international',
        'remote', 'virtual', 'online', 'see website', 'contact us'
    ]
    
    # Filter out non-geographic terms and punctuation
    import string
    words = text.replace(',', ' ').replace('.', ' ').split()
    meaningful_words = []
    
    for word in words:
        # Remove punctuation and check if word is meaningful
        clean_word = word.strip(string.punctuation).lower()
        if clean_word and clean_word not in non_geographic_terms and len(clean_word) > 1:
            meaningful_words.append(word)
    
    # If no meaningful geographic words remain, reject completely
    if not meaningful_words:
        print(f"REJECTED: No meaningful geographic terms found in '{text}'. Skipping location.")
        return None
        
    # If we filtered out words, rebuild the text
    if len(meaningful_words) != len(words):
        text = ' '.join(meaningful_words).strip()
        print(f"FILTERED: Original '{original_text}' -> Cleaned '{text}'")
        
        # Double-check the cleaned text is still valid
        if len(text) < 2:
            print(f"REJECTED: Cleaned text too short: '{text}'. Skipping location.")
            return None
    
    print(f"Processing address from locations array: {text}")
    
    # IMMEDIATE COUNTRY DETECTION - Handle simple country inputs first
    text_lower = text.lower().strip()
    
    # Simple country detection patterns that should override everything else
    simple_country_patterns = {
        'united states us': 'United States',
        'united states usa': 'United States', 
        'united states': 'United States',
        'usa': 'United States',
        'us': 'United States'
    }
    
    for pattern, country_name in simple_country_patterns.items():
        if text_lower == pattern or text_lower == pattern.replace(' ', ''):
            print(f"IMMEDIATE: Detected simple country pattern '{pattern}' -> {country_name}")
            return AddressDetails(
                full_address=text,
                street=None,
            )
    
    # Initialize ALL components at the start
    full_address = text
    street = None
    city = None
    state = None
    country = None
    country_code = None  # Initialize country_code to prevent scope issues
    
    # Enhanced patterns for locations array format parsing - Universal patterns for all countries
    # Priority 1: Handle various international address formats
    location_array_patterns = [
        # Universal format without commas: "Street Address City ZIP State Country" (like US, Canada, etc.)
        # Pattern: Street Address + City + ZIP + State + Country (all space-separated)
        r'^(.*?)\s+([A-Za-z][A-Za-z\s]*?)\s+(\d{4,6}(?:-\d{1,4})?)\s+([A-Za-z]{2,})\s+([A-Z]{2,3})$',
        
        # Universal format with commas: "Street, City ZIP State, Country"
        r'^([^,]+),\s*([A-Za-z\s]+)\s+(\d{4,6}(?:-\d{1,4})?)\s+([A-Za-z\s]+),\s*([A-Z]{2,3})$',
        
        # Asian/Chinese format: "Street components City ZIP State Country" (space-separated at end)
        r'^(.*?)\s+([A-Za-z\s]+)\s+(\d{4,6})\s+([A-Za-z\s]+)\s+([A-Z]{2,3})$',
        
        # General format with commas: "Street address, City, State ZIP, Country"
        r'^([^,]+(?:,\s*[^,]+)*?),\s*([A-Za-z\s]+),\s*([A-Za-z\s]+)\s+(\d{4,6}),\s*([A-Z]{2,3})$',
        
        # Universal simple format: "Street, City, State, Country" (no postal)
        r'^([^,]+(?:,\s*[^,]+)*?),\s*([A-Za-z\s]+),\s*([A-Za-z\s]+),\s*([A-Z]{2,})$',
        
        # Flexible format: "Street City State Country" (space-separated, no postal)
        r'^(.*?)\s+([A-Za-z\s]+)\s+([A-Za-z\s]+)\s+([A-Z]{2,})$',
        
        # International postal format: "Street, City-ZIP, State, Country"
        r'^([^,]+),\s*([A-Za-z\s]+-\d{4,6}),\s*([A-Za-z\s]+),\s*([A-Z]{2,})$'
    ]
    
    # Try location array patterns first
    for i, pattern in enumerate(location_array_patterns):
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            groups = match.groups()
            print(f"Location array pattern {i+1} matched with {len(groups)} groups: {groups}")
            
            # Universal pattern handling based on number of groups
            if len(groups) == 5:  # Most patterns: street, city, postal/state, state/country, country
                if i == 0:  # Universal format without commas (space-separated)
                    street = groups[0].strip()
                    city = groups[1].strip()
                    postal = groups[2].strip()  # Keep for reference
                    state = groups[3].strip()
                    
                elif i == 1:  # Universal format with commas
                    street = groups[0].strip()
                    city = groups[1].strip()
                    postal = groups[2].strip()  # Keep for reference
                    state = groups[3].strip()
                    
                elif i == 2:  # Asian/space-separated format
                    # For Asian addresses, may need special street parsing
                    first_part = groups[0].strip()
                    
                    # Check if first part contains district/complex info
                    if any(indicator in first_part.lower() for indicator in ['district', 'complex', 'park', 'building']):
                        # Try to split street from city within first part
                        if 'district' in first_part.lower():
                            district_match = re.match(r'(.*?district)\s+(.+)', first_part, re.IGNORECASE)
                            if district_match:
                                street = district_match.group(1).strip()
                                # Use the matched city from pattern
                                city = groups[1].strip()
                            else:
                                street = first_part
                                city = groups[1].strip()
                        else:
                            street = first_part
                            city = groups[1].strip()
                    else:
                        street = first_part
                        city = groups[1].strip()
                    
                    postal = groups[2].strip()
                    state = groups[3].strip()
                    
                else:  # Other 5-group patterns
                    street = groups[0].strip()
                    city = groups[1].strip()
                    postal = groups[2].strip() if groups[2] else None
                    state = groups[3].strip()
                    
            elif len(groups) == 4:  # Patterns without postal: street, city, state, country
                street = groups[0].strip()
                city = groups[1].strip()
                state = groups[2].strip()
            
            print(f"Parsed components - Street: '{street}', City: '{city}', State: '{state}', Country: '{country}'")
            
            full_address = text  # Keep original if no country code found
            
            # Return immediately with parsed components
            return AddressDetails(
                full_address=full_address,
                street=street,
                city=city,
                state=state,
                mapped_state=None, # New field for the mapped state name
                country=country
            )
    
    # Enhanced parsing for multi-location text (like your example)
    # Look for "Primary" locations first
    if 'primary' in text.lower():
        print(f"Processing primary location from text: {text}")
        
        # Split the text into lines and process sequentially
        lines = [line.strip() for line in text.split('\n') if line.strip()]
        print(f"All lines: {lines}")
        
        # Find primary section
        primary_section_lines = []
        in_primary_section = False
        secondary_section_lines = []
        in_secondary_section = False
        
        for line in lines:
            if line.lower() == 'primary':
                in_primary_section = True
                in_secondary_section = False
                continue
            elif line.lower() == 'secondary':
                in_primary_section = False
                in_secondary_section = True
                continue
            elif line.lower() in ['get directions', 'locations']:
                # Skip navigation elements but don't change section state
                continue
            elif in_primary_section:
                primary_section_lines.append(line)
            elif in_secondary_section:
                secondary_section_lines.append(line)
        
        print(f"Primary section lines: {primary_section_lines}")
        print(f"Secondary section lines: {secondary_section_lines}")
        
        # Process primary section if we found it
        if primary_section_lines:
            print(f"Processing {len(primary_section_lines)} primary section lines")
            
            # Look for complete address pattern in primary section
            # Format: Street address, then suite/floor, then city/state/country
            if len(primary_section_lines) >= 1:
                # Check if we have a detailed address line first
                address_lines = []
                location_line = None
                
                for i, line in enumerate(primary_section_lines):
                    print(f"Processing line {i+1}: '{line}'")
                    
                    # Check if this line contains location info (city/state/country)
                    is_location_line = (any(country_indicator in line.upper() for country_indicator in 
                        ['UAE', 'AE', 'PK', 'PAKISTAN', 'DUBAI', 'ISLAMABAD', 'CA', 'CANADA', 'US', 'USA', 'CN', 'CHINA']) or 
                       re.search(r'[A-Z]{2}\s+[A-Z]\d[A-Z]\s?\d[A-Z]\d', line) or  # Canadian postal code pattern
                       (re.search(r'\b\d{5}\b', line) and ',' in line) or  # US ZIP code with comma
                       (len(line.split(',')) >= 3 and any(state in line for state in ['California', 'New York', 'Texas', 'Florida']))  # US city,state format
                    )
                    
                    if is_location_line:
                        location_line = line
                        text = line
                        print(f"✓ Found location line: {text}")
                        break
                    
                    # Check if this is an address line (street, suite, floor, etc.)
                    is_address_line = (any(indicator in line.lower() for indicator in [
                        'office number', 'office no', 'building', 'floor', 'suite',
                        'plot', 'block', 'tower', 'complex', 'business park',
                        'al goze', 'youssef zahra', 'i-11', 'b10', 'ground floor',
                        'street', 'road', 'avenue', 'boulevard', 'drive', 'lane',
                        'west', 'east', 'north', 'south'  # Common street directions
                    ]) or re.search(r'^\d+', line) or  # Starts with numbers (likely street address)
                       'st' in line.lower() or 'suite' in line.lower()  # Common address indicators
                    )
                    
                    if is_address_line:
                        address_lines.append(line)
                        print(f"✓ Found address line: {line}")
                    else:
                        # For lines that don't clearly match, add them as potential address components
                        # unless they look like location info
                        if not (',' in line and len(line.split(',')) >= 2):
                            address_lines.append(line)
                            print(f"~ Added as potential address line: {line}")
                
                # Combine address lines into street
                if address_lines:
                    street = ', '.join(address_lines)
                    print(f"Combined street address: {street}")
                
                # If no location line found in primary, use the last line that might contain location info
                if not location_line and len(primary_section_lines) > 1:
                    # Check if the last line looks like a location
                    last_line = primary_section_lines[-1]
                    if ',' in last_line or any(indicator in last_line.upper() for indicator in ['CA', 'US', 'CN', 'PK', 'UAE']):
                        location_line = last_line
                        text = last_line
                        print(f"Using last line as location: {text}")
                        # Remove this line from address_lines if it was included
                        if last_line in address_lines:
                            address_lines.remove(last_line)
                            street = ', '.join(address_lines) if address_lines else None
                
                # Enhanced US address handling - if we have 3+ lines, try this pattern:
                # Line 1: Street number + street name (e.g., "1160 Battery St")
                # Line 2: Suite/unit info (e.g., "suite 1111")
                # Line 3: City, State ZIP, Country (e.g., "San Francisco, California 94111, US")
                if not location_line and len(primary_section_lines) >= 3:
                    print(f"Trying enhanced US address pattern with {len(primary_section_lines)} lines")
                    
                    # Check if last line looks like "City, State ZIP, Country"
                    last_line = primary_section_lines[-1]
                    is_us_location = (
                        (',' in last_line and 
                         any(country_code in last_line.upper() for country_code in ['US', 'USA']) and
                         re.search(r'\d{5}', last_line)) or  # US ZIP pattern
                        (len(last_line.split(',')) >= 2 and 'US' in last_line.upper()) or
                        (any(state in last_line for state in ['California', 'New York', 'Texas', 'Florida', 'Illinois']) and 'US' in last_line.upper())
                    )
                    
                    if is_us_location:
                        print(f"Last line identified as US location: {last_line}")
                        location_line = last_line
                        text = last_line
                        
                        # All other lines become street address (remove the location line from address_lines if present)
                        if last_line in address_lines:
                            address_lines.remove(last_line)
                        
                        # Combine remaining lines as street address
                        if not street and address_lines:
                            street = ', '.join(address_lines)
                            print(f"Enhanced US street parsing - Combined street: {street}")
                            print(f"Enhanced US location parsing - Location: {text}")
                
                # Fallback: if still no clear separation, treat as before
                if not street and not location_line:
                    # Check if we have a detailed address line first
                    for i, line in enumerate(primary_section_lines):
                        # Look for detailed address patterns (Office Number, Building, etc.)
                        if any(indicator in line.lower() for indicator in [
                            'office number', 'office no', 'building', 'floor', 'suite',
                            'plot', 'block', 'tower', 'complex', 'business park',
                            'al goze', 'youssef zahra', 'i-11', 'b10', 'ground floor'
                        ]):
                            print(f"Found detailed address line: {line}")
                            
                            # This is our primary street address
                            street = line
                            
                            # Look for the next line that contains city/country info
                            for j in range(i + 1, len(primary_section_lines)):
                                next_line = primary_section_lines[j]
                                if any(country_indicator in next_line.upper() for country_indicator in 
                                    ['UAE', 'AE', 'PK', 'PAKISTAN', 'DUBAI', 'ISLAMABAD', 'CA', 'CANADA']):
                                    text = next_line
                                    print(f"Found location line after address: {text}")
                                    break
                            
                            break
                
                # If no detailed address found, try the traditional approach
                if not street and len(primary_section_lines) >= 2:
                    street_line = primary_section_lines[0]
                    location_line = primary_section_lines[1]
                    
                    # Validate that the first line looks like a street address
                    if any(indicator in street_line.lower() for indicator in [
                        'e-', 'phase', 'dha', 'near', 'road', 'street', 'avenue', 
                        'business park', 'commercial', '#', 'suite', 'building',
                        'office', 'plot', 'floor', 'block', 'tower'
                    ]):
                        print(f"Found street address: {street_line}")
                        print(f"Found location line: {location_line}")
                        
                        street = street_line
                        text = location_line  # Use this for city/state/country parsing
                        print(f"Using location line for parsing: {text}")
                    else:
                        # If first line doesn't look like street, scan for best location line
                        best_location_line = None
                        for line in primary_section_lines:
                            if any(country_code in line.upper() for country_code in ['PK', 'CN', 'IN', 'US', 'UK', 'AE', 'UAE']):
                                best_location_line = line
                                break
                        
                        if best_location_line:
                            text = best_location_line
                            print(f"Found primary location with country code: {text}")
                        else:
                            # Use first line that looks like a location
                            for line in primary_section_lines:
                                if (',' in line and len(line.split(',')) >= 2):
                                    text = line
                                    print(f"Using first location-like line: {text}")
                                    break
                elif len(primary_section_lines) == 1:
                    # Single line in primary - check if it's address or location
                    single_line = primary_section_lines[0]
                    if any(indicator in single_line.lower() for indicator in [
                        'office', 'building', 'floor', 'plot', 'suite', 'block',
                        'business park', 'complex', 'tower'
                    ]):
                        street = single_line
                        print(f"Single line is address: {street}")
                    else:
                        text = single_line
                        print(f"Single line is location: {text}")
        
        # Store secondary section for fallback (collect remaining lines that weren't used)
        secondary_blocks = []
        if secondary_section_lines:
            secondary_blocks.extend(secondary_section_lines)
        
        # If we used the first 2 lines from primary, add remaining primary lines to secondary for fallback
        if primary_section_lines and len(primary_section_lines) > 2 and street:
            remaining_lines = primary_section_lines[2:]
            secondary_blocks.extend(remaining_lines)
            print(f"Added remaining primary lines to secondary for fallback: {remaining_lines}")
    
    
    return AddressDetails(
        full_address=full_address,
        street=street,
    )

def clean_location_data(text: str) -> Optional[str]:
    """Clean and validate location data using Python logic, returning only valid locations"""
    if not text or len(text) < 3 or len(text) > 100:
        return None
    
    # Initial cleaning (preserves your original preprocessing)
    cleaned_text = clean_field_text(text)
    if not cleaned_text:
        return None
    
    # Remove organizational terms
    org_terms = ['hq:', 'headquarters:', 'location:', 'address:', 'office:', 'based in:']
    for term in org_terms:
        if cleaned_text.lower().startswith(term):
            cleaned_text = cleaned_text[len(term):].strip()
    
    # Skip invalid locations and non-geographic terms
    invalid_locations = [
        'remote', 'work from home', 'virtual', 'online', 'n/a', 'tbd', 
        'various', 'multiple', 'worldwide', 'global', 'international',
        'see website', 'contact us', 'call us', 'email us',
        # Add new non-geographic terms to ignore
        'large', 'noarchive', 'let', 'yfn', 'nfn', 'ignore', 'skip',
        'temp', 'temporary', 'pending', 'unknown', 'none', 'null',
        'error', 'missing', 'invalid', 'placeholder', 'test', 'na'
    ]
    
    # Check if the entire cleaned text is just invalid terms
    if cleaned_text.lower() in invalid_locations:
        return None
    
    # Also check if it's just a combination of invalid terms with punctuation
    import string
    words_only = cleaned_text.translate(str.maketrans('', '', string.punctuation)).lower().split()
    if all(word in invalid_locations for word in words_only if word):
        return None
    
    # Preserve original country codes - no conversion to full names
    # This keeps formats like US, CN, PK, UAE as-is
    
    # Country mappings for common abbreviations
    country_mappings = {
        'usa': 'United States', 'us': 'United States',
        'uk': 'United Kingdom', 'gb': 'United Kingdom',
        'ca': 'Canada', 'au': 'Australia', 'de': 'Germany',
        'fr': 'France', 'it': 'Italy', 'es': 'Spain',
        'nl': 'Netherlands', 'ch': 'Switzerland', 'at': 'Austria',
        'be': 'Belgium', 'se': 'Sweden', 'no': 'Norway',
        'dk': 'Denmark', 'fi': 'Finland', 'ie': 'Ireland',
        'pt': 'Portugal', 'gr': 'Greece', 'pl': 'Poland',
        'cz': 'Czech Republic', 'hu': 'Hungary', 'sk': 'Slovakia',
        'si': 'Slovenia', 'hr': 'Croatia', 'bg': 'Bulgaria',
        'ro': 'Romania', 'ee': 'Estonia', 'lv': 'Latvia',
        'lt': 'Lithuania', 'jp': 'Japan', 'kr': 'South Korea',
        'cn': 'China', 'in': 'India', 'sg': 'Singapore',
        'my': 'Malaysia', 'th': 'Thailand', 'ph': 'Philippines',
        'id': 'Indonesia', 'vn': 'Vietnam', 'tw': 'Taiwan',
        'hk': 'Hong Kong', 'nz': 'New Zealand', 'za': 'South Africa',
        'br': 'Brazil', 'mx': 'Mexico', 'ar': 'Argentina',
        'cl': 'Chile', 'co': 'Colombia', 'pe': 'Peru',
        'pk': 'Pakistan', 'ae': 'United Arab Emirates', 'uae': 'United Arab Emirates',
        'sa': 'Saudi Arabia', 'eg': 'Egypt', 'tr': 'Turkey',
        'il': 'Israel', 'ru': 'Russia'
    }
    
    # State abbreviation mappings (for US states)
    state_mappings = {
        'al': 'Alabama', 'ak': 'Alaska', 'az': 'Arizona', 'ar': 'Arkansas',
        'ca': 'California', 'co': 'Colorado', 'ct': 'Connecticut', 'de': 'Delaware',
        'fl': 'Florida', 'ga': 'Georgia', 'hi': 'Hawaii', 'id': 'Idaho',
        'il': 'Illinois', 'in': 'Indiana', 'ia': 'Iowa', 'ks': 'Kansas',
        'ky': 'Kentucky', 'la': 'Louisiana', 'me': 'Maine', 'md': 'Maryland',
        'ma': 'Massachusetts', 'mi': 'Michigan', 'mn': 'Minnesota', 'ms': 'Mississippi',
        'mo': 'Missouri', 'mt': 'Montana', 'ne': 'Nebraska', 'nv': 'Nevada',
        'nh': 'New Hampshire', 'nj': 'New Jersey', 'nm': 'New Mexico', 'ny': 'New York',
        'nc': 'North Carolina', 'nd': 'North Dakota', 'oh': 'Ohio', 'ok': 'Oklahoma',
        'or': 'Oregon', 'pa': 'Pennsylvania', 'ri': 'Rhode Island', 'sc': 'South Carolina',
        'sd': 'South Dakota', 'tn': 'Tennessee', 'tx': 'Texas', 'ut': 'Utah',
        'vt': 'Vermont', 'va': 'Virginia', 'wa': 'Washington', 'wv': 'West Virginia',
        'wi': 'Wisconsin', 'wy': 'Wyoming'
    }
    
    # Split by common delimiters
    parts = re.split(r'[,;]', cleaned_text)
    parts = [part.strip() for part in parts if part.strip()]
    
    # Process each part
    processed_parts = []
    for part in parts:
        part_lower = part.lower().strip()
        
        # Expand country abbreviations
        if part_lower in country_mappings:
            processed_parts.append(country_mappings[part_lower])
        # Expand state abbreviations (only if it looks like a US state)
        elif (len(part) == 2 and part_lower in state_mappings and 
              any('united states' in p.lower() or 'usa' in p.lower() or 'us' in p.lower() 
                  for p in parts)):
            processed_parts.append(state_mappings[part_lower])
        else:
            # Keep the original part but capitalize properly
            processed_parts.append(part.title())
    
    # Reconstruct the location
    result = ', '.join(processed_parts)
    
    # Validate that we have at least city-level information
    # Make this more permissive - allow single word locations if they're known places
    if ',' not in result and len(result.split()) < 2:
        # Check if it's a known major city or country
        single_word_lower = result.lower().strip()
        major_places = [
            'london', 'paris', 'berlin', 'madrid', 'rome', 'amsterdam', 'zurich', 'vienna',
            'dubai', 'singapore', 'tokyo', 'seoul', 'beijing', 'shanghai', 'mumbai', 'delhi',
            'karachi', 'lahore', 'islamabad', 'toronto', 'vancouver', 'montreal', 'sydney',
            'melbourne', 'newyork', 'losangeles', 'chicago', 'boston', 'sanfrancisco',
            'pakistan', 'india', 'china', 'japan', 'singapore', 'australia', 'canada',
            'germany', 'france', 'italy', 'spain', 'netherlands', 'switzerland'
        ]
        
        if single_word_lower not in major_places:
            return None
    
    # Additional validation - must contain location indicators
    location_indicators = [
        'city', 'state', 'country', 'region', 'province', 'county',
        'district', 'area', 'zone', 'territory', 'prefecture'
    ]
    
    # Check if result contains known cities or countries
    known_locations = [
        # Major cities
        'new york', 'los angeles', 'chicago', 'houston', 'phoenix', 'philadelphia',
        'san antonio', 'san diego', 'dallas', 'san jose', 'austin', 'jacksonville',
        'fort worth', 'columbus', 'charlotte', 'san francisco', 'indianapolis',
        'seattle', 'denver', 'washington', 'boston', 'el paso', 'detroit',
        'nashville', 'portland', 'oklahoma city', 'las vegas', 'louisville',
        'baltimore', 'milwaukee', 'albuquerque', 'tucson', 'fresno', 'mesa',
        'sacramento', 'atlanta', 'kansas city', 'colorado springs', 'miami',
        'raleigh', 'omaha', 'long beach', 'virginia beach', 'oakland', 'minneapolis',
        
        # International cities
        'london', 'paris', 'berlin', 'madrid', 'rome', 'amsterdam', 'vienna',
        'zurich', 'geneva', 'brussels', 'stockholm', 'oslo', 'copenhagen',
        'helsinki', 'dublin', 'lisbon', 'athens', 'warsaw', 'prague',
        'budapest', 'zagreb', 'sofia', 'bucharest', 'tallinn', 'riga',
        'vilnius', 'tokyo', 'osaka', 'seoul', 'beijing', 'shanghai',
        'shenzhen', 'guangzhou', 'hong kong', 'singapore', 'mumbai',
        'delhi', 'bangalore', 'chennai', 'hyderabad', 'pune', 'kolkata',
        'sydney', 'melbourne', 'brisbane', 'perth', 'adelaide',
        'auckland', 'wellington', 'johannesburg', 'cape town', 'durban',
        'sao paulo', 'rio de janeiro', 'mexico city', 'guadalajara',
        'monterrey', 'buenos aires', 'santiago', 'lima', 'bogota',
        'caracas', 'quito', 'montevideo', 'asuncion',
        
        # Countries
        'united states', 'united kingdom', 'canada', 'australia', 'germany',
        'france', 'italy', 'spain', 'netherlands', 'switzerland', 'austria',
        'belgium', 'sweden', 'norway', 'denmark', 'finland', 'ireland',
        'portugal', 'greece', 'poland', 'czech republic', 'hungary',
        'slovakia', 'slovenia', 'croatia', 'bulgaria', 'romania',
        'estonia', 'latvia', 'lithuania', 'japan', 'south korea',
        'china', 'india', 'singapore', 'malaysia', 'thailand',
        'philippines', 'indonesia', 'vietnam', 'taiwan', 'hong kong',
        'new zealand', 'south africa', 'brazil', 'mexico', 'argentina',
        'chile', 'colombia', 'peru'
    ]
    
    # Check if the result contains known locations OR has reasonable structure
    result_lower = result.lower()
    has_known_location = any(location in result_lower for location in known_locations)
    
    # Check if result has proper geographical structure (City, State/Province, Country)
    has_geographic_structure = len(processed_parts) >= 2
    
    # Also accept if it contains common location indicators
    has_location_indicators = any(indicator in result_lower for indicator in [
        'street', 'road', 'avenue', 'boulevard', 'drive', 'building', 'tower',
        'office', 'floor', 'suite', 'plaza', 'center', 'district', 'area'
    ])
    
    # More permissive validation - accept if any of these conditions are met
    if has_known_location or has_geographic_structure or has_location_indicators:
        return result
    
    # Final check - if it looks like an address (contains numbers and letters)
    if re.search(r'\d+.*[a-zA-Z]|[a-zA-Z].*\d+', result):
        return result
    
    return None
    



async def extract_detailed_address_text(page) -> Optional[str]:
    """Attempt to extract the most detailed street-level address from the current page.
    This targets multiple LinkedIn layouts: About, Contact info, and Locations cards.
    Returns a single string combining all visible address lines, if found.
    """
    # Try opening Locations sub-tab if present
    try:
        locations_tab = await page.query_selector('a[href*="/locations/"]')
        if locations_tab:
            await locations_tab.click()
            await page.wait_for_timeout(8000)
    except Exception:
        pass

    # Enhanced selector groups for street-level address blocks
    selector_groups: List[List[str]] = [
        # New org location cards with detailed address
        [
            'section.org-location-card',
            '.org-location-card',
            'section[data-test-id="org-location-card"]',
            '.org-location-card__container',
            '.org-location-card__content',
            '.org-location-card__details',
            '.org-location-card__full-address'
        ],
        # About -> contact/location blocks
        [
            '[data-test-id="about-us__contact-info"]',
            '.org-about-us-company-module__contact',
            '.org-about-company-module__contact',
            '.org-top-card-primary-content__contact-info',
            '.org-about-us-company-module__contact-info',
            '.org-about-company-module__contact-info',
            '.contact-info',
            '.contact-details',
            '.company-contact'
        ],
        # About -> headquarters block
        [
            '[data-test-id="about-us__headquarters"]',
            '.org-about-us-company-module__headquarters',
            '.org-about-company-module__headquarters',
            '.org-about-us-company-module__headquarters-text',
            '.org-about-us-company-module__headquarters-content',
            '.org-about-company-module__headquarters-content',
            '.headquarters-info',
            '.hq-address',
            '.main-office'
        ],
        # Locations lists with detailed info
        [
            # LinkedIn Locations Module Selectors
            '.org-locations-module',
            '.org-locations-module__location',
            '.org-locations-module__location-card',
            '.org-locations-module .org-location-card',
            '.org-locations-module .location-card',
            '.locations-list',
            '.locations-list .location-item',
            '.company-locations',
            '.office-locations',
            
            # Standard Location Selectors
            '.org-about-us-company-module__locations',
            '.org-about-us-company-module__location',
            '.org-about-us-company-module__location-item',
            '.org-about-us-company-module__location-text',
            '.org-about-us-company-module__location-details',
            '.org-about-company-module__locations',
            '.org-about-company-module__location',
            '.location-list',
            '.office-locations',
            '.company-locations'
        ],
        # Additional address containers
        [
            '.org-about-us-company-module__address',
            '.org-about-company-module__address',
            '.org-top-card-summary__address',
            '.org-top-card-primary-content__address',
            '.company-address',
            '.business-address',
            '.office-address',
            '.full-address',
            '.street-address-container',
            '.detailed-address'
        ],
        # Business park and complex selectors
        [
            '.business-park-info',
            '.office-complex',
            '.building-details',
            '.campus-info',
            '.facility-address',
            '.corporate-address'
        ]
    ]

    # Enhanced line-level selectors for street addresses
    line_selectors: List[str] = [
        # LinkedIn Locations Page Specific Selectors
        '.org-locations-module .org-location-card__address',
        '.org-locations-module .org-location-card__address-line',
        '.org-locations-module .org-location-card__full-address',
        '.org-locations-module .org-location-card__street-address',
        '.org-locations-module .location-card__address',
        '.org-locations-module .location-card__address-line',
        '.locations-list .location-item .address-line',
        '.locations-list .location-item .street-address',
        '.locations-list .location-item .full-address',
        '.company-locations .location-address',
        '.office-locations .location-street',
        
        # Primary address line selectors
        '.org-location-card__address',
        '.org-location-card__address-line',
        '.org-location-card__city-state-zip',
        '.org-location-card__street-address',
        '.org-location-card__building-info',
        '.org-location-card__full-address',
        
        # Contact info address selectors
        '.address',
        '.contact-info__address',
        '.contact-info__address-line',
        '.contact-info__street',
        '.contact-info__building',
        '.contact-info__full-address',
        
        # About section address selectors
        '[data-test-id="about-us__address"]',
        '.org-about-us-company-module__address-line',
        '.org-about-company-module__address-line',
        '.org-about-us-company-module__full-address',
        '.org-about-company-module__full-address',
        
        # Generic address selectors
        '.street-address',
        '.building-address',
        '.office-location',
        '.company-location',
        '.business-location',
        '.full-address',
        '.detailed-address',
        '.complete-address',
        
        # Specific address component selectors
        '.org-location-card__suite',
        '.org-location-card__floor',
        '.org-location-card__building',
        '.org-location-card__complex',
        '.org-location-card__park',
        '.org-location-card__unit',
        '.org-location-card__room',
        
        # Business park and district selectors
        '.business-park',
        '.office-park',
        '.industrial-park',
        '.technology-park',
        '.district-info',
        '.area-info',
        '.zone-info',
        '.campus-address',
        
        # Building and complex selectors
        '.building-name',
        '.complex-name',
        '.tower-info',
        '.facility-name',
        '.campus-name',
        
        # Additional detailed selectors
        '.postal-code',
        '.zip-code',
        '.province-info',
        '.state-info',
        '.country-info',
        '.region-info'
    ]

    # 1) Look for explicit address lines inside likely containers
    try:
        for group in selector_groups:
            containers = []
            for sel in group:
                try:
                    found = await page.query_selector_all(sel)
                    if found:
                        containers.extend(found)
                except Exception:
                    continue
            for container in containers:
                parts: List[str] = []
                for line_sel in line_selectors:
                    try:
                        line_nodes = await container.query_selector_all(line_sel)
                        for node in line_nodes:
                            txt = (await node.inner_text() or '').strip()
                            if txt:
                                parts.append(txt)
                    except Exception:
                        continue
                
                # Enhanced fallback: if container has text that looks like an address
                if not parts:
                    try:
                        raw = (await container.inner_text() or '').strip()
                        # More comprehensive address keywords including international terms
                        address_keywords = [
                            # Standard address terms
                            'street', 'st ', 'st.', 'road', 'rd', 'avenue', 'ave', 'blvd', 'boulevard',
                            'floor', 'suite', 'building', 'block', 'tower', 'plaza', 'center', 'centre',
                            'complex', 'park', 'drive', 'dr', 'lane', 'ln', 'way', 'court', 'ct',
                            'circle', 'cir', 'place', 'pl', 'terrace', 'ter', 'highway', 'hwy',
                            
                            # Business and industrial terms
                            'business park', 'office park', 'industrial park', 'technology park',
                            'science park', 'corporate park', 'campus', 'headquarters', 'hq',
                            
                            # International address terms
                            'district', 'zone', 'area', 'region', 'province', 'prefecture',
                            'municipality', 'county', 'township', 'ward', 'sector',
                            
                            # Building specific terms
                            'unit', 'room', 'office', 'level', 'storey', 'floors',
                            'wing', 'section', 'phase', 'lot', 'plot',
                            
                            # Asian address terms
                            'lu', 'dao', 'jie', 'qu', 'shi', 'xian', 'sheng',
                            'dong', 'xi', 'nan', 'bei', 'zhong',
                            
                            # Postal and location indicators
                            'postal', 'zip', 'code', 'p.o.', 'po box', 'mail',
                            'located at', 'situated at', 'address:', 'location:'
                        ]
                        if raw and any(kw in raw.lower() for kw in address_keywords):
                            parts.append(raw)
                    except Exception:
                        pass
                
                if parts:
                    # De-duplicate while preserving order
                    seen: set = set()
                    ordered_parts: List[str] = []
                    for p in parts:
                        if p not in seen:
                            seen.add(p)
                            ordered_parts.append(p)
                    address_str = ', '.join(ordered_parts)
                    cleaned = clean_field_text(address_str)
                    if cleaned:
                        return cleaned
    except Exception:
        pass

    # 2) Enhanced global fallbacks on the page
    try:
        global_candidates = [
            # Comprehensive address selectors
            '.org-location-card__address, .org-location-card__address-line, .org-location-card__city-state-zip, .org-location-card__street-address',
            '[data-test-id="about-us__address"]',
            '.contact-info__address, .contact-info__address-line, .contact-info__street',
            '.org-about-us-company-module__address, .org-about-us-company-module__address-line',
            '.org-about-company-module__address, .org-about-company-module__address-line',
            '.street-address, .building-address, .office-location, .company-location',
            '.org-location-card__suite, .org-location-card__floor, .org-location-card__building',
            
            # Business park and complex selectors
            '.business-park, .office-park, .industrial-park, .technology-park',
            '.building-name, .complex-name, .tower-info, .facility-name',
            '.campus-address, .campus-name, .campus-info',
            
            # Detailed location selectors
            '.full-address, .detailed-address, .complete-address',
            '.headquarters-info, .hq-address, .main-office',
            '.location-details, .contact-details, .business-details',
            
            # District and area selectors
            '.district-info, .area-info, .zone-info, .region-info',
            '.province-info, .state-info, .country-info',
            
            # Unit and room selectors
            '.unit-info, .room-info, .suite-info, .floor-info',
            '.postal-code, .zip-code'
        ]
        parts: List[str] = []
        for sel in global_candidates:
            try:
                nodes = await page.query_selector_all(sel)
                for n in nodes:
                    txt = (await n.inner_text() or '').strip()
                    if txt:
                        parts.append(txt)
            except Exception:
                continue
        if parts:
            seen: set = set()
            ordered_parts: List[str] = []
            for p in parts:
                if p not in seen:
                    seen.add(p)
                    ordered_parts.append(p)
            address_str = ', '.join(ordered_parts)
            cleaned = clean_field_text(address_str)
            if cleaned:
                return cleaned
    except Exception:
        pass

    # 3) Enhanced search for any text containing address patterns
    try:
        # Look for any text that contains address-like patterns
        address_pattern_selectors = [
            '.org-about-us-company-module__text',
            '.org-about-company-module__text',
            '.org-top-card-summary__info-list',
            '.org-about-us-company-module__content',
            '.org-about-company-module__content',
            '.company-info',
            '.business-details',
            '.location-details',
            '.contact-details'
        ]
        
        for selector in address_pattern_selectors:
            try:
                elements = await page.query_selector_all(selector)
                for elem in elements:
                    text = await elem.inner_text()
                    if text:
                        try:
                            # Look for detailed address patterns in the text
                            lines = text.split('\n')
                            for line in lines:
                                line = line.strip()
                                if line and any(keyword in line.lower() for keyword in [
                                    # Building and complex indicators
                                    'street', 'avenue', 'road', 'building', 'floor', 'suite', 'tower', 'plaza',
                                    'business park', 'office park', 'industrial park', 'technology park',
                                    'science park', 'corporate park', 'campus',
                                    
                                    # District and area indicators
                                    'district', 'zone', 'area', 'region', 'province', 'prefecture',
                                    'municipality', 'county', 'township', 'ward', 'sector',
                                    
                                    # International address patterns
                                    'lu', 'dao', 'jie', 'qu', 'shi', 'xian', 'sheng',
                                    'dong', 'xi', 'nan', 'bei', 'zhong',
                                    
                                    # Number + location patterns (like #504)
                                    '#', 'no.', 'number', 'unit', 'room', 'office'
                                ]):
                                    # Additional validation for complex addresses
                                    if (len(line) > 10 and  # Ensure it's substantial
                                        (re.search(r'\d', line) or  # Contains numbers
                                         any(term in line.lower() for term in ['park', 'district', 'building', 'tower']))):
                                        return clean_field_text(line)
                        except Exception:
                            continue
            except Exception:
                continue
    except Exception:
        pass

    return None


async def extract_detailed_street_address(page) -> Optional[str]:
    """Specifically extract detailed street-level address information separate from general locations.
    This targets detailed address blocks with building numbers, business parks, and street details.
    """
    
    print("--- Starting detailed street address extraction ---")
    
    # First try clicking on different tabs to access detailed address info
    try:
        # Try About tab first
        about_tab = await page.query_selector('a[href*="/about/"]')
        if about_tab:
            await about_tab.click()
            await page.wait_for_timeout(5000)
            
        # Try Locations tab/link if present - this is key for detailed addresses
        locations_selectors = [
            'a[href*="/locations/"]',
            'a[data-test-id="locations-tab"]',
            'a.org-page-navigation__item[href*="locations"]',
            '.org-page-navigation a[href*="locations"]',
            'nav a[href*="/locations/"]',
            '.artdeco-tab[href*="locations"]'
        ]
        
        locations_clicked = False
        for selector in locations_selectors:
            if not locations_clicked:
                try:
                    locations_tab = await page.query_selector(selector)
                    if locations_tab:
                        await locations_tab.click()
                        await page.wait_for_timeout(8000)  # Wait longer for locations to load
                        locations_clicked = True
                        print(f"Successfully clicked locations tab with selector: {selector}")
                        break
                except Exception:
                    continue
        
        # Try to navigate to locations URL directly if tab click failed
        if not locations_clicked:
            try:
                current_url = page.url
                if '/company/' in current_url:
                    locations_url = current_url.rstrip('/') + '/locations/'
                    await page.goto(locations_url, wait_until='networkidle', timeout=30000)
                    await page.wait_for_timeout(5000)
                    print(f"Navigated directly to locations URL: {locations_url}")
            except Exception as e:
                print(f"Failed to navigate to locations URL: {e}")
                pass
                
    except Exception as e:
        print(f"Error in navigation: {e}")
        pass

    # Specific selectors for detailed address information (not general location)
    detailed_address_selectors = [
        # LinkedIn Location Page Selectors
        '.org-locations-module .org-location-card__address',
        '.org-locations-module .org-location-card__address-line',
        '.org-locations-module .org-location-card__full-address',
        '.org-locations-module .org-location-card__street-address',
        '.org-locations-module .location-card__address',
        '.org-locations-module .location-card__full-address',
        '.locations-list .location-item .address',
        '.locations-list .location-item .street-address',
        '.locations-list .location-item .full-address',
        
        # LinkedIn About Page Location Selectors
        '.org-about-us-company-module__locations .location-info',
        '.org-about-us-company-module__locations .address-details',
        '.org-about-us-company-module__locations .full-address',
        '.org-about-us-company-module__location-item .address',
        '.org-about-us-company-module__location-text .street-info',
        '.org-about-company-module__locations .location-address',
        '.org-about-company-module__location .address-line',
        
        # LinkedIn Company Page Location Cards
        '.company-locations .org-location-card',
        '.company-locations .location-details',
        '.company-locations .address-info',
        '.office-locations .location-card__address',
        '.office-locations .location-card__street',
        
        # LinkedIn Headquarters Specific Selectors
        '.org-top-card-summary__headquarters .address',
        '.org-top-card-summary__headquarters .street-address',
        '.org-top-card-summary__headquarters .full-address',
        '.org-top-card-summary-info-list .headquarters-info',
        
        # Contact information sections
        '[data-test-id="about-us__contact-info"] .address',
        '[data-test-id="about-us__contact-info"] .street-address',
        '[data-test-id="about-us__contact-info"] .full-address',
        '.org-about-us-company-module__contact .address-line',
        '.org-about-us-company-module__contact .street-address',
        '.org-about-company-module__contact .address',
        
        # Headquarters detailed address
        '[data-test-id="about-us__headquarters"] .detailed-address',
        '[data-test-id="about-us__headquarters"] .street-address',
        '.org-about-us-company-module__headquarters .address-details',
        '.org-about-company-module__headquarters .full-address',
        
        # Location cards with detailed info
        '.org-location-card .street-address',
        '.org-location-card .building-address',
        '.org-location-card .detailed-address',
        '.org-location-card__address-line:not(.city-state)',
        '.org-location-card__street-address',
        '.org-location-card__building-info',
        
        # Business address sections
        '.business-address .street-line',
        '.company-address .address-line',
        '.office-address .street-info',
        '.corporate-address .building-info',
        
        # Detailed address containers
        '.address-container .street-address',
        '.location-details .building-address',
        '.contact-details .street-line',
    ]
    
    # Try each selector to find detailed address
    for selector in detailed_address_selectors:
        try:
            elements = await page.query_selector_all(selector)
            for elem in elements:
                text = await elem.inner_text()
                if text and text.strip():
                    # Validate it's a detailed address (contains building/street info)
                    if any(indicator in text.lower() for indicator in [
                        '#', 'suite', 'floor', 'building', 'tower', 'complex', 'park',
                        'road', 'street', 'avenue', 'boulevard', 'lane', 'drive'
                    ]):
                        return clean_field_text(text)
        except Exception:
            continue
    
    # Specific LinkedIn location cards extraction
    try:
        # Look for location cards specifically
        location_cards = await page.query_selector_all(
            '.org-location-card, .org-locations-module .location-card, '
            '.locations-list .location-item'
        )
        
        for card in location_cards:
            try:
                # Get all text from the card
                card_text = await card.inner_text()
                print(f"Location card text: {card_text}")
                
                # Look for "Primary" locations specifically
                if 'primary' in card_text.lower():
                    print("Found Primary location card")
                    
                    # Split into lines and look for the detailed address
                    lines = card_text.split('\n')
                    for line in lines:
                        line = line.strip()
                        # Skip labels but capture the actual address
                        if (len(line) > 15 and 
                            line.lower() not in ['locations', 'primary', 'secondary'] and
                            any(indicator in line.lower() for indicator in [
                                '#', 'business park', 'office park', 'technology park',
                                'road', 'street', 'avenue', 'district', 'building', 'suite'
                            ])):
                            print(f"Found primary address line: {line}")
                            return clean_field_text(line)
                
                # Try to get the full address from the card using selectors
                address_elements = await card.query_selector_all(
                    '.address, .street-address, .full-address, '
                    '.org-location-card__address, .location-card__address'
                )
                
                card_addresses = []
                for addr_elem in address_elements:
                    addr_text = await addr_elem.inner_text()
                    if addr_text and addr_text.strip():
                        card_addresses.append(addr_text.strip())
                
                # Combine all address parts from the card
                if card_addresses:
                    combined_address = ', '.join(card_addresses)
                    # Validate it contains detailed street information
                    if any(indicator in combined_address.lower() for indicator in [
                        'business park', 'office park', 'technology park',
                        'road', 'street', 'avenue', 'building', 'tower',
                        '#', 'suite', 'floor', 'district'
                    ]):
                        print(f"Found combined address: {combined_address}")
                        return clean_field_text(combined_address)
            except Exception as e:
                print(f"Error processing location card: {e}")
                continue
    except Exception as e:
        print(f"Error in location cards extraction: {e}")
        pass
    
    # Advanced text pattern search for detailed addresses
    try:
        # Get all text content and search for address patterns
        page_text = await page.inner_text('body')
        
        # Split into lines and look for detailed address patterns
        lines = page_text.split('\n')
        
        for line in lines:
            line = line.strip()
            if len(line) > 20:  # Ensure substantial content
                # Look for patterns that indicate detailed addresses
                detailed_patterns = [
                    r'#\d+.*?(?:business\s+park|office\s+park|industrial\s+park)',
                    r'\d+.*?(?:road|street|avenue|boulevard|lane|drive).*?(?:district|zone|area)',
                    r'(?:suite|floor|unit|room|building)\s*\d+.*?(?:road|street|avenue)',
                    r'\d+.*?(?:business\s+park|office\s+complex|technology\s+park).*?road',
                ]
                
                for pattern in detailed_patterns:
                    if re.search(pattern, line, re.IGNORECASE):
                        # Additional validation for business addresses
                        if any(keyword in line.lower() for keyword in [
                            'business park', 'office park', 'technology park',
                            'industrial park', 'science park', 'corporate park'
                        ]):
                            print(f"Found detailed address pattern: {line}")
                            return clean_field_text(line)
                            
                # Also check for the specific format like "#504 Shenzhen University-town Business park..."
                primary_address_patterns = [
                    r'#\d+.*?business\s+park.*?road.*?district',
                    r'#\d+.*?(?:university|technology|science|business).*?park.*?(?:road|street)',
                    r'(?:suite|floor|unit|room)\s*\d+.*?(?:road|street).*?district',
                    r'\d+.*?(?:business|technology|science).*?park.*?(?:road|street).*?district'
                ]
                
                for pattern in primary_address_patterns:
                    match = re.search(pattern, line, re.IGNORECASE)
                    if match:
                        print(f"Found primary address pattern match: {line}")
                        return clean_field_text(line)
    except Exception:
        pass
    
    # Look for address in structured data or JSON-LD
    try:
        # Check for structured data with address information
        scripts = await page.query_selector_all('script[type="application/ld+json"]')
        for script in scripts:
            script_content = await script.inner_text()
            if 'address' in script_content.lower():
                try:
                    data = json.loads(script_content)
                    if isinstance(data, dict) and 'address' in data:
                        addr = data['address']
                        if isinstance(addr, dict):
                            street = addr.get('streetAddress', '')
                            if street and len(street) > 10:
                                return street
                        elif isinstance(addr, str) and len(addr) > 15:
                            return addr
                except:
                    continue
    except Exception:
        pass
    
    # Final attempt: look for any text that matches detailed address format
    try:
        address_containers = await page.query_selector_all(
            # LinkedIn-specific containers
            '.org-locations-module, .org-locations-module__location, '
            '.locations-list, .locations-list .location-item, '
            '.company-locations, .office-locations, '
            '.org-location-card, .location-card, '
            
            # Standard containers
            '.org-about-us-company-module, .org-about-company-module, '
            '.contact-info, .address-info, '
            
            # Additional LinkedIn containers
            '.org-top-card-summary__info-list, '
            '.org-about-us-company-module__contact, '
            '.org-about-us-company-module__headquarters'
        )
        
        for container in address_containers:
            container_text = await container.inner_text()
            if container_text:
                # Look for lines that contain both numbers and location indicators
                lines = container_text.split('\n')
                for line in lines:
                    line = line.strip()
                    if (len(line) > 15 and 
                        re.search(r'\d', line) and  # Contains numbers
                        any(term in line.lower() for term in [
                            'business park', 'road', 'street', 'avenue', 'district',
                            'building', 'tower', 'complex', 'suite', 'floor'
                        ])):
                        # Exclude if it's just a city/country line
                        if not re.match(r'^[A-Za-z\s,]+\d{5,6}\s*,?\s*[A-Z]{2,}$', line):
                            return clean_field_text(line)
    except Exception:
        pass
    
    return None


async def debug_page_content_for_address(page) -> Optional[str]:
    """Debug function to inspect page content for address-related information and return detailed address if found"""
    try:
        print("\n=== Page Content Debug for Address ===")
        
        # Check current URL
        current_url = page.url
        print(f"Current URL: {current_url}")
        
        # Check if we're on the right page sections
        page_title = await page.title()
        print(f"Page title: {page_title}")
        
        # Look for any elements that might contain address info
        address_keywords = ['address', 'location', 'headquarters', 'office', 'contact']
        
        for keyword in address_keywords:
            elements = await page.query_selector_all(f'[class*="{keyword}"], [data-test-id*="{keyword}"]')
            if elements:
                print(f"Found {len(elements)} elements with '{keyword}' in class/data-test-id")
                for i, elem in enumerate(elements[:3]):  # Limit to first 3
                    try:
                        text = await elem.inner_text()
                        if text and len(text.strip()) > 5:
                            print(f"  Element {i+1}: {text.strip()[:200]}...")
                            
                            # Check if this element contains detailed address info
                            if any(addr_indicator in text.lower() for addr_indicator in [
                                '#', 'business park', 'office park', 'technology park',
                                'road', 'street', 'avenue', 'district', 'building'
                            ]):
                                print(f"  *** This element contains detailed address info ***")
                                
                                # Try to extract the detailed address from this element
                                lines = text.split('\n')
                                for line in lines:
                                    line = line.strip()
                                    if (len(line) > 15 and 
                                        line.lower() not in ['locations', 'primary', 'secondary'] and
                                        any(indicator in line.lower() for indicator in [
                                            '#', 'business park', 'road', 'street', 'district'
                                        ])):
                                        print(f"  >>> Found detailed address line: {line}")
                                        print("=== End Page Content Debug ===")
                                        return line  # Return the detailed address line
                    except:
                        pass
        
        # Check for common LinkedIn sections
        linkedin_sections = [
            '.org-about-us-company-module',
            '.org-top-card-summary',
            '.org-location-card',
            '.org-locations-module'
        ]
        
        for section in linkedin_sections:
            elements = await page.query_selector_all(section)
            if elements:
                print(f"Found {len(elements)} '{section}' elements")
        
        print("=== End Page Content Debug ===")
        return None
        
    except Exception as e:
        print(f"Error in page content debug: {e}")
        return None


def count_unique_countries(locations: List[str]) -> int:
    """
    Count unique countries from a list of locations using Python logic.
    If country isn't available but city/state is, we'll try to infer the country.
    Multiple offices in one country count as 1.
    
    Args:
        locations: List of location strings (can be raw or pre-cleaned)
    
    Returns:
        int: Count of unique countries
    """
    if not locations:
        return 0
    
    # First clean all locations using our existing function
    cleaned_locations = []
    for loc in locations:
        cleaned = clean_location_data(loc)
        if cleaned:
            cleaned_locations.append(cleaned)
    
    if not cleaned_locations:
        return 0
    
    # Country inference mappings
    city_to_country = {
        # US cities
        'new york': 'United States', 'los angeles': 'United States', 'chicago': 'United States',
        'houston': 'United States', 'phoenix': 'United States', 'philadelphia': 'United States',
        'san francisco': 'United States', 'seattle': 'United States', 'boston': 'United States',
        'denver': 'United States', 'atlanta': 'United States', 'dallas': 'United States',
        'miami': 'United States', 'las vegas': 'United States', 'detroit': 'United States',
        
        # Canadian cities
        'toronto': 'Canada', 'montreal': 'Canada', 'vancouver': 'Canada', 'calgary': 'Canada',
        'ottawa': 'Canada', 'edmonton': 'Canada', 'winnipeg': 'Canada', 'quebec': 'Canada',
        
        # UK cities
        'london': 'United Kingdom', 'manchester': 'United Kingdom', 'birmingham': 'United Kingdom',
        'glasgow': 'United Kingdom', 'edinburgh': 'United Kingdom', 'liverpool': 'United Kingdom',
        
        # Pakistani cities
        'lahore': 'Pakistan', 'karachi': 'Pakistan', 'islamabad': 'Pakistan',
        'rawalpindi': 'Pakistan', 'faisalabad': 'Pakistan', 'multan': 'Pakistan',
        'peshawar': 'Pakistan', 'quetta': 'Pakistan', 'hyderabad': 'Pakistan',
        
        # Chinese cities
        'beijing': 'China', 'shanghai': 'China', 'shenzhen': 'China', 'guangzhou': 'China',
        'chengdu': 'China', 'hangzhou': 'China', 'wuhan': 'China', 'xi\'an': 'China',
        'nanjing': 'China', 'tianjin': 'China', 'shenyang': 'China', 'harbin': 'China',
        
        # Indian cities
        'mumbai': 'India', 'delhi': 'India', 'bangalore': 'India', 'hyderabad': 'India',
        'chennai': 'India', 'kolkata': 'India', 'pune': 'India', 'ahmedabad': 'India',
        
        # Australian cities
        'sydney': 'Australia', 'melbourne': 'Australia', 'brisbane': 'Australia',
        'perth': 'Australia', 'adelaide': 'Australia', 'canberra': 'Australia',
        
        # Other major cities
        'tokyo': 'Japan', 'osaka': 'Japan', 'seoul': 'South Korea', 'singapore': 'Singapore',
        'dubai': 'United Arab Emirates', 'bangkok': 'Thailand', 'kuala lumpur': 'Malaysia',
        'jakarta': 'Indonesia', 'manila': 'Philippines', 'taipei': 'Taiwan',
        'hong kong': 'Hong Kong', 'berlin': 'Germany', 'paris': 'France',
        'madrid': 'Spain', 'rome': 'Italy', 'amsterdam': 'Netherlands',
        'zurich': 'Switzerland', 'stockholm': 'Sweden', 'oslo': 'Norway',
        'copenhagen': 'Denmark', 'vienna': 'Austria', 'brussels': 'Belgium',
        'dublin': 'Ireland', 'lisbon': 'Portugal', 'athens': 'Greece',
        'moscow': 'Russia', 'istanbul': 'Turkey', 'cairo': 'Egypt',
        'riyadh': 'Saudi Arabia', 'doha': 'Qatar', 'tel aviv': 'Israel',
        'johannesburg': 'South Africa', 'cape town': 'South Africa',
        'sao paulo': 'Brazil', 'rio de janeiro': 'Brazil', 'mexico city': 'Mexico',
        'buenos aires': 'Argentina', 'santiago': 'Chile', 'lima': 'Peru',
        'bogota': 'Colombia', 'caracas': 'Venezuela'
    }
    
    # State/province to country mappings
    state_to_country = {
        # US states
        'california': 'United States', 'new york': 'United States', 'texas': 'United States',
        'florida': 'United States', 'illinois': 'United States', 'pennsylvania': 'United States',
        'ohio': 'United States', 'georgia': 'United States', 'north carolina': 'United States',
        'michigan': 'United States', 'new jersey': 'United States', 'virginia': 'United States',
        
        # Canadian provinces
        'ontario': 'Canada', 'quebec': 'Canada', 'british columbia': 'Canada',
        'alberta': 'Canada', 'manitoba': 'Canada', 'saskatchewan': 'Canada',
        
        # Pakistani provinces
        'punjab': 'Pakistan', 'sindh': 'Pakistan', 'khyber pakhtunkhwa': 'Pakistan',
        'balochistan': 'Pakistan', 'islamabad capital territory': 'Pakistan',
        
        # Chinese provinces
        'beijing': 'China', 'shanghai': 'China', 'guangdong': 'China',
        'jiangsu': 'China', 'zhejiang': 'China', 'shandong': 'China',
        
        # Indian states
        'maharashtra': 'India', 'delhi': 'India', 'west bengal': 'India',
        'tamil nadu': 'India', 'karnataka': 'India', 'gujarat': 'India',
        
        # Australian states
        'new south wales': 'Australia', 'victoria': 'Australia', 'queensland': 'Australia',
        'western australia': 'Australia', 'south australia': 'Australia'
    }
    
    # Country code mappings
    country_codes = {
        'us': 'United States', 'usa': 'United States', 'uk': 'United Kingdom',
        'ca': 'Canada', 'au': 'Australia', 'de': 'Germany', 'fr': 'France',
        'it': 'Italy', 'es': 'Spain', 'nl': 'Netherlands', 'ch': 'Switzerland',
        'pk': 'Pakistan', 'cn': 'China', 'in': 'India', 'jp': 'Japan',
        'kr': 'South Korea', 'sg': 'Singapore', 'ae': 'United Arab Emirates',
        'sa': 'Saudi Arabia', 'eg': 'Egypt', 'za': 'South Africa',
        'br': 'Brazil', 'mx': 'Mexico', 'ar': 'Argentina'
    }
    
    unique_countries = set()
    
    for location in cleaned_locations:
        location_lower = location.lower().strip()
        found_country = None
        
        # Method 1: Direct country name detection
        country_names = [
            'united states', 'united kingdom', 'canada', 'australia', 'germany',
            'france', 'italy', 'spain', 'netherlands', 'switzerland', 'pakistan',
            'china', 'india', 'japan', 'south korea', 'singapore',
            'united arab emirates', 'saudi arabia', 'egypt', 'south africa',
            'brazil', 'mexico', 'argentina', 'chile', 'colombia'
        ]
        
        for country in country_names:
            if country in location_lower:
                found_country = country.title()
                break
        
        # Method 2: Country code detection
        if not found_country:
            parts = location.split(',')
            for part in parts:
                part_clean = part.strip().lower()
                if part_clean in country_codes:
                    found_country = country_codes[part_clean]
                    break
        
        # Method 3: City-based inference
        if not found_country:
            for city, country in city_to_country.items():
                if city in location_lower:
                    found_country = country
                    break
        
        # Method 4: State/province-based inference
        if not found_country:
            for state, country in state_to_country.items():
                if state in location_lower:
                    found_country = country
                    break
        
        # Add to unique countries set
        if found_country:
            unique_countries.add(found_country)
    
    return len(unique_countries)

def get_unique_countries_pattern(locations: List[str]) -> Dict[str, any]:
    """
    Pattern function to extract unique countries and format them properly.
    Returns a structured response with unique countries count and breakdown.
    Follows the Unique Country Counting Principle from memory.
    """
    
    if not locations:
        return {
            "unique_countries_count": 0,
            "countries_breakdown": {},
            "unique_countries_list": [],
            "total_locations": 0
        }
    
    # Extract countries using the enhanced extraction function
    countries_found = extract_countries_from_locations(locations)
    
    # Create unique countries list (sorted alphabetically)
    unique_countries_list = sorted(countries_found.keys())
    # Calculate totals
    unique_count = len(countries_found)
    total_locations = sum(countries_found.values())
    
    # Create the pattern response
    pattern_response = {
        "unique_countries_count": unique_count,
        "countries_breakdown": countries_found,
        "unique_countries_list": unique_countries_list,
        "total_locations": total_locations
    }
    
    # Debug output following the pattern
    print(f"\n=== UNIQUE COUNTRIES PATTERN RESULTS ===")
    print(f"Total locations processed: {len(locations)}")
    print(f"Unique countries found: {unique_count}")
    print(f"Total location references: {total_locations}")
    print(f"\nCountries breakdown:")
    
    for country, count in sorted(countries_found.items()):
        print(f"  - {country}: {count} location(s)")
    
    print(f"\nUnique countries list: {', '.join(unique_countries_list)}")
    print(f"=== END PATTERN RESULTS ===\n")
    
    return pattern_response


def format_unique_countries_output(countries_data: Dict[str, any]) -> str:
    """
    Format the unique countries data into a readable string pattern.
    """
    
    if not countries_data or countries_data["unique_countries_count"] == 0:
        return "No countries found in the location data."
    
    output_lines = []
    output_lines.append(f"Found {countries_data['unique_countries_count']} unique countries:")
    output_lines.append("")
    
    # Sort countries by count (descending) then by name
    sorted_countries = sorted(
        countries_data["countries_breakdown"].items(), 
        key=lambda x: (-x[1], x[0])
    )
    
    for country, count in sorted_countries:
        plural = "location" if count == 1 else "locations"
        output_lines.append(f"  • {country}: {count} {plural}")
    
    output_lines.append("")
    output_lines.append(f"Countries: {', '.join(countries_data['unique_countries_list'])}")
    
    return "\n".join(output_lines)


def extract_countries_from_locations(locations: List[str]) -> Dict[str, int]:
    """
    Extract and count only countries from a list of mixed location data.
    Returns a dictionary with country names and their occurrence counts.
    Follows offline processing requirement - no external API dependencies.
    """
    
    # Comprehensive country mappings - following address parsing system requirements
    country_mappings = {
        # Country codes to full names - Enhanced with more mappings
        'pk': 'Pakistan',
        'ae': 'United Arab Emirates', 
        
    }
    
    # Known countries (full names) - comprehensive mappings as per system spec
    known_countries = {
        'pakistan', 'united arab emirates', 'uae', 'saudi arabia', 'egypt',
        'united states', 'america', 'canada', 'australia', 'germany',
        'france', 'italy', 'spain', 'japan', 'south korea', 'china', 
        'india', 'singapore', 'malaysia', 'thailand', 'brazil', 'mexico',
        'uk', 'united kingdom', 'england', 'britain', 'europe',
        'argentina', 'chile', 'colombia', 'peru', 'netherlands',
        'switzerland', 'austria', 'belgium', 'sweden', 'norway',
        'denmark', 'finland', 'ireland', 'portugal', 'greece',
        'poland', 'czech republic', 'hungary', 'slovakia', 'slovenia',
        'croatia', 'bulgaria', 'romania', 'estonia', 'latvia',
        'lithuania', 'indonesia', 'vietnam', 'taiwan', 'hong kong',
        'new zealand', 'south africa', 'philippines', 'bangladesh',
        'sri lanka', 'nepal', 'myanmar', 'cambodia', 'laos',
        'turkey', 'israel', 'jordan', 'lebanon', 'syria', 'iraq',
        'iran', 'afghanistan', 'kuwait', 'qatar', 'bahrain', 'oman',
        'yemen', 'morocco', 'algeria', 'tunisia', 'libya', 'sudan',
        'ethiopia', 'kenya', 'tanzania', 'uganda', 'rwanda', 'ghana',
        'nigeria', 'ivory coast', 'senegal', 'mali', 'burkina faso',
        'niger', 'chad', 'cameroon', 'gabon', 'congo', 
        'democratic republic of congo', 'angola', 'namibia', 'botswana',
        'zimbabwe', 'zambia', 'malawi', 'mozambique', 'madagascar',
        'mauritius', 'seychelles', 'russia', 'ukraine', 'belarus',
        'moldova', 'georgia', 'armenia', 'azerbaijan', 'kazakhstan',
        'kyrgyzstan', 'tajikistan', 'turkmenistan', 'uzbekistan', 'mongolia'
    }
    
    # City/state to country mappings - following Pakistani/Chinese address patterns
    location_to_country = {
        'california': 'United States',
        'texas': 'United States', 
        'virginia': 'United States',
        'new york': 'United States',
        'west sussex': 'United Kingdom',
        'greater london': 'United Kingdom',
        'london': 'United Kingdom',
        'horsham': 'United Kingdom',
        'pathumwan': 'Thailand',
        'bangkok': 'Thailand',
        'lumpini': 'Thailand',
        'chaoyang district': 'China',
        'beijing': 'China',
        'huangpu district': 'China',
        'shanghai': 'China',
        'tianjin': 'China',
        'calabasas': 'United States',
        'sydney': 'Australia',
        'nsw': 'Australia',
        'new south wales': 'Australia',
        'punjab': 'Pakistan',
        'lahore': 'Pakistan',
        'sindh': 'Pakistan',
        'gauteng': 'South Africa',
        'dubai': 'United Arab Emirates',
        'karachi': 'Pakistan',
        'islamabad': 'Pakistan',
        'multan': 'Pakistan',
        'faisalabad': 'Pakistan',
        'riyadh': 'Saudi Arabia',
        'cairo': 'Egypt',
        'giza': 'Egypt',
        'doha': 'Qatar',
        'centurion': 'South Africa'
    }
    
    countries_found = {}
    
    print("=== Extracting Countries from Locations ===")
    print(f"Input locations count: {len(locations)}")
    
    for i, location in enumerate(locations, 1):
        print(f"Processing location {i}: {location}")
    
    for location in locations:
        if not location or len(location.strip()) < 2:
            continue
            
        location_clean = location.strip().lower()
        found_country = None
        
        # Skip obviously non-geographic data but allow longer addresses
        skip_keywords = [
            'technology', 'digital', 'data', 'ai', 'business transformation', 'enterprise',
            'services limited', 'systems platform', 'innovation conversation',
            'discussion', 'journey collaboration', 'employee productivity',
            'automation planning', 'integration intelligence', 'development',
            'modernization security', 'assurance linkedin', 'click join',
            'sign agree', 'update news', 'view all', 'continue to join'
        ]
        
        # Skip if contains obvious business/tech phrases (but allow geographic addresses)
        is_business_text = any(keyword in location_clean for keyword in skip_keywords)
        
        # Also skip if it looks like navigation or UI text
        is_ui_text = (
            location.startswith('View') or location.startswith('Click') or 
            'agree to linkedin' in location_clean or
            'by clicking' in location_clean or
            len(location.split()) > 20  # Very long descriptions are likely not addresses
        )
        
        if is_business_text or is_ui_text:
            print(f"Skipping non-geographic text: {location[:50]}...")
            continue
            
        # Method 1: Check for country codes at the end of location string
        # Handle formats like "Shen Zhen 518055 GuangDong CN" or "Lahore 54000 Punjab Pk"
        # Also handle "...Address Ca Us" or "...Address Gb" patterns
        location_parts = location.strip().split()
        if len(location_parts) >= 1:
            # Check last part (most common case)
            last_part = location_parts[-1].lower().strip()
            if last_part in country_mappings:
                found_country = country_mappings[last_part]
                print(f"✓ Country code at end: '{location}' → {found_country}")
            # Check second-to-last part in case of "Ca Us" or "Nsw Au" patterns
            elif len(location_parts) >= 2:
                second_last = location_parts[-2].lower().strip()
                if second_last in country_mappings:
                    found_country = country_mappings[second_last]
                    print(f"✓ Country code second-to-last: '{location}' → {found_country}")
        
        # Method 2: Enhanced regex pattern for country codes in various positions
        if not found_country:
            # Pattern: any text ending with space + 2-3 letter country code
            country_code_pattern = r'\b([A-Za-z]{2,3})\s*$'
            match = re.search(country_code_pattern, location)
            if match:
                potential_code = match.group(1).lower()
                if potential_code in country_mappings:
                    found_country = country_mappings[potential_code]
                    print(f"✓ Country code by regex: '{location}' → {found_country}")
        
        # Method 3: Check for country codes as standalone or in "City, CountryCode" format
        if not found_country:
            # Check if the entire location is just a country code
            if re.match(r'^[a-z]{2,3}$', location_clean):
                if location_clean in country_mappings:
                    found_country = country_mappings[location_clean]
                    print(f"✓ Standalone country code: '{location}' → {found_country}")
            
            # Check comma-separated formats
            elif ',' in location:
                parts = [part.strip() for part in location.split(',')]
                # Check last part after comma
                if parts and len(parts) >= 2:
                    country_part = parts[-1].lower().strip()
                    if country_part in country_mappings:
                        found_country = country_mappings[country_part]
                        print(f"✓ City, Country format: '{location}' → {found_country}")
        
        # Method 4: Check for full country names in the text
        if not found_country and location_clean in known_countries:
            if location_clean in ['uae', 'united arab emirates']:
                found_country = 'United Arab Emirates'
            elif location_clean in ['usa', 'united states', 'america']:
                found_country = 'United States'
            elif location_clean in ['uk', 'united kingdom', 'england', 'britain']:
                found_country = 'United Kingdom'
            elif location_clean == 'europe':
                found_country = 'Europe'
            else:
                found_country = location_clean.title()
            print(f"✓ Country name: '{location}' → {found_country}")
        
        # Method 5: Check for locations that contain country names or codes
        if not found_country:
            # First check for country codes anywhere in the text with word boundaries
            for code, country in country_mappings.items():
                # Use word boundary to avoid false matches like "cash" matching "ca"
                pattern = r'\b' + re.escape(code.upper()) + r'\b'
                if re.search(pattern, location.upper()):
                    found_country = country
                    print(f"✓ Contains country code: '{location}' → {found_country}")
                    break
            
            # Then check for full country names (but avoid short matches)
            if not found_country:
                for country in known_countries:
                    if len(country) > 3 and country in location_clean:  # Avoid short false matches
                        if country == 'uae' or country == 'united arab emirates':
                            found_country = 'United Arab Emirates'
                        elif country == 'usa' or country == 'united states':
                            found_country = 'United States'
                        elif country == 'uk' or country == 'united kingdom':
                            found_country = 'United Kingdom'
                        else:
                            found_country = country.title()
                        print(f"✓ Contains country: '{location}' → {found_country}")
                        break
        
        # Method 6: Check for cities/states that map to countries
        if not found_country:
            for location_key, country in location_to_country.items():
                if location_key in location_clean:
                    found_country = country
                    print(f"✓ Location mapping: '{location}' → {found_country}")
                    break
        
        # Count the country if found
        if found_country:
            if found_country in countries_found:
                countries_found[found_country] += 1
            else:
                countries_found[found_country] = 1
    
    print(f"=== Final Countries Summary ===")
    print(f"Total unique countries found: {len(countries_found)}")
    if countries_found:
        for country, count in countries_found.items():
            print(f"  - {country}: {count} location(s)")
    else:
        print("  No countries found")
    print(f"=== End Countries Extraction ===")
    
    return countries_found

# Additional city to country mappings for enhanced country counting
def get_enhanced_city_mappings():
    return {
        # US cities
        'new york': 'United States', 'los angeles': 'United States', 'chicago': 'United States',
        'houston': 'United States', 'phoenix': 'United States', 'philadelphia': 'United States',
        'san antonio': 'United States', 'san diego': 'United States', 'dallas': 'United States',
        'san jose': 'United States', 'austin': 'United States', 'jacksonville': 'United States',
        'fort worth': 'United States', 'columbus': 'United States', 'charlotte': 'United States',
        'san francisco': 'United States', 'indianapolis': 'United States', 'seattle': 'United States',
        'denver': 'United States', 'washington': 'United States', 'boston': 'United States',
        'el paso': 'United States', 'detroit': 'United States', 'nashville': 'United States',
        'portland': 'United States', 'oklahoma city': 'United States', 'las vegas': 'United States',
        'louisville': 'United States', 'baltimore': 'United States', 'milwaukee': 'United States',
        'albuquerque': 'United States', 'tucson': 'United States', 'fresno': 'United States',
        'mesa': 'United States', 'sacramento': 'United States', 'atlanta': 'United States',
        'kansas city': 'United States', 'colorado springs': 'United States', 'miami': 'United States',
        'raleigh': 'United States', 'omaha': 'United States', 'long beach': 'United States',
        'virginia beach': 'United States', 'oakland': 'United States', 'minneapolis': 'United States',
        
        # UK cities
        'london': 'United Kingdom', 'manchester': 'United Kingdom', 'birmingham': 'United Kingdom',
        'leeds': 'United Kingdom', 'glasgow': 'United Kingdom', 'sheffield': 'United Kingdom',
        'bradford': 'United Kingdom', 'liverpool': 'United Kingdom', 'edinburgh': 'United Kingdom',
        'bristol': 'United Kingdom', 'cardiff': 'United Kingdom', 'belfast': 'United Kingdom',
        
        # Canadian cities
        'toronto': 'Canada', 'montreal': 'Canada', 'vancouver': 'Canada', 'calgary': 'Canada',
        'edmonton': 'Canada', 'ottawa': 'Canada', 'winnipeg': 'Canada', 'quebec city': 'Canada',
        'hamilton': 'Canada', 'kitchener': 'Canada',
        
        # Australian cities
        'sydney': 'Australia', 'melbourne': 'Australia', 'brisbane': 'Australia',
        'perth': 'Australia', 'adelaide': 'Australia', 'gold coast': 'Australia',
        'canberra': 'Australia', 'newcastle': 'Australia',
        
        # German cities
        'berlin': 'Germany', 'hamburg': 'Germany', 'munich': 'Germany', 'cologne': 'Germany',
        'frankfurt': 'Germany', 'stuttgart': 'Germany', 'dusseldorf': 'Germany',
        'dortmund': 'Germany', 'essen': 'Germany', 'leipzig': 'Germany',
        
        # French cities
        'paris': 'France', 'marseille': 'France', 'lyon': 'France', 'toulouse': 'France',
        'nice': 'France', 'nantes': 'France', 'strasbourg': 'France', 'montpellier': 'France',
        'bordeaux': 'France', 'lille': 'France',
        
        # Chinese cities
        'beijing': 'China', 'shanghai': 'China', 'shenzhen': 'China', 'guangzhou': 'China',
        'chengdu': 'China', 'hangzhou': 'China', 'wuhan': 'China', 'xian': 'China',
        'nanjing': 'China', 'tianjin': 'China', 'qingdao': 'China', 'dalian': 'China',
        'shenyang': 'China', 'harbin': 'China', 'changchun': 'China', 'jinan': 'China',
        'zhengzhou': 'China', 'taiyuan': 'China', 'shijiazhuang': 'China',
        
        # Japanese cities
        'tokyo': 'Japan', 'osaka': 'Japan', 'yokohama': 'Japan', 'nagoya': 'Japan',
        'sapporo': 'Japan', 'fukuoka': 'Japan', 'kobe': 'Japan', 'kyoto': 'Japan',
        'kawasaki': 'Japan', 'saitama': 'Japan',
        
        # Indian cities
        'mumbai': 'India', 'delhi': 'India', 'bangalore': 'India', 'hyderabad': 'India',
        'ahmedabad': 'India', 'chennai': 'India', 'kolkata': 'India', 'surat': 'India',
        'pune': 'India', 'jaipur': 'India', 'lucknow': 'India', 'kanpur': 'India',
        
        # Other major cities
        'singapore': 'Singapore', 'hong kong': 'Hong Kong', 'taipei': 'Taiwan',
        'seoul': 'South Korea', 'bangkok': 'Thailand', 'kuala lumpur': 'Malaysia',
        'jakarta': 'Indonesia', 'manila': 'Philippines', 'ho chi minh city': 'Vietnam',
        'hanoi': 'Vietnam', 'amsterdam': 'Netherlands', 'brussels': 'Belgium',
        'zurich': 'Switzerland', 'geneva': 'Switzerland', 'vienna': 'Austria',
        'stockholm': 'Sweden', 'oslo': 'Norway', 'copenhagen': 'Denmark',
        'helsinki': 'Finland', 'dublin': 'Ireland', 'madrid': 'Spain',
        'barcelona': 'Spain', 'rome': 'Italy', 'milan': 'Italy', 'naples': 'Italy',
        'lisbon': 'Portugal', 'athens': 'Greece', 'warsaw': 'Poland',
        'prague': 'Czech Republic', 'budapest': 'Hungary', 'bucharest': 'Romania',
        'sofia': 'Bulgaria', 'zagreb': 'Croatia', 'tallinn': 'Estonia',
        'riga': 'Latvia', 'vilnius': 'Lithuania', 'mexico city': 'Mexico',
        'sao paulo': 'Brazil', 'rio de janeiro': 'Brazil', 'buenos aires': 'Argentina',
        'santiago': 'Chile', 'lima': 'Peru', 'bogota': 'Colombia',
        'johannesburg': 'South Africa', 'cape town': 'South Africa',
        'auckland': 'New Zealand', 'wellington': 'New Zealand'
    }
    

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
    industry_type: Optional[str] = None
    company_size: Optional[str] = None
    headquarters: Optional[str] = None
    founded: Optional[str] = None
    locations: Optional[List[str]] = None
    raw_locations_data: Optional[str] = None  # New field for complete LinkedIn locations data
    unique_countries_count: Optional[int] = None
    countries_breakdown: Optional[Dict[str, int]] = None  # Detailed country breakdown with counts
    address: Optional[AddressDetails] = None
    scraped_at: Optional[datetime] = None


async def scrape_company_details(url: str) -> CompanyDetails:
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=[
                '--disable-dev-shm-usage',
                '--no-sandbox',
                '--disable-gpu',
                '--disable-background-networking',
                '--disable-background-timer-throttling',
                '--disable-client-side-phishing-detection',
                '--disable-default-apps',
                '--disable-hang-monitor',
                '--disable-popup-blocking',
                '--disable-prompt-on-repost',
                '--metrics-recording-only',
                '--no-first-run',
                '--safebrowsing-disable-auto-update'
            ]
        )
        context = await browser.new_context(
            viewport={'width': 1920, 'height': 1080},
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        )
        # Apply network optimizations early
        await apply_network_optimizations(context)
        
        try:
            page = await context.new_page()
            await page.goto(url, wait_until='domcontentloaded', timeout=120000)
            try:
                await page.wait_for_selector('h1, .org-top-card-summary, [data-test-id="about-us__title"]', timeout=4000)
            except Exception:
                await page.wait_for_timeout(1500)
            
            # Scroll to load dynamic content
            await page.evaluate("window.scrollTo(0, document.body.scrollHeight/3)")
            await page.wait_for_timeout(2000)
            
            company_data = {}
            
            # Avoid full page HTML dump to reduce memory/CPU
            
            # Extract company name
            try:
                name_selectors = [
                    'h1[data-test-id="about-us__title"]',
                    'h1[data-test-id="hero__title"]',
                    'h1.top-card-layout__title',
                    'h1.org-top-card-summary__title'
                ]
                for selector in name_selectors:
                    name_elem = await page.query_selector(selector)
                    if name_elem:
                        company_data['name'] = await name_elem.inner_text()
                        break
            except:
                pass
            
            # Extract description
            try:
                desc_selectors = [
                    '[data-test-id="about-us__description"]',
                    '.org-top-card-summary__tagline',
                    '.top-card-layout__headline'
                ]
                for selector in desc_selectors:
                    desc_elem = await page.query_selector(selector)
                    if desc_elem:
                        company_data['description'] = await desc_elem.inner_text()
                        break
            except:
                pass
            
            # Extract followers
            try:
                followers_selectors = [
                    '[data-test-id="hero__followers-count"]',
                    '.org-top-card-summary__followers-count',
                    '.top-card-layout__followers-count',
                    '.top-card-layout__first-subline'
                ]
                for selector in followers_selectors:
                    followers_elem = await page.query_selector(selector)
                    if followers_elem:
                        text = await followers_elem.inner_text()
                        company_data['followers'] = extract_int_from_text(text)
                        break
            except:
                pass
            # Extract about section details
            try:
                # Click on "About" tab if available
                about_tab = await page.query_selector('a[href*="/about/"]')
                if (about_tab):
                    await about_tab.click()
                    try:
                        await page.wait_for_selector('[data-test-id="about-us__description"], .org-about-us-organization-description__text', timeout=4000)
                    except Exception:
                        await page.wait_for_timeout(1500)
                
                # Extract about us text
                about_selectors = [
                    '[data-test-id="about-us__description"]',
                    '.org-about-us-organization-description__text',
                    '.about-us__description'
                ]
                               
               

                for selector in about_selectors:
                    about_elem = await page.query_selector(selector)
                    if about_elem:
                        company_data['about_us'] = await about_elem.inner_text()
                        break
                
                #<a class="link-no-visited-state hover:no-underline" data-tracking-control-name="about_website" href="https://www.linkedin.com/redir/redirect?url=http%3A%2F%2Fwww%2Eccjk%2Ecom&amp;urlhash=InB9&amp;trk=about_website" target="_blank" rel="noopener" data-tracking-will-navigate="" aria-describedby="websiteLinkDescription">
                # Extract company details
                detail_selectors = {
                    'website': [
                        '[data-tracking-control-name="about_website"]',
                        '[data-test-id="about-us__website"]',
                        '[data-test-id="about-us_website"]',
                        '.org-about-us-company-module_website',
                        '.org-about-us-company-module__website a',
                        '.org-about-us-company-module__website'
                    ],
                    'industry': [
                        '[data-test-id="about-us_industry"]', 
                        '.org-about-us-company-module_industry',
                        '.org-about-us-company-module__industry',
                        '.org-about-us-company-module__industry-text',
                        '[data-test-id="about-us__industry"]'
                    ],
                    'company_size': [
                        '[data-test-id="about-us_size"]', 
                        '.org-about-us-company-module_company-staff-count-range',
                        '.org-about-us-company-module__company-staff-count-range',
                        '.org-about-us-company-module__company-staff-count',
                        '[data-test-id="about-us__size"]'
                    ],
                    'headquarters': [
                        '[data-test-id="about-us_headquarters"]', 
                        '.org-about-us-company-module_headquarters',
                        '.org-about-us-company-module__headquarters',
                        '.org-about-us-company-module__headquarters-text',
                        '[data-test-id="about-us__headquarters"]'
                    ],
                    'founded': [
                        '[data-test-id="about-us_founded"]',
                        '.org-about-us-company-module_founded-date',
                        '.font-sans.px-0.25',
                        '.org-about-us-company-module__founded-date',
                        '[data-test-id="about-us__founded"]',
                        '.org-about-us-company-module__founded',
                        '.org-about-us-company-module__founded-year',
                        '.org-about-us-company-module__founded-date-text',
                        '.org-about-us-company-module__founded-date-value'
                    ]
                }
                
                for field, selectors in detail_selectors.items():
                    for selector in selectors:
                        try:
                            elem = await page.query_selector(selector)
                            if elem:
                                text = await elem.inner_text()
                                if text and text.strip():
                                    # Clean field labels for specific fields
                                    if field in ['website', 'industry', 'company_size', 'headquarters', 'founded']:
                                        company_data[field] = clean_field_text(text)
                                    else:
                                        company_data[field] = text.strip()
                                    break
                        except Exception as e:
                            continue
                
                if not company_data.get('industry'):
                    try:
                        # Look for industry in different sections
                        industry_selectors = [
                            '.org-top-card-summary-info-list__info-item',
                            '.org-about-company-module__industry',
                            '.org-about-us-company-module__industry'
                        ]
                        for selector in industry_selectors:
                            elem = await page.query_selector(selector)
                            if elem:
                                text = await elem.inner_text()
                                if text and 'industry' in text.lower():
                                    company_data['industry'] = clean_field_text(text)
                                    break
                    except:
                        pass
                
                if not company_data.get('company_size'):
                    try:
                        # Look for company size in different formats
                        size_selectors = [
                            '.org-about-company-module__company-staff-count',
                            '.org-top-card-summary-info-list__info-item',
                            '.org-about-us-company-module__company-staff-count'
                        ]
                        for selector in size_selectors:
                            elem = await page.query_selector(selector)
                            if elem:
                                text = await elem.inner_text()
                                if text and any(word in text.lower() for word in ['employee', 'staff', 'people', 'member']):
                                    company_data['company_size'] = clean_field_text(text)
                                    break
                    except:
                        pass
                
                if not company_data.get('headquarters'):
                    try:
                        # Look for headquarters in different sections
                        hq_selectors = [
                            '.org-about-company-module__headquarters',
                            '.org-top-card-summary-info-list__info-item',
                            '.org-about-us-company-module__headquarters'
                        ]
                        for selector in hq_selectors:
                            elem = await page.query_selector(selector)
                            if elem:
                                text = await elem.inner_text()
                                if text and any(word in text.lower() for word in ['headquarters', 'location', 'address', 'city']):
                                    company_data['headquarters'] = clean_field_text(text)
                                    break
                    except:
                        pass
                
                if not company_data.get('founded'):
                    print("No founded date found with primary selectors, trying fallback...")
                    try:
                        # Look for founded date in different sections
                        founded_selectors = [
                            '.org-top-card-summary-info-list__info-item',
                            '.org-about-company-module__founded',
                            '.org-about-us-company-module__founded',
                            '.org-about-us-company-module__founded-year',
                            '.org-top-card-summary__info-list .org-top-card-summary-info-list__info-item',
                            '.org-about-us-company-module__founded-date',
                            '.org-about-us-company-module__founded-date-text'
                        ]
                        for selector in founded_selectors:
                            elem = await page.query_selector(selector)
                            if elem:
                                text = await elem.inner_text()
                                print(f"Fallback founded selector '{selector}' found text: '{text}'")
                                if text and any(word in text.lower() for word in ['founded', 'established', 'since', 'year', 'started']):
                                    cleaned_text = clean_field_text(text)
                                    if cleaned_text:
                                        company_data['founded'] = cleaned_text
                                        print(f"Added founded date: {cleaned_text}")
                                        break
                    except Exception as e:
                        print(f"Error in fallback founded extraction: {e}")
                        pass
                
                # Extract specialties
                try:
                    specialties_elem = await page.query_selector('[data-test-id="about-us__specialties"]')
                    if not specialties_elem:
                        specialties_elem = await page.query_selector('.org-about-us-company-module__specialities')
                    
                    if specialties_elem:
                        specialties_text = await specialties_elem.inner_text()
                        company_data['specialties'] = [s.strip() for s in specialties_text.split(',')]
                except:
                    pass
                    
            except:
                pass
            try:
                location_selectors=[
                    '[data-test-id="about-us__locations"]',
                    '.org-about-us-company-module__locations',
                    '.link-no-visited-state',
                    '.org-about-us-company-module__location',
                    '.org-about-us-company-module__location-text',
                    '.org-about-us-company-module__location-item'
                ]
                company_data['locations']=[]
                raw_location_texts = []  # Store raw location data for the new field
                
                # Debug: Print what we're looking for
                print(f"Looking for locations with selectors: {location_selectors}")
                
                for selector in location_selectors:
                    location_elems=await page.query_selector_all(selector)
                    print(f"Found {len(location_elems)} elements with selector: {selector}")
                    
                    if location_elems:
                        for el in location_elems:
                            try:
                                text = (await el.inner_text()).strip()
                                href = await el.get_attribute('href')
                                tag_name = await el.get_attribute('tagName')
                                
                                print(f"Location element - text: '{text}', href: '{href}', tag: {tag_name}")
                                
                                # Store raw location text for the new field
                                if text and text not in raw_location_texts:
                                    raw_location_texts.append(text)
                                
                                # Special handling for "Get directions" links - extract address from URL
                                if text and text.lower().strip() == 'get directions' and href:
                                    # Extract location from URL parameter
                                    try:
                                        import urllib.parse
                                        parsed_url = urllib.parse.urlparse(href)
                                        query_params = urllib.parse.parse_qs(parsed_url.query)
                                        
                                        if 'where' in query_params:
                                            location_from_url = query_params['where'][0]
                                            # URL decode and clean the location
                                            location_from_url = urllib.parse.unquote(location_from_url)
                                            # Replace + with spaces
                                            location_from_url = location_from_url.replace('+', ' ')
                                            
                                            # Clean up the location
                                            if location_from_url and len(location_from_url) > 5:
                                                print(f"Extracted location from URL: {location_from_url}")
                                                
                                                # Store raw location for debugging
                                                if location_from_url not in raw_location_texts:
                                                    raw_location_texts.append(location_from_url)
                                                
                                                # Use clean_location_data function
                                                cleaned_location = clean_location_data(location_from_url)
                                                if cleaned_location and cleaned_location not in company_data['locations']:
                                                    company_data['locations'].append(cleaned_location)
                                                    print(f"Added location from Get directions URL: {cleaned_location}")
                                                elif not cleaned_location:
                                                    # If clean_location_data rejected it, try minimal processing
                                                    # Split and take meaningful parts
                                                    parts = location_from_url.split()
                                                    if len(parts) >= 3:  # At least street, city, country
                                                        # Take first few parts as street, last parts as location
                                                        if len(parts) >= 5:
                                                            street_part = ' '.join(parts[:3])  # First 3 parts as street
                                                            location_part = ' '.join(parts[3:])  # Rest as location
                                                            combined = f"{street_part}, {location_part}"
                                                        else:
                                                            combined = location_from_url
                                                        
                                                        if combined not in company_data['locations']:
                                                            company_data['locations'].append(combined)
                                                            print(f"Added processed location from URL: {combined}")
                                    except Exception as url_error:
                                        print(f"Error extracting location from URL: {url_error}")
                                
                                # Use the clean_location_data function for regular text
                                cleaned_location = clean_location_data(text)
                                if cleaned_location and cleaned_location not in company_data['locations']:
                                    company_data['locations'].append(cleaned_location)
                                    print(f"Added location: {cleaned_location}")
                            except Exception as e:
                                print(f"Error processing location element: {e}")
                                continue
                        
                        if company_data['locations']:
                            break
                
                # If no locations found, try alternative approach with the clean function
                if not company_data['locations']:
                    print("No locations found with primary selectors, trying fallback...")
                    try:
                        # Look for location information in the main company info
                        location_info_selectors = [
                            '.org-top-card-summary-info-list__info-item',
                            '.org-about-us-company-module__location-info',
                            '.org-about-us-company-module__location-details',
                            '.org-top-card-summary__info-list .org-top-card-summary-info-list__info-item',
                            '.org-about-us-company-module__location',
                            '.org-about-us-company-module__location-item'
                        ]
                        for selector in location_info_selectors:
                            elem = await page.query_selector(selector)
                            if elem:
                                text = await elem.inner_text()
                                print(f"Fallback location selector '{selector}' found text: '{text}'")
                                
                                # Store raw location text for the new field
                                if text and text not in raw_location_texts:
                                    raw_location_texts.append(text)
                                
                                # Only accept text that clearly looks like a location
                                if text and any(word in text.lower() for word in ['headquarters', 'location', 'address', 'city', 'country', 'district', 'province', 'state']):
                                    # Extract only the location part, not the label
                                    lines = text.split('\n')
                                    for line in lines:
                                        line = line.strip()
                                        if line:
                                            # Use the clean_location_data function
                                            cleaned_text = clean_location_data(line)
                                            if cleaned_text and cleaned_text not in company_data['locations']:
                                                company_data['locations'].append(cleaned_text)
                                                print(f"Added fallback location: {cleaned_text}")
                                                break
                                    if company_data['locations']:
                                        break
                    except Exception as e:
                        print(f"Error in fallback location extraction: {e}")
                        pass
                
                # Comprehensive fallback: Look for any text that might contain company info
                if not company_data.get('founded') or not company_data['locations']:
                    print("Trying comprehensive fallback for company info...")
                    try:
                        # Look at the main company info section
                        main_info_selectors = [
                            '.org-top-card-summary__info-list',
                            '.org-about-us-company-module',
                            '.org-top-card-summary-info-list'
                        ]
                        
                        for selector in main_info_selectors:
                            info_container = await page.query_selector(selector)
                            if info_container:
                                # Get all text from this container
                                container_text = await info_container.inner_text()
                                print(f"Container '{selector}' text: '{container_text}'")
                                
                                # Look for founded date patterns
                                if not company_data.get('founded'):
                                    founded_patterns = [
                        r'founded\s*:?\s*(\d{4})',
                        r'established\s*:?\s*(\d{4})',
                        r'since\s*:?\s*(\d{4})',
                        r'started\s*:?\s*(\d{4})',
                        r'(\d{4})\s*[-–]\s*founded',
                        r'(\d{4})\s*[-–]\s*established'
                    ]
                                    for pattern in founded_patterns:
                                        match = re.search(pattern, container_text, re.IGNORECASE)
                                        if match:
                                            company_data['founded'] = match.group(1)
                                            print(f"Found founded date with pattern '{pattern}': {match.group(1)}")
                                            break
                                
                                # Look for location patterns with the clean function
                                if not company_data['locations']:
                                    # Store raw container text for the new field
                                    if container_text and container_text not in raw_location_texts:
                                        raw_location_texts.append(container_text)
                                    
                                    # Split by common separators and look for location-like text
                                    lines = container_text.split('\n')
                                    for line in lines:
                                        line = line.strip()
                                        if line:
                                            # Use the clean_location_data function
                                            cleaned_line = clean_location_data(line)
                                            if cleaned_line and cleaned_line not in company_data['locations']:
                                                company_data['locations'].append(cleaned_line)
                                                print(f"Added location from comprehensive search: {cleaned_line}")
                                
                                break
                    except Exception as e:
                        print(f"Error in comprehensive fallback: {e}")
                        pass
                
                # Last resort: Analyze the entire page content for company information
                if not company_data.get('founded') or not company_data['locations']:
                    print("Last resort: Analyzing entire page content...")
                    try:
                        # Get the entire page content
                        page_content = await page.content()
                        
                        # Look for founded date in the entire page
                        if not company_data.get('founded'):
                            # More aggressive patterns for founding date
                            aggressive_founded_patterns = [
                                r'founded\s*:?\s*(\d{4})',
                                r'established\s*:?\s*(\d{4})',
                                r'since\s*:?\s*(\d{4})',
                                r'started\s*:?\s*(\d{4})',
                                r'(\d{4})\s*[-–]\s*founded',
                                r'(\d{4})\s*[-–]\s*established',
                                r'(\d{4})\s*[-–]\s*started',
                                r'founded\s*in\s*(\d{4})',
                                r'established\s*in\s*(\d{4})',
                                r'(\d{4})\s*[-–]\s*incorporated',
                                r'incorporated\s*(\d{4})',
                                r'(\d{4})\s*[-–]\s*created',
                                r'created\s*(\d{4})'
                            ]
                            
                            for pattern in aggressive_founded_patterns:
                                matches = re.findall(pattern, page_content, re.IGNORECASE)
                                if matches:
                                    # Take the first match that looks like a reasonable year
                                    for match in matches:
                                        year = int(match)
                                        if 1800 <= year <= 2030:  # Reasonable year range
                                            company_data['founded'] = str(year)
                                            print(f"Found founded date with aggressive pattern '{pattern}': {year}")
                                            break
                                    if company_data.get('founded'):
                                        break
                        
                        # Look for locations in the entire page with the clean function
                        if not company_data['locations']:
                            # Look for location patterns in the page content
                            location_patterns = [
                                r'([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*,\s*[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)',
                                r'headquarters[:\s]+([^,\n]+)',
                                r'location[:\s]+([^,\n]+)',
                                r'address[:\s]+([^,\n]+)',
                                r'based\s+in\s+([^,\n]+)',
                                r'located\s+in\s+([^,\n]+)'
                            ]
                            
                            for pattern in location_patterns:
                                matches = re.findall(pattern, page_content, re.IGNORECASE)
                                for match in matches:
                                    if isinstance(match, tuple):
                                        location_text = ', '.join(match)
                                    else:
                                        location_text = match
                                    
                                    # Use the clean_location_data function
                                    cleaned_location = clean_location_data(location_text)
                                    if cleaned_location and cleaned_location not in company_data['locations']:
                                        company_data['locations'].append(cleaned_location)
                                        print(f"Found location with pattern '{pattern}': {cleaned_location}")
                                
                                if company_data['locations']:
                                    break
                    
                    except Exception as e:
                        print(f"Error in last resort extraction: {e}")
                        pass
                
                # Enhanced location processing - Ensure all location data is captured
                # Process raw location texts to extract all possible locations
                if raw_location_texts:
                    print(f"Processing {len(raw_location_texts)} raw location texts for final extraction...")
                    
                    # Store complete raw data
                    company_data['raw_locations_data'] = '\n\n---\n\n'.join(raw_location_texts)
                    print(f"Stored raw location data: {company_data['raw_locations_data'][:200]}...")
                    
                    # Extract additional locations from raw data if main extraction missed them
                    for raw_text in raw_location_texts:
                        if raw_text and raw_text.strip():
                            # Split by lines and process each line
                            lines = raw_text.split('\n')
                            for line in lines:
                                line = line.strip()
                                if line and len(line) > 2:
                                    # Skip lines that are clearly not locations
                                    skip_patterns = [
                                        'see all', 'view all', 'show more', 'linkedin', 'company',
                                        'follow', 'connect', 'about', 'employees', 'updates',
                                        'posts', 'jobs', 'people', 'admin', 'insights'
                                    ]
                                    
                                    if not any(pattern in line.lower() for pattern in skip_patterns):
                                        # Use clean_location_data to validate and clean
                                        cleaned_line = clean_location_data(line)
                                        if cleaned_line and cleaned_line not in company_data['locations']:
                                            company_data['locations'].append(cleaned_line)
                                            print(f"Added location from raw data: {cleaned_line}")
                    
                    # If we still don't have any locations, try a more aggressive approach
                    if not company_data['locations']:
                        print("No locations found yet, trying aggressive extraction...")
                        # Look for any text that contains city/country patterns
                        combined_text = ' '.join(raw_location_texts)
                        
                        # Extract potential location patterns
                        location_patterns = [
                            r'([A-Za-z\s]+,\s*[A-Za-z\s]+,\s*[A-Z]{2,3})',  # City, State, Country
                            r'([A-Za-z\s]+,\s*[A-Z]{2,3})',  # City, Country
                            r'([A-Za-z\s]+,\s*[A-Za-z\s]+)',  # City, State/Country
                        ]
                        
                        for pattern in location_patterns:
                            matches = re.findall(pattern, combined_text)
                            for match in matches:
                                if isinstance(match, str) and len(match) > 3:
                                    cleaned_match = clean_location_data(match)
                                    if cleaned_match and cleaned_match not in company_data['locations']:
                                        company_data['locations'].append(cleaned_match)
                                        print(f"Added location via pattern matching: {cleaned_match}")
                                        
                            if company_data['locations']:  # Break if we found locations
                                break
                else:
                    company_data['raw_locations_data'] = None
                    
                # Additional aggressive location extraction methods
                if not company_data['locations']:
                    print("Trying aggressive location search methods...")
                    
                    # Method 1: Search for any text that looks like locations in the page
                    try:
                        # Get all text elements that might contain location info
                        all_text_elements = await page.query_selector_all('div, span, p, li')
                        
                        for element in all_text_elements:
                            try:
                                text = await element.inner_text()
                                if text and len(text.strip()) > 2:
                                    text = text.strip()
                                    
                                    # Store raw text for debugging
                                    if text not in raw_location_texts:
                                        raw_location_texts.append(text)
                                    
                                    # Look for patterns that suggest location data
                                    location_keywords = [
                                        'headquarters', 'office', 'location', 'address', 'based in',
                                        'city', 'country', 'street', 'avenue', 'road', 'building',
                                        'floor', 'suite', 'district', 'region', 'province', 'state'
                                    ]
                                    
                                    # Country codes and names
                                    country_indicators = [
                                        'us', 'usa', 'uk', 'ca', 'canada', 'au', 'australia',
                                        'pk', 'pakistan', 'in', 'india', 'cn', 'china', 'jp', 'japan',
                                        'ae', 'uae', 'dubai', 'sg', 'singapore', 'de', 'germany',
                                        'fr', 'france', 'it', 'italy', 'es', 'spain', 'br', 'brazil'
                                    ]
                                    
                                    # Check if text contains location indicators
                                    text_lower = text.lower()
                                    has_location_keyword = any(keyword in text_lower for keyword in location_keywords)
                                    has_country_indicator = any(country in text_lower for country in country_indicators)
                                    has_comma_structure = ',' in text and len(text.split(',')) >= 2
                                    
                                    if has_location_keyword or has_country_indicator or has_comma_structure:
                                        # Try to clean this as a location
                                        potential_location = text
                                        
                                        # Remove common prefixes
                                        prefixes_to_remove = [
                                            'headquarters:', 'hq:', 'location:', 'address:', 'office:',
                                            'based in:', 'located in:', 'offices in:', 'presence in:'
                                        ]
                                        
                                        for prefix in prefixes_to_remove:
                                            if potential_location.lower().startswith(prefix):
                                                potential_location = potential_location[len(prefix):].strip()
                                        
                                        # Try to extract location using a more lenient approach
                                        if potential_location and len(potential_location) > 3:
                                            # Split by newlines and process each line
                                            lines = potential_location.split('\n')
                                            for line in lines:
                                                line = line.strip()
                                                if line and len(line) > 3:
                                                    # More lenient location validation
                                                    if ((',' in line and len(line.split(',')) >= 2) or 
                                                        any(country in line.lower() for country in country_indicators) or
                                                        any(keyword in line.lower() for keyword in ['street', 'road', 'avenue', 'building', 'floor', 'suite'])):
                                                        
                                                        # Try to clean this line
                                                        cleaned_location = clean_location_data(line)
                                                        if cleaned_location and cleaned_location not in company_data['locations']:
                                                            company_data['locations'].append(cleaned_location)
                                                            print(f"Added location via aggressive search: {cleaned_location}")
                                                        elif not cleaned_location and line and line not in company_data['locations']:
                                                            # If clean_location_data rejected it, try a minimal cleanup
                                                            minimal_clean = line.strip()
                                                            # Remove obvious navigation text
                                                            nav_terms = ['see all', 'view all', 'show more', 'load more', 'click here']
                                                            if not any(term in minimal_clean.lower() for term in nav_terms):
                                                                if (',' in minimal_clean or 
                                                                    any(country in minimal_clean.lower() for country in country_indicators)):
                                                                    company_data['locations'].append(minimal_clean)
                                                                    print(f"Added location via minimal cleanup: {minimal_clean}")
                                            
                                            if len(company_data['locations']) >= 5:  # Limit to avoid too many results
                                                break
                                        
                            except Exception as e:
                                continue
                                
                        if company_data['locations']:
                            print(f"Aggressive search found {len(company_data['locations'])} locations")
                            
                    except Exception as e:
                        print(f"Error in aggressive location search: {e}")
                    
                    # Method 2: Search in page source for location patterns
                    if not company_data['locations']:
                        print("Trying HTML source analysis for locations...")
                        try:
                            page_source = await page.content()
                            
                            # Look for common location patterns in HTML
                            location_patterns = [
                                r'([A-Za-z\s]+,\s*[A-Za-z\s]*,\s*(?:US|USA|UK|CA|AU|PK|IN|CN|SG|AE|UAE|DE|FR))',
                                r'([A-Za-z\s]+,\s*(?:California|New York|Texas|Florida|Ontario|London|Paris|Dubai|Singapore|Mumbai|Beijing))',
                                r'([A-Za-z\s]+,\s*[A-Z]{2}\s*\d{5})',  # US zip code format
                                r'([A-Za-z\s]+,\s*[A-Z]\d[A-Z]\s*\d[A-Z]\d)',  # Canadian postal code
                                r'(\d+\s+[A-Za-z\s]+(?:Street|St|Road|Rd|Avenue|Ave|Boulevard|Blvd))',  # Street addresses
                            ]
                            
                            for pattern in location_patterns:
                                matches = re.findall(pattern, page_source, re.IGNORECASE)
                                for match in matches:
                                    if isinstance(match, str) and len(match.strip()) > 5:
                                        potential_location = match.strip()
                                        # Clean up HTML entities and tags
                                        potential_location = re.sub(r'&[^;]+;', ' ', potential_location)
                                        potential_location = re.sub(r'<[^>]+>', ' ', potential_location)
                                        potential_location = re.sub(r'\s+', ' ', potential_location).strip()
                                        
                                        if potential_location not in company_data['locations']:
                                            company_data['locations'].append(potential_location)
                                            print(f"Added location from HTML analysis: {potential_location}")
                                        
                                        if len(company_data['locations']) >= 3:  # Limit results
                                            break
                                            
                                if company_data['locations']:
                                    break
                                    
                        except Exception as e:
                                print(f"Error in HTML source analysis: {e}")
                
                # Final fallback - if no locations found anywhere, extract from headquarters
                if not company_data['locations'] and company_data.get('headquarters'):
                    print("No locations found, using headquarters as fallback...")
                    cleaned_hq = clean_location_data(company_data['headquarters'])
                    if cleaned_hq:
                        company_data['locations'].append(cleaned_hq)
                        print(f"Added headquarters as location: {cleaned_hq}")
                    else:
                        # If clean_location_data rejected headquarters, add it anyway
                        if company_data['headquarters'].strip():
                            company_data['locations'].append(company_data['headquarters'].strip())
                            print(f"Added raw headquarters as location: {company_data['headquarters'].strip()}")
                
                print(f"Final locations found: {len(company_data['locations'])} locations")
                for i, loc in enumerate(company_data['locations'], 1):
                    print(f"  {i}. {loc}")
                        
            except Exception as e:
                print(f"Error in main location extraction: {e}")
                pass
            
            # Extract employee count
            try:
                employees_selectors = [
                    '[data-test-id="hero__employees-count"]',
                    '.org-top-card-summary__employees-count',
                    '.face-pile__text'
                ]
                for selector in employees_selectors:
                    employees_elem = await page.query_selector(selector)
                    if employees_elem:
                        text = await employees_elem.inner_text()
                        company_data['associated_members'] = extract_int_from_text(text)
                        break
            except:
                pass
            
            # Extract employees (limited to first few)
            try:
                # Try to find people section
                people_link = await page.query_selector('a[href*="/people/"]')
                if people_link:
                    people_url = await people_link.get_attribute('href')
                    if people_url and not people_url.startswith('http'):
                        people_url = f"https://www.linkedin.com{people_url}"
                    await page.goto(people_url, wait_until='domcontentloaded', timeout=60000)
                    try:
                        await page.wait_for_selector('.org-people-profile-card', timeout=4000)
                    except Exception:
                        await page.wait_for_timeout(1500)
                    employees = []
                    employee_cards = await page.query_selector_all('.org-people-profile-card')
                    for card in employee_cards[:5]:  # Limit to 5 employees
                        emp = {}
                        try:
                            name_elem = await card.query_selector('.artdeco-entity-lockup__title')
                            if name_elem:
                                emp['name'] = await name_elem.inner_text()
                            title_elem = await card.query_selector('.artdeco-entity-lockup__subtitle')
                            if title_elem:
                                emp['title'] = await title_elem.inner_text()
                            profile_elem = await card.query_selector('a.app-aware-link')
                            if profile_elem:
                                emp['profile_url'] = await profile_elem.get_attribute('href')
                            if emp:
                                employees.append(emp)
                        except:
                            continue
                    company_data['employees'] = employees
            except:
                pass
            
            # Process address information - prioritize locations array for primary address
            primary_location = None
            
            print("=== Address Extraction Debug ===")
            
            # First priority: Use first location from locations array if available
            if company_data.get('locations') and len(company_data['locations']) > 0:
                primary_location = company_data['locations'][0]
                print(f"✓ Using first location from locations array: {primary_location}")
            else:
                print("✗ No locations array data available")
                
                # Second priority: Debug page content first and get potential address
                debug_found_address = await debug_page_content_for_address(page)
                if debug_found_address:
                    primary_location = debug_found_address
                    print(f"✓ Using address found by debug function: {debug_found_address}")
                else:
                    print("✗ Debug function did not find detailed address")
                    
                    # Third priority: Try to get detailed street-level address using new extractor
                    detailed_street_address = await extract_detailed_street_address(page)
                    if detailed_street_address:
                        primary_location = detailed_street_address
                        print(f"✓ Found detailed street address: {detailed_street_address}")
                    else:
                        print("✗ No detailed street address found")
                
                # Fourth priority: Try the enhanced address extractor 
                if not primary_location:
                    detailed_address = await extract_detailed_address_text(page)
                    if detailed_address:
                        primary_location = detailed_address
                        print(f"✓ Found detailed address: {detailed_address}")
                    else:
                        print("✗ No detailed address found")
                
                # Fifth priority: Use headquarters if available
                if not primary_location and company_data.get('headquarters'):
                    primary_location = company_data['headquarters']
                    print(f"✓ Using headquarters: {primary_location}")
                elif not company_data.get('headquarters'):
                    print("✗ No headquarters data found")

            if primary_location:
                print(f"Processing primary location: {primary_location}")
                address_details = process_address_details(primary_location)
                if address_details:
                    # Ensure street field is populated if we have any address info
                    if not address_details.street and primary_location:
                        # Fallback: use the primary location as street if AI parsing didn't extract it
                        address_details.street = primary_location
                    company_data['address'] = address_details
                    print(f"✓ Final address details: {address_details}")
                else:
                    print("✗ Failed to process address details ")
            else:
                print("✗ No primary location found - address will be null")
                
            print("=== End Address Debug ===")
            
            # Calculate unique countries count from processed locations with detailed reporting
            if company_data.get('locations') and len(company_data['locations']) > 0:
                print(f"Calculating unique countries from {len(company_data['locations'])} processed locations...")
                for i, location in enumerate(company_data['locations'], 1):
                    print(f"  Location {i}: {location}")
                
                # Extract countries and get detailed breakdown from processed locations
                countries_found = extract_countries_from_locations(company_data['locations'])
                
                if countries_found:
                    # Set unique countries count as the total number of different countries
                    company_data['unique_countries_count'] = len(countries_found)
                    print(f"✓ Found {len(countries_found)} unique countries:")
                    for country, count in countries_found.items():
                        print(f"  - {country}: {count} location(s)")
                    
                    # Add a detailed countries breakdown field
                    company_data['countries_breakdown'] = countries_found
                    print(f"✓ Countries breakdown: {countries_found}")
                    print(f"✓ Final unique_countries_count: {company_data['unique_countries_count']}")
                else:
                    # Fallback to the original count method using processed locations
                    fallback_count = count_unique_countries(company_data['locations'])
                    company_data['unique_countries_count'] = fallback_count
                    print(f"✓ Fallback country count from processed locations: {fallback_count}")
                    
                    # Try to create a basic breakdown even with fallback method
                    fallback_countries = {}
                    for location in company_data['locations']:
                        # Look for country codes or names in the location string
                        location_upper = location.upper()
                        if ' CN' in location_upper or location_upper.endswith(' CN'):
                            fallback_countries['China'] = fallback_countries.get('China', 0) + 1
                        elif ' PK' in location_upper or location_upper.endswith(' PK'):
                            fallback_countries['Pakistan'] = fallback_countries.get('Pakistan', 0) + 1
                        elif ' US' in location_upper or location_upper.endswith(' US'):
                            fallback_countries['United States'] = fallback_countries.get('United States', 0) + 1
                        elif ' UK' in location_upper or location_upper.endswith(' UK'):
                            fallback_countries['United Kingdom'] = fallback_countries.get('United Kingdom', 0) + 1
                        elif ' AU' in location_upper or location_upper.endswith(' AU'):
                            fallback_countries['Australia'] = fallback_countries.get('Australia', 0) + 1
                        elif ' CA' in location_upper or location_upper.endswith(' CA'):
                            fallback_countries['Canada'] = fallback_countries.get('Canada', 0) + 1
                        elif ' AE' in location_upper or location_upper.endswith(' AE'):
                            fallback_countries['United Arab Emirates'] = fallback_countries.get('United Arab Emirates', 0) + 1
                    
                    if fallback_countries:
                        # Update the count to match the actual number of unique countries found
                        company_data['unique_countries_count'] = len(fallback_countries)
                        company_data['countries_breakdown'] = fallback_countries
                        print(f"✓ Fallback countries breakdown: {fallback_countries}")
                        print(f"✓ Corrected unique_countries_count: {company_data['unique_countries_count']}")
            else:
                company_data['unique_countries_count'] = 0
                print("✗ No processed locations found - unique countries count set to 0")
            
            # AI Industry Classification with Priority on Industry Field
            try:
                ai_industry = classify_industry_by_field(
                    industry=company_data.get('industry'),
                    description=company_data.get('description'),
                    about_us=company_data.get('about_us'),
                    specialties=company_data.get('specialties')
                )
                company_data['industry_type'] = ai_industry
                print(f"Industry classification: '{company_data.get('industry')}' -> '{ai_industry}'")
            except Exception as e:
                print(f"Error in industry classification: {e}")
                company_data['industry_type'] = "General"
            
            company_data['scraped_at'] = datetime.now()
            
            # Debug: Print what was extracted
            print(f"Extracted data: {json.dumps(company_data, indent=2, default=str)}")
            

            # Try to map a country from the primary location
            if primary_location:
                company_data['address'].country = map_location_to_known_country(primary_location, KNOWN_COUNTRIES)
                if company_data['address'].country:
                    print(f"✓ Mapped address country: {company_data['address'].country}")
                else:
                    print("✗ No address country mapped from primary_location")
            else:
                # company_data['address']['country'] = None
                print("✗ No primary_location available to map address country")

            # Try to map a city from the primary location
            if primary_location:
                company_data['address'].city = map_location_to_known_city(primary_location, KNOWN_CITIES)
                if company_data['address'].city:
                    print(f"✓ Mapped company_city: {company_data['address'].city}")
                else:
                    print("✗ No company_city mapped from primary_location")
            else:
                # company_data['company_city'] = None
                print("✗ No primary_location available to map company_city")

            # Debug: Print what was extracted
            print(f"Extracted data: {json.dumps(company_data, indent=2, default=str)}")
            
            print(f"Debug: primary_location before mapping: {primary_location}")
            # Try to map a state from the primary location
            if primary_location:
                company_data['address'].state = map_location_to_known_state(primary_location, KNOWN_STATES)
                if company_data['address'].state:
                    print(f"✓ Mapped company_state: {company_data['address'].state}")
                else:
                    print("✗ No company_state mapped from primary_location")

            return CompanyDetails(**company_data)
            
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Error scraping company: {str(e)}")
        finally:
            await browser.close()

class AddressRequest(BaseModel):
    linkedin_url: HttpUrl

class IndustryClassificationRequest(BaseModel):
    description: str
    about_us: Optional[str] = None
    specialties: Optional[List[str]] = None

class IndustryClassificationResponse(BaseModel):
    industry: str
    confidence: str


@app.post("/scrape-company", response_model=CompanyDetails)
async def scrape_company(request: CompanyRequest):
    """Scrape company details from LinkedIn URL"""
    try:
        company_details = await scrape_company_details(str(request.linkedin_url))
        return company_details
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# New helper function to map location to known state
def map_location_to_known_state(location: str, known_states: List[str]) -> Optional[str]:
    normalized_location = location.lower()
    for state in known_states:
        # Use regex to find the whole word to avoid partial matches
        if re.search(r'\b' + re.escape(state.lower()) + r'\b', normalized_location):
            return state
    return None

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
