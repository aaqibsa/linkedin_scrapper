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

# Helper to clean and validate location data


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
    company_size: Optional[str] = None
    headquarters: Optional[str] = None
    founded: Optional[str] = None
    locations: Optional[List[str]] = None
    unique_countries_count:Optional[int]=None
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
                if about_tab:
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
            
            # Calculate unique countries count from locations
            if company_data.get('locations'):
                company_data['unique_countries_count'] = count_unique_countries(company_data['locations'])
            else:
                company_data['unique_countries_count'] = 0
            
            company_data['scraped_at'] = datetime.now()
            
            # Debug: Print what was extracted
            print(f"Extracted data: {json.dumps(company_data, indent=2, default=str)}")
            
            return CompanyDetails(**company_data)
            
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Error scraping company: {str(e)}")
        finally:
            await browser.close()

@app.post("/scrape-company", response_model=CompanyDetails)
async def scrape_company(request: CompanyRequest):
    """Scrape company details from LinkedIn URL"""
    try:
        company_details = await scrape_company_details(str(request.linkedin_url))
        return company_details
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy", "timestamp": datetime.now()}

@app.get("/")
async def root():
    """Root endpoint with API info"""
    return {
        "message": "LinkedIn Company Scraper API",
        "version": "1.0.0",
        "endpoints": {
            "scrape_company": "POST /scrape-company",
            "health": "GET /health"
        }
    }
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
