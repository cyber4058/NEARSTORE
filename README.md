# Basic OpenVPN CLI (vpnjantit)

A small Python CLI to fetch a free OpenVPN profile from `vpnjantit.com`, save credentials, and launch OpenVPN.

## Prerequisites
- Linux with `openvpn` installed and root/sudo access
- Python 3.9+
- No Python package dependencies (stdlib only)

## Setup
No installation needed. Just run the script.

## Usage
```bash
python vpnjantit_cli.py --country "Singapore" --config-out /tmp/jantit.ovpn --auth-out /tmp/jantit.auth --server-index 0 --sudo
```
Flags:
- `--country`: Filter servers by country name (case-insensitive contains)
- `--server-index`: Pick Nth server from filtered list (default 0)
- `--config-out`: Path to write the `.ovpn`
- `--auth-out`: Path to write `username\npassword` file
- `--sudo`: Use `sudo` to run `openvpn`
- `--no-run`: Only download files, don’t launch OpenVPN

## Example
```bash
python vpnjantit_cli.py --country japan --config-out ./jantit.ovpn --auth-out ./jantit.auth --server-index 1 --no-run
# Then connect (requires OpenVPN installed):
sudo openvpn --config ./jantit.ovpn --auth-user-pass ./jantit.auth
```

## Notes
- Free servers rotate and may be rate-limited; site structure can change and break scraping.
- Keep credentials private; clean up auth files when done.
- If `openvpn` is not found, install it via your distro (e.g., `sudo apt-get install openvpn`).
- This project is for educational use.