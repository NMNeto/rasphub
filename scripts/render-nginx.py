#!/usr/bin/env python3
"""Render the RaspHub nginx config from a template.

Usage: render-nginx.py CONFIG TEMPLATE TOKEN_FILE OUT [PORT]
"""
import json
import os
import sys

PIHOLE_BLOCK = """    # Optional Pi-hole web UI proxy
    location /admin {
        proxy_pass http://127.0.0.1:__PIHOLE_PORT__;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "";
        proxy_buffering off;
        proxy_read_timeout 3600s;
    }

    location /api {
        proxy_pass http://127.0.0.1:__PIHOLE_PORT__;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_buffering off;
        proxy_read_timeout 3600s;
    }"""


def main():
    if len(sys.argv) < 5:
        print("usage: render-nginx.py CONFIG TEMPLATE TOKEN_FILE OUT [PORT]", file=sys.stderr)
        return 2

    config_path, template_path, token_path, out_path = sys.argv[1:5]
    override = sys.argv[5] if len(sys.argv) > 5 else ""

    with open(config_path, encoding="utf-8") as fh:
        config = json.load(fh)

    portal = config.get("portal") or {}
    port = int(override or portal.get("port") or 80)

    pihole = config.get("pihole") or {}
    if pihole.get("enabled"):
        web_port = int(pihole.get("web_port") or 8089)
        pihole_block = PIHOLE_BLOCK.replace("__PIHOLE_PORT__", str(web_port))
    else:
        pihole_block = "    # Pi-hole proxy disabled"

    with open(token_path, encoding="utf-8") as fh:
        token = fh.read().strip()
    with open(template_path, encoding="utf-8") as fh:
        rendered = fh.read()

    rendered = (rendered
                .replace("__PORTAL_PORT__", str(port))
                .replace("__TOKEN__", token)
                .replace("__PIHOLE_BLOCK__", pihole_block))

    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(rendered)
    os.chmod(out_path, 0o600)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
