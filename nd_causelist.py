"""
nd_causelist.py
Simple console tool to check cause-list on New Delhi Courts daily board page,
download PDF (if present) and save results.

Usage examples:
  python nd_causelist.py --cnr CNR123456 --today
  python nd_causelist.py --type CIVIL --number 123 --year 2024 --tomorrow
  python nd_causelist.py --causelist --date 2025-10-19
"""

import requests
from bs4 import BeautifulSoup
import argparse
import datetime
import json
import os
from dateutil import parser as dateparser

# --- CONFIG: URL for New Delhi courts daily board (change if needed) ---
BASE_URL = "https://newdelhi.dcourts.gov.in/cause-list-%e2%81%84-daily-board/"

# Helper functions -------------------------------------------------------
def fetch_page(url):
    """GET the page and return text (raises on bad status)."""
    headers = {"User-Agent": "Mozilla/5.0 (compatible; CauseListFetcher/1.0)"}
    r = requests.get(url, headers=headers, timeout=20)
    r.raise_for_status()
    return r.text

def find_pdf_links(html):
    """Find any PDF links in the page HTML (returns absolute urls if possible)."""
    soup = BeautifulSoup(html, "html.parser")
    links = []
    for a in soup.find_all("a", href=True):
        href = a['href'].strip()
        if href.lower().endswith('.pdf'):
            if href.startswith('http'):
                links.append(href)
            else:
                # join relative url to base
                links.append(requests.compat.urljoin(BASE_URL, href))
    return links

def parse_cause_list_table(html):
    """
    Try to parse any tabular cause list in the page.
    Returns list of dicts with keys: serial, case_no, party, court
    This is heuristic — if site layout differs you may need to adjust selectors.
    """
    soup = BeautifulSoup(html, "html.parser")
    results = []
    # Try common patterns: tables with <th> headers or <table class="...">
    tables = soup.find_all("table")
    for table in tables:
        # check rows
        rows = table.find_all("tr")
        for r in rows[1:]:  # skip header row
            cols = r.find_all(["td","th"])
            if len(cols) >= 3:
                serial = cols[0].get_text(strip=True)
                case_no = cols[1].get_text(strip=True)
                party = cols[2].get_text(strip=True)
                court = cols[3].get_text(strip=True) if len(cols) > 3 else ""
                results.append({
                    "serial": serial,
                    "case_no": case_no,
                    "party": party,
                    "court": court
                })
    return results

def search_case(entries, cnr=None, ctype=None, cnum=None, cyear=None):
    """Search parsed entries for a case by CNR or by type/number/year."""
    target = None
    if cnr:
        target = cnr.strip().lower()
    elif ctype and cnum and cyear:
        target = f"{ctype.strip().lower()}/{str(cnum).strip().lower()}/{str(cyear).strip().lower()}"
    else:
        return None
    for ent in entries:
        if target in ent.get("case_no","").lower():
            return ent
    return None

def save_json(obj, filename="results.json"):
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    print(f"Saved results → {filename}")

def download_file(url, dest):
    headers = {"User-Agent": "Mozilla/5.0"}
    r = requests.get(url, headers=headers, stream=True, timeout=30)
    r.raise_for_status()
    with open(dest, "wb") as f:
        for chunk in r.iter_content(1024*8):
            if chunk:
                f.write(chunk)
    print(f"Downloaded PDF → {dest}")

# CLI and main -----------------------------------------------------------
def main():
    p = argparse.ArgumentParser(description="Check New Delhi cause list (daily board)")
    p.add_argument("--cnr", help="CNR number to search")
    p.add_argument("--type", help="Case type (when not using CNR)")
    p.add_argument("--number", help="Case number (when not using CNR)")
    p.add_argument("--year", help="Case year (when not using CNR)")
    p.add_argument("--today", action="store_true", help="Check today's cause list")
    p.add_argument("--tomorrow", action="store_true", help="Check tomorrow's cause list")
    p.add_argument("--date", help="Check a specific date (YYYY-MM-DD)")
    p.add_argument("--causelist", action="store_true", help="Download cause list PDF(s) found on page")
    args = p.parse_args()

    # determine dates to check
    dates = []
    if args.today:
        dates.append(datetime.date.today())
    if args.tomorrow:
        dates.append(datetime.date.today() + datetime.timedelta(days=1))
    if args.date:
        try:
            dates.append(dateparser.parse(args.date).date())
        except Exception as e:
            print("Invalid date format. Use YYYY-MM-DD.")
            return
    if not dates:
        # default to today if none specified
        dates.append(datetime.date.today())

    aggregated_results = {"checked_dates": [], "found": {}}

    for dt in dates:
        # NOTE: the specific site may require date in a query param or form.
        # We will attempt to GET the page and assume it shows the cause list for the requested date.
        # If the site needs POST or specific parameters, you will need to inspect (DevTools) and adapt.
        print("\n== Checking date:", dt.isoformat(), "==")
        url = BASE_URL
        # If the site uses date query param, you could try:
        # url = f"{BASE_URL}?date={dt.strftime('%Y-%m-%d')}"
        try:
            html = fetch_page(url)
        except Exception as e:
            print("Failed to fetch page:", e)
            continue

        entries = parse_cause_list_table(html)
        print(f"Parsed {len(entries)} case rows (heuristic).")
        aggregated_results["checked_dates"].append({"date": dt.isoformat(), "rows": len(entries)})

        found = search_case(entries, cnr=args.cnr, ctype=args.type, cnum=args.number, cyear=args.year)
        if found:
            print("  Case FOUND:")
            print("  Serial:", found.get("serial"))
            print("  Case No:", found.get("case_no"))
            print("  Court:", found.get("court"))
            aggregated_results["found"][dt.isoformat()] = found
        else:
            print(" Case NOT found for this date.")

        # download any PDF(s) if requested
        if args.causelist:
            pdfs = find_pdf_links(html)
            if not pdfs:
                print("No PDF links found on page.")
            else:
                os.makedirs("pdfs", exist_ok=True)
                for i, pdf in enumerate(pdfs, start=1):
                    outfn = os.path.join("pdfs", f"cause_{dt.isoformat()}_{i}.pdf")
                    try:
                        download_file(pdf, outfn)
                    except Exception as e:
                        print("Failed to download", pdf, ":", e)

    # Save aggregated results
    save_json(aggregated_results, "results.json")
    print("Done.")

if __name__ == "__main__":
    main()
