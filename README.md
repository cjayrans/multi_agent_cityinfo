# Building a Multi‑Agent LLM System with LangGraph on AWS (Step‑by‑Step)

> **Audience:** Beginner–intermediate engineers who want a complete, repeatable, production‑style walkthrough.
>
> **Scope:** End‑to‑end: data prep → state & agents → LangGraph orchestration → containerized Lambda (Python **3.12**) → public endpoint (Function URL or HTTP API) → S3‑hosted frontend → DynamoDB session memory → CORS testing & troubleshooting.
>
> **Code policy for this README:** No Python/JavaScript snippets. CLI (bash) and JSON are included.

---

## 1) Introduction

This repository demonstrates how to design, build, and deploy a **multi‑agent LLM system** with **LangGraph** on **AWS**. The app (“CityInfo Assistant”) answers questions such as *“What’s happening in Tokyo and what should I wear?”* by coordinating multiple specialized agents (Events → Weather → Restaurants → Analysis) over a shared state object, with optional online search fallback.

You will:

* Develop locally with Python **3.12** and Docker.
* Containerize for **AWS Lambda (python3.12 base image)**.
* Expose a **public endpoint** (Lambda Function URL or API Gateway HTTP API).
* Host a lightweight web **frontend** in **S3 (static website)**.
* Persist session memory in **DynamoDB** (serverless, pay‑per‑request).

---

## 2) Architecture Overview

**Components**

* **State & Memory**: `state.py` holds per‑request orchestration state. Long‑lived session history is stored in **DynamoDB**.
* **Tools Layer**: `tools.py` exposes event lookup, weather, (optional) web search, and simple restaurant suggestions; LLM calls via Amazon Bedrock.
* **Agents Layer**: `agents.py` defines task‑focused agents (events/search/weather/restaurants/analysis) that read/write the state and call tools.
* **Graph Orchestrator**: `graph.py` defines a **LangGraph StateGraph** wiring agents and conditional routing.
* **App Entrypoint**: `app.py` adapts the graph to AWS Lambda (handler), parses requests, attaches CORS, and updates memory.
* **Frontend**: `frontend/index.html` is a static chat UI that POSTs to your backend URL.
* **Container & Infra**: `Dockerfile` (Lambda python3.12 base), **ECR** (image registry), **Lambda** (compute), **Function URL or API Gateway** (public endpoint), **S3** (static hosting).

**Flow (happy path)**

1. Frontend POST → backend URL → `app.py` handler.
2. Handler parses input → loads/updates DynamoDB session → invokes LangGraph app with initial state (city + session\_id).
3. Graph routes: Events DB → (optional) Online Search → Weather → Restaurants → Analysis composer.
4. Final answer returned; handler writes turn to session history; JSON response sent to frontend.

---

## 3) Prerequisites and Setup

**Required**

* macOS Terminal or PyCharm Terminal.
* **Python 3.12** installed locally.
* **Docker** installed and running.
* **AWS CLI v2** installed and configured.
* AWS account with access to **Lambda, ECR, API Gateway (optional), S3, DynamoDB, Bedrock**.
* API keys as needed: **OpenWeatherMap** (required), **Tavily** (optional), Bedrock model access in chosen region.

**Verify environment** (run in Terminal):

```bash
python3.12 --version
aws --version
aws sts get-caller-identity
```

> Keep secrets out of source control. Use environment variables in Lambda configuration for keys and table names.

**Install Required Python Packages** (run in Terminal)
Create and activate a python virtual environment (skip if using an IDE that manages this):
```bash
python3 -m venv venv  
source venv/bin/activate
```
Install the core packages:
```bash
pip install langgraph langchain boto3 langchain-aws tavily-python pyowm python-dotenv pyowm setuptools
```
**Repo layout (final):**

```
multi_agent_cityinfo/
├─ data/
│  └─ eventsDB_data.json
├─ agents.py
├─ app.py
├─ graph.py
├─ state.py
├─ tools.py
├─ requirements.txt
├─ Dockerfile
└─ frontend/
   └─ index.html
```

