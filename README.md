# LinkedIn Company Data Scraper

This tool extracts comprehensive company information from LinkedIn company pages using user input.

## Features

- 🔍 **User Input**: Prompts for LinkedIn company URL
- 📊 **Comprehensive Data Extraction**: Extracts all available company information
- 💾 **JSON Export**: Saves data to JSON files
- 🔄 **Multiple Companies**: Option to extract data from multiple companies
- ✅ **Error Handling**: Robust error handling and validation

## Extracted Data

The scraper extracts the following information:

- 🏢 **Company Name**
- 📝 **Description/Tagline**
- 📍 **Headquarters/Location**
- 👥 **Followers Count**
- 🏭 **Industry**
- 👥 **Company Size**
- 📅 **Founded Year**
- 🏢 **Company Type**
- 🎯 **Specialties**
- 🌐 **Website**
- 📞 **Phone**
- 📧 **Email**
- ℹ️ **About Section**
- 🔗 **LinkedIn URL**

## How to Use

### Method 1: Interactive Mode (Recommended)

```bash
python simple_linkedin_scraper.py
```

The script will:
1. Prompt you to enter a LinkedIn company URL
2. Validate the URL format
3. Extract all available data
4. Display a summary
5. Save data to a JSON file
6. Ask if you want to extract data from another company

### Method 2: Command Line Argument

```bash
python linkedin_scraper.py "https://www.linkedin.com/company/microsoft"
```

### Method 3: Original Script

```bash
python sel.py
```

## Example Usage

```
🔍 LinkedIn Company Data Scraper
==================================================
This tool extracts all available company information from LinkedIn
==================================================

📝 Enter LinkedIn company URL: https://www.linkedin.com/company/microsoft

🎯 Target URL: https://www.linkedin.com/company/microsoft
⏳ Starting data extraction...
🔍 Loading LinkedIn page: https://www.linkedin.com/company/microsoft
✅ Company name: Microsoft
📄 Page loaded successfully. Body text length: 366 characters
👥 Followers: 25,975,744 followers

==================================================
📊 EXTRACTED DATA SUMMARY
==================================================
🏢 Company: Microsoft
📝 Description: Top Content
📍 Headquarters: 
👥 Followers: 25,975,744 followers
🏭 Industry: 
👥 Company Size: 
📅 Founded: 
🏢 Type: 
🎯 Specialties: 
🌐 Website: 
📞 Phone: 
📧 Email: 

💾 Data saved to: linkedin_data_microsoft.json
📁 File size: 464 bytes

🤔 Do you want to extract data from another company? (y/n): n

✅ Scraping completed!
```

## Requirements

Install the required packages:

```bash
pip install selenium webdriver-manager
```

## Files

- `simple_linkedin_scraper.py` - Interactive scraper with user input (Recommended)
- `linkedin_scraper.py` - Command-line scraper
- `sel.py` - Original scraper

## Output Files

Data is saved to JSON files with the naming pattern:
`linkedin_data_[company_name].json`

Example: `linkedin_data_microsoft.json`

## Notes

- The scraper runs in headless mode (no browser window)
- It includes anti-detection measures for LinkedIn
- Data extraction depends on what's publicly available on the LinkedIn page
- Some fields may be empty if the information is not publicly visible
- The tool respects LinkedIn's terms of service by only accessing publicly available data

## Troubleshooting

1. **Chrome Driver Issues**: The script automatically downloads the correct Chrome driver
2. **Network Issues**: Ensure stable internet connection
3. **LinkedIn Changes**: The scraper uses multiple selectors to handle LinkedIn's frequent UI changes
4. **Rate Limiting**: Add delays between requests if scraping multiple companies

## Legal Notice

This tool is for educational purposes only. Please respect LinkedIn's terms of service and robots.txt file. Only scrape publicly available data and use responsibly. 