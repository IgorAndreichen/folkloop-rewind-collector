"""Durable, atomic admissions. Production uses server-only Supabase RPCs."""
import json, os, sqlite3, time, urllib.request
from contextlib import contextmanager
from pathlib import Path

RESERVATION = .115
MAX_REPORTS = 500
HOURLY_LIMIT = 3

class SqliteStore:
    def __init__(self, filename):
        self.filename = filename
        Path(filename).parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS jobs(handle TEXT PRIMARY KEY, client TEXT NOT NULL, created REAL NOT NULL, status TEXT NOT NULL, payload TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS budget(id INTEGER PRIMARY KEY CHECK(id=1), admitted INTEGER NOT NULL)')
            db.execute('INSERT OR IGNORE INTO budget SELECT 1,count(*) FROM jobs')
    @contextmanager
    def connect(self):
        db=sqlite3.connect(self.filename,timeout=20)
        db.execute('PRAGMA journal_mode=WAL')
        try:
            with db:yield db
        finally:db.close()
    def claim(self, handle, client):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT status,payload FROM jobs WHERE handle=?',(handle,)).fetchone()
            if row:return dict(admitted=False,status=row[0],state=json.loads(row[1]) if row[1] else {})
            if db.execute('SELECT admitted FROM budget WHERE id=1').fetchone()[0]>=MAX_REPORTS:return dict(admitted=False,status='capacity')
            if db.execute('SELECT count(*) FROM jobs WHERE client=? AND created>?',(client,time.time()-3600)).fetchone()[0]>=HOURLY_LIMIT:return dict(admitted=False,status='rate-limited')
            db.execute('INSERT INTO jobs VALUES(?,?,?,?,?)',(handle,client,time.time(),'running','{}'))
            db.execute('UPDATE budget SET admitted=admitted+1 WHERE id=1')
            return dict(admitted=True,status='running')
    def update(self,handle,state):
        status='failed' if state.get('error') else 'done' if state.get('done') else 'running'
        with self.connect() as db:db.execute('UPDATE jobs SET status=?,payload=? WHERE handle=?',(status,json.dumps(state),handle))
    def lookup(self,handle):
        with self.connect() as db:row=db.execute('SELECT payload FROM jobs WHERE handle=?',(handle,)).fetchone()
        return json.loads(row[0]) if row and row[0] else None

class SupabaseStore:
    def __init__(self):
        self.url=os.environ['REWIND_SUPABASE_URL'].rstrip('/')
        self.key=os.environ.get('REWIND_SUPABASE_SECRET_KEY') or os.environ['REWIND_SUPABASE_SERVICE_KEY']
        if not self.url.startswith('https://'):raise RuntimeError('HTTPS database endpoint required')
    def rpc(self,name,body):
        headers={'apikey':self.key,'Content-Type':'application/json'}
        if self.key.startswith('eyJ'):headers['Authorization']='Bearer '+self.key
        request=urllib.request.Request(self.url+'/rest/v1/rpc/'+name,data=json.dumps(body).encode(),headers=headers,method='POST')
        with urllib.request.urlopen(request,timeout=15) as response:return json.load(response)
    def claim(self,handle,client):return self.rpc('rewind_claim',dict(p_handle=handle,p_client=client))
    def update(self,handle,state):return self.rpc('rewind_update',dict(p_handle=handle,p_state=state))
    def lookup(self,handle):return self.rpc('rewind_lookup',dict(p_handle=handle))

def configured_store():
    if os.environ.get('REWIND_SUPABASE_URL') and (os.environ.get('REWIND_SUPABASE_SECRET_KEY') or os.environ.get('REWIND_SUPABASE_SERVICE_KEY')):return SupabaseStore()
    if os.environ.get('REWIND_LOCAL_ONLY')=='1':return SqliteStore(os.environ.get('REWIND_SQLITE_PATH','./.local-data/rewind.sqlite'))
    raise RuntimeError('Persistent report storage is not configured')
