import json
import uuid
import os
import boto3
from graph import build_graph
from state import State

if os.environ.get("AWS_LAMBDA_FUNCTION_NAME") is None:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except Exception:
        pass

# Initialize the LangGraph application (compile the state machine)
APP = build_graph()

# Initialize DynamoDB for memory persistence
dynamo = boto3.resource('dynamodb', region_name=os.environ.get("AWS_REGION", "us-east-1"))
MEMORY_TABLE_NAME = os.environ.get("MEMORY_TABLE", "LangGraphMemory")
try:
    memory_table = dynamo.Table(MEMORY_TABLE_NAME)
except Exception as e:
    memory_table = None
    print(f"Warning: DynamoDB table not accessible - {e}")

def store_conversation(session_id: str, question: str, answer: str, city: str):
    """Store the latest Q&A (with city context) in the DynamoDB table."""
    if not memory_table:
        return
    # Dynamo update: add new entry to history list (and store last city separately if needed)
    update_expr = "SET #hist = list_append(if_not_exists(#hist, :empty_list), :new_item)"
    expr_attr = {
        "#hist": "History"
    }
    new_item = [{"question": question, "answer": answer, "city": city}]
    expr_vals = {
        ":new_item": new_item,
        ":empty_list": []
    }
    try:
        memory_table.update_item(
            Key={"SessionId": session_id},
            UpdateExpression=update_expr,
            ExpressionAttributeNames=expr_attr,
            ExpressionAttributeValues=expr_vals
        )
    except Exception as e:
        print(f"Error storing conversation to DynamoDB: {e}")

def load_last_city(session_id: str) -> str:
    """Retrieve the last city discussed in the session (from the latest history entry)."""
    if not memory_table:
        return ""
    try:
        resp = memory_table.get_item(Key={"SessionId": session_id})
        item = resp.get("Item")
        if not item or "History" not in item or len(item["History"]) == 0:
            return ""
        history = item["History"]
        last_entry = history[-1]
        return last_entry.get("city", "")
    except Exception as e:
        print(f"Error loading last city from DynamoDB: {e}")
        return ""

# Utility function to extract city and date from queries
try:
    import dateparser
except ImportError:
    dateparser = None
try:
    import spacy
except ImportError:
    spacy = None
if spacy:
    try:
        nlp = spacy.load("en_core_web_sm")
    except Exception as e:
        nlp = None

def extract_query_fields(text: str) -> dict:
    """Extract city and date from the text using NLP and date parsing."""
    fields = {}
    parsed_date = None
    if dateparser:
        try:
            parsed_date = dateparser.parse(text, settings={
                'TIMEZONE': 'America/New_York',
                'RETURN_AS_TIMEZONE_AWARE': True
            })
        except Exception:
            parsed_date = None
    if parsed_date:
        parsed_date = parsed_date.date()
        fields["date"] = parsed_date.isoformat()
    city_name = None
    if spacy and 'nlp' in globals() and nlp:
        doc = nlp(text)
        for ent in doc.ents:
            if ent.label_ in ("GPE", "LOC"):
                city_candidate = ent.text.strip()
                if city_candidate:
                    city_name = city_candidate
                    break
    if not city_name:
        import re
        match = re.search(r"\bin\s+([A-Za-z][A-Za-z\s]+)", text)
        if match:
            city_candidate = match.group(1)
            for sep in [" on ", " at ", " for ", " in ", "?"]:
                if sep in city_candidate:
                    city_candidate = city_candidate.split(sep)[0]
            city_candidate = city_candidate.strip(",. ")
            if city_candidate:
                city_name = city_candidate
    if city_name:
        fields["city"] = city_name
    return fields

# def lambda_handler(event, context):
#     """
#     AWS Lambda handler to process incoming requests.
#     Expects JSON input with either 'city' or a full 'question'.
#     Optionally a 'session_id' to maintain context.
#     """
#     # Parse request body if present (for HTTP API Gateway or Function URL POST)
#     body = {}
#     if "body" in event:
#         # If coming from API Gateway HTTP API, body might be JSON string
#         try:
#             body = json.loads(event["body"])
#         except:
#             body = event.get("body", {})  # might already be dict in some cases
#     else:
#         # Direct invocation or function URL with query parameters
#         body = event
#
#     # Determine session ID (use provided or generate a new one)
#     session_id = None
#     if "session_id" in body:
#         session_id = body["session_id"]
#     # If client didn't provide, we can use context or generate one
#     if not session_id:
#         # Try to get from Lambda context client info (if any), else random
#         session_id = str(uuid.uuid4())
#     # Determine city from input
#     city = None
#     user_question = ""
#     if "city" in body and body["city"]:
#         city = body["city"]
#         user_question = body.get("question") or f"What’s happening in {city} and what should I wear?"
#     elif "question" in body and body["question"]:
#         # If only a question is given, try to extract city name or use memory
#         user_question = body["question"]
#         # naive approach: find a city name in question by checking known city list from EVENTS_DB
#         from tools import EVENTS_DB
#         for evt in EVENTS_DB:
#             c = evt.get("city")
#             if c and c.lower() in user_question.lower():
#                 city = c
#                 break
#         if not city:
#             # If we still didn't find city, try memory
#             city = load_last_city(session_id)
#         if not city:
#             # Cannot proceed without city
#             return {
#                 "statusCode": 400,
#                 "body": json.dumps({"error": "City not specified or recognized in question."})
#             }
#     else:
#         return {
#             "statusCode": 400,
#             "body": json.dumps({"error": "Invalid input. Provide 'city' or 'question'."})
#         }
#     city = city.strip()
#     # Run the multi-agent workflow for the given city
#     initial_state = {"city": city}
#     try:
#         result_state = APP.invoke(initial_state)  # run the graph to completion:contentReference[oaicite:50]{index=50}:contentReference[oaicite:51]{index=51}
#     except Exception as e:
#         # Catch any errors during agent execution
#         err = f"Internal error during processing: {e}"
#         print(err)
#         return {
#             "statusCode": 500,
#             "body": json.dumps({"error": err})
#         }
#     final_answer = ""
#     if isinstance(result_state, dict):
#         # APP.invoke returns final state as dict
#         final_answer = result_state.get("final_answer", "")
#     elif isinstance(result_state, State):
#         final_answer = result_state.final_answer
#     else:
#         final_answer = str(result_state)
#     # Store the conversation in memory
#     store_conversation(session_id, user_question or f"City={city}", final_answer, city)
#     # Return the answer (and session_id so client can continue the session)
#     response_body = {
#         "session_id": session_id,
#         "answer": final_answer
#     }
#     return {
#         "statusCode": 200,
#         "headers": {"Content-Type": "application/json"},
#         "body": json.dumps(response_body)
#     }


