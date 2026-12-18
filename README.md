# EXPENSE TRACKER — Agentic AI Powered Intelligent Expense Management & Financial Planning System

> **Track Smarter. Spend Better. Live Financially Free.**

**EXPENSE TRACKER** is an Agentic AI fintech platform built with **Flask, SQLite, HTML5, CSS3, JavaScript, Chart.js, Lucide Icons, GSAP, and OCR**.

## Central Agentic AI Architecture (`nexora/agents/`)
- `agent_orchestrator.py`: Coordinates specialized agents through a 7-stage visual timeline (`Request received` -> `Analysing finances` -> `Planning` -> `Agent execution` -> `Verification` -> `User approval` -> `Completed`) with step-count caps and full auditability.
- `expense_agent.py` (**Agent A**): Categorization suggestions, duplicate detection, and anomaly detection.
- `budget_agent.py` (**Agent B**): Monthly & category budget guardian, weekly summaries, and cap adjustment proposals.
- `goal_agent.py` (**Agent C**): Savings goal math, category reduction plans, and goal drafting.
- `subscription_agent.py` (**Agent D**): Recurring charges, repeated micro-spends, and rising recurring expenses with transaction evidence.
- `simulation_agent.py` (**Agent E**): Future Wallet & Financial Time Machine projections.
- `receipt_agent.py` (**Agent F**): Receipt image OCR extraction (`pytesseract` / Windows `Windows.Media.Ocr` / Gemini Vision) with mandatory user verification before saving.
- `agent_tools.py`, `agent_memory.py`, `agent_audit.py`: Least-privilege user-isolated tool execution, persistent memory, and full approval/audit logs.
- **Smart UPI Expense Sync** (`upi_sync_service.py` & `upi_sync_api.py`): Statement import for Google Pay, PhonePe, Paytm, Other UPI, and Bank Statements (`CSV`, `XLSX`, `PDF`), duplicate detection, account-number masking, AI/rule-based categorization with explanations, and preview/confirmation before saving.

## Quick Start
```bash
pip install -r requirements.txt
python app.py
```
Open `http://127.0.0.1:5000` in your browser.
