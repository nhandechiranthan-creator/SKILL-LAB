# EXPENSE TRACKER — Agentic AI Powered Intelligent Expense Management & Financial Planning System

> **Track Smarter. Spend Better. Live Financially Free.**

**EXPENSE TRACKER (NEXORA)** is an Agentic AI-powered personal finance and expense management web application built with **Flask, SQLite, HTML5, CSS3, JavaScript, Chart.js, Lucide Icons, GSAP, and OCR**.

---

## Problem Statement

Managing personal finances across multiple payment channels (UPI, bank transfers, cards, cash) is fragmented and time-consuming. Traditional expense trackers require manual data entry, lack intelligent anomaly or subscription detection, and provide static charts rather than actionable, personalized financial guidance.

## Project Objectives

- Automate expense categorization, duplicate detection, and anomaly alerts using specialized AI agents.
- Provide real-time budget monitoring, savings goal planning, and future financial projections.
- Support seamless **Smart UPI Expense Sync** from Google Pay, PhonePe, Paytm, and bank statements (`CSV`, `XLSX`, `PDF`) with account-number masking.
- Extract transaction details from receipt images using OCR with mandatory user verification.
- Ensure every AI action is auditable, user-isolated, and gated by explicit user approval.

---

## Features & Functionalities

- **Multi-Agent AI Orchestrator**: 7-stage visual execution pipeline (`Request received` -> `Analysing finances` -> `Planning` -> `Agent execution` -> `Verification` -> `User approval` -> `Completed`).
- **Expense & Income Tracking**: Full CRUD operations, category filtering, search, and CSV/report exports.
- **Smart UPI Expense Sync**: Import statements from Google Pay, PhonePe, Paytm, Other UPI, and Bank Statements (`CSV`, `XLSX`, `PDF`) with duplicate detection and preview/confirmation.
- **Receipt OCR Scanner**: Extract merchant, amount, date, and category from receipt images (`pytesseract` / Windows `Windows.Media.Ocr` / Gemini Vision).
- **Budgets & Savings Goals**: Monthly/category budget tracking, weekly summaries, and automated goal reduction plans.
- **Subscription & Recurring Spend Detector**: Identifies recurring charges, repeated micro-spends, and rising subscription costs.
- **Future Wallet & Financial Time Machine**: Interactive projections of future net worth and savings trajectories.
- **Multi-Currency & Demo Portfolio**: Currency conversion support and one-click demo data seeding.
- **Authentication & Security**: Session-based authentication, password hashing, CSRF/input sanitization, and optional per-session LLM API keys (Gemini / OpenAI).

---

## Agentic AI Architecture (`nexora/agents/`)

The system uses a central orchestrator (`agent_orchestrator.py`) that coordinates specialized agents with least-privilege, user-isolated tool execution (`agent_tools.py`), persistent memory (`agent_memory.py`), and full approval/audit logs (`agent_audit.py`).

### AI Agents & Responsibilities

| Agent | Module | Responsibilities |
| :--- | :--- | :--- |
| **Orchestrator** | `agent_orchestrator.py` | Coordinates the 7-stage pipeline, enforces step-count caps, synthesizes summaries, and manages user approval. |
| **Agent A (Expense)** | `expense_agent.py` | Categorization suggestions, duplicate detection, and spending anomaly detection. |
| **Agent B (Budget)** | `budget_agent.py` | Monthly & category budget guardian, weekly summaries, and cap adjustment proposals. |
| **Agent C (Goal)** | `goal_agent.py` | Savings goal math, category reduction plans, and goal drafting. |
| **Agent D (Subscription)** | `subscription_agent.py` | Detects recurring charges, repeated micro-spends, and rising recurring expenses with transaction evidence. |
| **Agent E (Simulation)** | `simulation_agent.py` | Future Wallet & Financial Time Machine projections. |
| **Agent F (Receipt)** | `receipt_agent.py` | Receipt image OCR extraction (`pytesseract` / Windows OCR / Gemini Vision) with mandatory user verification before saving. |

