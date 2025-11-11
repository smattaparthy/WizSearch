#!/usr/bin/env python3
"""
Seed script for WizSearch
Creates a demo user with sample projects and data
"""

import requests
import sys
import time

API_URL = "http://localhost:8000"


def wait_for_api():
    """Wait for the API to be ready."""
    print("Waiting for API to be ready...")
    for i in range(30):
        try:
            r = requests.get(f"{API_URL}/health", timeout=2)
            if r.status_code == 200:
                print("✓ API is ready!")
                return True
        except:
            pass
        time.sleep(1)
        print(f"  Waiting... ({i + 1}/30)")

    print("✗ API did not become ready in time")
    return False


def main():
    """Seed the database with demo data."""
    if not wait_for_api():
        sys.exit(1)

    print("\n=== Seeding WizSearch ===\n")

    # Create temp user
    print("1. Creating demo user...")
    r = requests.post(f"{API_URL}/auth/temp", json={"username": "demo"})
    if r.status_code != 200:
        print(f"✗ Failed to create user: {r.text}")
        sys.exit(1)

    data = r.json()
    token = data["token"]
    print(f"✓ User created: {data['username']}")
    print(f"  Token: {token}")

    headers = {"Authorization": f"Bearer {token}"}

    # Create a project
    print("\n2. Creating sample project...")
    r = requests.post(
        f"{API_URL}/projects",
        json={
            "name": "Architecture Documentation",
            "project_instructions": "You are helping document software architecture. Use bullet points and be concise.",
            "default_tags": ["architecture", "docs"],
            "rag_top_k": 5
        },
        headers=headers,
    )

    if r.status_code != 200:
        print(f"✗ Failed to create project: {r.text}")
        sys.exit(1)

    project = r.json()
    project_id = project["id"]
    print(f"✓ Project created: {project['name']}")
    print(f"  Project ID: {project_id}")

    # Create a session
    print("\n3. Creating session...")
    r = requests.post(
        f"{API_URL}/sessions",
        json={
            "project_id": project_id,
            "title": "Getting Started"
        },
        headers=headers,
    )

    if r.status_code != 200:
        print(f"✗ Failed to create session: {r.text}")
        sys.exit(1)

    session = r.json()
    print(f"✓ Session created: {session['title']}")

    print("\n=== Seed Complete ===")
    print(f"\nYou can now:")
    print(f"  1. Open http://localhost:3000 in your browser")
    print(f"  2. The demo user is already logged in")
    print(f"  3. Upload files and start chatting!")
    print(f"\n  Token (save this): {token}")


if __name__ == "__main__":
    main()
