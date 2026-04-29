"""
One-time Google Sheets OAuth2 setup.

Run this ONCE in your terminal — it opens a browser tab,
you approve access, and it saves credentials/google_token.json.
Future automated runs use the saved token without any browser interaction.

BEFORE running this, you need to:
  1. Go to console.cloud.google.com
  2. Create a project (or select an existing one)
  3. Enable "Google Sheets API" and "Google Drive API"
  4. Go to APIs & Services → Credentials → Create Credentials → OAuth client ID
  5. Application type: Desktop app
  6. Download the JSON file → save as credentials/google_oauth_credentials.json
  7. Run: python setup_google_sheets.py

Your sheet has already been created:
  https://docs.google.com/spreadsheets/d/1RWbuFDHfyiiXo3nyWdnrxQpg3i-cV2TpTdGzO94Tqjw
"""
import sys
from pathlib import Path

CREDS_FILE = Path("credentials/google_oauth_credentials.json")
TOKEN_FILE = Path("credentials/google_token.json")
SHEET_ID   = "1RWbuFDHfyiiXo3nyWdnrxQpg3i-cV2TpTdGzO94Tqjw"

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.file",
]


def main():
    if not CREDS_FILE.exists():
        print(f"\n❌ Credentials file not found: {CREDS_FILE}")
        print("\nSteps to get it:")
        print("  1. Go to https://console.cloud.google.com")
        print("  2. Create/select a project")
        print("  3. Enable 'Google Sheets API' and 'Google Drive API'")
        print("  4. APIs & Services → Credentials → Create Credentials → OAuth client ID")
        print("  5. Application type: Desktop app → Download JSON")
        print(f"  6. Save the file as: {CREDS_FILE}")
        print("  7. Re-run: python setup_google_sheets.py")
        sys.exit(1)

    try:
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from google.auth.transport.requests import Request
        import gspread
    except ImportError:
        print("Installing required packages...")
        import subprocess
        subprocess.run([sys.executable, "-m", "pip", "install", "-q",
                       "gspread", "google-auth", "google-auth-oauthlib", "google-auth-httplib2"])
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from google.auth.transport.requests import Request
        import gspread

    # Load or refresh token
    creds = None
    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
            print("Token refreshed.")
        else:
            flow = InstalledAppFlow.from_client_secrets_file(str(CREDS_FILE), SCOPES)
            creds = flow.run_local_server(port=0)
            print("Browser auth complete.")

        TOKEN_FILE.parent.mkdir(exist_ok=True)
        TOKEN_FILE.write_text(creds.to_json())
        print(f"✓ Token saved to {TOKEN_FILE}")

    # Test connection
    gc = gspread.authorize(creds)
    sh = gc.open_by_key(SHEET_ID)
    print(f"\n✓ Connected to Google Sheet: '{sh.title}'")
    print(f"  URL: https://docs.google.com/spreadsheets/d/{SHEET_ID}")

    # Run initial sync
    print("\nRunning initial sync...")
    from tracker.database import init_db
    from tracker.sheets_export import sync_to_sheets
    init_db()
    sync_to_sheets()
    print("\n✅ Setup complete. Google Sheets will auto-sync after every daily run.")


if __name__ == "__main__":
    main()
