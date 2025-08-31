from dataclasses import dataclass, asdict
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver
from agents import events_database_agent, search_events_agent, weather_agent, restaurants_agent, analysis_agent
from state import State


def build_graph():
    """
    Build the LangGraph state graph connecting all agents.
    Returns a compiled app (graph) that can be invoked with an initial state.
    """
    # Initialize the state graph with our State class
    workflow = StateGraph(State)
    # Add agent nodes (name, function)
    workflow.add_node("Events Database Agent", events_database_agent)
    workflow.add_node("Online Search Agent", search_events_agent)
    workflow.add_node("Weather Agent", weather_agent)
    workflow.add_node("Restaurants Agent", restaurants_agent)
    workflow.add_node("Analysis Agent", analysis_agent)
    # Set the entry point (first agent to run)
    workflow.set_entry_point("Events Database Agent")
    # Define a routing function to decide whether to go to search or weather next
    def route_events(state: State):
        print(f"[Route] events_result = {state.events_result}")
        if state.events_result and state.events_result.strip().startswith("No upcoming events"):
            # If no events found locally, route to Online Search Agent
            print("[Route] No local events, routing to search agent.")
            return "Online Search Agent"
        else:
            # If we found events, skip search and go straight to Weather
            print("[Route] Local events found, routing to weather agent.")
            return "Weather Agent"
    # Add conditional edges from Events Agent to either Search or Weather
    workflow.add_conditional_edges(
        "Events Database Agent",
        route_events,
        {
            "Online Search Agent": "Online Search Agent",
            "Weather Agent": "Weather Agent"
        }
    )
    # Add the remaining fixed sequence edges
    workflow.add_edge("Online Search Agent", "Weather Agent")
    workflow.add_edge("Weather Agent", "Restaurants Agent")
    workflow.add_edge("Restaurants Agent", "Analysis Agent")
    workflow.add_edge("Analysis Agent", END)  # END signifies completion
    app = workflow.compile()
    return app
