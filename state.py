from dataclasses import dataclass

# Define the State data model for the workflow
@dataclass
class State:
    city: str
    date: str = ""  # date for events query (YYYY-MM-DD)
    events_result: str = ""       # events info (from local DB or search)
    weather_info: str = ""        # weather description
    restaurant_recs: str = ""     # restaurant recommendations
    final_answer: str = ""        # the final answer to user