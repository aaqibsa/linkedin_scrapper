from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, HttpUrl
from typing import Optional, List, Dict
import asyncio
import re
from playwright.async_api import async_playwright
import json
import re
from typing import List, Optional
from datetime import datetime
from openai import OpenAI
import os
from typing import Optional
from dotenv import load_dotenv
load_dotenv()  # Load before OpenAI client init


client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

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

def classify_company_industry(description: str, about_us: str = None, specialties: List[str] = None) -> str:
    """
    Use AI to classify a company into one of the PCP industry categories based on description and other data.
    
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
        combined_text += description + " "
    if about_us:
        combined_text += about_us + " "
    if specialties:
        combined_text += " ".join(specialties) + " "
    
    if not combined_text.strip():
        return "General"
    
    # Create comprehensive prompt for industry classification
    prompt = f"""
    Analyze this company description and classify it into exactly one of these PCP industry categories:

    PCP Industry Categories:
    1. Business and Marketing - Advertising, PR, marketing, sales, business services, business software
    2. Automotive - Auto parts, dealers, repair, transportation, industrial automation
    3. Finance and Banking and Insurance - Banking, insurance, financial services, fintech
    4. Chemical - Chemical manufacturing, chemical products
    5. Electronics and Home Appliance - Consumer electronics, electrical manufacturing, home appliances
    6. Energy and Environment - Oil, gas, alternative energy, utilities, environmental services
    7. Tourism and Hotel and Catering - Hotels, travel, tourism, hospitality, restaurants
    8. Gaming and Video Games - Video games, gaming software, gaming hardware
    9. Medical and Healthcare - Medical devices, healthcare, pharmaceuticals, biotech, hospitals
    10. Government and NPO - Government agencies, non-profits, municipal services
    11. Legal and Contracts - Legal services, law firms, accounting, legal software
    12. Literary and Art and History - Fine art, performing arts, arts and crafts, cultural institutions
    13. Software and IT - Software development, IT services, web software, security software
    14. Telecommunications - Telecom services, telecom manufacturing, communication networks
    15. Ecommerce and Shipping - Online retail, B2B/B2C ecommerce, shipping services
    16. Technical and Engineering - Civil engineering, architecture, mechanical engineering, consulting
    17. Certificates - Certification services, credentialing
    18. Education and E-learning - Schools, universities, online education, training
    19. Patent and Intellectual Property - Patent services, IP law, innovation consulting
    20. Media and Entertainment - Entertainment, media, streaming, broadcasting
    21. General - Agriculture, retail, manufacturing, services not fitting other categories

    Company Description: {combined_text}

    Instructions:
    - Choose the MOST SPECIFIC category that best fits the company
    - If multiple categories could apply, choose the primary business focus
    - Consider the company's main products/services, not secondary offerings
    - Return ONLY the exact category name from the list above
    - Do not add explanations or additional text

    Selected Category: """

    try:
        response = client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.1,  # Low temperature for consistent classification
            max_tokens=50,
        )
        
        result = response.choices[0].message.content.strip()
        
        # Clean the result and validate it's a valid category
        valid_categories = [
            "Business and Marketing", "Automotive", "Finance and Banking and Insurance",
            "Chemical", "Electronics and Home Appliance", "Energy and Environment",
            "Tourism and Hotel and Catering", "Gaming and Video Games", "Medical and Healthcare",
            "Government and NPO", "Legal and Contracts", "Literary and Art and History",
            "Software and IT", "Telecommunications", "Ecommerce and Shipping",
            "Technical and Engineering", "Certificates", "Education and E-learning",
            "Patent and Intellectual Property", "Media and Entertainment", "General"
        ]
        
        # Find the best match (case-insensitive)
        for category in valid_categories:
            if category.lower() in result.lower():
                return category
        
        # If no exact match found, return General
        return "General"
        
    except Exception as e:
        print(f"Error in industry classification: {e}")
        return "General"

# Define AddressDetails class first
class AddressDetails(BaseModel):
    full_address: Optional[str] = None
    street: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None

# Helper to clean and validate location data

def process_address_details(text: str) -> Optional[AddressDetails]:
    """Process address information into structured components using OpenAI"""
    if not text or len(text) < 3:
        return None

    prompt = f"""
    Parse this address into its components according to these rules:
    1. Extract the full address exactly as provided
    2. CAREFULLY identify the street address:
       - Look for building numbers, street names, floor numbers, unit/suite numbers
       - Include business parks, office parks, industrial parks, technology parks
       - Include building names, towers, complexes, campuses
       - Include unit/suite/floor/room numbers (like #504, Suite 100, Floor 15)
       - Detect road types (Street, Avenue, Boulevard, Road, Lane, Lu, Dao, Jie, etc.)
       - Handle international street formats and naming conventions
       - Convert abbreviations (St → Street, Ave → Avenue, Rd → Road)
       - Include district or area names if they're part of the street location
       - For addresses like "#504 Shenzhen University-town Business park, Lishan Road" 
         include the full "#504 Shenzhen University-town Business park, Lishan Road"
    3. Extract the city name (like "Shenzhen", "Shen Zhen")
    4. Identify the state/province/region name (like "GuangDong", "Guangdong Province")
    5. ALWAYS determine the country name, even if abbreviated:
       - "CN" → "China"
       - "US" → "United States" 
       - "UK" → "United Kingdom"
       - "JP" → "Japan"
       - For Chinese cities, use "China"
       - For Japanese cities, use "Japan"
       - For US cities, use "United States"
       - For European cities, infer the correct country
    6. Format as JSON with these exact keys: full_address, street, city, state, country
    7. Street address processing rules:
       - NEVER return null for street if there's any building, park, or location information
       - Include business park names in the street field
       - Include building numbers, unit numbers, floor numbers
       - Include district names if they provide location context
       - Combine multiple address components into a comprehensive street field
       - For complex addresses, include all location-specific details in street field
    8. Expand ALL abbreviations in street names and country names
    9. For international addresses, use local format but include all components
    10. Handle postal codes properly (like "518055")
    11. IMPORTANT: For addresses with business parks, districts, and detailed location info,
        ensure the street field captures the complete location hierarchy

    Examples:
    - Input: "#504 Shenzhen University-town Business park, Lishan Road, Xili, Nanshan District, Shen Zhen, GuangDong 518055, CN"
      Output: {{
        "full_address": "#504 Shenzhen University-town Business park, Lishan Road, Xili, Nanshan District, Shen Zhen, GuangDong 518055, China",
        "street": "#504 Shenzhen University-town Business park, Lishan Road, Xili, Nanshan District",
        "city": "Shenzhen",
        "state": "Guangdong",
        "country": "China"
      }}
    
    - Input: "123 Main Street, Suite 100, San Francisco, CA 94105"
      Output: {{
        "full_address": "123 Main Street, Suite 100, San Francisco, California 94105, United States",
        "street": "123 Main Street, Suite 100",
        "city": "San Francisco",
        "state": "California",
        "country": "United States"
      }}

    Input Address: {text}

    Response Format:
    {{
        "full_address": "complete address as provided with expanded country name",
        "street": "complete street address including building, park, district details",
        "city": "city name",
        "state": "state/province name with expansions",
        "country": "full country name - ALWAYS provide country"
    }}
    """

    try:
        response = client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.0,
            max_tokens=200,
        )
        
        result = response.choices[0].message.content.strip()
        address_data = json.loads(result)
        return AddressDetails(**address_data)
    except Exception as e:
        print(f"Error processing address: {e}")
        return None

def clean_location_data(text: str) -> Optional[str]:
    """Clean and validate location data using OpenAI, returning only valid locations"""
    if not text or len(text) < 3 or len(text) > 100:
        return None
    
    # Initial cleaning (preserves your original preprocessing)
    cleaned_text = clean_field_text(text)
    if not cleaned_text:
        return None

    # Use OpenAI for advanced cleaning and validation
    prompt = f"""
    Process this location data from LinkedIn according to these rules:
    1. Extract only the physical location components
    2. Return in "City, State/Region, Country" format
    3. Expand abbreviations (CA → California)
    4. If not a valid location, return "None"
    5. Remove organizational terms like "Headquarters:"
    
    Examples:
    - "HQ: Mountain View, CA" → "Mountain View, California, United States"
    - "London UK" → "London, England, United Kingdom"
    - "Remote" → "None"
    
    Input: {cleaned_text}
    Output: """
    
    try:
        response = client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.0,
            max_tokens=50,
        )
        
        cleaned_text = response.choices[0].message.content.strip()
        
        # Validate OpenAI's response
        if cleaned_text.lower() in ["none", "invalid", ""]:
            return None
            
        # Ensure we have at least city-level information
        if "," not in cleaned_text:
            return None
            
        return cleaned_text
    
    except Exception as e:
        print(f"OpenAI location cleaning failed, falling back to original text: {e}")
        # Fallback to original cleaned_text if OpenAI fails
        return cleaned_text if any(indicator in cleaned_text.lower() 
                               for indicator in ['city', 'state', 'country', 'region']) else None
    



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
    Count unique countries from a list of locations using OpenAI.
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
    
    # Prepare prompt for OpenAI to analyze and count unique countries
    prompt = f"""
    Analyze these locations and count how many unique countries they represent.
    Rules:
    1. Extract the country from each location
    2. If country is missing but city/state is present, infer the most likely country
    3. Multiple locations in same country count as 1
    4. Return ONLY the final count as a number
    
    Examples:
    - ["New York, NY, USA", "San Francisco, California, USA"] → 1
    - ["London, UK", "Paris, France"] → 2
    - ["Berlin", "Munich"] → 1 (assuming Germany)
    
    Locations to analyze:
    {cleaned_locations}
    
    Final unique country count: """
    
    try:
        response = client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.0,
            max_tokens=10,
        )
        
        result = response.choices[0].message.content.strip()
        
        # Extract the first number found in the response
        match = re.search(r'\d+', result)
        if match:
            return int(match.group())
        return 1  # Fallback if no number found but we know there are locations
    
    except Exception as e:
        print(f"OpenAI country counting failed: {e}")
        # Fallback - count based on unique cleaned locations
        return len(set(cleaned_locations))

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
    unique_countries_count: Optional[int] = None
    address: Optional[AddressDetails] = None
    scraped_at: Optional[datetime] = None


async def scrape_company_details(url: str) -> CompanyDetails:
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            viewport={'width': 1920, 'height': 1080},
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        )
        
        try:
            page = await context.new_page()
            await page.goto(url, wait_until='networkidle', timeout=300000)
            await page.wait_for_timeout(5000)
            
            # Scroll to load dynamic content
            await page.evaluate("window.scrollTo(0, document.body.scrollHeight/3)")
            await page.wait_for_timeout(2000)
            
            company_data = {}
            
            # Get page content for parsing
            content = await page.content()
            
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
                    await page.wait_for_timeout(10000)
                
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
                
                # Extract company details
                detail_selectors = {
                    'website': [
                        '[data-test-id="about-us_website"]', 
                        '.org-about-us-company-module_website',
                        'a[href*="http"]:not([href*="linkedin.com"])',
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
                                    # Special handling for website - extract URL from href if it's a link
                                    if field == 'website' and elem.tag_name == 'a':
                                        href = await elem.get_attribute('href')
                                        if href and href.startswith('http'):
                                            company_data[field] = href
                                        else:
                                            company_data[field] = clean_field_text(text)
                                    else:
                                        # Clean field labels for specific fields
                                        if field in ['industry', 'company_size', 'headquarters', 'founded']:
                                            company_data[field] = clean_field_text(text)
                                        else:
                                            company_data[field] = text.strip()
                                    break
                        except Exception as e:
                            continue
                
                # Additional fallback extraction for company details
                if not company_data.get('website'):
                    try:
                        # Look for website in the main company info section
                        website_elem = await page.query_selector('a[href*="http"]:not([href*="linkedin.com"]):not([href*="mailto:"]):not([href*="tel:"])')
                        if website_elem:
                            href = await website_elem.get_attribute('href')
                            if href and href.startswith('http'):
                                company_data['website'] = href
                    except:
                        pass
                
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
                                
                                # Use the clean_location_data function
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
                    
                    await page.goto(people_url, wait_until='networkidle')
                    await page.wait_for_timeout(10000)
                    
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
            
            # Process address information - prioritize detailed street address
            primary_location = None
            
            print("=== Address Extraction Debug ===")
            
            # Debug page content first and get potential address
            debug_found_address = await debug_page_content_for_address(page)
            if debug_found_address:
                primary_location = debug_found_address
                print(f"✓ Using address found by debug function: {debug_found_address}")
            else:
                print("✗ Debug function did not find detailed address")
                
                # First priority: Try to get detailed street-level address using new extractor
                detailed_street_address = await extract_detailed_street_address(page)
                if detailed_street_address:
                    primary_location = detailed_street_address
                    print(f"✓ Found detailed street address: {detailed_street_address}")
                else:
                    print("✗ No detailed street address found")
            
            # Second priority: Try the enhanced address extractor 
            if not primary_location:
                detailed_address = await extract_detailed_address_text(page)
                if detailed_address:
                    primary_location = detailed_address
                    print(f"✓ Found detailed address: {detailed_address}")
                else:
                    print("✗ No detailed address found")
            
            # Third priority: Use headquarters if available
            if not primary_location and company_data.get('headquarters'):
                primary_location = company_data['headquarters']
                print(f"✓ Using headquarters: {primary_location}")
            elif not company_data.get('headquarters'):
                print("✗ No headquarters data found")
            
            # Last resort: Use first location from locations array
            if not primary_location and company_data.get('locations') and company_data['locations']:
                primary_location = company_data['locations'][0]
                print(f"✓ Using first location: {primary_location}")
            elif not company_data.get('locations'):
                print("✗ No locations data found")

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
                    print("✗ Failed to process address details with OpenAI")
            else:
                print("✗ No primary location found - address will be null")
                
            print("=== End Address Debug ===")
            
            # Calculate unique countries count from locations
            if company_data.get('locations'):
                company_data['unique_countries_count'] = count_unique_countries(company_data['locations'])
            else:
                company_data['unique_countries_count'] = 0
            
            # AI Industry Classification
            try:
                ai_industry = classify_company_industry(
                    description=company_data.get('description'),
                    about_us=company_data.get('about_us'),
                    specialties=company_data.get('specialties')
                )
                company_data['industry_type'] = ai_industry
                print(f"AI classified industry: {ai_industry}")
            except Exception as e:
                print(f"Error in AI industry classification: {e}")
                company_data['industry_type'] = "General"
            
            company_data['scraped_at'] = datetime.now()
            
            # Debug: Print what was extracted
            print(f"Extracted data: {json.dumps(company_data, indent=2, default=str)}")
            
            return CompanyDetails(**company_data)
            
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Error scraping company: {str(e)}")
        finally:
            await browser.close()

async def scrape_address_only(url: str) -> Optional[AddressDetails]:
    """Scrape only the address details from a LinkedIn company page"""
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            viewport={'width': 1920, 'height': 1080},
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        )
        
        try:
            page = await context.new_page()
            await page.goto(url, wait_until='networkidle', timeout=300000)
            await page.wait_for_timeout(5000)

            print(f"=== Address-Only Extraction Debug for {url} ===")
            
            # Debug page content and get potential address
            debug_found_address = await debug_page_content_for_address(page)
            if debug_found_address:
                address_text = debug_found_address
                print(f"✓ Using address found by debug function: {debug_found_address}")
            else:
                print("✗ Debug function did not find detailed address")

            # Click on "About" tab if available
            about_tab = await page.query_selector('a[href*="/about/"]')
            if about_tab:
                await about_tab.click()
                await page.wait_for_timeout(10000)
                print("✓ Clicked About tab")
            else:
                print("✗ No About tab found")

            address_text = None

            # First try to get detailed street-level address using the new specialized extractor
            if not address_text:
                try:
                    detailed_street = await extract_detailed_street_address(page)
                    if detailed_street:
                        address_text = detailed_street
                        print(f"✓ Found detailed street address: {detailed_street}")
                    else:
                        print("✗ No detailed street address found")
                except Exception as e:
                    print(f"✗ Error with detailed street extractor: {e}")

            # Second try: get detailed address from enhanced extractor
            if not address_text:
                try:
                    detailed = await extract_detailed_address_text(page)
                    if detailed:
                        address_text = detailed
                        print(f"✓ Found detailed address: {detailed}")
                    else:
                        print("✗ No detailed address found")
                except Exception as e:
                    print(f"✗ Error with detailed address extractor: {e}")

            # Third try: contact info sections
            if not address_text:
                contact_selectors = [
                    '[data-test-id="about-us__contact-info"]',
                    '.org-about-us-company-module__contact',
                    '.org-about-company-module__contact',
                    '.org-location-card',
                    '.org-top-card-primary-content__contact-info'
                ]

                for selector in contact_selectors:
                    try:
                        elem = await page.query_selector(selector)
                        if elem:
                            text = await elem.inner_text()
                            if text and any(word in text.lower() for word in ['address', 'location', 'street', 'suite', 'floor']):
                                address_text = clean_field_text(text)
                                print(f"✓ Found address from contact info: {address_text}")
                                break
                    except Exception:
                        continue

            # Fourth try: headquarters section
            if not address_text:
                hq_selectors = [
                    '[data-test-id="about-us_headquarters"]',
                    '.org-about-us-company-module_headquarters',
                    '.org-about-us-company-module__headquarters',
                    '.org-about-us-company-module__headquarters-text',
                    '[data-test-id="about-us__headquarters"]',
                    '.org-about-company-module__headquarters'
                ]
                
                for selector in hq_selectors:
                    try:
                        elem = await page.query_selector(selector)
                        if elem:
                            text = await elem.inner_text()
                            if text and text.strip():
                                headquarters = clean_field_text(text)
                                if headquarters:
                                    address_text = headquarters
                                    print(f"✓ Found address from headquarters: {address_text}")
                                    break
                    except Exception:
                        continue

            # Fifth try: location sections
            if not address_text:
                location_selectors = [
                    '[data-test-id="about-us__locations"]',
                    '.org-about-us-company-module__locations',
                    '.org-about-us-company-module__location',
                    '.org-about-us-company-module__location-text',
                    '.org-about-us-company-module__location-item'
                ]
                
                for selector in location_selectors:
                    try:
                        location_elem = await page.query_selector(selector)
                        if location_elem:
                            text = await location_elem.inner_text()
                            if text and text.strip():
                                location_text = clean_field_text(text)
                                if location_text:
                                    address_text = location_text
                                    print(f"✓ Found address from locations: {address_text}")
                                    break
                    except Exception:
                        continue

            # Sixth try: general page search
            if not address_text:
                try:
                    # Look for any text that might contain an address
                    page_content = await page.inner_text('body')
                    lines = page_content.split('\n')
                    
                    print("Searching page content for address patterns...")
                    
                    for line in lines:
                        line = line.strip()
                        # Skip common labels
                        if line.lower() in ['locations', 'primary', 'secondary', 'headquarters']:
                            continue
                            
                        if len(line) > 20:
                            # Specific pattern for business park addresses like "#504 Shenzhen University-town Business park"
                            if ('#' in line and 'business park' in line.lower() and 
                                any(road_type in line.lower() for road_type in ['road', 'street', 'avenue'])):
                                print(f"✓ Found business park address: {line}")
                                address_text = clean_field_text(line)
                                break
                            
                            # General address pattern
                            elif any(keyword in line.lower() for keyword in [
                                'business park', 'office park', 'technology park',
                                'suite', 'floor', 'building', 'street', 'road', 'avenue'
                            ]):
                                # Additional validation - must contain district or detailed info
                                if any(detail in line.lower() for detail in ['district', 'zone', 'area', '#', 'suite']):
                                    # Validate it's not just a city/country
                                    if not re.match(r'^[A-Za-z\s,]+\d{5,6}\s*,?\s*[A-Z]{2,}$', line):
                                        print(f"✓ Found detailed address: {line}")
                                        address_text = clean_field_text(line)
                                        break
                except Exception as e:
                    print(f"Error in general search: {e}")

            # Process the found address
            if address_text:
                print(f"Processing address text: {address_text}")
                processed = process_address_details(address_text)
                if processed:
                    print(f"✓ Successfully processed address: {processed}")
                    return processed
                else:
                    print("✗ Failed to process address with OpenAI")
                    # Fallback: return basic address structure
                    return AddressDetails(
                        full_address=address_text,
                        street=address_text,
                        city=None,
                        state=None,
                        country=None
                    )
            else:
                print("✗ No address text found at all")
            
            print("=== End Address-Only Debug ===")
            return None

        except Exception as e:
            print(f"Error scraping address: {str(e)}")
            return None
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


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
