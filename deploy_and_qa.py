"""
deploy_and_qa.py — Upload all local changes to kertif.com server, restart gunicorn, run QA.
Usage: PYTHONUTF8=1 venv/Scripts/python.exe deploy_and_qa.py
"""
import os, sys, time, re, stat
import paramiko
import requests

# ── Config ──────────────────────────────────────────────────────────────────
HOST        = "kertif.com"
USER        = "kertifapp"
PASSWORD    = os.environ.get("KERTIF_DEPLOY_PASSWORD", "")
REMOTE_ROOT = "/home/kertifapp/apps/Kertif"
LOCAL_ROOT  = os.path.dirname(os.path.abspath(__file__))
PROD_URL    = "https://kertif.com"

EXCLUDE_DIRS = {
    "venv", "__pycache__", ".git", "node_modules",
    "staticfiles", "media", ".env",
}
EXCLUDE_FILES = {
    "db.sqlite3", ".env", "server_log.txt",
    "missing_msgids.json", "payments.log",
    "deploy_and_qa.py",  # don't upload ourselves
    "sync_docs.py",      # deploy/ops scripts hold SSH creds — keep them off the server
}
EXCLUDE_EXTENSIONS = {".pyc", ".pyo"}

# ── Helpers ──────────────────────────────────────────────────────────────────
def log(msg):
    print(msg, flush=True)

def sftp_mkdir_p(sftp, remote_dir):
    """Create remote directory tree (like mkdir -p)."""
    parts = remote_dir.replace("\\", "/").split("/")
    path = ""
    for part in parts:
        if not part:
            path = "/"
            continue
        path = path.rstrip("/") + "/" + part
        try:
            sftp.stat(path)
        except FileNotFoundError:
            try:
                sftp.mkdir(path)
            except Exception:
                pass

def should_skip(rel_path):
    parts = rel_path.replace("\\", "/").split("/")
    # Skip excluded dirs anywhere in path
    if any(p in EXCLUDE_DIRS for p in parts):
        return True
    filename = parts[-1]
    if filename in EXCLUDE_FILES:
        return True
    ext = os.path.splitext(filename)[1].lower()
    if ext in EXCLUDE_EXTENSIONS:
        return True
    return False

def upload_all(sftp):
    uploaded = 0
    skipped  = 0
    errors   = []

    for local_dir, dirs, files in os.walk(LOCAL_ROOT):
        # Prune excluded dirs in-place so os.walk skips them
        dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]

        rel_dir  = os.path.relpath(local_dir, LOCAL_ROOT)
        if rel_dir == ".":
            rel_dir = ""

        for filename in files:
            rel_file = os.path.join(rel_dir, filename) if rel_dir else filename
            rel_file_fwd = rel_file.replace("\\", "/")

            if should_skip(rel_file_fwd):
                skipped += 1
                continue

            local_path  = os.path.join(local_dir, filename)
            remote_path = REMOTE_ROOT + "/" + rel_file_fwd

            remote_dir_path = REMOTE_ROOT + "/" + rel_file_fwd.rsplit("/", 1)[0] if "/" in rel_file_fwd else REMOTE_ROOT
            sftp_mkdir_p(sftp, remote_dir_path)

            try:
                sftp.put(local_path, remote_path)
                uploaded += 1
                if uploaded % 50 == 0:
                    log(f"  ... {uploaded} files uploaded")
            except Exception as e:
                errors.append(f"{rel_file_fwd}: {e}")

    return uploaded, skipped, errors

# ── SSH exec helper ──────────────────────────────────────────────────────────
def ssh_run(client, cmd, timeout=60):
    _, stdout, stderr = client.exec_command(cmd, timeout=timeout)
    out = stdout.read().decode("utf-8", errors="replace").strip()
    err = stderr.read().decode("utf-8", errors="replace").strip()
    rc  = stdout.channel.recv_exit_status()
    return rc, out, err

# ── QA test suite ────────────────────────────────────────────────────────────
SPANISH_MARKERS = [
    "Aviso de cookies",
    "Monitorea los certificados",
    "Cobra por los certificados",
]
ENGLISH_MARKERS = [
    "Cookie notice",
    "Monitor certificates issued",
    "Charge for certificates",
]

def detect_lang(html):
    es = sum(1 for m in SPANISH_MARKERS if m in html)
    en = sum(1 for m in ENGLISH_MARKERS if m in html)
    return "es-mx" if es > en else ("en" if en > es else "unknown")

