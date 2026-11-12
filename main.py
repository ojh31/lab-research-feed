import os
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import Dict, List

import feedparser
import requests
from bs4 import BeautifulSoup
from dateutil import parser
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")


def get_last_business_day():
    today = datetime.now().date()
    offset = max(1, (today.weekday() + 6) % 7 - 3)
    last_business_day = today - timedelta(days=offset)
    return datetime.combine(last_business_day, time.min)


def scrape_anthropic_research() -> List[Dict[str, str]]:
    """Scrape from Anthropic's research page."""
    url = "https://www.anthropic.com/research"
    response = requests.get(url)
    response.raise_for_status()

    soup = BeautifulSoup(response.content, "html.parser")
    papers = []

    # Find all links that point to research publications (not team pages)
    for link in soup.find_all("a", href=True):
        href = link.get("href", "")

        # Filter for research publications, excluding team pages
        if "/research/" in href and "/research/team/" not in href:
            # Try to find time element for date
            date_elem = link.find("time")
            date_str = date_elem.get_text(strip=True) if date_elem else ""

            # Try to find title - look for span with 'title' in class name
            title_elem = link.find("span", class_=lambda x: x and "title" in x.lower())

            # Fallback to heading tags
            if not title_elem:
                title_elem = link.find(["h2", "h3", "h4", "h5", "h6"])

            # Extract title text
            if title_elem:
                title = title_elem.get_text(strip=True)
            else:
                # Skip if we can't find a proper title element
                continue

            # Skip if we don't have essential info
            if not title or not href:
                continue

            # Make URL absolute if needed
            if href.startswith("/"):
                href = f"https://www.anthropic.com{href}"

            papers.append(
                {"title": title, "url": href, "date": date_str, "source": "Anthropic"}
            )

    # Remove duplicates by URL
    seen_urls = set()
    unique_papers = []
    for paper in papers:
        if paper["url"] not in seen_urls:
            seen_urls.add(paper["url"])
            unique_papers.append(paper)

    return unique_papers


def scrape_openai_research() -> List[Dict[str, str]]:
    """Scrape from OpenAI's news RSS feed and filter for research content."""
    # OpenAI's general news feed (includes research posts)
    rss_url = "https://openai.com/news/rss.xml"

    papers = []

    try:
        # Parse the RSS feed
        feed = feedparser.parse(rss_url)

        # Check if feed was successfully parsed
        if feed.bozo:
            print(f"Warning: RSS feed parsing issue: {feed.bozo_exception}")

        # Process each entry in the feed
        for entry in feed.entries:
            # Extract title
            title = entry.get("title", "").strip()

            # Extract URL
            url = entry.get("link", "")

            # Extract date (try multiple fields)
            date_str = ""
            if hasattr(entry, "published"):
                date_str = entry.published
            elif hasattr(entry, "updated"):
                date_str = entry.updated

            if not title or not url:
                continue

            # Include all posts from OpenAI RSS feed
            papers.append(
                {"title": title, "url": url, "date": date_str, "source": "OpenAI"}
            )

        return papers

    except Exception as e:
        print(f"Error fetching OpenAI RSS feed: {e}")
        return []


def scrape_goodfire_research() -> List[Dict[str, str]]:
    """Scrape from Goodfire's research page."""
    url = "https://www.goodfire.com/research"
    response = requests.get(url)
    response.raise_for_status()

    soup = BeautifulSoup(response.content, "html.parser")
    papers = []

    for item in soup.select("a.index-item[href]"):
        href = item["href"]
        if not href.startswith("/research/"):
            continue

        title_elem = item.find("h2")
        if not title_elem:
            continue
        title = title_elem.get_text(strip=True)

        # The meta line is "authors · date"; take the span that parses as a date
        date_str = ""
        meta = item.find("div", class_="index-meta")
        for span in meta.find_all("span") if meta else []:
            text = span.get_text(strip=True)
            try:
                parser.parse(text)
                date_str = text
                break
            except (ValueError, TypeError, OverflowError):
                continue

        papers.append(
            {
                "title": title,
                "url": f"https://www.goodfire.com{href}",
                "date": date_str,
                "source": "Goodfire",
            }
        )

    # Remove duplicates by URL
    seen_urls = set()
    unique_papers = []
    for paper in papers:
        if paper["url"] not in seen_urls:
            seen_urls.add(paper["url"])
            unique_papers.append(paper)

    return unique_papers


def scrape_metr_research() -> List[Dict[str, str]]:
    """Scrape from METR's RSS feed (blog posts, notes, and evaluation reports)."""
    rss_url = "https://metr.org/feed.xml"

    papers = []

    try:
        feed = feedparser.parse(rss_url)

        if feed.bozo:
            print(f"Warning: RSS feed parsing issue: {feed.bozo_exception}")

        for entry in feed.entries:
            title = entry.get("title", "").strip()
            url = entry.get("link", "")
            date_str = entry.get("published") or entry.get("updated") or ""

            if not title or not url:
                continue

            papers.append(
                {"title": title, "url": url, "date": date_str, "source": "METR"}
            )

        return papers

    except Exception as e:
        print(f"Error fetching METR RSS feed: {e}")
        return []


