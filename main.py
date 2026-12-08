import json
import os
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import Dict, List
from xml.etree import ElementTree

import feedparser
import requests
from bs4 import BeautifulSoup
from dateutil import parser
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

# Without a timeout a stalled connection blocks the run indefinitely
REQUEST_TIMEOUT = 30


def fetch(url: str) -> requests.Response:
    response = requests.get(url, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    return response


def parse_naive_utc(date_str: str) -> datetime:
    """Parse a date string to naive UTC, matching get_last_business_day."""
    date = parser.parse(date_str)
    if date.tzinfo is not None:
        date = date.astimezone(timezone.utc).replace(tzinfo=None)
    return date


def get_last_business_day():
    today = datetime.now().date()
    offset = max(1, (today.weekday() + 6) % 7 - 3)
    last_business_day = today - timedelta(days=offset)
    return datetime.combine(last_business_day, time.min)


def scrape_anthropic_research(since_date: datetime) -> List[Dict[str, str]]:
    """Scrape Anthropic research posts modified since the given date.

    The /research listing leaves some posts out, so the sitemap is the index.
    It only carries last-modified times, so the publication date and title
    come from each recently modified post's own page metadata.
    """
    prefix = "https://www.anthropic.com/research/"
    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    sitemap_xml = fetch("https://www.anthropic.com/sitemap.xml").content
    sitemap = ElementTree.fromstring(sitemap_xml)

    papers = []
    for entry in sitemap.findall("sm:url", ns):
        url = (entry.findtext("sm:loc", "", ns) or "").strip()
        lastmod = (entry.findtext("sm:lastmod", "", ns) or "").strip()
        if not url.startswith(prefix) or url.startswith(f"{prefix}team/"):
            continue
        try:
            if parse_naive_utc(lastmod) < since_date:
                continue
        except (ValueError, TypeError, OverflowError):
            continue

        try:
            page = BeautifulSoup(fetch(url).content, "html.parser")
        except requests.RequestException as e:
            print(f"Error fetching {url}: {e}")
            continue

        published = page.find("meta", property="article:published_time")
        title = page.find("meta", property="og:title")
        if not published or not title:
            continue

        papers.append(
            {
                "title": title.get("content", "").strip(),
                "url": url,
                "date": published.get("content", ""),
                "source": "Anthropic",
            }
        )

    return papers


def scrape_openai_research() -> List[Dict[str, str]]:
    """Scrape from OpenAI's news RSS feed and filter for research content."""
    # OpenAI's general news feed (includes research posts)
    rss_url = "https://openai.com/news/rss.xml"

    papers = []

    try:
        # Parse the RSS feed
        feed = feedparser.parse(fetch(rss_url).content)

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
    base = "https://www.goodfire.com"
    soup = BeautifulSoup(fetch(f"{base}/research").content, "html.parser")

    # The list is rendered client-side from a JSON blob embedded in the page
    data = soup.find("script", id="gf-posts")
    if not data or not data.string:
        raise RuntimeError("Goodfire research page has no gf-posts data")

    papers = []
    seen_urls = set()
    for post in json.loads(data.string):
        title = (post.get("title") or "").strip()
        href = post.get("href") or ""
        if post.get("kind") != "research" or not title or not href:
            continue

        url = f"{base}{href}" if href.startswith("/") else href
        if url in seen_urls:
            continue
        seen_urls.add(url)

        papers.append(
            {
                "title": title,
                "url": url,
                "date": post.get("date") or "",
                "source": "Goodfire",
            }
        )

    return papers


def scrape_metr_research() -> List[Dict[str, str]]:
    """Scrape from METR's RSS feed (blog posts, notes, and evaluation reports)."""
    rss_url = "https://metr.org/feed.xml"

    papers = []

    try:
        feed = feedparser.parse(fetch(rss_url).content)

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
        feed = feedparser.parse(fetch(rss_url).content)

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


def scrape_transformer_circuits_research() -> List[Dict[str, str]]:
    """Scrape from the Transformer Circuits Thread Atom feed."""
    rss_url = "https://transformer-circuits.pub/feed.xml"

    papers = []

    try:
        feed = feedparser.parse(fetch(rss_url).content)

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
                    "source": "Transformer Circuits",
                }
            )

        return papers

    except Exception as e:
        print(f"Error fetching Transformer Circuits feed: {e}")
        return []


def scrape_gdm_alignment_research() -> List[Dict[str, str]]:
    """Scrape from the Google DeepMind AGI Safety & Alignment Substack RSS feed."""
    rss_url = "https://gdmalignment.substack.com/feed"

    papers = []

    try:
        feed = feedparser.parse(fetch(rss_url).content)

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
                    "source": "GDM Alignment",
                }
            )

        return papers

    except Exception as e:
        print(f"Error fetching GDM Alignment RSS feed: {e}")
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
            # since_date is naive UTC (the CronJob runs in UTC), so convert
            # rather than strip the offset
            paper_date = parse_naive_utc(paper["date"])

            # >= so date-only posts (parsed as midnight) published after the
            # morning run still go out the next business day
            if paper_date >= since_date:
                new_papers.append(paper)
        except (ValueError, TypeError, OverflowError):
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
        timeout=REQUEST_TIMEOUT,
    )
    print(response.status_code)
    print(response.text)
    response.raise_for_status()


def main():
    """Main execution function."""
    all_papers = []

    last_business_day = get_last_business_day()

    # Scrape Anthropic
    print("Scraping Anthropic research page...")
    try:
        anthropic_papers = scrape_anthropic_research(last_business_day)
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

    # Scrape Transformer Circuits Thread from Atom feed
    print("\nScraping Transformer Circuits feed...")
    try:
        circuits_papers = scrape_transformer_circuits_research()
        print(f"Found {len(circuits_papers)} Transformer Circuits papers")
        all_papers.extend(circuits_papers)
    except Exception as e:
        print(f"Error scraping Transformer Circuits: {e}")

    # Scrape Google DeepMind AGI Safety & Alignment Substack from RSS feed
    print("\nScraping GDM Alignment RSS feed...")
    try:
        gdm_papers = scrape_gdm_alignment_research()
        print(f"Found {len(gdm_papers)} GDM Alignment papers")
        all_papers.extend(gdm_papers)
    except Exception as e:
        print(f"Error scraping GDM Alignment: {e}")

    print(f"\nTotal papers found: {len(all_papers)}")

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
