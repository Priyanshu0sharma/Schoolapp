"""Check the values Android Browser Helper will receive from the built APK."""

import json
import re
import sys
from pathlib import Path


def metadata(tree, name):
    lines = tree.splitlines()
    for index, line in enumerate(lines):
        if 'A: android:name(' in line and f'="{name}"' in line:
            start = index
            while start and "E: meta-data " not in lines[start]:
                start -= 1
            if "E: meta-data " in lines[start]:
                body = []
                for candidate in lines[start + 1:]:
                    if candidate.lstrip().startswith("E:"):
                        break
                    body.append(candidate)
                if line in body:
                    return "\n".join(body)
    raise AssertionError(f"Missing APK metadata: {name}")


tree, resources = (Path(filename).read_text(encoding="utf-8") for filename in sys.argv[1:])
launch = metadata(tree, "android.support.customtabs.trusted.DEFAULT_URL")
if "android:value(" not in launch or "android:resource(" in launch:
    raise AssertionError("The launch URL must be a string value, not a resource ID.")
fallback = metadata(tree, "android.support.customtabs.trusted.FALLBACK_STRATEGY")
if not re.search(r'android:value\([^)]*\)="webview"', fallback) or "WebViewFallbackActivity" not in tree:
    raise AssertionError("The Android Browser Helper WebView fallback is missing.")
if 'android.permission.INTERNET' not in tree or 'usesCleartextTraffic' not in tree:
    raise AssertionError("Expected explicitly configured HTTPS-only network access.")
launch_url = "https://schoolapp-dusky.vercel.app/app"
if launch_url not in resources and launch_url not in launch:
    raise AssertionError("The APK is not configured for the production app URL.")

statements = resources.split("string/asset_statements:", 1)[1]
line = next(line for line in statements.splitlines() if '[{' in line)
start, end = line.index('[{'), line.rindex('}]') + 2
data = json.loads(line[start:end].replace(r'\"', '"'))
if data != [{"relation": ["delegate_permission/common.handle_all_urls"],
             "target": {"namespace": "web", "site": "https://schoolapp-dusky.vercel.app"}}]:
    raise AssertionError("Invalid website asset statements in APK.")
print("APK launch URL, WebView fallback and website association verified.")