def qa_run():
    results = []

    # 1. Homepage loads
    log("\n[QA-1] Homepage HTTP status...")
    try:
        r = requests.get(PROD_URL + "/", timeout=15, allow_redirects=True)
        ok = r.status_code == 200
        log(f"  HTTP {r.status_code} — {'OK' if ok else 'FAIL'}")
        results.append(("Homepage 200", ok))
    except Exception as e:
        log(f"  ERROR: {e}")
        results.append(("Homepage 200", False))
        return results  # can't continue without basic connectivity

    # 2. Static asset (CSS)
    log("[QA-2] Static CSS loads...")
    try:
        css = requests.get(PROD_URL + "/static/base/css/adminlte.css", timeout=10)
        ok = css.status_code == 200
        log(f"  HTTP {css.status_code} — {'OK' if ok else 'FAIL'}")
        results.append(("Static CSS 200", ok))
    except Exception as e:
        log(f"  ERROR: {e}")
        results.append(("Static CSS 200", False))

    # 3. Django system check (via SSH, no migrations needed)
    # (already done as part of deploy step)

    # 4. Language switching: EN → ES
    log("[QA-3] Language switch EN → ES-MX...")
    sess = requests.Session()
    sess.headers["User-Agent"] = "Kertif-QA/1.0"
    try:
        r = sess.get(PROD_URL + "/", timeout=15)
        csrf = sess.cookies.get("csrftoken")
        if not csrf:
            m = re.search(r'name=["\']csrfmiddlewaretoken["\'] value=["\']([^"\']+)', r.text)
            csrf = m.group(1) if m else None

        if not csrf:
            log("  No CSRF token — skipping language test")
            results.append(("Language switch ES", False))
        else:
            pr = sess.post(
                PROD_URL + "/i18n/setlang/",
                data={"language": "es-mx", "next": "/"},
                headers={"X-CSRFToken": csrf, "Referer": PROD_URL + "/"},
                allow_redirects=False,
                timeout=10,
            )
            log(f"  setlang POST → HTTP {pr.status_code} (expect 302)")
            cookie = sess.cookies.get("django_language")
            log(f"  django_language cookie: {cookie}")

            r2 = sess.get(PROD_URL + "/", timeout=15)
            lang = detect_lang(r2.text)
            html_lang = re.search(r'<html[^>]+lang=["\']([^"\']+)', r2.text)
            log(f"  <html lang>: {html_lang.group(1) if html_lang else 'not found'}")
            log(f"  Detected language: {lang}")
            ok = lang == "es-mx"
            log(f"  {'OK' if ok else 'FAIL'}")
            results.append(("Language switch ES", ok))
    except Exception as e:
        log(f"  ERROR: {e}")
        results.append(("Language switch ES", False))

    # 5. Language switch back to EN
    log("[QA-4] Language switch ES-MX → EN...")
    try:
        r = sess.get(PROD_URL + "/", timeout=15)
        csrf = sess.cookies.get("csrftoken")
        pr = sess.post(
            PROD_URL + "/i18n/setlang/",
            data={"language": "en", "next": "/"},
            headers={"X-CSRFToken": csrf, "Referer": PROD_URL + "/"},
            allow_redirects=False,
            timeout=10,
        )
        r2 = sess.get(PROD_URL + "/", timeout=15)
        lang = detect_lang(r2.text)
        ok = lang == "en"
        log(f"  Detected language: {lang} — {'OK' if ok else 'FAIL'}")
        results.append(("Language switch EN", ok))
    except Exception as e:
        log(f"  ERROR: {e}")
        results.append(("Language switch EN", False))

    # 6. Public certificate page (no auth)
    log("[QA-5] Public certificate page (if any cert exists)...")
    try:
        r = requests.get(PROD_URL + "/certificates/", timeout=10, allow_redirects=True)
        # redirected to login is fine — means routing works
        ok = r.status_code in (200, 302, 301)
        log(f"  HTTP {r.status_code} — {'OK' if ok else 'FAIL'}")
        results.append(("Cert route reachable", ok))
    except Exception as e:
        log(f"  ERROR: {e}")
        results.append(("Cert route reachable", False))

    # 7. Login page loads (allauth)
    log("[QA-6] Login page loads...")
    try:
        r = requests.get(PROD_URL + "/accounts/login/", timeout=10)
        ok = r.status_code == 200
        log(f"  HTTP {r.status_code} — {'OK' if ok else 'FAIL'}")
        results.append(("Login page 200", ok))
    except Exception as e:
        log(f"  ERROR: {e}")
        results.append(("Login page 200", False))

    # 8. No 500 errors in any of the pages tested
    log("[QA-7] Checking for Django error pages (500)...")
    pages_to_check = ["/", "/accounts/login/", "/blog/", "/pages/privacy/", "/pages/terms/"]
    errors_found = []
    for path in pages_to_check:
        try:
            r = requests.get(PROD_URL + path, timeout=10, allow_redirects=True)
            if r.status_code == 500:
                errors_found.append(f"{path} → 500")
                log(f"  500 ERROR on {path}")
        except Exception as e:
            log(f"  Connection error on {path}: {e}")
    ok = len(errors_found) == 0
    log(f"  500 errors: {errors_found if errors_found else 'none'} — {'OK' if ok else 'FAIL'}")
    results.append(("No 500 errors", ok))

    return results


