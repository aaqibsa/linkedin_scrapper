import os
import requests
import sys
import dotenv

dotenv.load_dotenv()

class GoogleResearcherAgent:
    def __init__(self):
        self.api_key = os.getenv("GOOGLE_API_KEY")
        self.cx = os.getenv("GOOGLE_CSE_ID")
        if not self.api_key or not self.cx:
            print("Error: Both GOOGLE_API_KEY and GOOGLE_CSE_ID environment variables must be set.")
            sys.exit(1)

    def search_linkedin_links(self, domain):
        query = f"site:linkedin.com/company {domain}"
        url = "https://www.googleapis.com/customsearch/v1"
        params = {
            "key": self.api_key,
            "cx": self.cx,
            "q": query
        }
        response = requests.get(url, params=params)
        if response.status_code != 200:
            print(f"Error: {response.status_code} - {response.text}")
            return []
        data = response.json()
        links = []
        for item in data.get("items", []):
            link = item.get("link", "")
            if "linkedin.com/company" in link:
                links.append(link)
        return links

    def print_results(self, links):
        if links:
            print("Found LinkedIn company links:")
            for link in links:
                print(link)
        else:
            print("No LinkedIn company links found.")

def main():
    print("LinkedIn Company Finder using Google Custom Search API")
    agent = GoogleResearcherAgent()
    while True:
        domain = input("Enter the company domain (e.g., example.com) or 'q' to quit: ")
        if domain.strip().lower() == 'q':
            print("Exiting. Goodbye!")
            sys.exit(0)
        links = agent.search_linkedin_links(domain)
        agent.print_results(links)

if __name__ == "__main__":
    main() 