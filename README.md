# The Docket — Law Internship Board

A self-updating website that scrapes major Indian law-internship sources
(Lawctopus, LiveLaw, Legally India, Internshala) every 30 minutes and shows
the results in a searchable, filterable, sortable, shareable board.

**Cost: ₹0.** It runs entirely on GitHub's free tier — GitHub Actions does
the scraping on a schedule, and GitHub Pages hosts the website.

---

## How it works

```
scraper.py  ──(runs every 30 min via GitHub Actions)──>  data/data.json
                                                                │
index.html  ──(fetches data/data.json in the browser)──────────┘
```

There's no server to pay for or maintain. GitHub's servers run the scraper
on a timer and commit the fresh JSON back into this same repo; GitHub Pages
serves `index.html`, which just reads that JSON file.

---

## Setup (about 10 minutes, one time)

1. **Create a GitHub account** if you don't have one: https://github.com/join

2. **Create a new repository**
   - Go to https://github.com/new
   - Name it e.g. `law-internship-board`
   - Set it to **Public** (required for free GitHub Pages)
   - Don't initialize with a README (we already have one)

3. **Upload these files** to the new repo, keeping the folder structure:
   ```
   law-internship-board/
   ├── .github/workflows/scrape.yml
   ├── data/data.json
   ├── scraper.py
   ├── requirements.txt
   ├── index.html
   └── README.md
   ```
   Easiest way: on the repo page, click "Add file → Upload files", drag the
   whole folder in, and commit.

4. **Turn on GitHub Pages**
   - Go to the repo's **Settings → Pages**
   - Under "Build and deployment", set Source to **Deploy from a branch**
   - Branch: `main`, folder: `/ (root)` → Save
   - After a minute, GitHub shows your live URL, something like:
     `https://<your-username>.github.io/law-internship-board/`

5. **Allow the scraper to commit its results**
   - Go to **Settings → Actions → General**
   - Under "Workflow permissions", select **Read and write permissions**
   - Save

6. **Run it once manually to check it works**
   - Go to the **Actions** tab → "Scrape law internships" workflow →
     **Run workflow** (button on the right) → Run workflow
   - Wait ~30 seconds, then check the run's log. If a source shows `0`
     listings, see "If a source stops working" below.
   - After that, it will run automatically every 30 minutes forever —
     you don't need to touch it again.

That's it. Share the `github.io` link with your sister — search, filters,
sorting, and the "Copy share link" button all work directly on that page.

---

## Features

- **Search** — matches title, organisation, and location as you type
- **Filter** — by source site, location, and paid/unpaid
- **Sort** — newest first, alphabetical, or by source
- **Share link** — encodes your current search/filters into the URL, so
  copying and sending it to someone shows them the same filtered view
- **Auto-refresh** — the page always reads the latest `data/data.json`,
  so anyone who opens the link sees data no more than 30 minutes old

---

## If a source stops working

Scraping is inherently fragile — if a site redesigns its page, that one
scraper function will start returning 0 results. This is expected
maintenance, not a bug, and it's built to isolate to just that one source:

1. Check the Actions log to see which source returned 0
2. Open `scraper.py` and find the matching `scrape_<sitename>()` function
3. Open the site in your browser, right-click a listing → Inspect, and
   update the CSS selector in that function to match the new HTML
4. Commit the change — the next scheduled run will pick it up

Each source is fully independent, so one breaking never takes down the
other three.

---

## A note on scraping etiquette

This scraper:
- identifies itself with a normal browser user-agent (not spoofing anything
  malicious)
- waits a couple of seconds between requests to the same site
- only reads publicly listed pages, the same as any visitor's browser would
- runs at most once every 30 minutes, not continuously

If any of these sites offer an official API or RSS feed in future, prefer
that over scraping — it's more stable and more polite. Also worth
periodically checking each site's `robots.txt` (e.g.
`https://www.lawctopus.com/robots.txt`) in case a source asks not to be
crawled at certain paths.

---

## Extending it

To add another internship source, copy one of the `scrape_*` functions in
`scraper.py`, point it at the new site, and add it to the `SCRAPERS` list
at the bottom of the file. The output format each function should return is:

```python
{
  "title": "...",
  "organization": "...",
  "location": "...",
  "stipend": "...",
  "deadline": "...",
  "duration": "...",
  "link": "...",
  "source": "Site Name",
  "posted_date": "..."
}
```