---

## 4) Preparing the Dataset (Events Data)

**Purpose:** Provide structured, low‑latency city events that ground the assistant before resorting to online search. In a production scenario, this could be a real database or an API. For our educational project, download or copy the JSON content from the AWS sample repository, raw.githubusercontent.comraw.githubusercontent.com. Save this content as data/eventsDB_data.json.

**Steps**

1. Place your curated dataset at `data/eventsDB_data.json`.
2. Keep records compact (city, title, date, brief description). Example field set (not code): `{"city":"Tampa","title":"…","date":"YYYY‑MM‑DD","desc":"…"}`.
3. Confirm `tools.py` loads this file on startup so agents can resolve local events first.

**Tips**

* Keep only a few entries per city for clarity during testing.
* Replace or augment later with an actual events API if desired.

---

## 5) Define the State class (`state.py`)

**Why this file exists (design change):** Created a dedicated **`state.py`** to centralize schema and lifecycle. A more ad-hoc approach would be to create the state inside `graph.py` and agent code, but would make the routing brittle and debugging difficult.

**What the State tracks** (typical fields; not code):

* **Input:** `city`, optional `question`, `session_id`.
* **Agent outputs:** `events_result`, `weather_info`, `restaurant_recs`, `analysis_summary`.
* **Control flags:** routing decisions like “no local events → try search”.

**Benefits**

* Clear contract between agents.
* Easier logging and replay.
* Safer evolution (add fields without breaking nodes).

---

## 6) Implementing Tools and Utility Functions (`tools.py`)

**Goal:** Isolate side‑effects and external calls from agent logic. Tools are the only code that reads files, hits APIs, or calls the LLM.

**Capabilities**:

* **Events Database Tool**: Loads `data/eventsDB_data.json` once; returns up to N city events with light formatting. Primary data source for events.
* **Online Search Tool (optional)**: Uses Tavily if local events are empty; requires `TAVILY_API_KEY` in environment.
* **Weather Tool**: Invokes OpenWeatherMap to fetch current conditions or a short forecast; requires `OPENWEATHERMAP_API_KEY`. Notes:

  * Ensure `pyowm` is installed at build time.
  * For older libs that import `pkg_resources`, pin `setuptools<81` within `requirements.txt` to avoid import removal warnings in Lambda images.
* **Restaurants Tool**: Simple, static suggestions per city to keep the example focused (can be replaced later with a real data source or RAG).
* **Text Generation (LLM)**: Calls **Amazon Bedrock** Converse API with a budget‑friendly `DEFAULT_MODEL_ID` provided via env var (e.g., a Anthropic Claude 3 Sonnnet). Supports structured prompts and tool‑use when appropriate.

**Operational guidance**

* Defer heavy imports to function scope to reduce Lambda cold start time.
* Validate API responses; raise concise errors that the analysis agent can summarize.

---

## 7) Defining Agent Functions (`agents.py`)

**Agents** are pure functions over state:

* **Events Agent**: Reads city → queries Events DB → writes `events_result`.
* **Search Agent** (conditional): If no local events → queries web search → updates `events_result`.
* **Weather Agent**: Reads city → calls Weather Tool → writes `weather_info`.
* **Restaurants Agent**: Reads city → proposes 2–3 options → writes `restaurant_recs`.
* **Analysis/Composer Agent**: Reads all prior outputs → composes the final `answer` with concise, actionable guidance.

**Debugging**

* Each agent logs a short, human‑readable line (start/end + summary of result) for CloudWatch.

---

## 8) Setting Up the Graph and State (`graph.py`)

**Graph** = nodes (agents/tools) + edges (routing). We compile a **StateGraph** once at import and reuse it on each invocation.

**Key points**

* Initial node = Events Agent.
* Conditional edge: if `events_result` is empty → Search Agent; else skip.
* Then Weather → Restaurants → Analysis.
* Final output written to state and returned to the handler.