# ── Main ─────────────────────────────────────────────────────────────────────
def main():
    log("=" * 60)
    log("Kertif Deploy + QA")
    log(f"Target: {HOST} | {REMOTE_ROOT}")
    log("=" * 60)

    if not PASSWORD:
        sys.exit("Falta la variable de entorno KERTIF_DEPLOY_PASSWORD (contrasena SSH del servidor).")

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    log(f"\n[1/6] Connecting to {HOST}...")
    client.connect(HOST, username=USER, password=PASSWORD, timeout=30)
    log("  Connected.")

    sftp = client.open_sftp()

    log(f"\n[2/6] Uploading files from {LOCAL_ROOT}...")
    uploaded, skipped, errors = upload_all(sftp)
    log(f"  Done: {uploaded} uploaded, {skipped} skipped")
    if errors:
        log(f"  ERRORS ({len(errors)}):")
        for e in errors[:10]:
            log(f"    {e}")

    sftp.close()

    log("\n[3/6] Running server-side checks...")

    # Django system check
    rc, out, err = ssh_run(client,
        f"cd {REMOTE_ROOT} && venv/bin/python manage.py check 2>&1", timeout=30)
    log(f"  manage.py check: {'OK' if rc == 0 else 'FAIL'}")
    if out:
        log(f"  {out[:200]}")

    # Apply database migrations (new apps/fields ship with the code).
    log("\n[3b/6] Applying migrations...")
    rc, out, err = ssh_run(client,
        f"cd {REMOTE_ROOT} && venv/bin/python manage.py migrate --no-input 2>&1", timeout=120)
    log(f"  migrate: {'OK' if rc == 0 else 'FAIL'}")
    for line in out.split("\n")[-6:]:
        if line.strip():
            log(f"  {line}")

    # Idempotent platform setup: seed certificate types + ensure the Open Badges master key.
    log("\n[3c/6] Platform setup (idempotent)...")
    for label, cmd in [
        ("certificate types", "update_certificate_types"),
        ("Open Badges master key", "ob_init_platform_key"),
    ]:
        rc, out, err = ssh_run(client,
            f"cd {REMOTE_ROOT} && venv/bin/python manage.py {cmd} 2>&1", timeout=60)
        log(f"  {label}: {'OK' if rc == 0 else 'FAIL'} — {out.splitlines()[-1] if out else ''}")

    # Collect static
    log("\n[4/6] Collecting static files...")
    rc, out, err = ssh_run(client,
        f"cd {REMOTE_ROOT} && venv/bin/python manage.py collectstatic --no-input 2>&1",
        timeout=60)
    log(f"  collectstatic: {'OK' if rc == 0 else 'FAIL'}")
    # Show last 3 lines
    for line in out.split("\n")[-3:]:
        if line.strip():
            log(f"  {line}")

    log("\n[5/6] Reloading gunicorn (kill -HUP master)...")
    rc, pid_out, _ = ssh_run(client,
        "cat /home/kertifapp/apps/Kertif/gunicorn.pid 2>/dev/null || "
        "pgrep -f 'gunicorn.*Kertif' | head -1")
    gunicorn_pid = pid_out.strip()

    if gunicorn_pid and gunicorn_pid.isdigit():
        log(f"  Gunicorn PID: {gunicorn_pid}")
        rc, out, err = ssh_run(client, f"kill -HUP {gunicorn_pid}")
        log(f"  kill -HUP → rc={rc} {'OK' if rc == 0 else err}")
    else:
        # Try finding via ps
        rc, out, err = ssh_run(client, "ps aux | grep gunicorn | grep -v grep | awk '{print $2}' | head -1")
        gunicorn_pid = out.strip()
        if gunicorn_pid and gunicorn_pid.isdigit():
            log(f"  Gunicorn PID (via ps): {gunicorn_pid}")
            ssh_run(client, f"kill -HUP {gunicorn_pid}")
            log("  Reload signal sent.")
        else:
            # Try systemctl without sudo (may fail, that's ok)
            rc, out, err = ssh_run(client, "systemctl reload gunicorn 2>&1 || echo 'systemctl failed'")
            log(f"  systemctl reload: {out[:100]}")

    log("  Waiting 4s for gunicorn to reload workers...")
    time.sleep(4)

    client.close()

    log("\n[6/6] QA checks against production...")
    results = qa_run()

    log("\n" + "=" * 60)
    passed = sum(1 for _, ok in results if ok)
    total  = len(results)
    log(f"QA SUMMARY: {passed}/{total} checks passed")
    for name, ok in results:
        status = "PASS" if ok else "FAIL"
        log(f"  [{status}] {name}")

    if passed == total:
        log("\nDeployment SUCCESSFUL. All QA checks passed.")
    else:
        log(f"\nDeployment complete but {total - passed} QA check(s) FAILED. Investigate above.")
    log("=" * 60)


if __name__ == "__main__":
    main()