---

## Technology Stack

- **Backend**: Python 3.11+, Flask 3.1.3, Werkzeug 3.1.9
- **Database**: SQLite (`data/nexora.db`, auto-initialized on startup)
- **AI & OCR**: Gemini API / OpenAI API (optional, falls back to built-in rule-based engine), `pypdf`, `pdfplumber`, Windows OCR / `pytesseract`
- **Frontend**: HTML5, CSS3, Vanilla JavaScript (ES Modules), Chart.js, Lucide Icons, GSAP
- **Testing**: `pytest`

---

## Complete Folder Structure

```text
SKILL LAB/
├── app.py                      # Application entry point
├── config.py                   # Configuration & environment settings
├── requirements.txt            # Python dependencies
├── .env.example                # Example environment variables
├── .gitignore                  # Git ignore rules
├── README.md                   # Project documentation
├── nexora/
│   ├── __init__.py             # Flask app factory & blueprint registration
│   ├── db.py                   # SQLite schema & database helpers
│   ├── security.py             # Auth, password hashing & sanitization
│   ├── agents/                 # Agentic AI modules
│   │   ├── agent_orchestrator.py
│   │   ├── agent_tools.py
│   │   ├── agent_memory.py
│   │   ├── agent_audit.py
│   │   ├── expense_agent.py
│   │   ├── budget_agent.py
│   │   ├── goal_agent.py
│   │   ├── subscription_agent.py
│   │   ├── simulation_agent.py
│   │   └── receipt_agent.py
│   ├── routes/                 # Flask API & page blueprints
│   │   ├── pages.py
│   │   ├── auth_api.py
│   │   ├── transactions_api.py
│   │   ├── intelligence_api.py
│   │   ├── planning_api.py
│   │   ├── settings_api.py
│   │   ├── agents_api.py
│   │   └── upi_sync_api.py
│   └── services/               # Business logic & data processing
│       ├── ai_service.py
│       ├── analytics_service.py
│       ├── currency_service.py
│       ├── demo_service.py
│       ├── intelligence_service.py
│       ├── report_service.py
│       └── upi_sync_service.py
├── static/
│   ├── css/                    # Stylesheets (landing.css, nexora.css)
│   └── js/                     # Frontend modules & charts
├── templates/                  # Jinja2 HTML templates (landing.html, auth.html, app.html)
└── tests/
    └── test_nexora.py          # Automated test suite
```

---

## Installation & Running Locally

### Prerequisites
- Python 3.11 or higher
- `pip`

### Steps

1. **Clone the repository**
   ```bash
   git clone https://github.com/nhandechiranthan-creator/SKILL-LAB.git
   cd SKILL-LAB
   ```

2. **Create and activate a virtual environment (recommended)**
   ```bash
   python -m venv .venv
   # Windows:
   .venv\Scripts\activate
   # macOS/Linux:
   source .venv/bin/activate
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure environment variables (optional)**
   Copy `.env.example` to `.env` and set `NEXORA_SECRET_KEY` (and optionally `GEMINI_API_KEY` or `OPENAI_API_KEY`). If omitted, the app runs with built-in defaults and its rule-based AI engine.

5. **Run the application**
   ```bash
   python app.py
   ```
   Open `http://127.0.0.1:5000` in your browser.

6. **Run tests**
   ```bash
   pytest
   ```

---

## Usage Instructions

1. Register a new account or sign in on the landing/auth page.
2. Add expenses manually, upload a receipt image for OCR extraction, or import a UPI/bank statement via **Smart UPI Sync**.
3. Open the **AI Agents** tab to run financial analyses, review proposals, and approve/reject agent actions.
4. Track budgets, savings goals, and future projections in the **Planning** and **Intelligence** views.

---

## Future Enhancements

- Cloud deployment with PostgreSQL and Gunicorn/Docker.
- Automated bank/UPI webhook integrations.
- Mobile-first PWA support with offline receipt capture.
