"""Agent B: generate one executable Playwright TypeScript test per requirement."""
from __future__ import annotations

import re
from typing import Dict

from src.utils.ai_client import ai_status, extract_code, invoke_ai

IMPORT = "import { test, expect } from '@playwright/test';"


def _safe_name(req: Dict[str, str]) -> str:
    return re.sub(r"[`\n\r]+", " ", f"{req.get('id')} {req.get('feature')}" ).strip()


def _template(req: Dict[str, str]) -> str | None:
    endpoint = str(req.get("endpoint") or "/").rstrip("/") or "/"
    rid = str(req.get("id", "")).upper()
    text = " ".join(str(req.get(k, "")) for k in ("feature", "scenario", "expected")).lower()
    name = _safe_name(req)

    if rid.startswith("NFR"):
        return f"""{IMPORT}

test('{name} - manual/structural NFR evidence', async ({{ page }}) => {{
  await page.goto('{endpoint}');
  await expect(page.locator('body')).toBeVisible();
  await expect(page.locator('body')).not.toBeEmpty();
}});
"""
    if endpoint == "/":
        return f"""{IMPORT}

test('{name}', async ({{ page }}) => {{
  await page.goto('/');
  await expect(page.getByRole('heading', {{ name: 'Welcome to the-internet' }})).toBeVisible();
  await expect(page.getByRole('heading', {{ name: 'Available Examples' }})).toBeVisible();
  await expect(page.getByRole('link', {{ name: 'Checkboxes' }})).toHaveAttribute('href', '/checkboxes');
  await expect(page.getByRole('link', {{ name: 'Form Authentication' }})).toHaveAttribute('href', '/login');
}});
"""
    if endpoint == "/checkboxes" or "checkbox" in text:
        return f"""{IMPORT}

test('{name}', async ({{ page }}) => {{
  await page.goto('/checkboxes');
  await expect(page.getByRole('heading', {{ name: 'Checkboxes' }})).toBeVisible();
  const boxes = page.locator('#checkboxes input[type="checkbox"]');
  await expect(boxes).toHaveCount(2);
  await boxes.nth(0).check();
  await expect(boxes.nth(0)).toBeChecked();
  await boxes.nth(1).uncheck();
  await expect(boxes.nth(1)).not.toBeChecked();
}});
"""
    if endpoint == "/login" or "authentication" in text or "login" in text:
        if "invalid" in text or "error" in text:
            return f"""{IMPORT}

test('{name}', async ({{ page }}) => {{
  await page.goto('/login');
  await page.locator('#username').fill('wrong');
  await page.locator('#password').fill('wrong');
  await page.getByRole('button', {{ name: /login/i }}).click();
  await expect(page.locator('#flash')).toContainText('Your username is invalid!');
}});
"""
        return f"""{IMPORT}

test('{name}', async ({{ page }}) => {{
  await page.goto('/login');
  await expect(page.getByRole('heading', {{ name: 'Login Page' }})).toBeVisible();
  await page.locator('#username').fill('tomsmith');
  await page.locator('#password').fill('SuperSecretPassword!');
  await page.getByRole('button', {{ name: /login/i }}).click();
  await expect(page).toHaveURL(/.*\\/secure$/);
  await expect(page.locator('#flash')).toContainText('You logged into a secure area!');
  await expect(page.getByRole('heading', {{ name: 'Secure Area', exact: true }})).toBeVisible();
}});
"""
    if endpoint == "/dropdown":
        return f"""{IMPORT}

test('{name}', async ({{ page }}) => {{
  await page.goto('/dropdown');
  await expect(page.getByRole('heading', {{ name: 'Dropdown List' }})).toBeVisible();
  await page.locator('#dropdown').selectOption('1');
  await expect(page.locator('#dropdown')).toHaveValue('1');
  await page.locator('#dropdown').selectOption('2');
  await expect(page.locator('#dropdown')).toHaveValue('2');
}});
"""
    if endpoint == "/javascript_alerts":
        return f"""{IMPORT}

test('{name}', async ({{ page }}) => {{
  await page.goto('/javascript_alerts');
  page.once('dialog', async dialog => {{ expect(dialog.message()).toContain('I am a JS Alert'); await dialog.accept(); }});
  await page.getByRole('button', {{ name: 'Click for JS Alert' }}).click();
  await expect(page.locator('#result')).toHaveText('You successfully clicked an alert');
}});
"""
    # Generic executable page-load test for unknown endpoints from new SRS documents.
    return f"""{IMPORT}

test('{name}', async ({{ page }}) => {{
  await page.goto('{endpoint}');
  await expect(page.locator('body')).toBeVisible();
  await expect(page.locator('h1, h2').first()).toBeVisible();
}});
"""


# def generate_playwright_script(requirement: Dict[str, str], feedback: str = "") -> str:
#     script = _template(requirement)
#     if script is None and ai_status()["ready"]:
#         prompt = f"""
# Generate one executable Playwright TypeScript test. Return ONLY code.
# Requirement: {requirement}
# Agent C feedback: {feedback or 'None'}
# Rules: use {IMPORT}; use page.goto(endpoint path only); use stable locators; no markdown; no waitForTimeout.
# """
#         script = extract_code(invoke_ai(prompt))
#     script = extract_code(script or "")
#     missing = [x for x in ["@playwright/test", "test(", "page.goto", "expect("] if x not in script]
#     if missing:
#         raise ValueError(f"Agent B returned invalid Playwright code. Missing: {missing}")
#     return script

def generate_playwright_script(requirement: Dict[str, str], feedback: str = "") -> str:
    script = ""

    if ai_status()["ready"]:
        prompt = f"""
Generate one executable Playwright TypeScript test. Return ONLY code.
Requirement: {requirement}
Agent C feedback: {feedback or 'None'}

Rules:
- Use: {IMPORT}
- Use page.goto(endpoint path only)
- Use stable locators
- No markdown
- No waitForTimeout
- Must be executable Playwright TypeScript
"""
        try:
            script = extract_code(invoke_ai(prompt))
        except Exception:
            script = ""

    # Fallback to template only if AI is unavailable or failed
    if not script:
        script = _template(requirement)

    script = extract_code(script or "")

    missing = [
        x for x in ["@playwright/test", "test(", "page.goto", "expect("]
        if x not in script
    ]

    if missing:
        # Final fallback: use safe template if AI output was invalid
        script = extract_code(_template(requirement) or "")
        missing = [
            x for x in ["@playwright/test", "test(", "page.goto", "expect("]
            if x not in script
        ]

    if missing:
        raise ValueError(f"Agent B returned invalid Playwright code. Missing: {missing}")

    return script
