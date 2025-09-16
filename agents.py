from tools import events_database_tool, search_tool, weather_tool, query_restaurants_tool, generate_text, DEFAULT_MODEL_ID
from state import State
# Agent 1: Events Database Agent
def events_database_agent(state: State) -> State:
    """Agent to get local events for the city."""
    city = state.city
    date = getattr(state, "date", "")
    result = events_database_tool(city, date)
    state.events_result = result
    print(f"[EventsDatabaseAgent] Events for {city}{(' on ' + date) if date else ''}: {result}")
    return state

# Agent 2: Online Search Agent (if local events not found)
def search_events_agent(state: State) -> State:
    """Agent to search online for events (if none found locally)."""
    city = state.city
    result = search_tool(city)
    # Here we overwrite events_result with the online search results
    state.events_result = result
    print(f"[SearchAgent] Online events search for {city}: {result[:100]}...")
    return state

# Agent 3: Weather Agent
def weather_agent(state: State) -> State:
    """Agent to get current weather and suggest outfit."""
    city = state.city
    # Configure the tool that the model can call (get_city_weather)
    tool_config = {
        "tools": [
            {
                "toolSpec": {
                    "name": "get_city_weather",
                    "description": "Get current weather for a city",
                    "inputSchema": {
                        "json": {
                            "type": "object",
                            "properties": {
                                "city": {"type": "string", "description": "City name"}
                            },
                            "required": ["city"]
                        }
                    }
                }
            }
        ]
    }
    # We craft a user prompt to the model instructing it to fetch weather.
    user_message = f"Get current weather for {city}"
    output_msg, tool_res = generate_text(model_id=DEFAULT_MODEL_ID, tool_config=tool_config, user_message=user_message)
    # The weather_tool will have been called inside generate_text, and tool_res holds the weather string.
    weather_str = tool_res if tool_res else "Weather information not available."
    state.weather_info = weather_str
    print(f"[WeatherAgent] Weather for {city}: {weather_str}")
    return state


# Agent 4: Restaurants Recommendation Agent
def restaurants_agent(state: State) -> State:
    """Agent to get restaurant recommendations for the city."""
    city = state.city
    result = query_restaurants_tool(city)
    state.restaurant_recs = result
    print(f"[RestaurantsAgent] Restaurants for {city}: {result}")
    return state


# Agent 5: Analysis (Supervisor) Agent
def analysis_agent(state: State) -> State:
    """Agent to compile all info into a final answer."""
    city = state.city
    events = state.events_result or "No events information."
    weather = state.weather_info or "No weather info."
    restaurants = state.restaurant_recs or "No restaurant info."
    # Construct a prompt for the model to produce a comprehensive answer.
    # We explicitly mention the user's original question (including "what should I wear").
    if state.date:
        user_question = f"What’s happening in {city} on {state.date} and what should I wear?"
    else:
        user_question = f"What’s happening in {city} and what should I wear?"
    prompt = (
        f"You are an assistant compiling information for the city {city}.\n"
        f"Events:\n{events}\n\n"
        f"Weather:\n{weather}\n\n"
        f"Restaurants:\n{restaurants}\n\n"
        f"Now answer the user's question: '{user_question}'.\n"
        f"Provide a helpful, detailed response, including upcoming events and suggestions on what to wear given the weather. "
        f"Also recommend a couple of top restaurants in {city}."
    )
    # We will call the LLM without any tool usage for final answer (just pure generation).
    output_msg, _ = generate_text(model_id=DEFAULT_MODEL_ID, tool_config=None, user_message=prompt)
    # The output_msg is a dict; extract the text content
    answer_text = ""
    try:
        # output_msg['content'] might be a list containing a {'text': '...'} dict
        parts = output_msg.get("content", [])
        for part in parts:
            if "text" in part:
                answer_text += part["text"]
    except Exception as e:
        answer_text = output_msg  # fallback: might already be string
    state.final_answer = answer_text.strip()
    print(f"[AnalysisAgent] Final answer for {city}: {state.final_answer}")
    return state
