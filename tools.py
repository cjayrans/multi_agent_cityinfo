import os
import json
import boto3
from langchain_community.utilities import OpenWeatherMapAPIWrapper
from tavily import TavilyClient
from dotenv import load_dotenv
load_dotenv()

import requests
import logging
import time
import random

# # Load the local events data into memory at startup
# EVENTS_DB = []
# events_file = os.path.join(os.path.dirname(__file__), 'data', 'eventsDB_data.json')
# if os.path.exists(events_file):
#     with open(events_file, 'r') as f:
#         EVENTS_DB = json.load(f)

EVENTS_RAG_LAMBDA_URL = os.environ.get("EVENTS_RAG_LAMBDA_URL")

tavily_api = None
if os.getenv("TAVILY_API_KEY"):
    tavily_api = TavilyClient(api_key=os.environ["TAVILY_API_KEY"])

# def events_database_tool(city: str) -> str:
#     """
#     Search local EVENTS_DB for upcoming events in the given city.
#     Returns a formatted string of up to 3 events, or a 'not found' message.
#     """
#     # Filter events for the city (case-insensitive match)
#     results = [evt for evt in EVENTS_DB if evt.get("city", "").lower() == city.lower()]
#     if not results or len(results) == 0:
#         return f"No upcoming events found for {city}."
#     # Sort by date (assuming event_date is in ISO format string)
#     results.sort(key=lambda evt: evt.get("event_date", ""))
#     top3 = results[:3]
#     # Format each event as "Name on Date: Description"
#     lines = [f"{evt['event_name']} on {evt['event_date']}: {evt['description']}" for evt in top3]
#     return "\n".join(lines)

def events_database_tool(city: str, date: str = None) -> str:
    """
    Search for upcoming events in the given city (and optionally on a specific date) via the external events service (RAG).
    Returns a formatted string of up to 3 events, or a 'not found' message.
    """
    # If RAG endpoint is configured, attempt to fetch events via network
    if EVENTS_RAG_LAMBDA_URL:
        try:
            for attempt in range(3):
                if attempt > 0:
                    backoff = 2 ** (attempt - 1)
                    jitter = random.random() * 0.5
                    time.sleep(backoff + jitter)
                payload = {"city": city}
                if date:
                    payload["date"] = date
                    payload["question"] = f"events in {city} on {date}"
                else:
                    payload["question"] = f"events in {city}"
                logging.info(f"Requesting events for {city}{(' on ' + date) if date else ''} (attempt {attempt+1})")
                response = requests.post(EVENTS_RAG_LAMBDA_URL, json=payload, timeout=(5, 10))
                if response.status_code == 200:
                    res_json = response.json()
                    events_data = res_json.get("events")
                    if not events_data:
                        logging.info(f"No events found in response for {city}.")
                        return f"No upcoming events found for {city}."
                    if isinstance(events_data, list):
                        if len(events_data) == 0:
                            logging.info(f"Empty events list for {city}.")
                            return f"No upcoming events found for {city}."
                        try:
                            events_data.sort(key=lambda evt: evt.get("event_date", ""))
                        except Exception as e:
                            logging.warning(f"Failed to sort events list for {city}: {e}")
                        top_events = events_data[:3]
                        lines = [f"{evt['event_name']} on {evt['event_date']}: {evt['description']}" for evt in top_events]
                        events_text = "\n".join(lines)
                        logging.info(f"Received {len(events_data)} events for {city}, returning {len(top_events)}.")
                        return events_text
                    elif isinstance(events_data, str):
                        logging.info(f"Received events text for {city}: {events_data[:60]}...")
                        return events_data
                    else:
                        logging.warning(f"Unexpected format in events response for {city}: {type(events_data)}")
                        return f"No upcoming events found for {city}."
                else:
                    logging.warning(f"Attempt {attempt+1} got HTTP {response.status_code} from RAG service for {city}.")
                    continue
        except Exception as e:
            logging.error(f"Error fetching events for {city}: {e}")
        logging.warning(f"Network events fetch failed for {city}, falling back to local data.")
    # If all attempts failed:
    return f"No upcoming events found for {city}."

def search_tool(city: str) -> str:
    """
    Use Tavily API to search for upcoming events in the city if not found in local DB.
    Returns a summary of events from the web search.
    """
    if not tavily_api:
        return f"(No web search available for {city} - Tavily API not configured.)"
    query = f"Upcoming events in {city}"
    try:
        response = tavily_api.search(query, search_depth="advanced")
        # Tavily returns a JSON with 'results', each having 'content'
        contents = [res["content"] for res in response.get("results", [])]
        if not contents:
            return f"No upcoming events found online for {city}."
        # Concatenate top results content
        summary = "\n\n".join(contents[:2])  # take first 2 results to summarize (to limit length)
        return summary
    except Exception as e:
        return f"Error searching events for {city}: {e}"

