#!/bin/bash
# Open the Sports Betting Bot dashboard
# Double-click this file or run: bash start_dashboard.sh
cd "$(dirname "$0")"
source .venv/bin/activate
streamlit run dashboard/app.py