def lambda_handler(event, context):
    """
    AWS Lambda handler to process incoming requests.
    Expects JSON input with either 'city' or a full 'question'.
    Optionally a 'session_id' to maintain context.
    """
    # Parse request body if present (for HTTP API Gateway or Function URL POST)
    body = {}
    if "body" in event:
        # If coming from API Gateway HTTP API, body might be JSON string
        try:
            body = json.loads(event["body"])
        except:
            body = event.get("body", {})  # might already be dict in some cases
    else:
        # Direct invocation or function URL with query parameters
        body = event

    # Determine session ID (use provided or generate a new one)
    session_id = None
    if "session_id" in body:
        session_id = body["session_id"]
    # If client didn't provide, we can use context or generate one
    if not session_id:
        # Try to get from Lambda context client info (if any), else random
        session_id = str(uuid.uuid4())
    # Determine city and date from input
    city = None
    user_question = ""
    if "city" in body and body["city"]:
        city = body["city"]
        date = None
        if "date" in body and body["date"]:
            date = body["date"]
        else:
            if "question" in body and body["question"]:
                fields = extract_query_fields(body["question"])
                if "date" in fields:
                    date = fields["date"]
        if not date:
            return {
                "statusCode": 200,
                "headers": {"Content-Type": "application/json"},
                "body": json.dumps({
                    "session_id": session_id,
                    "answer": "Please specify a date for the events you're interested in."
                })
            }
        user_question = body.get("question") or f"What’s happening in {city} on {date} and what should I wear?"
    elif "question" in body and body["question"]:
        user_question = body["question"]
        fields = extract_query_fields(user_question)
        city = fields.get("city") or load_last_city(session_id)
        date = fields.get("date")
        if not city or not date:
            if not city and not date:
                msg = "Please specify a city and date for the events you're interested in."
            elif not city:
                msg = "Please specify which city you're interested in."
            else:
                msg = "Please specify the date you're interested in."
            return {
                "statusCode": 200,
                "headers": {"Content-Type": "application/json"},
                "body": json.dumps({
                    "session_id": session_id,
                    "answer": msg
                })
            }
    else:
        return {
            "statusCode": 400,
            "body": json.dumps({"error": "Invalid input. Provide 'city' or 'question'."})
        }
    city = city.strip()
    date = date.strip()
    # Run the multi-agent workflow for the given city
    initial_state = {"city": city, "date": date}
    try:
        result_state = APP.invoke(initial_state)
    except Exception as e:
        # Catch any errors during agent execution
        err = f"Internal error during processing: {e}"
        print(err)
        return {
            "statusCode": 500,
            "body": json.dumps({"error": err})
        }
    final_answer = ""
    if isinstance(result_state, dict):
        # APP.invoke returns final state as dict
        final_answer = result_state.get("final_answer", "")
    elif isinstance(result_state, State):
        final_answer = result_state.final_answer
    else:
        final_answer = str(result_state)
    # Store the conversation in memory
    store_conversation(session_id, user_question or f"City={city}", final_answer, city)
    # Return the answer (and session_id so client can continue the session)
    response_body = {
        "session_id": session_id,
        "answer": final_answer
    }
    return {
        "statusCode": 200,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(response_body)
    }


# # Allow local testing by running `python app.py`
# if __name__ == "__main__":
#     test_cities = ["Tampa", "New York"]
#     for city in test_cities:
#         print("\n=== Testing for city:", city, "===")
#         state = APP.invoke({"city": city})
#         # state could be dict or State; normalize:
#         answer = state.get("final_answer") if isinstance(state, dict) else getattr(state, "final_answer", "")
#         print(f"Answer:\n{answer}\n")
