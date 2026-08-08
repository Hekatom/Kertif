"""
Diagnóstico de i18n: verifica que el cambio de idioma funcione via HTTP.
Uso: venv/Scripts/python.exe test_i18n.py
"""
import sys
import re
try:
    import requests
except ImportError:
    print("Instalando requests...")
    import subprocess
    subprocess.run([sys.executable, "-m", "pip", "install", "requests"], check=True)
    import requests

BASE = "http://127.0.0.1:8000"

SPANISH_MARKERS = [
    "Aviso de cookies",
    "Noticias, tutoriales y recursos",
    "Pol&#237;tica de Privacidad",   # HTML-encoded í
    "los mejores descuentos",
    "Profesionales pueden agregar",
    "Monitorea los certificados",
    "Cobra por los certificados",
]

ENGLISH_MARKERS = [
    "Cookie notice",
    "Discover articles, tutorials",
    "Privacy Policy",
    "Take advantage of these discounts",
    "Professionals can add their certificates",
    "Monitor certificates issued",
    "Charge for certificates",
]


def detect_language(html):
    es_hits = sum(1 for m in SPANISH_MARKERS if m in html)
    en_hits = sum(1 for m in ENGLISH_MARKERS if m in html)
    print(f"    Spanish markers found: {es_hits}/{len(SPANISH_MARKERS)}")
    print(f"    English markers found: {en_hits}/{len(ENGLISH_MARKERS)}")
    # Show which Spanish markers matched
    for m in SPANISH_MARKERS:
        if m in html:
            print(f"      [ES] '{m}'")
    for m in ENGLISH_MARKERS:
        if m in html:
            print(f"      [EN] '{m}'")
    if es_hits > en_hits:
        return "es-mx"
    elif en_hits > es_hits:
        return "en"
    return "unknown"


def get_csrf_token(session, url):
    resp = session.get(url)
    # Try cookie first
    csrf = session.cookies.get("csrftoken")
    if not csrf:
        # Try meta tag
        m = re.search(r'csrfmiddlewaretoken.*?value=["\']([^"\']+)', resp.text)
        if m:
            csrf = m.group(1)
    return csrf, resp


def check_language_code_in_html(html):
    m = re.search(r'<html[^>]+lang=["\']([^"\']+)["\']', html)
    if m:
        return m.group(1)
    return None


def test_language(target_lang, label):
    print(f"\n{'='*55}")
    print(f"TEST: Switch to {label} ({target_lang})")
    print('='*55)

    session = requests.Session()
    session.headers["User-Agent"] = "Kertif-i18n-test/1.0"

    # Step 1: GET homepage to obtain CSRF cookie
    print("\n[1] GET / ...")
    csrf, resp = get_csrf_token(session, BASE + "/")
    print(f"    Status: {resp.status_code}")
    print(f"    CSRF token: {csrf[:20] + '...' if csrf else 'NOT FOUND'}")
    html_lang = check_language_code_in_html(resp.text)
    print(f"    <html lang>: {html_lang}")
    print("    Initial page language:")
    initial_lang = detect_language(resp.text)
    print(f"    > Detected: {initial_lang}")

    if not csrf:
        print("\n  ERROR: No CSRF token found. Is the server running?")
        return False

    # Step 2: POST to set_language
    print(f"\n[2] POST /i18n/set_language/ with language={target_lang} ...")
    post_resp = session.post(
        BASE + "/i18n/setlang/",
        data={"language": target_lang, "next": "/"},
        headers={"X-CSRFToken": csrf, "Referer": BASE + "/"},
        allow_redirects=False,
    )
    print(f"    Status: {post_resp.status_code}  (expect 302)")
    print(f"    Location: {post_resp.headers.get('Location', 'none')}")
    lang_cookie = session.cookies.get("django_language")
    print(f"    django_language cookie: {lang_cookie}")

    if post_resp.status_code not in (302, 200):
        print(f"\n  WARNING: Unexpected status {post_resp.status_code}")

    # Step 3: GET homepage again with cookie set
    print(f"\n[3] GET / with django_language={lang_cookie} cookie ...")
    resp2 = session.get(BASE + "/")
    print(f"    Status: {resp2.status_code}")
    html_lang2 = check_language_code_in_html(resp2.text)
    print(f"    <html lang>: {html_lang2}")
    print("    Page language after switch:")
    final_lang = detect_language(resp2.text)
    print(f"    > Detected: {final_lang}")

    success = final_lang == target_lang
    print(f"\n  RESULT: {'PASS' if success else 'FAIL'} -- expected {target_lang}, got {final_lang}")
    return success


def main():
    print("Kertif i18n Diagnostic Script")
    print(f"Server: {BASE}")

    # First check server is up
    try:
        r = requests.get(BASE + "/", timeout=5)
        print(f"Server responding: HTTP {r.status_code}")
    except Exception as e:
        print(f"ERROR: Cannot reach {BASE}: {e}")
        sys.exit(1)

    results = []
    results.append(test_language("es-mx", "Spanish MX"))
    results.append(test_language("en",    "English"))

    print(f"\n{'='*55}")
    print(f"SUMMARY: {sum(results)}/{len(results)} tests passed")
    if not all(results):
        print("\nDIAGNOSIS:")
        print("  - If cookie is set but language still wrong: LocaleMiddleware order issue")
        print("  - If cookie not set: CSRF or set_language URL issue")
        print("  - If 0 markers detected: templates missing {% trans %} or .mo not compiled")


if __name__ == "__main__":
    main()