def scrape_openai_alignment_research() -> List[Dict[str, str]]:
    """Scrape from OpenAI's Alignment Research Blog RSS feed."""
    rss_url = "https://alignment.openai.com/rss.xml"

    papers = []

    try:
        feed = feedparser.parse(rss_url)

        if feed.bozo:
            print(f"Warning: RSS feed parsing issue: {feed.bozo_exception}")

        for entry in feed.entries:
            title = entry.get("title", "").strip()
            url = entry.get("link", "")
            date_str = entry.get("published") or entry.get("updated") or ""

            if not title or not url:
                continue

            papers.append(
                {
                    "title": title,
                    "url": url,
                    "date": date_str,
                    "source": "OpenAI Alignment",
                }
            )

        return papers

    except Exception as e:
        print(f"Error fetching OpenAI Alignment RSS feed: {e}")
        return []


def filter_new_papers(
    papers: List[Dict[str, str]], since_date: datetime
) -> List[Dict[str, str]]:
    """Filter papers published since the given date."""
    new_papers = []

    for paper in papers:
        if not paper["date"]:
            # If no date available, skip it
            continue

        try:
            # Parse the date string
            paper_date = parser.parse(paper["date"])

            # since_date is naive UTC (the CronJob runs in UTC), so convert
            # rather than strip the offset
            if paper_date.tzinfo is not None:
                paper_date = paper_date.astimezone(timezone.utc).replace(tzinfo=None)

            # >= so date-only posts (parsed as midnight) published after the
            # morning run still go out the next business day
            if paper_date >= since_date:
                new_papers.append(paper)
        except (ValueError, TypeError):
            # If date parsing fails, skip it
            continue

    return new_papers


def create_email_html(papers: List[Dict[str, str]]) -> str:
    """Create HTML email content for new papers from multiple sources."""
    if not papers:
        return "<p>No new papers found.</p>"

    # Group papers by source
    papers_by_source = {}
    for paper in papers:
        source = paper.get("source", "Unknown")
        if source not in papers_by_source:
            papers_by_source[source] = []
        papers_by_source[source].append(paper)

    html = "<h2>AI Lab Research Papers</h2>"
    html += f"<p>Found {len(papers)} new paper(s) since the last business day:</p>"

    # Create sections for each source
    for source in sorted(papers_by_source.keys()):
        source_papers = papers_by_source[source]
        html += f"<h3>{source}</h3>"
        html += "<ul>"

        for paper in source_papers:
            html += f'<li><a href="{paper["url"]}">{paper["title"]}</a>'
            if paper.get("date"):
                html += f" <em>({paper['date']})</em>"
            html += "</li>"

        html += "</ul>"

    return html


def send_simple_message(subject: str, html: str):
    api_key = os.environ.get("MAILGUN_API_KEY")
    if not api_key:
        raise RuntimeError("MAILGUN_API_KEY is not set (in the environment or .env)")
    response = requests.post(
        "https://api.mailgun.net/v3/sandbox9e8f7a4f3d3d469c9c07ce895892fa11.mailgun.org/messages",  # noqa: E501
        auth=("api", api_key),
        data={
            "from": "AI Research Feed<mailgun@sandbox9e8f7a4f3d3d469c9c07ce895892fa11.mailgun.org>",  # noqa: E501
            "to": "oskar@far.ai",
            "subject": subject,
            "html": html,
        },
    )
    print(response.status_code)
    print(response.text)
    response.raise_for_status()


def main():
    """Main execution function."""
    all_papers = []

    # Scrape Anthropic
    print("Scraping Anthropic research page...")
    try:
        anthropic_papers = scrape_anthropic_research()
        print(f"Found {len(anthropic_papers)} Anthropic papers")
        all_papers.extend(anthropic_papers)
    except Exception as e:
        print(f"Error scraping Anthropic: {e}")

    # Scrape OpenAI from RSS feed
    print("\nScraping OpenAI research RSS feed...")
    try:
        openai_papers = scrape_openai_research()
        print(f"Found {len(openai_papers)} OpenAI papers")
        all_papers.extend(openai_papers)
    except Exception as e:
        print(f"Skipping OpenAI scraping due to error: {type(e).__name__}")

    # Scrape Goodfire
    print("\nScraping Goodfire research page...")
    try:
        goodfire_papers = scrape_goodfire_research()
        print(f"Found {len(goodfire_papers)} Goodfire papers")
        all_papers.extend(goodfire_papers)
    except Exception as e:
        print(f"Error scraping Goodfire: {e}")

    # Scrape METR from RSS feed
    print("\nScraping METR RSS feed...")
    try:
        metr_papers = scrape_metr_research()
        print(f"Found {len(metr_papers)} METR papers")
        all_papers.extend(metr_papers)
    except Exception as e:
        print(f"Error scraping METR: {e}")

    # Scrape OpenAI Alignment blog from RSS feed
    print("\nScraping OpenAI Alignment RSS feed...")
    try:
        alignment_papers = scrape_openai_alignment_research()
        print(f"Found {len(alignment_papers)} OpenAI Alignment papers")
        all_papers.extend(alignment_papers)
    except Exception as e:
        print(f"Error scraping OpenAI Alignment: {e}")

    print(f"\nTotal papers found: {len(all_papers)}")

    last_business_day = get_last_business_day()
    print(f"Checking for papers published after: {last_business_day.date()}")

    new_papers = filter_new_papers(all_papers, last_business_day)
    print(f"Found {len(new_papers)} new papers")

    if new_papers:
        email_html = create_email_html(new_papers)
        subject = f"AI Lab Research Papers - {datetime.now().strftime('%Y-%m-%d')}"
        print("Sending email notification...")
        send_simple_message(subject, email_html)
        print("Email sent successfully!")
    else:
        print("No new papers to report.")


if __name__ == "__main__":
    main()
