#!/usr/bin/env python3
import argparse
import os
import re
import sys
import subprocess
from dataclasses import dataclass
from typing import List, Optional
from urllib.parse import urljoin
from urllib.request import Request, urlopen

BASE_URL = "https://www.vpnjantit.com/free-openvpn"
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

@dataclass
class ServerEntry:
    country: str
    name: str
    username: str
    password: str
    ovpn_url: str
    details_url: str


def http_get(url: str) -> str:
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=30) as resp:
        charset = resp.headers.get_content_charset() or "utf-8"
        return resp.read().decode(charset, errors="replace")


def http_download(url: str, out_path: str) -> None:
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=60) as resp:
        os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
        with open(out_path, "wb") as f:
            f.write(resp.read())


def fetch_listing() -> str:
    return http_get(BASE_URL)


def extract_links(html_text: str) -> List[str]:
    # Basic regex for hrefs; not perfect but sufficient for our purpose
    hrefs = re.findall(r'href=["\']([^"\']+)["\']', html_text, flags=re.IGNORECASE)
    return hrefs


def parse_servers(listing_html: str) -> List[ServerEntry]:
    servers: List[ServerEntry] = []

    hrefs = extract_links(listing_html)
    detail_links = []
    for href in hrefs:
        if not href:
            continue
        abs_href = href
        if not href.startswith("http"):
            abs_href = urljoin(BASE_URL, href)
        # Look for detail pages under /free-openvpn/
        if "/free-openvpn/" in abs_href and abs_href != BASE_URL:
            if any(x in abs_href for x in ["?", "#page", "#comments"]):
                continue
            detail_links.append(abs_href)

    # Deduplicate while preserving order
    seen = set()
    unique_detail_links = []
    for link in detail_links:
        if link not in seen:
            seen.add(link)
            unique_detail_links.append(link)

    for details_url in unique_detail_links[:100]:  # limit to reasonable number
        try:
            details_html = http_get(details_url)
        except Exception:
            continue

        # Extract a best-effort title as name
        title_match = re.search(r"<title>(.*?)</title>", details_html, re.IGNORECASE | re.DOTALL)
        name = re.sub(r"\s+", " ", title_match.group(1)).strip() if title_match else details_url

        # Country guess from breadcrumbs/heading/text
        heading_match = re.search(r"<h[12][^>]*>(.*?)</h[12]>", details_html, re.IGNORECASE | re.DOTALL)
        country_guess = re.sub(r"<[^>]+>", " ", heading_match.group(1)).strip() if heading_match else name

        # Credentials
        text_only = re.sub(r"<[^>]+>", "\n", details_html)
        user_match = re.search(r"Username\s*:\s*([\w.-]+)", text_only, re.IGNORECASE)
        pass_match = re.search(r"Password\s*:\s*([\w.-]+)", text_only, re.IGNORECASE)
        username = user_match.group(1) if user_match else "vpnjantit"
        password = pass_match.group(1) if pass_match else "vpnjantit"

        # Find .ovpn link
        ovpn_candidates = [h for h in extract_links(details_html) if ".ovpn" in h]
        if not ovpn_candidates:
            continue
        ovpn_url = ovpn_candidates[0]
        if not ovpn_url.startswith("http"):
            ovpn_url = urljoin(details_url, ovpn_url)

        servers.append(
            ServerEntry(
                country=country_guess or "Unknown",
                name=name,
                username=username,
                password=password,
                ovpn_url=ovpn_url,
                details_url=details_url,
            )
        )

    # De-duplicate by ovpn_url
    unique_by_ovpn: dict[str, ServerEntry] = {}
    for s in servers:
        if s.ovpn_url and s.ovpn_url not in unique_by_ovpn:
            unique_by_ovpn[s.ovpn_url] = s
    return list(unique_by_ovpn.values())


def filter_servers(servers: List[ServerEntry], country_contains: Optional[str]) -> List[ServerEntry]:
    if not country_contains:
        return servers
    q = country_contains.lower()
    return [s for s in servers if q in s.country.lower() or q in s.name.lower()]


def write_auth_file(username: str, password: str, out_path: str) -> None:
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(f"{username}\n{password}\n")
    try:
        os.chmod(out_path, 0o600)
    except Exception:
        pass


def run_openvpn(config_path: str, auth_path: str, use_sudo: bool) -> int:
    cmd = ["openvpn", "--config", config_path, "--auth-user-pass", auth_path]
    if use_sudo:
        cmd = ["sudo"] + cmd
    print("Launching:", " ".join(cmd))
    try:
        proc = subprocess.Popen(cmd)
    except FileNotFoundError:
        print("openvpn not found. Please install OpenVPN (e.g., apt-get install openvpn)", file=sys.stderr)
        return 127
    try:
        return proc.wait()
    except KeyboardInterrupt:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        return 130


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch and run a free OpenVPN config from vpnjantit.com")
    parser.add_argument("--country", help="Filter servers by country substring", default=None)
    parser.add_argument("--server-index", type=int, default=0, help="Pick Nth server after filtering")
    parser.add_argument("--config-out", required=True, help="Path to save .ovpn file")
    parser.add_argument("--auth-out", required=True, help="Path to save auth file (username\\npassword)")
    parser.add_argument("--sudo", action="store_true", help="Run openvpn with sudo")
    parser.add_argument("--no-run", action="store_true", help="Do not start openvpn, only download")

    args = parser.parse_args(argv)

    print("Fetching server list ...")
    listing_html = fetch_listing()
    servers = parse_servers(listing_html)
    if not servers:
        print("No servers found. Site structure may have changed.", file=sys.stderr)
        return 2

    filtered = filter_servers(servers, args.country)
    if not filtered:
        print("No servers match your filter.", file=sys.stderr)
        return 3

    pick_index = max(0, min(args.server_index, len(filtered) - 1))
    picked = filtered[pick_index]

    print(f"Selected: {picked.name}")
    print(f"Country: {picked.country}")
    print(f"Details: {picked.details_url}")

    print(f"Downloading OVPN to {args.config_out} ...")
    http_download(picked.ovpn_url, args.config_out)

    print(f"Writing auth file to {args.auth_out} ...")
    write_auth_file(picked.username, picked.password, args.auth_out)

    if args.no_run:
        print("Done. Skipping openvpn run.")
        return 0

    return_code = run_openvpn(args.config_out, args.auth_out, args.sudo)
    return return_code


if __name__ == "__main__":
    sys.exit(main())