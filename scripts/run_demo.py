"""Development-only token creation plus end-to-end REST demo."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import argparse
import json
import jwt
from app.config import settings
from scripts.demo import run

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--org',default='demo');p.add_argument('--url',default='http://localhost:8000');a=p.parse_args()
    def token(role):
        return jwt.encode({'sub':'demo-'+role,'org':a.org,'role':role,'projects':['project-demo'],'reports':['report-demo'],'iss':settings.jwt_issuer,'aud':settings.jwt_audience,'exp':datetime.now(timezone.utc)+timedelta(hours=1)},settings.jwt_secret,algorithm='HS256')
    if len(settings.jwt_secret)<32:raise SystemExit('Set JWT_SECRET first')
    result=run(a.url,token('platform_admin'),token('professional'))
    print(json.dumps(result,indent=2))
