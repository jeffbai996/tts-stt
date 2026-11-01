"""List Gemini TTS voices, optionally filtered by keyword (e.g. 'glasgow')."""
import os
import requests
from dotenv import load_dotenv

load_dotenv()
API_KEY = os.getenv("GEMINI_API_KEY")
VOICES_URL = "https://generativelanguage.googleapis.com/v1beta/voices"


def list_voices(filter_keyword: str = "") -> None:
    token = None
    while True:
        params = {"pageSize": 500, **({"pageToken": token} if token else {})}
        resp = requests.get(VOICES_URL, params=params, headers={"x-goog-api-key": API_KEY}, timeout=20)
        resp.raise_for_status()
        page = resp.json()
        for v in page.get("voices", []):
            searchable = " ".join(str(v.get(k, "")) for k in
                                  ("id", "language_code", "accent", "gender", "persona", "description")).lower()
            if filter_keyword and filter_keyword.lower() not in searchable:
                continue
            print(f"{v['id']:<24} {v.get('language_code', ''):<6} {v.get('gender', ''):<7} "
                  f"{v.get('accent', '')}: {v.get('description', '')}")
        token = page.get("next_page_token")
        if not token:
            break


if __name__ == "__main__":
    import sys
    keyword = sys.argv[1] if len(sys.argv) > 1 else ""
    list_voices(keyword)