**Why this matters**

* Deterministic orchestration is auditable and testable.
* You can insert new agents (e.g., safety checker) by editing only the graph.

---

## 9) Building the Application Entry Point (`app.py`)

This file adapts the graph to AWS Lambda and adds **CORS** + **memory**.

**Create `app.py`:**

1. **Imports & global init**: load the compiled graph once at import; create AWS SDK clients (Bedrock, DynamoDB) as globals.
2. **Environment**: read `AWS_REGION`, `BEDROCK_MODEL_ID`, `OPENWEATHERMAP_API_KEY`, `MEMORY_TABLE` (DynamoDB table created using AWS Console as outlined below), optional `TAVILY_API_KEY`.
3. **CORS helpers**: small functions that emit `Access-Control-Allow-Origin`, `Methods`, `Headers`, `Max-Age`; use them on *every* return, including errors and preflight.
4. **Request parsing**: accept either `{ "city": "…" }` or `{ "question": "…" }`; if only `question` is provided, perform a simple city extraction (pattern‑based) to keep UX friendly.
5. **Session memory (DynamoDB)**: load prior turns for `session_id` (if provided) and append the new turn after producing an answer. Keep each item small (Q/A tuples + city).
6. **Graph invocation**: call the compiled LangGraph app with `{ city, session_id }` and capture outputs.
7. **Response**: return a JSON object with `{ session_id, answer }` and CORS headers.
8. **Preflight handling**: if `OPTIONS`, return `204` + CORS headers immediately.

**Create the DynamoDB table (once per environment)**

Using the AWS Console navigate to DynamoDB service -> Create Table, enter table name "LangGraphMemory" with a primary key "SessionID" (string).

An alternative version is to use the AWS CLI (single‑line, no continuations):
```bash
AWS_REGION=us-east-1
aws dynamodb create-table --table-name LangGraphMemory --attribute-definitions AttributeName=SessionId,AttributeType=S --key-schema AttributeName=SessionId,KeyType=HASH --billing-mode PAY_PER_REQUEST --region $AWS_REGION
```

**Verify table**

```bash
aws dynamodb describe-table --table-name LangGraphMemory --region $AWS_REGION --query 'Table.TableStatus'
```

---

## 10) Containerizing the Application for AWS Lambda

We target the **Lambda Python 3.12 base image** and copy the project into `/var/task`. The simplest method is to use a container image. We will create a Docker image containing our application and use Lambda’s container support to run it. This avoids dealing with Lambda size limits and packaging complexities.

**Create `Dockerfile`:**
Within the project's root directory (same level as `app.py`) create a file named `Dockerfile` with the following content:
```dockerfile
FROM public.ecr.aws/lambda/python:3.12
 2.  
# Keep builds reproducible & quiet
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_PROGRESS_BAR=off \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
 
WORKDIR /var/task
  
# 1) Install deps (leverage layer cache)
COPY requirements.txt /var/task/
RUN python -m pip install --no-cache-dir -r requirements.txt
  
# 2) Copy code last (changes won’t invalidate dependency layer)
COPY . /var/task/
  
# Lambda entrypoint (module.function)
CMD ["app.lambda_handler"]

```

**Create `requirements.txt`:**
```requirements.txt
langgraph==0.6.4
langgraph-prebuilt==0.6.4
langgraph-sdk==0.2.0
langgraph-checkpoint==2.1.1
langchain==0.3.27
boto3==1.40.8
langchain-aws==0.2.30
langchain_community==0.3.27
langchain-core==0.3.74
langchain-text-splitters==0.3.9
tavily-python==0.7.10
python-dotenv==1.1.1
pyowm==3.3.0
setuptools<81
```

---

## 11) Deploying to AWS Lambda (and Setting Up API Endpoint)

