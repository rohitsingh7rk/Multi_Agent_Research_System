# Multi-Agent Research System — RohitAI edition

A Python/Streamlit research application with the original four-stage workflow: search agent, reader agent, writer, and critic. In live mode, the search and reader agents use LangChain's agent interface, Tavily retrieves web evidence, and a configurable language model drafts and critiques a report. The application attaches actual retrieved source URLs rather than accepting invented links.

## Windows quick start (Python 3.11 or 3.12)

1. Extract the complete ZIP and open the extracted folder containing app.py in VS Code.
2. In the integrated PowerShell terminal, run:

   ~~~powershell
   python --version
   .\setup.bat
   ~~~

   The setup script creates .venv, installs Streamlit and python-dotenv, and copies .env.example to .env only if it does not exist. No virtual environment activation or execution policy change is necessary.

3. Launch:

   ~~~powershell
   .\START_RESEARCH.bat
   ~~~

4. Open http://127.0.0.1:8501/ in a browser. Enter a topic and select **Run offline demonstration**. The example is intentionally fictional: it demonstrates how the stages fit together, and is not a report about your topic. The offline demonstration makes no model or web search calls. Stop the server with Ctrl+C.

If port 8501 is already occupied, run the following alternative after setup:

~~~powershell
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8502
~~~

## Enable real web research with Groq and Tavily

Install optional live dependencies using the same environment:

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-live.txt
~~~

Open .env and enter your own API keys:

~~~dotenv
RESEARCH_MODE=live
LLM_PROVIDER=groq
GROQ_API_KEY=
GROQ_MODEL=openai/gpt-oss-120b
TAVILY_API_KEY=
ANTHROPIC_API_KEY=
ANTHROPIC_MODEL=
~~~

The Groq model is configurable and needs to support tool calling. Use a model available to your account. Get keys from https://console.groq.com/keys and https://app.tavily.com/. Never commit a real .env file or share screenshots showing credentials.

For the original Claude provider, set LLM_PROVIDER=anthropic, fill ANTHROPIC_API_KEY and ANTHROPIC_MODEL with a supported model available to your account, keep the Tavily key, and restart. The original hard-coded Claude model was removed rather than assuming its availability.

Start the dashboard again with .\START_RESEARCH.bat. Enter a research topic and click **Run research**. Live requests consume provider quotas and may incur costs depending on your account; no external provider requests run until the button is pressed.

Mode configuration:
- auto (default): live when both required provider and Tavily keys and a model are configured; otherwise offline demonstration.
- demo: always offline even when keys are configured.
- live: require configured keys/model, display a clear missing-configuration error rather than pretending to research.

The model and search service receive the topic, retrieved text and prompts as needed. Do not enter sensitive or confidential information.

## Architecture

~~~text
User topic
    |
    v
Search agent --- Tavily Search
    |
    v
Reader agent --- Tavily Extract (retrieved URLs only)
    |
    v
Writer chain --- grounded report draft with source IDs
    |
    v
Critic chain --- review draft against evidence
    |
    v
Streamlit tabs + Markdown report download
~~~

The original two tool-calling agents and two prompt chains remain. The same pipeline drives both the UI and the CLI. Live research records actual retrieved sources, rather than treating the agents' prose as evidence. Search and extraction are bounded (up to two search calls and two extractions per run, and at most eight retained sources). Direct arbitrary URL fetching is replaced by Tavily Extract and restricted to the current search results. If extraction fails, the source is explicitly labeled snippet-only. Unknown citation IDs and unretrieved URLs in the draft are rejected. The critic can fail without discarding a valid draft. The critic score is subjective, not proof of accuracy.

## CLI and tests

Run an offline example from a separate terminal:

~~~powershell
.\.venv\Scripts\python.exe pipeline.py --demo "Recent solid-state battery research"
~~~

Run the same pipeline using your .env settings (this may use API quota):

~~~powershell
.\.venv\Scripts\python.exe pipeline.py "Recent solid-state battery research"
~~~

Run tests without real model or search service requests:

~~~powershell
.\.venv\Scripts\python.exe -m unittest discover -v
~~~

Core tests cover demo mode, configuration, source validation, bounded calls, duplicate results, evidence flow, missing sources, extraction failures, citation rejection, and retaining a draft if the critic fails. Optional integration smoke tests execute Streamlit and the actual LangChain agent/chain code with mocked providers when their dependencies are installed. The GitHub Actions workflow installs the live dependencies and runs both core and mocked integration tests after a push.

Validation for this edition: 25 tests passed under Python 3.12, including the Streamlit dashboard and the actual LangChain tool loop with mocked provider responses. Live authenticated requests and the Windows batch launchers were not executed in the Linux test environment.

## Files

- app.py — Streamlit UI
- agents.py — model factory, search and reader agents, writer and critic chains
- pipeline.py — shared orchestration, demo and live modes, command line interface
- tools.py — bounded Tavily search and extraction
- config.py — environment configuration
- requirements.txt / requirements-live.txt — core and optional live dependencies
- setup.bat / START_RESEARCH.bat — Windows commands
- test_pipeline.py / test_integrations.py — mocked tests

## Publish to GitHub and add screenshots

Create an empty GitHub repository. From the extracted project folder:

~~~powershell
git init
git add .
git status
git commit -m "Add multi-agent research system"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/YOUR_REPOSITORY.git
git push -u origin main
~~~

Before committing, check that .env and .venv are ignored. Retain accurate source credit and confirm redistribution permission for the original project.

To display screenshots, run the application, capture screenshots without credentials, and save them as images/dashboard.png and images/report.png. Then append this Markdown to README.md, using the actual filenames:

~~~markdown
## Screenshots
## Application Screenshots

### Screenshot 1
![Dashboard](images/ph1.png)

### Screenshot 2
![Research Workflow](images/ph2.png)

### Screenshot 3
![Research Report](images/ph3.png)

### Screenshot 4
![Agent Feedback](images/ph4.png)
### Screenshot 5
![Conclusion Feedback](images/ph4.png)

### Dashboard
![Dashboard](images/dashboard.png)

### Research report
![Research report](images/report.png)
~~~

Save and push the changes:

~~~powershell
git add README.md images/
git commit -m "Add application screenshots"
git push
~~~

## Limitations and source credit

The live report is AI-generated and must be checked against retrieved sources. Source IDs do not guarantee every claim is accurate or that sources are independent. Web search can be incomplete or outdated; extraction can fail due to provider availability or site restrictions. There is no user authentication, multi-user isolation, durable job queue, or production quota enforcement. The app is intended for local educational use, not publicly exposing without further controls.

**Author** 

Rohit kumar
B.Tech,Electrical Engineering
Delhi Technological University

Provider and framework documentation:
- LangChain agents: https://docs.langchain.com/oss/python/langchain/agents
- ChatGroq: https://docs.langchain.com/oss/python/integrations/chat/groq
- Groq model: https://console.groq.com/docs/model/openai%2Fgpt-oss-120b
- Tavily Extract: https://docs.tavily.com/documentation/api-reference/endpoint/extract
