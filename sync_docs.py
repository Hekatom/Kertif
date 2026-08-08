"""sync_docs.py — Upload the full documentation set to the server and verify sizes match.
Usage: PYTHONUTF8=1 venv/Scripts/python.exe sync_docs.py
"""
import os
import sys
import paramiko

HOST = 'kertif.com'
USER = 'kertifapp'
PWD = os.environ.get('KERTIF_DEPLOY_PASSWORD', '')
REMOTE_ROOT = '/home/kertifapp/apps/Kertif'

DOCS = [
    'kertif_documentation.html',   # technical
    'kertif_business_docs.html',   # business
    'claude/project_context.md',   # claude context — source of truth
    'claude/handoff.md',           # claude context — session log
    'claude/open_badges_spec.md',  # technical spec
    'claude/testing_audit.md',     # technical — edge-case + test audit
    'pendientes.md',
]


def main():
    if not PWD:
        sys.exit('Falta la variable de entorno KERTIF_DEPLOY_PASSWORD (contrasena SSH del servidor).')

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username=USER, password=PWD, timeout=30)
    sftp = client.open_sftp()

    # ensure claude/ exists remotely
    remote_claude = REMOTE_ROOT + '/claude'
    try:
        sftp.stat(remote_claude)
    except FileNotFoundError:
        sftp.mkdir(remote_claude)

    print('{:42} {:>8} {:>8}  match'.format('file', 'local', 'remote'))
    print('-' * 72)
    all_ok = True
    for rel in DOCS:
        local = os.path.join(os.path.dirname(os.path.abspath(__file__)), rel.replace('/', os.sep))
        if not os.path.exists(local):
            print('{:42} MISSING LOCALLY'.format(rel))
            all_ok = False
            continue
        remote = REMOTE_ROOT + '/' + rel
        sftp.put(local, remote)
        lsize = os.path.getsize(local)
        rsize = sftp.stat(remote).st_size
        ok = (lsize == rsize)
        all_ok = all_ok and ok
        print('{:42} {:>8} {:>8}  {}'.format(rel, lsize, rsize, 'OK' if ok else 'MISMATCH'))

    sftp.close()
    client.close()
    print('-' * 72)
    print('ALL DOCS SYNCED & VERIFIED' if all_ok else 'SOME DOCS FAILED — investigate')


if __name__ == '__main__':
    main()