You can expose the container through either **Lambda Function URL** (fastest) or **API Gateway HTTP API** (more control). Given this guide was created for educational purposes with an emphasis on low-cost, we have gone with the use of a Lambda Function URL. Otherwise, the creation of an API Endpoint would be more appropriate for high-traffic, low-latency expectations. 
We need to host the image in Amazon Elastic Container Registry (ECR) to use it in Lambda.

### 11.1 ECR: Create ECR repo, build, push image to ECR

```bash
export AWS_REGION=us-east-1

export OPENWEATHERMAP_API_KEY=xxxxxxxxxxxxxxxxxxxxxxxxx // <— Replace with your OPENWEATHERMAP_API_KEY
export TAVILY_API_KEY=xxxxxxxxxxxxxxxxxxxxxxxxx // <— Replace with your TAVILY_API_KEY

export AWS_ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
aws ecr get-login-password --region "$AWS_REGION" | docker login --username AWS --password-stdin "$AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com"
export DEFAULT_MODEL_ID=anthropic.claude-3-sonnet-20240229-v1:0
export BEDROCK_MODEL_ID=anthropic.claude-3-sonnet-20240229-v1:0
export DEFAULT_EMBEDDINGS=amazon.titan-embed-text-v2:0
export REPO_NAME=multi-agent-cityinfo
export IMAGE_TAG=prod-$(date +%Y%m%d%H%M)
aws ecr describe-repositories --repository-names "$REPO_NAME" --region "$AWS_REGION" >/dev/null 2>&1 \
  || aws ecr create-repository --repository-name "$REPO_NAME" --region "$AWS_REGION"

docker build -t "$REPO_NAME:$IMAGE_TAG" .
docker tag  "$REPO_NAME:$IMAGE_TAG" "$AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com/$REPO_NAME:$IMAGE_TAG"
docker push "$AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com/$REPO_NAME:$IMAGE_TAG"
```

### 11.2 Lambda function (create or update) 
#### __Prerequisites__:
 * Container image already pushed to ECR (e.g., `multi-agent-cityinfo:latest`).
 * You know your Bedrock region (e.g., `us-east-1` or `us-west-2`).

#### __Create the Lambda Function__:
 * Open AWS Lambda → Create function.
 * Packaging: select Container image.
 * Name: `MultiAgentCityInfoFunction`.
 * Image: Browse images → pick your ECR image (`multi-agent-cityinfo:latest`).
 * Runtime: auto-detected from the image (Python 3.12). If prompted, pick Python 3.12.
 * Click Create function.

#### __Execution role (IAM)__:
You can reuse an existing role, or create a new one and attach:
 * __Logging__: `AWSLambdaBasicExecutionRole` (CloudWatch Logs).
 * __Bedrock__: either `AmazonBedrockFullAccess` or a least-privilege policy that includes:
   * bedrock: `InvokeModel`, `bedrock:InvokeModelWithResponseStream`, `bedrock:Converse*`
 * __DynamoDB__ (if you persist sessions/transcripts there): either AmazonDynamoDBFullAccess or a policy scoped to your table(s) with:
   * dynamodb:PutItem, GetItem, Query, UpdateItem

Tip: In production, scope resources (Bedrock model ARNs, specific DynamoDB tables) and add KMS/Secrets Manager permissions if you use them.

#### __Lambda Function Configurations__:
In the function Configuration tab:
 * __Memory__: 1024 MB (adjust as needed)
 * __Timeout__: 60 seconds (Bedrock calls can take a few seconds, especially cold starts) 

#### __Set Environment Variables__:
Set the variables your code expects. Lambda env vars are encrypted at rest; your code reads them via os.environ[...].

