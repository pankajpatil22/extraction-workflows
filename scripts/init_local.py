"""Create local credentials once, preserving existing user configuration."""
from pathlib import Path
import secrets
p=Path('.env')
if p.exists():
    print('.env already exists; preserving it')
else:
    password=secrets.token_hex(16)
    # Exclusive creation prevents accidental replacement.
    with p.open('x') as f:
        f.write(f'APP_DB_PASSWORD={password}\nJWT_SECRET={secrets.token_hex(32)}\nDATABASE_URL=postgresql+psycopg://engine:{password}@localhost:5432/engine\n')
    p.chmod(0o600)
    print('Created local .env with independent random credentials')
