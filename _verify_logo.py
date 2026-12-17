import os
os.environ['FOLHA_PONTO_DISABLE_REDIS'] = '1'
_senha_admin = os.environ.get('FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD')
if not _senha_admin:
    raise SystemExit('Defina FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD antes de executar este script.')
os.environ['FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD'] = _senha_admin
os.environ['FOLHA_PONTO_AUDIT_KEY'] = 'test-audit-key-32-chars-minimum!!'
from app import create_app
app = create_app()
print('App OK - rotas:', len(list(app.url_map.iter_rules())))

c = app.test_client()
print('Health:', c.get('/health').status_code)
print('icon-192:', c.get('/branding/icon-192.png').status_code)
print('icon-512:', c.get('/branding/icon-512.png').status_code)
print('icon-maskable:', c.get('/branding/icon-maskable-512.png').status_code)
print('manifest PWA:', c.get('/static/ponto_tec_corte_manifest.webmanifest').status_code)
print('SW:', c.get('/funcionario_app_sw.js').status_code)

with app.app_context():
    from nucleo.database import get_conn
    conn = get_conn()
    row = conn.execute('SELECT logo_path FROM empresa WHERE id=1').fetchone()
    print('logo_path:', row['logo_path'])

from pathlib import Path
b = Path(r'D:\DG_Folha_Ponto')
logo = b / 'static' / 'logo' / (row['logo_path'].split('/')[-1])
print('logo existe:', logo.exists())
from PIL import Image
img = Image.open(logo)
print('logo tamanho:', img.size, '| canto alpha:', img.convert('RGBA').getpixel((0,0))[3])
print('SW v9:', 'v9-static' in (b/'static'/'funcionario_app_sw.js').read_text())