| Key                      | Example Value                             | Notes                           |
| ------------------------ | ----------------------------------------- | ------------------------------- |
| `AWS_REGION`             | `us-east-1`                               | Region where Bedrock is enabled |
| `BEDROCK_MODEL_ID`       | `anthropic.claude-3-sonnet-20240229-v1:0` | Override if not using default   |
| `DEFAULT_MODEL_ID`       | `anthropic.claude-3-sonnet-20240229-v1:0` | Keep in sync with above         |
| `DEFAULT_EMBEDDINGS`     | `amazon.titan-embed-text-v2:0`            | If RAG/KB uses Titan embeddings |
| `OPENWEATHERMAP_API_KEY` | `xxxxxxxxxxxxxxxxxxx`                     | Required for weather tool       |
| `TAVILY_API_KEY`         | `xxxxxxxxxxxxxxxxxxx`                     | Optional search fallback        |
| `REPO_NAME`              | `multi-agent-cityinfo`                    | Optional                        |
| `MEMORY_TABLE`           | `LangGraphMemory`                         | If using DynamoDB               |

#### __Enable Function URL + CORS__:
 * In Configuration → Function URL: Create function URL
   * Auth type: NONE (public) (for prototyping; protect in prod)
   * Additional settings:
     * Invocation mode: Buffered (default)
     * Configure CORS: Enabled
       * Allow origin: your frontend origin - defined below after creating your S3 bucket static URL (e.g., `http://<PROJECT BUCKET NAME>.s3-website-<region>.amazonaws.com`)
       * Allow headers: `content-type,authorization`
       * Allow methods: `POST` (add `GET` if you support it)
       * Max age: `600`
 * Save. Note the URL:
`https://<random>.lambda-url.<region>.on.aws/`

CORS on Function URL controls browser access only; with Auth = NONE any client can still call the URL. Lock down later with WAF, auth, or API Gateway if needed.

#### __Event Shape__:
When invoked via Function URL, Lambda typically receives a payload with `body` (string). Your handler should parse JSON from `event["body"]` if present; otherwise read top-level keys. The sample code handles both.

#### _Test Backend with curl_:
cURL (POST JSON):
```bash
bash
Copy
Edit
curl -sS -X POST "$FUNC_URL" \
  -H "content-type: application/json" \
  -d '{"question":"What’s happening in New York and what should I wear?"}' | jq
```
Expected: {"answer": "...", "session_id": "..."} (if your code returns session IDs).

---

## 12) Building the Frontend Interface (`frontend/index.html`)

**Goal:** Serve a minimal web chat UI that POSTs to your backend.
#### __What It Does__:
This simple script does the following: when the user clicks "Send" or presses Enter, it takes the text from the input box. If it's non-empty, it appends it to the chat area as a user message, then sends an AJAX POST to our API. If we have an existing sessionId, it includes it in the payload so the backend will use the same session (and thus same DynamoDB item for memory). When the response comes, it saves the session_id (for the first request) and appends the assistant’s answer to the chat. It also handles errors by displaying an error message from the server or a connection failure message. 

**Steps**

1. __Update `index.html` File__: Open `frontend/index.html` and `set `apiUrl` to your **Lambda Function URL** from the lambda function URL setup step, or **API URL**.
2. __Host on S3__: Create an S3 bucket for static website hosting (one‑time):

   __2.a__ __Create S3 bucket__ (e.g., travel-planner-chat-ui).

    * Disable “Block all public access” if you want a public demo.
   
   __2.b__ __Enable static website hosting__:

     * (selected S3 bucket) Properties → Static website hosting → Host a static website → index.html as index doc.
   
   __2.c__ __Upload `index.html`__ -> set the file’s permissions to public read 

   __2.d__ Make the object public:

     * Easiest: add bucket policy like:

```json
{
  "Statement": [{
    "Effect": "Allow",
    "Principal": "*",
    "Action": "s3:GetObject",
    "Resource": "arn:aws:s3:::<YOUR_BUCKET_NAME>/*"
  }]
}
```

__Note__: DO NOT set CORS configurations at the S3 Bucket Level, this was done when creating out Lambda’s Functional URL. 

**CORS expectations**

* Browser preflight (OPTIONS) must return `Access-Control-Allow-Origin` matching your exact S3 website origin (scheme+host).
* Your POST must also return that header on **every** response path. If your preflight is OK but POST fails with CORS, ensure the Lambda handler sends CORS headers even on errors.


## 13) Identify & Access S3 Website Endpoint 
Find the Bucket Static Website URL from the S3 console (it will be something like `http://<PROJECT BUCKET NAME>.s3-website-[REGION].amazonaws.com`). Open that URL in your browser – you should see the simple interface. Type a question, e.g., "What's happening in Tokyo and what should I wear?" and press Send. The first call might take a few seconds (Lambda cold start, plus Bedrock model cold start). Then you should see the assistant’s response appear. You can then try a follow-up question: e.g., after it answers about Tokyo, type "What about restaurants?" and send – now because we implemented memory, it should remember Tokyo and return restaurant info (assuming our static data or model covers it). The session continuity is facilitated by the `session_id` maintained in the web app and the DynamoDB storage on the backend.