def weather_tool(city: str) -> str:
    """
    Fetch current weather information for the city using OpenWeatherMap API (via LangChain wrapper).
    Returns a string describing the weather.
    """
    # DELAYED IMPORT keeps you on the wrapper but avoids INIT-time import failures in Lambda
    from langchain_community.utilities import OpenWeatherMapAPIWrapper
    try:
        weather_api = OpenWeatherMapAPIWrapper()  # reads OPENWEATHERMAP_API_KEY
        # The OpenWeatherMapAPIWrapper's run method takes a location string.
        result = weather_api.run(city)
        return result  # e.g., "In City, it is 85°F (29°C) under clear sky."
    except Exception as e:
        # weather_str = f"Unable to get weather for {city}: {e}"
        return f"Unable to get weather for {city}: {e}"

# (Optional) A simple dataset of top restaurants per city for recommendations
CITY_RESTAURANTS = {
    "New York": [
        "Le Bernardin (⭐ 5) - Upscale French seafood restaurant.",
        "Katz's Delicatessen (⭐ 4.5) - Famous NYC deli known for pastrami."
    ],
    "Tampa": [
        "Columbia Restaurant (⭐ 4.5) - Iconic Cuban restaurant in Tampa.",
        "Ulele (⭐ 4.5) - Native-inspired dishes & craft beers."
    ],
    # ... (you can add more cities or data as needed)
}

def query_restaurants_tool(city: str) -> str:
    """
    Retrieve top restaurants for the city from a predefined list (as a stub for RAG).
    Returns a formatted list of recommendations.
    """
    recs = CITY_RESTAURANTS.get(city)
    if not recs:
        return f"No restaurant recommendations available for {city}."
    # Join into a single string (each on new line or bullet)
    return "Top Restaurants:\n" + "\n".join([f"- {r}" for r in recs])


# Amazon Bedrock LLM invocation using Converse API (supports tool use)
bedrock_client = None
if os.getenv("AWS_REGION"):
    bedrock_client = boto3.client("bedrock-runtime", region_name=os.environ.get("AWS_REGION"))
else:
    print("No AWS_REGION variable found")

DEFAULT_MODEL_ID = os.environ.get("BEDROCK_MODEL_ID", "anthropic.claude-3-sonnet-20240229-v1:0")  # example model ID (replace with actual Bedrock model ID for Mistral)

def generate_text(model_id: str, tool_config: dict, user_message: str):
    """
    Invoke the Bedrock model (via converse API) with an optional tool (function) configuration.
    If tool_config is provided, the model can use those tools.
    Returns (output_message, tool_used_result):
      - output_message: the final model message (dict with 'content')
      - tool_used_result: if a tool was used, the result from the tool call (otherwise None)
    """
    if bedrock_client is None:
        raise RuntimeError("Bedrock client is not initialized. Check AWS credentials/region.")
    # Prepare the conversation messages payload
    messages = [{"role": "user", "content": [{"text": user_message}]}]
    kwargs = {
        "modelId": model_id,
        "messages": messages,
        "inferenceConfig": {"maxTokens": 1024, "temperature": 0},
    }
    if tool_config:
        kwargs["toolConfig"] = tool_config
    tool_result = None
    while True:
        # Call Bedrock Converse API
        response = bedrock_client.converse(**kwargs)
        output_message = response.get("output", {}).get("message")
        if not output_message:
            break  # no message, something went wrong or conversation ended
        messages.append(output_message)  # add assistant's message to the conversation
        stop_reason = response.get("stopReason")
        # If the model is requesting to use a tool/function
        if stop_reason == "tool_use":
            # Find the part of content with "toolUse"
            tool_use_part = next(
                (part for part in output_message.get("content", []) if "toolUse" in part),
                None
            )
            if not tool_use_part:
                raise RuntimeError("Malformed tool request: 'toolUse' not found in message content")
            tool_use = tool_use_part["toolUse"]
            tool_name = tool_use["name"]
            tool_input = tool_use["input"]
            tool_use_id = tool_use.get("toolUseId")
            # # Extract tool request details from the assistant message
            try:
                if tool_name == "get_upcoming_events":
                    result = events_database_tool(tool_input.get("city", ""))
                    json_content = {"events": result}
                elif tool_name == "search_events_online":
                    result = search_tool(tool_input.get("city", ""))
                    json_content = {"events": result}
                elif tool_name == "get_city_weather":
                    result = weather_tool(tool_input.get("city", ""))
                    json_content = {"weather": result}
                elif tool_name == "get_restaurant_recs":
                    result = query_restaurants_tool(tool_input.get("city", ""))
                    json_content = {"restaurants": result}
                else:
                    raise ValueError(f"Unknown tool requested: {tool_name}")
                # Prepare the tool result payload to send back to model
                tool_result = result  # save for returning to caller if needed
                tool_response = {
                    "toolUseId": tool_use_id,
                    "content": [{"json": json_content}]
                }
            except Exception as e:
                # If tool execution fails, return an error to the model
                error_msg = str(e)
                tool_response = {
                    "toolUseId": tool_use_id,
                    "status": "error",
                    "content": [{"json": {"error": error_msg}}]
                }
            # Append the tool result as a user message (per Bedrock function-calling protocol)
            messages.append({"role": "user", "content": [{"toolResult": tool_response}]})
            # Update the payload for next iteration with new messages
            kwargs["messages"] = messages
            # Continue the loop (model will consume tool result and respond)
            continue
        else:
            # If stop_reason is not 'tool_use', the conversation is done (final answer ready)
            break
    return output_message, tool_result
