

from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException
from selenium.webdriver.common.action_chains import ActionChains
import json
import time
import re
import os
import sys

def is_english_text(text):
    """Check if text is primarily English"""
    if not text:
        return False
    
    # Count English characters vs non-English
    english_chars = len(re.findall(r'[a-zA-Z]', text))
    total_chars = len(re.findall(r'[a-zA-Z\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF\u4E00-\u9FFF\u3040-\u309F\u30A0-\u30FF\uAC00-\uD7AF\u00C0-\u017F]', text))
    
    if total_chars == 0:
        return True
    
    english_ratio = english_chars / total_chars
    return english_ratio > 0.7  # At least 70% English

def clean_text(text):
    """Clean text by removing non-English content"""
    if not text:
        return ""
    
    # Remove all non-English characters (Arabic, Chinese, Japanese, Korean, European accented)
    text = re.sub(r'[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF\u4E00-\u9FFF\u3040-\u309F\u30A0-\u30FF\uAC00-\uD7AF\u00C0-\u017F]', '', text)
    
    # Remove UI elements
    ui_words = ['linkedin', 'jobs', 'people', 'follow', 'view', 'browse', 'open', 'show', 'get', 'join', 'sign', 'articles', 'learning', 'games', 'get the app', 'join now', 'sign in', 'see jobs', 'follow', 'view all', 'overview', 'life', 'about us', 'similar pages', 'browse jobs', 'open jobs', 'user agreement', 'privacy policy', 'cookie policy', 'microsoft store', 'open the app', 'by clicking continue', 'new to linkedin', 'show more similar pages', 'better on the app', 'don\'t have the app', 'sign in to see who you already know', 'or', 'continue']
    for word in ui_words:
        text = re.sub(word, '', text, flags=re.IGNORECASE)
    
    # Clean up extra whitespace
    text = re.sub(r'\s+', ' ', text).strip()
    
    return text

def extract_english_content(text_list):
    """Extract only English content from a list of text elements"""
    english_content = []
    
    for text in text_list:
        cleaned = clean_text(text)
        if cleaned and is_english_text(cleaned) and len(cleaned) > 10:
            english_content.append(cleaned)
    
    # Remove duplicates while preserving order
    seen = set()
    unique_content = []
    for item in english_content:
        if item not in seen:
            seen.add(item)
            unique_content.append(item)
    
    return unique_content

