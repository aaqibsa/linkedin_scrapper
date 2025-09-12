from typing import List, Optional, Dict
import re

def map_location_to_known_state(location: str, known_states: List[str]) -> Optional[str]:
    address_parts = [part.strip().lower() for part in location.split(',')]
    for part in reversed(address_parts):
        for state in known_states:
            if re.search(r'\b' + re.escape(state.lower()) + r'\b', part):
                return state

    return None

def map_location_to_known_country(location: str, country_mapping: Dict[str, str]) -> Optional[str]:
    """
    Map a location string to a full country name based on a given country mapping.
    
    Args:
        location (str): The location text (e.g., "Lahore, PK").
        country_mapping (Dict[str, str]): Dictionary of country codes -> full country names.
    
    Returns:
        Optional[str]: Full country name if matched, otherwise None.
    """
    address_parts = [part.strip().lower() for part in location.split(',')]
    for part in reversed(address_parts):
        for code, full_name in country_mapping.items():
            # Match either the code (pk) or the full name (pakistan)
            pattern = r'\b(' + re.escape(code.lower()) + r'|' + re.escape(full_name.lower()) + r')\b'
            if re.search(pattern, part):
                return full_name   # always return full name
    
    return None

def map_location_to_known_city(location: str, known_cities: List[str]) -> Optional[str]:
    address_parts = [part.strip().lower() for part in location.split(',')]
    for part in reversed(address_parts):
        for city in known_cities:
            # Extract primary name for matching (before brackets if present)
            if city.startswith(('(', '[')):
                city_simplified = re.sub(r'[\[|\(].*[\]|\)]', ' ', city).strip()
            else:
                city_simplified = re.sub(r'[\[|\(].*$', ' ', city).strip()

            # Create a regex pattern to match the first word as a word
            pattern = r'\b' + re.escape(city_simplified.lower()) + r'\b'
            if re.search(pattern, part):
                return city
    return None