Example:
`http://<YOUR_BUCKET_NAME>.s3-website-us-east-1.amazonaws.com`


---

## 14) Troubleshooting (fast fixes)

**CORS error in browser**

* Confirm your frontend origin string exactly (e.g., `http://<S3 Bucket Name>.s3-website-us-east-1.amazonaws.com`).
* Function URL: run the CORS update again with that origin; re‑test with curl preflight and POST.
* API Gateway: set API CORS and grant `lambda:InvokeFunction` permission; re‑test.

**“Invalid choice” for `update-function-url-config`**

* You’re using **AWS CLI v1**. Install/upgrade **AWS CLI v2** or set CORS via a short boto3 script.

**“Unable to locate credentials” inside container**

* For local docker runs, pass env vars explicitly or test the live Lambda instead. The deployed Lambda uses its execution role and configured env vars.

**`pyowm` / `pkg_resources` import issues**

* Pin `setuptools<81` in your build to keep `pkg_resources` import path available for older libs.

**No local events for city**

* Ensure `data/eventsDB_data.json` is in the image. Add a few known cities for demo.

---

## 15) Operational Notes & Defaults

* **Python**: 3.12 end‑to‑end (local + Lambda base image).
* **Regions**: examples use `us-east-1`. Align Bedrock model region accordingly.
* **Costs**: choose a **budget Bedrock model** for learning; set modest token limits.
* **Observability**: CloudWatch Logs shows per‑agent prints; expand with structured logs as needed.
* **Security**: Do not commit API keys. Prefer Lambda env vars or Secrets Manager.
* **Extensibility**: Swap restaurants for a RAG tool; add safety/guardrail agent; replace events DB with a real API.

---

## 16) Appendix: One‑glance Command Index

* **Build image**: `docker build -t multi-agent-cityinfo .`
* **Local lambda test**: `docker run --rm -p 9000:8080 multi-agent-cityinfo && curl -X POST http://localhost:9000/2015-03-31/functions/function/invocations -H "Content-Type: application/json" -d '{"city":"London"}'`
* **ECR login**: `aws ecr get-login-password --region us-east-1 | docker login --username AWS --password-stdin $AWS_ACCOUNT_ID.dkr.ecr.us-east-1.amazonaws.com`
* **Push image**: `docker tag $REPO:$TAG $AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com/$REPO:$TAG && docker push $AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com/$REPO:$TAG`
* **Create/Update Lambda**: `aws lambda create-function … || aws lambda update-function-code …`
* **Set env vars**: `aws lambda update-function-configuration --environment "Variables={…}"`
* **Function URL**: `aws lambda create-function-url-config --auth-type NONE` then set CORS with `update-function-url-config`.
* **API Gateway**: `aws apigatewayv2 create-api …` then `update-api` for CORS and `lambda add-permission`.
* **DynamoDB table**: `aws dynamodb create-table --table-name LangGraphMemory …`
* **Frontend deploy**: `aws s3 cp frontend/ s3://<bucket>/ --recursive`

---