def setup_driver():
    """Setup Chrome driver with comprehensive settings"""
    import os
    import platform
    
    options = Options()
    options.add_argument("--headless")
    options.add_argument("--disable-gpu")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument("--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
    options.add_argument("--window-size=1920,1080")
    options.add_argument("--disable-web-security")
    options.add_argument("--allow-running-insecure-content")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option('useAutomationExtension', False)
    
    # Windows-specific fixes
    if platform.system() == "Windows":
        options.add_argument("--disable-extensions")
        options.add_argument("--disable-plugins")
        options.add_argument("--disable-images")
        options.add_argument("--disable-javascript")
        options.add_argument("--disable-default-apps")
        options.add_argument("--disable-sync")
        options.add_argument("--disable-translate")
        options.add_argument("--disable-background-timer-throttling")
        options.add_argument("--disable-backgrounding-occluded-windows")
        options.add_argument("--disable-renderer-backgrounding")
        options.add_argument("--disable-features=TranslateUI")
        options.add_argument("--disable-ipc-flooding-protection")
    
    try:
        # Try with webdriver-manager first
        driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
    except Exception as e:
        print(f"WebDriver Manager failed: {e}")
        try:
            # Fallback: try without webdriver-manager
            driver = webdriver.Chrome(options=options)
        except Exception as e2:
            print(f"Direct Chrome driver failed: {e2}")
            # Last resort: try with Edge
            try:
                from selenium.webdriver.edge.service import Service as EdgeService
                from webdriver_manager.microsoft import EdgeChromiumDriverManager
                driver = webdriver.Edge(service=EdgeService(EdgeChromiumDriverManager().install()), options=options)
            except Exception as e3:
                print(f"Edge driver also failed: {e3}")
                raise Exception("All webdriver options failed")
    
    driver.execute_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
    return driver

def scroll_and_load_content(driver):
    """Scroll the page multiple times to load all dynamic content"""
    print("Loading all page content...")
    
    # Scroll down multiple times
    for i in range(5):
        driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
        time.sleep(2)
        
        # Scroll up a bit
        driver.execute_script("window.scrollTo(0, document.body.scrollHeight * 0.8);")
        time.sleep(1)
    
    # Scroll back to top
    driver.execute_script("window.scrollTo(0, 0);")
    time.sleep(2)

def extract_all_text_content(driver):
    """Extract all text content from the page"""
    try:
        # Get all text elements
        all_elements = driver.find_elements(By.XPATH, "//*[text()]")
        all_text = []
        
        for element in all_elements:
            text = element.text.strip()
            if text and len(text) > 2:
                all_text.append(text)
        
        return all_text
    except Exception as e:
        print(f"Error extracting all text: {e}")
        return []

def extract_company_data(driver, url):
    """Extract ALL available company data using comprehensive methods"""
    
    print(f"Loading LinkedIn page: {url}")
    driver.get(url)
    
    # Wait for page to load
    wait = WebDriverWait(driver, 20)
    try:
        wait.until(EC.presence_of_element_located((By.TAG_NAME, "body")))
    except TimeoutException:
        print("Page failed to load within timeout")
        return None
    
    time.sleep(5)  # Initial wait
    
    # Scroll to load all content
    scroll_and_load_content(driver)
    
    data = {
        "name": "",
        "description": "",
        "company_size": "",
        "industry": "",
        "address": "",
        "founded": "",
        "type": "",
        "website": "",
        "phone": "",
        "email": "",
        "linkedin_url": url,
        "about": "",
        "extracted_details": {}
    }
    
    # Get page title
    try:
        data["name"] = driver.title.replace(" | LinkedIn", "")
        print(f"Company name: {data['name']}")
    except:
        pass
    
    # Extract ALL text content first
    all_text_content = extract_all_text_content(driver)
    
    # Extract only English content and remove duplicates
    english_content = extract_english_content(all_text_content)
    
    # Get body text for regex analysis
    try:
        body_text = driver.find_element(By.TAG_NAME, "body").text
        print(f"Page loaded successfully. Body text length: {len(body_text)} characters")
        
        # Clean body text
        body_text = clean_text(body_text)
        
        # COMPREHENSIVE DATA EXTRACTION
        
        # 1. Extract address information (locations and headquarters)
        address_patterns = [
            r'address[:\s]*([^.\n]+)',
            r'location[:\s]*([^.\n]+)',
            r'office[:\s]*([^.\n]+)',
            r'based[:\s]*in\s*([^.\n]+)',
            r'located[:\s]*in\s*([^.\n]+)',
            r'registered[:\s]*at\s*([^.\n]+)',
            r'incorporated[:\s]*in\s*([^.\n]+)',
            r'founded[:\s]*in\s*([^.\n]+)',
            r'established[:\s]*in\s*([^.\n]+)',
            r'([A-Za-z\s]+,\s*[A-Za-z\s]+,\s*[A-Za-z\s]+)',
            r'([A-Za-z\s]+,\s*[A-Za-z\s]+)',
            r'(\d+\s+[A-Za-z\s]+,\s*[A-Za-z\s]+,\s*[A-Za-z\s]+)',
            r'([A-Za-z\s]+\s+(?:Street|Avenue|Boulevard|Drive|Road|Lane|Way|Plaza|Square|Circle|Court|Terrace|Heights|Park|Center|Tower|Building|Suite|Floor|Room|Apartment|Unit),\s*[A-Za-z\s]+,\s*[A-Za-z\s]+)'
        ]
        
        address_parts = []
        for pattern in address_patterns:
            address_match = re.search(pattern, body_text, re.IGNORECASE)
            if address_match:
                potential_address = address_match.group(1).strip()
                if len(potential_address) > 5 and len(potential_address) < 150:
                    # Check if it's a valid address
                    location_indicators = ['street', 'avenue', 'boulevard', 'drive', 'road', 'lane', 'way', 'plaza', 'square', 'circle', 'court', 'terrace', 'heights', 'park', 'center', 'tower', 'building', 'suite', 'floor', 'room', 'apartment', 'unit', 'box', 'airport', 'station', 'terminal', 'university', 'college', 'campus', 'institute', 'mall', 'shopping', 'hotel', 'resort', 'conference', 'convention', 'government', 'city hall', 'courthouse', 'post office', 'hospital', 'medical', 'clinic', 'health', 'financial', 'business', 'downtown', 'industrial', 'manufacturing', 'warehouse', 'residential', 'neighborhood', 'community', 'subdivision']
                    has_location_indicator = any(indicator in potential_address.lower() for indicator in location_indicators)
                    has_comma = ',' in potential_address
                    has_numbers = bool(re.search(r'\d', potential_address))
                    
                    if has_location_indicator or has_comma or has_numbers:
                        cleaned_address = clean_text(potential_address)
                        if cleaned_address and cleaned_address not in address_parts:
                            address_parts.append(cleaned_address)
        
        if address_parts:
            data["address"] = " | ".join(address_parts)
            print(f"Address: {data['address']}")
        
        # 2. Simple location extraction from page content
        try:
            # Look for location in common LinkedIn selectors
            location_selectors = [
                ".org-top-card-summary-info-list__info-item",
                ".org-top-card-summary__location",
                "[class*='location']",
                "[class*='headquarters']",
                ".org-about-us-module__company-details",
                ".org-page-details__definition-text",
                "[data-test-id*='location']",
                "[data-test-id*='headquarters']"
            ]
            
            for selector in location_selectors:
                try:
                    elements = driver.find_elements(By.CSS_SELECTOR, selector)
                    for element in elements:
                        text = element.text.strip()
                        if text and len(text) > 3 and len(text) < 100:
                            # Check if it looks like a location
                            if ',' in text or any(word in text.lower() for word in ['street', 'avenue', 'road', 'drive', 'lane', 'way', 'plaza', 'square', 'circle', 'court', 'building', 'suite', 'floor', 'room', 'apartment', 'unit', 'box']):
                                data["headquarters"] = clean_text(text)
                                print(f"Headquarters found: {data['headquarters']}")
                                break
                except:
                    continue
        except Exception as e:
            print(f"Error extracting location: {e}")
        
        # 3. Enhanced description extraction - Comprehensive approach
        # First, try to find longer descriptions in the about section
        about_section_patterns = [
            r'about\s+us[:\s\-]*([\s\S]{50,2000})',
            r'about\s+company[:\s\-]*([\s\S]{50,2000})',
            r'company\s+overview[:\s\-]*([\s\S]{50,2000})',
            r'who\s+we\s+are[:\s\-]*([\s\S]{50,2000})',
            r'our\s+story[:\s\-]*([\s\S]{50,2000})',
            r'description[:\s\-]*([\s\S]{50,2000})',
            r'overview[:\s\-]*([\s\S]{50,2000})'
        ]
        
        for pattern in about_section_patterns:
            about_match = re.search(pattern, body_text, re.IGNORECASE)
            if about_match:
                potential_description = about_match.group(1).strip()
                # Clean and validate the description
                cleaned_desc = clean_text(potential_description)
                if cleaned_desc and len(cleaned_desc) > 100 and is_english_text(cleaned_desc):
                    # Take the first paragraph or reasonable chunk
                    paragraphs = cleaned_desc.split('\n\n')
                    if paragraphs:
                        data["description"] = paragraphs[0][:1000]  # Limit to 1000 chars for description
                        print(f"Long Description found: {data['description'][:200]}...")
                        break
        
        # If no long description found, try to extract from all text content
        if not data["description"]:
            # Look for the longest meaningful text block
            lines = body_text.split('\n')
            longest_description = ""
            for line in lines:
                line = line.strip()
                if line and 50 < len(line) < 1000:  # Increased length range
                    skip_words = ['linkedin', 'sign in', 'join now', 'follow', 'articles', 'people', 'learning', 'jobs', 'games', 'get the app', 'by clicking continue', 'cookie', 'privacy', 'terms', 'user agreement']
                    if not any(skip_word in line.lower() for skip_word in skip_words):
                        if line != data["name"] and is_english_text(line):
                            if len(line) > len(longest_description):
                                longest_description = line
            
            if longest_description:
                data["description"] = clean_text(longest_description)
                print(f"Description (longest found): {data['description'][:200]}...")
        
        # If still no description, try to combine multiple lines
        if not data["description"]:
            description_parts = []
            lines = body_text.split('\n')
            for line in lines:
                line = line.strip()
                if line and 20 < len(line) < 300:  # Medium length lines
                    skip_words = ['linkedin', 'sign in', 'join now', 'follow', 'articles', 'people', 'learning', 'jobs', 'games', 'get the app', 'by clicking continue']
                    if not any(skip_word in line.lower() for skip_word in skip_words):
                        if line != data["name"] and is_english_text(line):
                            description_parts.append(line)
                            if len(description_parts) >= 3:  # Combine up to 3 lines
                                break
            
            if description_parts:
                combined_description = ' '.join(description_parts)
                data["description"] = clean_text(combined_description)
                print(f"Description (combined): {data['description'][:200]}...")
        
        # 4. Company size extraction (employees format)
        size_patterns = [
            r'(\d+[,\d]*)\s*employees?',
            r'(\d+[,\d]*)\s*people?\s*work\s*here',
            r'(\d+[,\d]*)\s*employees?\s*on\s*linkedin',
            r'company size[:\s]*(\d+[,\d]*)\s*employees?',
            r'size[:\s]*(\d+[,\d]*)\s*employees?',
            r'(\d+[,\d]*\s*-\s*\d+[,\d]*)\s*employees?',
            r'(\d+[,\d]*)\s*people?'
        ]
        
        for pattern in size_patterns:
            size_match = re.search(pattern, body_text, re.IGNORECASE)
            if size_match and not data["company_size"]:
                size_value = size_match.group(1)
                # Format as "X employees" or "X-Y employees"
                if "employees" not in size_value.lower():
                    data["company_size"] = f"{size_value} employees"
                else:
                    data["company_size"] = size_value
                print(f"Company Size: {data['company_size']}")
                break
        
        # 5. Founded year extraction
        founded_patterns = [
            r'founded\s*[:\-]?\s*(\d{4})',
            r'established\s*[:\-]?\s*(\d{4})',
            r'(\d{4})\s*established',
            r'(\d{4})\s*founded',
            r'since\s*(\d{4})',
            r'(\d{4})\s*-\s*present',
            r'founded\s*in\s*(\d{4})'
        ]
        
        for pattern in founded_patterns:
            founded_match = re.search(pattern, body_text, re.IGNORECASE)
            if founded_match and not data["founded"]:
                data["founded"] = founded_match.group(1)
                print(f"Founded: {data['founded']}")
                break
        
        # 6. Industry extraction (improved to include 'industry type' and similar phrases)
        industry_patterns = [
            r'industry[:\s]*([A-Za-z\s&]+)',
            r'([A-Za-z\s&]+)\s*industry',
            r'sector[:\s]*([A-Za-z\s&]+)',
            r'industry type[:\s]*([A-Za-z\s&]+)',
            r'type of industry[:\s]*([A-Za-z\s&]+)',
            r'type[:\s]*([A-Za-z\s&]+)'
        ]
        for pattern in industry_patterns:
            industry_match = re.search(pattern, body_text, re.IGNORECASE)
            if industry_match and not data["industry"]:
                data["industry"] = industry_match.group(1).strip()
                print(f"Industry: {data['industry']}")
                break
        
        # 7. Website extraction
        website_patterns = [
            r'website[:\s]*(https?://[^\s]+)',
            r'website[:\s]*([^\s]+\.com)',
            r'website[:\s]*([^\s]+\.org)',
            r'website[:\s]*([^\s]+\.net)'
        ]
        
        for pattern in website_patterns:
            website_match = re.search(pattern, body_text, re.IGNORECASE)
            if website_match and not data["website"]:
                data["website"] = website_match.group(1).strip()
                print(f"Website: {data['website']}")
                break
        
        # 8. Phone extraction
        phone_patterns = [
            r'phone[:\s]*([+\d\s\-\(\)]+)',
            r'tel[:\s]*([+\d\s\-\(\)]+)',
            r'contact[:\s]*([+\d\s\-\(\)]+)'
        ]
        
        for pattern in phone_patterns:
            phone_match = re.search(pattern, body_text, re.IGNORECASE)
            if phone_match and not data["phone"]:
                data["phone"] = phone_match.group(1).strip()
                print(f"Phone: {data['phone']}")
                break
        
        # 9. Email extraction
        email_patterns = [
            r'email[:\s]*([a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})',
            r'contact[:\s]*([a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})'
        ]
        
        for pattern in email_patterns:
            email_match = re.search(pattern, body_text, re.IGNORECASE)
            if email_match and not data["email"]:
                data["email"] = email_match.group(1).strip()
                print(f"Email: {data['email']}")
                break
        
        # 10. Additional address extraction from various sources
        additional_address_patterns = [
            r'headquarters[:\s]*([^.\n]+)',
            r'main office[:\s]*([^.\n]+)',
            r'corporate office[:\s]*([^.\n]+)',
            r'business address[:\s]*([^.\n]+)',
            r'contact address[:\s]*([^.\n]+)',
            r'registered address[:\s]*([^.\n]+)',
            r'legal address[:\s]*([^.\n]+)',
            r'physical address[:\s]*([^.\n]+)',
            r'street address[:\s]*([^.\n]+)',
            r'postal address[:\s]*([^.\n]+)',
            r'mailing address[:\s]*([^.\n]+)'
        ]
        
        for pattern in additional_address_patterns:
            address_match = re.search(pattern, body_text, re.IGNORECASE)
            if address_match:
                potential_address = address_match.group(1).strip()
                if len(potential_address) > 5 and len(potential_address) < 150:
                    cleaned_address = clean_text(potential_address)
                    if cleaned_address and cleaned_address not in address_parts:
                        address_parts.append(cleaned_address)
                        if not data["address"]:
                            data["address"] = cleaned_address
                        else:
                            data["address"] = data["address"] + " | " + cleaned_address
                        print(f"Additional Address: {cleaned_address}")
                        break
        
        # 11. Improved annual revenue extraction
        revenue_patterns = [
            r'(annual\s+revenue[:\s\-\$€£¥]*[\$€£¥]?[\d,.]+\s*(million|billion|thousand|m|bn|k)?)',
            r'(revenue[:\s\-\$€£¥]*[\$€£¥]?[\d,.]+\s*(million|billion|thousand|m|bn|k)?)',
            r'(estimated\s+revenue[:\s\-\$€£¥]*[\$€£¥]?[\d,.]+\s*(million|billion|thousand|m|bn|k)?)',
            r'(turnover[:\s\-\$€£¥]*[\$€£¥]?[\d,.]+\s*(million|billion|thousand|m|bn|k)?)',
            r'([\$€£¥][\d,.]+\s*(million|billion|thousand|m|bn|k)?\s+(annual\s+)?revenue)',
            r'([\$€£¥][\d,.]+\s*(million|billion|thousand|m|bn|k)?)',
            r'(sales[:\s\-\$€£¥]*[\$€£¥]?[\d,.]+\s*(million|billion|thousand|m|bn|k)?)',
            r'(annual\s+sales[:\s\-\$€£¥]*[\$€£¥]?[\d,.]+\s*(million|billion|thousand|m|bn|k)?)'
        ]
        for pattern in revenue_patterns:
            revenue_match = re.search(pattern, body_text, re.IGNORECASE)
            if revenue_match:
                data["annual_revenue"] = revenue_match.group(1).strip()
                print(f"Annual Revenue: {data['annual_revenue']}")
                break

        # Also check all_text_content for annual revenue
        if not data.get("annual_revenue"):
            for text in all_text_content:
                for pattern in revenue_patterns:
                    revenue_match = re.search(pattern, text, re.IGNORECASE)
                    if revenue_match:
                        data["annual_revenue"] = revenue_match.group(1).strip()
                        print(f"Annual Revenue (all_text): {data['annual_revenue']}")
                        break
                if data.get("annual_revenue"):
                    break
        
    except Exception as e:
        print(f"Error parsing body text: {e}")
    
    # COMPREHENSIVE SELECTOR-BASED EXTRACTION
    
    # Enhanced selectors for all possible elements
    comprehensive_selectors = {
        "name": [
            "h1.org-top-card-summary__title",
            ".org-top-card-summary__title",
            "h1",
            ".org-top-card-summary-info-list__info-item",
            "[data-test-id='org-top-card-summary__title']",
            ".org-top-card-summary__title-text",
            ".org-top-card-summary__title-text",
            "h1[class*='title']",
            ".org-top-card-summary h1"
        ],
        "description": [
            ".org-about-us-module__description",
            ".org-about-company-module__description",
            ".org-about-us-module__company-details",
            ".org-page-details__definition-text",
            ".org-about-us-module__company-details-list",
            ".org-about-us-module__company-details-item",
            ".org-page-details__definition-list",
            ".org-top-card-summary__tagline",
            ".org-top-card-summary-info-list__info-item",
            "[data-test-id='org-top-card-summary__tagline']",
            ".org-top-card-summary__tagline-text",
            ".org-top-card-summary p",
            "[class*='description']",
            "[class*='about']",
            "[class*='overview']",
            "p[class*='description']",
            "div[class*='description']"
        ],
        "address": [
            ".org-top-card-summary-info-list__info-item",
            ".org-top-card-summary__location",
            "[class*='location']",
            "[class*='headquarters']",
            "[class*='address']",
            ".org-about-us-module__company-details",
            ".org-page-details__definition-text",
            "[data-test-id*='location']",
            "[data-test-id*='headquarters']",
            "[data-test-id*='address']"
        ]
    }
    
    # Extract data using comprehensive selectors
    for field, selector_list in comprehensive_selectors.items():
        for selector in selector_list:
            try:
                if field == "address":
                    elements = driver.find_elements(By.CSS_SELECTOR, selector)
                    for element in elements:
                        text = element.text.strip()
                        if any(keyword in text.lower() for keyword in ["location", "headquarters", "address", "office", "street", "avenue", "road", "drive", "lane", "way", "plaza", "square", "circle", "court", "building", "suite", "floor", "room", "apartment", "unit"]) and not data["address"]:
                            cleaned_text = clean_text(text)
                            if cleaned_text and len(cleaned_text) > 5:
                                data["address"] = cleaned_text
                                print(f"Address (selector): {data['address']}")
                                break
                else:
                    if field == "description":
                        # For description, find the longest meaningful text
                        elements = driver.find_elements(By.CSS_SELECTOR, selector)
                        longest_desc = ""
                        for element in elements:
                            text = clean_text(element.text.strip())
                            if text and len(text) > 50 and is_english_text(text):
                                if len(text) > len(longest_desc):
                                    longest_desc = text
                        
                        if longest_desc and not data[field]:
                            data[field] = longest_desc[:1000]  # Limit to 1000 chars
                            print(f"Description (selector - longest): {data[field][:200]}...")
                    else:
                        element = driver.find_element(By.CSS_SELECTOR, selector)
                        if element.text.strip() and not data[field]:
                            data[field] = clean_text(element.text.strip())
                            print(f"{field.capitalize()} (selector): {data[field]}")
                            break
            except NoSuchElementException:
                continue
            except Exception as e:
                print(f"Error extracting {field}: {e}")
    
    # COMPREHENSIVE ABOUT SECTION EXTRACTION
    
    try:
        # Look for about section with multiple selectors
        about_selectors = [
            ".org-about-us-module__description",
            ".org-about-company-module__description",
            ".org-page-details__definition-text",
            ".org-about-us-module__company-details",
            "[class*='about']",
            "[class*='description']",
            ".org-about-us-module__company-details",
            ".org-page-details__definition-list",
            ".org-about-us-module__company-details-list",
            ".org-about-us-module__company-details-item",
            ".org-page-details__definition-term",
            ".org-page-details__definition-text",
            "[class*='details']",
            "[class*='info']"
        ]
        
        for selector in about_selectors:
            try:
                elements = driver.find_elements(By.CSS_SELECTOR, selector)
                for element in elements:
                    text = element.text.strip()
                    if text and len(text) > 20:
                        # Clean the about text
                        cleaned_text = clean_text(text)
                        if cleaned_text and is_english_text(cleaned_text):
                            data["about"] = cleaned_text
                            print(f"About section found: {cleaned_text[:100]}...")
                            
                            # Extract details from about text
                            lines = cleaned_text.split('\n')
                            for line in lines:
                                if ':' in line:
                                    try:
                                        key, value = line.split(':', 1)
                                        key = clean_text(key.strip().lower())
                                        value = clean_text(value.strip())
                                        
                                        if key and value and len(key) > 2 and len(value) > 2:
                                            data["extracted_details"][key] = value
                                            
                                            # Map to main fields
                                            if "industry" in key:
                                                data["industry"] = value
                                            elif "size" in key or "employees" in key:
                                                data["company_size"] = value
                                            elif "headquarters" in key or "address" in key or "location" in key or "office" in key:
                                                data["address"] = value
                                            elif "founded" in key:
                                                data["founded"] = value
                                            elif "website" in key:
                                                data["website"] = value
                                            elif "phone" in key:
                                                data["phone"] = value
                                            elif "email" in key:
                                                data["email"] = value
                                            elif "annual_revenue" in key:
                                                data["annual_revenue"] = value
                                            elif "revenue" in key or "sales" in key or "turnover" in key:
                                                data["annual_revenue"] = value
                                            elif "industry type" in key or "type of industry" in key:
                                                data["industry"] = value
                                    except:
                                        continue
                            
                            # Additional location extraction from about text
                            about_location_patterns = [
                                r'headquarters[:\s]*([^.\n]+)',
                                r'location[:\s]*([^.\n]+)',
                                r'address[:\s]*([^.\n]+)',
                                r'office[:\s]*([^.\n]+)',
                                r'based[:\s]*in\s*([^.\n]+)',
                                r'located[:\s]*in\s*([^.\n]+)',
                                r'registered[:\s]*at\s*([^.\n]+)',
                                r'incorporated[:\s]*in\s*([^.\n]+)',
                                r'founded[:\s]*in\s*([^.\n]+)',
                                r'established[:\s]*in\s*([^.\n]+)',
                                r'([A-Za-z\s]+,\s*[A-Za-z\s]+,\s*[A-Za-z\s]+)',
                                r'([A-Za-z\s]+,\s*[A-Za-z\s]+)',
                                r'(\d+\s+[A-Za-z\s]+,\s*[A-Za-z\s]+,\s*[A-Za-z\s]+)',
                                r'([A-Za-z\s]+\s+(?:Street|Avenue|Boulevard|Drive|Road|Lane|Way|Plaza|Square|Circle|Court|Terrace|Heights|Park|Center|Tower|Building|Suite|Floor|Room|Apartment|Unit),\s*[A-Za-z\s]+,\s*[A-Za-z\s]+)'
                            ]
                            
                            for pattern in about_location_patterns:
                                location_match = re.search(pattern, cleaned_text, re.IGNORECASE)
                                if location_match:
                                    potential_location = location_match.group(1).strip()
                                    if len(potential_location) > 5 and len(potential_location) < 150:
                                        # Check if it's a valid location
                                        location_indicators = ['street', 'avenue', 'boulevard', 'drive', 'road', 'lane', 'way', 'plaza', 'square', 'circle', 'court', 'terrace', 'heights', 'park', 'center', 'tower', 'building', 'suite', 'floor', 'room', 'apartment', 'unit', 'box', 'airport', 'station', 'terminal', 'university', 'college', 'campus', 'institute', 'mall', 'shopping', 'hotel', 'resort', 'conference', 'convention', 'government', 'city hall', 'courthouse', 'post office', 'hospital', 'medical', 'clinic', 'health', 'financial', 'business', 'downtown', 'industrial', 'manufacturing', 'warehouse', 'residential', 'neighborhood', 'community', 'subdivision']
                                        has_location_indicator = any(indicator in potential_location.lower() for indicator in location_indicators)
                                        has_comma = ',' in potential_location
                                        has_numbers = bool(re.search(r'\d', potential_location))
                                        
                                        if has_location_indicator or has_comma or has_numbers:
                                            cleaned_location = clean_text(potential_location)
                                            if cleaned_location:
                                                if not data["address"]:
                                                    data["address"] = cleaned_location
                                                    print(f"Address (about): {data['address']}")
                                                else:
                                                    # Add to address if it's different
                                                    if cleaned_location not in data["address"]:
                                                        data["address"] = data["address"] + " | " + cleaned_location
                                                        print(f"Additional Address (about): {cleaned_location}")
                                            break
                            break
            except NoSuchElementException:
                continue
    except Exception as e:
        print(f"Error extracting detailed info: {e}")
    
    # Enhanced about section extraction (improved to include 'about us', 'about company', etc.)
    about_patterns = [
        r'about us[:\s\-]*([\s\S]{20,1000})',
        r'about company[:\s\-]*([\s\S]{20,1000})',
        r'about[:\s\-]*([\s\S]{20,1000})'
    ]
    for pattern in about_patterns:
        about_match = re.search(pattern, body_text, re.IGNORECASE)
        if about_match and not data["about"]:
            data["about"] = about_match.group(1).strip()
            print(f"About (pattern): {data['about'][:100]}...")
            break

    # EXTRACT ALL POSSIBLE INFORMATION FROM ALL TEXT CONTENT
    
    try:
        # Analyze all text content for additional information
        for text in all_text_content:
            if len(text) > 10 and len(text) < 500:  # Increased length limit
                # Look for any key-value patterns
                if ':' in text:
                    try:
                        key, value = text.split(':', 1)
                        key = key.strip().lower()
                        value = value.strip()
                        
                        # Clean the key and value
                        key = clean_text(key)
                        value = clean_text(value)
                        
                        # Only add to extracted_details if the key does not match any main field
                        if (key and value and len(key) > 2 and len(value) > 2 and 
                            len(key) < 100 and len(value) < 200 and
                            not any(ui_word in key.lower() for ui_word in ['linkedin', 'jobs', 'people', 'follow', 'view', 'browse', 'open', 'show', 'get', 'join', 'sign'])):
                            
                            # Store all found information
                            data["extracted_details"][key] = value
                            
                            # Map to specific fields if not already filled
                            if not data["industry"] and "industry" in key:
                                data["industry"] = value
                            elif not data["company_size"] and ("size" in key or "employees" in key):
                                data["company_size"] = value
                            elif not data["headquarters"] and ("location" in key or "headquarters" in key or "address" in key):
                                data["headquarters"] = value
                            elif not data["founded"] and "founded" in key:
                                data["founded"] = value
                            elif not data["type"] and "type" in key:
                                data["type"] = value
                            elif not data["specialties"] and "specialties" in key:
                                data["specialties"] = value
                            elif not data["website"] and "website" in key:
                                data["website"] = value
                            elif not data["phone"] and "phone" in key:
                                data["phone"] = value
                            elif not data["email"] and "email" in key:
                                data["email"] = value
                            elif not data["annual_revenue"] and "annual_revenue" in key:
                                data["annual_revenue"] = value
                            elif not data["annual_revenue"] and ("revenue" in key or "sales" in key or "turnover" in key):
                                data["annual_revenue"] = value
                            elif not data["industry"] and ("industry type" in key or "type of industry" in key):
                                data["industry"] = value
                            elif not data["about"] and ("about us" in key or "about company" in key):
                                data["about"] = value
                    except:
                        continue
                
                # Also look for standalone location patterns
                location_keywords = ['headquarters', 'location', 'address', 'office', 'based in', 'located in', 'registered at', 'incorporated in']
                for keyword in location_keywords:
                    if keyword in text.lower():
                        # Extract the part after the keyword
                        try:
                            if ':' in text:
                                key, value = text.split(':', 1)
                                if keyword in key.lower():
                                    value = clean_text(value.strip())
                                    if value and len(value) > 3:
                                        if not data["headquarters"]:
                                            data["headquarters"] = value
                                        else:
                                            data["extracted_details"][f"additional_{keyword.replace(' ', '_')}"] = value
                            else:
                                # Try to extract location from the text
                                parts = text.split()
                                for i, word in enumerate(parts):
                                    if keyword in word.lower():
                                        # Get the next few words as potential location
                                        location_part = ' '.join(parts[i+1:i+5])
                                        location_part = clean_text(location_part)
                                        if location_part and len(location_part) > 3:
                                            if not data["headquarters"]:
                                                data["headquarters"] = location_part
                                            else:
                                                data["extracted_details"][f"additional_{keyword.replace(' ', '_')}"] = location_part
                                        break
                        except:
                            continue
    except Exception as e:
        print(f"Error analyzing all text content: {e}")
    
    # Clean all data fields
    for key in data:
        if isinstance(data[key], str):
            data[key] = clean_text(data[key])
        elif isinstance(data[key], dict):
            # Handle extracted_details dictionary
            for sub_key, sub_value in data[key].items():
                if isinstance(sub_value, str):
                    data[key][sub_key] = clean_text(sub_value)
    
    # ENHANCED DESCRIPTION EXTRACTION - Combine company info, about, specialties, and founded
    if not data["description"] or len(data["description"]) < 100:
        # Build comprehensive description with company info, about, specialties, and founded
        description_parts = []
        
        # Add company info section
        company_info = []
        if data["industry"]:
            company_info.append(f"Industry: {data['industry']}")
        if data["company_size"]:
            company_info.append(f"Company Size: {data['company_size']}")
        if data["founded"]:
            company_info.append(f"Founded: {data['founded']}")
        
        if company_info:
            description_parts.append("Company Info: " + " | ".join(company_info))
        
        # Add about section to description
        if data["about"] and len(data["about"]) > 50:
            description_parts.append(data["about"][:500])
        
        # Combine all parts into a comprehensive description
        if description_parts:
            comprehensive_description = " ".join(description_parts)
            if len(comprehensive_description) > len(data["description"]):
                data["description"] = comprehensive_description[:1500]  # Limit to 1500 chars
                print(f"Comprehensive Description created: {data['description'][:200]}...")
    
    # If still no good description, try to extract from all text content
    if not data["description"] or len(data["description"]) < 50:
        # Look for the most descriptive text block
        all_text_content = extract_all_text_content(driver)
        english_content = extract_english_content(all_text_content)
        
        for text in english_content:
            if 100 < len(text) < 800:  # Look for medium-long descriptive text
                skip_words = ['linkedin', 'sign in', 'join now', 'follow', 'articles', 'people', 'learning', 'jobs', 'games', 'get the app', 'cookie', 'privacy', 'terms']
                if not any(skip_word in text.lower() for skip_word in skip_words):
                    if text != data["name"] and not text.startswith('http'):
                        data["description"] = text[:1000]
                        print(f"Description from all text: {data['description'][:200]}...")
                        break

    # Only keep extra/unclassified details in extracted_details (not main fields)
    main_fields = [
        "name", "description", "company_size", "industry", "address", "founded",
        "type", "website", "phone", "email", "linkedin_url", "about", "annual_revenue"
    ]
    # Add all main fields to extracted_details for completeness, but do not overwrite extra details
    for key in main_fields:
        value = data.get(key)
        if value and key not in data["extracted_details"]:
            # Convert lists/dicts to string for flatness, or keep as is if you want
            if isinstance(value, (list, dict)):
                value_str = json.dumps(value, ensure_ascii=False)
                data["extracted_details"][key] = value_str
            else:
                data["extracted_details"][key] = value

    return data

def main():
    """Main function - prompts user for LinkedIn URL and extracts ALL data"""
    
    print("COMPREHENSIVE LinkedIn Company Data Scraper")
    print("=" * 60)
    print("This tool extracts ALL available company information from LinkedIn")
    print("=" * 60)
    
    # Get LinkedIn URL from user
    while True:
        url = input("\nEnter LinkedIn company URL: ").strip()
        
        if not url:
            print("Please enter a valid LinkedIn URL")
            continue
            
        # Add https if not present
        if not url.startswith("http"):
            url = "https://" + url
            
        # Validate LinkedIn URL
        if "linkedin.com/company/" not in url:
            print("Please enter a valid LinkedIn company URL (should contain 'linkedin.com/company/')")
            continue
            
        break
    
    print(f"\nTarget URL: {url}")
    print("Starting COMPREHENSIVE data extraction...")
    
    driver = setup_driver()
    
    try:
        data = extract_company_data(driver, url)
        
        if data:
            print("\n" + "=" * 60)
            print("CLEAN EXTRACTED DATA SUMMARY")
            print("=" * 60)
            
            # Print summary
            print(f"Company: {data.get('name', '')}")
            print(f"Description: {data.get('description', '')}")
            print(f"Address: {data.get('address', '')}")
            print(f"Industry: {data.get('industry', '')}")
            print(f"Company Size: {data.get('company_size', '')}")
            print(f"Founded: {data.get('founded', '')}")
            print(f"Type: {data.get('type', '')}")
            print(f"Website: {data.get('website', '')}")
            print(f"Phone: {data.get('phone', '')}")
            print(f"Email: {data.get('email', '')}")
            print(f"About: {data.get('about', '')}")
            print(f"Annual Revenue: {data.get('annual_revenue', '')}")
            
            # Display extracted details
            if data.get("extracted_details"):
                print("\nExtracted Details:")
                print("-" * 50)
                for key, value in data["extracted_details"].items():
                    if value and len(value.strip()) > 0:
                        print(f"• {key.capitalize()}: {value}")
            else:
                print("\nNo additional details extracted")
            
            # Save to file
            safe_name = re.sub(r'[^\w\s-]', '', data.get('name', 'company')).strip().replace(' ', '_').lower()
            filename = f"comprehensive_linkedin_data_{safe_name}.json"
            
            with open(filename, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            
            print(f"\nComprehensive data saved to: {filename}")
            print(f"File size: {os.path.getsize(filename)} bytes")
            print(f"Total extracted details: {len(data.get('extracted_details', {}))}")
            
            # Show data summary
            print(f"\nData Summary:")
            print(f"- Company Name: {data.get('name', 'N/A')}")
            print(f"- Description: {data.get('description', 'N/A')}")
            print(f"- Address: {data.get('address', 'N/A')}")
            print(f"- Industry: {data.get('industry', 'N/A')}")
            print(f"- Company Size: {data.get('company_size', 'N/A')}")
            print(f"- Founded: {data.get('founded', 'N/A')}")
            print(f"- Website: {data.get('website', 'N/A')}")
            print(f"- Phone: {data.get('phone', 'N/A')}")
            print(f"- Email: {data.get('email', 'N/A')}")
            print(f"- About: {data.get('about', 'N/A')[:200]}...")
            print(f"- Annual Revenue: {data.get('annual_revenue', 'N/A')}")
            
            # Ask if user wants to extract another company
            another = input("\nDo you want to extract data from another company? (y/n): ").strip().lower()
            if another in ['y', 'yes']:
                print("\n" + "=" * 60)
                main()  # Restart the process
            
        else:
            print("Failed to extract data")
            
    except Exception as e:
        print(f"Error during scraping: {e}")
    finally:
        driver.quit()
        print("\nComprehensive scraping completed!")

if __name__ == "__main__":
    main() 
