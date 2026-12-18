from datetime import date, timedelta

from nexora.db import get_db


def load_demo_portfolio(user_id: int) -> dict:
    """
    Explicitly opt-in realistic Indian fintech demo dataset for evaluation/hackathon demos.
    Tagged with is_demo=1 on transactions so users can clear it cleanly anytime.
    """
    db = get_db()
    today = date.today()

    def m_date(months_ago: int, day: int) -> str:
        year = today.year
        month = today.month - months_ago
        while month <= 0:
            month += 12
            year -= 1
        d = min(day, 28)
        return f"{year:04d}-{month:02d}-{d:02d}"

    # Clear previous demo transactions first to avoid duplicate inflation
    db.execute("DELETE FROM transactions WHERE user_id = ? AND is_demo = 1", (user_id,))

    sample_txs = [
        # Month -2
        ("income", 82000, "INR", "Salary", "Net Banking", m_date(2, 1), "Monthly Tech Salary"),
        ("expense", 18000, "INR", "Rent", "Net Banking", m_date(2, 3), "Apartment Rent"),
        ("expense", 2400, "INR", "Bills", "UPI", m_date(2, 5), "Electricity & Fiber WiFi"),
        ("expense", 499, "INR", "Subscriptions", "Credit Card", m_date(2, 6), "Netflix Plan"),
        ("expense", 199, "INR", "Subscriptions", "UPI", m_date(2, 7), "Spotify Duo"),
        ("expense", 3200, "INR", "Food", "UPI", m_date(2, 10), "Groceries & Meal Prep"),
        ("expense", 240, "INR", "Food", "UPI", m_date(2, 12), "Third Wave Coffee"),
        ("expense", 240, "INR", "Food", "UPI", m_date(2, 15), "Third Wave Coffee"),
        ("expense", 4100, "INR", "Shopping", "Credit Card", m_date(2, 18), "Myntra Apparel"),
        ("expense", 1650, "INR", "Transportation", "UPI", m_date(2, 22), "Metro & Cab Commute"),
        # Month -1
        ("income", 82000, "INR", "Salary", "Net Banking", m_date(1, 1), "Monthly Tech Salary"),
        ("income", 12500, "INR", "Freelance", "Net Banking", m_date(1, 14), "UI Design Sprint"),
        ("expense", 18000, "INR", "Rent", "Net Banking", m_date(1, 3), "Apartment Rent"),
        ("expense", 2650, "INR", "Bills", "UPI", m_date(1, 5), "Electricity & Fiber WiFi"),
        ("expense", 499, "INR", "Subscriptions", "Credit Card", m_date(1, 6), "Netflix Plan"),
        ("expense", 199, "INR", "Subscriptions", "UPI", m_date(1, 7), "Spotify Duo"),
        ("expense", 12, "USD", "Subscriptions", "Credit Card", m_date(1, 9), "Cloud AI Tools (USD)"),
        ("expense", 3600, "INR", "Food", "UPI", m_date(1, 11), "Groceries & Meal Prep"),
        ("expense", 240, "INR", "Food", "UPI", m_date(1, 14), "Third Wave Coffee"),
        ("expense", 240, "INR", "Food", "UPI", m_date(1, 19), "Third Wave Coffee"),
        ("expense", 5400, "INR", "Shopping", "Credit Card", m_date(1, 20), "Electronics Accessories"),
        ("expense", 3800, "INR", "Travel", "Debit Card", m_date(1, 24), "Weekend Coorg Bus & Stay"),
        ("expense", 1850, "INR", "Healthcare", "UPI", m_date(1, 26), "Pharmacy & Wellness"),
        # Current Month
        ("income", 85000, "INR", "Salary", "Net Banking", m_date(0, 1), "Monthly Tech Salary"),
        ("income", 15000, "INR", "Freelance", "UPI", m_date(0, 8), "Full-Stack Consultation"),
        ("expense", 18000, "INR", "Rent", "Net Banking", m_date(0, 2), "Apartment Rent"),
        ("expense", 2750, "INR", "Bills", "UPI", m_date(0, 4), "Electricity & Fiber WiFi"),
        ("expense", 499, "INR", "Subscriptions", "Credit Card", m_date(0, 6), "Netflix Plan"),
        ("expense", 199, "INR", "Subscriptions", "UPI", m_date(0, 7), "Spotify Duo"),
        ("expense", 12, "USD", "Subscriptions", "Credit Card", m_date(0, 9), "Cloud AI Tools (USD)"),
        ("expense", 240, "INR", "Food", "UPI", (today - timedelta(days=5)).isoformat(), "Third Wave Coffee"),
        ("expense", 240, "INR", "Food", "UPI", (today - timedelta(days=3)).isoformat(), "Third Wave Coffee"),
        ("expense", 390, "INR", "Food", "UPI", (today - timedelta(days=2)).isoformat(), "Swiggy Quick Order"),
        ("expense", 450, "INR", "Food", "UPI", (today - timedelta(days=1)).isoformat(), "Swiggy Quick Order"),
        ("expense", 9200, "INR", "Shopping", "Credit Card", m_date(0, 11), "Noise-Cancelling Headphones"),
        ("expense", 4500, "INR", "Education", "Debit Card", m_date(0, 12), "Skill Lab Cloud Course"),
        ("expense", 2100, "INR", "Entertainment", "UPI", m_date(0, 13), "IMAX & Bowling Night"),
        ("expense", 1750, "INR", "Transportation", "UPI", m_date(0, 14), "Metro & Cab Commute"),
    ]

    for tx_type, amt, curr, cat, method, tx_date, notes in sample_txs:
        db.execute(
            """
            INSERT INTO transactions (user_id, tx_type, amount, currency, category, payment_method, tx_date, notes, is_demo)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)
            """,
            (user_id, tx_type, amt, curr, cat, method, tx_date, notes),
        )

    # Seed budgets for current month if none exist
    curr_month = today.strftime("%Y-%m")
    existing_budgets = db.execute("SELECT COUNT(*) AS c FROM budgets WHERE user_id = ? AND month_key = ?", (user_id, curr_month)).fetchone()["c"]
    if existing_budgets == 0:
        for cat, limit_amt in [("Overall", 50000), ("Food", 8000), ("Shopping", 8000), ("Subscriptions", 2500), ("Travel", 6000)]:
            db.execute(
                """
                INSERT INTO budgets (user_id, category, month_key, limit_amount, currency)
                VALUES (?, ?, ?, ?, 'INR')
                """,
                (user_id, cat, curr_month, limit_amt),
            )

    # Seed goals if none exist
    existing_goals = db.execute("SELECT COUNT(*) AS c FROM goals WHERE user_id = ?", (user_id,)).fetchone()["c"]
    if existing_goals == 0:
        demo_goals = [
            ("MacBook Pro M4", "Laptop", 145000, 58000, 12000, "INR"),
            ("Emergency Safety Runway", "Emergency fund", 150000, 92000, 10000, "INR"),
            ("Semester Tuition Reserve", "College fees", 65000, 41000, 8000, "INR"),
            ("Ladakh Bike Expedition", "Travel", 42000, 18500, 5000, "INR"),
        ]
        for title, gtype, target, curr_amt, monthly_c, gcurr in demo_goals:
            db.execute(
                """
                INSERT INTO goals (user_id, title, goal_type, target_amount, current_amount, monthly_contribution, currency)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (user_id, title, gtype, target, curr_amt, monthly_c, gcurr),
            )

    db.commit()
    return {"inserted_transactions": len(sample_txs), "month_key": curr_month}


def clear_demo_portfolio(user_id: int) -> int:
    db = get_db()
    cur = db.execute("DELETE FROM transactions WHERE user_id = ? AND is_demo = 1", (user_id,))
    db.commit()
    return cur.rowcount
