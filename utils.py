from typing import List, Optional, Dict
import re

def map_location_to_known_state(location: str, known_states: List[str]) -> Optional[str]:
    normalized_location = location.lower()
    for state in known_states:
        if re.search(r'\b' + re.escape(state.lower()) + r'\b', normalized_location):
            cleaned_state = re.sub(r'\s*(province|state|region|territory|district|governorate)\s*', '', state, flags=re.IGNORECASE).strip()
            return cleaned_state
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
    normalized_location = location.lower()
    
    for code, full_name in country_mapping.items():
        # Match either the code (pk) or the full name (pakistan)
        pattern = r'\b(' + re.escape(code.lower()) + r'|' + re.escape(full_name.lower()) + r')\b'
        if re.search(pattern, normalized_location):
            return full_name   # always return full name
    
    return None

def map_location_to_known_city(location: str, known_cities: List[str]) -> Optional[str]:
    normalized_location = location.lower()
    for city in known_cities:
        # Extract primary name for matching (before brackets if present)
        if '[' in city and ']' in city:
            primary_name = city.split(' [')[0].strip()
        else:
            primary_name = city

        # Use the first word of the primary name for matching
        first_word = primary_name.split()[0]

        # Create a regex pattern to match the first word as a word
        pattern = r'\b' + re.escape(first_word.lower()) + r'\b'
        if re.search(pattern, normalized_location):
            # Clean the full city name by removing common suffixes and prefixes
            cleaned_city = re.sub(
                r'\s*(city|town|village|prefecture|district|metropolitan\s+area|municipality|capital)\s*'
                r'|\s*(federal\s+capital|region|province|county|division|subdivision|governorate)\s*'
                r'|\s*(de\s+los\s+caballeros|de\s+la\s+sierra|del\s+valle|d\'ouest|de\s+goiás)\s*'
                r'|\s*(de\s+santo\s+antonio|de\s+santo\s+agostinho|de\s+santo\s+domingo|des\s+arroyos)\s*'
                r'|\s*(do\s+norte|do\s+sul|do\s+rio|d\'oeste|de\s+rio)\s*'
                r'|\s*(de\s+melo|de\s+oliveira|de\s+siqueira|da\s+silva|e\s+silva)\s*'
                r'|\s*(santa\s+cruz|san\s+jose|san\s+juan|san\s+luis|sao\s+paulo|sao\s+goncalo)\s*'
                r'|\s*(de\s+caldas|de\s+lima|de\s+matos|de\s+alarcón|de\s+los\s+arroyos)\s*'
                r'|\s*(da\s+mata|das\s+cruzes|das\s+neves|das\s+veredas|del\s+progreso)\s*'
                r'|\s*(nava|grande|leste|oeste|norte|sul|central)\s*'
                r'|\s*(al\s+kubra|al\s+gharb|al\s+sharq|al\s+janub|al\s+faiyum)\s*'
                r'|\s*(the\s+valley|south\s+hill|flying\s+fish\s+cove|monte-carlo|monaco-ville)\s*'
                r'|\s*(yangor|yaren|alofi|kingston|adamstown|singapore|nouméa|città\s+del\s+vaticano)\s*'
                r'|\s*(american\s+samoa|netherlands\s+antilles|bouvet\s+island|christmas\s+island|cocos\s+\\(keeling\\)\s+islands)\s*'
                r'|\s*(cook\s+islands|falkland\s+islands|faroe\s+islands|french\s+guiana|french\s+polynesia)\s*'
                r'|\s*(gibraltar|guadeloupe|guam|heard\s+island\s+and\s+mcdonald\s+isla|macao)\s*'
                r'|\s*(martinique|mayotte|montserrat|new\s+caledonia|niue|norfolk\s+island)\s*'
                r'|\s*(pitcairn|puerto\s+rico|saint\s+helena|saint\s+pierre\s+and\s+miquelon|sao\s+tome\s+and\s+principe)\s*'
                r'|\s*(south\s+georgia\s+and\s+the\s+south\s+sa|svalbard\s+and\s+jan\s+mayen|tokelau|turks\s+and\s+caicos\s+islands)\s*'
                r'|\s*(united\s+states\s+minor\s+outlying\s+islands|virgin\s+islands,\s+british|virgin\s+islands,\s+u.s.|wallis\s+and\s+futuna)\s*'
                r'|\s*(western\s+sahara|brunei\s+darussalam|côte\s+d\'ivoire|congo,\s+the\s+democratic\s+republic)\s*'
                r'|\s*(federated\s+states\s+of\s+micronesia|libyan\s+arab\s+jamahiriya|sao\s+tome\s+and\s+principe)\s*'
                r'|\s*(saint\s+kitts\s+and\s+nevis|saint\s+lucia|saint\s+vincent\s+and\s+the\s+grenadin)\s*'
                r'|\s*(central\s+african\s+republic|bosnia\s+and\s+herzegovina|trinidad\s+and\s+tobago|equatorial\s+guinea)\s*'
                r'|\s*(the\s+democratic|democratic)\s*'
                , '', city, flags=re.IGNORECASE).strip()
            return cleaned_city
    return None